import os
import re
import sys
import html
import hmac
import hashlib
import importlib
import math
import time
import json
import socket
import secrets
import ipaddress
import urllib.parse
import threading
from datetime import datetime, timedelta, timezone
VN_TZ = timezone(timedelta(hours=7))
import requests
from flask import Blueprint, request, jsonify, make_response, send_file, current_app, render_template, redirect, Response, session, has_request_context
from config_manager import config_manager, payment_default
import models
from utils import (
    now_gmt7, format_currency_vnd, round_price_vnd, generate_order_id,
    clean_locket_username, extract_invite_code, clean_mxh_link, mask_phone,
    normalize_phone_vn, extract_social_uid, generate_signed_url,
    verify_hmac_download_token, generate_hmac_video_token,
    verify_hmac_video_token, format_datetime_vn,
    classify_order_service_type, is_locket_order_classification,
    is_sale_campaign_active, apply_vip_discount_vnd,
    resolve_locket_package_pricing, validate_locket_order_package, compute_mxh_unit_and_total,
    validate_mxh_link_platform, check_upstream_balance_guard, is_safe_mxh_target,
    has_dangerous_url_scheme as _has_dangerous_url_scheme, MIN_VIETQR_AMOUNT, apply_vietqr_minimum,
)
from validation import (
    safe_json_dict,
    safe_str,
    safe_int,
    parse_strict_int_bounded,
    safe_float,
    safe_amount,
    is_safe_public_http_url,
    _is_ip_blocked,
    resolve_trusted_public_base_url,
    validate_required_vn_zalo,
    build_zalo_error_payload,
    is_safe_avatar_proxy_url,
    validate_premium_target,
)
from services.telegram_bot import notify_new_order
from services.bank import create_zalopay_qr, fetch_and_sync_zalopay_bank
from services.cache_headers import set_no_store
from services.partners import get_autonanh_service_status
from services import link_doctor

_ORIG_REQUESTS_GET = requests.get
_ORIG_SOCKET_GETADDRINFO = socket.getaddrinfo

orders_bp = Blueprint("orders_bp", __name__)

_VIP_PRIVATE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "private_assets",
    "vip",
)


def _resolve_private_vip_file(*parts: str):
    """Resolve an asset strictly inside private_assets/vip/ (never static/ or outside)."""
    root = os.path.realpath(_VIP_PRIVATE_DIR)
    candidate = os.path.realpath(os.path.join(root, *parts))
    if candidate != root and candidate.startswith(root + os.sep) and os.path.isfile(candidate):
        return candidate
    return None

# In-memory IP rate limiter for order creation: max 5 orders / 60 seconds / IP
_order_ip_tracker = {}
_order_ip_lock = threading.Lock()

_PUBLIC_PARTNER_NOISE_RE = re.compile(
    r"\b(?:autonhanh|auto\s*nhanh|tangtim|tang\s*tim|tikwm|thueapibank|followhot|postlike)(?:\.[a-z0-9-]+)?\b",
    re.IGNORECASE,
)


def _sanitize_optional_http_url(raw_val) -> str:
    val = safe_str(raw_val, max_len=500)
    if not val:
        return ""
    if not val.lower().startswith(("http://", "https://")):
        return ""
    if any(ch in val for ch in ('"', "'", "<", ">", "`", " ", "\t", "\r", "\n")):
        return ""
    return val


def _atomic_expire_pending_order(db, order_id: str, allowed_statuses=("PENDING",)) -> bool:
    """Atomically transition a PENDING/WAITING_PAYMENT order to EXPIRED without clobbering concurrent PAID."""
    upd = (
        db.query(models.Order)
        .filter(
            models.Order.order_id == order_id,
            models.Order.status.in_(tuple(allowed_statuses)),
        )
        .update(
            {"status": "EXPIRED", "updated_at": now_gmt7()},
            synchronize_session=False,
        )
    )
    return bool(upd and upd > 0)

# In-memory rate limiter for Locket existing-order phone verification
_locket_verify_fail_tracker = {}
_locket_verify_lock = threading.Lock()
_LOCKET_VERIFY_MAX_FAILS = 8
_LOCKET_VERIFY_WINDOW_SEC = 300

# Global throttle: at most one bank sync every 3s across ALL payment-check polls
_BANK_SYNC_MIN_INTERVAL = 12
_last_payment_check_sync_ts = 0
_payment_check_sync_lock = threading.Lock()

_PARTNER_PROGRESS_SYNC_COOLDOWN = 60
_partner_progress_sync_ts = {}
_partner_progress_sync_lock = threading.Lock()


def _should_sync_partner_progress(sync_key: str, cooldown_seconds: float = _PARTNER_PROGRESS_SYNC_COOLDOWN) -> bool:
    """Throttle upstream partner progress sync for PROCESSING orders (max once per 60s)."""
    key = str(sync_key or "").strip().upper()
    if not key:
        return False
    now_ts = time.monotonic()
    with _partner_progress_sync_lock:
        last_ts = _partner_progress_sync_ts.get(key, 0.0)
        if last_ts > 0.0 and (now_ts - last_ts) < cooldown_seconds:
            return False
        _partner_progress_sync_ts[key] = now_ts
        if len(_partner_progress_sync_ts) > 512:
            cutoff = now_ts - max(cooldown_seconds * 2.0, 120.0)
            stale = [k for k, v in _partner_progress_sync_ts.items() if v < cutoff]
            for k in stale:
                _partner_progress_sync_ts.pop(k, None)
        return True


def _create_payment_qr_details(amount, order_id, bank_id, bank_name, account_number, account_name):
    try:
        details = create_zalopay_qr(amount, order_id)
    except Exception as exc:
        try:
            current_app.logger.warning("ThueAPIBank ZaloPay QR generation failed for %s: %s", order_id, exc)
        except RuntimeError:
            import logging
            logging.getLogger(__name__).warning("ThueAPIBank ZaloPay QR generation failed for %s: %s", order_id, exc)
        params = urllib.parse.urlencode({
            "amount": amount,
            "addInfo": order_id,
            "accountName": account_name
        })
        details = {
            "qr_url": f"https://img.vietqr.io/image/{bank_id}-{account_number}-compact2.png?{params}",
            "bank_name": "",
            "bank_number": "",
            "bank_holder_name": ""
        }

    return {
        **details,
        "bank_name": details.get("bank_name") or bank_name,
        "bank_number": details.get("bank_number") or account_number,
        "bank_holder_name": details.get("bank_holder_name") or account_name
    }


def get_client_ip():
    """
    Lấy IP thật chống giả mạo header:
    - Trên Vercel (`VERCEL=1`): chỉ tin cậy `X-Vercel-Forwarded-For` do Edge của Vercel gắn (fallback `remote_addr`).
      Tuyệt đối KHÔNG tin `CF-Connecting-IP` hoặc phần tử đầu `X-Forwarded-For` do client tự bịa.
    - Ngoài Vercel: dùng `request.remote_addr`, chỉ đọc `X-Forwarded-For` (phần tử bên phải không thuộc proxy)
      nếu `remote_addr` nằm trong biến môi trường `TRUSTED_PROXY_IPS`.
    """
    remote_ip = str(request.remote_addr or "").strip() or "127.0.0.1"
    if os.environ.get("VERCEL") == "1":
        xvff = str(request.headers.get("X-Vercel-Forwarded-For") or "").strip()
        if xvff:
            parts = [p.strip() for p in xvff.split(",") if p.strip()]
            if parts:
                return parts[-1]
        return remote_ip

    trusted_raw = str(os.environ.get("TRUSTED_PROXY_IPS") or "").strip()
    if trusted_raw:
        trusted_set = {p.strip() for p in trusted_raw.split(",") if p.strip()}
        if remote_ip in trusted_set:
            xff = str(request.headers.get("X-Forwarded-For") or "").strip()
            if xff:
                parts = [p.strip() for p in xff.split(",") if p.strip()]
                for ip_candidate in reversed(parts):
                    if ip_candidate not in trusted_set:
                        return ip_candidate
                if parts:
                    return parts[-1]
    return remote_ip

_PRIVACY_CONSENT_REQUIRED_MSG = (
    "Vui lòng xác nhận đồng ý với Chính sách Quyền riêng tư & Điều khoản Dịch vụ trước khi đặt đơn."
)

_VALID_GIFT_CARD_THEMES = frozenset({"birthday", "confess", "apology", "bestie"})


def _check_firewall_guard(ip: str = "", phone: str = "", target: str = "", db=None) -> tuple[bool, str]:
    """Safely invoke `services.firewall_service.check_firewall_block` across all order/giftcode paths."""
    fw_mod = sys.modules.get("services.firewall_service")
    if fw_mod is None:
        try:
            fw_mod = importlib.import_module("services.firewall_service")
        except Exception:
            fw_mod = None
    check_fn = getattr(fw_mod, "check_firewall_block", None) if fw_mod is not None else None
    if not callable(check_fn):
        return False, ""
    try:
        blocked, reason, _matched = check_fn(ip=ip, phone=phone, target=target, db=db)
        if blocked:
            return True, str(reason or "Yêu cầu bị chặn bởi tường lửa bảo vệ hệ thống.")
    except Exception as exc:
        try:
            current_app.logger.warning("[firewall guard warning] %s", exc)
        except RuntimeError:
            pass
    return False, ""


def _build_firewall_block_response(reason_msg: str):
    msg = str(reason_msg or "Yêu cầu bị chặn bởi tường lửa bảo vệ hệ thống.").strip()
    return jsonify({
        "ok": False,
        "success": False,
        "blocked": True,
        "code": "FIREWALL_BLOCKED",
        "msg": msg,
        "error": msg,
    }), 403


def _parse_gift_3d_options(src) -> dict:
    """Parse optional 3D Gift card fields (theme, music box, riddle, unlock_at) safely."""
    if not isinstance(src, dict):
        return {
            "card_theme": "birthday",
            "music_box_enabled": True,
            "riddle_question": "",
            "riddle_answer_hash": "",
            "unlock_at": None,
        }
    raw_theme = safe_str(
        src.get("card_theme") if src.get("card_theme") is not None else src.get("gift_theme"),
        max_len=32,
    ).lower()
    card_theme = raw_theme if raw_theme in _VALID_GIFT_CARD_THEMES else "birthday"

    raw_music = (
        src.get("music_box_enabled")
        if src.get("music_box_enabled") is not None
        else src.get("gift_music")
    )
    if raw_music is None:
        music_box_enabled = True
    elif isinstance(raw_music, bool):
        music_box_enabled = raw_music
    elif isinstance(raw_music, (int, float)):
        music_box_enabled = bool(raw_music)
    elif isinstance(raw_music, str):
        music_box_enabled = raw_music.strip().lower() not in ("false", "0", "no", "off", "")
    else:
        music_box_enabled = True

    riddle_question = safe_str(
        src.get("riddle_question") if src.get("riddle_question") is not None else src.get("gift_riddle_q"),
        max_len=200,
    )
    raw_riddle_answer = safe_str(
        src.get("riddle_answer")
        if src.get("riddle_answer") is not None
        else (src.get("gift_riddle_a") if src.get("gift_riddle_a") is not None else src.get("answer")),
        max_len=200,
    )
    riddle_answer_hash = (
        models.hash_gift_riddle_answer(raw_riddle_answer)
        if raw_riddle_answer and hasattr(models, "hash_gift_riddle_answer")
        else ""
    )

    raw_unlock = src.get("unlock_at") if src.get("unlock_at") not in (None, "") else src.get("gift_unlock_at")
    unlock_at = None
    if raw_unlock not in (None, ""):
        unlock_at = models._parse_dt_vn(raw_unlock) if hasattr(models, "_parse_dt_vn") else None

    return {
        "card_theme": card_theme,
        "music_box_enabled": bool(music_box_enabled),
        "riddle_question": riddle_question,
        "riddle_answer_hash": riddle_answer_hash,
        "unlock_at": unlock_at,
    }


def _extract_raw_order_target(payload: dict) -> str:
    if not isinstance(payload, dict):
        return ""
    for key in ("target", "uid", "username", "target_user", "link", "code", "invite_code", "email", "account"):
        val = safe_str(payload.get(key), max_len=500)
        if val and val.upper() != "GIFT_PENDING":
            return val
    return ""


def is_privacy_consent_explicitly_rejected(data: dict) -> bool:
    """Require explicit affirmative consent; omission, null and arbitrary values are not consent."""
    return not isinstance(data, dict) or data.get("privacy_consent") is not True


def build_privacy_consent_error_payload() -> dict:
    return {
        "ok": False,
        "success": False,
        "code": "PRIVACY_CONSENT_REQUIRED",
        "msg": _PRIVACY_CONSENT_REQUIRED_MSG,
        "message": _PRIVACY_CONSENT_REQUIRED_MSG,
        "error": _PRIVACY_CONSENT_REQUIRED_MSG,
    }


_polling_ip_lock = threading.Lock()
_polling_ip_tracker: dict[str, list[float]] = {}
_POLLING_MAX_PER_MIN = 45


def reset_payment_polling_rate_limit():
    with _polling_ip_lock:
        _polling_ip_tracker.clear()


def check_payment_polling_rate_limit(client_ip: str) -> bool:
    """Rate limit QR/payment status polling per IP (max 45 req/min) to protect upstream bank API."""
    key = str(client_ip or "127.0.0.1").strip() or "127.0.0.1"
    now_ts = time.monotonic()
    cutoff = now_ts - 60.0
    with _polling_ip_lock:
        if len(_polling_ip_tracker) > 2048:
            stale = [k for k, v in _polling_ip_tracker.items() if not v or v[-1] <= cutoff]
            for k in stale:
                _polling_ip_tracker.pop(k, None)
        hist = [t for t in _polling_ip_tracker.get(key, []) if t > cutoff]
        if len(hist) >= _POLLING_MAX_PER_MIN:
            _polling_ip_tracker[key] = hist
            return False
        hist.append(now_ts)
        _polling_ip_tracker[key] = hist
        return True


def check_order_rate_limit(client_ip):
    """Giới hạn tối đa 5 đơn/phút/IP (thread-safe, bounded memory)."""
    now_ts = time.time()
    with _order_ip_lock:
        if len(_order_ip_tracker) > 2048:
            stale = [k for k, v in _order_ip_tracker.items() if not v or (now_ts - v[-1]) >= 60]
            for k in stale:
                _order_ip_tracker.pop(k, None)
        history = _order_ip_tracker.get(client_ip, [])
        # Keep timestamps within 60 seconds
        history = [t for t in history if now_ts - t < 60]
        if len(history) >= 5:
            _order_ip_tracker[client_ip] = history
            return False
        history.append(now_ts)
        _order_ip_tracker[client_ip] = history
        return True

def verify_turnstile(token, client_ip):
    """
    Xác thực Cloudflare Turnstile token (fail-closed khi đã cấu hình secret).
    Nếu hệ thống chưa cấu hình secret key, bỏ qua an toàn (return True).
    """
    cfg = config_manager.load_config() or {}
    sec_cfg = cfg.get("security") if isinstance(cfg.get("security"), dict) else {}
    secret = str(os.environ.get("CF_TURNSTILE_SECRET_KEY") or sec_cfg.get("cf_turnstile_secret") or "").strip()
    if not secret:
        return True
    tok = safe_str(token, max_len=2048, default="")
    if not tok:
        return False
    try:
        resp = requests.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data={
                "secret": secret,
                "response": tok,
                "remoteip": client_ip
            },
            timeout=4
        )
        if resp.status_code != 200:
            return False
        from services.partner_http import safe_parse_json_response
        ok_j, data, _ = safe_parse_json_response(
            resp,
            partner_name="Turnstile",
            url="https://challenges.cloudflare.com/turnstile/v0/siteverify",
            secret_values=(secret,),
        )
        return bool(ok_j and isinstance(data, dict) and data.get("success", False))
    except Exception as e:
        print(f"[verify_turnstile Warning] {e}")
        return False

_SERVICE_MAINTENANCE_DEFAULTS = {
    "premium": "Chợ Dịch Vụ Premium hiện đang tạm đóng để bảo trì.",
    "chungsuc": "Dịch vụ Chung Sức Liên Quân hiện đang tạm ngưng nhận đơn.",
    "locket": "Dịch vụ Locket Gold hiện đang tạm ngưng nhận đơn.",
    "mxh": "Dịch vụ Mạng Xã Hội hiện đang tạm ngưng nhận đơn.",
    "hotlike": "Dịch vụ Tăng Hot Liên Quân hiện đang tạm bảo trì.",
}


def check_service_active(service_key):
    key_norm = str(service_key or "").strip().lower()
    default_msg = _SERVICE_MAINTENANCE_DEFAULTS.get(key_norm, f"Dịch vụ {key_norm.upper()} đang tạm bảo trì.")
    db = models.SessionLocal()
    try:
        cfg_row = db.query(models.ServiceConfig).filter_by(service_key=key_norm).first()
        if cfg_row and (not getattr(cfg_row, "is_active", True)
                        or str(getattr(cfg_row, "status_state", "") or "").upper() == "MAINTENANCE"):
            return False, getattr(cfg_row, "maintenance_msg", None) or default_msg
    finally:
        db.close()

    try:
        live_cfg = config_manager.load_config() or {}
        svc_enabled = live_cfg.get("services_enabled")
        if isinstance(svc_enabled, dict) and svc_enabled.get(key_norm) is False:
            return False, default_msg
    except Exception:
        pass
    return True, None

_MAX_SAFE_START_COUNT = 10_000_000_000


def _resolve_telegram_order_links(order_id: str) -> tuple[str, str]:
    """Return safe `(https://t.me/<bot>?start=..., start_param)` HTTPS deep-links only."""
    oid_clean = str(order_id or "").strip()
    tg_link_url = ""
    tg_start_param = ""
    try:
        from services.telegram_customer_service import (
            build_telegram_order_deeplink,
            build_telegram_order_start_param,
        )
        tg_link_url = str(build_telegram_order_deeplink(oid_clean) or "").strip()
        tg_start_param = str(build_telegram_order_start_param(oid_clean) or "").strip()
    except Exception:
        pass
    if not tg_start_param:
        try:
            from services.telegram_bot import build_telegram_start_param
            tg_start_param = str(build_telegram_start_param(oid_clean) or "").strip()
        except Exception:
            tg_start_param = f"order_{oid_clean}" if oid_clean else "web"
    if not tg_link_url or not tg_link_url.lower().startswith("https://t.me/"):
        bot_user = "huonglyai_bot"
        try:
            from services.telegram_customer_service import get_customer_bot_username
            bot_user = str(get_customer_bot_username() or "").strip().lstrip("@") or "huonglyai_bot"
        except Exception:
            bot_user = "huonglyai_bot"
        safe_param = urllib.parse.quote(tg_start_param or "web", safe="")
        tg_link_url = f"https://t.me/{bot_user}?start={safe_param}"
    return tg_link_url, tg_start_param


def _parse_safe_start_count(raw_val) -> int | None:
    """Parse an optional start_count / initial metric into a non-negative integer; return None if absent/invalid."""
    if raw_val is None or isinstance(raw_val, (bool, dict, list, tuple, set)):
        return None
    if isinstance(raw_val, int):
        return max(0, min(_MAX_SAFE_START_COUNT, raw_val))
    if isinstance(raw_val, float):
        if not math.isfinite(raw_val):
            return None
        return max(0, min(_MAX_SAFE_START_COUNT, int(raw_val)))
    txt = str(raw_val).strip()
    if not txt or len(txt) > 32:
        return None
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", txt):
        txt = re.sub(r"[.,]", "", txt)
    else:
        txt = re.sub(r"[\s_]", "", txt)
    if re.fullmatch(r"[+-]?\d+", txt):
        try:
            return max(0, min(_MAX_SAFE_START_COUNT, int(txt)))
        except (TypeError, ValueError):
            return None
    try:
        f_val = float(txt.replace(",", ""))
        if not math.isfinite(f_val):
            return None
        return max(0, min(_MAX_SAFE_START_COUNT, int(f_val)))
    except (TypeError, ValueError):
        return None


def _resolve_initial_start_count(
    payload: dict | None,
    *,
    service_type: str = "",
    uid: str = "",
    service_key: str = "",
) -> int | None:
    """
    Resolve initial start_count safely from request payload or in-memory UID check cache.
    NEVER performs outbound HTTP calls and clamps integers >= 0.
    """
    if isinstance(payload, dict):
        for key in ("start_count", "initial_count", "current_hot", "initial_metric", "before_count"):
            if key in payload and payload.get(key) is not None and payload.get(key) != "":
                parsed = _parse_safe_start_count(payload.get(key))
                if parsed is not None:
                    return parsed
        metrics = payload.get("metrics") or payload.get("initial_metrics")
        if isinstance(metrics, dict):
            for key in ("start_count", "current_hot", "followers", "likes", "views", "count"):
                if key in metrics and metrics.get(key) is not None and metrics.get(key) != "":
                    parsed = _parse_safe_start_count(metrics.get(key))
                    if parsed is not None:
                        return parsed

    stype_l = str(service_type or "").strip().lower()
    clean_uid = str(uid or "").strip()
    if stype_l == "hotlike" and clean_uid and clean_uid.isdigit():
        mode = str(service_key or "moment").strip().lower()
        if mode not in ("fire", "moment"):
            mode = "moment"
        now_ts = time.time()
        with _UID_CHECK_LOCK:
            for c_key in (f"{mode}:{clean_uid}", f"moment:{clean_uid}", f"fire:{clean_uid}"):
                cached = _UID_CHECK_CACHE.get(c_key)
                if cached and (now_ts - cached[0]) < 300 and isinstance(cached[1], dict):
                    parsed = _parse_safe_start_count(cached[1].get("current_hot"))
                    if parsed is not None:
                        return parsed
    return None


def _extract_order_start_count(order_obj, fallback_dict: dict | None = None) -> int | None:
    raw_sc = None
    if order_obj is not None:
        raw_sc = getattr(order_obj, "start_count", None)
        if raw_sc is None and hasattr(order_obj, "get_extra"):
            raw_sc = order_obj.get_extra("start_count")
    if raw_sc is None and isinstance(fallback_dict, dict):
        raw_sc = fallback_dict.get("start_count")
    return _parse_safe_start_count(raw_sc)


def _attach_order_tracking_extras(
    payload: dict,
    order_obj=None,
    *,
    allow_review_and_ticket: bool = True,
) -> dict:
    """
    Attach normalized `start_count` (when present / >= 0) and, for COMPLETED orders,
    `review_url`, `can_review`, and `support_ticket_prefill` without exposing PII/tokens/providers.
    """
    if not isinstance(payload, dict):
        return payload

    sc_val = _extract_order_start_count(order_obj, payload)
    if sc_val is not None:
        payload["start_count"] = sc_val

    if allow_review_and_ticket:
        oid_val = str(
            payload.get("order_id")
            or payload.get("order_code")
            or (getattr(order_obj, "order_id", "") if order_obj is not None else "")
            or ""
        ).strip().upper()
        st_upper = str(
            payload.get("status")
            or (getattr(order_obj, "status", "") if order_obj is not None else "")
            or ""
        ).strip().upper()
        if oid_val and st_upper == "COMPLETED":
            payload["review_url"] = f"/danh-gia?order={oid_val}"
            payload["can_review"] = True
            payload["support_ticket_prefill"] = {"order_code": oid_val}
        else:
            payload.setdefault("can_review", False)

    return payload


# Presentation-only keys that are safe to show to anyone who merely knows the order code.
_PUBLIC_STATUS_ORDER_KEYS = (
    "display_status",
    "status_text",
    "is_system_dispatching",
    "is_terminal_negative",
    "note",
    "needs_customer_update",
    "batch_code",
    "expires_at_ms",
    "server_time_ms",
)


def _mask_order_status_for_non_owner(client_order: dict, order) -> dict:
    """Allowlisted status payload for callers who have NOT proven they own the order.

    Knowing only the short order code must never reveal phone, email, delivery target,
    account credentials, tokens or private Locket VIP install links. This is an
    allowlist (not a denylist): any field added to the full serializer later stays
    private until it is explicitly listed here or in `serialize_order_whitelisted`.
    """
    from services.order_lookup_service import serialize_order_whitelisted

    safe = serialize_order_whitelisted(order)
    if isinstance(client_order, dict):
        for key in _PUBLIC_STATUS_ORDER_KEYS:
            if key in client_order:
                safe[key] = client_order[key]
    safe["show_locket_vip_config"] = False
    safe["is_masked_non_owner"] = True
    return safe


def order_status_caller_identity() -> tuple:
    """(is_admin, logged_in_user) for this request, looked up once.

    Call it BEFORE loading orders: both lookups close the thread-local database session, which
    would detach already loaded orders, and later changes to those would be lost without an error.
    """
    cached = request.environ.get("dth.order_caller")
    if cached is None:
        try:
            from routes.admin import is_admin_authenticated
            is_admin = bool(is_admin_authenticated())
        except Exception:
            is_admin = False
        current_user = None
        if not is_admin:
            try:
                from services.auth_session import get_current_user
                current_user = get_current_user(request)
            except Exception:
                current_user = None
        cached = request.environ["dth.order_caller"] = (is_admin, current_user)
    return cached


def order_status_caller_is_owner(order, oid=None) -> bool:
    """True only when this request proves it may see `order` in full.

    Uses the same gate as /track and /api/orders/lookup (`_verified_lookup_order`):
    the logged-in account that owns it, the browser that created it, the per-order
    token sent in the `X-Order-Token` header, or a /tra-cuu session verified for this
    exact order. An admin session is also accepted. A token in the query string is
    deliberately NOT accepted because URLs leak through logs and Referer headers.
    """
    if order is None:
        return False
    target_oid = str(oid or getattr(order, "order_id", "") or "").strip().upper()
    is_admin, current_user = order_status_caller_identity()
    if is_admin:
        return True
    try:
        from services.order_lookup_service import verify_lookup_session_cookie
        verified_oid, _ = verify_lookup_session_cookie(request, expected_order_id=target_oid)
    except Exception:
        verified_oid = None
    token = safe_str(request.headers.get("X-Order-Token"), max_len=160)
    try:
        return bool(_verified_lookup_order(
            order, current_user, token=token, cookie_oid=str(verified_oid or "").strip().upper()
        ))
    except Exception:
        return False


def _build_order_status_json(order, client_order: dict, exp_ms, server_ms: int, is_paid: bool, is_owner: bool = True) -> dict:
    """Build consistent public `/api/orders/<order_id>/status` JSON with start_count and review/support extras."""
    if not is_owner:
        client_order = _mask_order_status_for_non_owner(client_order, order)
    _attach_order_tracking_extras(client_order, order, allow_review_and_ticket=True)
    body = {
        "success": True,
        "order_code": order.order_id,
        "status": order.status,
        "partner_status": order.partner_status,
        "is_system_dispatching": bool(client_order.get("is_system_dispatching")),
        "display_status": client_order.get("display_status"),
        "status_text": client_order.get("status_text"),
        "is_paid": bool(is_paid),
        "expires_at": exp_ms,
        "expires_at_ms": exp_ms,
        "server_time": server_ms,
        "server_time_ms": server_ms,
        "qr_url": order.qr_url,
        "amount": order.amount,
        "content": order.order_id,
        "paid_at": format_datetime_vn(order.paid_at),
        "order": client_order,
    }
    _attach_order_tracking_extras(body, order, allow_review_and_ticket=True)
    return body


def _build_reused_qr_response(existing_order, vip_info=None, vip_pct=0):
    exp_dt = existing_order.expires_at or (
        existing_order.created_at + timedelta(minutes=15)
        if existing_order.created_at
        else now_gmt7() + timedelta(minutes=15)
    )
    exp_ms = models.to_unix_ms(exp_dt, assume_vn_if_naive=True)
    server_ms = models.now_utc_ms()
    tg_link_url, tg_start_param = _resolve_telegram_order_links(existing_order.order_id)
    client_res = existing_order.sanitize_for_client(exact_match=True, token_match=True)
    client_res["vip_tier"] = (vip_info or {}).get("tier")
    client_res["vip_discount_percent"] = vip_pct
    client_res["expires_at_ms"] = exp_ms
    client_res["server_time"] = server_ms
    client_res["server_time_ms"] = server_ms
    client_res["reused"] = True
    client_res["telegram_link_url"] = tg_link_url
    client_res["telegram_start_param"] = tg_start_param
    _attach_order_tracking_extras(client_res, existing_order, allow_review_and_ticket=True)
    res_body = {
        "success": True,
        "reused": True,
        "order_id": existing_order.order_id,
        "order_code": existing_order.order_id,
        "status": existing_order.status,
        "qr_url": existing_order.qr_url,
        "amount": existing_order.amount,
        "amount_formatted": existing_order.amount_formatted,
        "content": existing_order.order_id,
        "expires_at": exp_ms,
        "expires_at_ms": exp_ms,
        "server_time": server_ms,
        "server_time_ms": server_ms,
        "token": existing_order.token,
        "telegram_link_url": tg_link_url,
        "telegram_start_param": tg_start_param,
        "vip": vip_info,
        "order": client_res,
    }
    if client_res.get("start_count") is not None:
        res_body["start_count"] = client_res["start_count"]
    res = jsonify(res_body)
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res


def _extract_idempotency_key(data):
    raw = request.headers.get("X-Idempotency-Key") or (data.get("idempotency_key") if isinstance(data, dict) else None)
    cleaned = str(raw or "").strip()[:64]
    return cleaned or None


def order_client_scope():
    """Opaque per-browser scope, never accept a scope supplied directly in JSON."""
    if not has_request_context():
        return ""
    value = session.get("order_client_scope")
    if not isinstance(value, str) or not value:
        value = secrets.token_hex(32)
        session["order_client_scope"] = value
    return value


def idempotency_fingerprint(data, *, scope=None):
    """Bind a replay to browser ownership, endpoint and original business payload."""
    if scope is None:
        scope = order_client_scope()
    ignored = {"idempotency_key", "turnstile_token", "cf-turnstile-response", "fingerprint"}
    payload = {k: v for k, v in (data or {}).items() if k not in ignored}
    endpoint = request.path if has_request_context() else "internal-cart"
    raw = json.dumps([scope, endpoint, payload], sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def idempotency_replay_matches(order, fingerprint):
    old = str(order.get_extra("idem_fingerprint") or "")
    return bool(old and fingerprint and hmac.compare_digest(old, str(fingerprint)))


def order_owned_by_current_browser(order):
    old = str(order.get_extra("order_client_scope_hash") or "")
    scope = order_client_scope()
    return bool(old and scope and hmac.compare_digest(old, hashlib.sha256(scope.encode()).hexdigest()))


def stamp_order_replay_metadata(order, fingerprint=None):
    scope = order_client_scope()
    if scope:
        order.set_extra("order_client_scope_hash", hashlib.sha256(scope.encode()).hexdigest())
    if fingerprint:
        order.set_extra("idem_fingerprint", fingerprint)
    if has_request_context() and safe_json_dict(request).get("privacy_consent") is True:
        order.set_extra("privacy_consent", True)
        order.set_extra("privacy_consent_at", now_gmt7().isoformat())


def idempotency_conflict_response():
    msg = "Yêu cầu này đã được dùng cho một đơn khác. Vui lòng tạo yêu cầu mới."
    return jsonify({"ok": False, "success": False, "code": "IDEMPOTENCY_CONFLICT", "msg": msg, "error": msg}), 409


class IdempotencyConflictError(ValueError):
    pass


@orders_bp.route("/api/order/session", methods=["GET"])
def initialize_order_client_scope():
    """Establish the browser-bound replay scope before payment POSTs."""
    order_client_scope()
    res = jsonify({"ok": True})
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res


@orders_bp.route("/api/order/create", methods=["POST"])
def create_order():
    data = safe_json_dict(request)
    # Strip social tracking parameters (_t, _r, igsh, mibextid, si, utm_*, etc.) before DB persistence
    try:
        from routes.vip_public import sanitize_privacy_url
        for _url_k in ("link", "target", "url"):
            if isinstance(data.get(_url_k), str) and data[_url_k].strip().lower().startswith(("http://", "https://")):
                _cleaned_u, _ = sanitize_privacy_url(data[_url_k])
                data[_url_k] = _cleaned_u
    except Exception:
        pass
    client_ip = get_client_ip()
    idem_key = _extract_idempotency_key(data)
    idem_fingerprint = idempotency_fingerprint(data) if idem_key else None

    # 0a. Explicit privacy consent check (Nghị định 13/2023/NĐ-CP)
    if is_privacy_consent_explicitly_rejected(data):
        return jsonify(build_privacy_consent_error_payload()), 400

    # 0. Idempotency Key short-circuit (chống bấm đúp / retry cùng key)
    if idem_key:
        db_idem = models.SessionLocal()
        try:
            existing_by_key = db_idem.query(models.Order).filter(models.Order.idempotency_key == idem_key).first()
            if existing_by_key:
                if not idempotency_replay_matches(existing_by_key, idem_fingerprint):
                    return idempotency_conflict_response()
                return _build_reused_qr_response(existing_by_key)
        finally:
            db_idem.close()

    # 1. Rate Limiting (5 đơn / phút / IP)
    if not check_order_rate_limit(client_ip):
        return jsonify({
            "success": False,
            "msg": "Bạn đang tạo đơn quá nhanh (tối đa 5 đơn/phút). Vui lòng đợi trong giây lát!"
        }), 429

    # 2. Cloudflare Turnstile Verification
    turnstile_token = safe_str(data.get("cf-turnstile-response") or data.get("turnstile_token"), max_len=2048)
    if not verify_turnstile(turnstile_token, client_ip):
        return jsonify({
            "success": False,
            "msg": "Xác thực bảo mật Turnstile thất bại. Vui lòng thử lại!"
        }), 400

    # 3. Detect service type (keep hotlike strictly independent from chungsuc)
    explicit_stype = safe_str(data.get("service_type"), max_len=32).lower()
    if explicit_stype in ("chungsuc", "hotlike", "locket", "mxh", "premium"):
        service_type = explicit_stype
    elif data.get("service_key") or data.get("hotlike_type") or safe_str(data.get("package_id"), max_len=64).lower() in ("fire", "moment"):
        service_type = "hotlike"
    elif "invite_code" in data or "code" in data or ("package_id" in data and "username" not in data and "service_id" not in data and "platform" not in data):
        service_type = "chungsuc"
    elif "service_id" in data:
        service_type = "mxh"
    elif "platform" in data:
        service_type = "premium"
    else:
        service_type = "locket"

    locket_cfg = None
    locket_pkg_type = None
    if service_type == "locket":
        locket_cfg = config_manager.load_config() or {}
        try:
            locket_pkg_type = validate_locket_order_package(locket_cfg, data)
        except ValueError as exc:
            return jsonify({"success": False, "msg": str(exc)}), 400

    is_gift = bool(data.get("is_gift"))
    sender_name = safe_str(data.get("sender_name"), max_len=80)
    wish_message = safe_str(data.get("wish_message"), max_len=500)
    gift_3d_opts = _parse_gift_3d_options(data) if is_gift else {}
    voucher_code = safe_str(data.get("voucher_code"), max_len=64).upper()
    ref_code = models.normalize_affiliate_ref_code(
        data.get("ref_code") or data.get("ref") or request.args.get("ref") or request.args.get("ref_code")
    )

    # 4. Check Blacklist & Firewall (IP, Phone & Raw Target)
    raw_zalo_input = data.get("zalo") if data.get("zalo") is not None else data.get("phone")
    zalo_for_guard = safe_str(raw_zalo_input, max_len=64)
    raw_target_for_guard = "" if is_gift else _extract_raw_order_target(data)
    is_blocked, block_reason = models.is_blacklisted(ip=client_ip, phone=zalo_for_guard)
    if is_blocked:
        return jsonify({"success": False, "msg": f"Truy cập bị từ chối: {block_reason}"}), 403
    fw_blocked, fw_reason = _check_firewall_guard(
        ip=client_ip,
        phone=zalo_for_guard,
        target=raw_target_for_guard,
    )
    if fw_blocked:
        return _build_firewall_block_response(fw_reason)

    # 4b. Anti-Abuse Guard: Block Affiliate self-referral & limited-slot PENDING spam
    try:
        from services.anti_abuse import (
            check_affiliate_self_referral,
            check_limited_slot_pending_spam,
        )
        req_fp = safe_str(data.get("fingerprint") or request.headers.get("X-Client-Fingerprint"), max_len=120)
        if ref_code:
            self_ref, _self_reason = check_affiliate_self_referral(
                ref_code=ref_code,
                buyer_phone=zalo_for_guard,
                buyer_ip=client_ip,
                fingerprint=req_fp,
            )
            if self_ref:
                ref_code = ""
        slot_blocked, slot_reason = check_limited_slot_pending_spam(
            ip_address=client_ip,
            phone=zalo_for_guard,
            service_type=service_type,
        )
        if slot_blocked:
            return jsonify({"success": False, "ok": False, "msg": slot_reason, "error": slot_reason}), 429
    except Exception:
        pass

    # 5. Anti-spam auto blacklist detection (>= 10 unpaid consecutive orders)
    db = models.SessionLocal()
    try:
        unpaid_orders_count = db.query(models.Order).filter(
            models.Order.extra_data.like(f"%{client_ip}%"),
            models.Order.status.in_(["PENDING", "EXPIRED", "CANCELLED"])
        ).count()
        paid_orders_count = db.query(models.Order).filter(
            models.Order.extra_data.like(f"%{client_ip}%"),
            models.Order.status.in_(["PAID", "PROCESSING", "COMPLETED"])
        ).count()
        if unpaid_orders_count >= 10 and paid_orders_count == 0:
            models.add_to_blacklist("ip", client_ip, "Tạo quá 10 đơn ảo liên tiếp không thanh toán")
            return jsonify({
                "success": False,
                "msg": "IP của bạn đã bị đưa vào danh sách đen do tạo quá 10 đơn ảo không thanh toán (403 Forbidden)."
            }), 403
    finally:
        db.close()

    # 6. Check service enabled status in Database & mandatory VN Zalo
    is_active, msg = check_service_active(service_type)
    if not is_active:
        return jsonify({"success": False, "msg": msg}), 403

    zalo_raw, zalo_err = validate_required_vn_zalo(raw_zalo_input)
    if zalo_err:
        return jsonify(build_zalo_error_payload(zalo_err)), 400

    req_service_type = safe_str(data.get("service_type"), max_len=32).lower()
    req_service_code = safe_str(data.get("service_code"), max_len=64).upper()
    req_package_id = safe_str(data.get("package_id"), max_len=64).lower()
    _is_hotlike_req = bool(
        service_type == "hotlike"
        or req_service_type == "hotlike"
        or req_service_code == "FOLLOWHOT"
        or req_package_id in ("fire", "moment")
    )

    cfg = locket_cfg if locket_cfg is not None else (config_manager.load_config() or {})
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    bank_id = str(pay_cfg.get("bank_id") or "").strip() or "970454"
    bank_name = str(pay_cfg.get("bank_name") or "").strip() or "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    acc_no = str(pay_cfg.get("account_number") or "").strip() or payment_default("account_number")
    acc_name = str(pay_cfg.get("account_name") or "").strip() or payment_default("account_name")
    if not acc_no or not acc_name:
        return jsonify({"success": False, "msg": "Cổng thanh toán đang bảo trì, vui lòng thử lại sau."}), 503

    # 7. Check VIP Tier for Phone / Zalo / UID (luôn tính tại server)
    req_uid = safe_str(data.get("uid") or data.get("code") or data.get("target"), max_len=120)
    from services.partner_tiers import group_vip
    vip_info = group_vip(models.get_vip_discount(None, phone=zalo_raw, uid=req_uid), cfg, service_type, phone=zalo_raw)
    vip_pct = int(vip_info.get("discount_pct", 0))

    # 8. Process according to service type with SERVER-SIDE PRICE CALCULATION
    if service_type == "hotlike":
        hl_service_key = safe_str(
            data.get("service_key") or data.get("hotlike_type") or data.get("package_id") or data.get("package_type") or "fire",
            max_len=32,
        ).lower()
        if hl_service_key not in ("fire", "moment"):
            hl_service_key = "moment" if ("moment" in hl_service_key or "khoanh" in hl_service_key) else "fire"

        hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
        svc = hl_cfg.get(hl_service_key) if isinstance(hl_cfg.get(hl_service_key), dict) else {}
        if svc.get("enabled") is False:
            return jsonify({"success": False, "msg": f"Dịch vụ Tăng Hot ({hl_service_key}) hiện đang tạm bảo trì."}), 400
        try:
            hl_mstate = models.get_hotlike_maintenance_state()
            if isinstance(hl_mstate, dict) and (
                hl_mstate.get(f"{hl_service_key}_maintenance") is True
                or (hl_mstate.get("is_maintenance") is True and f"{hl_service_key}_maintenance" not in hl_mstate)
            ):
                return jsonify({"success": False, "is_maintenance": True, "msg": "Dịch vụ Tăng Hot hiện đang tạm bảo trì, vui lòng thử lại sau."}), 400
        except Exception:
            pass

        raw_hl_uid = safe_str(data.get("uid") or data.get("target") or data.get("code"), max_len=64)
        if is_gift and not raw_hl_uid:
            hl_uid = "GIFT_PENDING"
        else:
            hl_uid = re.sub(r"\s+", "", raw_hl_uid)
            if not re.fullmatch(r"[0-9]{5,25}", hl_uid):
                return jsonify({"success": False, "msg": "UID Liên Quân phải gồm 5–25 chữ số."}), 400

        min_qty = max(2000, safe_int(svc.get("min_quantity"), default=2000, min_v=2000, max_v=10_000_000))
        ok_q, quantity, q_err = parse_strict_int_bounded(
            data.get("quantity"),
            min_v=min_qty,
            max_v=10_000_000,
            label="Số lượng Tăng Hot",
            allow_formatted=True,
        )
        if not ok_q:
            return jsonify({"success": False, "msg": q_err}), 400

        if _is_hotlike_req:
            try:
                status = get_autonanh_service_status("FOLLOWHOT", force_refresh=True)
            except Exception as exc:
                current_app.logger.warning("Cannot create hotlike order; AutoNhanh status check failed: %s", exc)
                return jsonify({
                    "ok": False,
                    "msg": "Hiện chưa thể xác minh trạng thái dịch vụ Tăng Hot. Vui lòng thử lại sau."
                }), 503
            if isinstance(status, dict) and status.get("is_maintenance") is True:
                raw_r = str(status.get("reason") or "").strip()
                if not raw_r or re.search(r"(?i)autonhanh|postlike|chungsuc|followhot|tangtim|tikwm|thueapibank", raw_r):
                    raw_r = "Dịch vụ Tăng Hot hiện đang tạm bảo trì, vui lòng thử lại sau."
                return jsonify({
                    "ok": False,
                    "is_maintenance": True,
                    "msg": raw_r
                }), 400

        markup = safe_int(svc.get("markup_percent"), default=200, min_v=0, max_v=1000)
        explicit_sale_per_k = safe_int(svc.get("sale_price_per_thousand"), default=0, min_v=0, max_v=50_000_000)
        mother_price = safe_int(svc.get("mother_price_per_thousand"), default=0, min_v=0, max_v=50_000_000)
        if mother_price <= 0:
            mother_price = 1000 if hl_service_key == "fire" else 800
        sale_price_per_k = explicit_sale_per_k if explicit_sale_per_k > 0 else ((mother_price * markup + 99) // 100)
        if sale_price_per_k <= 0:
            sale_price_per_k = max(1000, mother_price * 2)
        cost_amount = max(0, math.ceil(quantity * mother_price / 1000))
        bal_ok, bal_msg = check_upstream_balance_guard(
            cfg, "autonhanh", cost_amount, context_label=f"Hotlike {hl_service_key} x{quantity}"
        )
        if not bal_ok:
            return jsonify({
                "ok": False,
                "success": False,
                "is_maintenance": True,
                "code": "UPSTREAM_MAINTENANCE",
                "msg": bal_msg,
            }), 503
        amount = max(1000, math.ceil(quantity * sale_price_per_k / 1000))
        amount = apply_vip_discount_vnd(amount, vip_pct, min_amount=1000, round_step=0)
        default_hl_name = "Hot lửa" if hl_service_key == "fire" else "Hot like khoảnh khắc"
        pkg_name = f"{svc.get('name') or default_hl_name} ({quantity:,} hot)"

        if not is_gift and not voucher_code:
            db_idemp = models.SessionLocal()
            try:
                existing_hl = models.find_reusable_pending_qr_order(
                    db_idemp, "hotlike", hl_uid, quantity, min_remaining_sec=45
                )
                req_z_norm = normalize_phone_vn(zalo_raw)
                ex_z_norm = normalize_phone_vn(getattr(existing_hl, "zalo", None)) if existing_hl else ""
                if (
                    existing_hl
                    and order_owned_by_current_browser(existing_hl)
                    and existing_hl.amount == apply_vietqr_minimum(amount)
                    and str(existing_hl.package_id or "") == hl_service_key
                    and req_z_norm
                    and ex_z_norm
                    and hmac.compare_digest(ex_z_norm, req_z_norm)
                ):
                    return _build_reused_qr_response(existing_hl, vip_info, vip_pct)
            finally:
                db_idemp.close()

        order_id = generate_order_id("HL")
        token = secrets.token_hex(16)
        payment_details = _create_payment_qr_details(amount, order_id, bank_id, bank_name, acc_no, acc_name)
        qr_url = payment_details["qr_url"]
        bank_name = payment_details["bank_name"]
        acc_no = payment_details["bank_number"]
        acc_name = payment_details["bank_holder_name"]

        db_order = models.Order(
            order_id=order_id,
            service_type="hotlike",
            package_id=hl_service_key,
            package_type=hl_service_key,
            package_name=pkg_name,
            amount=amount,
            amount_formatted=format_currency_vnd(amount),
            status="PENDING",
            partner_status="WAITING",
            zalo=zalo_raw,
            uid=hl_uid,
            code=hl_uid,
            raw_code=hl_uid,
            target=hl_uid,
            token=token,
            qr_url=qr_url,
            quantity=quantity,
            remains=quantity,
            extra_data=json.dumps({
                "ip": client_ip,
                "vip": vip_info,
                "hotlike_type": hl_service_key,
                "is_gift": is_gift,
                "sender_name": sender_name,
                "wish_message": wish_message,
            }),
            cost_amount=cost_amount,
            discount_pct=vip_pct,
            vip_tier=vip_info.get("tier"),
            created_at=now_gmt7(),
            expires_at=now_gmt7() + timedelta(minutes=15),
        )

    elif service_type == "chungsuc":
        raw_code = safe_str(data.get("code") or data.get("invite_code"), max_len=256)
        package_id = safe_str(data.get("package_id") or "full_3_ruong", max_len=64)
        zalo = zalo_raw
        raw_custom_packs = data.get("custom_packs")
        if raw_custom_packs is None or raw_custom_packs == "":
            custom_packs = 4
        else:
            ok_cp, custom_packs, cp_err = parse_strict_int_bounded(
                raw_custom_packs, min_v=1, max_v=500, label="Số lượng gói tùy chọn"
            )
            if not ok_cp:
                return jsonify({"success": False, "msg": cp_err}), 400

        if is_gift and not raw_code:
            clean_code = "GIFT_PENDING"
            raw_code = "GIFT_PENDING"
        else:
            clean_code = extract_invite_code(raw_code)
            if not clean_code or len(clean_code) < 4:
                return jsonify({"success": False, "msg": "Vui lòng nhập đúng mã mời hoặc link chia sẻ Sự Kiện Chung Sức."}), 400

        pkgs = cfg.get("chungsuc_packages", {})
        if package_id not in pkgs:
            return jsonify({"success": False, "msg": "Gói sự kiện không hợp lệ."}), 400

        pkg = pkgs[package_id]
        if package_id == "goi_tuy_chon":
            price_per_pack = int(pkg.get("price_per_pack", 2222))
            turns_per_pack = int(pkg.get("turns_per_pack", 38))
            min_packs = int(pkg.get("min_packs", 4))
            packs = max(min_packs, custom_packs)
            amount = round_price_vnd(packs * price_per_pack, 1000)
            turns = packs * turns_per_pack
            pkg_name = f"Gói Tùy Chọn ({packs} gói • {turns} lượt)"
        else:
            amount = int(pkg.get("price", 20000))
            turns = int(pkg.get("turns", 340))
            pkg_name = pkg.get("name", "Gói Chung Sức")

        # VIP Discount
        if vip_pct > 0:
            amount = apply_vip_discount_vnd(amount, vip_pct, min_amount=1000, round_step=1000)

        if package_id == "goi_tuy_chon":
            # The configured cost of the custom package is per pack.
            cs_cost_amount = packs * int(pkg.get("cost_per_pack") or pkg.get("cost_price") or pkg.get("provider_cost") or 0)
        else:
            cs_cost_amount = int(pkg.get("cost_price") or pkg.get("provider_cost") or 0)
        bal_ok, bal_msg = check_upstream_balance_guard(
            cfg, "autonhanh", cs_cost_amount, context_label=f"ChungSuc {package_id}"
        )
        if not bal_ok:
            return jsonify({
                "ok": False,
                "success": False,
                "is_maintenance": True,
                "code": "UPSTREAM_MAINTENANCE",
                "msg": bal_msg,
            }), 503

        # Tái sử dụng mã VietQR cũ nếu trùng SĐT Zalo + dịch vụ + gói + mục tiêu + số lượng + số tiền
        if not is_gift and not voucher_code:
            db_idemp = models.SessionLocal()
            try:
                existing_cs = models.find_reusable_pending_qr_order(
                    db_idemp, "chungsuc", clean_code or zalo, turns, min_remaining_sec=45
                )
                req_z_norm = normalize_phone_vn(zalo)
                ex_z_norm = normalize_phone_vn(getattr(existing_cs, "zalo", None)) if existing_cs else ""
                if (
                    existing_cs
                    and order_owned_by_current_browser(existing_cs)
                    and existing_cs.amount == apply_vietqr_minimum(amount)
                    and str(existing_cs.package_id or "") == package_id
                    and req_z_norm
                    and ex_z_norm
                    and hmac.compare_digest(ex_z_norm, req_z_norm)
                ):
                    return _build_reused_qr_response(existing_cs, vip_info, vip_pct)
            finally:
                db_idemp.close()

        order_id = generate_order_id("CS")
        token = secrets.token_hex(16)
        payment_details = _create_payment_qr_details(amount, order_id, bank_id, bank_name, acc_no, acc_name)
        qr_url = payment_details["qr_url"]
        bank_name = payment_details["bank_name"]
        acc_no = payment_details["bank_number"]
        acc_name = payment_details["bank_holder_name"]

        db_order = models.Order(
            order_id=order_id,
            service_type="chungsuc",
            package_id=package_id,
            package_name=pkg_name,
            amount=amount,
            amount_formatted=format_currency_vnd(amount),
            status="PENDING",
            partner_status="WAITING",
            zalo=zalo,
            code=clean_code,
            raw_code=raw_code,
            token=token,
            qr_url=qr_url,
            quantity=turns,
            remains=turns,
            extra_data=json.dumps({
                "ip": client_ip,
                "vip": vip_info,
                "is_gift": is_gift,
                "sender_name": sender_name,
                "wish_message": wish_message,
            }),
            cost_amount=cs_cost_amount,
            discount_pct=vip_pct,
            vip_tier=vip_info.get("tier"),
            created_at=now_gmt7(),
            expires_at=now_gmt7() + timedelta(minutes=15)
        )

    elif service_type == "locket":
        val = safe_str(data.get("username") or data.get("target_user"), max_len=120)
        pkg_type_raw = locket_pkg_type
        zalo = zalo_raw
        uid = safe_str(data.get("uid"), max_len=120)
        avatar = _sanitize_optional_http_url(data.get("avatar"))

        if is_gift and not val:
            username = "GIFT_PENDING"
        else:
            username = clean_locket_username(val)
            if not username:
                return jsonify({"success": False, "msg": "Vui lòng nhập Username Locket hợp lệ."}), 400

        if not is_gift:
            from services.locket_identity import resolve_verified_uid
            try:
                uid = resolve_verified_uid(username, uid)
            except ValueError as exc:
                return jsonify({"success": False, "code": "LOCKET_UNVERIFIED", "msg": str(exc)}), 400

        # Rate limit UID activation check
        if uid and not is_gift:
            lim_ok, lim_msg = models.check_uid_activation_limit(uid)
            if not lim_ok:
                return jsonify({"success": False, "msg": lim_msg}), 429

        lk_pricing = resolve_locket_package_pricing(cfg, pkg_type_raw, vip_pct=vip_pct)
        pkg_type = lk_pricing["package_type"]
        amount = int(lk_pricing["amount"])
        pkg_name = lk_pricing["package_name"]
        lk_cost_amount = int(lk_pricing["cost_amount"])

        # Idempotency Window 15 phút: cùng SĐT Zalo + gói + username/uid + số tiền
        if not is_gift and not voucher_code:
            db_idemp = models.SessionLocal()
            try:
                existing_lk = models.find_reusable_pending_qr_order(
                    db_idemp, "locket", uid or username, None, min_remaining_sec=45
                )
                req_z_norm = normalize_phone_vn(zalo)
                ex_z_norm = normalize_phone_vn(getattr(existing_lk, "zalo", None)) if existing_lk else ""
                ex_pkg = str(getattr(existing_lk, "package_type", None) or getattr(existing_lk, "package_id", None) or "") if existing_lk else ""
                if (
                    existing_lk
                    and order_owned_by_current_browser(existing_lk)
                    and existing_lk.amount == apply_vietqr_minimum(amount)
                    and ex_pkg == pkg_type
                    and req_z_norm
                    and ex_z_norm
                    and hmac.compare_digest(ex_z_norm, req_z_norm)
                ):
                    return _build_reused_qr_response(existing_lk, vip_info, vip_pct)
            finally:
                db_idemp.close()

        order_id = generate_order_id("LK")
        token = secrets.token_hex(16)
        payment_details = _create_payment_qr_details(amount, order_id, bank_id, bank_name, acc_no, acc_name)
        qr_url = payment_details["qr_url"]
        bank_name = payment_details["bank_name"]
        acc_no = payment_details["bank_number"]
        acc_name = payment_details["bank_holder_name"]

        db_order = models.Order(
            order_id=order_id,
            service_type="locket",
            package_id=pkg_type,
            package_type=pkg_type,
            package_name=pkg_name,
            quantity=1,
            remains=1,
            amount=amount,
            amount_formatted=format_currency_vnd(amount),
            status="PENDING",
            partner_status="WAITING",
            zalo=zalo,
            username=username,
            uid=uid,
            avatar_url=avatar,
            token=token,
            qr_url=qr_url,
            extra_data=json.dumps({
                "ip": client_ip,
                "vip": vip_info,
                "is_gift": is_gift,
                "sender_name": sender_name,
                "wish_message": wish_message,
            }),
            cost_amount=lk_cost_amount,
            discount_pct=vip_pct,
            vip_tier=vip_info.get("tier"),
            created_at=now_gmt7(),
            expires_at=now_gmt7() + timedelta(minutes=15)
        )

        # Log UID activation attempt
        if uid:
            models.log_activation(
                uid=uid,
                action_type="order_created",
                ip_address=client_ip,
                user_agent=request.user_agent.string,
                order_id=order_id,
                extra_info=f"Username: @{username}"
            )

    elif service_type == "mxh":
        service_id = safe_str(data.get("service_id"), max_len=64)
        raw_link = safe_str(data.get("link"), max_len=500)
        zalo = zalo_raw
        raw_qty = data.get("quantity")
        if raw_qty is None or raw_qty == "":
            quantity = 1000
        else:
            ok_q, quantity, q_err = parse_strict_int_bounded(
                raw_qty, min_v=1, max_v=10_000_000, label="Số lượng", allow_formatted=True
            )
            if not ok_q:
                return jsonify({"success": False, "msg": q_err}), 400

        if is_gift and not raw_link:
            link = "GIFT_PENDING"
        else:
            if _has_dangerous_url_scheme(raw_link):
                return jsonify({"success": False, "msg": "Đường dẫn MXH không hợp lệ (chỉ chấp nhận http:// hoặc https://)."}), 400
            link = clean_mxh_link(raw_link)
            if not is_safe_mxh_target(raw_link, link):
                return jsonify({"success": False, "msg": "Vui lòng nhập Link hoặc Tên người dùng hợp lệ."}), 400

        # Lọc đơn trùng (Anti-Overlap): Chặn tạo đơn mới nếu link đang có đơn PENDING hoặc PROCESSING
        if not is_gift:
            db_chk = models.SessionLocal()
            try:
                overlap_order = db_chk.query(models.Order).filter(
                    models.Order.service_type == "mxh",
                    models.Order.link == link,
                    models.Order.status.in_(["PENDING", "PROCESSING"])
                ).first()
                if overlap_order:
                    return jsonify({
                        "success": False,
                        "msg": "Link này đang có đơn đang chạy (#" + overlap_order.order_id + "), vui lòng chờ đơn cũ hoàn tất!"
                    }), 400
            finally:
                db_chk.close()

        from services.tangtim_client import canonical_mxh_services_by_id
        s_target = canonical_mxh_services_by_id(cfg).get(str(service_id))
        if not s_target:
            return jsonify({"success": False, "msg": "Dịch vụ mạng xã hội không tồn tại."}), 400
        if (
            s_target.get("active", True) is False
            or s_target.get("admin_disabled", False)
            or s_target.get("enabled", True) is False
            or s_target.get("is_active", True) is False
            or s_target.get("upstream_available", True) is False
            or s_target.get("is_maintenance") is True
        ):
            return jsonify({"success": False, "msg": "Gói dịch vụ MXH này hiện đang tạm bảo trì."}), 400
        from services.tangtim_client import is_mxh_service_tangtim_ready, resolve_tangtim_service_id
        if not is_mxh_service_tangtim_ready(s_target, cfg=cfg):
            return jsonify({"success": False, "msg": "Gói dịch vụ MXH này chưa được gắn mã máy chủ đối tác hợp lệ, vui lòng chọn gói khác."}), 400
        resolved_tt_sid = resolve_tangtim_service_id(s_target, cfg=cfg)

        if not is_gift:
            plat_ok, plat_err = validate_mxh_link_platform(
                link,
                s_target,
                explicit_platform=safe_str(data.get("platform"), max_len=32),
            )
            if not plat_ok:
                return jsonify({"success": False, "msg": plat_err}), 400

        min_q = int(s_target.get("min") or s_target.get("min_qty") or 10)
        max_q = int(s_target.get("max") or s_target.get("max_qty") or 1000000)
        if quantity < min_q or quantity > max_q:
            return jsonify({"success": False, "msg": f"Số lượng không hợp lệ (Tối thiểu: {min_q:,}, Tối đa: {max_q:,})."}), 400

        mxh_pricing = compute_mxh_unit_and_total(s_target, cfg, quantity, vip_pct=vip_pct)
        unit_p = mxh_pricing["effective_unit_price"]
        if unit_p <= 0:
            return jsonify({"success": False, "msg": "Dịch vụ MXH này chưa được cấu hình đơn giá hợp lệ."}), 400
        amount = int(mxh_pricing["amount"])
        mxh_cost_amount = int(mxh_pricing["cost_amount"])
        if amount <= 0:
            return jsonify({"success": False, "msg": "Giá trị đơn hàng MXH không hợp lệ."}), 400

        bal_ok, bal_msg = check_upstream_balance_guard(
            cfg, "tangtim", mxh_cost_amount, context_label=f"MXH #{service_id} x{quantity}"
        )
        if not bal_ok:
            return jsonify({
                "ok": False,
                "success": False,
                "is_maintenance": True,
                "code": "UPSTREAM_MAINTENANCE",
                "msg": bal_msg,
            }), 503

        raw_s_name = str(s_target.get("name") or "Tương tác MXH").strip()
        clean_s_name = re.sub(
            r"^\s*\[\s*\d+(?:[.,]\d+)?\s*(?:đ|d|vnd|xu)?\s*(?:/\s*(?:lượt|luot|1k|1000|unit)?)?\s*\]\s*",
            "",
            raw_s_name,
            flags=re.IGNORECASE,
        ).strip() or "Tương tác MXH"
        pkg_name = f"{clean_s_name} ({quantity:,})"

        # Tái sử dụng mã VietQR cũ nếu trùng SĐT Zalo + dịch vụ + gói + link + số lượng + số tiền
        if not is_gift and not voucher_code:
            db_idemp = models.SessionLocal()
            try:
                existing_mxh = models.find_reusable_pending_qr_order(
                    db_idemp, "mxh", link, quantity, min_remaining_sec=45
                )
                req_z_norm = normalize_phone_vn(zalo)
                ex_z_norm = normalize_phone_vn(getattr(existing_mxh, "zalo", None)) if existing_mxh else ""
                if (
                    existing_mxh
                    and order_owned_by_current_browser(existing_mxh)
                    and existing_mxh.amount == apply_vietqr_minimum(amount)
                    and str(existing_mxh.package_id or "") == str(service_id)
                    and req_z_norm
                    and ex_z_norm
                    and hmac.compare_digest(ex_z_norm, req_z_norm)
                ):
                    return _build_reused_qr_response(existing_mxh, vip_info, vip_pct)
            finally:
                db_idemp.close()

        order_id = generate_order_id("TT")
        token = secrets.token_hex(16)
        payment_details = _create_payment_qr_details(amount, order_id, bank_id, bank_name, acc_no, acc_name)
        qr_url = payment_details["qr_url"]
        bank_name = payment_details["bank_name"]
        acc_no = payment_details["bank_number"]
        acc_name = payment_details["bank_holder_name"]

        db_order = models.Order(
            order_id=order_id,
            service_type="mxh",
            package_id=str(service_id),
            package_name=pkg_name,
            amount=amount,
            amount_formatted=format_currency_vnd(amount),
            cost_amount=mxh_cost_amount,
            discount_pct=vip_pct,
            vip_tier=vip_info.get("tier"),
            status="PENDING",
            partner_status="WAITING",
            zalo=zalo,
            link=link,
            quantity=quantity,
            remains=quantity,
            token=token,
            qr_url=qr_url,
            extra_data=json.dumps({
                "ip": client_ip,
                "vip": vip_info,
                "comments": data.get("comments"),
                "tangtim_service_id": resolved_tt_sid,
                "is_gift": is_gift,
                "sender_name": sender_name,
                "wish_message": wish_message,
            }),
            created_at=now_gmt7(),
            expires_at=now_gmt7() + timedelta(minutes=15)
        )

    else: # Premium
        platform = safe_str(data.get("platform"), max_len=64).lower()
        pkg_id = safe_str(data.get("package_id"), max_len=64)
        target = safe_str(data.get("target") or data.get("email"), max_len=256)
        if is_gift and not target:
            target = "GIFT_PENDING"
        zalo = zalo_raw

        prem_cfg = cfg.get("premium_services", {})
        plat_data = prem_cfg.get(platform)
        if not isinstance(plat_data, dict) or plat_data.get("active", True) is False:
            return jsonify({"success": False, "msg": "Dịch vụ Premium không tồn tại hoặc đang tạm ngưng."}), 400

        packages = plat_data.get("packages", [])
        if isinstance(packages, dict):
            pkg_obj = packages.get(pkg_id) or next(
                (p for p in packages.values() if isinstance(p, dict) and str(p.get("id")) == str(pkg_id)),
                None,
            )
        else:
            pkg_obj = next(
                (p for p in (packages or []) if isinstance(p, dict) and str(p.get("id")) == str(pkg_id)),
                None,
            )
        if not isinstance(pkg_obj, dict) or pkg_obj.get("active", True) is False:
            return jsonify({"success": False, "msg": "Gói thời hạn không tồn tại hoặc đang tạm ngưng."}), 400
        target_error = validate_premium_target(target, platform, plat_data, is_gift=is_gift)
        if target_error:
            return jsonify({"success": False, "msg": target_error}), 400
        ok_price, amount, price_error = parse_strict_int_bounded(pkg_obj.get("price"), min_v=1, max_v=500_000_000, label="Giá gói")
        if not ok_price:
            return jsonify({"success": False, "msg": price_error}), 400
        pkg_name = f"{plat_data.get('name')} - {pkg_obj.get('name')}"

        # Server-side quote; unknown acquisition cost disables wholesale discounts.
        from services.partner_tiers import enabled, premium_cost, protect_price
        quoted_cost = premium_cost(platform, pkg_id, pkg_obj) if enabled(cfg) else None
        if enabled(cfg):
            quote = protect_price(amount, vip_pct, quoted_cost)
            amount = max(1000, quote["amount"])
            vip_pct = quote["discount_pct"]
        elif vip_pct > 0:
            amount = apply_vip_discount_vnd(amount, vip_pct, min_amount=1000, round_step=1000)

        # Tái sử dụng mã VietQR cũ nếu trùng SĐT Zalo + dịch vụ + gói + target + số tiền
        if not is_gift and not voucher_code:
            db_idemp = models.SessionLocal()
            try:
                existing_pr = models.find_reusable_pending_qr_order(
                    db_idemp, "premium", target, None, min_remaining_sec=45
                )
                req_z_norm = normalize_phone_vn(zalo)
                ex_z_norm = normalize_phone_vn(getattr(existing_pr, "zalo", None)) if existing_pr else ""
                if (
                    existing_pr
                    and order_owned_by_current_browser(existing_pr)
                    and existing_pr.amount == apply_vietqr_minimum(amount)
                    and str(existing_pr.package_id or "") == str(pkg_id)
                    and req_z_norm
                    and ex_z_norm
                    and hmac.compare_digest(ex_z_norm, req_z_norm)
                ):
                    return _build_reused_qr_response(existing_pr, vip_info, vip_pct)
            finally:
                db_idemp.close()

        order_id = generate_order_id("PR")
        token = secrets.token_hex(16)
        payment_details = _create_payment_qr_details(amount, order_id, bank_id, bank_name, acc_no, acc_name)
        qr_url = payment_details["qr_url"]
        bank_name = payment_details["bank_name"]
        acc_no = payment_details["bank_number"]
        acc_name = payment_details["bank_holder_name"]

        db_order = models.Order(
            order_id=order_id,
            service_type="premium",
            package_id=pkg_id,
            package_name=pkg_name,
            amount=amount,
            amount_formatted=format_currency_vnd(amount),
            status="PENDING",
            partner_status="WAITING",
            zalo=zalo,
            target=target,
            token=token,
            qr_url=qr_url,
            extra_data=json.dumps({
                "platform": platform,
                "ip": client_ip,
                "vip": vip_info,
                "is_gift": is_gift,
                "sender_name": sender_name,
                "wish_message": wish_message,
            }),
            cost_amount=int(quoted_cost) if quoted_cost is not None else int(pkg_obj.get("cost_price") or pkg_obj.get("provider_cost") or 0),
            discount_pct=vip_pct,
            vip_tier=vip_info.get("tier"),
            created_at=now_gmt7(),
            expires_at=now_gmt7() + timedelta(minutes=15)
        )

    # 8b. Guard against zero/negative priced paid orders (Critical #14), normalized Firewall target check & Affiliate ref_code
    if not db_order or int(db_order.amount or 0) <= 0:
        return jsonify({"success": False, "msg": "Giá trị đơn hàng không hợp lệ (<= 0đ)."}), 400
    for resolved_tgt in (db_order.uid, db_order.username, db_order.code, db_order.link, db_order.target):
        t_clean = str(resolved_tgt or "").strip()
        if not t_clean or t_clean.upper() == "GIFT_PENDING":
            continue
        fw_t_blocked, fw_t_reason = _check_firewall_guard(ip=client_ip, phone=zalo_raw, target=t_clean)
        if fw_t_blocked:
            return _build_firewall_block_response(fw_t_reason)
    if ref_code:
        try:
            _ex_ref = json.loads(db_order.extra_data) if db_order.extra_data else {}
            if not isinstance(_ex_ref, dict):
                _ex_ref = {}
        except Exception:
            _ex_ref = {}
        _ex_ref["ref_code"] = ref_code
        db_order.extra_data = json.dumps(_ex_ref)

    resolved_start_count = _resolve_initial_start_count(
        data,
        service_type=service_type,
        uid=getattr(db_order, "uid", "") or "",
        service_key=getattr(db_order, "package_id", "") or "",
    )
    if resolved_start_count is not None:
        if hasattr(db_order, "start_count"):
            db_order.start_count = resolved_start_count
        try:
            _ex_sc = json.loads(db_order.extra_data) if db_order.extra_data else {}
            if not isinstance(_ex_sc, dict):
                _ex_sc = {}
        except Exception:
            _ex_sc = {}
        _ex_sc["start_count"] = resolved_start_count
        db_order.extra_data = json.dumps(_ex_sc)

    # 9. Save to Database (with UNIQUE idempotency_key race-condition guard)
    from sqlalchemy.exc import IntegrityError
    db_order.idempotency_key = idem_key
    stamp_order_replay_metadata(db_order, idem_fingerprint)
    db_order.set_extra("privacy_consent", True)
    if hasattr(db_order, "ip_address"):
        db_order.ip_address = client_ip
    db = models.SessionLocal()
    vres = None
    paid_by_voucher = False
    try:
        if voucher_code:
            vres = models.consume_refund_voucher(
                db,
                code=voucher_code,
                order_id=db_order.order_id,
                order_amount=db_order.amount,
                candidates=[
                    zalo_raw,
                    db_order.uid,
                    db_order.username,
                    db_order.code,
                    db_order.target,
                    db_order.link,
                ],
            )
            if not vres.get("ok"):
                db.rollback()
                return jsonify({"success": False, "msg": vres.get("error") or "Mã voucher không hợp lệ."}), 400

            db_order.amount = int(vres["final_amount"])
            db_order.amount_formatted = format_currency_vnd(db_order.amount)
            if db_order.amount > 0:
                updated_pay = _create_payment_qr_details(
                    db_order.amount, db_order.order_id, bank_id, bank_name, acc_no, acc_name
                )
                db_order.qr_url = updated_pay["qr_url"]
            else:
                db_order.qr_url = ""

            try:
                extra_obj = json.loads(db_order.extra_data) if db_order.extra_data else {}
            except Exception:
                extra_obj = {}
            extra_obj["voucher_code"] = vres["code"]
            extra_obj["voucher_discount"] = int(vres["discount_amount"])
            extra_obj["voucher_initial_amount"] = int(vres.get("initial_amount") or 0)
            extra_obj["voucher_remaining_after"] = int(vres.get("remaining_after", vres.get("remaining_amount", 0)))
            if vres.get("covers_full") or db_order.amount == 0:
                paid_by_voucher = True
                extra_obj["paid_by_voucher"] = True
                db_order.status = "PAID"
                db_order.paid_at = now_gmt7()
                if is_gift:
                    db_order.partner_status = "GIFT_READY"
                elif service_type == "locket":
                    db_order.partner_status = "SUCCESS"
            db_order.extra_data = json.dumps(extra_obj)

        payable = apply_vietqr_minimum(db_order.amount)
        if payable != int(db_order.amount or 0):
            # The order must carry what the customer really transfers, the same as the cart.
            db_order.set_extra("vietqr_min_topup", payable - int(db_order.amount))
            db_order.amount = payable
            db_order.amount_formatted = format_currency_vnd(payable)
            db_order.qr_url = _create_payment_qr_details(
                payable, db_order.order_id, bank_id, bank_name, acc_no, acc_name
            )["qr_url"]

        db.add(db_order)
        db.commit()
        db.refresh(db_order)
        order_dict = db_order.to_dict()
    except IntegrityError:
        db.rollback()
        existing_race = None
        if idem_key:
            existing_race = db.query(models.Order).filter(models.Order.idempotency_key == idem_key).first()
            if existing_race and not idempotency_replay_matches(existing_race, idem_fingerprint):
                return idempotency_conflict_response()
        if not existing_race and not is_gift and not voucher_code:
            existing_race = models.find_reusable_pending_qr_order(
                db,
                db_order.service_type,
                db_order.uid or db_order.code or db_order.link or db_order.target or db_order.username,
                db_order.quantity,
                min_remaining_sec=45,
            )
        if (
            existing_race and order_owned_by_current_browser(existing_race)
            and existing_race.amount == db_order.amount
            and str(existing_race.package_id or "") == str(db_order.package_id or "")
            and normalize_phone_vn(existing_race.zalo) == normalize_phone_vn(db_order.zalo)
        ):
            return _build_reused_qr_response(existing_race, vip_info, vip_pct)
        raise
    finally:
        db.close()

    gift_token = None
    gift_url = None
    if is_gift and service_type in ("hotlike", "locket", "premium", "chungsuc", "mxh"):
        gift_token = models.create_gift_record(
            None,
            db_order.order_id,
            service_type,
            db_order.quantity or 1,
            sender_name,
            wish_message,
            package_name=db_order.package_name,
            card_theme=gift_3d_opts.get("card_theme", "birthday"),
            music_box_enabled=gift_3d_opts.get("music_box_enabled", True),
            riddle_question=gift_3d_opts.get("riddle_question", ""),
            riddle_answer_hash=gift_3d_opts.get("riddle_answer_hash", ""),
            unlock_at=gift_3d_opts.get("unlock_at"),
        )
        gift_url = f"/gift/{gift_token}"

    if paid_by_voucher:
        if is_gift:
            try:
                models.mark_gift_ready_by_order(None, db_order.order_id)
            except Exception:
                pass
        else:
            try:
                from services.fulfillment import fulfill_single_order
                fulfill_single_order(
                    db_order.order_id,
                    force=False,
                    resolve_uid_remote=(service_type == "locket"),
                )
            except Exception as exc_f:
                print(f"[create_order voucher fulfillment error] {db_order.order_id}: {exc_f}")

        db_ref = models.SessionLocal()
        try:
            refreshed = db_ref.get(models.Order, db_order.order_id)
            if refreshed is not None:
                db_order = refreshed
                order_dict = refreshed.to_dict()
        finally:
            db_ref.close()

    # 10. Notify Admin Telegram
    notify_new_order(order_dict)

    if paid_by_voucher and service_type == "locket" and not is_gift:
        client_res = enrich_order_with_signed_links(db_order, client_ip)
        client_res["token"] = db_order.token
    else:
        client_res = db_order.sanitize_for_client(exact_match=True, token_match=True)
    client_res["vip_tier"] = vip_info.get("tier")
    client_res["vip_discount_percent"] = vip_pct
    client_res["bank_name"] = bank_name
    client_res["bank_number"] = acc_no
    client_res["account_number"] = acc_no
    client_res["bank_holder_name"] = acc_name
    client_res["account_name"] = acc_name
    if vres:
        client_res["voucher_code"] = vres["code"]
        client_res["voucher_discount"] = int(vres["discount_amount"])
        client_res["voucher_initial_amount"] = int(vres.get("initial_amount") or 0)
        client_res["voucher_remaining_after"] = int(vres.get("remaining_after", vres.get("remaining_amount", 0)))
        if paid_by_voucher:
            client_res["paid_by_voucher"] = True
    if gift_token:
        client_res["is_gift"] = True
        client_res["gift_token"] = gift_token
        client_res["gift_url"] = gift_url
        client_res["card_theme"] = gift_3d_opts.get("card_theme", "birthday")
        client_res["music_box_enabled"] = bool(gift_3d_opts.get("music_box_enabled", True))
        client_res["has_riddle"] = bool(gift_3d_opts.get("riddle_answer_hash"))
        client_res["riddle_question"] = gift_3d_opts.get("riddle_question", "")
        if gift_3d_opts.get("unlock_at") is not None and hasattr(models, "_dt_to_iso"):
            client_res["unlock_at_iso"] = models._dt_to_iso(gift_3d_opts.get("unlock_at"))

    exp_dt = db_order.expires_at or (db_order.created_at + timedelta(minutes=15) if db_order.created_at else now_gmt7() + timedelta(minutes=15))
    server_ms = models.now_utc_ms()
    exp_ms = min(models.to_unix_ms(exp_dt, assume_vn_if_naive=True), server_ms + 900_000)

    tg_link_url, tg_start_param = _resolve_telegram_order_links(db_order.order_id)
    client_res["telegram_link_url"] = tg_link_url
    client_res["telegram_start_param"] = tg_start_param
    _attach_order_tracking_extras(client_res, db_order, allow_review_and_ticket=True)

    resp_payload = {
        "success": True,
        "order_id": db_order.order_id,
        "order_code": db_order.order_id,
        "status": db_order.status,
        "expires_at": exp_ms,
        "expires_at_ms": exp_ms,
        "server_time": server_ms,
        "server_time_ms": server_ms,
        "qr_url": db_order.qr_url,
        "amount": db_order.amount,
        "amount_formatted": db_order.amount_formatted,
        "content": db_order.order_id,
        "token": db_order.token,
        "telegram_link_url": tg_link_url,
        "telegram_start_param": tg_start_param,
        "vip": vip_info,
        "order": client_res
    }
    if client_res.get("start_count") is not None:
        resp_payload["start_count"] = client_res["start_count"]
    if vres:
        resp_payload["voucher_code"] = vres["code"]
        resp_payload["voucher_discount"] = int(vres["discount_amount"])
        resp_payload["voucher_initial_amount"] = int(vres.get("initial_amount") or 0)
        resp_payload["voucher_remaining_after"] = int(vres.get("remaining_after", vres.get("remaining_amount", 0)))
        if paid_by_voucher:
            resp_payload["paid_by_voucher"] = True
    if gift_token:
        resp_payload["is_gift"] = True
        resp_payload["gift_token"] = gift_token
        resp_payload["gift_url"] = gift_url
        resp_payload["card_theme"] = gift_3d_opts.get("card_theme", "birthday")
        resp_payload["music_box_enabled"] = bool(gift_3d_opts.get("music_box_enabled", True))
        resp_payload["has_riddle"] = bool(gift_3d_opts.get("riddle_answer_hash"))
        resp_payload["riddle_question"] = gift_3d_opts.get("riddle_question", "")
        if gift_3d_opts.get("unlock_at") is not None and hasattr(models, "_dt_to_iso"):
            resp_payload["unlock_at_iso"] = models._dt_to_iso(gift_3d_opts.get("unlock_at"))

    res = jsonify(resp_payload)
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res


is_locket_vip_order = models.is_locket_vip_order


def enrich_order_with_signed_links(order_obj, client_ip, db=None):
    """Bổ sung HMAC Signed Links và Shadowrocket 1-click install link CHỈ cho đơn Locket Gold VIP (Giữ Gold) đã thanh toán."""
    d = order_obj.sanitize_for_client(exact_match=True)
    show_vip = is_locket_vip_order(order_obj, db)
    d["show_locket_vip_config"] = bool(show_vip)
    if show_vip:
        uid_val = order_obj.uid or order_obj.username or order_obj.order_id
        clean_u = clean_locket_username(order_obj.username or order_obj.uid or "") or "VIP"
        host_base = request.host_url.rstrip("/")
        v_token = order_obj.token or ""
        try:
            signed_module = generate_signed_url("module", uid_val, client_ip, order_id=order_obj.order_id)
            signed_config = generate_signed_url("config", uid_val, client_ip, order_id=order_obj.order_id)
            if not v_token:
                v_token = generate_hmac_video_token(order_obj.order_id)
            full_module_url = f"{host_base}{signed_module}"
            d["signed_module_url"] = signed_module
            d["signed_config_url"] = signed_config
            d["shadowrocket_install_url"] = f"shadowrocket://install?module={urllib.parse.quote(full_module_url)}"
            d["shadowrocket_add_url"] = f"shadowrocket://add/module?url={urllib.parse.quote(full_module_url)}"
        except RuntimeError:
            fallback_mod = f"{host_base}/api/download/sgmodule?order_id={order_obj.order_id}&token={v_token}"
            d["shadowrocket_install_url"] = f"shadowrocket://install?module={urllib.parse.quote(fallback_mod)}"
            d["shadowrocket_add_url"] = f"shadowrocket://add/module?url={urllib.parse.quote(fallback_mod)}"

        d["dns_link"] = f"/download-config?u={clean_u}&order_id={order_obj.order_id}&token={v_token}"
        d["module_link"] = f"/api/download/sgmodule?order_id={order_obj.order_id}&token={v_token}"
        d["token"] = order_obj.token
        d["video_token"] = v_token
        d["video_guide_shadowrocket_url"] = f"/api/video/guide?type=shadowrocket&order_id={order_obj.order_id}&token={v_token}"
        d["video_guide_module_url"] = f"/api/video/guide?type=module&order_id={order_obj.order_id}&token={v_token}"
    else:
        d["dns_link"] = None
        d["module_link"] = None
        for _vip_k in (
            "signed_module_url",
            "signed_config_url",
            "shadowrocket_install_url",
            "shadowrocket_add_url",
            "video_guide_shadowrocket_url",
            "video_guide_module_url",
        ):
            d.pop(_vip_k, None)
    if hasattr(order_obj, "get_extra"):
        hp = order_obj.get_extra("hotlike_progress")
        if isinstance(hp, dict) and hp:
            d["hotlike_progress"] = models._sanitize_hotlike_progress_for_client(hp)
    return models.sanitize_client_payload_dict(d, preserve_vip_links=bool(show_vip))


def serialize_full_lookup_order(order_obj, client_ip: str, db=None, include_signed_vip: bool = True) -> dict:
    """
    Canonical public lookup serializer shared identically by:
    - GET/POST /api/orders/lookup (exact order_id match)
    - POST /api/giftcode/redeem (`orders`)
    - POST /api/giftcode/inspect (`redeemed_orders` when already_used_by_ip=True)
    Ensures 100% field parity with ?tab=lookup (including masked Zalo, track_url,
    telegram_start_param, delivery_info, progress fields, and freshly signed Locket VIP links).
    """
    item = models.build_public_lookup_item(
        order_obj,
        db=db,
        public_base_url=models.resolve_gift_public_base_url(),
    )
    if include_signed_vip:
        signed_part = enrich_order_with_signed_links(order_obj, client_ip, db=db)
        merged = dict(signed_part)
        merged.update(item)
        if signed_part.get("show_locket_vip_config"):
            for k in (
                "signed_module_url",
                "signed_config_url",
                "shadowrocket_install_url",
                "shadowrocket_add_url",
                "video_guide_shadowrocket_url",
                "video_guide_module_url",
                "video_token",
                "token",
                "dns_link",
                "module_link",
            ):
                if signed_part.get(k) is not None:
                    merged[k] = signed_part[k]
        merged["show_locket_vip_config"] = bool(signed_part.get("show_locket_vip_config"))
        raw_paid_val = (
            order_obj._safe_attr("paid_at", None)
            if hasattr(order_obj, "_safe_attr")
            else getattr(order_obj, "paid_at", None)
        ) or merged.get("paid_at")
        if not models._is_order_paid_status(merged.get("status"), raw_paid_val):
            merged.pop("gift_token", None)
            merged["gift_url"] = None
        item = merged

    oid_val = str(item.get("order_id") or getattr(order_obj, "order_id", "") or "").strip()
    if oid_val:
        item.setdefault("order_code", oid_val)
        item["track_url"] = f"/track/{oid_val}"
        resolved_tg_link, resolved_tg_param = _resolve_telegram_order_links(oid_val)
        if not item.get("telegram_start_param"):
            try:
                from services.telegram_bot import build_telegram_start_param
                item["telegram_start_param"] = build_telegram_start_param(oid_val)
            except Exception:
                item["telegram_start_param"] = resolved_tg_param or f"order_{oid_val}"
        cur_tg_link = str(item.get("telegram_link_url") or "").strip()
        if not cur_tg_link or not cur_tg_link.lower().startswith("https://t.me/"):
            item["telegram_link_url"] = resolved_tg_link

    if item.get("show_locket_vip_config"):
        dns_u = item.get("signed_config_url") or item.get("dns_link")
        mod_u = item.get("signed_module_url") or item.get("module_link")
        sr_u = item.get("shadowrocket_install_url")
        vid_sr = item.get("video_guide_shadowrocket_url")
        vid_mod = item.get("video_guide_module_url")
        item["dns_url"] = dns_u
        item["module_url"] = mod_u
        item["shadowrocket_url"] = sr_u
        item["video_url"] = vid_sr
        item["locket_vip"] = {
            "enabled": True,
            "dns_url": dns_u,
            "module_url": mod_u,
            "shadowrocket_url": sr_u,
            "shadowrocket_add_url": item.get("shadowrocket_add_url"),
            "dns_link": item.get("dns_link"),
            "module_link": item.get("module_link"),
            "video_url": vid_sr,
            "video_guide_shadowrocket_url": vid_sr,
            "video_guide_module_url": vid_mod,
            "video_token": item.get("video_token") or item.get("token"),
        }

    _attach_order_tracking_extras(item, order_obj, allow_review_and_ticket=True)
    return models.mask_public_lookup_payload(item)


def _load_serialized_giftcode_orders(db, order_ids: list, raw_client_ip: str) -> list:
    """Re-fetch GiftCode #GC... Order rows freshly from DB and serialize via the exact lookup serializer."""
    serialized = []
    seen = set()
    for raw_oid in (order_ids or []):
        oid = str(raw_oid or "").strip().upper()
        if not oid or oid in seen:
            continue
        seen.add(oid)
        o = db.get(models.Order, oid)
        if o is not None:
            try:
                db.refresh(o)
            except Exception:
                pass
            serialized.append(serialize_full_lookup_order(o, raw_client_ip, db=db, include_signed_vip=True))
    return serialized


def _is_gift_pending_order_obj(order_obj, db=None) -> bool:
    return models.is_gift_order(db, order_obj)


@orders_bp.route("/api/orders/<order_id>/status", methods=["GET"])
@orders_bp.route("/api/payment/check/<order_id>", methods=["GET"])
@orders_bp.route("/api/payment/check", methods=["GET"])
def check_order_status(order_id=None):
    req_deadline = time.monotonic() + 12.5
    if not order_id:
        order_id = request.args.get("order_id") or request.args.get("orderId") or ""
    oid = str(order_id).strip().upper()
    if not oid:
        return jsonify({"success": False, "msg": "Thiếu mã đơn hàng."}), 400
    if oid.startswith("CART") and "-" not in oid:
        return get_cart_batch_status(oid)

    client_ip = get_client_ip()
    if not check_payment_polling_rate_limit(client_ip):
        return jsonify({
            "ok": False,
            "success": False,
            "code": "RATE_LIMITED",
            "msg": "Bạn kiểm tra trạng thái quá nhanh. Vui lòng đợi ít giây!",
        }), 429
    order_status_caller_identity()
    db = models.SessionLocal()
    try:
        order = db.get(models.Order, oid)
        # A stranger who only knows the order code gets the same answer as for an unknown code,
        # before any lazy expiry, bank scan or partner dispatch runs.
        if not order or not order_status_caller_is_owner(order, oid):
            return jsonify({"success": False, "msg": "Không tìm thấy mã đơn hàng."}), 404

        now_dt = now_gmt7()
        exp_dt = order.expires_at or (order.created_at + timedelta(minutes=15) if order.created_at else now_dt + timedelta(minutes=15))
        exp_ms = models.to_unix_ms(exp_dt, assume_vn_if_naive=True)
        server_ms = int(time.time() * 1000)

        if order.status in ("PAID", "PROCESSING", "COMPLETED"):
            svc_kind = classify_order_service_type(order, oid)
            partner_st_now = str(order.partner_status or "").upper()
            if (
                order.status == "PAID"
                and not _is_gift_pending_order_obj(order, db)
                and not order.partner_order_id
                and partner_st_now not in ("PROCESSING", "RUNNING", "SUCCESS", "COMPLETED", "FAILED", "ERROR", "GIFT_READY")
                and (req_deadline - time.monotonic()) >= 1.5
            ):
                if svc_kind in ("chungsuc", "hotlike"):
                    if models.claim_order_for_dispatch(oid, stale_seconds=180, allowed_statuses=("PAID",)):
                        order = db.get(models.Order, oid)
                        if order:
                            order_data = order.to_dict()
                            timed_out_ck = False
                            ok_ck = False
                            err_ck = None
                            try:
                                from services.partners import autonhanh_process_order
                                from services.fulfillment import _call_partner_bounded
                                timed_out_ck, ok_ck, err_ck = _call_partner_bounded(
                                    autonhanh_process_order,
                                    order_data,
                                    force=False,
                                    accept_force=False,
                                    timeout_sec=min(5.5, max(0.5, (req_deadline - time.monotonic()) - 0.5)),
                                )
                            except Exception as ex_auto:
                                err_ck = str(ex_auto)
                            db.expire_all()
                            order = db.get(models.Order, oid)
                            if order and str(order.status or "").upper() == "DISPATCHING":
                                order.status = "PAID"
                                if not (ok_ck or order.partner_order_id or str(order.partner_status or "").upper() in ("PROCESSING", "RUNNING", "QUEUED", "SUCCESS", "COMPLETED")):
                                    err_txt = str(err_ck or "Đối tác AutoNhanh báo lỗi.")[:500]
                                    order.partner_status = "DISPATCHING" if timed_out_ck else "FAILED"
                                    order.cancel_reason = err_txt
                                    order.set_extra("error_msg", None if timed_out_ck else err_txt)
                                    order.set_extra("partner_push_error", err_txt)
                                    if timed_out_ck or "timeout" in err_txt.lower() or "timed out" in err_txt.lower():
                                        order.set_extra("needs_sync_verify", True)
                                    try:
                                        from services.fulfillment import _send_fulfillment_failure_alert
                                        _send_fulfillment_failure_alert(order, err_txt)
                                    except Exception:
                                        pass
                                order.updated_at = now_gmt7()
                                db.commit()
                elif svc_kind == "mxh" or (svc_kind == "locket" and (order.username or order.uid)):
                    try:
                        from services.fulfillment import fulfill_single_order
                        try:
                            fulfill_single_order(
                                oid,
                                force=False,
                                resolve_uid_remote=(svc_kind != "locket"),
                                notify_fail=True,
                                overall_deadline_ts=req_deadline,
                            )
                        except TypeError:
                            fulfill_single_order(
                                oid,
                                force=False,
                                resolve_uid_remote=(svc_kind != "locket"),
                                notify_fail=True,
                            )
                        db.expire_all()
                        order = db.get(models.Order, oid)
                    except Exception as ex_ful:
                        print(f"[check_order_status fulfill warning] {ex_ful}")
            if not order:
                return jsonify({"success": False, "msg": "Không tìm thấy mã đơn hàng."}), 404
            client_order = enrich_order_with_signed_links(order, client_ip)
            res = jsonify(_build_order_status_json(
                order, client_order, exp_ms, server_ms, True,
                is_owner=order_status_caller_is_owner(order, oid),
            ))
            res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return res

        # Lazy expire check BEFORE bank sync (atomic conditional UPDATE prevents clobbering concurrent PAID)
        if order.status == "PENDING" and exp_ms and server_ms >= exp_ms:
            if _atomic_expire_pending_order(db, order.order_id, allowed_statuses=("PENDING",)):
                models.release_refund_voucher_for_order(db, order.order_id)
                bcode_lazy = getattr(order, "batch_code", None) or order.get_extra("batch_code")
                if bcode_lazy:
                    models.release_refund_voucher_for_order(db, bcode_lazy)
            db.commit()
            db.expire_all()
            order = db.get(models.Order, oid)
            if not order:
                return jsonify({"success": False, "msg": "Không tìm thấy mã đơn hàng."}), 404

        # Khi khách đang mở trang chờ thanh toán: tự động kích hoạt kiểm tra ngân hàng ngầm
        # Khóa giãn cách toàn cục 12s (DB + in-process lock) để giảm 98% tải Serverless CPU.
        if order.status in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID"):
            global _last_payment_check_sync_ts
            if _payment_check_sync_lock.acquire(blocking=False):
                try:
                    now_ts = time.monotonic()
                    if (
                        now_ts - _last_payment_check_sync_ts >= _BANK_SYNC_MIN_INTERVAL
                        and models.try_acquire_global_bank_scan_slot(
                            cooldown_seconds=_BANK_SYNC_MIN_INTERVAL,
                            force=False,
                        )
                    ):
                        _last_payment_check_sync_ts = now_ts
                        db.close()
                        models.SessionLocal.remove()
                        try:
                            try:
                                fetch_and_sync_zalopay_bank(force=False, deadline_ts=req_deadline)
                            except TypeError:
                                fetch_and_sync_zalopay_bank(force=False)
                        except Exception as ex_sync:
                            print(f"[check_order_status sync error] {ex_sync}")
                        finally:
                            models.SessionLocal.remove()
                            db = models.SessionLocal()
                        order = db.get(models.Order, oid)
                        if not order:
                            return jsonify({"success": False, "msg": "Không tìm thấy mã đơn hàng."}), 404
                finally:
                    _payment_check_sync_lock.release()

        # Re-check lazy expire after sync (atomic conditional UPDATE)
        if order.status == "PENDING" and exp_ms and int(time.time() * 1000) >= exp_ms:
            if _atomic_expire_pending_order(db, order.order_id, allowed_statuses=("PENDING",)):
                models.release_refund_voucher_for_order(db, order.order_id)
                bcode_lazy2 = getattr(order, "batch_code", None) or order.get_extra("batch_code")
                if bcode_lazy2:
                    models.release_refund_voucher_for_order(db, bcode_lazy2)
            db.commit()
            db.expire_all()
            order = db.get(models.Order, oid)
            if not order:
                return jsonify({"success": False, "msg": "Không tìm thấy mã đơn hàng."}), 404

        can_fulfill = order.status in ("PAID", "PROCESSING", "COMPLETED")
        if can_fulfill:
            models.mark_gift_ready_by_order(db, oid)
            if _is_gift_pending_order_obj(order, db) and str(order.partner_status or "").upper() != "GIFT_READY":
                order.partner_status = "GIFT_READY"
                db.commit()
                order = db.get(models.Order, oid) or order
        partner_status = str(order.partner_status or "").upper()
        svc_kind_post = classify_order_service_type(order, oid)
        if (
            can_fulfill
            and not _is_gift_pending_order_obj(order, db)
            and not order.partner_order_id
            and partner_status not in ("PROCESSING", "RUNNING", "SUCCESS", "FAILED", "ERROR", "GIFT_READY")
            and (req_deadline - time.monotonic()) >= 1.5
        ):
            if svc_kind_post in ("chungsuc", "hotlike"):
                if models.claim_order_for_dispatch(oid, stale_seconds=180, allowed_statuses=("PAID",)):
                    order = db.get(models.Order, oid)
                    if order:
                        order_data = order.to_dict()
                        timed_out_p = False
                        ok_p = False
                        err_p = None
                        try:
                            from services.partners import autonhanh_process_order
                            from services.fulfillment import _call_partner_bounded
                            timed_out_p, ok_p, err_p = _call_partner_bounded(
                                autonhanh_process_order,
                                order_data,
                                force=False,
                                accept_force=False,
                                timeout_sec=min(5.5, max(0.5, (req_deadline - time.monotonic()) - 0.5)),
                            )
                        except Exception as ex_auto:
                            err_p = str(ex_auto)
                        db.expire_all()
                        order = db.get(models.Order, oid)
                        if not order:
                            return jsonify({"success": False, "msg": "Không tìm thấy mã đơn hàng."}), 404
                        if str(order.status or "").upper() == "DISPATCHING":
                            order.status = "PAID"
                            if not (ok_p or order.partner_order_id or str(order.partner_status or "").upper() in ("PROCESSING", "RUNNING", "SUCCESS", "COMPLETED")):
                                err_txt = str(err_p or "Đối tác AutoNhanh báo lỗi.")[:500]
                                order.partner_status = "DISPATCHING" if timed_out_p else "FAILED"
                                order.cancel_reason = err_txt
                                order.set_extra("error_msg", None if timed_out_p else err_txt)
                                order.set_extra("partner_push_error", err_txt)
                                if timed_out_p or "timeout" in err_txt.lower() or "timed out" in err_txt.lower():
                                    order.set_extra("needs_sync_verify", True)
                                try:
                                    from services.fulfillment import _send_fulfillment_failure_alert
                                    _send_fulfillment_failure_alert(order, err_txt)
                                except Exception:
                                    pass
                            order.updated_at = now_gmt7()
                            db.commit()
            elif svc_kind_post == "mxh" or (svc_kind_post == "locket" and (order.username or order.uid)):
                try:
                    from services.fulfillment import fulfill_single_order
                    try:
                        fulfill_single_order(
                            oid,
                            force=False,
                            resolve_uid_remote=(svc_kind_post != "locket"),
                            notify_fail=True,
                            overall_deadline_ts=req_deadline,
                        )
                    except TypeError:
                        fulfill_single_order(
                            oid,
                            force=False,
                            resolve_uid_remote=(svc_kind_post != "locket"),
                            notify_fail=True,
                        )
                    db.expire_all()
                    order = db.get(models.Order, oid)
                    if not order:
                        return jsonify({"success": False, "msg": "Không tìm thấy mã đơn hàng."}), 404
                except Exception as ex_ful_post:
                    print(f"[check_order_status fulfill warning] {ex_ful_post}")

        client_order = enrich_order_with_signed_links(order, client_ip)

        final_srv_ms = int(time.time() * 1000)
        is_paid = models._is_order_paid_status(order.status, order.paid_at)
        res = jsonify(_build_order_status_json(
            order, client_order, exp_ms, final_srv_ms, is_paid,
            is_owner=order_status_caller_is_owner(order, oid),
        ))
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def is_authorized_cron_request() -> bool:
    """
    Chuẩn hóa xác thực Cron endpoint (fail-closed):
    1. Chấp nhận nếu Admin đã đăng nhập hợp lệ.
    2. Bắt buộc biến môi trường CRON_SECRET (hoặc CRON_SECRET_KEY) phải được cấu hình
       và khớp qua Authorization: Bearer <secret>, X-Cron-Secret hoặc ?secret=/?key= (hmac.compare_digest).
    3. KHÔNG chấp nhận User-Agent: vercel-cron/... hay x-vercel-cron giả mạo khi thiếu CRON_SECRET.
    """
    try:
        from routes.admin import is_admin_authenticated
        if is_admin_authenticated():
            return True
    except Exception:
        pass

    expected_secret = str(
        os.environ.get("CRON_SECRET")
        or os.environ.get("CRON_SECRET_KEY")
        or ""
    ).strip()
    if not expected_secret:
        return False

    auth_header = str(request.headers.get("Authorization") or "").strip()
    bearer_secret = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
    provided_secret = str(
        request.headers.get("X-Cron-Secret")
        or bearer_secret
        or request.args.get("secret")
        or request.args.get("key")
        or ""
    ).strip()
    if not provided_secret:
        return False
    return hmac.compare_digest(
        provided_secret.encode("utf-8"),
        expected_secret.encode("utf-8"),
    )


@orders_bp.route("/api/cron/bank-watchdog", methods=["GET", "POST"])
def cron_bank_watchdog():
    """Independent watchdog for the external worker; requires the existing cron secret."""
    if not is_authorized_cron_request():
        return jsonify({"ok": False, "msg": "Unauthorized"}), 401
    from services.admin_watchdog import scan_bank_then_check
    result = scan_bank_then_check()
    return jsonify({
        "ok": True,
        "watchdog": {"ok": True, "bank_scan": result["bank_scan"]},
        "recovery_ok": result["scan_ok"],
    })


@orders_bp.route("/api/cron/expire-orders", methods=["GET", "POST"])
def cron_expire_orders():
    """Cron endpoint to atomically expire stale (>15m) PENDING VietQR orders."""
    if not is_authorized_cron_request():
        return jsonify({"ok": False, "success": False, "msg": "Unauthorized"}), 401

    # Scan before expiring: a payment that arrived in time is treated as late once its order is EXPIRED.
    try:
        from services.admin_watchdog import scan_bank_then_check
        scan_bank_then_check()
    except Exception:
        current_app.logger.exception("cron bank scan check failed")
    expired_count = models.expire_stale_qr_orders()
    mother_balance = None
    try:
        from services.partners import fetch_mother_balance_and_alert
        mother_balance = fetch_mother_balance_and_alert(force=False)
    except Exception:
        pass
    catalog_sync = None
    try:
        import services.partners as _partners_mod
        auto_sync_fn = getattr(_partners_mod, "auto_sync_partner_catalog_if_stale", None)
        if callable(auto_sync_fn):
            catalog_sync = auto_sync_fn(max_age_seconds=600)
    except Exception:
        catalog_sync = None
    try:
        from services.revenue_automation import run_premium_renewal_reminders
        # This existing daily cron is idempotent; only run once per local day even when
        # invoked repeatedly by Vercel Schedules and the backup GitHub workflow.
        from datetime import datetime
        if now_gmt7().hour == 9 and now_gmt7().minute < 10:
            run_premium_renewal_reminders(days_before=3)
    except Exception:
        pass
    return jsonify({
        "success": True,
        "expired_count": expired_count,
        "mother_balance": mother_balance,
        "catalog_sync": catalog_sync,
        "server_time": int(time.time() * 1000),
    })


_LOOKUP_RATE_BUCKETS: dict[str, list[float]] = {}
_LOOKUP_RATE_LOCK = threading.Lock()
_LOOKUP_RATE_WINDOW_SEC = 60.0
_LOOKUP_RATE_MAX_REQ = 30


def reset_lookup_rate_limit() -> None:
    with _LOOKUP_RATE_LOCK:
        _LOOKUP_RATE_BUCKETS.clear()


def _consume_lookup_rate_limit(client_ip: str) -> bool:
    now_m = time.monotonic()
    key = str(client_ip or "127.0.0.1").strip()[:64] or "127.0.0.1"
    with _LOOKUP_RATE_LOCK:
        if len(_LOOKUP_RATE_BUCKETS) > 4096:
            stale = [k for k, v in _LOOKUP_RATE_BUCKETS.items() if not v or (now_m - v[-1]) >= _LOOKUP_RATE_WINDOW_SEC]
            for k in stale:
                _LOOKUP_RATE_BUCKETS.pop(k, None)
        bucket = [ts for ts in _LOOKUP_RATE_BUCKETS.get(key, []) if (now_m - ts) < _LOOKUP_RATE_WINDOW_SEC]
        if len(bucket) >= _LOOKUP_RATE_MAX_REQ:
            _LOOKUP_RATE_BUCKETS[key] = bucket
            return False
        bucket.append(now_m)
        _LOOKUP_RATE_BUCKETS[key] = bucket
        return True


@orders_bp.route("/api/order/cancel", methods=["POST"])
def cancel_customer_order():
    """Cancel a single, demonstrably unpaid order from its original checkout browser."""
    if not request.is_json:
        return jsonify({"ok": False, "msg": "Yêu cầu không hợp lệ."}), 415
    fetch_site = str(request.headers.get("Sec-Fetch-Site") or "").lower()
    origin = request.headers.get("Origin") or request.headers.get("Referer")
    if fetch_site and fetch_site not in ("same-origin", "none"):
        return jsonify({"ok": False, "msg": "Nguồn yêu cầu không được phép."}), 403
    if origin and urllib.parse.urlsplit(origin).netloc.lower() != request.host.lower():
        return jsonify({"ok": False, "msg": "Nguồn yêu cầu không được phép."}), 403
    data = safe_json_dict(request)
    oid = safe_str(data.get("order_id"), max_len=64).upper()
    token = safe_str(data.get("token") or data.get("order_token"), max_len=160)
    if not oid:
        return jsonify({"ok": False, "msg": "Vui lòng cung cấp mã đơn."}), 400
    from services.order_lookup_service import verify_lookup_session_cookie
    verified_oid, _ = verify_lookup_session_cookie(request, expected_order_id=oid)
    if not _consume_lookup_rate_limit(get_client_ip()):
        return jsonify({"ok": False, "msg": "Bạn thao tác quá nhanh."}), 429
    db = models.SessionLocal()
    try:
        from sqlalchemy import or_
        order = db.query(models.Order).filter(models.Order.order_id == oid).with_for_update().first()
        token_ok = bool(order and token and hmac.compare_digest(str(order.token or "").encode("utf-8"), token.encode("utf-8")))
        if not order or not order_owned_by_current_browser(order) or not (token_ok or verified_oid == oid):
            return jsonify({"ok": False, "msg": "Không xác minh được quyền hủy đơn."}), 403
        if order.batch_code or order.get_extra("batch_code"):
            return jsonify({"ok": False, "msg": "Giỏ hàng gộp cần được hỗ trợ hủy toàn bộ; hãy liên hệ DTHub."}), 409
        if str(order.status or "").upper() == "CANCELLED":
            return jsonify({"ok": True, "status": "CANCELLED", "order_id": oid, "msg": "Đơn đã được hủy."})
        received_tx = db.query(models.ProcessedTransaction.transaction_id).filter(
            models.ProcessedTransaction.matched_order_id == oid
        ).first()
        if received_tx or order.get_extra("partial_paid_total") or order.get_extra("paid_by_voucher"):
            return jsonify({"ok": False, "msg": "Không thể hủy đơn đã nhận thanh toán. Vui lòng liên hệ hỗ trợ."}), 409
        changed = db.query(models.Order).filter(
            models.Order.order_id == oid,
            models.Order.status.in_(("PENDING", "WAITING_PAYMENT")),
            models.Order.paid_at.is_(None),
            or_(models.Order.bank_trans_id.is_(None), models.Order.bank_trans_id == ""),
            or_(models.Order.partner_order_id.is_(None), models.Order.partner_order_id == ""),
            or_(models.Order.is_notified.is_(False), models.Order.is_notified.is_(None)),
        ).update({
            "status": "CANCELLED",
            "partner_status": "CANCELLED",
            "cancel_reason": safe_str(data.get("reason"), max_len=300) or "Khách hàng hủy trước thanh toán",
            "updated_at": now_gmt7(),
        }, synchronize_session=False)
        if changed != 1:
            db.rollback()
            return jsonify({"ok": False, "msg": "Không thể hủy đơn ở trạng thái hiện tại. Vui lòng liên hệ hỗ trợ."}), 409
        models.release_refund_voucher_for_order(db, oid)
        db.commit()
        return jsonify({"ok": True, "status": "CANCELLED", "order_id": oid, "msg": "Đã hủy đơn. Không chuyển tiền theo mã QR cũ."})
    except Exception:
        db.rollback()
        current_app.logger.exception("Customer cancellation failed")
        return jsonify({"ok": False, "msg": "Không thể hủy đơn lúc này."}), 500
    finally:
        db.close()


def _verified_lookup_order(order, current_user, *, token="", phone="", cookie_oid=""):
    """Private lookup data is accessible only with real owner/capability proof."""
    order_uid = str(getattr(order, "user_id", "") or "")
    oid = str(order.order_id or "").upper()
    if order_uid and current_user and str(current_user.get("id") or "") == order_uid:
        return True
    if order_owned_by_current_browser(order):
        return True
    expected_token = str(order.token or "")
    if expected_token and token and hmac.compare_digest(expected_token.encode(), token.encode()):
        return True
    # A verified guest lookup session (or exact matching code+phone) cannot
    # bypass the linked account requirement on a registered order.
    if not order_uid and cookie_oid and cookie_oid == oid:
        return True
    stored_phone = normalize_phone_vn(order.zalo or "")
    return bool(not order_uid and len(phone) >= 9 and stored_phone
                and hmac.compare_digest(stored_phone.encode(), phone.encode()))


@orders_bp.route("/api/orders/lookup", methods=["GET", "POST"])
@orders_bp.route("/api/order/lookup", methods=["GET", "POST"])
def lookup_orders():
    # Keep legacy query aliases, but do not expose a person's order history from
    # a publicly known phone number or target alone.
    data = safe_json_dict(request) if request.method == "POST" else request.args
    q = safe_str(data.get("query") or data.get("order_id") or data.get("order_code") or data.get("keyword") or data.get("q"), max_len=256)
    provided_code = safe_str(data.get("order_id") or data.get("order_code"), max_len=64).upper()
    provided_phone = normalize_phone_vn(safe_str(data.get("phone") or data.get("zalo"), max_len=32))
    proof_token = safe_str(data.get("token") or data.get("order_token") or request.headers.get("X-Order-Token"), max_len=160)

    if not q:
        return jsonify({"ok": False, "success": False, "msg": "Vui lòng nhập mã đơn hàng để tra cứu."}), 400

    client_ip = get_client_ip()
    if not _consume_lookup_rate_limit(client_ip):
        res_429 = jsonify({"ok": False, "success": False, "msg": "Bạn tra cứu quá nhanh, vui lòng thử lại sau 1 phút."})
        res_429.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res_429, 429

    q_clean = q.upper()
    norm_phone = normalize_phone_vn(q)
    is_exact_phone = bool(
        norm_phone
        and len(norm_phone) >= 10
        and norm_phone.startswith("0")
        and not re.search(r"[A-Za-z/@]", q)
    )

    from services.auth_session import get_current_user
    from services.order_lookup_service import verify_lookup_session_cookie, set_lookup_session_cookie
    current_user = get_current_user()
    verified_oid, _ = verify_lookup_session_cookie(request)
    current_user_id = str((current_user or {}).get("id") or "")

    def private_not_found():
        response = jsonify({"ok": True, "success": True, "orders": [], "results": [],
                            "requires_verification": True,
                            "msg": "Nhập đầy đủ mã đơn và SĐT đã đặt tại trang Tra cứu, hoặc đăng nhập để xem đơn của mình."})
        set_no_store(response)
        return response

    db = models.SessionLocal()
    try:
        matched = []
        is_exact_order_id = False
        matched_batch_payload = None
        # Explicit code+phone can verify one guest order or cart, never an
        # entire history. Keep the search input backwards-compatible.
        proof_phone = provided_phone
        if provided_code and is_exact_phone:
            proof_phone = norm_phone
            q_clean = provided_code
            is_exact_phone = False
        if is_exact_phone:
            if not current_user_id:
                return private_not_found()
            from sqlalchemy import or_ as sa_or_
            tail9 = norm_phone[-9:]
            tail4 = norm_phone[-4:]
            phone_candidates = (
                db.query(models.Order)
                .filter(
                    models.Order.user_id == current_user_id,
                    models.Order.zalo.isnot(None),
                    models.Order.zalo != "",
                    sa_or_(
                        models.Order.zalo == norm_phone,
                        models.Order.zalo.like(f"%{tail9}"),
                        models.Order.zalo.like(f"%{tail4}"),
                    ),
                )
                .order_by(models.Order.created_at.desc())
                .limit(250)
                .all()
            )
            matched = [
                o for o in phone_candidates
                if normalize_phone_vn(o.zalo) == norm_phone
            ][:15]
        else:
            order = db.query(models.Order).filter(models.Order.order_id == q_clean).first()
            if order:
                if not _verified_lookup_order(order, current_user, token=proof_token,
                                              phone=proof_phone, cookie_oid=verified_oid):
                    return private_not_found()
                matched = [order]
                is_exact_order_id = True
            else:
                # 1. Check cart batch by batch_code (Order.batch_code or CartBatch table)
                batch_children = _query_batch_orders(db, q_clean) if re.fullmatch(r"[A-Z0-9_-]{3,64}", q_clean) else []
                cart_batch_row = (
                    db.query(models.CartBatch).filter(models.CartBatch.batch_code == q_clean).first()
                    if hasattr(models, "CartBatch")
                    else None
                )
                if batch_children or cart_batch_row:
                    # Child credentials may not authorize unrelated children.
                    # Original checkout browser, registered owner, or full
                    # batch code + matching guest phone must cover every row.
                    if not batch_children or not all(
                        _verified_lookup_order(ch, current_user,
                                               phone=proof_phone, cookie_oid=verified_oid)
                        or (verified_oid == q_clean and not getattr(ch, "user_id", None))
                        for ch in batch_children
                    ):
                        return private_not_found()
                    now_dt = now_gmt7()
                    # Lazy expire pending batch orders past 15m (atomic conditional UPDATE)
                    dirty_batch = False
                    for ch in batch_children:
                        ch_exp = ch.expires_at or (ch.created_at + timedelta(minutes=15) if ch.created_at else None)
                        if request.method == "POST" and ch.status == "PENDING" and ch_exp:
                            exp_cmp = ch_exp if ch_exp.tzinfo is not None else ch_exp.replace(tzinfo=VN_TZ)
                            if now_dt > exp_cmp:
                                if _atomic_expire_pending_order(db, ch.order_id, allowed_statuses=("PENDING",)):
                                    dirty_batch = True
                                    try:
                                        with db.begin_nested():
                                            models.release_refund_voucher_for_order(db, ch.order_id)
                                            models.release_refund_voucher_for_order(db, q_clean)
                                    except Exception:
                                        pass
                    if dirty_batch:
                        db.commit()
                        batch_children = _query_batch_orders(db, q_clean) or batch_children
                        if cart_batch_row and all(c.status == "EXPIRED" for c in batch_children):
                            cart_batch_row.status = "EXPIRED"
                            db.commit()

                    cfg_lu = config_manager.load_config() or {}
                    pay_lu = cfg_lu.get("payment") if isinstance(cfg_lu.get("payment"), dict) else {}
                    b_name = (cart_batch_row.bank_name if cart_batch_row and cart_batch_row.bank_name else pay_lu.get("bank_name") or "BVBank (ZaloPay)")
                    b_acc = (cart_batch_row.account_number if cart_batch_row and cart_batch_row.account_number else pay_lu.get("account_number") or "")
                    b_holder = (cart_batch_row.account_name if cart_batch_row and cart_batch_row.account_name else pay_lu.get("account_name") or "")

                    if batch_children:
                        # Auto-Rescue stuck paid/processing CARTxxxxxx batches synchronously with strict idempotency
                        try:
                            from services.fulfillment import rescue_stuck_batch_if_needed, compute_batch_aggregate_status
                            if request.method == "POST" and rescue_stuck_batch_if_needed(db, q_clean, resolve_uid_remote=True):
                                batch_children = _query_batch_orders(db, q_clean) or batch_children
                                if hasattr(models, "CartBatch"):
                                    cart_batch_row = db.get(models.CartBatch, q_clean)
                        except Exception as ex_rescue:
                            db.rollback()
                            print(f"[lookup_orders batch auto-rescue warning] {q_clean}: {ex_rescue}")

                        # Live sync external running orders (Hotlike/ChungSức/MXH) that already have partner_order_id
                        synced_any_child = False
                        for ch in batch_children:
                            ch_st = str(ch.status or "").upper()
                            if request.method == "POST" and ch_st in ("PAID", "PROCESSING") and ch.partner_order_id:
                                try:
                                    with db.begin_nested():
                                        if ch.service_type in ("hotlike", "chungsuc") or ch.order_id.startswith(("HL", "CS")):
                                            from services.partners import sync_autonhanh_order_live
                                            sync_autonhanh_order_live(ch, db=db, force=False)
                                            synced_any_child = True
                                        elif ch.service_type == "mxh" or ch.order_id.startswith("TT"):
                                            from services.partners import sync_smm_order_live
                                            sync_smm_order_live(ch, db=db, force=False)
                                            synced_any_child = True
                                except Exception:
                                    pass
                        if synced_any_child:
                            db.commit()
                            try:
                                from services.fulfillment import sync_cart_batch_status
                                sync_cart_batch_status(db, q_clean)
                            except Exception:
                                db.rollback()
                            batch_children = _query_batch_orders(db, q_clean) or batch_children

                        formatted_b = _format_batch_response(
                            batch_children, q_clean, b_name, b_acc, b_holder, reused=False, db=db, client_ip=client_ip
                        )
                        child_by_oid = {
                            str(ch.order_id or "").strip().upper(): ch
                            for ch in batch_children
                            if getattr(ch, "order_id", None)
                        }
                        gift_base_url = models.resolve_gift_public_base_url()
                        batch_items_clean = formatted_b.get("orders") or []
                        for it in batch_items_clean:
                            if not isinstance(it, dict):
                                continue
                            ch_oid = str(it.get("order_id") or it.get("order_code") or "").strip()
                            ch_obj = child_by_oid.get(ch_oid.upper())
                            ch_st = (ch_obj.status if ch_obj is not None else None) or it.get("status")
                            ch_paid_at = (ch_obj.paid_at if ch_obj is not None else None) or it.get("paid_at")
                            ch_is_paid = models._is_order_paid_status(ch_st, ch_paid_at)
                            gift_info = models.get_gift_link_summary_by_order(db, ch_oid) if ch_oid else None
                            has_gift_extra = bool(ch_obj.get_extra("is_gift")) if (ch_obj is not None and hasattr(ch_obj, "get_extra")) else False
                            has_gift_partner = str((ch_obj.partner_status if ch_obj is not None else it.get("partner_status")) or "").strip().upper() == "GIFT_READY"
                            has_gift_pending = any(
                                str(it.get(fld) or (getattr(ch_obj, fld, "") if ch_obj is not None else "") or "").strip().upper() == "GIFT_PENDING"
                                for fld in ("target", "code", "username", "link", "uid")
                            )
                            ch_is_gift = bool(
                                gift_info is not None
                                or it.get("is_gift")
                                or has_gift_extra
                                or has_gift_partner
                                or has_gift_pending
                                or (ch_obj is not None and models.is_gift_order(db, ch_obj))
                            )
                            if ch_is_gift:
                                if gift_info is not None:
                                    ch_claim_st = str(gift_info.get("claim_status") or "WAITING_PAYMENT").strip().upper()
                                    if ch_claim_st == "WAITING_PAYMENT" and ch_is_paid:
                                        try:
                                            models.sync_gift_status_from_order(db, ch_oid)
                                        except Exception:
                                            pass
                                        ch_claim_st = "READY"
                                else:
                                    ch_claim_st = "READY" if ch_is_paid else "WAITING_PAYMENT"
                                ch_tok = str(
                                    (gift_info.get("gift_token") if gift_info else None)
                                    or it.get("gift_token")
                                    or (ch_obj.get_extra("gift_token") if ch_obj is not None and hasattr(ch_obj, "get_extra") else None)
                                    or ""
                                ).strip()
                                it["is_gift"] = True
                                it["zalo"] = None
                                it["zalo_masked"] = None
                                if ch_is_paid:
                                    ch_gift_status = "claimed" if ch_claim_st == "CLAIMED" else "waiting_claim"
                                    it["gift_url"] = f"{gift_base_url}/gift/{ch_tok}" if ch_tok else None
                                    if ch_tok:
                                        it["gift_token"] = ch_tok
                                    else:
                                        it.pop("gift_token", None)
                                    it["gift_status"] = ch_gift_status
                                    it["gift_claim_status"] = ch_claim_st
                                    it["gift_claimed_at"] = gift_info.get("claimed_at") if (gift_info and ch_claim_st == "CLAIMED") else None
                                    it["is_gift_waiting_claim"] = bool(ch_claim_st in ("READY", "WAITING_PAYMENT"))
                                    if it["is_gift_waiting_claim"]:
                                        it["status_text"] = "Đã thanh toán — Chờ người nhận mở quà"
                                else:
                                    it["gift_url"] = None
                                    it.pop("gift_token", None)
                                    it["gift_status"] = "waiting_payment"
                                    it["gift_claim_status"] = "WAITING_PAYMENT"
                                    it["gift_claimed_at"] = None
                                    it["is_gift_waiting_claim"] = True
                            else:
                                it["is_gift"] = False
                                it["gift_url"] = None
                                it.pop("gift_token", None)
                                it["gift_status"] = None
                                it["gift_claim_status"] = None
                                it["gift_claimed_at"] = None
                                it["is_gift_waiting_claim"] = False
                        agg_st = models.compute_batch_aggregate_status(batch_children)
                        v_code = batch_children[0].get_extra("voucher_code") or (cart_batch_row.voucher_code if cart_batch_row else None)
                        v_disc = int(batch_children[0].get_extra("batch_voucher_discount") or (cart_batch_row.voucher_discount if cart_batch_row else 0) or 0)
                        v_init = int(batch_children[0].get_extra("voucher_initial_amount") or (cart_batch_row.voucher_initial_amount if cart_batch_row else 0) or 0)
                        v_rem = batch_children[0].get_extra("voucher_remaining_after")
                        if v_rem is None and cart_batch_row is not None:
                            v_rem = cart_batch_row.voucher_remaining_after
                        any_customer_update = any(bool(it.get("needs_customer_update")) for it in batch_items_clean if isinstance(it, dict))
                        agg_st_up = str(agg_st or "").strip().upper()
                        batch_dispatching = bool(
                            agg_st_up in ("DISPATCHING", "COORDINATING", "PAID_PENDING", "MANUAL_REVIEW")
                            and not any_customer_update
                        )
                        batch_tracking = models.compute_public_order_tracking_state(
                            {"order_id": q_clean, "service_type": "cart", "status": agg_st_up},
                            log_unknown=False,
                        )
                        first_completed_child = next(
                            (
                                it.get("order_id")
                                for it in batch_items_clean
                                if isinstance(it, dict)
                                and str(it.get("status") or "").upper() in ("COMPLETED", "DONE", "SUCCESS")
                                and it.get("order_id")
                            ),
                            None,
                        )
                        is_batch_completed = agg_st_up in ("COMPLETED", "DONE", "SUCCESS")
                        batch_status_text = (
                            models.PUBLIC_DISPATCHING_STATUS_TEXT
                            if batch_dispatching
                            else ("Thất bại" if agg_st_up == "FAILED" else formatted_b.get("status_text"))
                        )
                        matched_batch_payload = {
                            **formatted_b,
                            "order_id": q_clean,
                            "order_code": q_clean,
                            "batch_code": q_clean,
                            "is_cart_batch": True,
                            "service_type": "cart",
                            "package_name": f"Giỏ Hàng Gộp ({len(batch_children)} món)",
                            "status": agg_st,
                            "is_system_dispatching": batch_dispatching,
                            "is_terminal_negative": batch_tracking["is_terminal_negative"],
                            "progress_percent": batch_tracking["progress_percent"],
                            "progress": batch_tracking["progress_percent"],
                            "pipeline_step": batch_tracking["pipeline_step"],
                            "display_status": "DISPATCHING" if batch_dispatching else agg_st,
                            "status_text": batch_status_text,
                            "note": models.PUBLIC_DISPATCHING_NOTE if batch_dispatching else None,
                            "zalo": batch_children[0].zalo or (cart_batch_row.zalo if cart_batch_row else ""),
                            "items": batch_items_clean,
                            "voucher_code": v_code,
                            "voucher_discount": v_disc,
                            "voucher_initial_amount": v_init,
                            "voucher_remaining_after": v_rem,
                            "can_review": bool(is_batch_completed),
                            **(
                                {
                                    "review_url": f"/danh-gia?order={first_completed_child or q_clean}",
                                    "support_ticket_prefill": {"order_code": q_clean},
                                }
                                if is_batch_completed
                                else {}
                            ),
                        }
                    elif cart_batch_row:
                        # Auto-clean orphaned CartBatch row that has 0 remaining child orders
                        try:
                            db.delete(cart_batch_row)
                            db.commit()
                        except Exception:
                            db.rollback()
                        matched_batch_payload = None
                elif len(q) >= 3:
                    from sqlalchemy import or_, and_
                    clean_u = clean_locket_username(q)
                    like_q = f"%{q}%"
                    matched = db.query(models.Order).filter(
                        or_(
                            and_(
                                models.Order.service_type.isnot(None),
                                models.Order.service_type != "",
                                models.Order.service_type != "locket",
                            ),
                            and_(
                                or_(models.Order.service_type.is_(None), models.Order.service_type == ""),
                                ~models.Order.order_id.like("LK%"),
                                ~models.Order.order_id.like("DIRECT%"),
                            ),
                        ),
                        or_(
                            models.Order.uid == q,
                            models.Order.code.ilike(q),
                            models.Order.username.ilike(clean_u),
                            models.Order.link.ilike(like_q),
                            models.Order.target.ilike(like_q),
                        )
                    ).order_by(models.Order.created_at.desc()).limit(10).all()

        if matched_batch_payload is not None:
            safe_batch_payload = models.mask_public_lookup_payload(matched_batch_payload)
            res = jsonify({
                "ok": True,
                "success": True,
                "orders": [safe_batch_payload],
                "results": [safe_batch_payload],
                "is_cart_batch": True,
            })
            if proof_phone:
                set_lookup_session_cookie(res, q_clean, request)
            res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return res

        # Filter out deleted orders
        try:
            from app import get_deleted_order_ids
            deleted_ids = get_deleted_order_ids()
            matched = [o for o in matched if str(o.order_id).strip().upper() not in deleted_ids]
        except Exception:
            pass

        # Target identifiers/URLs are not secrets. Before any external sync or
        # serialization, restrict searches to the customer's own session/browser.
        if not is_exact_order_id and not is_exact_phone:
            matched = [
                o for o in matched
                if not is_locket_order_classification(o)
                and ((current_user_id and str(getattr(o, "user_id", "") or "") == current_user_id)
                     or order_owned_by_current_browser(o))
            ]
        if not matched:
            return private_not_found()

        # Auto-Rescue stuck paid single orders (idempotent) + realtime sync SMM & AutoNhanh
        matched_ids = [o.order_id for o in matched[:15]]
        rescued_any = False
        try:
            from services.fulfillment import rescue_stuck_order_if_needed
            for oid_r in matched_ids[:10] if request.method == "POST" else []:
                o_ref = db.get(models.Order, oid_r)
                if o_ref and rescue_stuck_order_if_needed(db, o_ref, resolve_uid_remote=is_exact_order_id):
                    rescued_any = True
        except Exception as ex_res_single:
            db.rollback()
            print(f"[lookup single auto-rescue warning] {ex_res_single}")

        if rescued_any:
            matched = [o for o in (db.get(models.Order, oid_r) for oid_r in matched_ids) if o is not None]

        for o in matched[:10] if request.method == "POST" else []:
            if o.service_type in ("hotlike", "chungsuc") or o.order_id.startswith(("HL", "CS")):
                if o.partner_order_id and o.status in ("PAID", "PROCESSING"):
                    try:
                        with db.begin_nested():
                            from services.partners import sync_autonhanh_order_live
                            sync_autonhanh_order_live(o, db=db, force=False)
                    except Exception as ex_sync:
                        print(f"[lookup hotlike sync error] {ex_sync}")
            elif (o.service_type == "mxh" or o.order_id.startswith("TT")) and o.status in ("PROCESSING", "PAID") and o.partner_order_id:
                try:
                    with db.begin_nested():
                        from services.partners import sync_smm_order_live
                        sync_smm_order_live(o, db=db, force=True)
                except Exception as ex_sync:
                    print(f"[lookup sync error] {ex_sync}")
        db.commit()
        # Keep session open and serialize every ORM row cleanly into plain dicts before db.close()
        matched = [o for o in (db.get(models.Order, oid_r) for oid_r in matched_ids[:10]) if o is not None]

        if is_exact_phone:
            # Tra cứu bằng SĐT Zalo chỉ xem danh sách tóm tắt (che thông tin nhạy cảm & ẩn mã đơn/mục tiêu đầy đủ)
            summary_results = []
            for o in matched[:10]:
                item = models.build_public_lookup_item(o, db=db)
                oid = str(o.order_id).strip().upper()
                masked_id = f"{oid[:2]}-***{oid[-3:]}" if len(oid) > 5 else f"***{oid[-2:]}"
                raw_tgt = o.username or o.uid or o.link or o.code or o.target or ""
                masked_tgt = item.get("target_masked") or models.mask_sensitive_target(raw_tgt)
                item.update({
                    "order_id": masked_id,
                    "order_code": masked_id,
                    "content": masked_id,
                    "zalo": models.mask_phone_public(o.zalo),
                    "username": None,
                    "uid": None,
                    "link": None,
                    "code": None,
                    "target": masked_tgt or None,
                    "target_masked": masked_tgt or None,
                    "avatar_url": None,
                    "bank_trans_id": None,
                    "delivery_info": None,
                    "amount": None,
                    "amount_formatted": None,
                    "item_amount": None,
                    "item_amount_formatted": None,
                    "token": None,
                    "qr_url": None,
                    "dns_link": None,
                    "module_link": None,
                    "track_url": None,
                    "telegram_start_param": None,
                    "telegram_link_url": None,
                    "show_locket_vip_config": False,
                    "gift_url": None,
                    "gift_token": None,
                    "gift_status": None,
                    "is_summary": True,
                    "requires_full_id": True,
                    "note": "Nhập chính xác Mã đơn hàng đầy đủ để xem chi tiết tiến độ và tài nguyên đơn hàng!",
                })
                summary_results.append(
                    _attach_order_tracking_extras(
                        models.mask_public_lookup_payload(item),
                        o,
                        allow_review_and_ticket=False,
                    )
                )
            res = jsonify({
                "ok": True,
                "success": True,
                "orders": summary_results,
                "results": summary_results,
                "is_phone_summary": True
            })
            res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return res

        results = []
        for o in matched[:10]:
            results.append(
                serialize_full_lookup_order(o, client_ip, db=db, include_signed_vip=is_exact_order_id)
            )

        res = jsonify({"ok": True, "success": True, "orders": results, "results": results})
        if proof_phone and is_exact_order_id and results:
            set_lookup_session_cookie(res, q_clean, request)
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@orders_bp.route("/api/order/sync-progress/<order_id>", methods=["POST"])
def sync_order_progress(order_id):
    # Unlike read-only tracking, this endpoint may call external providers and
    # commit state. Reject cross-origin browser requests and throttle refreshes.
    fetch_site = str(request.headers.get("Sec-Fetch-Site") or "").lower()
    origin = request.headers.get("Origin") or request.headers.get("Referer")
    if fetch_site and fetch_site not in ("same-origin", "none"):
        return jsonify({"success": False, "msg": "Nguồn yêu cầu không được phép."}), 403
    if origin and urllib.parse.urlsplit(origin).netloc.lower() != request.host.lower():
        return jsonify({"success": False, "msg": "Nguồn yêu cầu không được phép."}), 403
    oid = str(order_id).strip().upper()
    client_ip = get_client_ip()
    if not _consume_lookup_rate_limit(client_ip):
        return jsonify({"success": False, "msg": "Bạn thao tác quá nhanh."}), 429
    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter_by(order_id=oid).first()
        from routes.admin import is_admin_authenticated
        from services.auth_session import get_current_user
        from services.order_lookup_service import verify_lookup_session_cookie
        data = safe_json_dict(request)
        provided_token = safe_str(data.get("token") or request.headers.get("X-Order-Token"), max_len=160)
        current_user = get_current_user(request)
        verified_oid, _ = verify_lookup_session_cookie(request, expected_order_id=oid)
        authorized = bool(order and (
            is_admin_authenticated()
            or (current_user and order.user_id and str(current_user.get("id") or "") == str(order.user_id))
            or verified_oid == oid
            or (order.get_extra("order_client_scope_hash") and order_owned_by_current_browser(order))
            or (order.token and provided_token and hmac.compare_digest(
                str(order.token).encode("utf-8"), provided_token.encode("utf-8")
            ))
        ))
        if not authorized:
            return jsonify({"success": False, "msg": "Vui lòng xác minh đơn hàng tại trang Tra cứu trước khi cập nhật tiến độ.", "requires_verification": True}), 403

        if order.service_type in ("hotlike", "chungsuc") or order.order_id.startswith(("HL", "CS")):
            from services.partners import sync_autonhanh_order_live
            sync_autonhanh_order_live(order, db=db, force=True)
        else:
            from services.partners import sync_smm_order_live
            sync_smm_order_live(order, db=db, force=True)
        db.commit()
        db.refresh(order)

        client_order = enrich_order_with_signed_links(order, client_ip)
        res = jsonify({"success": True, "order": client_order})
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@orders_bp.route("/api/order/review", methods=["POST"])
def submit_review():
    data = safe_json_dict(request)
    order_id = safe_str(data.get("order_id"), max_len=64).upper()
    if not order_id:
        return jsonify({"success": False, "msg": "Thiếu mã đơn hàng."}), 400
    ok_r, rating, r_err = parse_strict_int_bounded(
        data.get("rating") if data.get("rating") is not None else 5,
        min_v=1,
        max_v=5,
        label="Điểm đánh giá",
    )
    if not ok_r:
        return jsonify({"success": False, "msg": r_err}), 400
    comment = safe_str(data.get("comment"), max_len=500)
    provided_token = safe_str(data.get("token") or data.get("order_token") or request.headers.get("X-Order-Token"), max_len=128)
    provided_phone = normalize_phone_vn(safe_str(data.get("zalo") or data.get("phone"), max_len=32))

    # Checked before the order is loaded: the check uses (and closes) the same thread-local session.
    is_admin = order_status_caller_identity()[0]
    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter_by(order_id=order_id).first()
        if not order and is_admin:
            return jsonify({"success": False, "msg": "Không tìm thấy đơn hàng."}), 404

        # Ownership first, with one answer for "no such order" and "not your order".
        if not is_admin:
            order_tok = str(order.token or "").strip() if order else ""
            order_phone = normalize_phone_vn(order.zalo or "") if order else ""
            tok_ok = bool(order_tok and provided_token and hmac.compare_digest(provided_token, order_tok))
            phone_ok = bool(order_phone and provided_phone and provided_phone == order_phone)
            if not (tok_ok or phone_ok):
                return jsonify({"success": False, "msg": "Cần xác thực chủ đơn hàng (token đơn hoặc SĐT Zalo đã đặt) để gửi đánh giá."}), 403

        if str(order.status or "").upper() not in ("PAID", "PROCESSING", "COMPLETED", "DONE"):
            return jsonify({"success": False, "msg": "Chỉ đơn hàng đã thanh toán mới có thể gửi đánh giá."}), 400

        existing_rev = db.query(models.Review).filter_by(order_id=order_id).first()
        if existing_rev is not None:
            return jsonify({"success": False, "msg": "Đơn hàng này đã được đánh giá trước đó."}), 409

        order.rating = rating
        order.review_comment = comment

        rev = models.Review(
            order_id=order_id,
            service_type=order.service_type,
            rating=rating,
            comment=comment,
            customer_name=mask_phone(order.zalo) if order.zalo else "Khách Hàng VIP"
        )
        from sqlalchemy.exc import IntegrityError
        db.add(rev)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return jsonify({"success": False, "msg": "Đơn hàng này đã được đánh giá trước đó."}), 409
        return jsonify({"success": True, "msg": "Cảm ơn bạn đã gửi đánh giá!"})
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# ========================================================
# HMAC SIGNED DOWNLOAD ROUTES & PROTECTED MODULE/DNS
# ========================================================
def _authorize_locket_vip_download(db, oid: str = "", token: str = "", gift_token: str = "", expires: str = "", uid: str = ""):
    """Strict DB + token/HMAC paywall check for all Locket VIP assets."""
    try:
        from routes.admin import is_admin_authenticated
        if is_admin_authenticated():
            if oid:
                order = db.query(models.Order).filter_by(order_id=oid).first()
                if order and is_locket_vip_order(order, db):
                    return True, order
            return True, None
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass

    if gift_token:
        gift = db.query(models.GiftLink).filter_by(gift_token=gift_token).first()
        if gift and str(gift.claim_status or "").upper() == "CLAIMED":
            order = db.query(models.Order).filter_by(order_id=gift.order_code).first() if gift.order_code else None
            if models.is_claimed_locket_vip_gift(gift, order):
                return True, order
        return False, None

    if oid and token:
        order = db.query(models.Order).filter_by(order_id=oid).first()
        if not order or not is_locket_vip_order(order, db):
            return False, None
        if verify_hmac_video_token(order.order_id, token, order.token):
            return True, order
        if expires:
            client_ip = get_client_ip()
            uid_candidates = [uid, order.uid, order.username, order.order_id]
            for cand in uid_candidates:
                if cand:
                    ok_h, _ = verify_hmac_download_token(cand, expires, client_ip, token, order_id=order.order_id)
                    if ok_h:
                        return True, order
        return False, None

    if token and not oid:
        order = db.query(models.Order).filter_by(token=token).first()
        if order and is_locket_vip_order(order, db):
            return True, order

    return False, None


@orders_bp.route("/api/download/module")
def download_hmac_signed_module():
    """
    Route Backend tải Module Shadowrocket với chữ ký HMAC ràng buộc order_id:
    ?token=...&expires=...&uid=...&order_id=...
    Kiểm tra IP, thời hạn 10 phút, trạng thái thanh toán DB và tối đa 3 lần tải.
    """
    token = safe_str(request.args.get("token"), max_len=256)
    expires = safe_str(request.args.get("expires"), max_len=64)
    uid = safe_str(request.args.get("uid"), max_len=128)
    oid_param = safe_str(request.args.get("order_id"), max_len=64).upper()
    client_ip = get_client_ip()

    if not oid_param:
        return jsonify({"success": False, "msg": "Từ chối truy cập: Thiếu mã đơn hàng hợp lệ."}), 403

    is_valid, reason = verify_hmac_download_token(uid, expires, client_ip, token, order_id=oid_param)
    if not is_valid:
        return jsonify({"success": False, "msg": f"Từ chối truy cập: {reason}"}), 403

    db = models.SessionLocal()
    try:
        order_chk = db.query(models.Order).filter_by(order_id=oid_param).first()
        if not order_chk or not is_locket_vip_order(order_chk, db):
            return jsonify({"success": False, "msg": "Truy cập bị từ chối. Chỉ đơn Locket Gold (Giữ Gold Vĩnh Viễn) đã thanh toán mới được tải."}), 403
        cutoff = now_gmt7() - timedelta(minutes=10)
        dl_count = db.query(models.ActivationLog).filter(
            models.ActivationLog.uid == str(uid).strip(),
            models.ActivationLog.action_type == "download_module",
            models.ActivationLog.timestamp >= cutoff
        ).count()

        if dl_count >= 3:
            return jsonify({
                "success": False,
                "msg": "Link tải này đã đạt giới hạn tối đa 3 lần tải. Vui lòng tra cứu lại đơn để nhận link mới!"
            }), 403
    finally:
        db.close()

    models.log_activation(
        uid=uid,
        action_type="download_module",
        ip_address=client_ip,
        user_agent=request.user_agent.string,
        order_id=oid_param,
        extra_info=f"Download attempt #{dl_count + 1}"
    )

    target_file = _resolve_private_vip_file("dth.sgmodule")
    if target_file:
        response = make_response(send_file(target_file, mimetype="text/plain", as_attachment=False))
        response.headers["Content-Disposition"] = 'inline; filename="dth.sgmodule"'
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return response

    return jsonify({"success": False, "msg": "Không tìm thấy tệp cấu hình Module VIP."}), 404


@orders_bp.route("/api/download/config")
def download_hmac_signed_config():
    """
    Route Backend tải DNS Config .mobileconfig với chữ ký HMAC ràng buộc order_id:
    ?token=...&expires=...&uid=...&order_id=...
    """
    token = safe_str(request.args.get("token"), max_len=256)
    expires = safe_str(request.args.get("expires"), max_len=64)
    uid = safe_str(request.args.get("uid"), max_len=128)
    oid_param = safe_str(request.args.get("order_id"), max_len=64).upper()
    client_ip = get_client_ip()

    if not oid_param:
        return jsonify({"success": False, "msg": "Từ chối truy cập: Thiếu mã đơn hàng hợp lệ."}), 403

    is_valid, reason = verify_hmac_download_token(uid, expires, client_ip, token, order_id=oid_param)
    if not is_valid:
        return jsonify({"success": False, "msg": f"Từ chối truy cập: {reason}"}), 403

    db = models.SessionLocal()
    try:
        order_chk = db.query(models.Order).filter_by(order_id=oid_param).first()
        if not order_chk or not is_locket_vip_order(order_chk, db):
            return jsonify({"success": False, "msg": "Truy cập bị từ chối. Chỉ đơn Locket Gold (Giữ Gold Vĩnh Viễn) đã thanh toán mới được tải."}), 403
        cutoff = now_gmt7() - timedelta(minutes=10)
        dl_count = db.query(models.ActivationLog).filter(
            models.ActivationLog.uid == str(uid).strip(),
            models.ActivationLog.action_type == "download_config",
            models.ActivationLog.timestamp >= cutoff
        ).count()

        if dl_count >= 3:
            return jsonify({
                "success": False,
                "msg": "Link tải file DNS đã đạt giới hạn tối đa 3 lần tải. Vui lòng tra cứu lại đơn để nhận link mới!"
            }), 403
    finally:
        db.close()

    models.log_activation(
        uid=uid,
        action_type="download_config",
        ip_address=client_ip,
        user_agent=request.user_agent.string,
        order_id=oid_param,
        extra_info=f"Download attempt #{dl_count + 1}"
    )

    clean_u = clean_locket_username(uid) or "VIP"
    template_path = _resolve_private_vip_file("LocketGold_DNS.mobileconfig") or _resolve_private_vip_file("locket.mobileconfig")
    if not template_path:
        return jsonify({"success": False, "msg": "Không tìm thấy tệp cấu hình DNS VIP."}), 404

    with open(template_path, "r", encoding="utf-8") as f:
        content = f.read()
    content = content.replace("USER_PLACEHOLDER", clean_u)

    filename = f"LocketGold_{clean_u}.mobileconfig"
    response = make_response(content)
    response.headers["Content-Type"] = "application/x-apple-aspen-config; charset=utf-8"
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


# Protected VIP routes (strict HMAC / order token / claimed gift_token required)
@orders_bp.route("/api/download/sgmodule")
def download_vip_sgmodule():
    oid = safe_str(request.args.get("order_id"), max_len=64).upper()
    token = safe_str(request.args.get("token"), max_len=256)
    gift_token = safe_str(request.args.get("gift_token"), max_len=128)
    expires = safe_str(request.args.get("expires"), max_len=64)
    uid = safe_str(request.args.get("uid"), max_len=128)

    db = models.SessionLocal()
    try:
        authorized, _order = _authorize_locket_vip_download(
            db, oid=oid, token=token, gift_token=gift_token, expires=expires, uid=uid
        )
        if not authorized:
            return jsonify({"success": False, "msg": "Truy cập bị từ chối. Module VIP chỉ dành cho đơn Locket Gold (Giữ Gold Vĩnh Viễn) đã thanh toán và có token hợp lệ!"}), 403

        private_module = _resolve_private_vip_file("dth.sgmodule")
        if private_module:
            resp = make_response(send_file(private_module, mimetype="text/plain", as_attachment=False))
            resp.headers["Content-Disposition"] = 'inline; filename="dth.sgmodule"'
            resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return resp
        return jsonify({"success": False, "msg": "Không tìm thấy tệp Module VIP."}), 404
    finally:
        db.close()


# ========================================================
# VIP PROTECTED VIDEO GUIDE STREAMING ROUTE
# ========================================================
@orders_bp.route("/api/video/guide", methods=["GET"])
def stream_vip_guide_video():
    """
    Endpoint phát video hướng dẫn có bảo vệ chỉ dành cho khách đã thanh toán:
    /api/video/guide?type=shadowrocket|module&order_id=...&token=...
    Phát trực tiếp từ private_assets/vip/videos/ sau khi kiểm tra DB + HMAC (KHÔNG redirect ra public CDN).
    """
    video_type = safe_str(request.args.get("type"), max_len=32).lower()
    order_id = safe_str(request.args.get("order_id") or request.args.get("orderId"), max_len=64).upper()
    token = safe_str(request.args.get("token"), max_len=256)
    gift_token = safe_str(request.args.get("gift_token"), max_len=128)

    if not gift_token and (not order_id or not token):
        return jsonify({"error": "Chỉ khách hàng đã thanh toán thành công mới có quyền xem video này!"}), 403

    db = models.SessionLocal()
    try:
        order = None
        verified_via_gift = False
        if gift_token:
            gift = db.query(models.GiftLink).filter_by(gift_token=gift_token).first()
            if gift and str(gift.claim_status or "").upper() == "CLAIMED":
                order = db.query(models.Order).filter(models.Order.order_id == gift.order_code).first() if gift.order_code else None
                if models.is_claimed_locket_vip_gift(gift, order):
                    verified_via_gift = True
        if not verified_via_gift:
            if order is None and order_id:
                order = db.query(models.Order).filter(models.Order.order_id == order_id).first()
            if not order or not is_locket_vip_order(order, db):
                return jsonify({"error": "Chỉ khách hàng mua gói Locket Gold (Giữ Gold Vĩnh Viễn) đã thanh toán mới có quyền xem video này!"}), 403

            if not verify_hmac_video_token(order.order_id, token, order.token):
                expires = safe_str(request.args.get("expires"), max_len=64)
                valid_fallback = False
                if expires:
                    valid_fallback, _ = verify_hmac_download_token(
                        order.order_id, expires, get_client_ip(), token, order_id=order.order_id
                    )
                if not valid_fallback:
                    return jsonify({"error": "Chỉ khách hàng đã thanh toán thành công mới có quyền xem video này!"}), 403

        if video_type in ("shadowrocket", "sr", "guide_shadowrocket", "video1"):
            target_filename = "guide_shadowrocket.mp4"
        elif video_type in ("module", "mod", "guide_module", "video2"):
            target_filename = "guide_module.mp4"
        else:
            return jsonify({"error": "Loại video không hợp lệ (shadowrocket hoặc module)."}), 400

        video_path = _resolve_private_vip_file("videos", target_filename)
        if not video_path:
            return jsonify({"error": "Video hướng dẫn hiện không khả dụng."}), 404

        resp = make_response(send_file(video_path, mimetype="video/mp4", conditional=True, as_attachment=False))
        resp.headers["Accept-Ranges"] = "bytes"
        resp.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
        return resp
    finally:
        db.close()



@orders_bp.route("/download-config")
def download_dns_config():
    user = safe_str(request.args.get("u") or request.args.get("user"), max_len=128)
    oid = safe_str(request.args.get("order_id"), max_len=64).upper()
    token = safe_str(request.args.get("token"), max_len=256)
    gift_token = safe_str(request.args.get("gift_token"), max_len=128)
    expires = safe_str(request.args.get("expires"), max_len=64)
    clean_u = clean_locket_username(user) or "VIP"

    db = models.SessionLocal()
    try:
        authorized, _order = _authorize_locket_vip_download(
            db, oid=oid, token=token, gift_token=gift_token, expires=expires, uid=clean_u
        )
        if not authorized:
            return jsonify({"success": False, "msg": "Truy cập bị từ chối. File DNS chỉ dành cho đơn Locket Gold (Giữ Gold Vĩnh Viễn) đã thanh toán và có token hợp lệ!"}), 403
    finally:
        db.close()

    template_path = _resolve_private_vip_file("LocketGold_DNS.mobileconfig") or _resolve_private_vip_file("locket.mobileconfig")
    if not template_path:
        return jsonify({"success": False, "msg": "Không tìm thấy tệp cấu hình DNS VIP."}), 404

    with open(template_path, "r", encoding="utf-8") as f:
        content = f.read()
    content = content.replace("USER_PLACEHOLDER", clean_u)

    filename = f"LocketGold_{clean_u}.mobileconfig"
    response = make_response(content)
    response.headers["Content-Type"] = "application/x-apple-aspen-config; charset=utf-8"
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


# ========================================================
# SMM UTILITIES & AI COMMENTS GENERATOR
# ========================================================
@orders_bp.route("/api/smm/extract-id", methods=["GET", "POST"])
def smm_extract_id():
    """
    Universal 9-Service ID / Handle Extractor (Delegated to `services.link_doctor.extract_object_id`):
    - Strips noisy mobile copy-paste text & resolves shortlinks hop-by-hop (SSRF-safe, cookie-less).
    - Supports ALL 9 services: TikTok, YouTube, Facebook, Instagram, Threads, Twitter/X, Telegram, Shopee, Locket.
    - Returns HTTP 400 with clean JSON on empty/invalid/SSRF URLs; never leaks raw tracebacks or 500 HTML.
    """
    try:
        if request.method == "POST":
            data = safe_json_dict(request)
            # Read at most one character beyond the supported boundary to distinguish
            # oversized input from a valid 1000-character value without truncating it.
            raw_url = safe_str(data.get("url") or data.get("link"), max_len=1001)
            platform = safe_str(data.get("platform") or data.get("default_platform"), max_len=64) or None
            is_follow_service = bool(data.get("is_follow_service"))
        else:
            raw_url = safe_str(request.args.get("url") or request.args.get("link"), max_len=1001)
            platform = safe_str(request.args.get("platform") or request.args.get("default_platform"), max_len=64) or None
            is_follow_service = str(request.args.get("is_follow_service") or "").strip().lower() in ("1", "true", "yes")

        if not raw_url or len(raw_url) > 1000:
            err_msg = ("Đường dẫn quá dài (tối đa 1000 ký tự)." if raw_url
                       else "Vui lòng cung cấp link hoặc @username cần bóc tách.")
            res = jsonify({
                "ok": False,
                "success": False,
                "status": "INVALID",
                "public_status": "UNVERIFIED",
                "is_public": False,
                "raw_input": "",
                "clean_url": "",
                "canonical_url": "",
                "resolved_url": "",
                "detected_platform": "unknown",
                "platform": "unknown",
                "link_kind": "unknown",
                "type": "unknown",
                "object_id": None,
                "extracted_id": None,
                "id": None,
                "msg": err_msg,
                "message": err_msg,
                "warnings": [err_msg],
            })
            res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return res, 400

        raw_payload = link_doctor.extract_object_id(
            raw_url,
            default_platform=platform,
            is_follow_service=is_follow_service,
            http_get=_resolve_test_http_get(),
            dns_resolver=_resolve_test_dns_resolver(),
        )
        out = dict(raw_payload) if isinstance(raw_payload, dict) else {}
        out.setdefault("raw", raw_url)
        status_upper = str(out.get("status") or "").upper()
        if status_upper == "INVALID" or not out.get("ok"):
            out["ok"] = False
            out["success"] = False
            err_msg = out.get("message") or out.get("msg") or "Đường dẫn không hợp lệ hoặc không được hỗ trợ."
            out["message"] = err_msg
            out["msg"] = err_msg
            res = jsonify(out)
            res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return res, 400

        out.setdefault("msg", out.get("message") or "")
        res = jsonify(out)
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, 200
    except Exception:
        err_msg = "Không thể trích xuất ID từ đường dẫn này lúc này. Vui lòng kiểm tra lại định dạng link."
        res = jsonify({
            "ok": False,
            "success": False,
            "status": "INVALID",
            "public_status": "UNVERIFIED",
            "is_public": False,
            "detected_platform": "unknown",
            "platform": "unknown",
            "link_kind": "unknown",
            "type": "unknown",
            "object_id": None,
            "extracted_id": None,
            "id": None,
            "msg": err_msg,
            "message": err_msg,
            "warnings": [err_msg],
        })
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, 400


@orders_bp.route("/api/smm/check-public", methods=["GET"])
def smm_check_public():
    """
    Public Checker (9-Service Unified Delegation via `services.link_doctor.check_link_public`):
    - Strictly cookie-less & SSRF-hardened across initial URL and every redirect hop.
    - `is_public` is False ONLY when `public_status == "PRIVATE_OR_LOCKED"` or `status == "INVALID"`.
    - Preserves backwards-compatible JSON contract (`ok`, `success`, `is_public`, `public_status`, `status`, `msg`, `message`, `canonical_url`).
    """
    try:
        url = safe_str(request.args.get("url") or request.args.get("link"), max_len=1000)
        expected_platform = safe_str(
            request.args.get("expected_platform") or request.args.get("selected_platform") or request.args.get("platform"),
            max_len=64,
        ) or None
        force_refresh = str(request.args.get("force_refresh") or "").strip().lower() in ("1", "true", "yes")

        raw_payload = link_doctor.check_link_public(
            url,
            expected_platform=expected_platform,
            force_refresh=force_refresh,
            http_get=_resolve_test_http_get(),
            dns_resolver=_resolve_test_dns_resolver(),
        )
        out = dict(raw_payload) if isinstance(raw_payload, dict) else {
            "ok": False,
            "success": False,
            "is_public": True,
            "unverified": True,
            "public_status": "UNVERIFIED",
            "status": "UNVERIFIED",
            "msg": "Đã ghi nhận link (Bỏ qua kiểm tra kết nối).",
            "message": "Đã ghi nhận link (Bỏ qua kiểm tra kết nối).",
        }
        http_status = int(out.pop("http_status", 200) or 200)
        st_upper = str(out.get("status") or "UNVERIFIED").upper()
        pub_upper = str(out.get("public_status") or ("PRIVATE_OR_LOCKED" if st_upper == "PRIVATE_OR_LOCKED" else "UNVERIFIED")).upper()
        if st_upper == "INVALID" or http_status == 400:
            out["ok"] = False
            out["success"] = False
            out["is_public"] = False
            http_status = 400
        else:
            out["is_public"] = (
                None if out.get("detected_platform") == "instagram"
                and out.get("link_kind") in ("post", "video") and pub_upper == "UNVERIFIED"
                else pub_upper != "PRIVATE_OR_LOCKED"
            )
            out.setdefault("unverified", pub_upper == "UNVERIFIED")
        out.setdefault("msg", out.get("message") or "")
        out.setdefault("message", out.get("msg") or "")
        res = jsonify(out)
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, http_status
    except Exception:
        fallback_msg = "Đã ghi nhận link (Bỏ qua kiểm tra kết nối)."
        fallback = {
            "ok": False,
            "success": False,
            "is_public": True,
            "unverified": True,
            "public_status": "UNVERIFIED",
            "status": "UNVERIFIED",
            "msg": fallback_msg,
            "message": fallback_msg,
        }
        res = jsonify(fallback)
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, 200


# ========================================================
# PRE-FLIGHT LINK DOCTOR (DELEGATED TO services/link_doctor.py)
# ========================================================
_LINK_DOCTOR_CACHE = link_doctor._LINK_DOCTOR_CACHE
_LINK_DOCTOR_CACHE_LOCK = link_doctor._LINK_DOCTOR_CACHE_LOCK
_LINK_DOCTOR_CACHE_TTL_BY_STATUS = link_doctor._LINK_DOCTOR_CACHE_TTL_BY_STATUS
_LINK_DOCTOR_ALLOWED_ROOTS = link_doctor._LINK_DOCTOR_ALLOWED_ROOTS
_LINK_DOCTOR_PLATFORM_ALIASES = link_doctor._LINK_DOCTOR_PLATFORM_ALIASES
_LINK_DOCTOR_PLATFORM_LABELS = link_doctor._LINK_DOCTOR_PLATFORM_LABELS
clear_link_doctor_cache = link_doctor.clear_link_doctor_cache
extract_clean_url = link_doctor.extract_clean_url
analyze_link = link_doctor.analyze_link
extract_object_id = link_doctor.extract_object_id
check_link_public = link_doctor.check_link_public
resolve_facebook_canonical_url = link_doctor.resolve_facebook_canonical_url
extract_social_object_id = link_doctor.extract_social_object_id
is_allowed_social_url = link_doctor.is_allowed_social_url
has_public_og_proof = link_doctor.has_public_og_proof
clean_stateless_fetch = link_doctor.clean_stateless_fetch
_ld_cookieless_get = link_doctor.clean_stateless_fetch
_ld_clean_social_url = link_doctor._ld_clean_social_url

_AFFILIATE_CLICK_DEDUP = {}
_AFFILIATE_CLICK_DEDUP_LOCK = threading.Lock()
_AFFILIATE_CLICK_DEDUP_TTL_SEC = 1800.0
_AFFILIATE_CLICK_DEDUP_MAX_SIZE = 4096


def _resolve_test_http_get():
    """Forward monkeypatched `routes.orders.requests.get` to `services.link_doctor` in unit tests."""
    fn = getattr(requests, "get", None)
    if fn is None:
        return None
    if fn is not _ORIG_REQUESTS_GET or getattr(fn, "__module__", "") != "requests.api":
        return fn
    return None


def _resolve_test_dns_resolver():
    """Forward monkeypatched `routes.orders.socket.getaddrinfo` to `services.link_doctor` in unit tests."""
    fn = getattr(socket, "getaddrinfo", None)
    if fn is None:
        return None
    if fn is not _ORIG_SOCKET_GETADDRINFO:
        return fn
    return None


@orders_bp.route("/api/smm/link-doctor", methods=["POST"])
def smm_link_doctor():
    """
    9-Service Pre-Flight Link Doctor (Delegated to `services.link_doctor.analyze_link`):
    - Supports TikTok, YouTube, Facebook, Instagram, Threads (.net & .com), Twitter/X, Telegram, Shopee, Locket.
    - Auto-cleans noisy copy-paste strings & `@username`, cookie-less, SSRF-hardened, <= 6.0s wall-clock budget.
    - Unified JSON schema with HTTP 400 ONLY on status == "INVALID" / empty input and zero raw tracebacks.
    """
    try:
        data = safe_json_dict(request)
        raw_url = safe_str(data.get("url") or data.get("link"), max_len=1000)
        expected_platform = safe_str(
            data.get("expected_platform") or data.get("selected_platform") or data.get("platform"),
            max_len=64,
        ) or None
        selected_category = safe_str(
            data.get("selected_category") or data.get("service_type") or data.get("category") or data.get("action"),
            max_len=160,
        )
        service_type_hint = safe_str(data.get("service_type_hint"), max_len=160)
        service_name = safe_str(data.get("service_name"), max_len=240)
        service_id = safe_str(data.get("service_id"), max_len=64)
        target_type = safe_str(
            data.get("target_type") or data.get("targetType") or data.get("link_type") or data.get("linkType"),
            max_len=64,
        )
        selected_group = safe_str(data.get("selected_group") or data.get("selectedGroup"), max_len=64)
        raw_fr = data.get("force_refresh")
        if raw_fr is None:
            raw_fr = data.get("forceRefresh")
        if raw_fr is None:
            raw_fr = request.args.get("force_refresh")
        if raw_fr is None:
            raw_fr = request.args.get("forceRefresh")
        if raw_fr is None:
            force_refresh = False
        elif isinstance(raw_fr, str):
            force_refresh = raw_fr.strip().lower() in ("1", "true", "yes", "on")
        else:
            force_refresh = bool(raw_fr)
        is_follow_service = bool(data.get("is_follow_service"))

        raw_cp = data.get("check_public")
        if raw_cp is None:
            check_public = True
        elif isinstance(raw_cp, str):
            check_public = raw_cp.strip().lower() not in ("0", "false", "no")
        else:
            check_public = bool(raw_cp)

        raw_payload = link_doctor.analyze_link(
            raw_url,
            expected_platform=expected_platform,
            service_type=selected_category or None,
            check_public=check_public,
            force_refresh=force_refresh,
            http_get=_resolve_test_http_get(),
            dns_resolver=_resolve_test_dns_resolver(),
            selected_category=selected_category,
            service_type_hint=service_type_hint,
            service_name=service_name,
            service_id=service_id,
            is_follow_service=is_follow_service,
            target_type=target_type,
            selected_group=selected_group,
        )
        out = dict(raw_payload) if isinstance(raw_payload, dict) else {}
    except Exception:
        fallback_msg = (
            "Chưa thể kiểm tra tự động đường dẫn lúc này — "
            "vui lòng tự kiểm tra link đang bật Công khai trước khi đặt đơn!"
        )
        out = {
            "ok": False,
            "success": False,
            "raw_input": "",
            "clean_url": "",
            "canonical_url": "",
            "resolved_url": "",
            "detected_platform": "unknown",
            "platform": "unknown",
            "suggested_platform": None,
            "link_kind": "unknown",
            "type": "unknown",
            "object_id": None,
            "extracted_id": None,
            "id": None,
            "public_status": "UNVERIFIED",
            "status": "UNVERIFIED",
            "is_public": True,
            "platform_mismatch": False,
            "service_kind_mismatch": False,
            "preview": {"title": None, "author": None, "description": None, "thumbnail": None},
            "message": fallback_msg,
            "msg": fallback_msg,
            "warnings": [fallback_msg],
            "cached": False,
            "degraded": True,
            "probe_source": "internal_fallback",
        }

    status_upper = str(out.get("status") or "UNVERIFIED").upper()
    if status_upper == "INVALID":
        out["ok"] = False
        out["success"] = False
        out["is_public"] = False
        out.setdefault("msg", out.get("message") or "Đường dẫn không hợp lệ hoặc không được hỗ trợ.")
        res = jsonify(out)
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, 400

    res = jsonify(out)
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res, 200


_IG_IMAGE_PROXY_ALLOWED_SUFFIXES = (".cdninstagram.com", ".fbcdn.net", ".instagram.com")
_IG_IMAGE_PROXY_MAX_BYTES = 1_500_000


@orders_bp.route("/api/image-proxy", methods=["GET"])
def ig_image_proxy():
    """
    SSRF-hardened image proxy for Instagram CDN avatars (which send Cross-Origin-Resource-Policy: same-origin).
    Allowlists ONLY HTTPS images from Instagram/Meta CDN hosts after verifying public DNS resolution.
    """
    raw_url = safe_str(request.args.get("url"), max_len=1200)
    if not raw_url:
        return jsonify({"ok": False, "error": "Missing url"}), 400
    try:
        parsed = urllib.parse.urlparse(raw_url)
    except Exception:
        return jsonify({"ok": False, "error": "Invalid url"}), 400

    if (parsed.scheme or "").lower() != "https" or parsed.username or parsed.password:
        return jsonify({"ok": False, "error": "Forbidden url scheme"}), 400
    try:
        port = parsed.port
    except ValueError:
        return jsonify({"ok": False, "error": "Invalid port"}), 400
    if port is not None and port != 443:
        return jsonify({"ok": False, "error": "Forbidden port"}), 400

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or not any(host.endswith(suf) for suf in _IG_IMAGE_PROXY_ALLOWED_SUFFIXES):
        return jsonify({"ok": False, "error": "Host not allowed"}), 403

    dns_ok, dns_offline, _ = link_doctor._resolve_and_check_public_dns(
        host, 443, dns_resolver=_resolve_test_dns_resolver()
    )
    if not dns_ok or dns_offline:
        return jsonify({"ok": False, "error": "Blocked destination"}), 403

    http_get_fn = _resolve_test_http_get() or requests.get
    try:
        resp = http_get_fn(
            raw_url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                "Referer": "https://www.instagram.com/",
            },
            timeout=4.0,
            allow_redirects=False,
            stream=True,
        )
    except Exception:
        return jsonify({"ok": False, "error": "Upstream image fetch failed"}), 502

    try:
        status_code = int(getattr(resp, "status_code", 0) or 0)
        if status_code != 200:
            return jsonify({"ok": False, "error": "Upstream image unavailable"}), 502
        ctype = str((getattr(resp, "headers", None) or {}).get("Content-Type") or "").split(";")[0].strip().lower()
        if not ctype.startswith("image/"):
            return jsonify({"ok": False, "error": "Invalid content type"}), 415

        chunks: list[bytes] = []
        total = 0
        if hasattr(resp, "iter_content"):
            for chunk in resp.iter_content(chunk_size=16384):
                if not chunk:
                    continue
                total += len(chunk)
                if total > _IG_IMAGE_PROXY_MAX_BYTES:
                    return jsonify({"ok": False, "error": "Image too large"}), 413
                chunks.append(chunk)
            body = b"".join(chunks)
        else:
            body = bytes(getattr(resp, "content", b"") or b"")
            if len(body) > _IG_IMAGE_PROXY_MAX_BYTES:
                return jsonify({"ok": False, "error": "Image too large"}), 413

        out_resp = Response(body, status=200, content_type=ctype)
        out_resp.headers["Cache-Control"] = "public, max-age=3600"
        out_resp.headers["X-Content-Type-Options"] = "nosniff"
        return out_resp
    finally:
        if hasattr(resp, "close"):
            try:
                resp.close()
            except Exception:
                pass


@orders_bp.route("/api/smm/generate-comments", methods=["GET", "POST"])
def smm_generate_comments():
    """
    AI Comment Generator: Sinh bình luận tiếng Việt tự nhiên, sắc nét theo từng (topic, tone).
    Mỗi cặp (topic, tone) có 25 câu độc lập, KHÔNG bao giờ vay mượn câu từ `ban_hang` sang chủ đề khác.
    """
    if request.method == "POST":
        data = safe_json_dict(request)
        topic = safe_str(data.get("topic") or "ban_hang", max_len=64).lower() or "ban_hang"
        tone = safe_str(data.get("tone") or "tu_nhien", max_len=64).lower() or "tu_nhien"
        raw_count = data.get("count")
    else:
        topic = safe_str(request.args.get("topic") or "ban_hang", max_len=64).lower() or "ban_hang"
        tone = safe_str(request.args.get("tone") or "tu_nhien", max_len=64).lower() or "tu_nhien"
        raw_count = request.args.get("count")

    if raw_count is None or raw_count == "":
        count = 15
    else:
        ok_c, count, c_err = parse_strict_int_bounded(raw_count, min_v=1, max_v=100, label="Số lượng bình luận")
        if not ok_c:
            return jsonify({"success": False, "msg": c_err}), 400

    comments_db = {
        "ban_hang": {
            "tu_nhien": [
                "Shop ơi check ib em với ạ",
                "Có ship COD về tỉnh không shop ơi?",
                "Chất vải mặc mát không bạn?",
                "Tầm bao nhiêu ngày nhận được hàng thế ạ?",
                "Mẫu này cao 1m6 nặng 50kg mặc size gì vừa ạ?",
                "Cho mình xin bảng size chuẩn với shop",
                "Đẹp quá chừng luôn, để em gom lúa đặt liền nè",
                "Màu ngoài đời có y như trên hình không shop?",
                "Có được kiểm tra hàng trước khi thanh toán không bạn?",
                "Vừa đặt 1 chiếc, mong hàng sớm về tay",
                "Form này nam hay nữ mặc đều đẹp đúng không ạ?",
                "Còn màu trắng với màu be không bạn ơi?",
                "Giao nhanh giúp em nhé, cuối tuần em đi tiệc rồi",
                "Shop tư vấn nhiệt tình ghê, lát em lên đơn luôn",
                "Hàng chính hãng chuẩn xịn chứ shop?",
                "Mẫu này giặt máy có bị xù lông hay co vải không ạ?",
                "Em ở Hà Nội đặt hôm nay thì thứ mấy nhận được shop?",
                "Có hỗ trợ đổi size nếu mặc hơi chật không bạn?",
                "Nhìn kiểu dáng tối giản mà dễ phối đồ thật sự",
                "Shop có link giỏ hàng không em vào đặt cho tiện",
                "Cho em hỏi mẫu này có lót bên trong không ạ?",
                "Đang phân vân giữa màu đen với xanh navy quá trời",
                "Mình mới nhắn tin hỏi mẫu này, shop rep giúp nha",
                "Chốt đơn liền tay kẻo hết size đẹp mất",
                "Ủng hộ shop lâu dài nè, đợt trước mua ưng ý lắm",
            ],
            "khen_ngoi": [
                "Đẹp xuất sắc shop ơi, mê từ cái nhìn đầu tiên luôn á 🥰",
                "Mẫu này tôn dáng dã man luôn trời ơi!",
                "10/10 không có nhưng, hàng đẹp y chang hình luôn nha mọi người",
                "Chất lượng đỉnh của chóp, săn được deal hời quá trời",
                "Nhìn sang chảnh xịn sò thực sự, đáng đồng tiền bát gạo!",
                "Xinh xỉu luôn á, ai đang phân vân thì chốt liền đi nha",
                "Mua lần thứ 2 rồi vẫn mê tít, shop uy tín lắm luôn nè",
                "Đóng gói cẩn thận 5 sao, giao hàng nhanh như chớp",
                "Form lên chuẩn từng centimet, mặc vào tự tin hẳn ra",
                "Màu ở ngoài còn đẹp và sáng da hơn trong video nữa",
                "Đường kim mũi chỉ tỉ mỉ thật sự, không thấy chỉ thừa luôn",
                "Cầm trên tay thấy nặng tay xịn mịn, xứng đáng điểm tuyệt đối",
                "Từ ngày biết tới shop là tủ đồ toàn đồ nhà này luôn á",
                "Thiết kế tinh tế ghê, mặc đi làm hay đi chơi đều hợp",
                "Chất liệu dày dặn nhưng mặc lên vẫn cực kỳ thoáng mát",
                "Mọi người cứ mạnh dạn đặt nha, ngoài đời siêu ưng luôn",
                "Mở hộp ra thơm phức lại gấp gọn gàng, quá có tâm",
                "Diện bộ này ra đường ai cũng hỏi mua ở đâu luôn nè",
                "Shop ra mẫu nào là cháy hàng mẫu đó, gu thẩm mỹ đỉnh thật",
                "Đẹp không tì vết, ảnh thật còn lung linh hơn ảnh mẫu",
                "Mê cái form này quá, che khuyết điểm siêu đỉnh luôn",
                "Rẻ mà chất lượng như hàng thương hiệu lớn vậy á",
                "Tư vấn chuẩn size, mặc vào vừa khít như may đo riêng",
                "Chưa bao giờ thất vọng mỗi lần nhận bưu phẩm từ shop",
                "Quá xuất sắc, chắc chắn sẽ rủ bạn bè qua ủng hộ tiếp!",
            ],
            "hoi_gia": [
                "Bao nhiêu một chiếc vậy shop?",
                "Xin giá công khai mẫu này với ạ",
                "Có ưu đãi giảm giá gì hôm nay không shop ơi?",
                "Mua 2 chiếc có được miễn phí vận chuyển không ạ?",
                "Inbox em báo giá sỉ số lượng từ 10 cái với nha",
                "Giá hạt dẻ quá, cho em xin giá size L màu kem",
                "Shop check tin nhắn chờ báo giá giúp em nhé",
                "Combo 3 món thì tổng thiệt hại bao nhiêu thế bạn?",
                "Đặt trong phiên live này có thêm mã giảm không shop?",
                "Mẫu đầu tiên trên video giá sao vậy ạ?",
                "Có chương trình mua 1 tặng 1 hay giảm thêm không bạn?",
                "Cho mình hỏi giá trọn bộ cả áo lẫn quần bao nhiêu ạ?",
                "Ship hỏa tốc nội thành thì phí thêm bao nhiêu vậy shop?",
                "Size XL có bị chênh giá so với size M không ạ?",
                "Mình muốn lấy thêm phụ kiện đi kèm thì tính giá sao?",
                "Đặt trước có được giữ giá khuyến mãi không shop ơi?",
                "Học sinh sinh viên mua có được giảm nhẹ không ạ hihi",
                "Báo giá chi tiết giúp mình mẫu màu xám khói nhé",
                "Mua combo cho nhóm 5 người có chiết khấu tốt không shop?",
                "Giá trên màn hình đã bao gồm hộp quà chưa ạ?",
                "Cho em xin giá bản nâng cấp mới nhất của shop với",
                "Đơn từ bao nhiêu tiền thì được freeship toàn quốc vậy bạn?",
                "Nhắn tin rồi nha shop, báo giá nhanh để em chốt luôn",
                "Mẫu này còn áp dụng voucher giảm sâu không ạ?",
                "Giá đợt này mềm hơn đợt trước nhiều không shop ơi?",
            ],
            "review_uy_tin": [
                "Đã nhận hàng nha shop, chất lượng vượt ngoài mong đợi luôn á!",
                "Vải mềm mịn, đường may rất chỉn chu, cho shop 5 sao",
                "Shop uy tín thực sự, giao đúng mẫu đúng size luôn",
                "Mặc vừa in luôn, bạn bè ai cũng khen đẹp hết nè",
                "Lần đầu mua ở shop mà hài lòng quá trời, sẽ ủng hộ tiếp",
                "Đáng đồng tiền lắm mọi người ơi, nên mua nha",
                "Nhận hàng kiểm tra kỹ rồi mới thanh toán, chuẩn xịn 100%",
                "Giặt qua mấy lần rồi mà form vẫn đứng, không hề bay màu",
                "Hàng giao siêu nhanh, đặt hôm qua mà chiều nay đã nhận",
                "Đóng gói chống sốc hai lớp cực kỳ cẩn thận, hộp không móp méo",
                "Mình mua tặng người yêu mà bạn ấy thích mê luôn á",
                "So với tầm giá này thì chất lượng quá ổn áp, không chê được",
                "Shop hỗ trợ đổi size siêu nhanh nhẹn và vui vẻ, ưng cái bụng",
                "Đúng mô tả từng chi tiết nhỏ, không bị treo đầu dê bán thịt chó",
                "Mình khách quen mua 4 đơn rồi, đơn nào cũng chỉn chu y hệt",
                "Màu sắc chuẩn ảnh 100%, không bị lệch tông chút nào",
                "Cảm giác mặc lên nhẹ tênh và dễ chịu cả ngày dài",
                "Tư vấn thật thà, không chèo kéo, giao hàng cực chuẩn giờ",
                "Nhận hàng xong quay lại đánh giá 5 sao ngay cho shop uy tín",
                "Hàng chuẩn loại 1, cầm vào khác hẳn mấy chỗ bán rẻ trôi nổi",
                "Có hóa đơn và phiếu bảo hành đầy đủ nên mua rất yên tâm",
                "Chị gái mình thấy đẹp quá cũng nhờ đặt thêm 2 bộ nữa",
                "Đồ đẹp, thái độ phục vụ dễ thương, xứng đáng khách quay lại",
                "Mở bọc hàng ra là ưng liền, không uổng công chờ đợi",
                "Recommend mạnh cho ai đang tìm chỗ mua uy tín lâu dài nha!",
            ],
        },
        "an_uong": {
            "tu_nhien": [
                "Quán ở đâu vậy ạ cho mình xin địa chỉ với",
                "Nhìn ngon mắt quá, thèm chảy nước miếng luôn",
                "Quán mở cửa từ mấy giờ đến mấy giờ vậy bạn?",
                "Cuối tuần phải rủ hội bạn ghé ăn thử liền mới được",
                "Thực đơn quán có nhiều món đặc trưng không ạ?",
                "Món này ăn kèm với nước chấm gì là chuẩn vị nhất vậy?",
                "Quán có chỗ để ô tô rộng rãi không ạ?",
                "Trời mát mát thế này mà làm nồi lẩu bên quán thì hết sảy",
                "Có bán mang về hoặc đặt giao đồ ăn trên app không bạn?",
                "Đi nhóm 6 người có cần đặt bàn trước không quán ơi?",
                "Phần này dành cho khoảng mấy người ăn thì vừa no ạ?",
                "Quán có không gian ngồi ngoài trời thoáng mát không?",
                "Tầm buổi tối quán có đông phải đợi bàn lâu không ạ?",
                "Nhìn nồi nước dùng sôi sùng sục mà đói bụng ngang luôn",
                "Có làm phiên bản ít cay cho trẻ nhỏ ăn được không quán?",
                "Nước uống ở quán món nào bán chạy nhất vậy mọi người?",
                "Đang lướt video nửa đêm mà gặp cảnh này chịu sao nổi trời",
                "Lần sau đi ngang khu này nhất định phải tấp vô thử ngay",
                "Quán có chi nhánh ở khu vực trung tâm không bạn ơi?",
                "Hôm nào rảnh ghé làm ly cafe ngồi chill cả buổi chiều",
                "Nhìn topping đầy ú ụ thế kia là thấy mê rồi đó",
                "Quán có nhận đặt tiệc sinh nhật nhóm khoảng 15 người không?",
                "Món tráng miệng ở đây nhìn hấp dẫn ghê á",
                "Nghe mùi thơm xuyên qua màn hình điện thoại luôn rồi",
                "Lưu lại địa chỉ ngay để cuối tuần dẫn gia đình đi ăn!",
            ],
            "khen_ngoi": [
                "Món này ngon đỉnh chóp luôn, nước sốt đậm đà mê ly",
                "Không gian quán chill xỉu, chụp hình góc nào cũng đẹp",
                "Đồ ăn tươi ngon chuẩn vị luôn á, xứng đáng 10/10",
                "Phục vụ nhanh nhẹn dễ thương cực kỳ luôn nha",
                "Hương vị tròn trịa béo ngậy mà không hề bị ngán chút nào",
                "Topping đầy đặn chất lượng, ăn miếng nào đã miếng đó",
                "Nước dùng ngọt thanh tự nhiên, húp tới giọt cuối cùng luôn",
                "Thịt nướng mềm mọng thấm gia vị xuất sắc thật sự",
                "Pha chế đồ uống cân bằng vị trà với sữa siêu đỉnh",
                "Bày trí món ăn đẹp mắt như nhà hàng 5 sao vậy trời",
                "Bánh nướng mới ra lò giòn rụm thơm lừng cả một góc quán",
                "Hải sản tươi rói chắc thịt, chấm muối ớt xanh đúng bài",
                "View quán xịn sò lại bật nhạc nhẹ nhàng cực kỳ thư giãn",
                "Ăn một lần là ghiền luôn cái vị đặc trưng không lẫn đi đâu được",
                "Quán sạch sẽ tinh tươm từ bàn ăn tới khu bếp mở",
                "Độ giòn độ mềm vừa tới, đầu bếp nêm nếm quá khéo tay",
                "Trà trái cây thanh mát giải nhiệt cực đã giữa trời nắng",
                "Từng nguyên liệu đều tươi mới, ăn vào cảm nhận rõ chất lượng",
                "Đúng chuẩn quán ruột của mình mỗi dịp cuối tuần tụ họp",
                "Đồ lên nóng hổi nhanh gọn dù quán khá đông khách",
                "Cơm dẻo thơm ăn kèm đồ kho đậm đà đúng chuẩn vị nhà làm",
                "Mê nhất phần sốt chấm thần thánh độc quyền của quán này",
                "Chỗ ngồi rộng thoáng, máy lạnh mát rượi, ăn uống quá thoải mái",
                "Món nào gọi ra cũng ngon đồng đều, không bị hụt hẫng món nào",
                "Thật sự xuất sắc, đáng để đi xa chục cây số ghé thưởng thức!",
            ],
            "hoi_gia": [
                "Giá cả các món ở quán tầm bao nhiêu vậy mọi người ơi?",
                "Một suất đầy đủ như trong clip giá bao nhiêu ạ?",
                "Đi 4 người ăn no nê thì tầm khoảng mấy trăm nghìn bạn?",
                "Quán có combo tiết kiệm cho cặp đôi hoặc nhóm bạn không?",
                "Cho mình xin menu kèm bảng giá tham khảo với quán ơi",
                "Buffet ở đây tính giá vé người lớn và trẻ em sao ạ?",
                "Ly nước đặc biệt trên bàn giá bao nhiêu một ly vậy bạn?",
                "Đặt bàn trước có được giảm phần trăm hóa đơn không quán?",
                "Giá này đã bao gồm nước chấm và rau ăn kèm chưa ạ?",
                "Khung giờ trưa quán có set cơm văn phòng giá mềm không?",
                "Gọi thêm phần topping riêng thì bao nhiêu tiền một đĩa vậy?",
                "Cuối tuần giá có phụ thu gì không quán cho mình hỏi với",
                "Nồi lẩu size lớn trong video giá bao nhiêu thế ạ?",
                "Quán có bán set mang về kèm bếp cồn giá trọn gói không?",
                "Đồ uống ở quán dao động từ bao nhiêu đến bao nhiêu ạ?",
                "Mình đi nhóm 10 người có chương trình tặng món hay giảm giá không?",
                "Phí gửi xe ở quán là miễn phí hay có thu phí vậy bạn?",
                "Phần ăn sáng kèm ly cafe có combo ưu đãi không quán ơi?",
                "Giá bánh nguyên ổ đặt sinh nhật bao nhiêu tiền vậy ạ?",
                "Học sinh sinh viên ghé ăn có khuyến mãi gì không quán?",
                "Cho em hỏi giá phần đặc biệt nhiều thịt hơn là bao nhiêu?",
                "Quán có nhận thanh toán chuyển khoản hay quét QR không ạ?",
                "Set nướng hải sản cho 2 người giá bao nhiêu vậy bạn?",
                "Đặt giao tận nơi đơn bao nhiêu thì được quán freeship ạ?",
                "Nhìn hấp dẫn quá, không biết giá có bình dân dễ đi không nhỉ?",
            ],
            "review_uy_tin": [
                "Mình mới ghé ăn hôm cuối tuần, đồ tươi ngon y như video luôn",
                "Quán sạch sẽ, nhân viên lên món nhanh, cả nhà mình ai cũng ưng",
                "Đã thử 3 lần rồi mà lần nào hương vị cũng ổn định tuyệt vời",
                "Giá rất hợp lý so với chất lượng đồ ăn đầy đặn thế này",
                "Nước lẩu thơm ngọt tự nhiên, ăn xong không bị khát nước như chỗ khác",
                "Mình dẫn đồng nghiệp tới ăn trưa mà ai cũng tấm tắc khen ngon",
                "Đồ giao về vẫn còn nóng hổi, đóng hộp cẩn thận không bị đổ nước",
                "Thích nhất là rau sống rửa sạch tinh tươm và tươi xanh mơn mởn",
                "Không gian ấm cúng, phục vụ chu đáo dù lúc cao điểm rất đông",
                "Chấm 10 điểm uy tín cho độ tươi của nguyên liệu bên quán",
                "Ăn ở đây từ hồi quán mới mở tới giờ vẫn giữ nguyên phong độ",
                "Đồ uống pha vừa miệng, ít đá nhiều vị, rất đáng tiền nha mọi người",
                "Nhân viên chủ động thay vỉ nướng liên tục nên ăn không bị khét",
                "Chỗ đậu xe có bác bảo vệ dắt xe nhiệt tình, điểm cộng to đùng",
                "Hương vị đậm đà chuẩn bài, review chân thực chứ không quảng cáo lố",
                "Bàn ăn lau dọn sạch bóng ngay khi khách cũ vừa đứng dậy",
                "Mình khá kỹ tính chuyện ăn uống nhưng quán này chinh phục hoàn toàn",
                "Khẩu phần đầy đặn lắm nha, 2 người gọi 1 combo ăn no căng bụng",
                "Nước chấm pha xuất sắc, cân trọn cả mâm đồ nướng luôn á",
                "Gia vị ướp vừa vặn, không bị mặn gắt hay ngọt quá",
                "Đặt tiệc gia đình ở đây rất hài lòng, ai ăn xong cũng vui vẻ",
                "Trà sữa thơm rõ vị trà, trân châu mềm dẻo đúng chuẩn luôn",
                "Quán đáng ghé nhất khu này, mình đã giới thiệu cho bao nhiêu bạn",
                "Đi ăn về phải lên khen ngay vì dịch vụ quá dễ thương và chuyên nghiệp",
                "Chất lượng thật, giá minh bạch niêm yết rõ ràng, 5 sao không bàn cãi!",
            ],
        },
        "khen_ngoi": {
            "tu_nhien": [
                "Xinh quá chị ơi 🥰",
                "Visual đỉnh chóp luôn trời ơi!",
                "Hóng clip mới của bạn mãi luôn á",
                "Dễ thương xỉu up xỉu down luôn nè",
                "Năng lượng tích cực ghê, chúc bạn ngày mới vui vẻ nha",
                "Thần thái ngút ngàn luôn á",
                "Outfit hôm nay hợp với bạn cực kỳ luôn nè",
                "Nụ cười tỏa nắng luôn á, nhìn là thấy vui lây",
                "Góc nghiêng này đẹp mê mẩn thật sự luôn",
                "Kiểu tóc này tôn khuôn mặt bạn quá chừng",
                "Mỗi lần lướt trúng clip bạn là phải dừng lại xem hết",
                "Phong cách nhẹ nhàng tinh tế nhìn cuốn hút ghê",
                "Da sáng mịn nhìn tự nhiên mà rạng rỡ quá trời",
                "Ánh mắt trong veo nhìn thiện cảm dã man luôn",
                "Cách nói chuyện duyên dáng nghe hoài không chán",
                "Khung hình nào cũng như bước ra từ phim điện ảnh vậy",
                "Thích cái vibe thanh xuân tươi trẻ của bạn cực kỳ",
                "Chụp vội thôi mà vẫn nét căng không góc chết luôn",
                "Tone trang điểm trong trẻo này hợp bạn 100 điểm",
                "Nhìn bạn lúc nào cũng tràn đầy sức sống hết á",
                "Gu ăn mặc ngày càng lên tay nha, đẹp lắm luôn",
                "Thả tim vội cho chiếc nhan sắc cực phẩm này nè",
                "Đơn giản thôi mà vẫn nổi bật bần bật giữa đám đông",
                "Càng nhìn càng thấy cuốn, nét đẹp rất riêng luôn",
                "Chúc bạn luôn giữ mãi nụ cười rạng rỡ thế này nha!",
            ],
            "khen_ngoi": [
                "Nhan sắc này thực sự không có chỗ nào để chê luôn á!",
                "Đẹp phát sáng màn hình luôn rồi bạn ơi ✨",
                "Thần thái sang xịn mịn chuẩn sao hạng A luôn nè",
                "100 điểm visual, góc nào quay cũng đẹp không tì vết",
                "Mê mẩn cái khí chất thanh lịch và cuốn hút này quá trời",
                "Nụ cười này chắc chắn làm tan chảy trái tim bao người",
                "Đẹp kiểu trong trẻo tinh khôi nhìn hoài không rời mắt được",
                "Cực phẩm nhan sắc xuất hiện trên bảng tin hôm nay đây rồi",
                "Cách phối đồ với kiểu tóc nâng tầm visual lên gấp bội luôn",
                "Ánh sáng chiếu vào làm nổi bật đường nét gương mặt quá đỉnh",
                "Tỉ lệ gương mặt hài hòa xuất sắc, đẹp từ mọi góc máy",
                "Vibe nàng thơ dịu dàng nhưng vẫn cực kỳ hiện đại và sắc sảo",
                "Quá lộng lẫy luôn á, xem đi xem lại mấy lần vẫn xuýt xoa",
                "Đẹp tự nhiên không cần filter cầu kỳ vẫn tỏa sáng rực rỡ",
                "Khí chất ngút trời, đứng yên thôi cũng đủ chiếm trọn spotlight",
                "Đôi mắt biết nói cộng thêm nụ cười rạng ngời đúng chuẩn cực phẩm",
                "Sự chỉn chu từ đầu đến chân tạo nên tổng thể quá hoàn hảo",
                "Visual thăng hạng vùn vụt, mỗi lần xuất hiện là một bất ngờ",
                "Màu sắc khung hình tôn trọn làn da mịn màng trắng sáng luôn",
                "Nhìn thôi đã thấy tràn ngập năng lượng chữa lành và tích cực",
                "Chỉnh chu, duyên dáng, đẹp từ ngoại hình tới phong thái luôn á",
                "Ai mà cưỡng lại nổi vẻ đẹp rạng rỡ đầy sức hút thế này chứ",
                "Tỏa sáng đúng nghĩa đen luôn, thực sự quá ngưỡng mộ!",
                "Mỗi giây trong clip đều có thể cắt ra làm ảnh bìa tạp chí được",
                "Đỉnh cao nhan sắc là đây chứ đâu xa nữa trời ơi!",
            ],
            "hoi_gia": [
                "Cho mình xin tên màu son bạn đang đánh với xinh quá ạ!",
                "Bạn đang dùng bảng phấn mắt nào mà nhìn trong trẻo thế?",
                "Kiểu tóc này ra tiệm bảo thợ cắt tên gì vậy bạn ơi?",
                "Bạn chụp bằng máy gì hay chỉnh màu công thức nào mà nét quá?",
                "Cho mình xin bí quyết chăm da căng bóng thế này với ạ!",
                "Đôi bông tai bạn đeo nhìn tinh tế quá, bạn mua ở đâu thế?",
                "Bạn chia sẻ hướng dẫn uốn tóc lọn tự nhiên như vậy đi ạ",
                "Màu nhuộm tóc này có cần tẩy không bạn nhìn sang quá trời",
                "Xin thông tin loại kem nền mịn mướt không mốc như bạn dùng nhé",
                "Bạn có clip hướng dẫn layout trang điểm nhẹ nhàng này không?",
                "Cho mình hỏi kính áp tròng màu gì mà mắt long lanh thế ạ?",
                "Phong cách phối đồ này hợp dáng người nhỏ nhắn không bạn ơi?",
                "Bạn thường dưỡng tóc bằng tinh dầu gì mà suôn mượt thế?",
                "Góc chụp này quay bằng camera thường luôn hả bạn siêu nét á!",
                "Xin tên bản nhạc nền siêu chill trong video này với ạ",
                "Bạn hay chọn phụ kiện tông bạc hay vàng để tôn da vậy?",
                "Màu má hồng này đánh lên tự nhiên ghê, cho mình xin mã màu nha",
                "Bạn chia sẻ thêm bí quyết giữ dáng và năng lượng tích cực nhé",
                "Địa điểm chụp bộ ảnh này ở đâu mà ánh sáng đẹp thế bạn?",
                "Cài tóc nhỏ xinh bạn đang dùng hợp kiểu tóc ngắn không ạ?",
                "Bạn dùng xịt khóa nền loại nào mà đi cả ngày vẫn mịn vậy?",
                "Làm sao để cười trước ống kính tự nhiên rạng rỡ như bạn thế?",
                "Xin công thức chỉnh ảnh tông sáng trong trẻo như clip này với",
                "Kiểu tạo dáng này dễ chụp ghê, bạn ra thêm phần hướng dẫn nha",
                "Bạn hay chọn mùi nước hoa tông nhẹ nhàng nào cho mùa hè vậy?",
            ],
            "review_uy_tin": [
                "Theo dõi bạn từ lâu rồi, lúc nào nội dung cũng chỉn chu và tích cực",
                "Mình áp dụng cách phối đồ bạn gợi ý mà ai gặp cũng khen hợp",
                "Xem clip của bạn mỗi tối thấy thư giãn và có thêm động lực chăm bản thân",
                "Cách bạn chia sẻ mẹo làm đẹp rất thật tâm, dễ làm theo tại nhà",
                "Mình đã thử kiểu trang điểm bạn hướng dẫn, lên mặt tự nhiên cực kỳ",
                "Gặp bạn ngoài đời một lần rồi, còn xinh và thân thiện hơn trên mạng nữa",
                "Nội dung của bạn luôn văn minh, nhẹ nhàng, rất đáng để theo dõi lâu dài",
                "Nhờ xem kênh bạn mà gu ăn mặc của mình cải thiện rõ rệt luôn á",
                "Thích cách bạn trả lời bình luận cực kỳ lịch sự và gần gũi với mọi người",
                "Chất lượng hình ảnh lẫn âm thanh video nào cũng được đầu tư rất kỹ",
                "Mình thử công thức chăm tóc bạn chia sẻ sau 1 tháng thấy mượt hẳn ra",
                "Nguồn cảm hứng sống tích cực mỗi ngày của mình chính là kênh này",
                "Bạn giữ phong độ hình ảnh đẹp và sạch sẽ suốt thời gian dài, quá nể",
                "Mấy mẹo chọn góc chụp bạn chỉ đúng chuẩn, giờ mình chụp hình tự tin hơn hẳn",
                "Hiếm thấy kênh nào vừa có visual xịn vừa truyền năng lượng ấm áp như vậy",
                "Mỗi lần bạn đăng bài là mình phải vào thả tim ủng hộ đầu tiên",
                "Sự tinh tế thể hiện rõ qua từng chi tiết nhỏ trong khung hình luôn",
                "Bạn nói chuyện chân thành, không màu mè, tạo cảm giác cực kỳ đáng tin",
                "Mình giới thiệu kênh bạn cho hội bạn thân và ai cũng mê mẩn theo dõi",
                "Học được quá nhiều bí quyết phối màu trang phục hay ho từ bạn luôn",
                "Hình ảnh đẹp, thông điệp hay, xứng đáng nhận thật nhiều yêu thương",
                "Từ hồi làm theo thói quen chăm da bạn gợi ý, da mình sáng khỏe lên nhiều",
                "Kênh chất lượng cao thực sự, xem hoài không bị nhàm chán chút nào",
                "Thái độ làm việc nghiêm túc và sáng tạo của bạn rất đáng trân trọng",
                "Ủng hộ bạn hết mình, mong bạn ngày càng tỏa sáng rực rỡ hơn nữa!",
            ],
        },
        "hai_huoc": {
            "tu_nhien": [
                "Cười đau cả bụng luôn á trời 🤣🤣",
                "Bớt hài lại giùm cái coi, đang uống nước suýt sặc",
                "Xem đi xem lại 10 lần vẫn cười như điên",
                "Hài hước vừa thôi ai chịu nổi ba ơi",
                "Cứ tưởng thế nào, cái kết bất ngờ chưa bà già",
                "Mắc cười quá trời, thả tim vội cho chủ thớt nè",
                "Đang buồn ngủ mà xem xong tỉnh táo tới sáng luôn",
                "Khúc cuối quay xe khét lẹt không kịp trở tay",
                "Đạo diễn nào nghĩ ra kịch bản mặn mòi thế này vậy",
                "Gọi cứu hộ giùm cái chứ tôi cười rớt quai hàm rồi",
                "Nét diễn tự nhiên như không diễn luôn á trời",
                "Đúng là không có cái gì bình thường xuất hiện trong clip này",
                "Coi lúc nửa đêm phải lấy gối bịt miệng cười sợ hàng xóm chửi",
                "Tới giây thứ 5 là tôi biết có điềm rồi mà vẫn cười xỉu",
                "Biểu cảm gương mặt khúc đó ăn tiền thực sự luôn",
                "Độ mặn này chắc ngang nước biển Đông rồi đó bạn ơi",
                "Ai cắt khúc cuối làm ảnh chế chắc viral khắp cõi mạng",
                "Cảm ơn vì đã cứu rỗi tâm trạng u ám hôm nay của mình",
                "Thấy bóng dáng đứa bạn thân của mình trong này luôn á",
                "Kịch bản đi xa tới mức vũ trụ cũng không đoán nổi",
                "Một phút mặc niệm cho sự nghiêm túc đã biến mất hoàn toàn",
                "Xem xong mà quên luôn chuyện vừa định làm gì luôn",
                "Cây hài thế hệ mới lộ diện rồi mọi người ơi",
                "Cười rung cả cái giường luôn á, không đùa được đâu",
                "Quá giải trí, xin phép lưu về gửi cho hội bạn cười chung!",
            ],
            "khen_ngoi": [
                "Tài năng tấu hài bẩm sinh không ai làm lại luôn á!",
                "10 điểm duyên dáng, miếng hài thả ra miếng nào dính miếng đó",
                "Ý tưởng sáng tạo đỉnh cao, cười chảy nước mắt luôn",
                "Biểu cảm linh hoạt xứng đáng trao giải diễn xuất xuất sắc",
                "Dựng clip đúng nhịp từng giây, xem cuốn không dứt ra được",
                "Hài thông minh, văn minh mà cực kỳ bắt trend luôn nha",
                "Đúng chuẩn vitamin cười liều cao của mạng xã hội hôm nay",
                "Đầu tư kịch bản xịn ghê, cú twist làm mình bật ngửa luôn",
                "Nhạc nền ghép vào chuẩn không cần chỉnh, tăng độ hài gấp 10",
                "Bạn có năng khiếu mang lại niềm vui cho mọi người thật sự",
                "Cười sảng khoái cả buổi, nội dung giải trí chất lượng 10/10",
                "Lối dẫn chuyện duyên hết phần thiên hạ, ai xem cũng thích",
                "Bắt trend siêu nhanh mà vẫn giữ được chất riêng siêu lầy lội",
                "Diễn như không diễn, thần thái tấu hài đạt cảnh giới thượng thừa",
                "Xem clip của bạn xong bao nhiêu căng thẳng bay biến hết trơn",
                "Khen cho bộ não thiên tài nghĩ ra tình huống khó đỡ này",
                "Mặn mà vừa đủ, duyên dáng tuyệt đối, quá xuất sắc luôn!",
                "Cắt ghép mượt mà, điểm nhấn rơi đúng chỗ cười vỡ bụng",
                "Mỗi lần ra video là lại tạo ra một câu nói cửa miệng mới",
                "Giải trí đỉnh cao mà chẳng cần làm lố, quá tài tình luôn",
                "Tuyệt phẩm hài ngắn của tuần này gọi tên clip này chứ ai",
                "Vừa hài hước vừa gần gũi đời thường nên xem thấy đồng cảm ghê",
                "Tốc độ quay xe mượt như lụa, bái phục chủ thớt sát đất",
                "Tạo hình và nét diễn xuất sắc không chê vào đâu được",
                "Quá đỉnh, xứng đáng lên xu hướng triệu lượt xem ngay lập tức!",
            ],
            "hoi_gia": [
                "Cho hỏi học lớp diễn xuất tấu hài này học phí bao nhiêu ạ?",
                "Kịch bản mặn cỡ này chủ thớt bán bản quyền không cho xin giá!",
                "Mua thuốc ngừng cười ở đâu chỉ mình với chứ cười mệt quá rồi",
                "Cho mình xin tên hiệu ứng âm thanh khúc quay xe với bạn ơi!",
                "Cần bao nhiêu tấn muối mới tạo ra được đoạn kết mặn thế này?",
                "Bạn quay bằng góc máy nào mà bắt trọn biểu cảm đỉnh vậy?",
                "Chủ thớt có nhận tuyển diễn viên phụ chạy ngang khung hình không?",
                "Xin tên bài nhạc ghép đoạn cuối để mình đu trend với nha",
                "Lịch ra tập tiếp theo là thứ mấy vậy bạn cho mình hóng với?",
                "Làm sao nhịn cười nổi lúc quay phân đoạn này vậy chỉ bí quyết đi!",
                "Cảnh này phải quay lại mấy chục lần mới không bị bật cười thế?",
                "Cho hỏi bộ đạo cụ hài hước này kiếm ở đâu mà độc lạ quá vậy?",
                "Có phần 2 giải thích chuyện gì xảy ra tiếp theo không chủ thớt?",
                "Ai là người nghĩ ra câu thoại chốt hạ đó vậy, cho xin info bái sư!",
                "Cần ăn gì để độ sáng tạo hài hước đạt tới đẳng cấp này vậy bạn?",
                "Mình muốn mượn ý tưởng này quay với đám bạn có được không ạ?",
                "Nhân vật áo đen đứng phía sau là diễn viên hay người qua đường vậy?",
                "Cho xin công thức tạo cú twist không ai ngờ tới như clip này nhé",
                "Tập sau có màn phản công của nhân vật chính không bạn ơi?",
                "Mất bao lâu để quay và dựng xong chiếc clip giải trí này thế?",
                "Có bản hậu trường cười xỉu của buổi quay hôm nay không đăng luôn đi!",
                "Khúc giây thứ 12 là bạn ứng biến ngẫu hứng đúng không?",
                "Xin bí kíp giữ gương mặt tỉnh bơ khi nói câu hài hước với ạ!",
                "Còn bao nhiêu tập trong chuỗi series lầy lội này nữa vậy bạn?",
                "Nạp bao nhiêu muối mỗi ngày mà ra video nào cũng mặn chát thế?",
            ],
            "review_uy_tin": [
                "Đánh giá 5 sao cho liều thuốc tinh thần cực mạnh sau giờ tan làm!",
                "Theo dõi kênh này nửa năm nay chưa từng thất vọng tập nào",
                "Uy tín luôn, cứ lúc nào mệt mỏi mở clip của bạn lên là cười tươi ngay",
                "Review chân thực: cười sảng khoái mất cả ngủ trưa vì quá duyên",
                "Chất lượng tấu hài ổn định qua từng video, xứng đáng nút theo dõi",
                "Mình gửi clip này vào nhóm chat công ty mà cả phòng cười ầm lên",
                "Nội dung giải trí sạch sẽ, văn minh, cả nhà ngồi xem chung rất vui",
                "Cam kết xem xong không nhịn nổi cười, mình đã kiểm chứng 100%",
                "Kênh giải trí ruột của mình, mỗi tối ăn cơm đều mở ra xem",
                "Phong độ diễn xuất ngày càng mặn mà, không hề bị cạn ý tưởng",
                "Cảm ơn chủ thớt luôn giữ năng lượng vui vẻ đều đặn cho khán giả",
                "Cứ thấy tên kênh hiện lên là biết chắc chắn chuẩn bị cười đau bụng",
                "Độ sáng tạo không có điểm dừng, xem 10 clip thì hay cả 10",
                "Xác nhận clip có tác dụng xả stress hiệu quả ngay từ giây đầu tiên",
                "Bình luận vui, chủ kênh rep có tâm, cộng đồng xem kênh siêu dễ thương",
                "Mình thuộc dạng khó cười mà xem clip này vẫn phải bật cười thành tiếng",
                "Đầu tư âm thanh ánh sáng lẫn kịch bản rất tử tế chứ không làm qua loa",
                "Đúng chuẩn giải trí chất lượng cao, đáng xem hơn khối chương trình dài",
                "Lần nào bạn bắt trend cũng mang màu sắc riêng không đụng hàng ai",
                "Mình đã lưu cả danh sách phát của kênh để cuối tuần cày lại",
                "Khuyên thật mọi người đừng vừa uống nước vừa xem kênh này kẻo sặc",
                "Nhịp dựng gọn gàng không lê thê, coi cực kỳ đã và trọn vẹn cảm xúc",
                "Sự duyên dáng tự nhiên chính là điểm giữ chân người xem lâu dài",
                "Chấm 10/10 uy tín cho kênh giải trí tích cực nhất bảng tin của mình",
                "Chúc kênh ngày càng phát triển và mang lại thật nhiều tiếng cười nha!",
            ],
        },
    }

    # Resolve topic strictly (never borrow from ban_hang to pad other topics)
    resolved_topic = topic if topic in comments_db else "ban_hang"
    category = comments_db[resolved_topic]
    resolved_tone = tone if tone in category else "tu_nhien"
    primary_pool = list(category[resolved_tone])

    import random
    random.shuffle(primary_pool)
    selected = primary_pool[:count]

    # Only if count exceeds the primary tone pool (e.g. count > 25), supplement strictly from OTHER tones of the SAME topic
    if len(selected) < count:
        same_topic_extra = []
        for other_tone, items in category.items():
            if other_tone == resolved_tone:
                continue
            for c in items:
                if c not in selected and c not in same_topic_extra:
                    same_topic_extra.append(c)
        random.shuffle(same_topic_extra)
        selected.extend(same_topic_extra[: max(0, count - len(selected))])

    return jsonify({
        "success": True,
        "topic": topic,
        "tone": tone,
        "count": len(selected),
        "comments": selected,
        "text": "\n".join(selected)
    })


# ========================================================
# VIP TIER CHECK ROUTE
# ========================================================
_UID_CHECK_LOCK = threading.Lock()
_UID_CHECK_CACHE = {}
_UID_CHECK_RATE = {}


@orders_bp.route("/api/hotlike/check-uid", methods=["GET"])
def api_check_hotlike_uid():
    """Kiểm tra thông tin UID Liên Quân qua chuỗi đa nguồn (cache 60s + rate-limit theo IP, không lộ URL web mẹ)."""
    uid = (request.args.get("uid") or "").strip()
    mode = (request.args.get("mode") or "moment").strip().lower()
    if mode not in ("fire", "moment"):
        mode = "moment"
    if not re.fullmatch(r"[0-9]{6,22}", uid):
        return jsonify({
            "ok": False,
            "success": False,
            "error": "UID Liên Quân không hợp lệ (cần 6–22 chữ số).",
            "msg": "UID Liên Quân không hợp lệ (cần 6–22 chữ số).",
        }), 400

    client_ip = get_client_ip()
    now = time.time()
    cache_key = f"{mode}:{uid}"
    with _UID_CHECK_LOCK:
        if len(_UID_CHECK_RATE) > 2048:
            stale_r = [k for k, v in _UID_CHECK_RATE.items() if not v or (now - v[-1]) >= 60]
            for k in stale_r:
                _UID_CHECK_RATE.pop(k, None)
        if len(_UID_CHECK_CACHE) > 2048:
            stale_c = [k for k, v in _UID_CHECK_CACHE.items() if (now - v[0]) >= 60]
            for k in stale_c:
                _UID_CHECK_CACHE.pop(k, None)
        hits = [t for t in _UID_CHECK_RATE.get(client_ip, []) if now - t < 60]
        if len(hits) >= 20:
            _UID_CHECK_RATE[client_ip] = hits
            return jsonify({
                "ok": False,
                "success": False,
                "error": "Bạn kiểm tra quá nhanh, vui lòng chờ vài giây.",
                "msg": "Bạn kiểm tra quá nhanh, vui lòng chờ vài giây.",
            }), 429
        hits.append(now)
        _UID_CHECK_RATE[client_ip] = hits

        cached = _UID_CHECK_CACHE.get(cache_key)
        if cached and (now - cached[0]) < 60:
            return jsonify({"ok": True, "success": True, **cached[1]}), 200

    from services.partners import fetch_mother_uid_profile
    try:
        profile = fetch_mother_uid_profile(uid=uid, mode=mode)
    except Exception:
        profile = {"ok": False}
    if not isinstance(profile, dict):
        profile = {"ok": False}

    if profile.get("not_found"):
        raw_err = str(profile.get("error") or "Không tìm thấy nhân vật với UID này")
        err_msg = _PUBLIC_PARTNER_NOISE_RE.sub("hệ thống", raw_err).strip() or "Không tìm thấy nhân vật với UID này"
        return jsonify({
            "ok": False,
            "success": False,
            "not_found": True,
            "error": err_msg,
            "msg": err_msg,
        }), 404

    if not profile.get("ok"):
        # Graceful fallback: valid 6-22 digit UID never blocks checkout with red 502
        fallback_data = {
            "uid": uid,
            "mode": mode,
            "verified": False,
            "lookup_available": False,
            "source": "format_fallback",
            "player_name": "",
            "current_hot": None,
            "is_online": False,
            "post_count": None,
            "warnings": [],
            "note": "UID đúng định dạng (6–22 chữ số), nhưng chưa xác minh được nhân vật. Vui lòng thử lại khi hệ thống tra cứu hoạt động.",
        }
        with _UID_CHECK_LOCK:
            _UID_CHECK_CACHE[cache_key] = (now, fallback_data)
        return jsonify({"ok": True, "success": True, **fallback_data}), 200

    warnings = []
    if profile.get("is_online"):
        warnings.append("UID đang Online: gói từ 99.000 Hot trở xuống sẽ tạm dừng chờ bạn thoát game.")
    if mode == "moment" and profile.get("post_count") == 0:
        warnings.append("Tài khoản chưa có bài viết Khoảnh khắc, hãy đăng ít nhất 1 bài trước khi đặt.")

    player_name = _PUBLIC_PARTNER_NOISE_RE.sub("", str(profile.get("player_name") or "").strip()).strip()
    verified = bool(profile.get("verified", bool(player_name)))
    lookup_available = bool(profile.get("lookup_available", verified))
    clean_note = _PUBLIC_PARTNER_NOISE_RE.sub("hệ thống", str(profile.get("note") or "").strip()).strip()
    clean_data = {
        "uid": uid,
        "mode": mode,
        "verified": verified,
        "lookup_available": lookup_available,
        "source": str(profile.get("source") or ("upstream" if verified else "format_fallback")),
        "player_name": player_name,
        "current_hot": profile.get("current_hot"),
        "is_online": bool(profile.get("is_online")),
        "post_count": profile.get("post_count"),
        "warnings": warnings,
        "note": clean_note,
    }
    with _UID_CHECK_LOCK:
        _UID_CHECK_CACHE[cache_key] = (now, clean_data)
    return jsonify({"ok": True, "success": True, **clean_data}), 200


_VN_VIP_PHONE_RE = re.compile(r"^0[35789]\d{8}$")
_VIP_CHECK_RATE_LOCK = threading.Lock()
_VIP_CHECK_RATE_BUCKETS = {}
_VIP_CHECK_RATE_WINDOW_SEC = 60.0
_VIP_CHECK_RATE_MAX_PER_MIN = 40


def reset_vip_check_rate_limit() -> None:
    """Reset in-memory per-IP rate-limit buckets for /api/vip/check (for tests)."""
    with _VIP_CHECK_RATE_LOCK:
        _VIP_CHECK_RATE_BUCKETS.clear()


def _get_vip_check_client_ip() -> str:
    # Match the trusted proxy policy used by ordering and GiftCode.
    return models.normalize_giftcode_ip(get_client_ip())


def _consume_vip_check_rate_limit(client_ip: str) -> bool:
    key = str(client_ip or "unknown").strip() or "unknown"
    now_mono = time.monotonic()
    cutoff = now_mono - _VIP_CHECK_RATE_WINDOW_SEC
    with _VIP_CHECK_RATE_LOCK:
        if len(_VIP_CHECK_RATE_BUCKETS) > 2048:
            stale = [k for k, v in _VIP_CHECK_RATE_BUCKETS.items() if not v or v[-1] <= cutoff]
            for k in stale:
                _VIP_CHECK_RATE_BUCKETS.pop(k, None)
        arr = [ts for ts in _VIP_CHECK_RATE_BUCKETS.get(key, []) if ts > cutoff]
        if len(arr) >= _VIP_CHECK_RATE_MAX_PER_MIN:
            _VIP_CHECK_RATE_BUCKETS[key] = arr
            return False
        arr.append(now_mono)
        _VIP_CHECK_RATE_BUCKETS[key] = arr
        return True


def _normalize_strict_vn_vip_phone(raw_phone: str) -> str:
    compact = re.sub(r"[\s.\-()]+", "", str(raw_phone or "").strip())
    if compact.startswith("+84") and len(compact) == 12:
        compact = "0" + compact[3:]
    elif compact.startswith("84") and len(compact) == 11:
        compact = "0" + compact[2:]
    return compact if _VN_VIP_PHONE_RE.fullmatch(compact) else ""


def _mask_vip_phone(norm_phone: str) -> str:
    if len(norm_phone) == 10 and norm_phone.isdigit():
        return f"{norm_phone[:3]}****{norm_phone[-3:]}"
    return ""


@orders_bp.route("/api/vip/check", methods=["GET"])
def check_vip_tier():
    """Kiểm tra hạng VIP động theo SĐT Zalo (strict regex VN) hoặc UID legacy — private no-store + rate-limit."""
    client_ip = _get_vip_check_client_ip()
    if not _consume_vip_check_rate_limit(client_ip):
        err_429 = "Bạn tra cứu hạng VIP quá nhanh, vui lòng thử lại sau 1 phút."
        resp_429 = make_response(jsonify({
            "ok": False,
            "success": False,
            "error": err_429,
            "msg": err_429,
        }), 429)
        set_no_store(resp_429)
        return resp_429

    raw_phone = (request.args.get("phone") or request.args.get("zalo") or "").strip()
    uid = (request.args.get("uid") or "").strip()
    if not raw_phone and not uid:
        err_empty = "Vui lòng cung cấp số điện thoại Zalo hoặc UID."
        resp_400 = make_response(jsonify({
            "ok": False,
            "success": False,
            "error": err_empty,
            "msg": err_empty,
        }), 400)
        set_no_store(resp_400)
        return resp_400

    norm_phone = _normalize_strict_vn_vip_phone(raw_phone) if raw_phone else ""
    if raw_phone and not norm_phone and not uid:
        err_phone = "Số điện thoại Zalo không hợp lệ (cần đúng 10 chữ số VN bắt đầu bằng 03, 05, 07, 08 hoặc 09)."
        resp_400 = make_response(jsonify({
            "ok": False,
            "success": False,
            "error": err_phone,
            "msg": err_phone,
        }), 400)
        set_no_store(resp_400)
        return resp_400

    # Tier/discount eligibility remains available for accurate checkout quotes.
    # Exact spend requires a matching verified account phone or a short-lived
    # cookie issued by the strict code+phone lookup. A supplied UID can refer to
    # someone else, so never disclose combined exact metrics for UID queries.
    from services.auth_session import get_current_user
    from services.order_lookup_service import verify_lookup_session_cookie
    spend_verified = False
    if norm_phone and not uid:
        user = get_current_user()
        spend_verified = bool(user and user.get("phone_verified")
                              and _normalize_strict_vn_vip_phone(user.get("phone")) == norm_phone)
        if not spend_verified:
            verified_oid, _ = verify_lookup_session_cookie(request)
            if verified_oid:
                proof_db = models.SessionLocal()
                try:
                    proof_order = proof_db.get(models.Order, verified_oid)
                    order_uid = str(getattr(proof_order, "user_id", "") or "")
                    spend_verified = bool(proof_order
                                          and _normalize_strict_vn_vip_phone(proof_order.zalo) == norm_phone
                                          and (not order_uid or (user and str(user.get("id") or "") == order_uid)))
                finally:
                    proof_db.close()

    vip_data = models.get_vip_discount(None, phone=norm_phone, uid=uid)
    from services.partner_tiers import get_partner_profile, enabled
    try:
        partner_profile = get_partner_profile(phone=norm_phone, spent_hint=vip_data.get("total_spent")) if vip_data.get("vip_enabled", True) and enabled(config_manager.load_config() or {}) else {}
    except Exception:
        partner_profile = {}
    current_tier_name = str(vip_data.get("current_tier_name") or vip_data.get("tier_label") or "Thành viên")
    current_discount_pct = int(vip_data.get("current_discount_pct", vip_data.get("discount_pct", 0)) or 0)
    next_tier_name = vip_data.get("next_tier_name")
    next_tier_min_spent = int(vip_data.get("next_tier_min_spent") or 0)
    next_tier_discount_pct = int(vip_data.get("next_tier_discount_pct") or 0)
    amount_to_next_tier = max(0, int(vip_data.get("amount_to_next_tier", vip_data.get("next_tier_needed", 0)) or 0))
    progress_pct = vip_data.get("progress_pct", 0)
    is_max_tier = bool(vip_data.get("is_max_tier", False))
    current_tier_index = int(vip_data.get("current_tier_index") or 0)
    next_tier_index = vip_data.get("next_tier_index")

    payload = {
        "ok": True,
        "success": True,
        "vip_enabled": bool(vip_data.get("vip_enabled", True)),
        "masked_phone": _mask_vip_phone(norm_phone),
        "partner_tier": partner_profile.get("tier_name"),
        "partner_discounts": partner_profile.get("discounts"),
        "partner_amount_to_next_tier": partner_profile.get("amount_to_next_tier"),
        "current_tier_name": current_tier_name,
        "current_discount_pct": current_discount_pct,
        "next_tier_name": next_tier_name,
        "next_tier_min_spent": next_tier_min_spent,
        "next_tier_discount_pct": next_tier_discount_pct,
        "amount_to_next_tier": amount_to_next_tier,
        "progress_pct": progress_pct,
        "is_max_tier": is_max_tier,
        "current_tier_index": current_tier_index,
        "next_tier_index": next_tier_index,
        # Safe backward-compatible aliases (zero orders/codes/links/CRM notes)
        "tier": str(vip_data.get("tier") or "STANDARD"),
        "tier_name": current_tier_name,
        "tier_label": current_tier_name,
        "discount_pct": current_discount_pct,
        "discount_percent": current_discount_pct,
        "is_vip": bool(vip_data.get("is_vip", False)),
        "next_tier": next_tier_name,
        "remaining_to_next": amount_to_next_tier,
        "next_tier_needed": amount_to_next_tier,
        "next_tier_needed_formatted": format_currency_vnd(amount_to_next_tier) if amount_to_next_tier > 0 else "0đ",
        "badge_color": str(vip_data.get("badge_color") or "#64748b"),
        "accent_tier": str(vip_data.get("accent_tier") or "stone"),
    }
    payload["spend_verified"] = spend_verified
    if not spend_verified:
        # No equivalent exact-value alias may remain. Keep 10%-bucketed
        # progress and public tier thresholds, not an invertible amount.
        for key in ("partner_amount_to_next_tier", "amount_to_next_tier",
                    "remaining_to_next", "next_tier_needed", "next_tier_needed_formatted"):
            payload[key] = None
        payload["progress_pct"] = 100 if is_max_tier else min(90, max(0, int(progress_pct or 0) // 10 * 10))
    else:
        payload["total_spent"] = max(0, int(vip_data.get("total_spent") or 0))
    resp = make_response(jsonify(payload), 200)
    set_no_store(resp)
    return resp


@orders_bp.route("/api/voucher/check", methods=["POST"])
@orders_bp.route("/api/voucher/validate", methods=["POST"])
def check_public_voucher():
    """Kiểm tra mã voucher hoàn tiền cho khách trước khi thanh toán."""
    client_ip = get_client_ip()
    try:
        from services.anti_abuse import is_code_bruteforce_blocked, record_code_bruteforce_failure
        if is_code_bruteforce_blocked(client_ip):
            err_bf = "Bạn đã thử sai mã quá nhiều lần (>8 lần/5 phút). Vui lòng chờ 5 phút rồi thử lại!"
            return jsonify({"ok": False, "success": False, "msg": err_bf, "error": err_bf}), 429
    except Exception:
        record_code_bruteforce_failure = None

    data = safe_json_dict(request)
    code = safe_str(data.get("code") or data.get("voucher_code"), max_len=64).upper()
    raw_amt = data.get("amount")
    if raw_amt is None or raw_amt == "":
        amount = 0
    else:
        ok_amt, amount, amt_err = parse_strict_int_bounded(
            raw_amt, min_v=0, max_v=500_000_000, label="Số tiền đơn hàng", allow_formatted=True
        )
        if not ok_amt:
            return jsonify({"ok": False, "success": False, "msg": amt_err, "error": amt_err}), 400
    candidates = [
        safe_str(data.get("zalo"), max_len=64),
        safe_str(data.get("phone"), max_len=64),
        safe_str(data.get("uid"), max_len=128),
        safe_str(data.get("username"), max_len=128),
        safe_str(data.get("target"), max_len=256),
        safe_str(data.get("link"), max_len=500),
    ]
    res = models.validate_refund_voucher(None, code=code, order_amount=amount, candidates=candidates)
    if not res.get("ok"):
        if callable(record_code_bruteforce_failure):
            try:
                now_blk, _cnt = record_code_bruteforce_failure(client_ip, code_type="voucher", code_attempted=code)
                if now_blk:
                    err_bf = "Bạn đã thử sai mã quá nhiều lần (>8 lần/5 phút). Vui lòng chờ 5 phút rồi thử lại!"
                    return jsonify({"ok": False, "success": False, "msg": err_bf, "error": err_bf}), 429
            except Exception:
                pass
        err = res.get("error") or "Mã voucher không hợp lệ."
        return jsonify({"ok": False, "success": False, "msg": err, "error": err}), 400

    return jsonify({
        "ok": True,
        "success": True,
        "code": res["code"],
        "initial_amount": res["initial_amount"],
        "initial_amount_formatted": format_currency_vnd(res["initial_amount"]),
        "remaining_amount": res["remaining_amount"],
        "remaining_amount_formatted": format_currency_vnd(res["remaining_amount"]),
        "used_amount": res["used_amount"],
        "used_amount_formatted": format_currency_vnd(res["used_amount"]),
        "voucher_amount": res["voucher_amount"],
        "voucher_amount_formatted": format_currency_vnd(res["voucher_amount"]),
        "discount_amount": res["discount_amount"],
        "discount_formatted": format_currency_vnd(res["discount_amount"]),
        "deducted_preview": res["deducted_preview"],
        "deducted_preview_formatted": format_currency_vnd(res["deducted_preview"]),
        "remaining_after_preview": res["remaining_after_preview"],
        "remaining_after_preview_formatted": format_currency_vnd(res["remaining_after_preview"]),
        "final_amount": res["final_amount"],
        "final_amount_formatted": format_currency_vnd(res["final_amount"]),
        "covers_full": res["covers_full"],
        "usage_history": res.get("usage_history", []),
        "msg": (
            f"Áp dụng mã {res['code']} thành công — Thanh toán 100% đơn hàng (0đ)!"
            if res["covers_full"]
            else f"Áp dụng mã {res['code']} thành công — Giảm {format_currency_vnd(res['discount_amount'])}!"
        ),
    }), 200

# ========================================================
# CREATOR FREE TOOLS: TIKTOK NO WATERMARK & MP3
# ========================================================
_TIKTOK_DOWNLOAD_ALLOWED_HOSTS = frozenset({
    "tiktok.com",
    "www.tiktok.com",
    "m.tiktok.com",
    "vm.tiktok.com",
    "vt.tiktok.com",
})
_TIKTOK_DOWNLOAD_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def _validate_tiktok_download_url(raw_url: str) -> tuple[bool, str]:
    """Enforce strict http(s) + official TikTok hostname allowlist (blocks SSRF/open-proxy abuse)."""
    url = str(raw_url or "").strip()
    if not url or any(ch.isspace() or ord(ch) < 32 for ch in url):
        return False, "Vui lòng nhập link video TikTok hợp lệ."
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return False, "Định dạng link TikTok không hợp lệ."
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return False, "Link TikTok phải bắt đầu bằng http:// hoặc https://."
    if parsed.username or parsed.password or "@" in (parsed.netloc or ""):
        return False, "Định dạng link TikTok không hợp lệ."
    try:
        port = parsed.port
    except ValueError:
        return False, "Định dạng link TikTok không hợp lệ."
    if port not in (None, 80, 443):
        return False, "Link TikTok không được dùng cổng tùy chỉnh."
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if host not in _TIKTOK_DOWNLOAD_ALLOWED_HOSTS:
        return False, "Chỉ hỗ trợ link video thuộc tên miền chính thức của TikTok (tiktok.com, vm.tiktok.com, vt.tiktok.com)."
    return True, url


def _tool_qr_luminance(hex_color):
    channels = [int(hex_color[i:i+2], 16) / 255 for i in (1, 3, 5)]
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels]
    return sum(v * w for v, w in zip(linear, (0.2126, 0.7152, 0.0722)))


@orders_bp.route("/api/tools/qr-generate", methods=["POST"])
def tool_qr_generate():
    """Bounded QR generation with no outbound API, no DB and no input in the URL."""
    import base64
    import io
    import qrcode
    from qrcode.exceptions import DataOverflowError

    def fail(msg, status=400):
        response = jsonify(success=False, msg=msg)
        response.headers["Cache-Control"] = "no-store"
        return response, status

    if request.content_length is not None and request.content_length > 16000:
        return fail("Nội dung QR quá dài.", 413)
    data = safe_json_dict(request)
    content = data.get("content")
    fg, bg = data.get("color", "#000000"), data.get("background", "#FFFFFF")
    if not isinstance(content, str) or not content.strip() or len(content) > 1500:
        return fail("Vui lòng nhập nội dung QR từ 1–1500 ký tự.")
    if not all(isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in (fg, bg)):
        return fail("Mã màu không hợp lệ.")
    if (_tool_qr_luminance(bg) + 0.05) / (_tool_qr_luminance(fg) + 0.05) < 4.5:
        return fail("Chọn màu QR tối hơn và nền sáng, đủ tương phản để quét.")
    try:
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=7, border=4)
        qr.add_data(content)
        qr.make(fit=True)
        preview = qr.make_image(fill_color=fg, back_color=bg)
        buf = io.BytesIO()
        preview.save(buf, format="PNG")
    except DataOverflowError:
        return fail("Nội dung vượt dung lượng mã QR. Vui lòng rút gọn.")
    response = jsonify(success=True, image_url="data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
    response.headers["Cache-Control"] = "no-store"
    return response


def _safe_tool_media_url(value):
    raw = safe_str(value, max_len=4096)
    try:
        parsed = urllib.parse.urlsplit(raw)
        if parsed.scheme.lower() in ("http", "https") and parsed.hostname and not parsed.username and not parsed.password and not any(ch.isspace() or ord(ch) < 32 for ch in raw):
            return raw
    except ValueError:
        pass
    return ""


@orders_bp.route("/api/tools/tiktok-download", methods=["GET", "POST"])
def tiktok_download_tool():
    """
    Tải video TikTok không logo và nhạc nền MP3 chất lượng cao.
    """
    from services.http_pool import pooled_get

    if request.method == "POST":
        data = safe_json_dict(request)
        raw_url = safe_str(data.get("url"), max_len=500)
    else:
        raw_url = safe_str(request.args.get("url"), max_len=500)

    if not raw_url:
        return jsonify({"success": False, "msg": "Vui lòng nhập link video TikTok."}), 400

    ok_url, checked_or_err = _validate_tiktok_download_url(raw_url)
    if not ok_url:
        return jsonify({"success": False, "msg": checked_or_err}), 400

    try:
        api_url = f"https://www.tikwm.com/api/?url={urllib.parse.quote(checked_or_err, safe='')}"
        resp = pooled_get(
            api_url,
            requests_mod=requests,
            timeout=7,
            headers={"User-Agent": _TIKTOK_DOWNLOAD_UA, "Accept": "application/json"},
        )
        from services.partner_http import safe_parse_json_response
        ok_j, parsed_res, _ = safe_parse_json_response(resp, partner_name="TikTok", url=api_url)
        res_json = parsed_res if (resp.status_code == 200 and ok_j and isinstance(parsed_res, dict)) else {}

        if isinstance(res_json, dict) and res_json.get("code") == 0 and isinstance(res_json.get("data"), dict):
            v_data = res_json["data"]
            video_url = _safe_tool_media_url(v_data.get("play"))
            if not video_url:
                return jsonify({"success": False, "msg": "Máy chủ chưa trả về video có thể tải. Vui lòng thử lại."}), 502
            author = v_data.get("author")
            return jsonify({
                "success": True,
                "title": v_data.get("title", "TikTok Video"),
                "video_url": video_url,
                "wm_video_url": _safe_tool_media_url(v_data.get("wmplay")),
                "music_url": _safe_tool_media_url(v_data.get("music")),
                "cover": _safe_tool_media_url(v_data.get("cover")),
                "author": author.get("unique_id", "TikToker") if isinstance(author, dict) else "TikToker"
            })
        else:
            return jsonify({"success": False, "msg": "Không thể tải video từ link này. Hãy kiểm tra lại link!"}), 400
    except Exception as exc:
        current_app.logger.warning("tiktok_download_tool upstream error: %s", exc)
        return jsonify({"success": False, "msg": "Không thể kết nối máy chủ tải video lúc này. Vui lòng thử lại sau!"}), 502


# ========================================================
# SAFE AVATAR PROXY FOR SHARE CARD CANVAS (SSRF-HARDENED)
# ========================================================
_AVATAR_PROXY_ALLOWED_MIMES = frozenset({
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/avif",
})
_AVATAR_PROXY_MAX_BYTES = 3 * 1024 * 1024  # 3 MB
_AVATAR_PROXY_MAX_REDIRECTS = 2


@orders_bp.route("/api/tools/avatar-proxy", methods=["GET"])
def avatar_proxy_tool():
    """
    Proxy an toàn ảnh đại diện Locket cho Share Card HTML5 Canvas (tránh tainted canvas):
    - Chỉ HTTPS + allowlist domain (firebasestorage.googleapis.com, lh3.googleusercontent.com,
      locketcamera.com, *.locketcamera.com), chống userinfo '@' & suffix trick.
    - Chặn SSRF DNS/IP (private/loopback/link-local/metadata/non-global IPv4 & IPv6) trên cả URL gốc lẫn redirect (<= 2 hop).
    - Timeout 5s, stream tối đa 3MB, chỉ cho phép raster image MIME (chặn HTML/SVG).
    """
    raw_url = request.args.get("url")
    if not isinstance(raw_url, str) or not raw_url.strip():
        return jsonify({"ok": False, "success": False, "error": "Thiếu tham số url ảnh đại diện."}), 400

    cur_url = raw_url.strip()
    ok_u, err_u = is_safe_avatar_proxy_url(cur_url)
    if not ok_u:
        return jsonify({"ok": False, "success": False, "error": err_u}), 400

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; DTH-AvatarProxy/1.0)",
        "Accept": "image/avif,image/webp,image/png,image/jpeg,image/gif;q=0.9,*/*;q=0.1",
    }

    resp = None
    try:
        for hop in range(_AVATAR_PROXY_MAX_REDIRECTS + 1):
            resp = requests.get(
                cur_url,
                headers=headers,
                timeout=5,
                stream=True,
                allow_redirects=False,
            )
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = str(resp.headers.get("Location") or "").strip()
                resp.close()
                resp = None
                if hop >= _AVATAR_PROXY_MAX_REDIRECTS:
                    return jsonify({"ok": False, "success": False, "error": "Quá số lần chuyển hướng cho phép."}), 400
                if not loc:
                    return jsonify({"ok": False, "success": False, "error": "URL chuyển hướng không hợp lệ."}), 400
                next_url = urllib.parse.urljoin(cur_url, loc)
                ok_next, err_next = is_safe_avatar_proxy_url(next_url)
                if not ok_next:
                    return jsonify({"ok": False, "success": False, "error": err_next}), 400
                cur_url = next_url
                continue
            break

        if resp is None:
            return jsonify({"ok": False, "success": False, "error": "Không thể tải ảnh đại diện."}), 502

        if resp.status_code != 200:
            sc = 404 if resp.status_code == 404 else 502
            return jsonify({"ok": False, "success": False, "error": "Không thể tải ảnh đại diện từ máy chủ nguồn."}), sc

        raw_ct = str(resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if raw_ct not in _AVATAR_PROXY_ALLOWED_MIMES:
            return jsonify({"ok": False, "success": False, "error": "Định dạng ảnh đại diện không được phép."}), 400
        mime_type = "image/jpeg" if raw_ct == "image/jpg" else raw_ct

        raw_cl = resp.headers.get("Content-Length")
        if raw_cl is not None:
            try:
                if int(raw_cl) > _AVATAR_PROXY_MAX_BYTES:
                    return jsonify({"ok": False, "success": False, "error": "Kích thước ảnh đại diện vượt quá 3MB."}), 413
            except (TypeError, ValueError):
                pass

        buf = bytearray()
        for chunk in resp.iter_content(chunk_size=65536):
            if not chunk:
                continue
            buf.extend(chunk)
            if len(buf) > _AVATAR_PROXY_MAX_BYTES:
                return jsonify({"ok": False, "success": False, "error": "Kích thước ảnh đại diện vượt quá 3MB."}), 413

        if not buf:
            return jsonify({"ok": False, "success": False, "error": "Ảnh đại diện trống."}), 502

        head_probe = bytes(buf[:64]).lstrip().lower()
        if head_probe.startswith((b"<svg", b"<!doctype", b"<html", b"<?xml")):
            return jsonify({"ok": False, "success": False, "error": "Nội dung ảnh không hợp lệ."}), 400

        out = Response(bytes(buf), status=200, mimetype=mime_type)
        out.headers["Access-Control-Allow-Origin"] = "*"
        out.headers["Cache-Control"] = "public, max-age=86400, s-maxage=86400"
        out.headers["X-Content-Type-Options"] = "nosniff"
        return out
    except requests.Timeout:
        return jsonify({"ok": False, "success": False, "error": "Hết thời gian tải ảnh đại diện."}), 504
    except Exception as exc:
        current_app.logger.warning("avatar_proxy_tool error: %s", exc)
        return jsonify({"ok": False, "success": False, "error": "Không thể tải ảnh đại diện lúc này."}), 502
    finally:
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass


# ========================================================
# DAILY FINANCIAL DIGEST TELEGRAM NOTIFICATION
# ========================================================
def generate_daily_financial_report():
    """
    Tổng hợp báo cáo tài chính trong ngày và gửi Telegram cho Admin (đọc chat_id động từ config/env).
    """
    from services.telegram_bot import send_telegram_msg

    cfg = config_manager.load_config() or {}
    tg_cfg = cfg.get("telegram") if isinstance(cfg.get("telegram"), dict) else {}
    admin_chat_id = str(
        os.environ.get("TELEGRAM_ADMIN_CHAT_ID")
        or os.environ.get("TELEGRAM_CHAT_ID")
        or tg_cfg.get("chat_id")
        or cfg.get("telegram_chat_id")
        or ""
    ).strip() or None

    db = models.SessionLocal()
    try:
        now = models.now_gmt7()
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)

        # Same definition of a paid order, payment day and profit as the admin dashboard.
        recent_paid = db.query(models.Order).filter(
            models.Order.status.in_(models.PAID_STATUSES),
            (models.Order.paid_at >= start_of_day) | (models.Order.created_at >= start_of_day),
        ).all()
        today_orders = [o for o in recent_paid if "today" in models._order_profit_periods(o, now)]
        today_profit = models.get_profit_summary(orders=today_orders, cfg=cfg)["today"]

        total_orders = len(today_orders)
        total_revenue = sum(int(o.amount or 0) for o in today_orders)

        by_svc = {"chungsuc": [], "hotlike": [], "locket": [], "mxh": [], "premium": []}
        for o in today_orders:
            stype = classify_order_service_type(o) or "mxh"
            by_svc.setdefault(stype, []).append(o)

        cs_rev = sum(int(o.amount or 0) for o in by_svc.get("chungsuc", []))
        hl_rev = sum(int(o.amount or 0) for o in by_svc.get("hotlike", []))
        lk_rev = sum(int(o.amount or 0) for o in by_svc.get("locket", []))
        mxh_rev = sum(int(o.amount or 0) for o in by_svc.get("mxh", []))
        prem_rev = sum(int(o.amount or 0) for o in by_svc.get("premium", []))

        partner_cost = int(today_profit["cost"])
        net_profit = today_profit["real_net_profit"]
        unknown_cost = int(today_profit["unknown_cost_orders"])
        profit_text = (
            f"Chưa đủ giá vốn (thiếu {unknown_cost} đơn)" if net_profit is None else format_currency_vnd(net_profit)
        )

        date_str = now.strftime("%d/%m/%Y")
        msg = (
            f"📊 <b>[BÁO CÁO TÀI CHÍNH CUỐI NGÀY — {date_str}]</b>\n"
            f"⏰ <i>Thời gian chốt sổ: 23:59 GMT+7</i>\n"
            f"────────────────────────\n"
            f"🛒 <b>Tổng đơn hoàn tất:</b> <code>{total_orders:,} đơn</code>\n"
            f"💰 <b>Tổng doanh thu:</b> <b>+{format_currency_vnd(total_revenue)}</b>\n"
            f"📉 <b>Chi phí API đối tác:</b> <code>-{format_currency_vnd(partner_cost)}</code>\n"
            f"💵 <b>LÃI RÒNG THỰC TẾ:</b> <b>{profit_text}</b>\n"
            f"────────────────────────\n"
            f"📈 <b>Chi tiết từng mảng:</b>\n"
            f"• 🎮 Chung Sức: <b>{len(by_svc['chungsuc'])} đơn</b> (+{format_currency_vnd(cs_rev)})\n"
            f"• 🔥 Tăng Hot: <b>{len(by_svc['hotlike'])} đơn</b> (+{format_currency_vnd(hl_rev)})\n"
            f"• 💛 Locket Gold: <b>{len(by_svc['locket'])} đơn</b> (+{format_currency_vnd(lk_rev)})\n"
            f"• 🚀 Dịch Vụ MXH: <b>{len(by_svc['mxh'])} đơn</b> (+{format_currency_vnd(mxh_rev)})\n"
            f"• 💎 Chợ Premium: <b>{len(by_svc['premium'])} đơn</b> (+{format_currency_vnd(prem_rev)})\n"
            f"────────────────────────\n"
            f"⚡ <i>Hệ thống DTH Services tự động vận hành trơn tru 100%!</i>"
        )

        ok, desc = send_telegram_msg(msg, chat_id=admin_chat_id)
        return {
            "success": ok,
            "date": date_str,
            "total_orders": total_orders,
            "total_revenue": total_revenue,
            "estimated_cost": partner_cost,
            "net_profit": net_profit,
            "unknown_cost_orders": unknown_cost,
            "telegram_response": desc
        }
    except Exception as exc:
        db.rollback()
        return {
            "success": False,
            "error": str(exc),
        }
    finally:
        db.close()


@orders_bp.route("/api/cron/daily-financial-digest", methods=["GET", "POST"])
def cron_daily_financial_digest():
    """Endpoint kích hoạt báo cáo tài chính cuối ngày qua Telegram (chuẩn hóa is_authorized_cron_request)."""
    if not is_authorized_cron_request():
        return jsonify({"ok": False, "success": False, "msg": "Unauthorized"}), 401

    report = generate_daily_financial_report()
    return jsonify(report)


# ========================================================
# PUBLIC ORDER TRACKING LINK (/track/<order_id>)
# ========================================================
@orders_bp.route("/track")
@orders_bp.route("/track/<order_id>")
def public_track_order(order_id=None):
    """
    Đường Dẫn Chia Sẻ Trạng Thái Đơn Hàng Công Khai:
    BẢO MẬT TUYỆT ĐỐI: Ẩn toàn bộ thông tin thanh toán, số tài khoản, số tiền và dữ liệu nhạy cảm của khách.
    """
    q_param = (request.args.get("order") or request.args.get("q") or request.args.get("code") or request.args.get("order_id") or "").strip()
    oid = str(order_id or q_param or "").strip().upper()
    if not oid:
        return redirect("/tra-cuu", code=302)
    client_ip = get_client_ip()
    if not _consume_lookup_rate_limit(client_ip):
        resp_429 = make_response(
            render_template(
                "track.html",
                order=None,
                error="Bạn tra cứu quá nhanh. Vui lòng thử lại sau 1 phút.",
                initial_query=q_param or oid,
            ),
            429,
        )
        resp_429.headers["Retry-After"] = "60"
        resp_429.headers["Cache-Control"] = "private, no-store, max-age=0"
        return resp_429
    if not re.fullmatch(r"[A-Z0-9_-]{3,64}", oid):
        return render_template("track.html", order=None, error="Mã đơn hàng không hợp lệ.", initial_query=q_param or oid), 400
    from services.auth_session import get_current_user
    from services.order_lookup_service import verify_lookup_session_cookie
    current_user = get_current_user()
    verified_oid, _ = verify_lookup_session_cookie(request)
    db = models.SessionLocal()
    try:
        order = db.query(models.Order).filter_by(order_id=oid).first()
        if not order or not _verified_lookup_order(
            order, current_user, token=safe_str(request.headers.get("X-Order-Token"), max_len=160),
            cookie_oid=verified_oid
        ):
            # Same user-facing verification prompt for missing and unverified
            # order IDs. No package, progress, gift claim, or VIP URL leaks.
            response = make_response(render_template("track.html", order=None,
                                     error="Xác thực mã đơn và SĐT đã đặt để xem thông tin.",
                                     initial_query=q_param or oid), 200)
            set_no_store(response)
            return response

        gift_info = models.get_gift_link_summary_by_order(db, oid)
        is_gift_waiting = _is_gift_pending_order_obj(order, db)
        has_gift_extra = bool(order.get_extra("is_gift")) if hasattr(order, "get_extra") else False
        is_gift = bool(gift_info is not None or is_gift_waiting or has_gift_extra)
        is_paid = models._is_order_paid_status(order.status, order.paid_at)

        gift_claim_status = None
        gift_status = None
        gift_claimed_at = None
        gift_url = None
        is_gift_waiting_claim = False
        if is_gift:
            if gift_info is not None:
                gift_claim_status = str(gift_info.get("claim_status") or "WAITING_PAYMENT").strip().upper()
                if gift_claim_status == "WAITING_PAYMENT" and is_paid:
                    gift_claim_status = "READY"
            else:
                gift_claim_status = "READY" if is_paid else "WAITING_PAYMENT"

            if gift_claim_status == "CLAIMED":
                gift_status = "claimed"
            elif is_paid or gift_claim_status == "READY":
                gift_status = "waiting_claim"
            else:
                gift_status = "waiting_payment"

            is_gift_waiting_claim = bool(gift_claim_status in ("READY", "WAITING_PAYMENT"))
            if gift_claim_status == "CLAIMED" and gift_info is not None:
                gift_claimed_at = gift_info.get("claimed_at")

            raw_tok = (
                (gift_info.get("gift_token") if gift_info else None)
                or (order.get_extra("gift_token") if hasattr(order, "get_extra") else None)
            )
            tok_str = str(raw_tok or "").strip()
            if is_paid and tok_str:
                gift_url = f"{models.resolve_gift_public_base_url()}/gift/{tok_str}"
            else:
                gift_url = None

        svc_display_map = {
            "hotlike": "Tăng Hot / Like Liên Quân",
            "chungsuc": "Sự Kiện Chung Sức Liên Quân",
            "locket": "Kích Hoạt Locket Gold VIP",
            "mxh": "Dịch Vụ Tăng Tương Tác Mạng Xã Hội",
            "premium": "Chợ Tài Khoản Premium"
        }

        raw_status_up = str(order.status or "PENDING").strip().upper()
        raw_pstatus_up = str(order.partner_status or "").strip().upper()
        needs_cust_upd = bool(order.get_extra("needs_customer_update")) if hasattr(order, "get_extra") else False
        tracking_state = models.compute_public_order_tracking_state(
            order,
            is_gift_waiting_claim=is_gift_waiting_claim,
            gift_claim_status=gift_claim_status,
            is_gift_waiting=is_gift_waiting,
            log_unknown=True,
        )
        pct = tracking_state["progress_percent"]
        buff_pct = tracking_state["buff_percent"]
        actual_delivered = tracking_state["actual_delivered"]
        actual_remains = tracking_state["actual_remains"]
        is_term_neg = tracking_state["is_terminal_negative"]
        is_sys_dispatching = tracking_state["is_system_dispatching"]
        pipeline_step = tracking_state["pipeline_step"]
        is_buff_order = tracking_state["is_buff_order"]
        qty_int = max(0, int(order.quantity or 0))

        raw_hp = order.get_extra("hotlike_progress") if hasattr(order, "get_extra") else None
        safe_hp = None
        if isinstance(raw_hp, dict) and raw_hp:
            from services.partners import _MOTHER_FORBIDDEN_FIELDS
            safe_hp = {
                k: v for k, v in raw_hp.items()
                if str(k).lower() not in _MOTHER_FORBIDDEN_FIELDS and k != "payment_status"
            }

        show_vip = is_locket_vip_order(order, db)
        vip_links = enrich_order_with_signed_links(order, get_client_ip()) if show_vip else {}
        tg_link_url, tg_start_param = _resolve_telegram_order_links(order.order_id)

        safe_data = {
            "order_id": order.order_id,
            "order_code": order.order_id,
            "service_type": order.service_type,
            "service_name": svc_display_map.get(order.service_type, "Dịch Vụ Số"),
            "package_name": order.package_name or "Gói dịch vụ",
            "status": raw_status_up or order.status,
            "partner_status": raw_pstatus_up or order.partner_status,
            "needs_customer_update": needs_cust_upd,
            "is_system_dispatching": is_sys_dispatching,
            "is_terminal_negative": is_term_neg,
            "uid": (order.uid or order.code) if order.service_type == "hotlike" else None,
            "created_at": format_datetime_vn(order.created_at, "%d/%m/%Y %H:%M") or "Vừa xong",
            "completed_at": format_datetime_vn(order.completed_at, "%d/%m/%Y %H:%M") if order.completed_at else None,
            "quantity": order.quantity,
            "delivered": actual_delivered if qty_int > 0 else order.delivered,
            "remains": actual_remains if qty_int > 0 else order.remains,
            "actual_delivered": actual_delivered,
            "actual_remains": actual_remains,
            "buff_percent": buff_pct,
            "progress_percent": pct,
            "pipeline_step": pipeline_step,
            "is_buff_order": is_buff_order,
            "telegram_link_url": tg_link_url,
            "telegram_start_param": tg_start_param,
            "show_locket_vip_config": show_vip,
            "dns_link": (vip_links.get("signed_config_url") or vip_links.get("dns_link")) if show_vip else None,
            "module_link": (vip_links.get("signed_module_url") or vip_links.get("module_link")) if show_vip else None,
            "shadowrocket_install_url": vip_links.get("shadowrocket_install_url") if show_vip else None,
            "video_guide_shadowrocket_url": vip_links.get("video_guide_shadowrocket_url") if show_vip else None,
            "video_guide_module_url": vip_links.get("video_guide_module_url") if show_vip else None,
            "is_gift": is_gift,
            "gift_url": gift_url,
            "gift_status": gift_status,
            "gift_claim_status": gift_claim_status,
            "gift_claimed_at": gift_claimed_at,
            "is_gift_waiting_claim": is_gift_waiting_claim,
            "hotlike_progress": None if is_gift_waiting else safe_hp,
        }
        _attach_order_tracking_extras(safe_data, order, allow_review_and_ticket=True)
        return render_template("track.html", order=safe_data, error=None)
    finally:
        db.close()


@orders_bp.route("/api/locket/check", methods=["GET", "POST"])
def check_locket_status():
    from app import check_locket_existing_with_phone, _check_locket_oracle_rate_limit
    if request.method == "POST":
        data = safe_json_dict(request)
        val = safe_str(data.get("username") or data.get("link"), max_len=128)
        uid = safe_str(data.get("uid"), max_len=128)
        phone = safe_str(data.get("phone") or data.get("zalo"), max_len=32)
    else:
        val = safe_str(request.args.get("username") or request.args.get("link") or request.args.get("q"), max_len=128)
        uid = safe_str(request.args.get("uid"), max_len=128)
        phone = safe_str(request.args.get("phone") or request.args.get("zalo"), max_len=32)

    if not _check_locket_oracle_rate_limit(get_client_ip(), has_phone=bool(phone)):
        return jsonify({
            "success": False,
            "ok": False,
            "msg": "Bạn kiểm tra quá nhiều lần. Vui lòng thử lại sau ít phút.",
        }), 429

    username = clean_locket_username(val)
    exists, verified, matched_oid = check_locket_existing_with_phone(username, uid, phone)

    if exists and verified and matched_oid:
        return jsonify({
            "success": True,
            "exists": True,
            "alreadyPurchased": True,
            "is_existing_customer": True,
            "verified": True,
            "orderCode": matched_oid,
            "order_code": matched_oid,
            "existing_order_id": matched_oid,
            "track_url": f"/track/{matched_oid}",
            "username": username or val,
        })

    if exists:
        msg = "Tài khoản này đã từng kích hoạt trên hệ thống. Nhập đúng SĐT Zalo đã mua để xem lại đơn hàng cũ."
        return jsonify({
            "success": True,
            "exists": True,
            "alreadyPurchased": True,
            "is_existing_customer": True,
            "verified": False,
            "message": msg,
            "username": username or val,
        })

    return jsonify({
        "success": True,
        "exists": False,
        "alreadyPurchased": False,
        "is_existing_customer": False,
        "verified": False,
        "username": username or val,
    })


@orders_bp.route("/api/locket/verify-existing", methods=["POST"])
def verify_existing_locket_order():
    from app import check_locket_existing_with_phone

    data = safe_json_dict(request)
    val = safe_str(data.get("username") or data.get("link"), max_len=128)
    uid = safe_str(data.get("uid"), max_len=128)
    phone = safe_str(data.get("phone") or data.get("zalo"), max_len=32)

    clean_u = clean_locket_username(val).lower()
    if not clean_u and not uid:
        return jsonify({
            "ok": False,
            "success": False,
            "verified": False,
            "msg": "Vui lòng nhập Username hoặc UID Locket.",
            "error": "Vui lòng nhập Username hoặc UID Locket.",
        }), 400

    norm_phone = normalize_phone_vn(phone)
    if not norm_phone:
        return jsonify({
            "ok": False,
            "success": False,
            "verified": False,
            "msg": "Vui lòng nhập đúng số điện thoại Zalo đã mua.",
            "error": "Vui lòng nhập đúng số điện thoại Zalo đã mua.",
        }), 400

    client_ip = get_client_ip()
    rate_key = (client_ip, clean_u or uid)
    now_ts = time.time()

    with _locket_verify_lock:
        attempts = [
            ts for ts in _locket_verify_fail_tracker.get(rate_key, [])
            if now_ts - ts < _LOCKET_VERIFY_WINDOW_SEC
        ]
        if attempts:
            _locket_verify_fail_tracker[rate_key] = attempts
        else:
            _locket_verify_fail_tracker.pop(rate_key, None)
        if len(attempts) >= _LOCKET_VERIFY_MAX_FAILS:
            return jsonify({
                "ok": False,
                "success": False,
                "verified": False,
                "msg": "Bạn thử xác minh quá nhiều lần. Vui lòng thử lại sau ít phút.",
                "error": "Bạn thử xác minh quá nhiều lần. Vui lòng thử lại sau ít phút.",
            }), 429

    exists, verified, matched_oid = check_locket_existing_with_phone(clean_u, uid, norm_phone)
    if exists and verified and matched_oid:
        with _locket_verify_lock:
            _locket_verify_fail_tracker.pop(rate_key, None)
        return jsonify({
            "ok": True,
            "success": True,
            "verified": True,
            "order_code": matched_oid,
            "orderCode": matched_oid,
            "existing_order_id": matched_oid,
            "track_url": f"/track/{matched_oid}",
        }), 200

    with _locket_verify_lock:
        attempts = [
            ts for ts in _locket_verify_fail_tracker.get(rate_key, [])
            if now_ts - ts < _LOCKET_VERIFY_WINDOW_SEC
        ]
        attempts.append(now_ts)
        _locket_verify_fail_tracker[rate_key] = attempts

    return jsonify({
        "ok": False,
        "success": False,
        "verified": False,
        "msg": "Số điện thoại Zalo không khớp với đơn hàng đã mua.",
        "error": "Số điện thoại Zalo không khớp với đơn hàng đã mua.",
    }), 403


# ========================================================
# 1. BATCH CART CHECKOUT & STATUS (/api/cart/*)
# ========================================================
def _parse_cart_int(raw_val, default=0, max_v=10_000_000) -> int:
    """Strict integer parser; allow only well-formed thousands grouping."""
    if raw_val is None or raw_val == "":
        raise ValueError("Số lượng không hợp lệ.")
    ok, val, error = parse_strict_int_bounded(raw_val, min_v=0, max_v=max_v, label="Số lượng", allow_formatted=True)
    if not ok:
        raise ValueError(error)
    return val


def _load_live_checkout_config() -> dict:
    """Load live config respecting monkeypatches in tests while merging PostgreSQL live values on Vercel."""
    # If a caller/test explicitly overrides config_manager.load_config on the instance, honor it directly.
    if "load_config" in getattr(config_manager, "__dict__", {}):
        patched_cfg = config_manager.load_config()
        return patched_cfg if isinstance(patched_cfg, dict) else {}

    base_cfg = config_manager.load_config() or {}
    live_cfg = None
    try:
        import app as _app_mod
        if hasattr(_app_mod, "load_config") and callable(_app_mod.load_config):
            loaded = _app_mod.load_config()
            if isinstance(loaded, dict):
                live_cfg = loaded
    except Exception:
        live_cfg = None

    if not isinstance(live_cfg, dict):
        return base_cfg if isinstance(base_cfg, dict) else {}

    # Merge live PostgreSQL config over base defaults without losing locket/chungsuc/hotlike package catalogs
    merged = dict(base_cfg) if isinstance(base_cfg, dict) else {}
    for k, v in live_cfg.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            sub = dict(merged[k])
            sub.update(v)
            merged[k] = sub
        elif v is not None:
            merged[k] = v
    return merged


def _get_resolved_services_enabled(cfg: dict) -> dict:
    """Resolve independent 5-service enable flags (hotlike & chungsuc strictly separate)."""
    raw_se = cfg.get("services_enabled") if isinstance(cfg, dict) else None
    try:
        from routes.admin import get_services_enabled
        return get_services_enabled(raw_se)
    except Exception:
        se = raw_se if isinstance(raw_se, dict) else {}
        return {
            "hotlike": se.get("hotlike", True) is not False,
            "chungsuc": se.get("chungsuc", True) is not False,
            "locket": se.get("locket", True) is not False,
            "mxh": se.get("mxh", True) is not False,
            "premium": se.get("premium", True) is not False,
        }



def _load_cart_pricing_config():
    """Use the same persisted premium catalog as direct checkout."""
    cfg = dict(_load_live_checkout_config())
    if "load_config" not in getattr(config_manager, "__dict__", {}):
        from app import _load_premium_services_from_db
        cfg["premium_services"] = _load_premium_services_from_db(cfg.get("premium_services", {}))
    return cfg




class CartPriceChangedError(ValueError):
    """A fresh pre-voucher quote must be confirmed before checkout."""


def _assert_cart_quote_matches(calculated_items, quoted_amounts=None, quoted_total_amount=None):
    expected = [int(c["amount"]) for c in calculated_items]
    if quoted_amounts is not None:
        if (not isinstance(quoted_amounts, list) or len(quoted_amounts) != len(expected)
                or any(type(v) is not int or v < 0 for v in quoted_amounts)
                or quoted_amounts != expected):
            raise CartPriceChangedError("Giá giỏ hàng đã thay đổi. Vui lòng kiểm tra lại giá trước khi thanh toán.")
    if quoted_total_amount is not None and (type(quoted_total_amount) is not int
            or quoted_total_amount != sum(expected)):
        raise CartPriceChangedError("Tổng giá giỏ hàng đã thay đổi. Vui lòng kiểm tra lại trước khi thanh toán.")


def _assert_premium_stock(platform, package_id, *, stock=None, needed=1):
    """Only explicitly mapped finite stock is constrained; manual/unlimited products remain available."""
    if stock is None:
        from services.revenue_automation import get_public_stock_availability
        stock = get_public_stock_availability()
    if not isinstance(stock, dict) or not stock.get("ok"):
        raise ValueError("Chưa kiểm tra được tồn kho. Vui lòng thử lại.")
    by_key = stock.get("by_premium_key") or {}
    platform, package_id = str(platform or "").lower(), str(package_id or "").lower()
    # Prefer the exact package mapping over a generic platform fallback.
    stock_key = next((k for k in (f"{platform}:{package_id}", f"{platform}_{package_id}", package_id, platform)
                      if k and k in by_key), None)
    entry = by_key.get(stock_key)
    if entry and not entry.get("unlimited") and int(entry.get("available_stock") or 0) < needed:
        raise ValueError("Gói Premium đã hết hàng hoặc không đủ số lượng trong giỏ. Vui lòng chọn gói khác.")
    return stock_key


def _assert_cart_premium_stock(calculated_items):
    counts = {}
    stock = None
    for calc in calculated_items:
        if calc.get("service_type") != "premium":
            continue
        if stock is None:
            from services.revenue_automation import get_public_stock_availability
            stock = get_public_stock_availability()
        pkg = (calc.get("package_type"), calc.get("package_id"))
        key = _assert_premium_stock(*pkg, stock=stock)
        if key is not None:
            counts[key] = counts.get(key, 0) + 1
            _assert_premium_stock(*pkg, stock=stock, needed=counts[key])


_CART_TARGET_FIELDS = {
    "chungsuc": ("code", "invite_code", "target"),
    "hotlike": ("uid", "target", "code", "username"),
    "locket": ("username", "target_user", "target", "link"),
    "mxh": ("link", "target"),
    "premium": ("target", "email", "account"),
}


def validate_cart_item(item, service_type, service=None) -> tuple[bool, dict, str]:
    """Shared target check for the cart quote and checkout: (ok, normalized, error).

    ``service`` is the resolved catalog entry (MXH service or Premium platform). Format only:
    provider lookups such as Locket UID resolution stay in the checkout path.
    """
    is_gift = bool(item.get("is_gift"))
    raw = next((item.get(key) for key in _CART_TARGET_FIELDS[service_type] if item.get(key)), "")

    if service_type == "chungsuc":
        raw_code = str(raw).strip()
        clean_code = extract_invite_code(raw_code)
        if not clean_code or len(clean_code) < 4:
            return False, {}, "Vui lòng nhập đúng mã mời hoặc link chia sẻ Sự Kiện Chung Sức."
        return True, {"code": clean_code, "raw_code": raw_code}, ""

    if service_type == "hotlike":
        raw_uid = safe_str(raw, max_len=64)
        # Gift rows carry the display text "Người nhận nhập sau" instead of a UID.
        if is_gift and not re.search(r"\d", raw_uid):
            return True, {"uid": "GIFT_PENDING"}, ""
        uid = re.sub(r"\s+", "", raw_uid)
        if not re.fullmatch(r"[0-9]{5,25}", uid):
            return False, {}, "UID Liên Quân phải gồm 5–25 chữ số."
        return True, {"uid": uid}, ""

    if service_type == "locket":
        if is_gift:
            return True, {"username": "GIFT_PENDING"}, ""
        username = clean_locket_username(safe_str(raw, max_len=256))
        if not username:
            return False, {}, "Vui lòng nhập Username Locket hợp lệ."
        return True, {"username": username}, ""

    if service_type == "mxh":
        if is_gift:
            return True, {"link": "GIFT_PENDING"}, ""
        raw_link = str(raw).strip()
        if _has_dangerous_url_scheme(raw_link):
            return False, {}, "Đường dẫn MXH không hợp lệ (chỉ chấp nhận http:// hoặc https://)."
        link = clean_mxh_link(raw_link)
        if not is_safe_mxh_target(raw_link, link):
            return False, {}, "Vui lòng nhập Link hoặc Tên người dùng MXH hợp lệ."
        plat_ok, plat_err = validate_mxh_link_platform(link, service, explicit_platform=str(item.get("platform") or ""))
        return (True, {"link": link}, "") if plat_ok else (False, {}, plat_err)

    target = str(raw).strip()
    platform = str(item.get("platform") or item.get("package_type") or "").strip().lower()
    if is_gift and not target:
        return True, {"target": "GIFT_PENDING"}, ""
    if not target:
        return False, {}, "Vui lòng nhập tài khoản / Email nhận gói Premium."
    error = validate_premium_target(target, platform, service, is_gift=is_gift)
    return (False, {}, error) if error else (True, {"target": target}, "")


def _require_cart_target(item, service_type, service=None, *, quote_only=False) -> dict:
    """Raise on a bad target. A quote may omit the target entirely to preview the price."""
    if quote_only and not any(key in item for key in _CART_TARGET_FIELDS[service_type]):
        return {}
    ok, normalized, error = validate_cart_item(item, service_type, service)
    if not ok:
        raise CartTargetError(error)
    return normalized


def calculate_cart_item_server(cfg, item, vip_pct=0, services_enabled=None, group_discounts=None, *, quote_only=False) -> dict:
    """Tính giá bán & giá vốn trên server cho từng item trong giỏ hàng (không bao giờ tin giá client)."""
    if not isinstance(item, dict):
        raise ValueError("Dữ liệu sản phẩm trong giỏ hàng không hợp lệ.")
    cfg = cfg if isinstance(cfg, dict) else {}
    se_flags = services_enabled if isinstance(services_enabled, dict) else _get_resolved_services_enabled(cfg)
    try:
        vip_pct = max(0, min(50, int(vip_pct or 0)))
    except (TypeError, ValueError):
        vip_pct = 0

    raw_stype = str(item.get("service_type") or item.get("type") or "").strip().lower()
    stype_aliases = {
        "chungsuc": "chungsuc",
        "chung_suc": "chungsuc",
        "cs": "chungsuc",
        "hotlike": "hotlike",
        "hot_like": "hotlike",
        "hl": "hotlike",
        "tanghot": "hotlike",
        "followhot": "hotlike",
        "locket": "locket",
        "locket_gold": "locket",
        "lk": "locket",
        "mxh": "mxh",
        "smm": "mxh",
        "tt": "mxh",
        "tangtim": "mxh",
        "premium": "premium",
        "prem": "premium",
        "market": "premium",
    }
    if raw_stype in stype_aliases:
        stype = stype_aliases[raw_stype]
    elif item.get("service_key") or item.get("hotlike_type") or str(item.get("package_id") or "").strip().lower() in ("fire", "moment"):
        stype = "hotlike"
    elif "invite_code" in item or "code" in item:
        stype = "chungsuc"
    elif "service_id" in item:
        stype = "mxh"
    elif "platform" in item:
        stype = "premium"
    elif "username" in item or "target_user" in item or "package_type" in item:
        stype = "locket"
    else:
        raise ValueError("Không xác định được loại dịch vụ trong giỏ hàng.")

    if isinstance(group_discounts, dict) and stype in group_discounts:
        vip_pct = int(group_discounts[stype] or 0)

    # Kiểm tra độc lập từng dịch vụ: hotlike CHỈ kiểm tra cờ hotlike (tuyệt đối KHÔNG kiểm tra chungsuc)
    if stype == "chungsuc":
        if se_flags.get("chungsuc", True) is False:
            raise ValueError("Dịch vụ Chung Sức Liên Quân hiện đang tạm ngưng nhận đơn.")
        cs_active, cs_maint_msg = check_service_active("chungsuc")
        if not cs_active:
            raise ValueError(cs_maint_msg or "Dịch vụ Chung Sức đang tạm bảo trì.")
        package_id = str(item.get("package_id") or "full_3_ruong").strip()
        checked = _require_cart_target(item, "chungsuc", quote_only=quote_only)
        clean_code, raw_code = checked.get("code", ""), checked.get("raw_code", "")

        pkgs = cfg.get("chungsuc_packages", {})
        if package_id not in pkgs:
            raise ValueError("Gói Chung Sức không hợp lệ.")
        pkg = pkgs[package_id]

        if package_id == "goi_tuy_chon":
            try:
                raw_packs = item["custom_packs"] if "custom_packs" in item else item.get("quantity", pkg.get("default_packs") or 4)
                custom_packs = _parse_cart_int(raw_packs, 4)
            except (TypeError, ValueError):
                raise ValueError("Số lượng gói tùy chọn không hợp lệ.")
            if custom_packs < 1 or custom_packs > 500:
                raise ValueError("Số lượng gói tùy chọn phải từ 1 đến 500.")
            min_packs = int(pkg.get("min_packs", 4))
            packs = max(min_packs, custom_packs)
            price_per_pack = int(pkg.get("price_per_pack", 2222))
            turns_per_pack = int(pkg.get("turns_per_pack", 38))
            base_amount = round_price_vnd(packs * price_per_pack, 1000)
            turns = packs * turns_per_pack
            pkg_name = f"Gói Tùy Chọn ({packs} gói • {turns} lượt)"
            cost_per_pack = int(pkg.get("cost_per_pack") or pkg.get("cost_price") or pkg.get("provider_cost") or 0)
            cost_amount = cost_per_pack * packs if cost_per_pack > 0 else 0
        else:
            base_amount = int(pkg.get("price", 20000))
            turns = int(pkg.get("turns", 340))
            pkg_name = pkg.get("name", "Gói Chung Sức")
            cost_amount = int(pkg.get("cost_price") or pkg.get("provider_cost") or 0)

        amount = max(1000, round_price_vnd(base_amount - int(base_amount * vip_pct / 100), 1000)) if vip_pct > 0 else base_amount
        bal_ok, bal_msg = check_upstream_balance_guard(
            cfg, "autonhanh", cost_amount, context_label=f"Cart ChungSuc {package_id}", **({"send_msg_fn": None} if quote_only else {})
        )
        if not bal_ok:
            raise CartUpstreamMaintenanceError(bal_msg)
        return {
            "service_type": "chungsuc",
            "order_prefix": "CS",
            "package_id": package_id,
            "package_type": None,
            "package_name": pkg_name,
            "base_amount": base_amount,
            "amount": amount,
            "cost_amount": cost_amount,
            "discount_pct": vip_pct,
            "quantity": turns,
            "remains": turns,
            "code": clean_code,
            "raw_code": raw_code,
            "uid": None,
            "username": None,
            "link": None,
            "target": None,
            "avatar_url": None,
            "extra_fields": {},
        }

    if stype == "hotlike":
        if se_flags.get("hotlike", True) is False:
            raise ValueError("Dịch vụ Tăng Hot Liên Quân hiện đang tạm ngưng nhận đơn.")
        hl_active, hl_maint_msg = check_service_active("hotlike")
        if not hl_active:
            raise ValueError(hl_maint_msg or "Dịch vụ Tăng Hot Liên Quân đang tạm bảo trì.")
        service_key = safe_str(
            item.get("service_key")
            or item.get("hotlike_type")
            or item.get("package_id")
            or item.get("package_type")
            or "fire",
            max_len=32,
        ).lower()
        if service_key not in ("fire", "moment"):
            service_key = "moment" if "moment" in service_key or "khoanh" in service_key else "fire"

        try:
            hl_mstate = models.get_hotlike_maintenance_state()
            if isinstance(hl_mstate, dict) and (
                hl_mstate.get(f"{service_key}_maintenance") is True
                or (hl_mstate.get("is_maintenance") is True and f"{service_key}_maintenance" not in hl_mstate)
            ):
                raise ValueError("Dịch vụ Tăng Hot hiện đang tạm bảo trì, vui lòng thử lại sau.")
        except ValueError:
            raise
        except Exception:
            pass
        try:
            if quote_only:
                from services.partners import get_cached_autonanh_service_status
                hl_up = get_cached_autonanh_service_status("FOLLOWHOT")
            else:
                hl_up = get_autonanh_service_status("FOLLOWHOT", force_refresh=False)
            if isinstance(hl_up, dict) and (
                hl_up.get(f"{service_key}_maintenance") is True
                or (hl_up.get("is_maintenance") is True and f"{service_key}_maintenance" not in hl_up)
            ):
                raise ValueError("Dịch vụ Tăng Hot hiện đang tạm bảo trì, vui lòng thử lại sau.")
        except ValueError:
            raise
        except Exception:
            pass

        hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
        default_hl = {}
        try:
            from config_manager import DEFAULT_CONFIG as _CM_DEFAULT_CONFIG
            default_hl = (_CM_DEFAULT_CONFIG.get("hotlike_services") or {}).get(service_key, {})
        except Exception:
            default_hl = {}

        svc = hl_cfg.get(service_key) if isinstance(hl_cfg.get(service_key), dict) else {}
        if not svc and not default_hl:
            raise ValueError("Gói Tăng Hot không tồn tại.")
        if svc.get("enabled") is False:
            raise ValueError(f"Dịch vụ Tăng Hot ({service_key}) hiện đang tạm đóng.")

        is_gift = bool(item.get("is_gift"))
        uid = _require_cart_target(item, "hotlike", quote_only=quote_only).get("uid", "")

        try:
            quantity = _parse_cart_int(item.get("quantity"), 0)
        except (TypeError, ValueError):
            raise ValueError("Số lượng Tăng Hot không hợp lệ.")
        min_qty = max(2000, int(svc.get("min_quantity") or default_hl.get("min_quantity") or 2000))
        if quantity < min_qty:
            raise ValueError(f"Số lượng Tăng Hot tối thiểu là {min_qty:,}.")

        try:
            markup = min(1000, max(0, int(svc.get("markup_percent", default_hl.get("markup_percent", 200)))))
        except (TypeError, ValueError):
            markup = 200

        def _extract_tier_mother_price(tiers_list):
            if not isinstance(tiers_list, list):
                return 0
            valid_tiers = []
            for tier in tiers_list:
                if not isinstance(tier, dict):
                    continue
                try:
                    tq = int(tier.get("quantity"))
                    tc = int(tier.get("provider_cost"))
                except (TypeError, ValueError):
                    continue
                if tq > 0 and tc > 0:
                    valid_tiers.append((tq, tc))
            if valid_tiers:
                tq, tc = min(valid_tiers, key=lambda t: t[0])
                return (tc * 1000 + tq - 1) // tq
            return 0

        try:
            explicit_sale_per_k = int(svc.get("sale_price_per_thousand") or 0)
        except (TypeError, ValueError):
            explicit_sale_per_k = 0
        try:
            mother_price = int(svc.get("mother_price_per_thousand") or 0)
        except (TypeError, ValueError):
            mother_price = 0
        if mother_price <= 0:
            mother_price = _extract_tier_mother_price(svc.get("price_tiers"))
        if mother_price <= 0:
            mother_price = _extract_tier_mother_price(default_hl.get("price_tiers"))
        if mother_price <= 0:
            mother_price = 1000 if service_key == "fire" else 800

        sale_price_per_k = explicit_sale_per_k if explicit_sale_per_k > 0 else ((mother_price * markup + 99) // 100)
        if sale_price_per_k <= 0:
            sale_price_per_k = max(1000, mother_price * 2)
        cost_amount = max(0, math.ceil(quantity * mother_price / 1000))
        bal_ok, bal_msg = check_upstream_balance_guard(
            cfg, "autonhanh", cost_amount, context_label=f"Cart Hotlike {service_key} x{quantity}", **({"send_msg_fn": None} if quote_only else {})
        )
        if not bal_ok:
            raise CartUpstreamMaintenanceError(bal_msg)
        base_amount = max(1000, math.ceil(quantity * sale_price_per_k / 1000))
        amount = apply_vip_discount_vnd(base_amount, vip_pct, min_amount=1000, round_step=0)
        default_name = "Hot lửa" if service_key == "fire" else "Hot like khoảnh khắc"
        pkg_name = f"{svc.get('name') or default_name} ({quantity:,} hot)"
        return {
            "service_type": "hotlike",
            "order_prefix": "HL",
            "package_id": service_key,
            "package_type": service_key,
            "package_name": pkg_name,
            "base_amount": base_amount,
            "amount": amount,
            "cost_amount": cost_amount,
            "discount_pct": vip_pct,
            "quantity": quantity,
            "remains": quantity,
            "code": uid,
            "raw_code": uid,
            "uid": uid,
            "username": None,
            "link": None,
            "target": uid,
            "avatar_url": None,
            "gift_3d": _parse_gift_3d_options(item) if is_gift else None,
            "extra_fields": {
                "hotlike_type": service_key,
                **({
                    "is_gift": True,
                    "sender_name": str(item.get("sender_name") or "").strip()[:80],
                    "wish_message": str(item.get("wish_message") or "").strip()[:500],
                } if is_gift else {}),
            },
        }

    if stype == "locket":
        pkg_type_raw = validate_locket_order_package(cfg, item)
        if se_flags.get("locket", True) is False:
            raise ValueError("Dịch vụ Locket Gold hiện đang tạm ngưng nhận đơn.")
        lk_active, lk_maint_msg = check_service_active("locket")
        if not lk_active:
            raise ValueError(lk_maint_msg or "Dịch vụ Locket Gold đang tạm bảo trì.")
        is_gift = bool(item.get("is_gift"))
        lk_uid = safe_str(item.get("uid"), max_len=120)
        username = _require_cart_target(item, "locket", quote_only=quote_only).get("username", "")
        if not is_gift and not quote_only:
            from services.locket_identity import resolve_verified_uid
            lk_uid = resolve_verified_uid(username, lk_uid)
            lim_ok, lim_msg = models.check_uid_activation_limit(lk_uid)
            if not lim_ok:
                raise ValueError(lim_msg or "UID đã vượt quá giới hạn kích hoạt.")
        lk_pricing = resolve_locket_package_pricing(cfg, pkg_type_raw, vip_pct=vip_pct)
        if not lk_pricing.get("found"):
            raise ValueError("Gói Locket không hợp lệ.")
        pkg_type = lk_pricing["package_type"]
        base_amount = int(lk_pricing["base_amount"])
        amount = int(lk_pricing["amount"])
        cost_amount = int(lk_pricing["cost_amount"])
        pkg_name = lk_pricing["package_name"]
        return {
            "service_type": "locket",
            "order_prefix": "LK",
            "package_id": pkg_type,
            "package_type": pkg_type,
            "package_name": pkg_name,
            "base_amount": base_amount,
            "amount": amount,
            "cost_amount": cost_amount,
            "discount_pct": vip_pct,
            "quantity": 1,
            "remains": 1,
            "code": None,
            "raw_code": None,
            "uid": lk_uid if not is_gift else None,
            "username": username,
            "link": None,
            "target": username,
            "avatar_url": _sanitize_optional_http_url(item.get("avatar")) or None,
            "gift_3d": _parse_gift_3d_options(item) if is_gift else None,
            "extra_fields": {
                "is_gift": True,
                "sender_name": str(item.get("sender_name") or "").strip()[:80],
                "wish_message": str(item.get("wish_message") or "").strip()[:500],
            } if is_gift else {},
        }

    if stype == "mxh":
        if se_flags.get("mxh", True) is False:
            raise ValueError("Dịch vụ Mạng Xã Hội hiện đang tạm ngưng nhận đơn.")
        mxh_active, mxh_maint_msg = check_service_active("mxh")
        if not mxh_active:
            raise ValueError(mxh_maint_msg or "Dịch vụ Mạng Xã Hội đang tạm bảo trì.")
        is_gift = bool(item.get("is_gift"))
        service_id = item.get("service_id") or item.get("package_id")
        try:
            quantity = _parse_cart_int(item.get("quantity"), 1000)
        except (TypeError, ValueError):
            raise ValueError("Số lượng MXH không hợp lệ.")
        if quantity <= 0:
            raise ValueError("Số lượng MXH phải lớn hơn 0.")

        from services.tangtim_client import canonical_mxh_services_by_id
        s_target = canonical_mxh_services_by_id(cfg).get(str(service_id))
        if not s_target:
            raise ValueError("Dịch vụ mạng xã hội không tồn tại.")
        if (
            s_target.get("active", True) is False
            or s_target.get("admin_disabled", False)
            or s_target.get("enabled", True) is False
            or s_target.get("is_active", True) is False
            or s_target.get("upstream_available", True) is False
            or s_target.get("is_maintenance") is True
        ):
            raise ValueError("Gói dịch vụ MXH này hiện đang tạm bảo trì.")
        from services.tangtim_client import is_mxh_service_tangtim_ready, resolve_tangtim_service_id
        if not is_mxh_service_tangtim_ready(s_target, cfg=cfg):
            raise ValueError("Gói dịch vụ MXH này chưa được gắn mã máy chủ đối tác hợp lệ, vui lòng chọn gói khác.")
        resolved_tt_sid = resolve_tangtim_service_id(s_target, cfg=cfg)

        link = _require_cart_target(item, "mxh", s_target, quote_only=quote_only).get("link", "")

        min_q = int(s_target.get("min") or s_target.get("min_qty") or 10)
        max_q = int(s_target.get("max") or s_target.get("max_qty") or 1000000)
        if quantity < min_q or (max_q >= min_q and quantity > max_q):
            raise ValueError(f"Số lượng MXH không hợp lệ (Tối thiểu: {min_q:,}, Tối đa: {max_q:,}).")

        mxh_pricing = compute_mxh_unit_and_total(s_target, cfg, quantity, vip_pct=vip_pct)
        unit_p = mxh_pricing["effective_unit_price"]
        if unit_p <= 0 or mxh_pricing["amount"] <= 0:
            raise ValueError("Dịch vụ MXH này chưa được cấu hình đơn giá hợp lệ.")

        base_amount = int(mxh_pricing["base_amount"])
        amount = int(mxh_pricing["amount"])
        cost_amount = int(mxh_pricing["cost_amount"])
        bal_ok, bal_msg = check_upstream_balance_guard(
            cfg, "tangtim", cost_amount, context_label=f"Cart MXH #{service_id} x{quantity}", **({"send_msg_fn": None} if quote_only else {})
        )
        if not bal_ok:
            raise CartUpstreamMaintenanceError(bal_msg)
        raw_s_name = str(s_target.get("name") or "Tương tác MXH").strip()
        clean_s_name = re.sub(
            r"^\s*\[\s*\d+(?:[.,]\d+)?\s*(?:đ|d|vnd|xu)?\s*(?:/\s*(?:lượt|luot|1k|1000|unit)?)?\s*\]\s*",
            "",
            raw_s_name,
            flags=re.IGNORECASE,
        ).strip() or "Tương tác MXH"
        pkg_name = f"{clean_s_name} ({quantity:,})"
        return {
            "service_type": "mxh",
            "order_prefix": "TT",
            "package_id": str(service_id),
            "package_type": None,
            "package_name": pkg_name,
            "base_amount": base_amount,
            "amount": amount,
            "cost_amount": cost_amount,
            "discount_pct": vip_pct,
            "quantity": quantity,
            "remains": quantity,
            "code": None,
            "raw_code": None,
            "uid": None,
            "username": None,
            "link": link,
            "target": link,
            "avatar_url": None,
            "gift_3d": _parse_gift_3d_options(item) if is_gift else None,
            "extra_fields": {
                "comments": item.get("comments"),
                "tangtim_service_id": resolved_tt_sid,
                **({
                    "is_gift": True,
                    "sender_name": str(item.get("sender_name") or "").strip()[:80],
                    "wish_message": str(item.get("wish_message") or "").strip()[:500],
                } if is_gift else {}),
            },
        }

    # Premium
    if se_flags.get("premium", True) is False:
        raise ValueError("Chợ Dịch Vụ Premium hiện đang tạm đóng.")
    pr_active, pr_maint_msg = check_service_active("premium")
    if not pr_active:
        raise ValueError(pr_maint_msg or "Chợ Dịch Vụ Premium đang tạm bảo trì.")
    platform = str(item.get("platform") or item.get("package_type") or "").strip().lower()
    pkg_id = str(item.get("package_id") or "").strip()
    prem_cfg = cfg.get("premium_services", {})
    plat_data = prem_cfg.get(platform)
    if not isinstance(plat_data, dict) or plat_data.get("active", True) is False:
        raise ValueError("Dịch vụ Premium không tồn tại hoặc đang tạm ngưng.")
    target = _require_cart_target(item, "premium", plat_data, quote_only=quote_only).get("target", "")
    packages = plat_data.get("packages", {})
    if isinstance(packages, dict):
        pkg_obj = packages.get(pkg_id) or next(
            (p for p in packages.values() if isinstance(p, dict) and str(p.get("id")) == str(pkg_id)),
            None,
        )
    else:
        pkg_obj = next(
            (p for p in (packages or []) if isinstance(p, dict) and str(p.get("id")) == str(pkg_id)),
            None,
        )
    if not isinstance(pkg_obj, dict) or pkg_obj.get("active", True) is False:
        raise ValueError("Gói thời hạn Premium không tồn tại hoặc đang tạm ngưng.")
    ok_price, base_amount, price_error = parse_strict_int_bounded(pkg_obj.get("price"), min_v=1, max_v=500_000_000, label="Giá gói Premium")
    if not ok_price:
        raise ValueError(price_error)
    from services.partner_tiers import enabled, premium_cost, protect_price
    amount = max(1000, round_price_vnd(base_amount - int(base_amount * vip_pct / 100), 1000)) if vip_pct > 0 else base_amount
    cost_amount = int(pkg_obj.get("cost_price") or pkg_obj.get("provider_cost") or 0)
    if enabled(cfg):
        quoted_cost = premium_cost(platform, pkg_id, pkg_obj)
        quote = protect_price(base_amount, vip_pct, quoted_cost)
        amount = max(1000, quote["amount"])
        vip_pct = quote["discount_pct"]
        if quoted_cost is not None:
            cost_amount = int(quoted_cost)
    pkg_name = f"{plat_data.get('name', platform.title())} - {pkg_obj.get('name', pkg_id)}"
    is_gift = bool(item.get("is_gift"))
    return {
        "service_type": "premium",
        "order_prefix": "PR",
        "package_id": pkg_id,
        "package_type": platform,
        "package_name": pkg_name,
        "base_amount": base_amount,
        "amount": amount,
        "cost_amount": cost_amount,
        "discount_pct": vip_pct,
        "quantity": 1,
        "remains": 1,
        "code": None,
        "raw_code": None,
        "uid": None,
        "username": None,
        "link": None,
        "target": target,
        "avatar_url": None,
        "gift_3d": _parse_gift_3d_options(item) if is_gift else None,
        "extra_fields": {
            "platform": platform,
            **({
                "is_gift": True,
                "sender_name": str(item.get("sender_name") or "").strip()[:80],
                "wish_message": str(item.get("wish_message") or "").strip()[:500],
            } if is_gift else {}),
        },
    }


def _query_batch_orders(db, batch_code: str):
    bcode = str(batch_code or "").strip().upper()
    if not bcode:
        return []
    from sqlalchemy import or_
    if hasattr(models.Order, "batch_code"):
        q = db.query(models.Order).filter(
            or_(
                models.Order.batch_code == bcode,
                models.Order.order_id.like(f"{bcode}-%"),
            )
        )
    else:
        q = db.query(models.Order).filter(models.Order.order_id.like(f"{bcode}-%"))
    return q.order_by(models.Order.order_id.asc()).all()


def _format_batch_response(batch_orders, batch_code, bank_name, acc_no, acc_name, vip_info=None, reused=False, db=None, client_ip=None):
    first = batch_orders[0] if batch_orders else None
    total_amount = sum(int(o.amount or 0) for o in batch_orders)
    qr_url = first.qr_url if first else ""
    now_dt = now_gmt7()
    exp_dt = (first.expires_at if first and first.expires_at else (
        first.created_at + timedelta(minutes=15) if first and first.created_at else now_dt + timedelta(minutes=15)
    ))
    server_ms = models.now_utc_ms()
    exp_ms = min(models.to_unix_ms(exp_dt, assume_vn_if_naive=True), server_ms + 900_000)

    resolved_ip = client_ip
    if not resolved_ip:
        try:
            resolved_ip = get_client_ip()
        except Exception:
            resolved_ip = "127.0.0.1"

    serialized_orders = []
    gift_by_order = {}
    if db and batch_orders:
        b_oids = [o.order_id for o in batch_orders if o.order_id]
        if b_oids:
            for g_item in db.query(models.GiftLink).filter(models.GiftLink.order_code.in_(b_oids)).all():
                if g_item.order_code and g_item.order_code not in gift_by_order:
                    gift_by_order[g_item.order_code] = g_item
    for o in batch_orders:
        if str(o.status or "").upper() in ("PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS"):
            od = enrich_order_with_signed_links(o, resolved_ip, db=db)
        else:
            od = o.sanitize_for_client(exact_match=True, token_match=True)
        od["batch_code"] = batch_code
        od["expires_at_ms"] = exp_ms
        od["server_time_ms"] = server_ms
        gift = gift_by_order.get(o.order_id)
        if gift:
            od.update({
                "is_gift": True,
                "gift_token": gift.gift_token,
                "gift_url": f"/gift/{gift.gift_token}",
            })
        _attach_order_tracking_extras(od, o, allow_review_and_ticket=True)
        serialized_orders.append(od)

    batch_tg_link, batch_tg_start = _resolve_telegram_order_links(batch_code)

    payload = {
        "ok": True,
        "success": True,
        "reused": bool(reused),
        "batch_code": batch_code,
        "order_code": batch_code,
        "content": batch_code,
        "telegram_link_url": batch_tg_link,
        "telegram_start_param": batch_tg_start,
        "total_amount": total_amount,
        "amount": total_amount,
        "amount_formatted": format_currency_vnd(total_amount),
        "qr_url": qr_url,
        "bank_name": bank_name,
        "bank_number": acc_no,
        "bank_holder_name": acc_name,
        "account_number": acc_no,
        "account_name": acc_name,
        "orders": serialized_orders,
        "expires_at_ms": exp_ms,
        "expires_at": exp_ms,
        "server_time_ms": server_ms,
        "server_time": server_ms,
    }
    if vip_info is not None:
        payload["vip"] = vip_info
    return payload


class CartFirewallBlockedError(Exception):
    """Raised when an item target, phone, or IP matches an active FirewallRule."""


class CartUpstreamMaintenanceError(Exception):
    """Raised when upstream partner balance guard pauses new order intake."""


class CartTargetError(ValueError):
    """The UID, link, username or email of a cart item is missing or malformed."""


class CartItemValidationError(ValueError):
    """Structured per-item cart validation failure for HTTP 400 UI highlighting."""

    def __init__(self, message: str, item_index: int = 0, service_type: str = "", raw_reason: str = ""):
        super().__init__(message)
        self.item_index = int(item_index)
        self.item_number = self.item_index + 1
        self.service_type = str(service_type or "").strip().lower()
        self.raw_reason = str(raw_reason or message)
        self.invalid_items = [
            {
                "index": self.item_index,
                "item_number": self.item_number,
                "service_type": self.service_type,
                "reason": self.raw_reason,
            }
        ]


_CART_SERVICE_LABELS = {
    "chungsuc": "Chung Sức",
    "hotlike": "Tăng Hot",
    "locket": "Locket Gold",
    "mxh": "Mạng Xã Hội",
    "premium": "Chợ Premium",
}

def _normalize_locket_cart_target(raw_val) -> str:
    """Chuẩn hóa mục tiêu Locket (bỏ @, lowercase, trim, trích username từ locket.cam/locket.com/locket.camera)."""
    return clean_locket_username(safe_str(raw_val, max_len=256)).lower()


def _is_locket_cart_item(item: dict) -> bool:
    """Xác định một item giỏ hàng có thuộc dịch vụ/gói Locket hay không."""
    if not isinstance(item, dict):
        return False
    raw_stype = str(item.get("service_type") or item.get("type") or "").strip().lower()
    if raw_stype in ("locket", "locket_gold", "lk"):
        return True
    if raw_stype:
        return False
    pkg_raw = str(item.get("package_type") or item.get("package_id") or "").strip().lower()
    if pkg_raw in ("with_dns", "no_dns", "locket_with_dns", "locket_no_dns"):
        return True
    if not (
        item.get("service_key")
        or item.get("hotlike_type")
        or "invite_code" in item
        or "code" in item
        or "service_id" in item
        or "platform" in item
    ) and ("username" in item or "target_user" in item or "package_type" in item):
        return True
    return False


def _validate_no_duplicate_locket_items(items: list) -> None:
    """
    Chặn trùng tài khoản Locket trong cùng một lần checkout giỏ hàng (khi not is_gift).
    Ném CartItemValidationError nếu >= 2 item không phải quà tặng trỏ cùng một tài khoản Locket.
    """
    seen_targets: dict[str, int] = {}
    for idx, it in enumerate(items):
        if not isinstance(it, dict) or bool(it.get("is_gift")):
            continue
        if not _is_locket_cart_item(it):
            continue
        raw_u = it.get("username") or it.get("target_user") or it.get("target") or it.get("link") or ""
        norm_u = _normalize_locket_cart_target(raw_u)
        raw_uid = safe_str(it.get("uid"), max_len=120)
        norm_uid = _normalize_locket_cart_target(raw_uid) if raw_uid else ""
        keys = []
        if norm_u:
            keys.append(("username", norm_u))
        if norm_uid and norm_uid != norm_u:
            keys.append(("uid", norm_uid))
        if not keys:
            continue
        matched = next(((kind, k) for kind, k in keys if k in seen_targets), None)
        if matched is not None:
            match_kind, match_val = matched
            dup_disp = f"@{match_val}" if match_kind == "username" else f"UID {match_val}"
            reason = (
                f"Tài khoản Locket {dup_disp} đang bị trùng trong giỏ hàng — "
                "mỗi tài khoản Locket chỉ cần mua 1 gói nâng cấp. Vui lòng xóa bớt mục trùng!"
            )
            err = CartItemValidationError(
                reason,
                item_index=idx,
                service_type="locket",
                raw_reason=reason,
            )
            err.error_code = "DUPLICATE_LOCKET_TARGET"
            raise err
        for _kind, k in keys:
            seen_targets[k] = idx


def build_admin_cart_inline_keyboard(batch_code: str) -> dict:
    """Tạo Inline Keyboard 2x2 chuẩn cho tin nhắn Admin giỏ hàng mới (callback_data <= 64 bytes)."""
    bcode = str(batch_code or "").strip().upper()

    def _cb(prefix: str) -> str:
        raw = f"{prefix}:{bcode}"
        encoded = raw.encode("utf-8")
        if len(encoded) <= 64:
            return raw
        return encoded[:64].decode("utf-8", errors="ignore")

    return {
        "inline_keyboard": [
            [
                {"text": "✅ Duyệt Cả Giỏ", "callback_data": _cb("adm:approve")},
                {"text": "❌ Hủy Giỏ", "callback_data": _cb("adm:cancel")},
            ],
            [
                {"text": "📋 Xem Đơn Con", "callback_data": _cb("adm:cart")},
                {"text": "🚫 Chặn SĐT/IP", "callback_data": _cb("adm:ban")},
            ],
        ]
    }


def _format_admin_cart_child_line(idx: int, order_item: dict) -> str:
    stype = str(order_item.get("service_type") or "").strip().lower()
    svc_label = _CART_SERVICE_LABELS.get(stype, stype.upper() or "Dịch vụ")
    is_gift = bool(order_item.get("is_gift"))
    amt_val = int(order_item.get("item_amount") or order_item.get("amount") or 0)
    amt_fmt = format_currency_vnd(amt_val)

    if is_gift:
        target_disp = "Quà tặng"
    elif stype == "locket":
        u = str(order_item.get("username") or order_item.get("target") or "").strip().lstrip("@")
        target_disp = f"@{u}" if u else "Locket"
    elif stype == "hotlike":
        uid_v = str(order_item.get("uid") or order_item.get("target") or "").strip()
        qty_v = int(order_item.get("quantity") or 0)
        target_disp = f"UID {uid_v}" + (f" x{qty_v:,}" if qty_v > 0 else "")
    elif stype == "chungsuc":
        code_v = str(order_item.get("code") or order_item.get("target") or "").strip()
        target_disp = code_v or "Chung Sức"
    elif stype == "mxh":
        pkg_n = str(order_item.get("package_name") or "").strip()
        if pkg_n:
            svc_label = pkg_n[:38]
        lnk = str(order_item.get("link") or order_item.get("target") or "").strip()
        lnk = re.sub(r"^https?://(?:www\.)?", "", lnk, flags=re.IGNORECASE)
        target_disp = (lnk[:30] + "...") if len(lnk) > 33 else (lnk or "MXH")
    else:
        pkg_n = str(order_item.get("package_name") or "").strip()
        if pkg_n:
            svc_label = pkg_n[:38]
        tgt = str(order_item.get("target") or "").strip()
        target_disp = (tgt[:30] + "...") if len(tgt) > 33 else (tgt or "Premium")

    return f"{idx}. {html.escape(svc_label)} (<code>{html.escape(target_disp)}</code>) — <b>{html.escape(amt_fmt)}</b>"


def build_admin_cart_alert_message(
    batch_code: str,
    child_orders: list,
    *,
    final_amount: int,
    original_amount: int = 0,
    zalo: str = "",
    client_ip: str = "",
    vip_pct: int = 0,
    voucher_code: str = "",
    voucher_discount: int = 0,
    paid_by_voucher: bool = False,
    bundle_title: str = "",
) -> str:
    bcode = str(batch_code or "").strip().upper()
    lines = [f"🛒 <b>[GIỎ HÀNG MỚI: #{html.escape(bcode)}]</b>"]
    if bundle_title:
        lines.append(f"• Combo: <b>{html.escape(str(bundle_title))}</b>")
    lines.append(f"• Số đơn con: <b>{len(child_orders or [])}</b>")

    for idx, ch in enumerate((child_orders or [])[:10], start=1):
        if isinstance(ch, dict):
            lines.append(_format_admin_cart_child_line(idx, ch))

    final_int = max(0, int(final_amount or 0))
    orig_int = max(0, int(original_amount or 0))
    discount_notes = []
    if int(vip_pct or 0) > 0:
        discount_notes.append(f"VIP -{int(vip_pct)}%")
    if voucher_code and int(voucher_discount or 0) > 0:
        discount_notes.append(f"Voucher {html.escape(str(voucher_code))} (-{format_currency_vnd(int(voucher_discount))})")

    if orig_int > final_int:
        note_suffix = f" ({', '.join(discount_notes)})" if discount_notes else ""
        lines.append(
            f"• Giá gốc: <s>{html.escape(format_currency_vnd(orig_int))}</s> → "
            f"Thực thu: <b>{html.escape(format_currency_vnd(final_int))}</b>{note_suffix}"
        )
    else:
        lines.append(f"• Tổng tiền: <b>{html.escape(format_currency_vnd(final_int))}</b>")

    contact_parts = [f"Zalo: <code>{html.escape(str(zalo or 'N/A'))}</code>"]
    if client_ip:
        contact_parts.append(f"IP: <code>{html.escape(str(client_ip))}</code>")
    lines.append("• " + " | ".join(contact_parts))

    if paid_by_voucher:
        lines.append(f"🎟️ <i>Đã thanh toán 100% bằng Voucher ({html.escape(str(voucher_code or ''))})!</i>")
    else:
        lines.append("⏳ <i>Đang chờ khách thanh toán VietQR...</i>")
    return "\n".join(lines)


def _send_admin_cart_telegram_alert(msg_text: str, batch_code: str) -> None:
    import services.telegram_bot as _tg_bot

    kb = build_admin_cart_inline_keyboard(batch_code)
    msg_fn = getattr(_tg_bot, "send_telegram_msg", None)
    message_fn = getattr(_tg_bot, "send_telegram_message", None)
    msg_fn_patched = callable(msg_fn) and getattr(msg_fn, "__module__", "") != "services.telegram_bot"
    message_fn_patched = callable(message_fn) and getattr(message_fn, "__module__", "") != "services.telegram_bot"
    if message_fn_patched:
        sender = message_fn
    elif msg_fn_patched:
        sender = msg_fn
    elif callable(message_fn):
        sender = message_fn
    else:
        sender = msg_fn

    if not callable(sender):
        return
    try:
        sender(msg_text, reply_markup=kb)
    except TypeError:
        sender(msg_text)


def create_cart_batch_orders(conn, items, customer_zalo="", idempotency_key=None, client_ip="", voucher_code="", ref_code="", idem_fingerprint=None, quoted_amounts=None, quoted_total_amount=None) -> dict:
    """Tạo một batch giỏ hàng (1..10 đơn con) chung 1 batch_code & 1 mã VietQR duy nhất."""
    if not isinstance(items, list) or not (1 <= len(items) <= 10):
        raise ValueError("Giỏ hàng phải chứa từ 1 đến 10 sản phẩm.")

    _validate_no_duplicate_locket_items(items)

    cleaned_ref_code = models.normalize_affiliate_ref_code(ref_code)

    cfg = _load_cart_pricing_config()
    se_flags = _get_resolved_services_enabled(cfg)
    pay_cfg = cfg.get("payment", {}) if isinstance(cfg, dict) else {}
    bank_id = str(pay_cfg.get("bank_id") or "").strip() or "970454"
    bank_name = str(pay_cfg.get("bank_name") or "").strip() or "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    acc_no = str(pay_cfg.get("account_number") or "").strip() or payment_default("account_number")
    acc_name = str(pay_cfg.get("account_name") or "").strip() or payment_default("account_name")
    if not acc_no or not acc_name:
        raise ValueError("Cổng thanh toán đang bảo trì, vui lòng thử lại sau.")

    cleaned_zalo, zalo_err = validate_required_vn_zalo(customer_zalo)
    if zalo_err:
        raise ValueError(zalo_err)
    cleaned_idem = str(idempotency_key or "").strip()[:64] or None
    cleaned_voucher = str(voucher_code or "").strip().upper()
    if cleaned_idem and not idem_fingerprint:
        idem_fingerprint = idempotency_fingerprint({"zalo": cleaned_zalo, "items": items, "voucher": cleaned_voucher, "ref": cleaned_ref_code})

    own_session = conn is None
    db = models.SessionLocal() if own_session else conn
    try:
        if cleaned_idem:
            existing_idem = db.query(models.Order).filter(models.Order.idempotency_key == cleaned_idem).first()
            if existing_idem:
                if not idempotency_replay_matches(existing_idem, idem_fingerprint):
                    raise IdempotencyConflictError()
                existing_bcode = str(
                    getattr(existing_idem, "batch_code", None)
                    or existing_idem.get_extra("batch_code")
                    or (existing_idem.order_id.rsplit("-", 1)[0] if "-" in str(existing_idem.order_id) else existing_idem.order_id)
                ).strip().upper()
                existing_batch = _query_batch_orders(db, existing_bcode) or [existing_idem]
                return _format_batch_response(existing_batch, existing_bcode, bank_name, acc_no, acc_name, reused=True, db=db)

        vip_info = models.get_vip_discount(db, phone=cleaned_zalo)
        vip_pct = int(vip_info.get("discount_pct", 0))
        from services.partner_tiers import GROUPS, group_vip, enabled
        group_discounts = {g: group_vip(vip_info, cfg, g, phone=cleaned_zalo, db=db).get("discount_pct", 0)
                           for g in GROUPS} if enabled(cfg) else None

        calculated_items = []
        for idx, it in enumerate(items, start=1):
            try:
                calc = calculate_cart_item_server(cfg, it, vip_pct=vip_pct, services_enabled=se_flags, group_discounts=group_discounts)
            except ValueError as item_exc:
                raw_svc = str((it.get("service_type") if isinstance(it, dict) else "") or "").strip().lower()
                svc_label = _CART_SERVICE_LABELS.get(raw_svc, raw_svc.upper() or "Sản phẩm")
                raw_reason = str(item_exc).strip() or "Thông tin sản phẩm không hợp lệ."
                detailed_msg = f"Món #{idx} ({svc_label}): {raw_reason}"
                raise CartItemValidationError(
                    detailed_msg,
                    item_index=idx - 1,
                    service_type=raw_svc,
                    raw_reason=raw_reason,
                ) from item_exc
            calculated_items.append(calc)
        _validate_no_duplicate_locket_items([
            {**calc, "is_gift": bool((calc.get("extra_fields") or {}).get("is_gift"))}
            for calc in calculated_items
        ])
        _assert_cart_quote_matches(calculated_items, quoted_amounts, quoted_total_amount)
        _assert_cart_premium_stock(calculated_items)
        for c in calculated_items:
            c["item_amount"] = int(c["amount"] or 0)
            c["voucher_discount"] = 0
            for cand_t in (c.get("uid"), c.get("username"), c.get("code"), c.get("link"), c.get("target")):
                t_val = str(cand_t or "").strip()
                if not t_val or t_val.upper() == "GIFT_PENDING":
                    continue
                fw_c_blocked, fw_c_reason = _check_firewall_guard(
                    ip=client_ip,
                    phone=cleaned_zalo,
                    target=t_val,
                    db=db,
                )
                if fw_c_blocked:
                    raise CartFirewallBlockedError(fw_c_reason)
        total_amount = sum(int(c["amount"]) for c in calculated_items)
        batch_code = f"CART{secrets.token_hex(3).upper()}"
        created_dt = now_gmt7()
        expires_dt = created_dt + timedelta(minutes=15)

        vres = None
        paid_by_voucher = False
        if cleaned_voucher:
            candidates = [cleaned_zalo] + [
                c.get("uid") or c.get("username") or c.get("target") or c.get("link") or c.get("code")
                for c in calculated_items
            ]
            vres = models.consume_refund_voucher(
                db,
                code=cleaned_voucher,
                order_id=batch_code,
                order_amount=total_amount,
                candidates=candidates,
            )
            if not vres.get("ok"):
                db.rollback()
                raise ValueError(vres.get("error") or "Mã voucher không hợp lệ.")

            remaining_disc = int(vres["discount_amount"])
            for c in calculated_items:
                if remaining_disc <= 0:
                    c["voucher_discount"] = 0
                    continue
                item_amt = int(c["amount"] or 0)
                deduct = min(item_amt, remaining_disc)
                c["amount"] = item_amt - deduct
                c["voucher_discount"] = deduct
                remaining_disc -= deduct
            total_amount = int(vres["final_amount"])
            paid_by_voucher = bool(total_amount == 0)

        if 0 < total_amount < MIN_VIETQR_AMOUNT:
            # VietQR cannot charge less. Put the difference on a charged item, so the orders, the cart and
            # the QR code all carry the amount the customer really pays.
            topup = MIN_VIETQR_AMOUNT - int(total_amount)
            charged = next(c for c in calculated_items if int(c["amount"] or 0) > 0)
            charged["amount"] = int(charged["amount"]) + topup
            charged["vietqr_min_topup"] = topup
            total_amount = MIN_VIETQR_AMOUNT

        if total_amount > 0:
            payment_details = _create_payment_qr_details(int(total_amount), batch_code, bank_id, bank_name, acc_no, acc_name)
            qr_url = payment_details["qr_url"]
            resolved_bank_name = payment_details["bank_name"]
            resolved_acc_no = payment_details["bank_number"]
            resolved_acc_name = payment_details["bank_holder_name"]
        else:
            qr_url = ""
            resolved_bank_name = bank_name
            resolved_acc_no = acc_no
            resolved_acc_name = acc_name

        created_orders = []
        for idx, c in enumerate(calculated_items, start=1):
            order_id = f"{batch_code}-{idx}"
            extra_fields = c.get("extra_fields") or {}
            is_item_gift = bool(extra_fields.get("is_gift"))
            true_item_amt = int(c.get("item_amount") or c["amount"] or 0)
            is_locket_keep_gold = (
                c["service_type"] == "locket"
                and not is_item_gift
                and str(c.get("package_type") or c.get("package_id") or "").strip().lower() != "no_dns"
            )
            item_voucher_disc = int(c.get("voucher_discount") or 0)
            item_cash_paid = max(0, int(c["amount"] or 0))
            item_gross_amt = max(item_cash_paid + item_voucher_disc, true_item_amt)
            item_partner_cost = max(0, int(c.get("cost_amount") or 0))
            extra_obj = {
                "ip": client_ip,
                "vip": vip_info,
                "batch_code": batch_code,
                "item_amount": true_item_amt,
                "item_amount_formatted": format_currency_vnd(true_item_amt),
                "gross_amount": item_gross_amt,
                "voucher_used_amount": item_voucher_disc,
                "cash_paid_amount": item_cash_paid,
                "partner_cost_amount": item_partner_cost,
                "pkg_type": c.get("package_type") or c.get("package_id"),
                "service_id": c.get("package_id"),
                "show_locket_vip_config": bool(is_locket_keep_gold),
                **extra_fields,
            }
            if c.get("vietqr_min_topup"):
                extra_obj["vietqr_min_topup"] = int(c["vietqr_min_topup"])
            if cleaned_ref_code:
                extra_obj["ref_code"] = cleaned_ref_code
            if vres:
                extra_obj["voucher_code"] = vres["code"]
                extra_obj["voucher_discount"] = int(c.get("voucher_discount") or 0)
                extra_obj["batch_voucher_discount"] = int(vres["discount_amount"])
                extra_obj["voucher_initial_amount"] = int(vres.get("initial_amount") or 0)
                extra_obj["voucher_remaining_after"] = int(vres.get("remaining_after", vres.get("remaining_amount", 0)))
                if paid_by_voucher:
                    extra_obj["paid_by_voucher"] = True

            raw_item_src = items[idx - 1] if (idx - 1) < len(items) and isinstance(items[idx - 1], dict) else {}
            resolved_sc = _resolve_initial_start_count(
                raw_item_src,
                service_type=c["service_type"],
                uid=c.get("uid") or "",
                service_key=c.get("package_id") or "",
            )
            if resolved_sc is not None:
                extra_obj["start_count"] = resolved_sc

            item_status = "PAID" if paid_by_voucher else "PENDING"
            item_partner_status = (
                ("GIFT_READY" if is_item_gift else "WAITING")
                if paid_by_voucher
                else "WAITING"
            )
            order_kwargs = dict(
                order_id=order_id,
                service_type=c["service_type"],
                package_id=c["package_id"],
                package_type=c["package_type"],
                package_name=c["package_name"],
                amount=c["amount"],
                amount_formatted=format_currency_vnd(c["amount"]),
                status=item_status,
                partner_status=item_partner_status,
                zalo=cleaned_zalo,
                username=c["username"],
                uid=c["uid"],
                avatar_url=c["avatar_url"],
                code=c["code"],
                raw_code=c["raw_code"],
                link=c["link"],
                target=c["target"],
                token=secrets.token_hex(16),
                qr_url=qr_url,
                quantity=c["quantity"],
                remains=c["remains"],
                cost_amount=c["cost_amount"],
                discount_pct=int(c.get("discount_pct", vip_pct)),
                vip_tier=vip_info.get("tier"),
                idempotency_key=cleaned_idem if idx == 1 else None,
                extra_data=json.dumps(extra_obj),
                created_at=created_dt,
                paid_at=created_dt if paid_by_voucher else None,
                expires_at=expires_dt,
            )
            if resolved_sc is not None and hasattr(models.Order, "start_count"):
                order_kwargs["start_count"] = resolved_sc
            if hasattr(models.Order, "batch_code"):
                order_kwargs["batch_code"] = batch_code
            if hasattr(models.Order, "ip_address"):
                order_kwargs["ip_address"] = client_ip

            db_order = models.Order(**order_kwargs)
            stamp_order_replay_metadata(db_order, idem_fingerprint if idx == 1 else None)
            if has_request_context():
                db_order.set_extra("privacy_consent", True)
            db.add(db_order)
            created_orders.append(db_order)
            if is_item_gift:
                gift_token = secrets.token_urlsafe(18)
                g3d = c.get("gift_3d") if isinstance(c.get("gift_3d"), dict) else {}
                db.add(models.GiftLink(
                    gift_token=gift_token,
                    order_code=order_id,
                    service_code=c["service_type"],
                    package_name=c["package_name"],
                    quantity=int(c["quantity"] or 1),
                    sender_name=str(extra_fields.get("sender_name") or ""),
                    wish_message=str(extra_fields.get("wish_message") or ""),
                    card_theme=str(g3d.get("card_theme") or "birthday"),
                    music_box_enabled=bool(g3d.get("music_box_enabled", True)),
                    riddle_question=str(g3d.get("riddle_question") or ""),
                    riddle_answer_hash=str(g3d.get("riddle_answer_hash") or ""),
                    unlock_at=g3d.get("unlock_at"),
                    claim_status="READY" if paid_by_voucher else "WAITING_PAYMENT",
                    created_at=created_dt,
                ))

        if hasattr(models, "CartBatch"):
            batch_items_summary = [
                {
                    "order_id": o.order_id,
                    "service_type": o.service_type,
                    "package_id": o.package_id,
                    "package_type": o.package_type,
                    "package_name": o.package_name,
                    "quantity": int(o.quantity or 1),
                    "hotlike_type": o.get_extra("hotlike_type") if hasattr(o, "get_extra") else None,
                    "platform": o.get_extra("platform") if hasattr(o, "get_extra") else None,
                    "item_amount": int(o.get_extra("item_amount") or o.amount or 0) if hasattr(o, "get_extra") else int(o.amount or 0),
                    "amount": int(o.amount or 0),
                    "amount_formatted": o.amount_formatted or format_currency_vnd(int(o.amount or 0)),
                    "status": o.status,
                    "target": o.uid or o.username or o.code or o.link or o.target or "",
                    **({"start_count": _extract_order_start_count(o)} if _extract_order_start_count(o) is not None else {}),
                }
                for o in created_orders
            ]
            db.add(models.CartBatch(
                batch_code=batch_code,
                zalo=cleaned_zalo,
                total_amount=int(total_amount),
                amount_formatted=format_currency_vnd(int(total_amount)),
                status="PAID" if paid_by_voucher else "PENDING",
                qr_url=qr_url,
                bank_name=resolved_bank_name,
                account_number=resolved_acc_no,
                account_name=resolved_acc_name,
                voucher_code=vres["code"] if vres else None,
                voucher_discount=int(vres["discount_amount"]) if vres else 0,
                voucher_initial_amount=int(vres.get("initial_amount") or 0) if vres else 0,
                voucher_remaining_after=(
                    int(vres.get("remaining_after", vres.get("remaining_amount", 0))) if vres else None
                ),
                item_count=len(created_orders),
                items_json=json.dumps(batch_items_summary, ensure_ascii=False),
                expires_at=expires_dt,
                created_at=created_dt,
                paid_at=created_dt if paid_by_voucher else None,
            ))

        from sqlalchemy.exc import IntegrityError
        try:
            db.commit()
            try:
                import app as _app_mod
                if hasattr(_app_mod, "invalidate_runtime_caches"):
                    _app_mod.invalidate_runtime_caches()
            except Exception:
                pass
        except IntegrityError:
            db.rollback()
            if cleaned_idem:
                existing_race = db.query(models.Order).filter(models.Order.idempotency_key == cleaned_idem).first()
                if existing_race:
                    if not idempotency_replay_matches(existing_race, idem_fingerprint):
                        raise IdempotencyConflictError()
                    existing_bcode = str(
                        getattr(existing_race, "batch_code", None)
                        or existing_race.get_extra("batch_code")
                        or (existing_race.order_id.rsplit("-", 1)[0] if "-" in str(existing_race.order_id) else existing_race.order_id)
                    ).strip().upper()
                    existing_batch = _query_batch_orders(db, existing_bcode) or [existing_race]
                    return _format_batch_response(existing_batch, existing_bcode, resolved_bank_name, resolved_acc_no, resolved_acc_name, vip_info=vip_info, reused=True, db=db)
            raise
        except Exception:
            db.rollback()
            raise

        if paid_by_voucher:
            try:
                from services.fulfillment import fulfill_cart_batch
                fulfill_cart_batch(
                    batch_code,
                    force=False,
                    resolve_uid_remote=True,
                )
            except Exception as exc_bf:
                print(f"[create_cart_batch_orders voucher fulfillment error] {batch_code}: {exc_bf}")
            db.expire_all()
            created_orders = _query_batch_orders(db, batch_code) or created_orders

        original_total_amount = sum(
            int(c.get("base_amount") or c.get("item_amount") or c["amount"] or 0)
            for c in calculated_items
        )
        batch_resp = _format_batch_response(
            created_orders,
            batch_code,
            resolved_bank_name,
            resolved_acc_no,
            resolved_acc_name,
            vip_info=vip_info,
            reused=False,
            db=db,
            client_ip=client_ip,
        )
        batch_resp["original_total_amount"] = original_total_amount
        batch_resp["vip_discount_pct"] = vip_pct
        if vres:
            batch_resp["voucher_code"] = vres["code"]
            batch_resp["voucher_discount"] = int(vres["discount_amount"])
            batch_resp["voucher_initial_amount"] = int(vres.get("initial_amount") or 0)
            batch_resp["voucher_remaining_after"] = int(vres.get("remaining_after", vres.get("remaining_amount", 0)))
            if paid_by_voucher:
                from services.fulfillment import compute_batch_aggregate_status
                batch_resp["paid_by_voucher"] = True
                batch_resp["status"] = compute_batch_aggregate_status(created_orders)
        return batch_resp
    finally:
        if own_session:
            db.close()



_CART_QUOTE_ITEM_FIELDS = frozenset((
    "service_type", "type", "package_id", "package_type", "service_id",
    "service_key", "platform", "hotlike_type", "quantity", "custom_packs", "is_gift",
    *(key for keys in _CART_TARGET_FIELDS.values() for key in keys),
))


@orders_bp.route("/api/cart/quote", methods=["POST"])
def quote_cart():
    """Price and availability preview only: never reserve vouchers, create orders, send alerts or query partners."""
    def reply(payload, status=200):
        res = jsonify(payload)
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, status

    if not request.is_json:
        return reply({"ok": False, "msg": "Yêu cầu không hợp lệ."}, 415)
    data = safe_json_dict(request)
    items = data.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 10:
        return reply({"ok": False, "msg": "Giỏ hàng phải có từ 1 đến 10 sản phẩm."}, 400)
    if not _consume_lookup_rate_limit("quote:" + get_client_ip()):
        return reply({"ok": False, "msg": "Bạn thao tác quá nhanh. Vui lòng thử lại."}, 429)
    zalo = ""
    if data.get("zalo"):
        zalo, err = validate_required_vn_zalo(data["zalo"])
        if err:
            return reply(build_zalo_error_payload(err), 400)
    db = models.SessionLocal()
    try:
        cfg = _load_cart_pricing_config()
        flags = _get_resolved_services_enabled(cfg)
        vip_info = models.get_vip_discount(db, phone=zalo) if zalo else {"discount_pct": 0}
        from services.partner_tiers import GROUPS, group_vip, enabled
        discounts = ({g: group_vip(vip_info, cfg, g, phone=zalo, db=db).get("discount_pct", 0)
                      for g in GROUPS} if zalo and enabled(cfg) else None)
        results = []
        stock = None
        stock_counts = {}
        for idx, raw in enumerate(items):
            try:
                if not isinstance(raw, dict):
                    raise ValueError("Dữ liệu sản phẩm không hợp lệ.")
                item = {k: v for k, v in raw.items() if k in _CART_QUOTE_ITEM_FIELDS}
                if not (item.get("service_type") or item.get("type")):
                    raise ValueError("Chưa xác định được loại dịch vụ.")
                calc = calculate_cart_item_server(cfg, item, vip_pct=vip_info.get("discount_pct", 0),
                                                  services_enabled=flags, group_discounts=discounts, quote_only=True)
                if calc.get("service_type") == "premium":
                    if stock is None:
                        from services.revenue_automation import get_public_stock_availability
                        stock = get_public_stock_availability()
                    key = (calc.get("package_type"), calc.get("package_id"))
                    stock_counts[key] = stock_counts.get(key, 0) + 1
                    _assert_premium_stock(*key, stock=stock, needed=stock_counts[key])
                from app import _sanitize_public_catalog_obj
                results.append({"index": idx, "eligible": True, "amount": int(calc["amount"]),
                                "quantity": int(calc.get("quantity") or 1),
                                "package_name": _sanitize_public_catalog_obj(calc.get("package_name") or "")})
            except (ValueError, CartUpstreamMaintenanceError) as exc:
                reason = str(exc)
                results.append({"index": idx, "eligible": False, "amount": None, "reason": reason, "error": reason,
                                "code": "INVALID_TARGET" if isinstance(exc, CartTargetError) else "UNAVAILABLE"})
        return reply({"ok": True, "items": results,
                      "total_amount": sum(r["amount"] for r in results) if all(r["eligible"] for r in results) else None})
    except Exception:
        current_app.logger.exception("Cart quote failed")
        return reply({"ok": False, "msg": "Chưa cập nhật được giá giỏ hàng. Vui lòng thử lại."}, 503)
    finally:
        db.close()


@orders_bp.route("/api/cart/checkout", methods=["POST"])
def cart_checkout():
    data = safe_json_dict(request)
    client_ip = get_client_ip()
    idem_key = _extract_idempotency_key(data)
    idem_fingerprint = idempotency_fingerprint(data) if idem_key else None
    raw_zalo_input = (
        data.get("zalo")
        if data.get("zalo") is not None
        else (data.get("phone") if data.get("phone") is not None else data.get("customer_zalo"))
    )
    zalo_for_guard = safe_str(raw_zalo_input, max_len=64)
    voucher_code = safe_str(
        data.get("voucher_code")
        or data.get("voucher")
        or data.get("coupon_code")
        or data.get("code"),
        max_len=64,
    ).upper()
    ref_code = models.normalize_affiliate_ref_code(
        data.get("ref_code") or data.get("ref") or request.args.get("ref") or request.args.get("ref_code")
    )
    items = data.get("items")

    if is_privacy_consent_explicitly_rejected(data):
        return jsonify(build_privacy_consent_error_payload()), 400

    if not check_order_rate_limit(client_ip):
        return jsonify({"ok": False, "success": False, "msg": "Bạn thao tác quá nhanh, vui lòng chờ giây lát!"}), 429

    turnstile_token = data.get("cf-turnstile-response") or data.get("turnstile_token")
    if not verify_turnstile(turnstile_token, client_ip):
        reason = "Xác thực bảo mật Turnstile thất bại."
        current_app.logger.warning(
            "[CartCheckout 400] reason=%s ip=%s items_len=%s voucher=%s",
            reason,
            client_ip,
            len(items) if isinstance(items, list) else -1,
            voucher_code or "-",
        )
        return jsonify({"ok": False, "success": False, "msg": reason, "error": reason}), 400

    is_blocked, block_reason = models.is_blacklisted(ip=client_ip, phone=zalo_for_guard)
    if is_blocked:
        return jsonify({"ok": False, "success": False, "msg": f"Truy cập bị từ chối: {block_reason}"}), 403

    fw_blocked, fw_reason = _check_firewall_guard(ip=client_ip, phone=zalo_for_guard)
    if fw_blocked:
        return _build_firewall_block_response(fw_reason)

    # Anti-Abuse Guard: block Affiliate self-referral in cart checkout
    try:
        from services.anti_abuse import check_affiliate_self_referral
        req_fp = safe_str(data.get("fingerprint") or request.headers.get("X-Client-Fingerprint"), max_len=120)
        if ref_code:
            self_ref, _self_reason = check_affiliate_self_referral(
                ref_code=ref_code,
                buyer_phone=zalo_for_guard,
                buyer_ip=client_ip,
                fingerprint=req_fp,
            )
            if self_ref:
                ref_code = ""
    except Exception:
        pass
    if isinstance(items, list):
        for raw_it in items:
            if not isinstance(raw_it, dict) or raw_it.get("is_gift"):
                continue
            raw_it_tgt = _extract_raw_order_target(raw_it)
            if raw_it_tgt:
                fw_it_blocked, fw_it_reason = _check_firewall_guard(
                    ip=client_ip,
                    phone=zalo_for_guard,
                    target=raw_it_tgt,
                )
                if fw_it_blocked:
                    return _build_firewall_block_response(fw_it_reason)

    zalo, zalo_err = validate_required_vn_zalo(raw_zalo_input)
    if zalo_err:
        return jsonify(build_zalo_error_payload(zalo_err)), 400

    if not isinstance(items, list) or not (1 <= len(items) <= 10):
        reason = "Giỏ hàng phải có từ 1 đến 10 sản phẩm."
        current_app.logger.warning(
            "[CartCheckout 400] reason=%s ip=%s items_type=%s items_len=%s voucher=%s",
            reason,
            client_ip,
            type(items).__name__,
            len(items) if isinstance(items, list) else -1,
            voucher_code or "-",
        )
        return jsonify({"ok": False, "success": False, "msg": reason, "error": reason}), 400

    try:
        batch_result = create_cart_batch_orders(
            None,
            items,
            customer_zalo=zalo,
            idempotency_key=idem_key,
            idem_fingerprint=idem_fingerprint,
            client_ip=client_ip,
            voucher_code=voucher_code,
            ref_code=ref_code,
            quoted_amounts=data.get("quoted_amounts"),
            quoted_total_amount=data.get("quoted_total_amount"),
        )
    except CartPriceChangedError as exc:
        return jsonify({"ok": False, "success": False, "code": "CART_PRICE_CHANGED", "msg": str(exc)}), 409
    except IdempotencyConflictError:
        return idempotency_conflict_response()
    except CartFirewallBlockedError as exc:
        return _build_firewall_block_response(str(exc))
    except CartUpstreamMaintenanceError as exc:
        reason = str(exc)
        return jsonify({
            "ok": False,
            "success": False,
            "is_maintenance": True,
            "code": "UPSTREAM_MAINTENANCE",
            "msg": reason,
            "error": reason,
        }), 503
    except CartItemValidationError as exc:
        reason = str(exc)
        current_app.logger.warning(
            "[CartCheckout 400] reason=%s item_index=%s ip=%s items_len=%s voucher=%s service_types=%s",
            reason,
            exc.item_index,
            client_ip,
            len(items),
            voucher_code or "-",
            [str(it.get("service_type") or "") for it in items if isinstance(it, dict)],
        )
        err_payload = {
            "ok": False,
            "success": False,
            "msg": reason,
            "error": reason,
            "invalid_item_index": exc.item_index,
            "invalid_item_number": exc.item_number,
            "invalid_items": exc.invalid_items,
        }
        if getattr(exc, "error_code", None):
            err_payload["code"] = exc.error_code
        return jsonify(err_payload), 400
    except ValueError as exc:
        reason = str(exc)
        current_app.logger.warning(
            "[CartCheckout 400] reason=%s ip=%s items_len=%s voucher=%s service_types=%s",
            reason,
            client_ip,
            len(items),
            voucher_code or "-",
            [str(it.get("service_type") or "") for it in items if isinstance(it, dict)],
        )
        return jsonify({"ok": False, "success": False, "msg": reason, "error": reason}), 400

    if not batch_result.get("reused"):
        try:
            bcode = str(batch_result.get("batch_code") or "").strip().upper()
            vip_pct_used = int(
                batch_result.get("vip_discount_pct")
                or ((batch_result.get("vip") or {}).get("discount_pct") if isinstance(batch_result.get("vip"), dict) else 0)
                or 0
            )
            admin_msg = build_admin_cart_alert_message(
                bcode,
                batch_result.get("orders") or [],
                final_amount=int(batch_result.get("total_amount") or batch_result.get("amount") or 0),
                original_amount=int(batch_result.get("original_total_amount") or 0),
                zalo=zalo,
                client_ip=client_ip,
                vip_pct=vip_pct_used,
                voucher_code=str(batch_result.get("voucher_code") or ""),
                voucher_discount=int(batch_result.get("voucher_discount") or 0),
                paid_by_voucher=bool(batch_result.get("paid_by_voucher")),
            )
            _send_admin_cart_telegram_alert(admin_msg, bcode)
        except Exception:
            pass

    res = jsonify(batch_result)
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res, 200


@orders_bp.route("/api/cart/status/<batch_code>", methods=["GET"])
def get_cart_batch_status(batch_code):
    req_deadline = time.monotonic() + 12.5
    bcode = str(batch_code or "").strip().upper()
    if not bcode:
        return jsonify({"ok": False, "success": False, "msg": "Thiếu mã giỏ hàng."}), 400

    client_ip = get_client_ip()
    if not check_payment_polling_rate_limit(client_ip):
        return jsonify({
            "ok": False,
            "success": False,
            "code": "RATE_LIMITED",
            "msg": "Bạn kiểm tra trạng thái quá nhanh. Vui lòng đợi ít giây!",
        }), 429
    order_status_caller_identity()
    db = models.SessionLocal()
    try:
        batch_orders = _query_batch_orders(db, bcode)
        if not batch_orders or not any(order_status_caller_is_owner(o) for o in batch_orders):
            return jsonify({"ok": False, "success": False, "msg": "Không tìm thấy mã giỏ hàng."}), 404

        now_dt = now_gmt7()
        first = batch_orders[0]
        exp_dt = first.expires_at or (first.created_at + timedelta(minutes=15) if first.created_at else now_dt + timedelta(minutes=15))
        exp_ms = models.to_unix_ms(exp_dt, assume_vn_if_naive=True)
        server_ms = int(time.time() * 1000)

        has_pending = any(
            str(o.status or "").strip().upper() in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID")
            for o in batch_orders
        )
        if has_pending and exp_ms and server_ms >= exp_ms:
            expired_any = False
            for o in batch_orders:
                if str(o.status or "").strip().upper() in ("PENDING", "WAITING_PAYMENT"):
                    if _atomic_expire_pending_order(db, o.order_id, allowed_statuses=("PENDING", "WAITING_PAYMENT")):
                        models.release_refund_voucher_for_order(db, o.order_id)
                        expired_any = True
            if expired_any:
                models.release_refund_voucher_for_order(db, bcode)
                db.commit()
                db.expire_all()
                batch_orders = _query_batch_orders(db, bcode)
                has_pending = any(
                    str(o.status or "").strip().upper() in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID")
                    for o in batch_orders
                )

        bank_scanned = False
        if has_pending:
            global _last_payment_check_sync_ts
            if _payment_check_sync_lock.acquire(blocking=False):
                try:
                    now_ts = time.monotonic()
                    if (
                        now_ts - _last_payment_check_sync_ts >= _BANK_SYNC_MIN_INTERVAL
                        and models.try_acquire_global_bank_scan_slot(
                            cooldown_seconds=_BANK_SYNC_MIN_INTERVAL,
                            force=False,
                        )
                    ):
                        _last_payment_check_sync_ts = now_ts
                        db.close()
                        models.SessionLocal.remove()
                        try:
                            try:
                                fetch_and_sync_zalopay_bank(force=False, deadline_ts=req_deadline)
                            except TypeError:
                                fetch_and_sync_zalopay_bank(force=False)
                            bank_scanned = True
                        except Exception as ex_sync:
                            print(f"[get_cart_batch_status sync error] {ex_sync}")
                        finally:
                            models.SessionLocal.remove()
                            db = models.SessionLocal()
                        batch_orders = _query_batch_orders(db, bcode)
                        if not batch_orders:
                            return jsonify({"ok": False, "success": False, "msg": "Không tìm thấy mã giỏ hàng."}), 404
                finally:
                    _payment_check_sync_lock.release()

        if bank_scanned and any(str(o.status or "").strip().upper() in ("PENDING", "WAITING_PAYMENT") for o in batch_orders) and exp_ms and int(time.time() * 1000) >= exp_ms:
            expired_any2 = False
            for o in batch_orders:
                if str(o.status or "").strip().upper() in ("PENDING", "WAITING_PAYMENT"):
                    if _atomic_expire_pending_order(db, o.order_id, allowed_statuses=("PENDING", "WAITING_PAYMENT")):
                        models.release_refund_voucher_for_order(db, o.order_id)
                        expired_any2 = True
            if expired_any2:
                models.release_refund_voucher_for_order(db, bcode)
                db.commit()
                db.expire_all()
                batch_orders = _query_batch_orders(db, bcode)

        # NEVER call partner APIs while orders are PENDING/WAITING_PAYMENT.
        # Only run Auto-Rescue when at least one PAID/PROCESSING child actually needs dispatch;
        # throttle any live partner progress sync for PROCESSING orders to max once per 60s.
        from services.fulfillment import (
            compute_batch_aggregate_status,
            order_needs_rescue,
            rescue_stuck_batch_if_needed,
        )
        paid_or_proc = [
            o for o in batch_orders
            if str(o.status or "").strip().upper() in ("PAID", "PROCESSING")
        ]
        if paid_or_proc:
            needs_any_rescue = any(order_needs_rescue(o, db=db) for o in paid_or_proc)
            if needs_any_rescue and (req_deadline - time.monotonic()) >= 1.5:
                try:
                    if rescue_stuck_batch_if_needed(db, bcode, resolve_uid_remote=False):
                        batch_orders = _query_batch_orders(db, bcode) or batch_orders
                except Exception as ex_bs:
                    db.rollback()
                    print(f"[get_cart_batch_status auto-rescue warning] {bcode}: {ex_bs}")
            else:
                processing_with_partner = [
                    o for o in paid_or_proc
                    if str(o.status or "").strip().upper() == "PROCESSING"
                    and getattr(o, "partner_order_id", None)
                    and str(o.service_type or "").strip().lower() in ("hotlike", "chungsuc")
                ]
                if processing_with_partner and _should_sync_partner_progress(f"CART_PROG:{bcode}", _PARTNER_PROGRESS_SYNC_COOLDOWN):
                    try:
                        from services.partners import sync_autonhanh_order_live
                        for po in processing_with_partner[:3]:
                            sync_autonhanh_order_live(po.order_id)
                        batch_orders = _query_batch_orders(db, bcode) or batch_orders
                    except Exception:
                        db.rollback()

        agg_status = compute_batch_aggregate_status(batch_orders)
        is_paid = models.batch_payment_confirmed(batch_orders)

        final_srv_ms = int(time.time() * 1000)
        child_list = []
        for o in batch_orders:
            item_d = enrich_order_with_signed_links(o, client_ip, db=db)
            item_d["batch_code"] = bcode
            item_d["expires_at_ms"] = exp_ms
            item_d["server_time_ms"] = final_srv_ms
            if not order_status_caller_is_owner(o):
                item_d = _mask_order_status_for_non_owner(item_d, o)
            _attach_order_tracking_extras(item_d, o, allow_review_and_ticket=True)
            child_list.append(item_d)

        total_amount = sum(int(o.amount or 0) for o in batch_orders)
        first = batch_orders[0]
        any_child_cust_upd = any(bool(it.get("needs_customer_update")) for it in child_list)
        agg_st_up = str(agg_status or "").strip().upper()
        batch_dispatching = bool(
            agg_st_up in ("DISPATCHING", "COORDINATING", "PAID_PENDING", "MANUAL_REVIEW")
            and not any_child_cust_upd
        )
        is_batch_completed = agg_st_up in ("COMPLETED", "DONE", "SUCCESS")
        first_completed_oid = next(
            (
                it.get("order_id")
                for it in child_list
                if isinstance(it, dict)
                and str(it.get("status") or "").upper() in ("COMPLETED", "DONE", "SUCCESS")
                and it.get("order_id")
            ),
            None,
        )
        status_payload = {
            "ok": True,
            "success": True,
            "batch_code": bcode,
            "order_code": bcode,
            "content": bcode,
            "status": agg_status,
            "is_system_dispatching": batch_dispatching,
            "is_terminal_negative": agg_st_up in ("CANCELLED", "CANCELED", "REFUNDED", "EXPIRED", "FAILED"),
            "display_status": "DISPATCHING" if batch_dispatching else agg_status,
            "status_text": models.PUBLIC_DISPATCHING_STATUS_TEXT if batch_dispatching else ("Thất bại" if agg_st_up == "FAILED" else None),
            "note": models.PUBLIC_DISPATCHING_NOTE if batch_dispatching else None,
            "is_paid": is_paid,
            "total_amount": total_amount,
            "amount": total_amount,
            "amount_formatted": format_currency_vnd(total_amount),
            "qr_url": first.qr_url,
            "orders": child_list,
            "items": child_list,
            "expires_at": exp_ms,
            "expires_at_ms": exp_ms,
            "server_time": final_srv_ms,
            "server_time_ms": final_srv_ms,
            "can_review": bool(is_batch_completed),
        }
        if is_batch_completed:
            status_payload["review_url"] = f"/danh-gia?order={first_completed_oid or bcode}"
            status_payload["support_ticket_prefill"] = {"order_code": bcode}
        if len(child_list) == 1 and child_list[0].get("start_count") is not None:
            status_payload["start_count"] = child_list[0]["start_count"]
        res = jsonify(status_payload)
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# ========================================================
# 2. ANONYMOUS GIFT LINKS (/gift/<gift_token> & /api/gift/*)
# ========================================================
def _is_gift_link_valid_and_not_orphan(gift_token: str) -> bool:
    """Kiểm tra GiftLink tồn tại VÀ đơn hàng gốc (`order_code`) vẫn còn tồn tại (chống orphan link)."""
    tok = str(gift_token or "").strip()
    if not tok:
        return False
    deleted_ids = set()
    try:
        import app as _app_mod
        if hasattr(_app_mod, "get_deleted_order_ids"):
            deleted_ids = _app_mod.get_deleted_order_ids() or set()
    except Exception:
        deleted_ids = set()

    db = models.SessionLocal()
    try:
        gift = db.query(models.GiftLink).filter(models.GiftLink.gift_token == tok).first()
        if not gift:
            return False
        ocode = str(getattr(gift, "order_code", "") or "").strip()
        if ocode:
            if ocode.upper() in deleted_ids:
                return False
            parent = db.query(models.Order.order_id).filter(models.Order.order_id == ocode).first()
            if parent is None:
                return False
        return True
    except Exception:
        db.rollback()
        return False
    finally:
        db.close()


@orders_bp.route("/gift/<gift_token>", methods=["GET"])
def gift_claim_page(gift_token):
    if not _is_gift_link_valid_and_not_orphan(gift_token):
        resp = make_response(render_template("gift.html", gift_token=gift_token, gift_not_found=True), 404)
        resp.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
        return resp
    resp = make_response(render_template("gift.html", gift_token=gift_token))
    resp.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
    return resp


@orders_bp.route("/api/gift/<gift_token>", methods=["GET"])
def api_get_gift_info(gift_token):
    if not _is_gift_link_valid_and_not_orphan(gift_token):
        resp_404 = make_response(jsonify({"ok": False, "success": False, "msg": "Không tìm thấy link quà tặng hoặc đơn hàng đã bị xóa."}), 404)
        resp_404.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
        return resp_404
    info = models.get_public_gift_info(None, gift_token)
    if not info:
        return jsonify({"ok": False, "success": False, "msg": "Không tìm thấy link quà tặng."}), 404

    safe_info = {k: v for k, v in info.items() if k not in ("amount", "order_code", "zalo", "zalo_masked", "phone", "zalo_phone")}
    safe_info["service_type"] = safe_info.get("service_code")
    mod_link = str(safe_info.get("module_link") or "").strip()
    if mod_link:
        host_base = request.host_url.rstrip("/")
        full_mod = mod_link if mod_link.startswith(("http://", "https://")) else f"{host_base}{mod_link if mod_link.startswith('/') else '/' + mod_link}"
        safe_info.setdefault("shadowrocket_install_url", f"shadowrocket://install?module={urllib.parse.quote(full_mod)}")
        safe_info.setdefault("shadowrocket_add_url", f"shadowrocket://add/module?url={urllib.parse.quote(full_mod)}")

    if str(safe_info.get("claim_status") or "").upper() == "CLAIMED" and (
        mod_link or safe_info.get("show_locket_vip_config") or safe_info.get("has_dns_assets")
    ):
        vid_sr = (
            safe_info.get("video_shadowrocket_url")
            or safe_info.get("video_guide_shadowrocket_url")
            or f"/api/video/guide?type=shadowrocket&gift_token={gift_token}"
        )
        vid_mod = (
            safe_info.get("video_module_url")
            or safe_info.get("video_guide_module_url")
            or f"/api/video/guide?type=module&gift_token={gift_token}"
        )
        safe_info["video_shadowrocket_url"] = vid_sr
        safe_info["video_module_url"] = vid_mod
        safe_info["video_guide_shadowrocket_url"] = vid_sr
        safe_info["video_guide_module_url"] = vid_mod
        safe_info["show_locket_vip_config"] = True
        safe_info["has_dns_assets"] = True

    resp = make_response(jsonify({
        "ok": True,
        "success": True,
        **safe_info,
        "gift": dict(safe_info),
    }), 200)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp


def premium_order_target_error(order, target):
    """The checkout rule for the account of a Premium order, for targets that arrive after checkout."""
    services = (config_manager.load_config() or {}).get("premium_services") or {}
    platform = str(order.get_extra("platform") or "").strip().lower() if order is not None else ""
    return validate_premium_target(target, platform, services.get(platform))


def _premium_gift_target_error(gift_token, target):
    db = models.SessionLocal()
    try:
        order = (
            db.query(models.Order)
            .join(models.GiftLink, models.GiftLink.order_code == models.Order.order_id)
            .filter(models.GiftLink.gift_token == str(gift_token).strip())
            .first()
        )
        return premium_order_target_error(order, target)
    finally:
        db.close()


@orders_bp.route("/api/gift/<gift_token>/claim", methods=["POST"])
def api_claim_gift(gift_token):
    try:
        data = safe_json_dict(request)
        raw_target = safe_str(
            data.get("target")
            or data.get("uid")
            or data.get("username")
            or data.get("link")
            or data.get("code"),
            max_len=500,
        )
        if not raw_target:
            return jsonify({"ok": False, "success": False, "msg": "Vui lòng nhập tài khoản / UID / link nhận quà."}), 400

        client_ip = get_client_ip()
        bl_blocked, bl_reason = models.is_blacklisted(ip=client_ip)
        if bl_blocked:
            return _build_firewall_block_response(bl_reason)
        fw_raw_blocked, fw_raw_reason = _check_firewall_guard(ip=client_ip, target=raw_target)
        if fw_raw_blocked:
            return _build_firewall_block_response(fw_raw_reason)

        if not _is_gift_link_valid_and_not_orphan(gift_token):
            return jsonify({"ok": False, "success": False, "msg": "Link quà tặng không tồn tại hoặc đơn hàng đã bị xóa."}), 404
        public_info = models.get_public_gift_info(None, gift_token)
        if not public_info:
            return jsonify({"ok": False, "success": False, "msg": "Link quà tặng không tồn tại."}), 404

        # Gift 3D Gate: enforce unlock_at time-lock (423) and riddle verification (403)
        db_gate = models.SessionLocal()
        try:
            gift_row = db_gate.query(models.GiftLink).filter(models.GiftLink.gift_token == str(gift_token).strip()).first()
            if gift_row is not None:
                now_vn = now_gmt7()
                unlock_dt = models._parse_dt_vn(getattr(gift_row, "unlock_at", None)) if hasattr(models, "_parse_dt_vn") else None
                if unlock_dt is not None and unlock_dt > now_vn:
                    seconds_remaining = max(1, int((unlock_dt - now_vn).total_seconds()))
                    return jsonify({
                        "ok": False,
                        "success": False,
                        "code": "LOCKED_BY_TIME",
                        "is_locked_by_time": True,
                        "unlock_at": format_datetime_vn(unlock_dt),
                        "unlock_at_iso": models._dt_to_iso(unlock_dt) if hasattr(models, "_dt_to_iso") else unlock_dt.isoformat(),
                        "seconds_remaining": seconds_remaining,
                        "msg": "Món quà đang được khóa hẹn giờ mở. Vui lòng chờ đến giờ mở khóa!",
                    }), 423

                expected_riddle_hash = str(getattr(gift_row, "riddle_answer_hash", "") or "").strip()
                if expected_riddle_hash:
                    provided_proof = safe_str(data.get("unlock_proof"), max_len=256)
                    raw_riddle_ans = (
                        data.get("riddle_answer")
                        if data.get("riddle_answer") is not None
                        else data.get("answer")
                    )
                    proof_ok = False
                    if provided_proof:
                        try:
                            from routes.pay_for_me import verify_riddle_unlock_proof
                            proof_ok = bool(verify_riddle_unlock_proof(str(gift_token).strip(), expected_riddle_hash, provided_proof))
                        except Exception:
                            proof_ok = False
                    answer_ok = False
                    if not proof_ok and raw_riddle_ans is not None and str(raw_riddle_ans).strip():
                        answer_ok = bool(models.verify_gift_riddle_answer(str(raw_riddle_ans), expected_riddle_hash))
                    if not (proof_ok or answer_ok):
                        return jsonify({
                            "ok": False,
                            "success": False,
                            "code": "RIDDLE_REQUIRED",
                            "has_riddle": True,
                            "riddle_question": str(getattr(gift_row, "riddle_question", "") or "").strip(),
                            "msg": "Vui lòng giải đúng câu đố bảo mật trước khi nhận món quà này!",
                        }), 403
        finally:
            db_gate.close()

        svc_type = str(public_info.get("service_code") or "").strip().lower()
        if svc_type == "hotlike":
            clean_target = re.sub(r"\s+", "", raw_target)
            if not re.fullmatch(r"[0-9]{5,25}", clean_target):
                return jsonify({"ok": False, "success": False, "msg": "UID Liên Quân phải gồm 5–25 chữ số."}), 400
        elif svc_type == "locket":
            clean_target = clean_locket_username(raw_target)
        elif svc_type == "chungsuc":
            clean_target = extract_invite_code(raw_target)
        elif svc_type == "mxh":
            clean_target = clean_mxh_link(raw_target)
        else:
            clean_target = raw_target
            target_error = _premium_gift_target_error(gift_token, clean_target) if svc_type == "premium" else None
            if target_error:
                return jsonify({"ok": False, "success": False, "msg": target_error}), 400

        if not clean_target:
            return jsonify({"ok": False, "success": False, "msg": "Thông tin tài khoản nhận quà không hợp lệ."}), 400

        fw_clean_blocked, fw_clean_reason = _check_firewall_guard(ip=client_ip, target=clean_target)
        if fw_clean_blocked:
            return _build_firewall_block_response(fw_clean_reason)

        if svc_type == "mxh":
            lower_target = clean_target.lower()
            if _has_dangerous_url_scheme(raw_target) or _has_dangerous_url_scheme(clean_target):
                return jsonify({
                    "ok": False,
                    "success": False,
                    "msg": "Đường dẫn MXH không hợp lệ (chỉ chấp nhận http:// hoặc https://)."
                }), 400
            if not is_safe_mxh_target(raw_target, clean_target) or len(clean_target) < 4:
                return jsonify({
                    "ok": False,
                    "success": False,
                    "msg": "Link hoặc tài khoản MXH không hợp lệ. Vui lòng nhập URL (http://, https://) hoặc domain/handle từ 4 ký tự trở lên và không chứa khoảng trắng."
                }), 400
            if "://" in lower_target:
                if not (lower_target.startswith("http://") or lower_target.startswith("https://")):
                    return jsonify({
                        "ok": False,
                        "success": False,
                        "msg": "Đường dẫn MXH không hợp lệ. URL phải bắt đầu bằng http:// hoặc https://."
                    }), 400
                url_rest = lower_target.split("://", 1)[1].strip("/")
                if not url_rest or "." not in url_rest.split("/", 1)[0]:
                    return jsonify({
                        "ok": False,
                        "success": False,
                        "msg": "Đường dẫn MXH không hợp lệ. Vui lòng nhập đầy đủ URL (ví dụ: https://...)."
                    }), 400

        db = models.SessionLocal()
        try:
            claim_res = models.claim_gift_record(db, gift_token, clean_target)
            if not claim_res.get("ok"):
                err_msg = str(claim_res.get("error") or "Không thể nhận quà.")
                lower_err = err_msg.lower()
                if "đã được nhận" in lower_err or "claimed" in lower_err:
                    return jsonify({"ok": False, "success": False, "msg": err_msg}), 409
                if "không tồn tại" in lower_err:
                    return jsonify({"ok": False, "success": False, "msg": err_msg}), 404
                return jsonify({"ok": False, "success": False, "msg": err_msg}), 400

            order_code = claim_res.get("order_code")
            service_code = str(claim_res.get("service_code") or svc_type).strip().lower()
            order = db.query(models.Order).filter_by(order_id=order_code).first() if order_code else None

            resp_extra = {}
            if order:
                order_status_final = "PROCESSING"
                if service_code == "locket":
                    clean_u = clean_locket_username(clean_target) or "VIP"
                    order.username = clean_target
                    order.target = clean_target
                    for pending_attr in ("code", "uid", "link"):
                        if str(getattr(order, pending_attr, "") or "").strip().upper() == "GIFT_PENDING":
                            setattr(order, pending_attr, None)
                    package_type = str(order.package_type or order.package_id or "").strip().lower()
                    pkg_label = f"{order.package_name or ''} {public_info.get('package_name') or ''}".lower()
                    has_dns_assets = (
                        package_type != "no_dns"
                        and "không giữ gold" not in pkg_label
                        and "khong giu gold" not in pkg_label
                        and (
                            package_type == "with_dns"
                            or "with_dns" in pkg_label
                            or "giữ gold" in pkg_label
                            or "giu gold" in pkg_label
                            or "vĩnh viễn" in pkg_label
                            or "vinh vien" in pkg_label
                            or "dns" in pkg_label
                        )
                    )
                    dns_link = f"/download-config?u={clean_u}&gift_token={gift_token}" if has_dns_assets else None
                    module_link = f"/api/download/sgmodule?gift_token={gift_token}" if has_dns_assets else None
                    order.dns_link = dns_link
                    order.module_link = module_link
                    order.status = "COMPLETED"
                    order.partner_status = "SUCCESS"
                    order.completed_at = now_gmt7()
                    db.commit()
                    order_status_final = "COMPLETED"
                    resp_extra["username"] = clean_target
                    resp_extra["has_dns_assets"] = has_dns_assets
                    resp_extra["show_locket_vip_config"] = has_dns_assets
                    if has_dns_assets:
                        if not order.token:
                            order.token = secrets.token_hex(16)
                            db.commit()
                        try:
                            v_token = generate_hmac_video_token(order.order_id)
                        except Exception:
                            v_token = str(order.token or "").strip()
                        host_base = request.host_url.rstrip("/")
                        full_mod = f"{host_base}{module_link}"
                        token_suffix = f"&token={v_token}" if v_token else ""
                        vid_sr = f"/api/video/guide?type=shadowrocket&gift_token={gift_token}{token_suffix}"
                        vid_mod = f"/api/video/guide?type=module&gift_token={gift_token}{token_suffix}"
                        resp_extra.update({
                            "dns_link": dns_link,
                            "dns_url": dns_link,
                            "module_link": module_link,
                            "shadowrocket_install_url": f"shadowrocket://install?module={urllib.parse.quote(full_mod)}",
                            "shadowrocket_add_url": f"shadowrocket://add/module?url={urllib.parse.quote(full_mod)}",
                            "video_shadowrocket_url": vid_sr,
                            "video_module_url": vid_mod,
                            "video_guide_shadowrocket_url": vid_sr,
                            "video_guide_module_url": vid_mod,
                        })
                elif service_code in ("chungsuc", "hotlike"):
                    from services.partners import autonhanh_process_order
                    if service_code == "chungsuc":
                        order.code = clean_target
                        order.raw_code = raw_target
                    else:
                        order.uid = clean_target
                        order.code = clean_target
                    order.target = clean_target
                    order.status = "PROCESSING"
                    order.partner_status = "PROCESSING"
                    order_snapshot = order.to_dict()
                    db.commit()
                    ok_p, _ = autonhanh_process_order(order_snapshot)
                    db.expire_all()
                    order = db.query(models.Order).filter_by(order_id=order_code).first()
                    if ok_p and order and order.status not in ("PROCESSING", "COMPLETED"):
                        order.status = "PROCESSING"
                        order.partner_status = "PROCESSING"
                        db.commit()
                    order_status_final = order.status if order else "PROCESSING"
                elif service_code == "mxh":
                    from services.partners import tangtim_process_order
                    order.link = clean_target
                    order.target = clean_target
                    order.status = "PROCESSING"
                    order.partner_status = "PROCESSING"
                    order_snapshot = order.to_dict()
                    db.commit()
                    ok_p, _ = tangtim_process_order(order_snapshot)
                    db.expire_all()
                    order = db.query(models.Order).filter_by(order_id=order_code).first()
                    if ok_p and order and order.status not in ("PROCESSING", "COMPLETED"):
                        order.status = "PROCESSING"
                        order.partner_status = "PROCESSING"
                        db.commit()
                    order_status_final = order.status if order else "PROCESSING"
                else:
                    order.target = clean_target
                    order.status = "PROCESSING"
                    order.partner_status = "PROCESSING"
                    db.commit()
                    try:
                        from services.telegram_admin_cards import button, code, esc, send_notice
                        send_notice("🎁", "Quà tặng đã có người nhận", [
                            f"Đơn {code(order.order_id)}: {esc(order.package_name or service_code)}",
                            f"🎯 Tài khoản nhận: {code(clean_target)}"], "Hệ thống tiếp tục xử lý đơn.",
                            [button("📋 Mở đơn", f"o:v:{order.order_id}")])
                    except Exception:
                        pass
                    order_status_final = order.status
                resp_extra["status"] = order_status_final

            return jsonify({
                "ok": True,
                "success": True,
                "claim_status": "CLAIMED",
                "service_code": service_code,
                "service_type": service_code,
                "target": clean_target,
                "msg": "Nhận quà thành công! Hệ thống đang kích hoạt dịch vụ cho bạn.",
                **resp_extra,
            }), 200
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        current_app.logger.exception("api_claim_gift failed for token %s: %s", gift_token, exc)
        return jsonify({
            "ok": False,
            "success": False,
            "msg": "Có lỗi xảy ra trong quá trình nhận quà. Vui lòng thử lại sau."
        }), 500


# ========================================================
# 3. SYSTEM STATUS PAGE & API (/status & /api/system/status)
# ========================================================
_STATUS_CACHE = {"ts": 0.0, "data": None}
_STATUS_CACHE_TTL = 45.0


def _to_vn_dt(dt):
    if not dt:
        return None
    if isinstance(dt, str):
        from datetime import datetime
        try:
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except Exception:
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=models.VN_TZ)
    return dt.astimezone(models.VN_TZ)


def _load_status_catalog_snapshot(cfg: dict | None = None) -> tuple[dict, list[dict], dict[str, bool], int]:
    """Load live config + catalog_registry services & free tools count safely (0 outbound HTTP)."""
    resolved_cfg = cfg if isinstance(cfg, dict) else _load_live_checkout_config()
    services_catalog: list[dict] = []
    free_tools_count = 17
    try:
        from services.catalog_registry import get_free_tools_count, get_services_catalog
        services_catalog = get_services_catalog(resolved_cfg) or []
        free_tools_count = int(get_free_tools_count() or 0)
    except Exception:
        services_catalog = []
    services_enabled = {
        str(item.get("key") or ""): bool(item.get("enabled", True))
        for item in services_catalog
        if isinstance(item, dict) and item.get("key")
    }
    if not services_enabled:
        services_enabled = _get_resolved_services_enabled(resolved_cfg)
    for k in ("chungsuc", "hotlike", "locket", "mxh", "premium", "top"):
        services_enabled.setdefault(k, True)
    return resolved_cfg, services_catalog, services_enabled, free_tools_count


def _apply_service_config_rows(svc_configs: dict, services_enabled: dict, services_catalog: list) -> None:
    """Apply ServiceConfig active flags onto services_enabled and services_catalog."""
    for sk_cfg, sc_row in svc_configs.items():
        if sk_cfg in services_enabled:
            services_enabled[sk_cfg] = bool(sc_row.is_active)
    for item in services_catalog:
        if isinstance(item, dict) and item.get("key") in services_enabled:
            item["enabled"] = bool(services_enabled[item["key"]])


# Thời gian xử lý tiêu chuẩn hiển thị khi chưa có đơn hoàn tất trong 7 ngày gần nhất.
_STATUS_STANDARD_ETA = {
    "hotlike": "5–30 phút",
    "chungsuc": "30–120 phút",
    "locket": "1–5 phút",
    "mxh": "5–60 phút",
    "autobank": "1–3 phút",
    "premium": "5–30 phút",
}


def build_system_status_payload(conn=None) -> dict:
    """Thống kê trạng thái các nhóm dịch vụ trong 1 giờ gần nhất đồng bộ với catalog_registry."""
    cfg, services_catalog, services_enabled, free_tools_count = _load_status_catalog_snapshot()
    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    thueapi_cfg = pay_cfg.get("thueapibank") if isinstance(pay_cfg.get("thueapibank"), dict) else {}

    now_vn = now_gmt7()
    one_hour_ago = now_vn - timedelta(hours=1)

    own_session = conn is None
    db = models.SessionLocal() if own_session else conn
    svc_configs = {}
    recent_orders = []
    long_window_rows = []
    week_cutoff = now_vn - timedelta(days=7)
    try:
        for sc in db.query(models.ServiceConfig).all():
            svc_configs[str(sc.service_key or "").strip().lower()] = sc
        from sqlalchemy import or_
        cutoff_query = now_vn - timedelta(hours=2)
        recent_orders = db.query(models.Order).filter(
            or_(
                models.Order.created_at >= cutoff_query,
                models.Order.completed_at >= one_hour_ago,
                models.Order.paid_at >= one_hour_ago,
                models.Order.updated_at >= one_hour_ago,
            )
        ).all()
        # Wider window (24h / 7 ngày) for the public "average processing time" metric so low-traffic
        # services still show a real number instead of an empty 1h value.
        try:
            long_window_rows = db.query(
                models.Order.service_type,
                models.Order.created_at,
                models.Order.paid_at,
                models.Order.completed_at,
                models.Order.status,
                models.Order.extra_data,
            ).filter(
                or_(
                    models.Order.completed_at >= week_cutoff,
                    models.Order.paid_at >= week_cutoff,
                    models.Order.updated_at >= week_cutoff,
                )
            ).order_by(models.Order.created_at.desc()).limit(5000).all()
        except Exception:
            long_window_rows = []
            try:
                db.rollback()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        if own_session:
            db.close()

    _apply_service_config_rows(svc_configs, services_enabled, services_catalog)

    from services.status_metrics import dispatch_samples, duration_samples, duration_median

    def _window_samples(svc_key: str, hours: int):
        cutoff = now_vn - timedelta(hours=hours)
        return duration_samples(
            recent_orders if hours == 1 else long_window_rows,
            cutoff=cutoff, now=now_vn, service_key=svc_key, normalize_datetime=_to_vn_dt,
        )

    def _dispatch_display_fields(svc_key):
        fields = {"dispatch_seconds": None, "dispatch_window_label": None, "dispatch_sample_count": 0}
        if svc_key == "autobank":
            return fields
        for hours, label in ((1, "1 giờ qua"), (24, "24 giờ qua"), (168, "7 ngày qua")):
            samples = dispatch_samples(
                recent_orders if hours == 1 else long_window_rows,
                cutoff=now_vn - timedelta(hours=hours), now=now_vn,
                service_key=svc_key, normalize_datetime=_to_vn_dt,
            )
            if samples:
                fields.update(dispatch_seconds=duration_median(samples), dispatch_window_label=label,
                              dispatch_sample_count=len(samples))
                break
        return fields

    def _avg_display_fields(svc_key: str, avg_1h):
        # Legacy JSON keys avg_seconds* are retained for existing clients; metric_method
        # explicitly identifies the statistic. Do not average service medians.
        fields = {"standard_eta_label": _STATUS_STANDARD_ETA.get(svc_key, "1–5 phút"), "metric_method": "median",
                  "completion_metric": "create_to_paid" if svc_key == "autobank" else "paid_to_completed",
                  **_dispatch_display_fields(svc_key)}
        if avg_1h is not None:
            fields.update({"avg_seconds": avg_1h, "avg_window": "1h", "avg_window_label": "1 giờ qua", "sample_count": len(_window_samples(svc_key, 1))})
            return fields
        for hours, win, win_label in ((24, "24h", "24 giờ qua"), (168, "7d", "7 ngày qua")):
            values = _window_samples(svc_key, hours)
            val = duration_median(values)
            if val is not None:
                fields.update({"avg_seconds": val, "avg_window": win, "avg_window_label": win_label, "sample_count": len(values)})
                return fields
        fields.update({"avg_seconds": None, "avg_window": "standard", "avg_window_label": "tiêu chuẩn", "sample_count": 0})
        return fields

    hl_fire_maint = False
    hl_moment_maint = False
    cs_upstream_maint = False
    try:
        hl_upstream = get_autonanh_service_status("FOLLOWHOT", force_refresh=False)
        if isinstance(hl_upstream, dict):
            if "fire_maintenance" in hl_upstream or "moment_maintenance" in hl_upstream:
                hl_fire_maint = bool(hl_upstream.get("fire_maintenance"))
                hl_moment_maint = bool(hl_upstream.get("moment_maintenance"))
            elif hl_upstream.get("is_maintenance") is True:
                hl_fire_maint = True
                hl_moment_maint = True
            if hl_upstream.get("chung_suc_maintenance") is True:
                cs_upstream_maint = True
    except Exception:
        pass

    try:
        hl_state_fn = getattr(models, "get_hotlike_maintenance_state", None)
        hl_model_state = hl_state_fn() if callable(hl_state_fn) else None
        if isinstance(hl_model_state, dict):
            if "fire_maintenance" in hl_model_state or "moment_maintenance" in hl_model_state:
                hl_fire_maint = hl_fire_maint or bool(hl_model_state.get("fire_maintenance"))
                hl_moment_maint = hl_moment_maint or bool(hl_model_state.get("moment_maintenance"))
            elif hl_model_state.get("is_maintenance") is True:
                hl_fire_maint = True
                hl_moment_maint = True
            if hl_model_state.get("chung_suc_maintenance") is True:
                cs_upstream_maint = True
    except Exception:
        pass

    autonhanh_hotlike_maint = hl_fire_maint and hl_moment_maint
    hotlike_partial_maint = (hl_fire_maint or hl_moment_maint) and not autonhanh_hotlike_maint

    autobank_degraded = False
    try:
        from services import bank as bank_service
        if getattr(bank_service, "_rate_limit_until", 0) > time.time():
            autobank_degraded = True
    except Exception:
        pass

    def _compute_service_stats(svc_key: str):
        total = 0
        failed = 0
        for o in recent_orders:
            if str(o.service_type or "").strip().lower() != svc_key:
                continue
            created_dt = _to_vn_dt(o.created_at)
            paid_dt = _to_vn_dt(o.paid_at)
            comp_dt = _to_vn_dt(o.completed_at)
            in_window = any(dt is not None and one_hour_ago <= dt <= now_vn for dt in (created_dt, paid_dt, comp_dt))
            if not in_window:
                continue
            st = str(o.status or "").strip().upper()
            if st in ("PAID", "PROCESSING", "COMPLETED", "DONE", "FAILED", "CANCELLED"):
                total += 1
            if st in ("FAILED", "CANCELLED"):
                failed += 1
        avg_sec = duration_median(_window_samples(svc_key, 1))
        err_rate = (failed / total) if total > 0 else 0.0
        return total, failed, err_rate, avg_sec

    chungsuc_enabled = bool(services_enabled.get("chungsuc", True))
    groups = []
    if chungsuc_enabled:
        groups.append(("CHUNGSUC", "chungsuc", "Chung Sức"))
    groups.extend([
        ("HOTLIKE", "hotlike", "Hotlike"),
        ("LOCKET", "locket", "Locket Gold"),
        ("MXH", "mxh", "Mạng Xã Hội"),
        ("AUTOBANK", "autobank", "Auto Bank"),
    ])

    result_services = []
    for code, svc_key, display_name in groups:
        if svc_key == "autobank":
            avg_sec = duration_median(_window_samples("autobank", 1))
            is_maint = thueapi_cfg.get("enabled", True) is False
            if is_maint:
                state, label = "MAINTENANCE", "Bảo trì"
            elif autobank_degraded or (avg_sec is not None and avg_sec > 180):
                state, label = "DEGRADED", "Chậm"
            else:
                state, label = "OPERATIONAL", "Hoạt động"
        else:
            total, failed, err_rate, avg_sec = _compute_service_stats(svc_key)
            sc_row = svc_configs.get(svc_key)

            enabled_flag = services_enabled.get(svc_key, True)
            if svc_key == "hotlike":
                fire_enabled = (hl_cfg.get("fire") or {}).get("enabled", True) if isinstance(hl_cfg.get("fire"), dict) else True
                moment_enabled = (hl_cfg.get("moment") or {}).get("enabled", True) if isinstance(hl_cfg.get("moment"), dict) else True
                if not fire_enabled and not moment_enabled:
                    enabled_flag = False

            db_maint = bool(sc_row and (not sc_row.is_active or str(sc_row.status_state or "").upper() == "MAINTENANCE"))
            db_degraded = bool(sc_row and str(sc_row.status_state or "").upper() == "DEGRADED")
            is_maint = (
                (enabled_flag is False)
                or db_maint
                or (svc_key == "hotlike" and autonhanh_hotlike_maint)
                or (svc_key == "chungsuc" and cs_upstream_maint)
            )

            if is_maint:
                state, label = "MAINTENANCE", "Bảo trì"
            elif svc_key == "hotlike" and hotlike_partial_maint:
                state, label = "DEGRADED", "Bảo trì 1 phần"
            elif db_degraded or (total >= 2 and err_rate >= 0.3) or (avg_sec is not None and avg_sec > 300):
                state, label = "DEGRADED", "Chậm"
            else:
                state, label = "OPERATIONAL", "Hoạt động"

        if state == "MAINTENANCE":
            svc_note = "Hệ thống đang tạm bảo trì hoặc gián đoạn."
        elif svc_key == "hotlike" and hotlike_partial_maint:
            svc_note = "Một gói Tăng Hot đang tạm bảo trì, các gói còn lại hoạt động bình thường."
        elif avg_sec is None:
            svc_note = "Hệ thống hoạt động ổn định, sẵn sàng nhận đơn."
        elif state == "DEGRADED":
            svc_note = "Thời gian xử lý đang cao hơn bình thường."
        else:
            svc_note = "Vận hành ổn định trong 1 giờ qua."

        result_services.append({
            "code": code,
            "service": svc_key,
            "service_key": svc_key,
            "name": display_name,
            "enabled": (thueapi_cfg.get("enabled", True) is not False) if svc_key == "autobank" else bool(services_enabled.get(svc_key, True)),
            "state": state,
            "label": label,
            "avg_seconds_1h": avg_sec,
            **_avg_display_fields(svc_key, avg_sec),
            "note": svc_note,
        })

    prem_enabled_flag = bool(services_enabled.get("premium", True))
    premium_status = None
    if prem_enabled_flag:
        _, _, _, prem_avg_sec = _compute_service_stats("premium")
        prem_sc = svc_configs.get("premium")
        prem_db_maint = bool(prem_sc and (not prem_sc.is_active or str(prem_sc.status_state or "").upper() == "MAINTENANCE"))
        prem_enabled = not prem_db_maint
        premium_status = {
            "code": "PREMIUM",
            "service": "premium",
            "service_key": "premium",
            "name": "Chợ Premium",
            "enabled": prem_enabled,
            "state": "OPERATIONAL" if prem_enabled else "MAINTENANCE",
            "label": "Hoạt động" if prem_enabled else "Bảo trì",
            "avg_seconds_1h": prem_avg_sec,
            **_avg_display_fields("premium", prem_avg_sec),
            "note": (
                "Hệ thống hoạt động ổn định, sẵn sàng nhận đơn."
                if (prem_enabled and prem_avg_sec is None)
                else ("Vận hành ổn định trong 1 giờ qua." if prem_enabled else "Hệ thống đang tạm bảo trì hoặc gián đoạn.")
            ),
        }

    studio_tools_count = 15
    try:
        from services.catalog_registry import get_free_tools_count as _get_studio_cnt
        studio_tools_count = int(_get_studio_cnt(active_only=True, studio_only=True) or 0)
    except Exception:
        studio_tools_count = 15

    # Report a pooled median of actual durations from one common time window.
    # Auto Bank records the very different customer create-to-paid interval.
    visible_keys = {entry["service_key"] for entry in result_services if entry["enabled"] and entry["service_key"] != "autobank"}
    if premium_status and premium_status["enabled"]:
        visible_keys.add("premium")
    system_duration = {"seconds": None, "window": "standard", "window_label": "tiêu chuẩn", "sample_count": 0, "metric_method": "median"}
    for hours, window, label in ((1, "1h", "1 giờ qua"), (24, "24h", "24 giờ qua"), (168, "7d", "7 ngày qua")):
        eligible_rows = [row for row in (recent_orders if hours == 1 else long_window_rows) if str(row.service_type or "").strip().lower() in visible_keys]
        values = duration_samples(eligible_rows, cutoff=now_vn - timedelta(hours=hours), now=now_vn, normalize_datetime=_to_vn_dt)
        if values:
            system_duration.update({"seconds": duration_median(values), "window": window, "window_label": label, "sample_count": len(values)})
            break

    return {
        "ok": True,
        "success": True,
        "updated_at_ms": int(time.time() * 1000),
        "updated_at": now_vn.isoformat(),
        "services": result_services,
        "premium": premium_status,
        "system_duration": system_duration,
        "services_catalog": services_catalog,
        "services_enabled": services_enabled,
        "free_tools_count": free_tools_count,
        "studio_tools_count": studio_tools_count,
    }


@orders_bp.route("/api/system/status", methods=["GET"])
def api_system_status():
    now_mono = time.monotonic()
    cached_ts = float(_STATUS_CACHE.get("ts") or 0.0)
    cached_data = _STATUS_CACHE.get("data")
    if cached_data is not None and (now_mono - cached_ts) < _STATUS_CACHE_TTL:
        return jsonify(cached_data), 200

    payload = build_system_status_payload()
    _STATUS_CACHE["ts"] = now_mono
    _STATUS_CACHE["data"] = payload
    return jsonify(payload), 200


@orders_bp.route("/status", methods=["GET"])
def system_status_page():
    _, services_catalog, services_enabled, free_tools_count = _load_status_catalog_snapshot()
    db = models.SessionLocal()
    try:
        svc_configs = {
            str(getattr(sc, "service_key", "") or "").strip().lower(): sc
            for sc in db.query(models.ServiceConfig).all()
        }
        _apply_service_config_rows(svc_configs, services_enabled, services_catalog)
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()

    expected_service_count = 4  # Hotlike, Locket, MXH, Auto Bank stay visible on /status (even in maintenance)
    for svc_key in ("chungsuc", "premium"):
        if bool(services_enabled.get(svc_key, True)):
            expected_service_count += 1

    studio_tools_count = 15
    try:
        from services.catalog_registry import get_free_tools_count
        studio_tools_count = int(get_free_tools_count(active_only=True, studio_only=True) or 0)
    except Exception:
        studio_tools_count = 15

    return render_template(
        "status.html",
        expected_service_count=expected_service_count,
        services_catalog=services_catalog,
        free_tools_count=free_tools_count,
        studio_tools_count=studio_tools_count,
        services_enabled=services_enabled,
    )


def _parse_order_datetime_vn(ts_val):
    """Safely parse datetime/int/float/ISO/VN timestamp into VN_TZ (UTC+7); never raise."""
    if ts_val is None or isinstance(ts_val, bool):
        return None
    try:
        if isinstance(ts_val, datetime):
            return ts_val.astimezone(VN_TZ) if ts_val.tzinfo is not None else ts_val.replace(tzinfo=VN_TZ)

        if isinstance(ts_val, (int, float)):
            if not math.isfinite(ts_val):
                return None
            sec = ts_val / 1000.0 if abs(ts_val) >= 1e11 else float(ts_val)
            return datetime.fromtimestamp(sec, tz=VN_TZ)

        if isinstance(ts_val, str):
            raw = ts_val.strip()
            if not raw:
                return None
            if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", raw):
                num = float(raw)
                if not math.isfinite(num):
                    return None
                sec = num / 1000.0 if abs(num) >= 1e11 else num
                return datetime.fromtimestamp(sec, tz=VN_TZ)

            iso_candidate = re.sub(r"z$", "+00:00", raw, flags=re.IGNORECASE)
            try:
                dt = datetime.fromisoformat(iso_candidate)
                return dt.astimezone(VN_TZ) if dt.tzinfo is not None else dt.replace(tzinfo=VN_TZ)
            except Exception:
                pass

            for fmt in (
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
                "%Y-%m-%d",
                "%d/%m/%Y %H:%M:%S",
                "%d/%m/%Y %H:%M",
                "%d/%m/%Y",
            ):
                try:
                    return datetime.strptime(raw, fmt).replace(tzinfo=VN_TZ)
                except Exception:
                    continue
    except Exception:
        return None
    return None


def _mask_leaderboard_phone(raw_phone: str) -> str:
    """Strictly mask phone number at backend: keep first 3 digits + *** + last 3 digits (never expose raw)."""
    digits = re.sub(r"\D+", "", str(raw_phone or ""))
    if len(digits) >= 7:
        return f"{digits[:3]}***{digits[-3:]}"
    if len(digits) >= 4:
        return f"{digits[:2]}***{digits[-2:]}"
    return "***"


def _resolve_vip_for_spend(total_spent: int, tiers: list) -> dict:
    sorted_tiers = sorted(
        tiers or models.DEFAULT_VIP_TIERS,
        key=lambda t: (int(t.get("min_spent", 0) or 0), int(t.get("discount_pct", 0) or 0)),
    )
    current = {
        "name": "Thành Viên",
        "tier": "member",
        "discount_pct": 0,
        "badge_color": "#64748b",
        "min_spent": 0,
    }
    next_tier = None
    for t in sorted_tiers:
        if not isinstance(t, dict):
            continue
        ms = int(t.get("min_spent", 0) or 0)
        t_name = str(t.get("name") or t.get("tier") or "VIP").strip() or "VIP"
        t_key = str(t.get("tier") or t_name or "vip").strip() or "vip"
        t_pct = int(t.get("discount_pct", 0) or 0)
        t_color = str(t.get("badge_color") or "#f59e0b").strip() or "#f59e0b"
        if total_spent >= ms:
            current = {
                "name": t_name,
                "tier": t_key,
                "discount_pct": t_pct,
                "badge_color": t_color,
                "min_spent": ms,
            }
        elif next_tier is None:
            next_tier = {
                "name": t_name,
                "min_spent": ms,
                "discount_pct": t_pct,
            }
    needed = max(0, int(next_tier["min_spent"]) - total_spent) if next_tier else 0
    if next_tier and next_tier["min_spent"] > current["min_spent"]:
        span = next_tier["min_spent"] - current["min_spent"]
        progress_pct = min(100, max(0, int(round(((total_spent - current["min_spent"]) * 100) / span))))
    else:
        progress_pct = 100 if next_tier is None else 0
    return {
        "vip_tier": current["name"],
        "vip_tier_name": current["name"],
        "vip_tier_key": current["tier"],
        "vip_discount_pct": current["discount_pct"],
        "vip_min_spent": current["min_spent"],
        "badge_color": current["badge_color"],
        "next_tier_name": next_tier["name"] if next_tier else None,
        "next_tier_needed": needed,
        "next_tier_needed_formatted": format_currency_vnd(needed) if needed > 0 else "0đ",
        "progress_pct": progress_pct,
    }


def _load_dynamic_vip_tiers(force_fresh: bool = False) -> list:
    """Load dynamic VIP tiers configured by Admin in /admin/settings (never hardcoded when configured)."""
    if force_fresh:
        try:
            import app as _app_mod
            if hasattr(_app_mod, "_config_cache_ts"):
                _app_mod._config_cache_ts = 0
            if hasattr(_app_mod, "_config_cache_mem"):
                _app_mod._config_cache_mem = None
        except Exception:
            pass
    if "load_config" in getattr(config_manager, "__dict__", {}):
        try:
            cfg = config_manager.load_config() or {}
            if isinstance(cfg, dict) and isinstance(cfg.get("vip_tiers"), list) and cfg.get("vip_tiers"):
                return models._load_vip_tiers(cfg=cfg)
        except Exception:
            pass
    return models._load_vip_tiers()


LEADERBOARD_CACHE_KEY = "public_leaderboard_base_v1"
LEADERBOARD_CACHE_TTL_SEC = 10.0
LEADERBOARD_EDGE_CACHE_CONTROL = "public, max-age=5, s-maxage=15, stale-while-revalidate=30"
LEADERBOARD_NO_STORE_CONTROL = "private, no-store, no-cache, must-revalidate, max-age=0"
LEADERBOARD_PAID_STATUSES = (
    "PAID",
    "DISPATCHING",
    "PROCESSING",
    "WAITING_DELIVERY",
    "COMPLETED",
    "DONE",
    "SUCCESS",
)


def invalidate_leaderboard_cache() -> None:
    """Clear ALL in-memory Top Đại Gia leaderboard cache entries immediately (reused across Wave 1 & Wave 2)."""
    try:
        import app as _app_mod
        lock = getattr(_app_mod, "_RAM_CACHE_LOCK", None)
        cache_dict = getattr(_app_mod, "_RAM_CACHE", None)
        if isinstance(cache_dict, dict):
            def _evict_leaderboard_keys():
                for key in list(cache_dict.keys()):
                    sk = str(key).lower()
                    if sk.startswith("public_leaderboard") or "leaderboard" in sk:
                        cache_dict.pop(key, None)

            if lock is not None:
                with lock:
                    _evict_leaderboard_keys()
            else:
                _evict_leaderboard_keys()
    except Exception:
        pass


@orders_bp.route("/api/public/leaderboard", methods=["GET"])
def public_leaderboard():
    """Public real-time Top Đại Gia leaderboard (month + all_time) with dynamic VIP ranks & strict backend phone masking."""
    raw_period = str(request.args.get("period") or "month").strip().lower()
    if raw_period in ("all", "all_time", "alltime"):
        period = "all_time"
    else:
        period = "month"
    raw_fresh = str(request.args.get("fresh") or request.args.get("nocache") or "").strip().lower()
    force_fresh = raw_fresh in ("1", "true", "yes")
    raw_lookup_phone = str(request.args.get("phone") or request.args.get("zalo") or "").strip()
    norm_lookup = normalize_phone_vn(raw_lookup_phone) if raw_lookup_phone else ""

    now_vn = now_gmt7()
    cur_year, cur_month = now_vn.year, now_vn.month

    cache_key = LEADERBOARD_CACHE_KEY
    base_data = None
    if not norm_lookup and not force_fresh:
        try:
            import app as _app_mod
            base_data = _app_mod.ram_cache_get(cache_key)
        except Exception:
            base_data = None

    if base_data is None:
        vip_tiers = _load_dynamic_vip_tiers(force_fresh=force_fresh)
        cfg_live = _load_live_checkout_config() if callable(globals().get("_load_live_checkout_config")) else {}
        excluded_raw_sources = ["0899195660"]
        if isinstance(cfg_live, dict):
            raw_excl = cfg_live.get("leaderboard_excluded_phones")
            if isinstance(raw_excl, str):
                excluded_raw_sources.extend(re.split(r"[,;\n\r]+", raw_excl))
            elif isinstance(raw_excl, (list, tuple, set)):
                excluded_raw_sources.extend(raw_excl)
            shop_info = cfg_live.get("shop_info")
            if isinstance(shop_info, dict) and shop_info.get("support_zalo"):
                excluded_raw_sources.append(shop_info.get("support_zalo"))
            pay_info = cfg_live.get("payment")
            if isinstance(pay_info, dict):
                tapi_info = pay_info.get("thueapibank")
                if isinstance(tapi_info, dict) and tapi_info.get("phone"):
                    excluded_raw_sources.append(tapi_info.get("phone"))

        excluded_digits = set()
        for raw_ex_phone in excluded_raw_sources:
            norm_ex = normalize_phone_vn(raw_ex_phone)
            ex_d = re.sub(r"\D+", "", norm_ex or "")
            if len(ex_d) >= 8:
                excluded_digits.add(ex_d)

        db = models.SessionLocal()
        try:
            rows = (
                db.query(
                    models.Order.zalo,
                    models.Order.amount,
                    models.Order.paid_at,
                    models.Order.created_at,
                    models.Order.extra_data,
                )
                .filter(
                    models.Order.status.in_(LEADERBOARD_PAID_STATUSES),
                    models.Order.amount > 0,
                    models.Order.zalo.isnot(None),
                    models.Order.zalo != "",
                )
                .all()
            )
        except Exception as lb_exc:
            try:
                db.rollback()
            except Exception:
                pass
            current_app.logger.exception("Leaderboard DB query failed: %s", lb_exc)
            err_resp = jsonify({
                "ok": False,
                "success": False,
                "msg": "Không thể tải bảng xếp hạng lúc này. Vui lòng thử lại sau.",
                "error": "Không thể tải bảng xếp hạng lúc này. Vui lòng thử lại sau.",
                "items": [],
                "month": [],
                "all_time": [],
            })
            err_resp.headers["Cache-Control"] = LEADERBOARD_NO_STORE_CONTROL
            return err_resp, 503
        finally:
            db.close()

        agg_month = {}
        agg_all = {}
        for zalo_val, amt_val, paid_at, created_at, extra_raw in rows:
            norm_p = normalize_phone_vn(zalo_val)
            digits = re.sub(r"\D+", "", norm_p or "")
            if len(digits) < 9 or digits in excluded_digits:
                continue
            spend = max(0, int(amt_val or 0))
            if spend <= 0:
                continue
            ex = None
            if extra_raw:
                try:
                    ex = extra_raw if isinstance(extra_raw, dict) else json.loads(extra_raw)
                except Exception:
                    ex = None
            if isinstance(ex, dict) and (ex.get("is_giftcode") or ex.get("paid_by_voucher")
                    or ex.get("is_test_order") is True or ex.get("exclude_from_leaderboard") is True):
                continue
            if isinstance(ex, dict) and ex.get("cash_paid_amount") is not None:
                try:
                    spend = max(0, min(spend, int(ex.get("cash_paid_amount") or 0)))
                except (TypeError, ValueError):
                    pass
            if spend <= 0:
                continue

            entry_all = agg_all.setdefault(digits, {"spent": 0, "count": 0})
            entry_all["spent"] += spend
            entry_all["count"] += 1

            ts_vn = _parse_order_datetime_vn(paid_at) or _parse_order_datetime_vn(created_at)
            if ts_vn is None and isinstance(ex, dict):
                ts_vn = _parse_order_datetime_vn(ex.get("created_time"))
            if ts_vn is not None:
                if ts_vn.year == cur_year and ts_vn.month == cur_month:
                    entry_m = agg_month.setdefault(digits, {"spent": 0, "count": 0})
                    entry_m["spent"] += spend
                    entry_m["count"] += 1

        def _build_ranked(agg_map: dict):
            ordered = sorted(agg_map.items(), key=lambda kv: (-kv[1]["spent"], -kv[1]["count"], kv[0]))
            ranked_list = []
            rank_index = {}
            for idx, (phone_digits, stats) in enumerate(ordered, start=1):
                spent_val = int(stats["spent"])
                cnt_val = int(stats["count"])
                # Always determine dynamic VIP tier from all-time spend using Admin /admin/settings tier table
                all_spend = int(agg_all.get(phone_digits, {}).get("spent", spent_val))
                vip_meta = _resolve_vip_for_spend(all_spend, vip_tiers)
                rank_index[phone_digits] = {
                    "rank": idx,
                    "total_spent": spent_val,
                    "total_spent_formatted": format_currency_vnd(spent_val),
                    "order_count": cnt_val,
                }
                if idx <= 10:
                    ranked_list.append({
                        "rank": idx,
                        "masked_phone": _mask_leaderboard_phone(phone_digits),
                        "total_spent": spent_val,
                        "total_spent_formatted": format_currency_vnd(spent_val),
                        "order_count": cnt_val,
                        "vip_tier": vip_meta["vip_tier"],
                        "vip_tier_name": vip_meta["vip_tier_name"],
                        "vip_tier_key": vip_meta["vip_tier_key"],
                        "vip_discount_pct": vip_meta["vip_discount_pct"],
                        "badge_color": vip_meta["badge_color"],
                    })
            return ranked_list, rank_index

        month_top, month_index = _build_ranked(agg_month)
        all_top, all_index = _build_ranked(agg_all)
        base_data = {
            "month": month_top,
            "all_time": all_top,
            "month_index": month_index,
            "all_index": all_index,
            "vip_tiers": vip_tiers,
            "month_label": f"Tháng {cur_month:02d}/{cur_year}",
            "updated_at": now_vn.strftime("%H:%M:%S"),
            "updated_at_iso": now_vn.isoformat(),
        }
        try:
            import app as _app_mod
            _app_mod.ram_cache_set(cache_key, base_data, ttl=LEADERBOARD_CACHE_TTL_SEC)
        except Exception:
            pass

    payload = {
        "ok": True,
        "success": True,
        "period": period,
        "month_label": base_data["month_label"],
        "items": base_data["month"] if period == "month" else base_data["all_time"],
        "month": base_data["month"],
        "all_time": base_data["all_time"],
        "vip_tiers": base_data["vip_tiers"],
        "updated_at": base_data["updated_at"],
        "updated_at_iso": base_data.get("updated_at_iso") or now_vn.isoformat(),
    }

    if norm_lookup:
        lookup_digits = re.sub(r"\D+", "", norm_lookup)
        m_info = (base_data.get("month_index") or {}).get(lookup_digits)
        a_info = (base_data.get("all_index") or {}).get(lookup_digits)
        all_spent = int(a_info["total_spent"]) if a_info else 0
        vip_meta = _resolve_vip_for_spend(all_spent, base_data["vip_tiers"])
        payload["me"] = {
            "found": bool(a_info or m_info),
            "masked_phone": _mask_leaderboard_phone(lookup_digits),
            "month": m_info or {"rank": None, "total_spent": 0, "total_spent_formatted": "0đ", "order_count": 0},
            "all_time": a_info or {"rank": None, "total_spent": 0, "total_spent_formatted": "0đ", "order_count": 0},
            **vip_meta,
        }
        res = jsonify(payload)
        res.headers["Cache-Control"] = LEADERBOARD_NO_STORE_CONTROL
        res.headers["Pragma"] = "no-cache"
        res.headers["Expires"] = "0"
        res.headers.pop("Set-Cookie", None)
        return res

    res = jsonify(payload)
    if force_fresh:
        res.headers["Cache-Control"] = LEADERBOARD_NO_STORE_CONTROL
        res.headers["Pragma"] = "no-cache"
        res.headers["Expires"] = "0"
        res.headers.pop("Set-Cookie", None)
    else:
        res.headers["Cache-Control"] = LEADERBOARD_EDGE_CACHE_CONTROL
        res.headers.pop("Vary", None)
        res.headers.pop("Set-Cookie", None)
        res.headers.pop("Pragma", None)
        res.headers.pop("Expires", None)
    return res


# ========================================================
# 4. END-OF-DAY TELEGRAM DIGEST CRON (/api/cron/daily-digest)
# ========================================================
@orders_bp.route("/api/cron/daily-digest", methods=["GET", "POST"])
def cron_daily_digest():
    if not is_authorized_cron_request():
        return jsonify({"ok": False, "success": False, "msg": "Unauthorized"}), 401

    summary = models.get_daily_digest_summary()

    mother_balance_val = None
    mother_balance_str = "Không khả dụng"
    try:
        from services.partners import fetch_mother_balance_and_alert, autonhanh_fetch_balance
        bal_info = fetch_mother_balance_and_alert(force=False)
        if isinstance(bal_info, dict) and bal_info.get("ok") and bal_info.get("balance") is not None:
            mother_balance_val = int(bal_info["balance"])
        else:
            bal_raw, _ = autonhanh_fetch_balance()
            if bal_raw is not None:
                mother_balance_val = int(bal_raw)
    except Exception:
        pass
    if mother_balance_val is not None:
        mother_balance_str = f"{mother_balance_val:,} Xu"

    digest_input = dict(summary or {})
    digest_input.setdefault("date", digest_input.get("date_vn") or "")
    if digest_input.get("success_count") is None and digest_input.get("done_count") is not None:
        digest_input["success_count"] = digest_input["done_count"]
    if digest_input.get("top_service") and isinstance(digest_input.get("top_service"), str) and digest_input.get("top_count"):
        digest_input["top_service"] = {
            "name": digest_input["top_service"],
            "count": digest_input["top_count"],
        }

    from services.telegram_bot import format_daily_digest, send_telegram_msg
    msg = format_daily_digest(digest_input, mother_balance_str)
    ok_tg, tg_desc = send_telegram_msg(msg)

    # Dọn dữ liệu traffic dedup quá 65 ngày & presence quá 3 ngày giữ DB < 2MB
    traffic_cleanup = {"ok": True, "deleted_dedup": 0, "deleted_presence": 0}
    try:
        traffic_cleanup = models.cleanup_old_traffic_records(dedup_days=65, presence_days=3)
    except Exception:
        pass

    # Nhắc gia hạn tự động trước 3 ngày kèm Mã Hoàn Tiền cho khách Chợ Premium
    premium_renewals = {"ok": True, "reminded_count": 0, "vouchers_created": 0}
    try:
        from services.revenue_automation import run_premium_renewal_reminders
        premium_renewals = run_premium_renewal_reminders(days_before=3)
    except Exception:
        pass

    try:
        from services.lumi.links import run_daily_job
        run_daily_job()
    except Exception:
        pass

    return jsonify({
        "ok": True,
        "success": True,
        "sent": bool(ok_tg),
        "telegram_response": tg_desc,
        "mother_balance": mother_balance_val,
        "summary": summary,
        "traffic_cleanup": traffic_cleanup,
        "premium_renewals": premium_renewals,
    }), 200


# ========================================================
# 5. NO-COOKIE PUBLIC VISIT ANALYTICS BEACON (POST /api/public/visit)
# ========================================================
_BOT_UA_RE = re.compile(
    r"(?i)(bot|spider|crawler|vercel-|headless|curl/|python-requests|python-urllib|"
    r"facebookexternalhit|facebot|telegrambot|whatsapp|slurp|lighthouse|pagespeed|"
    r"bingpreview|bytespider|gptbot|ahrefs|semrush|wget/|httpclient|postman|insomnia|"
    r"prerender|phantomjs|selenium|playwright|puppeteer|uptime|monitoring|pingdom)"
)


@orders_bp.route("/api/public/visit", methods=["POST"])
def record_public_visit_beacon():
    """
    Ghi nhận truy cập không Cookie từ trình duyệt khách hàng.
    - Trả 204 No Content ngay nếu là Bot/Crawler hoặc phiên đang đăng nhập Admin.
    - Không gọi API ngoài, siêu nhẹ cho Vercel Serverless Hobby.
    """
    resp_204 = make_response("", 204)
    resp_204.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"

    ua = str(request.headers.get("User-Agent") or "").strip()
    if not ua or _BOT_UA_RE.search(ua):
        return resp_204

    try:
        from routes.admin import is_admin_authenticated
        if is_admin_authenticated():
            return resp_204
    except Exception:
        pass

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raw_txt = request.get_data(as_text=True) or ""
        if raw_txt:
            try:
                parsed = json.loads(raw_txt)
                data = parsed if isinstance(parsed, dict) else {}
            except Exception:
                data = {}
        else:
            data = {}

    vid = safe_str(data.get("vid"), max_len=64)
    if not vid:
        return resp_204

    is_new_session = bool(data.get("is_new_session"))
    tab = safe_str(data.get("tab"), max_len=32, default="hotlike") or "hotlike"
    ref = safe_str(data.get("ref") or request.headers.get("Referer"), max_len=500)
    qs = safe_str(data.get("qs"), max_len=500)
    device = safe_str(data.get("device"), max_len=16).lower()
    if device not in ("mobile", "desktop"):
        device = "mobile" if re.search(r"(?i)mobi|android|iphone|ipad|ipod", ua) else "desktop"

    try:
        models.record_public_visit(
            vid,
            is_new_session=is_new_session,
            tab=tab,
            ref=ref,
            qs=qs,
            device=device,
            ua=ua,
        )
    except Exception:
        pass

    return resp_204


# ========================================================
# 6. PUBLIC GIFTCODE INSPECT & ATOMIC REDEEM API
# ========================================================
_GIFTCODE_FAIL_LOCK = threading.Lock()
_GIFTCODE_FAIL_BUCKETS = {}  # ip -> [timestamps]
_GIFTCODE_FAIL_WINDOW = 300.0
_GIFTCODE_FAIL_MAX = 10


def _get_real_normalized_ip() -> str:
    return models.normalize_giftcode_ip(get_client_ip())


def _is_giftcode_ip_rate_limited(ip: str) -> bool:
    now_t = time.monotonic()
    with _GIFTCODE_FAIL_LOCK:
        arr = [ts for ts in _GIFTCODE_FAIL_BUCKETS.get(ip, []) if now_t - ts < _GIFTCODE_FAIL_WINDOW]
        _GIFTCODE_FAIL_BUCKETS[ip] = arr
        return len(arr) >= _GIFTCODE_FAIL_MAX


def _record_giftcode_failed_attempt(ip: str):
    now_t = time.monotonic()
    with _GIFTCODE_FAIL_LOCK:
        arr = [ts for ts in _GIFTCODE_FAIL_BUCKETS.get(ip, []) if now_t - ts < _GIFTCODE_FAIL_WINDOW]
        arr.append(now_t)
        _GIFTCODE_FAIL_BUCKETS[ip] = arr
        if len(_GIFTCODE_FAIL_BUCKETS) > 1024:
            stale = [k for k, v in _GIFTCODE_FAIL_BUCKETS.items() if not v or (now_t - v[-1]) > _GIFTCODE_FAIL_WINDOW]
            for k in stale:
                _GIFTCODE_FAIL_BUCKETS.pop(k, None)


def _clear_giftcode_rate_limit(ip: str = None):
    with _GIFTCODE_FAIL_LOCK:
        if ip:
            _GIFTCODE_FAIL_BUCKETS.pop(ip, None)
        else:
            _GIFTCODE_FAIL_BUCKETS.clear()


def _validate_and_clean_reward_target(service_type: str, raw_val: str) -> tuple[bool, str, str]:
    st = str(service_type or "").strip().lower()
    raw = str(raw_val or "").strip()
    if not raw:
        return False, "", "Vui lòng nhập đầy đủ thông tin tài khoản/mục tiêu nhận quà."
    if st == "hotlike":
        cleaned = re.sub(r"\s+", "", raw)
        if not re.fullmatch(r"[0-9]{5,25}", cleaned):
            return False, "", "UID Liên Quân phải gồm 5–25 chữ số."
        return True, cleaned, ""
    if st == "locket":
        cleaned = clean_locket_username(raw)
        if not cleaned or len(cleaned) < 2:
            return False, "", "Username Locket không hợp lệ."
        return True, cleaned, ""
    if st == "chungsuc":
        cleaned = extract_invite_code(raw) or ("" if re.search(r"[<>]", raw) else raw.strip())
        if len(cleaned) < 4:
            return False, "", "Mã mời Chung Sức không hợp lệ."
        return True, cleaned, ""
    if st == "mxh":
        if _has_dangerous_url_scheme(raw):
            return False, "", "Đường dẫn mạng xã hội không hợp lệ (chỉ chấp nhận http:// hoặc https://)."
        cleaned = clean_mxh_link(raw)
        if not is_safe_mxh_target(raw, cleaned) or len(cleaned) < 4:
            return False, "", "Link/ID mạng xã hội không hợp lệ."
        return True, cleaned, ""
    if st == "premium":
        error = validate_premium_target(raw[:200])
        if error:
            return False, "", error
    if len(raw) < 3:
        return False, "", "Thông tin tài khoản/email nhận quà không hợp lệ."
    return True, raw[:200], ""


def _estimate_giftcode_reward_cost(reward: dict, cfg: dict) -> int:
    """Ước tính giá vốn đối tác của món quà GiftCode để kế toán lợi nhuận ròng minh bạch."""
    stype = str(reward.get("service_type") or "").strip().lower()
    pkg_id = str(reward.get("package_id") or "").strip()
    qty = max(1, int(reward.get("quantity") or 1))
    dummy = models.Order(
        order_id="GCESTIMATE",
        service_type=stype,
        package_id=pkg_id,
        package_type=pkg_id,
        package_name=str(reward.get("package_name") or ""),
        amount=0,
        quantity=qty,
        extra_data=json.dumps({"hotlike_type": pkg_id, "service_id": pkg_id, "quantity": qty}),
    )
    try:
        return max(0, int(models.estimate_order_partner_cost(dummy, cfg=cfg)))
    except Exception:
        return 0


@orders_bp.route("/api/giftcode/inspect", methods=["POST"])
def inspect_public_giftcode():
    """Kiểm tra mã GiftCode công khai, trả về danh sách dịch vụ tặng & trạng thái IP hiện tại (không lộ allowed_targets)."""
    raw_client_ip = get_client_ip()
    client_ip = _get_real_normalized_ip()
    if _is_giftcode_ip_rate_limited(client_ip):
        return jsonify({
            "ok": False,
            "success": False,
            "msg": "Bạn đã thử mã sai quá nhiều lần. Vui lòng chờ 5 phút rồi thử lại.",
        }), 429

    blocked, block_reason = models.check_giftcode_blacklist(ip=client_ip)
    if blocked:
        return jsonify({"ok": False, "success": False, "msg": block_reason}), 403

    data = safe_json_dict(request)
    code = models.normalize_giftcode_code(safe_str(data.get("code") or data.get("giftcode"), max_len=64))
    if not code:
        _record_giftcode_failed_attempt(client_ip)
        return jsonify({"ok": False, "success": False, "msg": "Mã GiftCode không hợp lệ (3–40 ký tự chữ/số)."}), 400

    db = models.SessionLocal()
    try:
        gc = db.query(models.GiftCodeCampaign).filter(models.GiftCodeCampaign.code == code).first()
        if not gc:
            _record_giftcode_failed_attempt(client_ip)
            return jsonify({"ok": False, "success": False, "msg": f"Không tìm thấy mã GiftCode \"{code}\"."}), 404

        pub = gc.to_public_dict()
        existing_ip = None
        if gc.one_per_ip:
            existing_ip = (
                db.query(models.GiftCodeRedemption)
                .filter(
                    models.GiftCodeRedemption.gift_code_id == gc.id,
                    models.GiftCodeRedemption.client_ip == client_ip,
                )
                .order_by(models.GiftCodeRedemption.id.desc())
                .first()
            )

        already_used_by_ip = existing_ip is not None
        prev_order_ids = []
        redeemed_orders = []
        if existing_ip:
            try:
                parsed_oids = json.loads(existing_ip.created_order_ids_json or "[]")
                if isinstance(parsed_oids, list):
                    prev_order_ids = [str(x) for x in parsed_oids if x]
            except Exception:
                prev_order_ids = []
            if prev_order_ids:
                redeemed_orders = _load_serialized_giftcode_orders(db, prev_order_ids, raw_client_ip)

        can_redeem = True
        unavailable_reason = ""
        if already_used_by_ip:
            can_redeem = False
            unavailable_reason = "⚠️ Địa chỉ mạng (IP) của bạn đã nhận GiftCode này trước đó (mỗi IP chỉ được nhận 1 lần)."
        elif not pub["is_active"]:
            can_redeem = False
            unavailable_reason = "Mã GiftCode này hiện đang tạm dừng phát quà."
        elif pub["is_expired"]:
            can_redeem = False
            unavailable_reason = f"Mã GiftCode này đã hết hạn sử dụng ({pub['expires_at']})."
        elif pub["remaining_uses"] <= 0:
            can_redeem = False
            unavailable_reason = "Rất tiếc! Mã GiftCode này đã hết suất nhận quà."

        res = jsonify({
            "ok": True,
            "success": True,
            "giftcode": pub,
            "already_used_by_ip": already_used_by_ip,
            "previous_order_ids": prev_order_ids,
            "redeemed_orders": redeemed_orders,
            "can_redeem": can_redeem,
            "unavailable_reason": unavailable_reason,
        })
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, 200
    finally:
        db.close()


@orders_bp.route("/api/giftcode/redeem", methods=["POST"])
def redeem_public_giftcode():
    """
    Nhận quà GiftCode 0đ nguyên tử (chống race-condition IP & lượt dùng):
    - Trừ 1 lượt dùng trong transaction atomic `UPDATE gift_codes SET used_count = used_count + 1 WHERE used_count < max_uses`.
    - Khóa Unique `(gift_code_id, ip_lock_key)` chống 20 request đồng thời từ cùng IP.
    - Sinh đơn `#GCxxxxxx` (`cash_paid_amount=0`, ghi nhận `partner_cost_amount`) và tự động đẩy đơn nếu `auto_fulfill=True`.
    """
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.exc import IntegrityError

    raw_client_ip = get_client_ip()
    client_ip = _get_real_normalized_ip()
    if _is_giftcode_ip_rate_limited(client_ip):
        return jsonify({
            "ok": False,
            "success": False,
            "msg": "Bạn đã thử mã sai quá nhiều lần. Vui lòng chờ 5 phút rồi thử lại.",
        }), 429

    data = safe_json_dict(request)
    raw_zalo_input = (
        data.get("zalo")
        if data.get("zalo") is not None
        else (data.get("zalo_phone") if data.get("zalo_phone") is not None else data.get("phone"))
    )
    zalo_norm, zalo_err = validate_required_vn_zalo(raw_zalo_input)
    if zalo_err:
        return jsonify(build_zalo_error_payload(zalo_err)), 400
    zalo_raw = zalo_norm

    fw_gc_blocked, fw_gc_reason = _check_firewall_guard(ip=client_ip, phone=zalo_norm or zalo_raw)
    if fw_gc_blocked:
        return _build_firewall_block_response(fw_gc_reason)

    code = models.normalize_giftcode_code(safe_str(data.get("code") or data.get("giftcode"), max_len=64))
    if not code:
        _record_giftcode_failed_attempt(client_ip)
        return jsonify({"ok": False, "success": False, "msg": "Vui lòng nhập mã GiftCode hợp lệ."}), 400

    device_vid = safe_str(data.get("device_vid") or data.get("vid"), max_len=64)
    raw_selected_input = data.get("selected_item_ids")
    if raw_selected_input is None:
        raw_selected_ids = []
    elif isinstance(raw_selected_input, str):
        raw_selected_ids = [raw_selected_input.strip()] if raw_selected_input.strip() else []
    elif isinstance(raw_selected_input, list):
        raw_selected_ids = [safe_str(x, max_len=64) for x in raw_selected_input if safe_str(x, max_len=64)]
    else:
        return jsonify({"ok": False, "success": False, "msg": "Danh sách dịch vụ đã chọn (selected_item_ids) không hợp lệ."}), 400
    targets_input = data.get("targets") if isinstance(data.get("targets"), dict) else {}
    fallback_single_target = safe_str(data.get("target"), max_len=500)

    db = models.SessionLocal()
    created_order_ids = []
    gc_code = ""
    gc_title = ""
    gc_auto_fulfill = True
    remaining_after = 0
    max_uses_after = 0
    targets_summary_str = ""
    chosen_rewards = []

    try:
        gc = db.query(models.GiftCodeCampaign).filter(models.GiftCodeCampaign.code == code).first()
        if not gc:
            _record_giftcode_failed_attempt(client_ip)
            return jsonify({"ok": False, "success": False, "msg": f"Không tìm thấy mã GiftCode \"{code}\"."}), 404

        if not gc.is_active:
            return jsonify({"ok": False, "success": False, "msg": "Mã GiftCode này hiện đang tạm dừng."}), 400
        if gc.is_expired():
            return jsonify({"ok": False, "success": False, "msg": "Mã GiftCode này đã hết hạn sử dụng."}), 400
        if int(gc.used_count or 0) >= int(gc.max_uses or 0):
            return jsonify({"ok": False, "success": False, "msg": "Rất tiếc! Mã GiftCode này đã hết suất nhận."}), 409

        all_rewards = gc.get_rewards()
        if not all_rewards:
            return jsonify({"ok": False, "success": False, "msg": "GiftCode chưa được cài dịch vụ quà tặng."}), 400

        mode = str(gc.reward_mode or "CHOOSE_ONE").strip().upper()
        if mode == "ALL_SERVICES":
            chosen_rewards = list(all_rewards)
        else:
            sel_id = str(raw_selected_ids[0]).strip() if raw_selected_ids else (str(all_rewards[0].get("item_id")) if len(all_rewards) == 1 else "")
            matched_r = next((r for r in all_rewards if str(r.get("item_id")) == sel_id), None)
            if not matched_r:
                return jsonify({"ok": False, "success": False, "msg": "Vui lòng chọn 1 dịch vụ quà tặng trong danh sách."}), 400
            chosen_rewards = [matched_r]

        # Validate targets per chosen reward
        cleaned_targets_by_item = {}
        raw_targets_list = []
        norm_target_keys = []
        summary_parts = []
        for rw in chosen_rewards:
            iid = str(rw.get("item_id") or "")
            stype = str(rw.get("service_type") or "").lower()
            raw_t = str(
                targets_input.get(iid)
                or targets_input.get(stype)
                or (fallback_single_target if len(chosen_rewards) == 1 else "")
                or ""
            ).strip()
            ok_t, clean_t, err_t = _validate_and_clean_reward_target(stype, raw_t)
            if not ok_t:
                return jsonify({"ok": False, "success": False, "msg": f"[{rw.get('custom_label') or stype.upper()}] {err_t}"}), 400
            cleaned_targets_by_item[iid] = clean_t
            raw_targets_list.append(clean_t)
            tkey = models.normalize_giftcode_target_key(stype, clean_t)
            if tkey:
                norm_target_keys.append(tkey)
            summary_parts.append(f"{stype.upper()}: {clean_t}")

        # Blacklist & Firewall check (IP, Zalo & all targets)
        blocked, block_reason = models.check_giftcode_blacklist(
            ip=client_ip,
            zalo_phone=zalo_norm or zalo_raw,
            raw_targets=raw_targets_list,
        )
        if blocked:
            return jsonify({"ok": False, "success": False, "msg": block_reason}), 403

        for gc_tgt in raw_targets_list:
            fw_t_blocked, fw_t_reason = _check_firewall_guard(
                ip=client_ip,
                phone=zalo_norm or zalo_raw,
                target=gc_tgt,
                db=db,
            )
            if fw_t_blocked:
                return _build_firewall_block_response(fw_t_reason)

        # Allowed targets check (optional whitelist)
        allowed_list = gc.get_allowed_targets()
        if allowed_list and not models.check_giftcode_allowed_target(allowed_list, zalo_norm or zalo_raw, raw_targets_list):
            return jsonify({
                "ok": False,
                "success": False,
                "msg": "Tài khoản / SĐT Zalo của bạn không nằm trong danh sách được phép nhận GiftCode này.",
            }), 403

        # Pre-check 1-per-IP (friendly message before write)
        if gc.one_per_ip:
            dup_ip = (
                db.query(models.GiftCodeRedemption)
                .filter(
                    models.GiftCodeRedemption.gift_code_id == gc.id,
                    models.GiftCodeRedemption.client_ip == client_ip,
                )
                .first()
            )
            if dup_ip:
                prev_oids = []
                try:
                    prev_oids = json.loads(dup_ip.created_order_ids_json or "[]")
                except Exception:
                    prev_oids = []
                redeemed_orders = _load_serialized_giftcode_orders(db, prev_oids, raw_client_ip)
                return jsonify({
                    "ok": False,
                    "success": False,
                    "already_used_by_ip": True,
                    "previous_order_ids": prev_oids,
                    "redeemed_orders": redeemed_orders,
                    "msg": "⚠️ Địa chỉ mạng (IP) của bạn đã nhận GiftCode này trước đó (mỗi IP chỉ được nhận 1 lần).",
                }), 409

        # Check 1-per-target (blocks switching 4G IP to reuse same UID/@username/link)
        target_lock_cls = getattr(models, "GiftCodeTargetLock", None)
        if gc.one_per_target and norm_target_keys:
            if target_lock_cls is not None:
                dup_tlock = (
                    db.query(target_lock_cls.id)
                    .filter(
                        target_lock_cls.gift_code_id == gc.id,
                        target_lock_cls.target_key.in_(norm_target_keys),
                    )
                    .first()
                )
                if dup_tlock is not None:
                    return jsonify({
                        "ok": False,
                        "success": False,
                        "already_used_by_target": True,
                        "msg": "⚠️ Tài khoản / UID / Link này đã nhận GiftCode này trước đó rồi!",
                    }), 409
            existing_reds = (
                db.query(models.GiftCodeRedemption.targets_norm_json)
                .filter(models.GiftCodeRedemption.gift_code_id == gc.id)
                .all()
            )
            used_tkeys = set()
            for (tjson,) in existing_reds:
                try:
                    arr = json.loads(tjson or "[]")
                    if isinstance(arr, list):
                        used_tkeys.update(str(x) for x in arr)
                except Exception:
                    continue
            if any(tk in used_tkeys for tk in norm_target_keys):
                return jsonify({
                    "ok": False,
                    "success": False,
                    "already_used_by_target": True,
                    "msg": "⚠️ Tài khoản / UID / Link này đã nhận GiftCode này trước đó rồi!",
                }), 409

        now_dt = now_gmt7()
        cfg = config_manager.load_config() or {}
        gc_id = gc.id
        gc_code = gc.code
        gc_title = gc.title or "Quà Tặng Từ DTH Services"
        gc_auto_fulfill = bool(gc.auto_fulfill)
        one_per_ip_flag = bool(gc.one_per_ip)
        targets_summary_str = " | ".join(summary_parts)

        # ATOMIC SLOT RESERVATION (race-condition proof)
        updated_rows = (
            db.query(models.GiftCodeCampaign)
            .filter(
                models.GiftCodeCampaign.id == gc_id,
                models.GiftCodeCampaign.is_active.is_(True),
                models.GiftCodeCampaign.used_count < models.GiftCodeCampaign.max_uses,
            )
            .update(
                {
                    models.GiftCodeCampaign.used_count: models.GiftCodeCampaign.used_count + 1,
                    models.GiftCodeCampaign.updated_at: now_dt,
                },
                synchronize_session=False,
            )
        )
        if not updated_rows:
            db.rollback()
            return jsonify({"ok": False, "success": False, "msg": "Rất tiếc! Mã GiftCode này vừa hết suất nhận."}), 409

        # Insert Redemption with DB-level UniqueConstraint(gift_code_id, ip_lock_key)
        red = models.GiftCodeRedemption(
            gift_code_id=gc_id,
            code=gc_code,
            client_ip=client_ip,
            ip_lock_key=client_ip if one_per_ip_flag else None,
            device_vid=device_vid or None,
            zalo_phone=zalo_norm or zalo_raw or None,
            targets_summary=targets_summary_str,
            targets_norm_json=json.dumps(norm_target_keys, ensure_ascii=False),
            selected_rewards_json=json.dumps(chosen_rewards, ensure_ascii=False),
            created_order_ids_json="[]",
            redeemed_at=now_dt,
        )
        db.add(red)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return jsonify({
                "ok": False,
                "success": False,
                "already_used_by_ip": True,
                "msg": "⚠️ Địa chỉ mạng (IP) của bạn đã nhận GiftCode này trước đó (mỗi IP chỉ được nhận 1 lần).",
            }), 409

        # Atomic DB-level UniqueConstraint(gift_code_id, target_key) lock for 1-per-target (anti 10x multi-IP race)
        if gc.one_per_target and norm_target_keys and target_lock_cls is not None:
            for tkey in dict.fromkeys(norm_target_keys):
                db.add(
                    target_lock_cls(
                        gift_code_id=gc_id,
                        target_key=str(tkey)[:255],
                        redemption_id=red.id,
                        created_at=now_dt,
                    )
                )
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                return jsonify({
                    "ok": False,
                    "success": False,
                    "already_used_by_target": True,
                    "msg": "⚠️ Tài khoản / UID / Link này đã nhận GiftCode này trước đó rồi!",
                }), 409

        # Create real #GCxxxxxx orders (cash_paid_amount=0, honest partner_cost_amount tracked!)
        for rw in chosen_rewards:
            iid = str(rw.get("item_id") or "")
            stype = str(rw.get("service_type") or "").lower()
            pkg_id = str(rw.get("package_id") or "").strip()
            pkg_name = str(rw.get("custom_label") or rw.get("package_name") or f"Quà {stype.upper()}").strip()
            qty = max(1, int(rw.get("quantity") or 1))
            target_val = cleaned_targets_by_item[iid]
            est_cost = _estimate_giftcode_reward_cost(rw, cfg)

            oid = f"GC{secrets.token_hex(4).upper()}"
            extra_obj = {
                "is_giftcode": True,
                "giftcode": gc_code,
                "giftcode_title": gc_title,
                "cash_paid_amount": 0,
                "voucher_used_amount": 0,
                "gross_amount": 0,
                "partner_cost_amount": est_cost,
                "promo_cost_amount": est_cost,
                "note": f"Quà tặng GiftCode [{gc_code}]",
            }
            if stype == "hotlike":
                extra_obj["hotlike_type"] = "moment" if "moment" in pkg_id.lower() else "fire"
                extra_obj["service_key"] = extra_obj["hotlike_type"]
            elif stype == "locket":
                extra_obj["locket_username"] = target_val
                pkg_id_low = pkg_id.lower()
                pkg_name_low = pkg_name.lower()
                extra_obj["has_dns"] = (
                    pkg_id_low in ("with_dns", "locket_gold_lifetime", "gold_vip", "vip", "giu_gold", "lifetime")
                    or (
                        pkg_id_low != "no_dns"
                        and "không giữ gold" not in pkg_name_low
                        and "khong giu gold" not in pkg_name_low
                        and any(k in pkg_name_low for k in ("giữ gold", "giu gold", "vĩnh viễn", "vinh vien", "with_dns", "vip"))
                    )
                )
                resolved_locket_pkg = "with_dns" if extra_obj["has_dns"] else (pkg_id or "no_dns")
                extra_obj["package_id"] = resolved_locket_pkg
                extra_obj["package_type"] = resolved_locket_pkg
            elif stype == "mxh":
                extra_obj["service_id"] = pkg_id
                extra_obj["quantity"] = qty
            elif stype == "chungsuc":
                extra_obj["package_id"] = pkg_id or "ruong_1"
            elif stype == "premium":
                extra_obj["target"] = target_val

            ord_row = models.Order(
                order_id=oid,
                service_type=stype,
                package_id=extra_obj.get("package_id") or pkg_id or stype,
                package_type=extra_obj.get("package_type") or pkg_id or stype,
                package_name=f"[GiftCode] {pkg_name}",
                amount=0,
                amount_formatted="0đ",
                cost_amount=est_cost,
                status="PAID" if gc_auto_fulfill else "PENDING",
                partner_status="WAITING",
                is_notified=True,
                zalo=zalo_norm or zalo_raw or "",
                uid=target_val if stype in ("hotlike", "chungsuc") else (target_val if stype == "locket" else None),
                username=target_val if stype == "locket" else None,
                code=target_val if stype == "chungsuc" else None,
                link=target_val if stype == "mxh" else None,
                target=target_val,
                token=secrets.token_hex(16),
                quantity=qty,
                ip_address=client_ip,
                extra_data=json.dumps(extra_obj, ensure_ascii=False),
                created_at=now_dt,
                paid_at=now_dt if gc_auto_fulfill else None,
            )
            # The browser receiving a GiftCode order may later refresh its
            # progress without re-supplying a token or a phone number.
            stamp_order_replay_metadata(ord_row)
            db.add(ord_row)
            created_order_ids.append(oid)

        red.created_order_ids_json = json.dumps(created_order_ids, ensure_ascii=False)
        models.ensure_crm_customer_profile(db, zalo_norm)
        db.commit()

        gc_refreshed = db.get(models.GiftCodeCampaign, gc_id)
        max_uses_after = int(gc_refreshed.max_uses or 0) if gc_refreshed else 0
        remaining_after = max(0, max_uses_after - int(gc_refreshed.used_count or 0)) if gc_refreshed else 0
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("redeem_public_giftcode failed for code %s: %s", code, exc)
        return jsonify({"ok": False, "success": False, "msg": "Không thể xử lý nhận quà lúc này. Vui lòng thử lại sau!"}), 500
    finally:
        db.close()

    # Controlled synchronous auto-fulfillment on Vercel Serverless (with ThreadPoolExecutor + Session cleanup)
    if gc_auto_fulfill and created_order_ids:
        from services.fulfillment import fulfill_single_order
        app_obj = current_app._get_current_object()

        def _fulfill_worker(target_oid: str):
            with app_obj.app_context():
                try:
                    return fulfill_single_order(target_oid, force=False, resolve_uid_remote=False)
                except Exception:
                    return None
                finally:
                    try:
                        models.SessionLocal.remove()
                    except Exception:
                        pass

        if len(created_order_ids) == 1:
            _fulfill_worker(created_order_ids[0])
        else:
            with ThreadPoolExecutor(max_workers=min(4, len(created_order_ids))) as pool:
                list(pool.map(_fulfill_worker, created_order_ids))

    # Reload fresh DB rows post-fulfill & serialize via the exact canonical lookup serializer
    db_out = models.SessionLocal()
    try:
        orders_payload = _load_serialized_giftcode_orders(db_out, created_order_ids, raw_client_ip)
    finally:
        db_out.close()

    # Invalidate public caches cleanly
    try:
        import app as _app_mod
        if hasattr(_app_mod, "invalidate_runtime_caches"):
            _app_mod.invalidate_runtime_caches()
    except Exception:
        pass

    # Compact Telegram Admin notification (best-effort, non-blocking)
    try:
        from services.telegram_admin_cards import code as code_tag, send_notice
        send_notice("🎁", "Khách vừa nhận GiftCode", [
            f"Mã {code_tag(gc_code)}, còn <b>{remaining_after}/{max_uses_after}</b> suất",
            f"Đơn quà: {code_tag(', '.join(created_order_ids))}", f"🎯 Đích: {code_tag(targets_summary_str[:180])}",
            f"👤 Khách: {code_tag(zalo_norm or zalo_raw or 'chưa để số')}, IP {code_tag(client_ip)}"],
            "Không cần làm gì thêm.")
    except Exception:
        pass

    res = jsonify({
        "ok": True,
        "success": True,
        "msg": f"🎉 Chúc mừng! Bạn đã nhận quà thành công từ GiftCode {gc_code}!",
        "code": gc_code,
        "title": gc_title,
        "remaining_uses": remaining_after,
        "max_uses": max_uses_after,
        "auto_fulfill": gc_auto_fulfill,
        "order_ids": created_order_ids,
        "orders": orders_payload,
    })
    res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return res, 200


# ==============================================================================
# PUBLIC AFFILIATE REFERRAL APIS (/api/public/affiliate/*)
# ==============================================================================
@orders_bp.route("/api/public/affiliate/my-link", methods=["POST"])
def public_affiliate_my_link():
    """Tạo hoặc tải tài khoản giới thiệu (Affiliate) theo SĐT Zalo hợp lệ của khách hàng."""
    data = safe_json_dict(request)
    raw_zalo = data.get("zalo") if data.get("zalo") is not None else data.get("phone")
    zalo, zalo_err = validate_required_vn_zalo(raw_zalo)
    if zalo_err:
        return jsonify(build_zalo_error_payload(zalo_err)), 400

    if not _consume_lookup_rate_limit(get_client_ip()):
        return jsonify({"ok": False, "success": False, "msg": "Bạn thao tác quá nhanh."}), 429
    models.init_db()
    aff_cfg = models.get_affiliate_config()

    db = models.SessionLocal()
    try:
        order_id = safe_str(data.get("order_id"), max_len=64).upper()
        order_token = safe_str(data.get("order_token"), max_len=160)
        wallet_verified = False
        if order_id:
            from services.order_lookup_service import verify_lookup_session_cookie
            verified_oid, _ = verify_lookup_session_cookie(request, expected_order_id=order_id)
            owner_order = db.query(models.Order).filter(models.Order.order_id == order_id).first()
            token_ok = bool(owner_order and order_token and hmac.compare_digest(str(owner_order.token or ""), order_token))
            wallet_verified = bool(
                owner_order and owner_order.token
                and order_owned_by_current_browser(owner_order)
                and (token_ok or verified_oid == order_id)
                and normalize_phone_vn(owner_order.zalo) == normalize_phone_vn(zalo)
                and models._is_order_paid_status(owner_order.status, owner_order.paid_at)
            )
        if (order_id or order_token) and not wallet_verified:
            return jsonify({"ok": False, "success": False, "msg": "Không xác minh được quyền truy cập ví hoa hồng."}), 403
        acc = models.get_or_create_affiliate_account(db, zalo)
        db.commit()
        db.refresh(acc)
        try:
            if not wallet_verified:
                raise ValueError("Unverified affiliate owner")
            from services.anti_abuse import register_affiliate_owner_signal
            register_affiliate_owner_signal(
                acc.ref_code,
                ip_address=get_client_ip(),
                fingerprint=safe_str(data.get("fingerprint") or request.headers.get("X-Client-Fingerprint"), max_len=120),
            )
        except Exception:
            pass

        base_url = resolve_trusted_public_base_url()
        if not base_url:
            base_url = (request.host_url or "").rstrip("/")
        referral_url = f"{base_url.rstrip('/')}/?ref={acc.ref_code}" if base_url else f"/?ref={acc.ref_code}"

        effective_pct = (
            float(acc.custom_rate_pct)
            if wallet_verified and acc.custom_rate_pct is not None
            else float(aff_cfg.get("default_commission_pct", 5.0))
        )

        if not wallet_verified:
            res = jsonify({
                "ok": True, "success": True,
                "enabled": bool(aff_cfg.get("enabled", True)),
                "commission_pct": effective_pct,
                "min_order_cash_amount": int(aff_cfg.get("min_order_cash_amount", 10000)),
                "ref_code": acc.ref_code, "referral_url": referral_url,
                "wallet_locked": True,
            })
            res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return res, 200

        voucher_balance = 0
        voucher_status = "NOT_ISSUED"
        if acc.reward_voucher_code:
            rv = (
                db.query(models.RefundVoucher)
                .filter(models.RefundVoucher.code == acc.reward_voucher_code)
                .first()
            )
            if rv is not None:
                rv_dict = rv.to_dict()
                voucher_balance = int(rv_dict.get("remaining_amount") or 0)
                voucher_status = str(rv.status or ("ACTIVE" if voucher_balance > 0 else "USED")).upper()

        logs = (
            db.query(models.AffiliateCommissionLog)
            .filter(models.AffiliateCommissionLog.ref_code == acc.ref_code)
            .order_by(models.AffiliateCommissionLog.created_at.desc(), models.AffiliateCommissionLog.id.desc())
            .limit(20)
            .all()
        )
        recent_logs = [lg.to_dict(include_referrer_phone=False) for lg in logs]

        res = jsonify({
            "ok": True,
            "success": True,
            "enabled": bool(aff_cfg.get("enabled", True)),
            "commission_pct": effective_pct,
            "min_order_cash_amount": int(aff_cfg.get("min_order_cash_amount", 10000)),
            "ref_code": acc.ref_code,
            "referral_url": referral_url,
            "clicks_count": int(acc.clicks_count or 0),
            "referred_orders_count": int(acc.referred_orders_count or 0),
            "total_commission_earned": int(acc.total_commission_earned or 0),
            "wallet_locked": False,
            "reward_voucher_code": acc.reward_voucher_code or "",
            "voucher_balance": voucher_balance,
            "voucher_status": voucher_status,
            "recent_logs": recent_logs,
        })
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, 200
    except ValueError as exc:
        db.rollback()
        return jsonify({"ok": False, "success": False, "msg": str(exc)}), 400
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("public_affiliate_my_link error: %s", exc)
        return jsonify({"ok": False, "success": False, "msg": "Không thể tạo link giới thiệu lúc này."}), 500
    finally:
        db.close()


@orders_bp.route("/api/public/affiliate/track-click", methods=["POST"])
def public_affiliate_track_click():
    """Ghi nhận lượt click link giới thiệu (?ref=...), chống F5 spam theo (IP, ref_code)."""
    data = safe_json_dict(request)
    ref_code = models.normalize_affiliate_ref_code(
        data.get("ref_code") or data.get("ref") or request.args.get("ref") or request.args.get("ref_code")
    )
    if not ref_code:
        return jsonify({"ok": False, "success": False, "counted": False, "msg": "Mã giới thiệu không hợp lệ."}), 400

    client_ip = get_client_ip() or "unknown"
    dedup_key = (client_ip, ref_code)
    now_mono = time.monotonic()

    models.init_db()
    db = models.SessionLocal()
    try:
        acc = db.query(models.AffiliateAccount).filter(models.AffiliateAccount.ref_code == ref_code).first()
        if acc is None:
            return jsonify({"ok": False, "success": False, "counted": False, "msg": "Mã giới thiệu không tồn tại."}), 404

        with _AFFILIATE_CLICK_DEDUP_LOCK:
            last_ts = _AFFILIATE_CLICK_DEDUP.get(dedup_key)
            if last_ts is not None and (now_mono - last_ts) < _AFFILIATE_CLICK_DEDUP_TTL_SEC:
                res = jsonify({
                    "ok": True,
                    "success": True,
                    "counted": False,
                    "deduplicated": True,
                    "ref_code": ref_code,
                    "clicks_count": int(acc.clicks_count or 0),
                })
                res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
                return res, 200

            if len(_AFFILIATE_CLICK_DEDUP) >= _AFFILIATE_CLICK_DEDUP_MAX_SIZE:
                cutoff = now_mono - _AFFILIATE_CLICK_DEDUP_TTL_SEC
                stale = [k for k, v in _AFFILIATE_CLICK_DEDUP.items() if v < cutoff]
                for k in stale:
                    _AFFILIATE_CLICK_DEDUP.pop(k, None)
                if len(_AFFILIATE_CLICK_DEDUP) >= _AFFILIATE_CLICK_DEDUP_MAX_SIZE:
                    oldest_key = min(_AFFILIATE_CLICK_DEDUP, key=lambda k: _AFFILIATE_CLICK_DEDUP[k])
                    _AFFILIATE_CLICK_DEDUP.pop(oldest_key, None)
            _AFFILIATE_CLICK_DEDUP[dedup_key] = now_mono

        from sqlalchemy import func as sa_func
        db.query(models.AffiliateAccount).filter(models.AffiliateAccount.id == acc.id).update(
            {models.AffiliateAccount.clicks_count: sa_func.coalesce(models.AffiliateAccount.clicks_count, 0) + 1},
            synchronize_session=False,
        )
        db.commit()
        db.refresh(acc)

        res = jsonify({
            "ok": True,
            "success": True,
            "counted": True,
            "deduplicated": False,
            "ref_code": ref_code,
            "clicks_count": int(acc.clicks_count or 0),
        })
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, 200
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("public_affiliate_track_click error: %s", exc)
        return jsonify({"ok": False, "success": False, "counted": False, "msg": "Không thể ghi nhận lượt truy cập."}), 500
    finally:
        db.close()


# ==============================================================================
# PUBLIC DATA SUBJECT ACCESS REQUEST (DSAR) — NGHỊ ĐỊNH 13/2023/NĐ-CP
# ==============================================================================
_PRIVACY_DSAR_TYPES = {
    "access": "Yêu cầu cung cấp bản sao dữ liệu đơn hàng",
    "rectify": "Yêu cầu đính chính thông tin",
    "delete_mask": "Yêu cầu ẩn/xóa dữ liệu cá nhân khỏi hồ sơ tiếp thị & bảng xếp hạng",
    "withdraw_consent": "Rút lại sự đồng ý xử lý dữ liệu",
}

_PRIVACY_DSAR_RATE_LOCK = threading.Lock()
_PRIVACY_DSAR_RATE_BUCKETS = {}
_PRIVACY_DSAR_RATE_WINDOW_SEC = 3600.0
_PRIVACY_DSAR_RATE_MAX_PER_HOUR = 3


def reset_privacy_request_rate_limit() -> None:
    """Reset in-memory DSAR per-IP rate-limit buckets cleanly (for unit tests)."""
    with _PRIVACY_DSAR_RATE_LOCK:
        _PRIVACY_DSAR_RATE_BUCKETS.clear()


def _get_privacy_request_client_ip() -> str:
    """
    Lấy IP chuẩn cho DSAR anti-spam:
    - Ưu tiên `X-Vercel-Forwarded-For` (phần tử bên phải do Edge gắn).
    - Trên Vercel (`VERCEL=1`): fallback `get_client_ip()` (không tin XFF giả mạo).
    - Ngoài Vercel (local/test): đọc `X-Forwarded-For` nếu remote_addr là loopback/trusted, fallback `get_client_ip()`.
    """
    xvff = str(request.headers.get("X-Vercel-Forwarded-For") or "").strip()
    if xvff:
        parts = [p.strip() for p in xvff.split(",") if p.strip()]
        if parts:
            return parts[-1][:64]

    if os.environ.get("VERCEL") == "1":
        return str(get_client_ip() or "127.0.0.1")[:64]

    remote_ip = str(request.remote_addr or "").strip() or "127.0.0.1"
    xff = str(request.headers.get("X-Forwarded-For") or "").strip()
    if xff and remote_ip in ("127.0.0.1", "::1"):
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-1][:64]

    return str(get_client_ip() or remote_ip)[:64]


def _consume_privacy_request_rate_limit(client_ip: str) -> bool:
    """Giới hạn tối đa 3 yêu cầu DSAR / giờ / IP (sliding window 3600s, tách biệt theo từng IP)."""
    key = str(client_ip or "unknown").strip() or "unknown"
    now_mono = time.monotonic()
    cutoff = now_mono - _PRIVACY_DSAR_RATE_WINDOW_SEC
    with _PRIVACY_DSAR_RATE_LOCK:
        arr = [ts for ts in _PRIVACY_DSAR_RATE_BUCKETS.get(key, []) if ts > cutoff]
        if len(arr) >= _PRIVACY_DSAR_RATE_MAX_PER_HOUR:
            _PRIVACY_DSAR_RATE_BUCKETS[key] = arr
            return False
        arr.append(now_mono)
        _PRIVACY_DSAR_RATE_BUCKETS[key] = arr
        if len(_PRIVACY_DSAR_RATE_BUCKETS) > 2048:
            stale = [
                k for k, v in _PRIVACY_DSAR_RATE_BUCKETS.items()
                if not v or v[-1] <= cutoff
            ]
            for k in stale:
                _PRIVACY_DSAR_RATE_BUCKETS.pop(k, None)
    return True


@orders_bp.route("/api/public/privacy-request", methods=["POST"])
def submit_public_privacy_request():
    """
    Tiếp nhận yêu cầu thực thi Quyền Chủ thể Dữ liệu Cá nhân (DSAR — Nghị định 13/2023/NĐ-CP):
    - Hỗ trợ 4 loại `request_type`: `access`, `rectify`, `delete_mask`, `withdraw_consent`.
    - Validate SĐT Zalo VN, giới hạn chống spam tối đa 3 yêu cầu / giờ / IP (HTTP 429).
    - Sinh mã tiếp nhận `#PRV-YYYYMMDD-XXXXXX`, lưu an toàn vào `activation_logs` (0 phá vỡ schema DB)
      và đẩy cảnh báo HTML đã escape về Telegram Admin Bot kèm SLA 72 giờ.
    """
    try:
        data = safe_json_dict(request)
        req_type = safe_str(data.get("request_type"), max_len=32).lower()
        if req_type not in _PRIVACY_DSAR_TYPES:
            err_msg = (
                "Loại yêu cầu không hợp lệ. Vui lòng chọn một trong 4 quyền hợp lệ: "
                "access, rectify, delete_mask hoặc withdraw_consent."
            )
            res = jsonify({"ok": False, "success": False, "msg": err_msg, "message": err_msg})
            res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return res, 400

        raw_zalo = (
            data.get("contact_zalo")
            if data.get("contact_zalo") is not None
            else (data.get("zalo") if data.get("zalo") is not None else data.get("phone"))
        )
        zalo_norm, zalo_err = validate_required_vn_zalo(raw_zalo)
        if zalo_err:
            payload_err = build_zalo_error_payload(zalo_err)
            payload_err.setdefault("ok", False)
            payload_err.setdefault("message", payload_err.get("msg") or zalo_err)
            res = jsonify(payload_err)
            res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return res, 400

        order_code = safe_str(data.get("order_code") or data.get("order_id"), max_len=80)
        details = safe_str(data.get("details") or data.get("note") or data.get("reason"), max_len=1000)

        client_ip = _get_privacy_request_client_ip()
        if not _consume_privacy_request_rate_limit(client_ip):
            msg_429 = (
                "Bạn đã gửi tối đa 3 yêu cầu quyền dữ liệu cá nhân trong 1 giờ từ địa chỉ mạng này. "
                "Vui lòng thử lại sau 1 giờ hoặc liên hệ trực tiếp Zalo 0899195660 để được hỗ trợ ngay."
            )
            res = jsonify({"ok": False, "success": False, "msg": msg_429, "message": msg_429})
            res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            return res, 429

        now_dt = now_gmt7()
        request_code = f"#PRV-{now_dt.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
        req_label = _PRIVACY_DSAR_TYPES[req_type]
        submitted_at_str = format_datetime_vn(now_dt)

        dsar_record = {
            "request_code": request_code,
            "request_type": req_type,
            "request_label": req_label,
            "contact_zalo": zalo_norm,
            "order_code": order_code,
            "details": details,
            "ip_address": client_ip,
            "sla_hours": 72,
            "submitted_at": submitted_at_str,
        }

        # Persist cleanly into existing `activation_logs` table (zero schema migration risk)
        try:
            models.init_db()
            models.log_activation(
                uid=request_code,
                action_type=f"privacy_dsar_{req_type}",
                ip_address=client_ip[:64],
                user_agent=str(request.user_agent.string or "")[:255],
                order_id=order_code[:32] if order_code else None,
                extra_info=json.dumps(dsar_record, ensure_ascii=False),
            )
        except Exception as db_exc:
            current_app.logger.warning("DSAR persistence warning for %s: %s", request_code, db_exc)

        # Structured HTML Telegram Admin Bot alert (all user inputs strictly escaped; non-blocking on failure)
        try:
            from services.telegram_admin_cards import button, code, esc, send_notice
            send_notice("🛡", f"Yêu cầu về dữ liệu cá nhân: {req_label}", [
                f"Mã tiếp nhận {code(request_code)}, loại {code(req_type)}", f"👤 Khách: {code(zalo_norm)}, IP {code(client_ip)}",
                f"Đơn liên quan: {code(order_code)}" if order_code else "",
                f"📝 {esc(details[:600])}" if details else "", f"🕒 Gửi lúc: {esc(submitted_at_str)}"],
                "Phản hồi trong 72 giờ theo Nghị định 13/2023/NĐ-CP.",
                [button("📋 Mở đơn", f"o:v:{order_code}")] if order_code else None)
        except Exception as tg_exc:
            current_app.logger.warning("DSAR Telegram notify warning for %s: %s", request_code, tg_exc)

        ok_msg = (
            f"Đã tiếp nhận yêu cầu {request_code} thành công! "
            "Bộ phận phụ trách bảo vệ dữ liệu DTH Portal sẽ phản hồi qua Zalo trong tối đa 72 giờ "
            "theo quy định của Nghị định 13/2023/NĐ-CP."
        )
        res = jsonify({
            "ok": True,
            "success": True,
            "request_code": request_code,
            "request_type": req_type,
            "request_label": req_label,
            "sla_hours": 72,
            "submitted_at": submitted_at_str,
            "message": ok_msg,
            "msg": ok_msg,
        })
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, 200
    except Exception as exc:
        current_app.logger.exception("submit_public_privacy_request error: %s", exc)
        err_msg = "Không thể tiếp nhận yêu cầu lúc này. Vui lòng thử lại sau hoặc nhắn Zalo 0899195660."
        res = jsonify({"ok": False, "success": False, "msg": err_msg, "message": err_msg})
        res.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return res, 400
