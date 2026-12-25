"""Customer login by one-time code (email or Telegram), account linking, and account routes."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import string
import sys
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

from flask import Blueprint, has_request_context, jsonify, make_response, redirect, render_template, request
from sqlalchemy import desc, event, func
from sqlalchemy.exc import IntegrityError

import models
from services import login_challenge
from services.auth_providers import (
    AuthIdentity,
    AuthProviderError,
    DevConsoleProvider,
    ZaloAuthProvider,
    get_email_code_provider,
    is_production_runtime,
)
from services.auth_session import (
    PKCE_COOKIE_NAME,
    PKCE_TTL_SECONDS,
    clear_session,
    get_cookie_values,
    get_current_user,
    get_session_cookie_name,
    is_secure_request,
    issue_session,
    normalize_vn_phone,
    sanitize_next_path,
    sign_pkce_cookie,
    upsert_auth_user,
    verify_pkce_cookie,
)
from services.order_lookup_service import LOOKUP_COOKIE_NAME
from validation import safe_json_dict

auth_bp = Blueprint("auth_bp", __name__)
logger = logging.getLogger("dth.auth")

UNIFIED_LOGIN_ERROR = "Đăng nhập không thành công, vui lòng thử lại."

_RL_LOCK = threading.Lock()
_RL_BUCKETS: dict[str, list[float]] = {}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _client_ip() -> str:
    return (request.headers.get("X-Forwarded-For") or request.remote_addr or "127.0.0.1").split(",")[0].strip()


def _check_rate_limit(scope: str, limit: int, window_sec: float = 60.0) -> bool:
    key = f"{scope}:{_client_ip()}"
    now = time.monotonic()
    cutoff = now - window_sec
    with _RL_LOCK:
        if len(_RL_BUCKETS) > 4096:
            for k in [bk for bk, ts in _RL_BUCKETS.items() if not ts or ts[-1] <= cutoff]:
                _RL_BUCKETS.pop(k, None)
        hist = [t for t in _RL_BUCKETS.get(key, []) if t > cutoff]
        if len(hist) >= limit:
            _RL_BUCKETS[key] = hist
            return False
        hist.append(now)
        _RL_BUCKETS[key] = hist
        return True


def _reset_auth_rate_limits() -> None:
    with _RL_LOCK:
        _RL_BUCKETS.clear()


_PKCE_ALPHABET = string.ascii_letters + string.digits


def _generate_pkce_pair() -> tuple[str, str]:
    # Zalo OAuth v4 strictly requires a 43-char ASCII alphanumeric [A-Za-z0-9] code_verifier.
    verifier = "".join(secrets.choice(_PKCE_ALPHABET) for _ in range(43))
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _delete_pkce_cookie(resp) -> None:
    secure = is_secure_request(request) if has_request_context() else False
    resp.delete_cookie(PKCE_COOKIE_NAME, path="/", samesite="Lax", secure=secure, httponly=True)
    if secure:
        resp.headers.add(
            "Set-Cookie",
            f"{PKCE_COOKIE_NAME}=; Expires=Thu, 01 Jan 1970 00:00:00 GMT; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=None; Partitioned",
        )


def _emit_route_warn(msg: str) -> None:
    logger.warning("%s", msg)
    try:
        print(f"[dth.auth] {msg}", file=sys.stderr, flush=True)
    except Exception:
        pass


def _wants_html() -> bool:
    accept = str(request.headers.get("Accept") or "").lower()
    return "text/html" in accept and "application/json" not in accept


def _render_auth_error(
    status_code: int,
    *,
    next_path: str = "/tai-khoan",
    clear_pkce: bool = False,
    req_id: str = "",
):
    if _wants_html():
        resp = make_response(
            render_template(
                "login.html",
                next_path=sanitize_next_path(next_path, "/tai-khoan"),
                error_message=UNIFIED_LOGIN_ERROR,
                error_req_id=req_id,
                **_login_options(),
            )
        )
    else:
        resp = jsonify({"ok": False, "error": UNIFIED_LOGIN_ERROR})
    if clear_pkce:
        _delete_pkce_cookie(resp)
    resp.headers["Cache-Control"] = "no-store"
    return resp, status_code


def _telegram_login_bot(db) -> str:
    """Customer bot username, or "" when the bot cannot send codes."""
    from services.telegram_customer_service import get_customer_bot_config

    config = get_customer_bot_config(db=db)
    username = str(config.get("bot_username") or "").strip().lstrip("@")
    return username if config.get("has_token") and re.fullmatch(r"[A-Za-z0-9_]{5,32}", username) else ""


def _bot_link(username: str, raw: str) -> str:
    return f"https://t.me/{username}?start=login_{login_challenge.deeplink_token(raw)}"


def _pending_code_step(db, purpose: str, bot: str) -> dict | None:
    """Let the page reopen its code step after a reload (phones often reload on return from an app)."""
    raw = login_challenge.read_cookie(request)
    row = login_challenge.load_pending(db, raw, purpose)
    if row is None:
        return None
    if row.channel == "telegram":
        return {"channel": "telegram", "url": _bot_link(bot, raw), "bot": bot} if bot else None
    return {"channel": "email", "email": login_challenge.mask_email(row.email)}


def _login_options() -> dict:
    db = models.SessionLocal()
    try:
        bot = _telegram_login_bot(db)
        pending = _pending_code_step(db, "login", bot)
    except Exception:
        logger.exception("login_options_failed")
        bot, pending = "", None
    finally:
        db.close()
    return {
        "email_login_enabled": bool(get_email_code_provider().is_configured),
        "telegram_login_enabled": bool(bot),
        "pending_step": pending,
    }


def _wants_json() -> bool:
    accept = str(request.headers.get("Accept") or "")
    return "application/json" in accept and "text/html" not in accept


@auth_bp.route("/dang-nhap", methods=["GET"])
def login_page():
    user = get_current_user()
    next_path = sanitize_next_path(request.args.get("next"), "/tai-khoan")
    if user:
        return redirect(next_path)

    err_flag = str(request.args.get("error") or "").strip().lower()
    error_message = ""
    if err_flag:
        error_message = UNIFIED_LOGIN_ERROR

    resp = make_response(
        render_template("login.html", next_path=next_path, error_message=error_message, **_login_options())
    )
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    return resp


@auth_bp.route("/tai-khoan", methods=["GET"])
def account_page():
    user = get_current_user()
    if not user:
        return redirect(f"/dang-nhap?{urlencode({'next': '/tai-khoan'})}")

    db = models.SessionLocal()
    owned_orders = []
    phone_matched_orders = []
    try:
        owned_rows = (
            db.query(models.Order)
            .filter(models.Order.user_id == user["id"])
            .order_by(desc(models.Order.created_at))
            .limit(30)
            .all()
        )
        owned_ids = {r.order_id for r in owned_rows}
        owned_orders = [
            {
                "order_id": r.order_id,
                "service_type": r.service_type,
                "package_name": r.package_name or r.service_type,
                "amount": int(r.amount or 0),
                "status": r.status or "PENDING",
                "created_at": models.format_datetime_vn(r.created_at) if r.created_at else "",
            }
            for r in owned_rows
        ]

        # The list above stops at 30 rows, so the totals are counted in the database.
        order_counts = {"total": 0, "active": 0, "completed": 0}
        for raw_status, amount in (
            db.query(models.Order.status, func.count(models.Order.order_id))
            .filter(models.Order.user_id == user["id"])
            .group_by(models.Order.status)
            .all()
        ):
            state = str(raw_status or "PENDING").strip().upper()
            order_counts["total"] += int(amount)
            if state in ("COMPLETED", "DONE", "SUCCESS"):
                order_counts["completed"] += int(amount)
            elif state in ("PAID", "PROCESSING", "DISPATCHING", "IN_PROGRESS", "MANUAL_REVIEW", "WAITING_GIFT_CLAIM"):
                order_counts["active"] += int(amount)

        # C7: Legacy orders mapped read-only by self-declared phone (never mutates owner)
        declared_phone = normalize_vn_phone(user.get("phone"))
        if declared_phone and len(declared_phone) >= 9:
            suffix8 = declared_phone[-8:]
            legacy_rows = (
                db.query(models.Order)
                .filter(
                    models.Order.user_id.is_(None),
                    models.Order.zalo.isnot(None),
                    models.Order.zalo.contains(suffix8),
                )
                .order_by(desc(models.Order.created_at))
                .limit(100)
                .all()
            )
            for r in legacy_rows:
                if r.order_id in owned_ids:
                    continue
                if normalize_vn_phone(r.zalo) == declared_phone:
                    phone_matched_orders.append(
                        {
                            "order_id": r.order_id,
                            "service_type": r.service_type,
                            "package_name": r.package_name or r.service_type,
                            "amount": int(r.amount or 0),
                            "status": r.status or "PENDING",
                            "created_at": models.format_datetime_vn(r.created_at) if r.created_at else "",
                        }
                    )
                    if len(phone_matched_orders) >= 20:
                        break

        account = db.get(models.AuthUser, user["id"])
        linked_email = login_challenge.mask_email(getattr(account, "email", "") or "")
        telegram_linked = bool(getattr(account, "telegram_id", None))
        pending_link = _pending_code_step(db, "link", _telegram_login_bot(db))
    finally:
        db.close()

    resp = make_response(
        render_template(
            "account.html",
            user=user,
            linked_email=linked_email,
            telegram_linked=telegram_linked,
            pending_step=pending_link,
            email_login_enabled=bool(get_email_code_provider().is_configured),
            owned_orders=owned_orders,
            order_counts=order_counts,
            phone_matched_orders=phone_matched_orders,
        )
    )
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    return resp


@auth_bp.route("/api/auth/zalo", methods=["GET"])
def api_auth_zalo_start():
    """Zalo login has been removed; redirect gracefully to Email login."""
    next_path = sanitize_next_path(request.args.get("next"), "/tai-khoan")
    if _wants_json():
        resp = jsonify({"ok": False, "error": "Đăng nhập bằng Zalo đã ngừng hỗ trợ. Vui lòng đăng nhập qua Email."})
        resp.headers["Cache-Control"] = "no-store"
        return resp, 410
    resp = redirect(f"/dang-nhap?{urlencode({'next': next_path})}", code=302)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@auth_bp.route("/api/auth/zalo/callback", methods=["GET"])
def api_auth_zalo_callback():
    """Zalo login has been removed; redirect gracefully to Email login."""
    if _wants_json():
        resp = jsonify({"ok": False, "error": "Đăng nhập bằng Zalo đã ngừng hỗ trợ. Vui lòng đăng nhập qua Email."})
        _delete_pkce_cookie(resp)
        resp.headers["Cache-Control"] = "no-store"
        return resp, 410
    resp = redirect("/dang-nhap", code=302)
    _delete_pkce_cookie(resp)
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _json(payload: dict, status: int = 200):
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "private, no-store"
    return resp, status


def _same_origin_json() -> bool:
    try:
        origin = urlsplit(str(request.headers.get("Origin") or ""))
    except ValueError:
        return False
    return bool(request.is_json and origin.scheme in ("https", "http") and origin.netloc
                and origin.netloc.lower() == request.host.lower())


def _send_email_code(*, purpose: str, email: str, user_id: str | None = None, next_path: str = "/tai-khoan"):
    """Mail a one-time code and bind it to this browser."""
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 254:
        return _json({"ok": False, "error": "Địa chỉ email không hợp lệ."}, 400)
    provider = get_email_code_provider()
    if isinstance(provider, DevConsoleProvider) and is_production_runtime():
        return _json({"ok": False, "error": "Gửi mã qua Email hiện đang tạm thời bảo trì. Vui lòng thử lại sau."}, 503)

    req_id = secrets.token_hex(6)
    db = models.SessionLocal()
    try:
        raw, code = login_challenge.create_email_challenge(
            db, email, purpose=purpose, user_id=user_id, next_path=next_path,
            previous_raw=login_challenge.read_cookie(request),
        )
        db.commit()
        try:
            provider.send_code(email=email, code=code)
        except AuthProviderError as exc:
            logger.warning("login_code_send_failed req_id=%s code=%s", req_id, exc.code)
            login_challenge.discard(db, raw)
            db.commit()
            return _json({"ok": False, "error": "Chưa gửi được mã. Vui lòng thử lại sau."}, 503)
    except login_challenge.ChallengeLimited as exc:
        db.rollback()
        return _json({"ok": False, "error": exc.message}, 429)
    except Exception:
        db.rollback()
        logger.exception("login_code_create_failed req_id=%s", req_id)
        return _json({"ok": False, "error": UNIFIED_LOGIN_ERROR}, 503)
    finally:
        db.close()

    resp, status = _json({
        "ok": True,
        "channel": "email",
        "email": login_challenge.mask_email(email),
        "message": "Đã gửi mã 6 số. Kiểm tra hộp thư đến và mục Spam. Mã có hiệu lực trong 10 phút.",
        "resend_after": login_challenge.RESEND_COOLDOWN_SECONDS,
    })
    login_challenge.set_cookie(resp, raw, request)
    return resp, status


def _start_telegram_code(db, *, purpose: str, user_id: str | None = None, next_path: str = "/tai-khoan"):
    """Return the bot link. The bot sends the code; the link alone signs nobody in."""
    bot = _telegram_login_bot(db)
    if not bot:
        return _json({"ok": False, "error": "Bot Telegram đang tạm bảo trì. Vui lòng thử lại sau."}, 503)
    raw = login_challenge.create_telegram_challenge(
        db, purpose=purpose, user_id=user_id, next_path=next_path,
        previous_raw=login_challenge.read_cookie(request),
    )
    db.commit()
    resp, status = _json({
        "ok": True, "channel": "telegram", "url": _bot_link(bot, raw), "bot": bot,
        "expires_in": login_challenge.CODE_TTL_SECONDS,
    })
    login_challenge.set_cookie(resp, raw, request)
    return resp, status


def _code_error(status: str, attempts_left: int):
    if status == "wrong":
        return _json({"ok": False, "code": "wrong", "error": f"Mã chưa đúng. Bạn còn {attempts_left} lần thử."}, 400)
    if status == "not_sent":
        return _json({"ok": False, "code": "not_sent", "error": "Hãy mở bot Telegram và bấm Bắt đầu để nhận mã trước."}, 409)
    return _json({"ok": False, "code": "expired", "error": "Mã đã hết hạn hoặc nhập sai quá nhiều lần. Vui lòng lấy mã mới."}, 410)


def _submitted_code() -> str:
    code = re.sub(r"[\s-]+", "", str(safe_json_dict(request).get("code") or ""))
    return code if re.fullmatch(r"[0-9]{6}", code) else ""


@auth_bp.route("/api/auth/email-code/request", methods=["POST"])
def api_email_code_request():
    if not _same_origin_json():
        return _json({"ok": False, "error": "Yêu cầu không hợp lệ."}, 403)
    if not _check_rate_limit("login_code_req", 5):
        return _json({"ok": False, "error": "Bạn gửi yêu cầu quá nhanh, vui lòng chờ 1 phút."}, 429)
    data = safe_json_dict(request)
    return _send_email_code(
        purpose="login",
        email=str(data.get("email") or "").strip().lower(),
        next_path=sanitize_next_path(data.get("next"), "/tai-khoan"),
    )


@auth_bp.route("/api/auth/telegram-code/start", methods=["POST"])
def api_telegram_code_start():
    if not _same_origin_json():
        return _json({"ok": False, "error": "Yêu cầu không hợp lệ."}, 403)
    if not _check_rate_limit("telegram_code_start", 10):
        return _json({"ok": False, "error": "Bạn gửi yêu cầu quá nhanh, vui lòng chờ 1 phút."}, 429)
    db = models.SessionLocal()
    try:
        next_path = sanitize_next_path(safe_json_dict(request).get("next"), "/tai-khoan")
        return _start_telegram_code(db, purpose="login", next_path=next_path)
    except Exception:
        db.rollback()
        logger.exception("telegram_code_start_failed")
        return _json({"ok": False, "error": UNIFIED_LOGIN_ERROR}, 503)
    finally:
        db.close()


@auth_bp.route("/api/auth/code/verify", methods=["POST"])
def api_login_code_verify():
    """Exchange the typed code for a session, in the browser that asked for it."""
    if not _same_origin_json():
        return _json({"ok": False, "error": "Yêu cầu không hợp lệ."}, 403)
    if not _check_rate_limit("login_code_verify", 20):
        return _json({"ok": False, "error": "Bạn thao tác quá nhanh, vui lòng thử lại sau."}, 429)
    code = _submitted_code()
    if not code:
        return _json({"ok": False, "code": "format", "error": "Mã gồm đúng 6 chữ số."}, 400)
    db = models.SessionLocal()
    try:
        status, row, left = login_challenge.verify_code(db, login_challenge.read_cookie(request), code, purpose="login")
        if status != "ok":
            return _code_error(status, left)
        if row.channel == "email":
            identity = get_email_code_provider().exchange_code("", row.email)
        else:
            identity = AuthIdentity(provider="telegram", external_id=row.telegram_id,
                                    display_name=row.display_name or "Khách Telegram", avatar_url="")
        user = upsert_auth_user(db, identity)
        resp, http_status = _json({"ok": True, "redirect": sanitize_next_path(row.next_path, "/tai-khoan")})
        issue_session(db, resp, user, provider=row.channel, req=request)
        db.commit()
        login_challenge.clear_cookie(resp)
        return resp, http_status
    except Exception:
        db.rollback()
        logger.exception("login_code_verify_failed")
        return _json({"ok": False, "error": UNIFIED_LOGIN_ERROR}, 503)
    finally:
        db.close()


@auth_bp.route("/api/auth/magic-link/request", methods=["POST"])
def api_magic_link_request():
    """Retired: a login page cached before the change may still call this."""
    return _json({"ok": False, "error": "Đăng nhập nay dùng mã 6 số. Vui lòng tải lại trang để nhận mã."}, 410)


@auth_bp.route("/api/auth/magic-link/verify", methods=["GET"])
def api_magic_link_verify():
    """Retired: links from older emails no longer sign anyone in."""
    if _wants_json():
        return _json({"ok": False, "error": UNIFIED_LOGIN_ERROR}, 410)
    return redirect("/dang-nhap", code=302)


@auth_bp.route("/api/auth/me", methods=["GET"])
def api_auth_me():
    user = get_current_user()
    resp = jsonify({"ok": True, "authenticated": bool(user), "user": user})
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    return resp, 200


@auth_bp.route("/api/auth/logout", methods=["POST"])
def api_auth_logout():
    db = models.SessionLocal()
    try:
        resp = jsonify({"ok": True})
        clear_session(db, resp, req=request)
        from services.web_wallet_auth import clear_wallet_session
        clear_wallet_session(db, resp, request)
        resp.delete_cookie(LOOKUP_COOKIE_NAME, path="/", samesite="Lax")
        db.commit()
        resp.headers["Cache-Control"] = "no-store"
        return resp, 200
    finally:
        db.close()


@auth_bp.route("/api/account/telegram-link", methods=["POST"])
def api_account_telegram_link():
    if not _same_origin_json():
        return _json({"ok": False, "error": "Yêu cầu không hợp lệ."}, 403)
    if not _check_rate_limit("telegram_account_link", 6):
        return _json({"ok": False, "error": "Vui lòng thử lại sau."}, 429)
    user = get_current_user()
    if not user:
        return _json({"ok": False, "error": "Vui lòng đăng nhập DTHub."}, 401)
    db = models.SessionLocal()
    try:
        row = db.get(models.AuthUser, user["id"])
        if row is None:
            return _json({"ok": False, "error": "Không tìm thấy tài khoản."}, 404)
        if row.telegram_id:
            return _json({"ok": True, "linked": True})
        return _start_telegram_code(db, purpose="link", user_id=row.id)
    except Exception:
        db.rollback()
        logger.exception("telegram_account_link_issue_failed")
        return _json({"ok": False, "error": "Không thể tạo liên kết lúc này."}, 503)
    finally:
        db.close()


@auth_bp.route("/api/account/email-link", methods=["POST"])
def api_account_email_link():
    if not _same_origin_json():
        return _json({"ok": False, "error": "Yêu cầu không hợp lệ."}, 403)
    if not _check_rate_limit("login_code_req", 5):
        return _json({"ok": False, "error": "Bạn gửi yêu cầu quá nhanh, vui lòng chờ 1 phút."}, 429)
    user = get_current_user()
    if not user:
        return _json({"ok": False, "error": "Vui lòng đăng nhập DTHub."}, 401)
    db = models.SessionLocal()
    try:
        row = db.get(models.AuthUser, user["id"])
        if row is not None and row.email:
            return _json({"ok": True, "linked": True})
    finally:
        db.close()
    email = str(safe_json_dict(request).get("email") or "").strip().lower()
    return _send_email_code(purpose="link", email=email, user_id=user["id"])


@auth_bp.route("/api/account/link/verify", methods=["POST"])
def api_account_link_verify():
    """Attach the proven email or Telegram identity to the signed-in account."""
    from models_growth_security import ensure_growth_security_tables
    from services.account_linking import link_identity

    if not _same_origin_json():
        return _json({"ok": False, "error": "Yêu cầu không hợp lệ."}, 403)
    if not _check_rate_limit("login_code_verify", 20):
        return _json({"ok": False, "error": "Bạn thao tác quá nhanh, vui lòng thử lại sau."}, 429)
    user = get_current_user()
    if not user:
        return _json({"ok": False, "error": "Vui lòng đăng nhập DTHub."}, 401)
    code = _submitted_code()
    if not code:
        return _json({"ok": False, "code": "format", "error": "Mã gồm đúng 6 chữ số."}, 400)
    ensure_growth_security_tables()
    db = models.SessionLocal()
    try:
        status, row, left = login_challenge.verify_code(
            db, login_challenge.read_cookie(request), code, purpose="link", user_id=user["id"])
        if status != "ok":
            return _code_error(status, left)
        account = db.get(models.AuthUser, user["id"])
        label = "Email" if row.channel == "email" else "Telegram"
        result = link_identity(
            db, account,
            email=row.email if row.channel == "email" else "",
            telegram_id=row.telegram_id if row.channel == "telegram" else "",
        ) if account is not None else "conflict"
        db.commit()
        if result == "conflict":
            resp, http_status = _json({
                "ok": False, "code": "conflict",
                "error": f"{label} này đang gắn với một tài khoản DTHub khác nên không thể liên kết. Vui lòng liên hệ hỗ trợ.",
            }, 409)
        else:
            merged = " Đơn hàng của tài khoản cũ đã được gộp vào đây." if result == "merged" else ""
            resp, http_status = _json({"ok": True, "message": f"Đã liên kết {label}.{merged}"})
        login_challenge.clear_cookie(resp)
        return resp, http_status
    except Exception:
        db.rollback()
        logger.exception("account_link_verify_failed")
        return _json({"ok": False, "error": "Không thể liên kết lúc này. Vui lòng thử lại."}, 503)
    finally:
        db.close()


@auth_bp.route("/api/account/telegram-unlink", methods=["POST"])
def api_account_telegram_unlink():
    """Remove the Telegram identity. The bot and the pet stop answering it at once."""
    from services.account_linking import unlink_telegram

    if not _same_origin_json():
        return _json({"ok": False, "error": "Yêu cầu không hợp lệ."}, 403)
    if not _check_rate_limit("telegram_account_link", 6):
        return _json({"ok": False, "error": "Vui lòng thử lại sau."}, 429)
    user = get_current_user()
    if not user:
        return _json({"ok": False, "error": "Vui lòng đăng nhập DTHub."}, 401)
    if safe_json_dict(request).get("confirm") is not True:
        return _json({"ok": False, "error": "Hãy xác nhận trước khi hủy liên kết."}, 400)
    db = models.SessionLocal()
    try:
        account = db.get(models.AuthUser, user["id"])
        if account is None or not unlink_telegram(db, account):
            db.rollback()
            return _json({"ok": False, "code": "only_login",
                          "error": "Telegram đang là cách đăng nhập duy nhất. Hãy liên kết email trước."}, 409)
        db.commit()
        return _json({"ok": True, "message": "Đã hủy liên kết Telegram."})
    except Exception:
        db.rollback()
        logger.exception("telegram_unlink_failed")
        return _json({"ok": False, "error": "Không thể hủy liên kết lúc này. Vui lòng thử lại."}, 503)
    finally:
        db.close()


@auth_bp.route("/api/account/phone", methods=["POST"])
def api_account_update_phone():
    """C7: Logged-in user self-declares phone (nullable, no OTP, not sole order ownership proof)."""
    if not _check_rate_limit("account_phone", 15):
        return jsonify({"ok": False, "error": "Bạn thao tác quá nhanh, vui lòng thử lại sau."}), 429

    user = get_current_user()
    if not user:
        return jsonify({"ok": False, "error": "Vui lòng đăng nhập trước khi cập nhật số điện thoại."}), 401

    data = safe_json_dict(request)
    phone = normalize_vn_phone(data.get("phone"))
    if phone and not re.fullmatch(r"0[0-9]{8,10}", phone):
        return jsonify({"ok": False, "error": "Số điện thoại chưa đúng định dạng Việt Nam (VD: 09xxxxxxxx)."}), 400

    db = models.SessionLocal()
    try:
        row = db.get(models.AuthUser, user["id"])
        if row is None:
            return jsonify({"ok": False, "error": "Không tìm thấy tài khoản."}), 404
        row.phone = phone or None
        # Explicitly NOT verified via OTP (Item C7)
        row.phone_verified_at = None
        db.commit()
        return jsonify({"ok": True, "phone": row.phone or ""}), 200
    finally:
        db.close()


@event.listens_for(models.Order, "before_insert")
def _attach_logged_in_user_to_new_order(_mapper, _connection, target):
    """C7: Automatically link newly created orders to the authenticated user's session."""
    if getattr(target, "user_id", None):
        return
    if not has_request_context():
        return
    try:
        if (request.path or "").startswith("/admin"):
            return
        if not request.cookies.get(get_session_cookie_name()):
            return
        user = get_current_user()
        if user and user.get("id"):
            target.user_id = str(user["id"])
    except Exception:
        pass

