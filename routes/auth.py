"""Zalo Login OAuth v4 (PKCE S256), Email Magic Link fallback, and Account routes (Item C)."""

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
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from flask import Blueprint, has_request_context, jsonify, make_response, redirect, render_template, request
from sqlalchemy import desc, event
from sqlalchemy.exc import IntegrityError

import models
from services.auth_providers import (
    AuthProviderError,
    DevConsoleProvider,
    ZaloAuthProvider,
    get_email_magic_provider,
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
MAGIC_LINK_TTL_SECONDS = 15 * 60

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


def _app_base_url() -> str:
    env_url = str(os.environ.get("APP_BASE_URL") or "").strip().rstrip("/")
    if env_url:
        return env_url
    return request.url_root.rstrip("/")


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
        email_provider = get_email_magic_provider()
        zalo_provider = ZaloAuthProvider()
        is_prod = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV") == "production")
        resp = make_response(
            render_template(
                "login.html",
                next_path=sanitize_next_path(next_path, "/tai-khoan"),
                error_message=UNIFIED_LOGIN_ERROR,
                error_req_id=req_id,
                is_email_dev_mode=(isinstance(email_provider, DevConsoleProvider) and not is_prod),
                email_magic_enabled=bool(getattr(email_provider, "is_configured", False)),
                zalo_configured=zalo_provider.is_configured,
            )
        )
    else:
        resp = jsonify({"ok": False, "error": UNIFIED_LOGIN_ERROR})
    if clear_pkce:
        _delete_pkce_cookie(resp)
    resp.headers["Cache-Control"] = "no-store"
    return resp, status_code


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
    if err_flag == "cancelled":
        error_message = "Bạn đã hủy cấp quyền đăng nhập Zalo. Bạn có thể thử lại bất kỳ lúc nào."
    elif err_flag:
        error_message = UNIFIED_LOGIN_ERROR

    email_provider = get_email_magic_provider()
    zalo_provider = ZaloAuthProvider()

    is_prod = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV") == "production")
    resp = make_response(
        render_template(
            "login.html",
            next_path=next_path,
            error_message=error_message,
            is_email_dev_mode=(isinstance(email_provider, DevConsoleProvider) and not is_prod),
            email_magic_enabled=bool(getattr(email_provider, "is_configured", False)),
            zalo_configured=zalo_provider.is_configured,
        )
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
    finally:
        db.close()

    resp = make_response(
        render_template(
            "account.html",
            user=user,
            owned_orders=owned_orders,
            phone_matched_orders=phone_matched_orders,
        )
    )
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    return resp


@auth_bp.route("/api/auth/zalo", methods=["GET"])
def api_auth_zalo_start():
    """C1(a): Generate state + PKCE S256, set httpOnly cookie + DB TTL, 302 to Zalo OAuth v4."""
    req_id = secrets.token_hex(6)
    next_path = sanitize_next_path(request.args.get("next"), "/tai-khoan")
    if not _check_rate_limit("auth_zalo_start", 20):
        return _render_auth_error(429, next_path=next_path)

    provider = ZaloAuthProvider()
    state = secrets.token_hex(32)  # 32 random bytes -> 64 hex chars
    code_verifier, code_challenge = _generate_pkce_pair()

    try:
        authorize_url = provider.get_authorize_url(state=state, code_challenge=code_challenge)
    except AuthProviderError as exc:
        logger.warning("zalo_start_failed req_id=%s code=%s", req_id, exc.code)
        return _render_auth_error(503, next_path=next_path)

    db = models.SessionLocal()
    try:
        now = _utc_now()
        db.add(
            models.AuthOAuthPkce(
                state=state,
                code_verifier=code_verifier,
                next_path=next_path,
                created_at=now,
                expires_at=now + timedelta(seconds=PKCE_TTL_SECONDS),
                consumed_at=None,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("zalo_pkce_store_failed req_id=%s", req_id)
        return _render_auth_error(503, next_path=next_path)
    finally:
        db.close()

    resp = redirect(authorize_url, code=302)
    resp.set_cookie(
        PKCE_COOKIE_NAME,
        sign_pkce_cookie(state, code_verifier, next_path),
        max_age=PKCE_TTL_SECONDS,
        httponly=True,
        secure=is_secure_request(request),
        samesite="Lax",
        path="/",
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp


@auth_bp.route("/api/auth/zalo/callback", methods=["GET"])
def api_auth_zalo_callback():
    """C1(b): Verify state (timing-safe), enforce 1-time code/state, exchange server-side, issue session."""
    req_id = secrets.token_hex(6)
    if not _check_rate_limit("auth_zalo_callback", 30):
        return _render_auth_error(429, clear_pkce=True)

    # User cancelled or denied consent on Zalo -> graceful redirect, never 500
    oauth_error = str(request.args.get("error") or request.args.get("error_reason") or "").strip()
    if oauth_error and oauth_error != "0":
        logger.info("zalo_callback_user_denied req_id=%s", req_id)
        resp = redirect("/dang-nhap?error=cancelled", code=302)
        _delete_pkce_cookie(resp)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    code = str(request.args.get("code") or "").strip()
    state = str(request.args.get("state") or "").strip()

    def _fail(status_code: int, err_code: str):
        _emit_route_warn(f"zalo_callback_error req_id={req_id} status={status_code} code={err_code}")
        resp, out_status = _render_auth_error(status_code, clear_pkce=True, req_id=req_id)
        resp.headers["X-Auth-Req-Id"] = req_id
        return resp, out_status

    if not code or not state:
        return _fail(400, "missing_code_or_state")

    # Timing-safe compare across all PKCE cookies (handles Opera/Chromium CHIPS Partitioned + Lax dual-jar collisions)
    raw_pkce_cookies = get_cookie_values(request, PKCE_COOKIE_NAME)
    parsed_cookies = [p for p in (verify_pkce_cookie(v) for v in raw_pkce_cookies) if p is not None]
    if not parsed_cookies:
        return _fail(400, "missing_or_invalid_pkce_cookie")

    matched_cookie = None
    state_bytes = state.encode("utf-8")
    for candidate in reversed(parsed_cookies):
        if hmac.compare_digest(state_bytes, candidate[0].encode("utf-8")):
            matched_cookie = candidate
            break
    if matched_cookie is None:
        return _fail(400, "state_mismatch")

    cookie_state, cookie_verifier, cookie_next = matched_cookie

    db = models.SessionLocal()
    try:
        now = _utc_now()
        pkce_row = db.get(models.AuthOAuthPkce, cookie_state)
        if pkce_row is None or pkce_row.consumed_at is not None:
            return _fail(400, "pkce_state_replayed_or_missing")

        exp = _ensure_aware(pkce_row.expires_at)
        if exp is None or exp <= now:
            db.query(models.AuthOAuthPkce).filter(models.AuthOAuthPkce.state == cookie_state).delete(synchronize_session=False)
            db.commit()
            return _fail(400, "pkce_state_expired")

        if not hmac.compare_digest(pkce_row.code_verifier.encode("utf-8"), cookie_verifier.encode("utf-8")):
            db.query(models.AuthOAuthPkce).filter(models.AuthOAuthPkce.state == cookie_state).delete(synchronize_session=False)
            db.commit()
            return _fail(400, "pkce_verifier_mismatch")

        saved_next_path = pkce_row.next_path or cookie_next

        # Atomically delete temporary PKCE row (Item C1b) AND guard authorization code against replay/concurrency
        code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
        deleted_pkce = (
            db.query(models.AuthOAuthPkce)
            .filter(
                models.AuthOAuthPkce.state == cookie_state,
                models.AuthOAuthPkce.consumed_at.is_(None),
            )
            .delete(synchronize_session=False)
        )
        if deleted_pkce != 1:
            db.rollback()
            return _fail(400, "pkce_state_replayed_or_missing")

        db.add(models.AuthUsedCode(code_hash=code_hash, provider="zalo", used_at=now))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            db.query(models.AuthOAuthPkce).filter(models.AuthOAuthPkce.state == cookie_state).delete(synchronize_session=False)
            db.commit()
            return _fail(400, "code_replay_detected")

        # Opportunistically prune expired temporary PKCE rows
        try:
            db.query(models.AuthOAuthPkce).filter(models.AuthOAuthPkce.expires_at < now).delete(synchronize_session=False)
            db.commit()
        except Exception:
            db.rollback()

        # Server-side token exchange + profile fetch through AuthProvider interface
        provider = ZaloAuthProvider()
        try:
            identity = provider.exchange_code(code=code, code_verifier=cookie_verifier)
        except AuthProviderError as exc:
            return _fail(exc.status_code, exc.code)

        user = upsert_auth_user(db, identity)
        next_target = sanitize_next_path(saved_next_path, "/tai-khoan")
        resp = redirect(next_target, code=302)
        issue_session(db, resp, user, provider="zalo", req=request)
        db.commit()
        _delete_pkce_cookie(resp)
        resp.headers["Cache-Control"] = "no-store"
        return resp
    except Exception as exc:
        db.rollback()
        _emit_route_warn(f"zalo_callback_exception req_id={req_id} exc={type(exc).__name__}")
        return _fail(503, "callback_unexpected_error")
    finally:
        db.close()


@auth_bp.route("/api/auth/magic-link/request", methods=["POST"])
def api_magic_link_request():
    """C5: Email magic link fallback (1-time hashed token, 15 min TTL, NO OTP/SMS)."""
    req_id = secrets.token_hex(6)
    if not _check_rate_limit("magic_link_req", 5):
        return jsonify({"ok": False, "error": "Bạn gửi yêu cầu quá nhanh, vui lòng chờ 1 phút."}), 429

    data = safe_json_dict(request)
    email = str(data.get("email") or "").strip().lower()
    next_path = sanitize_next_path(data.get("next"), "/tai-khoan")

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 254:
        return jsonify({"ok": False, "error": "Địa chỉ email không hợp lệ."}), 400

    provider = get_email_magic_provider()
    if isinstance(provider, DevConsoleProvider) and is_production_runtime():
        resp = jsonify({
            "ok": False,
            "error": "Đăng nhập qua Email tạm thời chưa khả dụng. Vui lòng đăng nhập bằng Zalo.",
        })
        resp.headers["Cache-Control"] = "no-store"
        return resp, 503

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now = _utc_now()

    db = models.SessionLocal()
    try:
        db.add(
            models.AuthMagicLink(
                token_hash=token_hash,
                email=email,
                next_path=next_path,
                created_at=now,
                expires_at=now + timedelta(seconds=MAGIC_LINK_TTL_SECONDS),
                consumed_at=None,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("magic_link_store_failed req_id=%s", req_id)
        return jsonify({"ok": False, "error": UNIFIED_LOGIN_ERROR}), 503
    finally:
        db.close()

    verify_url = f"{_app_base_url()}/api/auth/magic-link/verify?{urlencode({'token': raw_token})}"
    try:
        provider.send_magic_link(email=email, verify_url=verify_url)
    except AuthProviderError as exc:
        logger.warning("magic_link_send_failed req_id=%s code=%s", req_id, exc.code)
        return jsonify({"ok": False, "error": UNIFIED_LOGIN_ERROR}), 503

    payload = {
        "ok": True,
        "message": "Kiểm tra hộp thư của bạn để lấy liên kết đăng nhập. Liên kết chỉ dùng 1 lần và có hiệu lực trong 15 phút.",
    }
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200


@auth_bp.route("/api/auth/magic-link/verify", methods=["GET"])
def api_magic_link_verify():
    """Verify one-time email magic link token, issue shared session, redirect."""
    if not _check_rate_limit("magic_link_verify", 20):
        return jsonify({"ok": False, "error": UNIFIED_LOGIN_ERROR}), 429

    raw_token = str(request.args.get("token") or "").strip()
    if not raw_token or len(raw_token) < 16:
        if _wants_json():
            return jsonify({"ok": False, "error": UNIFIED_LOGIN_ERROR}), 400
        return redirect("/dang-nhap?error=invalid", code=302)

    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    db = models.SessionLocal()
    try:
        now = _utc_now()
        row = db.get(models.AuthMagicLink, token_hash)
        if row is None or row.consumed_at is not None:
            if _wants_json():
                return jsonify({"ok": False, "error": UNIFIED_LOGIN_ERROR}), 400
            return redirect("/dang-nhap?error=invalid", code=302)

        exp = _ensure_aware(row.expires_at)
        if exp is None or exp <= now:
            row.consumed_at = now
            db.commit()
            if _wants_json():
                return jsonify({"ok": False, "error": UNIFIED_LOGIN_ERROR}), 400
            return redirect("/dang-nhap?error=invalid", code=302)

        # Atomically consume one-time magic link token (prevents concurrent double-use TOCTOU)
        updated = (
            db.query(models.AuthMagicLink)
            .filter(
                models.AuthMagicLink.token_hash == token_hash,
                models.AuthMagicLink.consumed_at.is_(None),
            )
            .update({models.AuthMagicLink.consumed_at: now}, synchronize_session=False)
        )
        if updated != 1:
            db.rollback()
            if _wants_json():
                return jsonify({"ok": False, "error": UNIFIED_LOGIN_ERROR}), 400
            return redirect("/dang-nhap?error=invalid", code=302)

        provider = get_email_magic_provider()
        identity = provider.exchange_code(raw_token, row.email)
        user = upsert_auth_user(db, identity)
        next_target = sanitize_next_path(row.next_path, "/tai-khoan")
        resp = redirect(next_target, code=302)
        issue_session(db, resp, user, provider="email", req=request)
        db.commit()
        resp.headers["Cache-Control"] = "no-store"
        return resp
    except Exception:
        db.rollback()
        return jsonify({"ok": False, "error": UNIFIED_LOGIN_ERROR}), 503
    finally:
        db.close()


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
        resp.delete_cookie(LOOKUP_COOKIE_NAME, path="/", samesite="Lax")
        db.commit()
        resp.headers["Cache-Control"] = "no-store"
        return resp, 200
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

