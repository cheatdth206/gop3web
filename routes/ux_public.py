"""Public UX API routes: live trust stats and 3-step top-up quote validation."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, request

import models
from config_manager import config_manager
from services.auth_providers import AuthIdentity
from services.auth_session import is_secure_request, upsert_auth_user
from services.web_wallet_auth import (
    CHALLENGE_COOKIE, LINK_TTL_SECONDS, challenge_id, new_challenge,
    verify_wallet_link_code, wallet_auth_configured, wallet_secret,
    get_wallet_session_user, issue_wallet_session, clear_wallet_session,
)
from sqlalchemy.exc import IntegrityError
from utils import format_currency_vnd
from services.trust_stats import get_trust_stats
from validation import safe_json_dict, parse_strict_int_bounded, validate_required_vn_zalo

ux_public_bp = Blueprint("ux_public_bp", __name__)

logger = logging.getLogger(__name__)

TOPUP_MIN_VND = 10_000
TOPUP_MAX_VND = 50_000_000
ALLOWED_METHODS = {
    "vietqr": "Chuyển khoản VietQR tự động 24/7",
    "zalopay": "Ví ZaloPay",
    "bank": "Chuyển khoản ngân hàng nội địa",
}

_RL_LOCK = threading.Lock()
_RL_BUCKETS: dict[str, list[float]] = {}


def _rate_limit_ok(scope: str, limit: int, window_sec: float = 60.0) -> bool:
    from routes.orders import get_client_ip
    ip = get_client_ip()
    key = f"{scope}:{ip}"
    now = time.monotonic()
    cutoff = now - window_sec
    with _RL_LOCK:
        if len(_RL_BUCKETS) > 2048:
            for k in [bk for bk, ts in _RL_BUCKETS.items() if not ts or ts[-1] <= cutoff]:
                _RL_BUCKETS.pop(k, None)
        hist = [t for t in _RL_BUCKETS.get(key, []) if t > cutoff]
        if len(hist) >= limit:
            _RL_BUCKETS[key] = hist
            return False
        hist.append(now)
        _RL_BUCKETS[key] = hist
        return True



@ux_public_bp.route("/api/public/trust-stats", methods=["GET"])
def api_public_trust_stats():
    if not _rate_limit_ok("trust_stats", 60):
        return jsonify({"ok": False, "error": "Bạn thao tác quá nhanh, vui lòng thử lại sau ít phút."}), 429
    cfg = config_manager.load_config()
    stats = get_trust_stats(cfg)
    return jsonify({"ok": True, "stats": stats}), 200


def _wallet_json(payload, status=200):
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    resp.headers["Vary"] = "Cookie"
    return resp, status


def _same_site_json():
    if not request.is_json or request.headers.get("Sec-Fetch-Site") == "cross-site":
        return False
    origin = request.headers.get("Origin")
    if not origin:
        return True
    try:
        parsed = urlsplit(origin)
        return parsed.scheme in ("http", "https") and parsed.netloc.lower() == request.host.lower()
    except ValueError:
        return False


def _wallet_context():
    """Resolve identity ONLY from a verified Telegram session and matching ledger wallet."""
    if not wallet_auth_configured():
        return None, None, ("TOPUP_UNAVAILABLE", "Nạp tiền web đang tạm gián đoạn. Vui lòng thử lại sau.", 503)
    db = models.SessionLocal()
    try:
        user = get_wallet_session_user(db, request)
        cid = str(user.telegram_id or "") if user is not None else ""
        if not re.fullmatch(r"[1-9][0-9]{0,18}", cid):
            db.close()
            return None, None, ("TOPUP_WALLET_LINK_REQUIRED", "Vui lòng xác thực chủ ví Telegram trước khi nạp tiền.", 409)
        wallet = db.query(models.TelegramWalletUser).filter_by(chat_id=cid).first()
        if wallet is None or wallet.is_banned:
            db.close()
            return None, None, ("TOPUP_WALLET_UNAVAILABLE", "Ví chưa được mở hoặc đang bị hạn chế. Vui lòng liên hệ hỗ trợ.", 403)
        return db, wallet, None
    except Exception:
        db.close()
        logger.warning("web_wallet_context_failed")
        return None, None, ("TOPUP_UNAVAILABLE", "Không thể kiểm tra ví. Vui lòng thử lại sau.", 503)


def _wallet_error(error):
    code, message, status = error
    return _wallet_json({"ok": False, "code": code, "error": message}, status)


def _wallet_binding(wallet):
    return hmac.new(wallet_secret(), ("topup-wallet-v1:" + str(wallet.chat_id)).encode("utf-8"), hashlib.sha256).hexdigest()


@ux_public_bp.route("/api/topup/wallet", methods=["GET"])
def api_topup_wallet():
    db, wallet, error = _wallet_context()
    if error:
        code, message, status = error
        return _wallet_json({"ok": True, "ready": False, "code": code, "message": message}, 200 if status == 409 else status)
    try:
        return _wallet_json({"ok": True, "ready": True, "wallet_label": str(wallet.full_name or wallet.username or "Ví Telegram")[:160], "wallet_suffix": str(wallet.chat_id)[-4:], "wallet_binding": _wallet_binding(wallet)})
    finally:
        db.close()


@ux_public_bp.route("/api/topup/wallet-link", methods=["POST"])
def api_topup_wallet_link():
    if not _same_site_json():
        return _wallet_json({"ok": False, "error": "Yêu cầu xác thực không hợp lệ."}, 403)
    if not wallet_auth_configured():
        return _wallet_json({"ok": False, "error": "Xác thực ví web đang tạm gián đoạn."}, 503)
    if not _rate_limit_ok("wallet_link", 8):
        return _wallet_json({"ok": False, "error": "Thao tác quá nhanh, vui lòng thử lại sau."}, 429)
    try:
        from services.telegram_customer_service import get_customer_bot_username
        bot = str(get_customer_bot_username() or "").strip().lstrip("@")
    except Exception:
        return _wallet_json({"ok": False, "error": "Bot xác thực đang tạm gián đoạn."}, 503)
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", bot):
        return _wallet_json({"ok": False, "error": "Bot xác thực chưa được cấu hình."}, 503)
    raw = new_challenge()
    resp, status = _wallet_json({"ok": True, "bot_url": f"https://t.me/{bot}?start=webnap_{challenge_id(raw)}", "expires_in": LINK_TTL_SECONDS})
    resp.set_cookie(CHALLENGE_COOKIE, raw, max_age=LINK_TTL_SECONDS, httponly=True, secure=is_secure_request(request), samesite="Lax", path="/api/topup/")
    return resp, status


@ux_public_bp.route("/api/topup/wallet-link/verify", methods=["POST"])
def api_topup_wallet_link_verify():
    if not _same_site_json():
        return _wallet_json({"ok": False, "error": "Yêu cầu xác thực không hợp lệ."}, 403)
    if not _rate_limit_ok("wallet_link_verify", 12):
        return _wallet_json({"ok": False, "error": "Thao tác quá nhanh, vui lòng thử lại sau."}, 429)
    code = safe_json_dict(request).get("code")
    code = code.strip() if isinstance(code, str) else ""
    raw_challenge = request.cookies.get(CHALLENGE_COOKIE, "")
    cid = verify_wallet_link_code(code, raw_challenge)
    if not cid:
        return _wallet_json({"ok": False, "error": "Mã xác thực sai, hết hạn hoặc không thuộc trình duyệt này. Hãy tạo mã mới."}, 401)
    db = models.SessionLocal()
    now = datetime.now(timezone.utc)
    try:
        wallet = db.query(models.TelegramWalletUser).filter_by(chat_id=cid).first()
        if wallet is None or wallet.is_banned:
            return _wallet_json({"ok": False, "error": "Ví không khả dụng. Vui lòng liên hệ hỗ trợ."}, 403)
        # Unique hash consumes the bot-issued credential in the same transaction as session issuance.
        code_hash = hashlib.sha256(("web-wallet:" + challenge_id(raw_challenge)).encode("ascii")).hexdigest()
        db.add(models.AuthUsedCode(code_hash=code_hash, provider="wallet_link", used_at=now))
        db.flush()
        user = upsert_auth_user(db, AuthIdentity(provider="telegram", external_id=cid, display_name=str(wallet.full_name or wallet.username or "Khách Telegram")[:160]))
        resp, status = _wallet_json({"ok": True, "ready": True})
        issue_wallet_session(db, resp, user, request)
        db.commit()
        resp.delete_cookie(CHALLENGE_COOKIE, path="/api/topup/")
        return resp, status
    except IntegrityError:
        db.rollback()
        return _wallet_json({"ok": False, "error": "Mã xác thực đã được sử dụng. Hãy tạo mã mới."}, 409)
    except Exception:
        db.rollback()
        logger.warning("web_wallet_link_verify_failed")
        return _wallet_json({"ok": False, "error": "Không thể xác thực ví lúc này. Vui lòng thử lại."}, 503)
    finally:
        db.close()


@ux_public_bp.route("/api/topup/wallet/logout", methods=["POST"])
def api_topup_wallet_logout():
    if not _same_site_json():
        return _wallet_json({"ok": False, "error": "Yêu cầu không hợp lệ."}, 403)
    db = models.SessionLocal()
    try:
        resp, status = _wallet_json({"ok": True})
        clear_wallet_session(db, resp, request)
        db.commit()
        return resp, status
    except Exception:
        db.rollback()
        return _wallet_json({"ok": False, "error": "Chưa thể ngắt ví. Vui lòng thử lại."}, 503)
    finally:
        db.close()


@ux_public_bp.route("/api/topup/status", methods=["GET"])
def api_topup_status():
    ref = str(request.args.get("ref_code") or "").strip().upper()
    if not re.fullmatch(r"NAP[A-F0-9]{8}", ref):
        return _wallet_json({"ok": False, "error": "Mã nạp không hợp lệ."}, 400)
    db, wallet, error = _wallet_context()
    if error:
        return _wallet_error(error)
    try:
        tx = db.query(models.TelegramWalletTx).filter_by(tx_code=ref, chat_id=wallet.chat_id, tx_type="deposit_vietqr").first()
        if tx is None:
            return _wallet_json({"ok": False, "error": "Không tìm thấy mã nạp thuộc ví đã xác thực."}, 404)
        return _wallet_json({"ok": True, "status": str(tx.status), "amount_formatted": format_currency_vnd(tx.amount_vnd)})
    finally:
        db.close()


@ux_public_bp.route("/api/topup/quote", methods=["POST"])
def api_topup_quote():
    """Validate 3-step top-up payload server-side and return VietQR transfer details."""
    if not _same_site_json():
        return _wallet_json({"ok": False, "error": "Yêu cầu nạp tiền không hợp lệ."}, 403)
    if not _rate_limit_ok("topup_quote", 20):
        return jsonify({"ok": False, "error": "Bạn tạo yêu cầu quá nhanh, vui lòng chờ 1 phút rồi thử lại."}), 429

    data = safe_json_dict(request)
    valid_amount, amount, amount_error = parse_strict_int_bounded(
        data.get("amount"), min_v=TOPUP_MIN_VND, max_v=TOPUP_MAX_VND,
        label="Số tiền nạp", allow_formatted=True,
    )
    if not valid_amount:
        return jsonify({"ok": False, "error": amount_error}), 400

    method = str(data.get("method") or "").strip().lower()
    if method not in ALLOWED_METHODS:
        return jsonify({"ok": False, "error": "Vui lòng chọn phương thức thanh toán hợp lệ."}), 400

    raw_contact = data.get("contact")
    if raw_contact not in (None, ""):
        contact, contact_error = validate_required_vn_zalo(raw_contact)
        if contact_error:
            return jsonify({"ok": False, "error": contact_error}), 400

    db, wallet, error = _wallet_context()
    if error:
        return _wallet_error(error)
    try:
        binding = data.get("wallet_binding")
        if not isinstance(binding, str) or not hmac.compare_digest(binding, _wallet_binding(wallet)):
            return _wallet_json({"ok": False, "code": "TOPUP_WALLET_CHANGED", "error": "Phiên ví đã thay đổi. Vui lòng kiểm tra lại ví trước khi tạo mã nạp."}, 409)
        from services.tg_shop_wallet_service import create_vietqr_deposit_request
        dep = create_vietqr_deposit_request(str(wallet.chat_id), amount, db=db)
        # Return a payable code only after its pending ledger row has been committed.
        ref = str(dep.get("tx_code") or "")
        qr = str(dep.get("qr_url") or "")
        safe_qr = qr.startswith("data:image/png;base64,") or (
            qr.startswith("https://img.vietqr.io/image/") and bool(str(dep.get("account_number") or "").strip())
        )
        if not dep.get("ok") or not re.fullmatch(r"NAP[A-F0-9]{8}", ref) or not safe_qr:
            db.rollback()
            return _wallet_json({"ok": False, "error": "Chưa thể tạo mã VietQR đối soát. Vui lòng thử lại sau."}, 503)
        cid = str(wallet.chat_id)
        label = str(wallet.full_name or wallet.username or "Ví Telegram")[:160]
        db.commit()
        row = db.query(models.TelegramWalletTx).filter_by(tx_code=ref, chat_id=cid, tx_type="deposit_vietqr").first()
        if row is None or row.status != "pending" or int(row.amount_vnd) != amount:
            logger.warning("web_wallet_quote_not_persisted")
            return _wallet_json({"ok": False, "error": "Chưa thể xác nhận mã nạp trong sổ cái. Không chuyển khoản, vui lòng thử lại."}, 503)
        return _wallet_json({"ok": True, "quote": {
            "ref_code": ref, "qr_url": qr, "amount_formatted": format_currency_vnd(amount),
            "method_label": ALLOWED_METHODS[method], "wallet_label": label,
        }})
    except Exception:
        db.rollback()
        logger.warning("web_wallet_quote_failed")
        return _wallet_json({"ok": False, "error": "Không thể tạo mã nạp lúc này. Vui lòng thử lại sau."}, 503)
    finally:
        db.close()
