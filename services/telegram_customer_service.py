"""
Customer Telegram Order Bot Service (Phase 17B — Track 2D).

STRICT ISOLATION FROM ADMIN BOT:
- Bot token is read EXCLUSIVELY from `CUSTOMER_TELEGRAM_BOT_TOKEN` (NEVER falls back to `TELEGRAM_BOT_TOKEN`).
- Webhook secret is read EXCLUSIVELY from `CUSTOMER_TELEGRAM_WEBHOOK_SECRET`.
- 100% Serverless-safe: all conversational state is persisted in DB (`models.TelegramCustomerSession`),
  with zero in-memory session storage.
- All outgoing replies scrub internal partner brands (`autonhanh`, `tangtim`, `tikwm`).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import importlib
import json
import logging
import math
import os
import re
import secrets
import sys
import time
import urllib.parse
from datetime import timedelta

import requests
from sqlalchemy.exc import IntegrityError

from config_manager import config_manager
import models
from services.http_pool import pooled_get, pooled_post
from utils import (
    clean_mxh_link,
    format_currency_vnd,
    generate_order_id,
    now_gmt7,
    round_price_vnd,
)
from validation import (
    safe_float,
    safe_int,
    safe_str,
    validate_required_vn_zalo,
)

logger = logging.getLogger("telegram_customer_service")

WEBHOOK_PATH = "/api/telegram/customer-webhook"
DEFAULT_CUSTOMER_BOT_USERNAME = "huonglyai_bot"
DEFAULT_PUBLIC_BASE_URL = "https://dth206.vercel.app"

SETTING_KEY_BOT_TOKEN = "customer_telegram_bot_token"
SETTING_KEY_WEBHOOK_SECRET = "customer_telegram_webhook_secret"
SETTING_KEY_BOT_USERNAME = "customer_telegram_bot_username"
SETTING_KEY_WEBHOOK_STRICT = "customer_telegram_webhook_strict"
SETTING_KEY_WEBHOOK_INFO = "customer_telegram_webhook_info"

# Persistent state machine states
STATE_IDLE = "IDLE"
STATE_AWAITING_LQ_UID = "AWAITING_LQ_UID"
STATE_AWAITING_TIKTOK_LINK = "AWAITING_TIKTOK_LINK"
STATE_AWAITING_PACKAGE = "AWAITING_PACKAGE"
STATE_AWAITING_ZALO = "AWAITING_ZALO"

_PARTNER_BRAND_RE = re.compile(
    r"(?:autonhanh(?:\.com)?|tangtim(?:\.vn)?|tikwm(?:\.com)?)",
    re.IGNORECASE,
)

_TIKTOK_URL_RE = re.compile(
    r"https?://(?:www\.|m\.|vt\.|vm\.)?tiktok\.com/[^\s<>\"']+",
    re.IGNORECASE,
)

_TIKTOK_ALLOWED_HOSTS = frozenset({
    "tiktok.com",
    "www.tiktok.com",
    "m.tiktok.com",
    "vt.tiktok.com",
    "vm.tiktok.com",
})

_ORDER_LOOKUP_RE = re.compile(
    r"^#?((?:CARTB?|HL|CS|LK|TT|PR|GC)[A-Z0-9-]{4,18})$",
    re.IGNORECASE,
)

_STATUS_LABELS_VI = {
    "PENDING": "Chờ thanh toán",
    "WAITING_PAYMENT": "Chờ thanh toán",
    "PARTIAL_PAID": "Thanh toán 1 phần",
    "PAID": "Đã thanh toán — đang khởi chạy",
    "DISPATCHING": "Đang đẩy hệ thống",
    "PROCESSING": "Đang xử lý",
    "COMPLETED": "Hoàn thành",
    "DONE": "Hoàn thành",
    "SUCCESS": "Hoàn thành",
    "FAILED": "Cần hỗ trợ — liên hệ Admin",
    "EXPIRED": "Đã hết hạn",
    "CANCELLED": "Đã hủy",
}


# ==============================================================================
# 1. ISOLATED CONFIGURATION & SANITIZATION
# ==============================================================================


def _clean_bot_username(raw_val: str) -> str:
    raw = str(raw_val or "").strip()
    if not raw:
        return DEFAULT_CUSTOMER_BOT_USERNAME
    raw = re.sub(r"^https?://(?:t\.me|telegram\.me)/", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"^(?:t\.me|telegram\.me)/", "", raw, flags=re.IGNORECASE)
    raw = raw.split("?", 1)[0].split("/", 1)[0].strip().lstrip("@")
    cleaned = re.sub(r"[^A-Za-z0-9_]", "", raw)
    return cleaned or DEFAULT_CUSTOMER_BOT_USERNAME


def _is_masked_placeholder(val: str) -> bool:
    s = str(val or "").strip()
    if not s:
        return True
    return ("••" in s) or ("****" in s) or s.startswith("...")


def mask_bot_token(token: str) -> str:
    tok = str(token or "").strip()
    if not tok:
        return ""
    if len(tok) > 4:
        return f"••••••••{tok[-4:]}"
    return "••••••••"


def _scrub_token_text(text: str, token: str = "") -> str:
    out = str(text or "")
    tok = str(token or "").strip()
    if tok:
        out = out.replace(tok, "[REDACTED_TOKEN]")
    out = re.sub(r"/bot[0-9]{5,}:[A-Za-z0-9_-]{8,}/", "/bot[REDACTED_TOKEN]/", out)
    return out


def _read_db_settings_map(keys: tuple[str, ...], db=None) -> dict[str, str]:
    own_db = db is None
    sess = None
    try:
        sess = _new_session() if own_db else db
        rows = (
            sess.query(models.AppConfig)
            .filter(models.AppConfig.key.in_(list(keys)))
            .all()
        )
        return {str(r.key): str(r.value or "") for r in rows}
    except Exception:
        return {}
    finally:
        if own_db and sess is not None:
            try:
                sess.close()
            except Exception:
                pass


def _write_db_settings_map(updates: dict[str, str], db=None) -> None:
    if not updates:
        return
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        now_dt = now_gmt7()
        existing = {
            str(r.key): r
            for r in sess.query(models.AppConfig)
            .filter(models.AppConfig.key.in_(list(updates.keys())))
            .all()
        }
        for k, v in updates.items():
            key_str = str(k)[:64]
            val_str = str(v if v is not None else "")
            row = existing.get(key_str)
            if row is None:
                sess.add(models.AppConfig(key=key_str, value=val_str, updated_at=now_dt))
            else:
                row.value = val_str
                row.updated_at = now_dt
        sess.commit()
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def get_customer_bot_config(db=None) -> dict:
    """
    Unified Customer Bot configuration reader shared by Webhook, Auto Order Alert & Broadcast Sender.
    Priority: DB Setting (`models.AppConfig`) -> Environment Variable -> safe default (`huonglyai_bot`).
    NEVER falls back to Admin Bot (`TELEGRAM_BOT_TOKEN` / `TELEGRAM_WEBHOOK_SECRET`).
    """
    db_vals = _read_db_settings_map(
        (
            SETTING_KEY_BOT_TOKEN,
            SETTING_KEY_WEBHOOK_SECRET,
            SETTING_KEY_BOT_USERNAME,
            SETTING_KEY_WEBHOOK_STRICT,
        ),
        db=db,
    )

    db_tok = str(db_vals.get(SETTING_KEY_BOT_TOKEN) or "").strip()
    env_tok = str(os.environ.get("CUSTOMER_TELEGRAM_BOT_TOKEN") or "").strip()
    if db_tok and not _is_masked_placeholder(db_tok):
        token = db_tok
        token_source = "db"
    elif env_tok and not _is_masked_placeholder(env_tok):
        token = env_tok
        token_source = "env"
    else:
        token = ""
        token_source = ""

    db_sec = str(db_vals.get(SETTING_KEY_WEBHOOK_SECRET) or "").strip()
    env_sec = str(os.environ.get("CUSTOMER_TELEGRAM_WEBHOOK_SECRET") or "").strip()
    if db_sec and not _is_masked_placeholder(db_sec):
        webhook_secret = db_sec
        secret_source = "db"
    elif env_sec and not _is_masked_placeholder(env_sec):
        webhook_secret = env_sec
        secret_source = "env"
    else:
        webhook_secret = ""
        secret_source = ""

    db_user = str(db_vals.get(SETTING_KEY_BOT_USERNAME) or "").strip()
    env_user = str(os.environ.get("CUSTOMER_TELEGRAM_BOT_USERNAME") or "").strip()
    bot_username = _clean_bot_username(db_user or env_user or DEFAULT_CUSTOMER_BOT_USERNAME)

    webhook_strict = str(db_vals.get(SETTING_KEY_WEBHOOK_STRICT) or "").strip() in ("1", "true", "True", "yes")

    return {
        "token": token,
        "token_source": token_source,
        "token_masked": mask_bot_token(token),
        "has_token": bool(token),
        "webhook_secret": webhook_secret,
        "secret_source": secret_source,
        "has_webhook_secret": bool(webhook_secret),
        "webhook_strict": webhook_strict,
        "bot_username": bot_username,
        "webhook_path": WEBHOOK_PATH,
    }


def _get_customer_bot_token(db=None) -> str:
    """Read token via unified get_customer_bot_config() (NEVER fallback to TELEGRAM_BOT_TOKEN)."""
    return get_customer_bot_config(db=db)["token"]


def _get_customer_webhook_secret(db=None) -> str:
    """Read webhook secret via unified get_customer_bot_config()."""
    return get_customer_bot_config(db=db)["webhook_secret"]


def get_customer_bot_username(db=None) -> str:
    """Read public Customer Bot username via get_customer_bot_config() (default: huonglyai_bot)."""
    return get_customer_bot_config(db=db)["bot_username"]


def _get_deeplink_signing_secret() -> bytes:
    raw = (
        str(os.environ.get("SECRET_KEY") or "").strip()
        or str(os.environ.get("FLASK_SECRET_KEY") or "").strip()
        or "dth_customer_tg_deeplink_secret_v1"
    )
    return raw.encode("utf-8")


def _compute_order_hmac8(order_code: str) -> str:
    clean_code = re.sub(r"[^A-Za-z0-9_-]", "", str(order_code or "").strip().lstrip("#")).upper()
    digest = hmac.new(_get_deeplink_signing_secret(), clean_code.encode("utf-8"), hashlib.sha256).hexdigest()
    return digest[:8]


def build_telegram_order_start_param(order_code: str) -> str:
    """Build signed Telegram ?start= payload (`ord_<order_code>_<hmac8>`, strictly <= 64 chars)."""
    clean_code = re.sub(r"[^A-Za-z0-9_-]", "", str(order_code or "").strip().lstrip("#")).upper()
    if not clean_code:
        return "web"
    # Telegram start payload hard limit is 64 chars: "ord_" (4) + code (<=51) + "_" (1) + hmac8 (8) = 64
    clean_code = clean_code[:51]
    sig8 = _compute_order_hmac8(clean_code)
    return f"ord_{clean_code}_{sig8}"


def build_telegram_order_deeplink(order_code: str = "") -> str:
    """Build 1-tap signed Telegram deep-link URL to @huonglyai_bot (or configured bot_username)."""
    bot_username = get_customer_bot_username()
    param = build_telegram_order_start_param(order_code) if str(order_code or "").strip() else "web"
    return f"https://t.me/{bot_username}?start={param}"


def verify_telegram_order_start_param(start_param: str) -> tuple[bool, str]:
    """Verify `ord_<order_code>_<hmac8>` via constant-time HMAC comparison."""
    raw = str(start_param or "").strip()
    if not raw.lower().startswith("ord_"):
        return False, ""
    body = raw[4:]
    if "_" not in body:
        return False, ""
    code_part, provided_sig = body.rsplit("_", 1)
    clean_code = re.sub(r"[^A-Za-z0-9_-]", "", code_part).upper()
    sig_clean = provided_sig.strip().lower()
    if not clean_code or len(sig_clean) != 8 or not re.fullmatch(r"[0-9a-f]{8}", sig_clean):
        return False, ""
    expected = _compute_order_hmac8(clean_code).lower()
    if not hmac.compare_digest(sig_clean.encode("ascii"), expected.encode("ascii")):
        return False, ""
    return True, clean_code


def get_customer_bot_status(db=None) -> dict:
    """Return safe configuration status for Customer Bot without ever exposing token/secret values."""
    cfg = get_customer_bot_config(db=db)
    return {
        "configured": bool(cfg["has_token"] and cfg["has_webhook_secret"]),
        "has_token": bool(cfg["has_token"]),
        "has_webhook_secret": bool(cfg["has_webhook_secret"]),
        "webhook_path": WEBHOOK_PATH,
    }


def _resolve_customer_webhook_url() -> str:
    env_pub = str(os.environ.get("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    base = env_pub if env_pub.startswith("https://") else DEFAULT_PUBLIC_BASE_URL
    return f"{base}{WEBHOOK_PATH}"


def get_customer_bot_admin_status(db=None) -> dict:
    """Return rich non-secret status for Admin Broadcast & Settings UI."""
    cfg = get_customer_bot_config(db=db)
    db_vals = _read_db_settings_map((SETTING_KEY_WEBHOOK_INFO,), db=db)
    webhook_info = {}
    raw_info = str(db_vals.get(SETTING_KEY_WEBHOOK_INFO) or "").strip()
    if raw_info:
        try:
            parsed = json.loads(raw_info)
            if isinstance(parsed, dict):
                webhook_info = parsed
        except Exception:
            webhook_info = {}
    expected_url = _resolve_customer_webhook_url()
    wh_url = str(webhook_info.get("url") or "").strip()
    last_err = str(webhook_info.get("last_error_message") or "").strip()
    return {
        "configured": bool(cfg["has_token"] and cfg["has_webhook_secret"]),
        "has_token": bool(cfg["has_token"]),
        "has_webhook_secret": bool(cfg["has_webhook_secret"]),
        "webhook_strict": bool(cfg["webhook_strict"]),
        "webhook_path": WEBHOOK_PATH,
        "expected_url": expected_url,
        "webhook_url": wh_url,
        "url_matches": bool(wh_url and wh_url == expected_url),
        "bot_username": cfg["bot_username"],
        "token_masked": cfg["token_masked"],
        "token_source": cfg["token_source"],
        "secret_source": cfg["secret_source"],
        "last_error_message": last_err,
        "pending_update_count": int(webhook_info.get("pending_update_count") or 0),
        "synced_at": str(webhook_info.get("synced_at") or ""),
        "webhook_info": webhook_info,
    }


def _call_telegram_bot_method_with_retry(
    token: str,
    method: str,
    payload: dict | None = None,
    use_get: bool = False,
    http_get=None,
    http_post=None,
    timeout: float = 10.0,
) -> tuple[bool, int, dict, str]:
    """Call Telegram Bot API method with automatic retry on HTTP 429 retry_after."""
    url = f"https://api.telegram.org/bot{token}/{method.lstrip('/')}"
    last_code = 0
    last_body: dict = {}
    last_err = ""

    for attempt in range(2):
        try:
            if use_get:
                if callable(http_get):
                    resp = http_get(url, timeout=timeout)
                else:
                    resp = pooled_get(url, requests_mod=requests, timeout=timeout)
            else:
                if callable(http_post):
                    resp = http_post(url, json=(payload or {}), timeout=timeout)
                else:
                    resp = pooled_post(url, json=(payload or {}), requests_mod=requests, timeout=timeout)
        except Exception as exc:
            return False, 0, {}, _scrub_token_text(f"Lỗi kết nối Telegram: {exc}", token)

        status_code = int(getattr(resp, "status_code", 0) or 0)
        try:
            body = resp.json() if hasattr(resp, "json") else {}
            if not isinstance(body, dict):
                body = {}
        except Exception:
            body = {}

        if status_code == 200 and body.get("ok") is True:
            return True, 200, body, ""

        effective_code = int(body.get("error_code") or status_code or 0)
        err_desc = _scrub_token_text(
            str(body.get("description") or f"Telegram API HTTP {status_code}"),
            token,
        )

        if effective_code == 429 and attempt == 0:
            params = body.get("parameters") if isinstance(body.get("parameters"), dict) else {}
            try:
                ra = float(params.get("retry_after") or 1.2)
            except (TypeError, ValueError):
                ra = 1.2
            if ra <= 5.0:
                time.sleep(max(1.2, ra))
                last_code, last_body, last_err = effective_code, body, err_desc
                continue
            return False, 429, body, f"Telegram giới hạn tốc độ (retry_after={int(ra)}s)."

        return False, effective_code, body, err_desc

    return False, last_code, last_body, last_err


def sync_customer_bot_webhook(
    bot_token: str = "",
    bot_username: str = "",
    db=None,
    http_get=None,
    http_post=None,
) -> dict:
    """
    1-Click Customer Bot Webhook Sync:
    1. Resolve token (supplied plaintext -> DB Setting -> CUSTOMER_TELEGRAM_BOT_TOKEN env).
    2. Call `getMe` to validate token & resolve actual bot username.
    3. Save token (if supplied), real username, and generated/existing webhook_secret in DB Setting.
    4. Call `setWebhook` targeting `https://dth206.vercel.app/api/telegram/customer-webhook` with `secret_token`
       (auto-waiting 1.2s+ and retrying on 429 retry_after).
    5. Enable strict secret verification (`customer_telegram_webhook_strict = "1"`) & call `getWebhookInfo`.
    """
    cur_cfg = get_customer_bot_config(db=db)
    raw_input_token = str(bot_token or "").strip()
    using_new_token = bool(raw_input_token and not _is_masked_placeholder(raw_input_token))
    token = raw_input_token if using_new_token else cur_cfg["token"]

    if not token:
        return {
            "ok": False,
            "success": False,
            "error": "missing_token",
            "status_code": 400,
            "msg": "Chưa có Bot Token khách hàng. Hãy nhập Token từ @BotFather hoặc khai báo CUSTOMER_TELEGRAM_BOT_TOKEN.",
        }

    ok_me, code_me, body_me, err_me = _call_telegram_bot_method_with_retry(
        token=token,
        method="getMe",
        use_get=True,
        http_get=http_get,
        http_post=http_post,
        timeout=10.0,
    )
    if not ok_me:
        return {
            "ok": False,
            "success": False,
            "error": "get_me_failed",
            "status_code": 400 if code_me != 429 else 429,
            "msg": f"Không thể xác thực Token Bot (getMe): {err_me}",
        }

    me_res = body_me.get("result") if isinstance(body_me.get("result"), dict) else {}
    real_username = _clean_bot_username(
        me_res.get("username") or bot_username or cur_cfg["bot_username"]
    )

    webhook_secret = cur_cfg["webhook_secret"] or secrets.token_urlsafe(32)
    webhook_url = _resolve_customer_webhook_url()

    ok_set, code_set, _body_set, err_set = _call_telegram_bot_method_with_retry(
        token=token,
        method="setWebhook",
        payload={
            "url": webhook_url,
            "secret_token": webhook_secret,
            "allowed_updates": ["message", "edited_message", "callback_query"],
            "drop_pending_updates": False,
        },
        use_get=False,
        http_get=http_get,
        http_post=http_post,
        timeout=10.0,
    )
    if not ok_set:
        return {
            "ok": False,
            "success": False,
            "error": "set_webhook_failed",
            "status_code": 400 if code_set != 429 else 429,
            "webhook_url": webhook_url,
            "bot_username": real_username,
            "msg": f"Gọi setWebhook thất bại: {err_set}",
        }

    ok_info, _code_info, body_info, err_info = _call_telegram_bot_method_with_retry(
        token=token,
        method="getWebhookInfo",
        use_get=True,
        http_get=http_get,
        http_post=http_post,
        timeout=10.0,
    )
    wh_res = body_info.get("result") if ok_info and isinstance(body_info.get("result"), dict) else {}
    actual_url = str(wh_res.get("url") or webhook_url).strip()
    pending_cnt = int(wh_res.get("pending_update_count") or 0)
    last_err_msg = str(wh_res.get("last_error_message") or "").strip()
    synced_at = models.format_datetime_vn(now_gmt7()) or now_gmt7().strftime("%Y-%m-%d %H:%M:%S")

    info_snapshot = {
        "url": actual_url,
        "expected_url": webhook_url,
        "bot_username": real_username,
        "pending_update_count": pending_cnt,
        "last_error_message": last_err_msg,
        "synced_at": synced_at,
    }
    db_updates = {
        SETTING_KEY_BOT_USERNAME: real_username,
        SETTING_KEY_WEBHOOK_SECRET: webhook_secret,
        SETTING_KEY_WEBHOOK_STRICT: "1",
        SETTING_KEY_WEBHOOK_INFO: json.dumps(info_snapshot, ensure_ascii=False),
    }
    if using_new_token:
        db_updates[SETTING_KEY_BOT_TOKEN] = token
    _write_db_settings_map(db_updates, db=db)

    url_matches = (actual_url == webhook_url)
    url_status = "URL chuẩn" if url_matches else f"URL thực tế: {actual_url}"
    err_label = last_err_msg if last_err_msg else "Không có"
    status_text = f"Đã kết nối @{real_username} • {url_status} • Lỗi gần nhất: {err_label}"

    return {
        "ok": True,
        "success": True,
        "configured": True,
        "has_token": True,
        "has_webhook_secret": True,
        "webhook_strict": True,
        "token_masked": mask_bot_token(token),
        "token_source": "db" if using_new_token else (cur_cfg["token_source"] or "env"),
        "bot_username": real_username,
        "webhook_path": WEBHOOK_PATH,
        "webhook_url": actual_url,
        "expected_url": webhook_url,
        "url_matches": url_matches,
        "pending_update_count": pending_cnt,
        "last_error_message": last_err_msg,
        "synced_at": synced_at,
        "status_text": status_text,
        "msg": status_text if ok_info else f"Đã nối Webhook @{real_username} (getWebhookInfo: {err_info})",
    }


def _scrub_partner_brands(text: str) -> str:
    raw = str(text or "")
    if not raw:
        return ""
    return _PARTNER_BRAND_RE.sub("DTH", raw)


def _esc(val) -> str:
    return html.escape(_scrub_partner_brands(str(val if val is not None else "")))


def _new_session():
    factory = getattr(models.SessionLocal, "session_factory", None)
    if callable(factory):
        return factory()
    return models.SessionLocal()


# ==============================================================================
# 2. TELEGRAM BOT API CLIENT (POOLED, ISOLATED TOKEN)
# ==============================================================================


def send_customer_message(
    chat_id: str,
    text: str,
    reply_markup: dict | None = None,
    parse_mode: str = "HTML",
    timeout: float = 8.0,
) -> tuple[bool, str]:
    token = _get_customer_bot_token()
    if not token:
        return False, "CUSTOMER_TELEGRAM_BOT_TOKEN is not configured."

    safe_text = _scrub_partner_brands(text)[:4096]
    payload: dict = {
        "chat_id": str(chat_id),
        "text": safe_text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    if isinstance(reply_markup, dict) and reply_markup:
        payload["reply_markup"] = reply_markup

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = pooled_post(url, json=payload, requests_mod=requests, timeout=timeout)
        if resp.status_code == 200:
            data = resp.json() if resp.content else {}
            if isinstance(data, dict) and data.get("ok"):
                return True, "ok"
            return False, str((data or {}).get("description") or "Telegram sendMessage returned not-ok")
        return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        logger.warning("[customer_bot sendMessage error] chat=%s: %s", chat_id, exc)
        return False, str(exc)


def send_customer_photo(
    chat_id: str,
    photo: str,
    caption: str = "",
    reply_markup: dict | None = None,
    parse_mode: str = "HTML",
) -> tuple[bool, str]:
    """
    Send VietQR photo directly into Telegram chat (`sendPhoto`).
    Supports both base64 data URIs (`data:image/png;base64,...`) via multipart upload
    and HTTPS image URLs (`https://img.vietqr.io/...`).
    """
    token = _get_customer_bot_token()
    if not token:
        return False, "CUSTOMER_TELEGRAM_BOT_TOKEN is not configured."

    safe_caption = _scrub_partner_brands(caption)[:1024]
    raw_photo = str(photo or "").strip()
    if not raw_photo:
        return False, "Empty photo payload."

    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    try:
        if raw_photo.startswith("data:image/"):
            header, _, b64_part = raw_photo.partition(",")
            if not b64_part:
                return False, "Invalid data URI photo."
            img_bytes = base64.b64decode(b64_part)
            form_data: dict = {
                "chat_id": str(chat_id),
                "caption": safe_caption,
                "parse_mode": parse_mode,
            }
            if isinstance(reply_markup, dict) and reply_markup:
                form_data["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
            resp = pooled_post(
                url,
                data=form_data,
                files={"photo": ("vietqr.png", img_bytes, "image/png")},
                requests_mod=requests,
                timeout=10,
            )
        else:
            payload: dict = {
                "chat_id": str(chat_id),
                "photo": raw_photo,
                "caption": safe_caption,
                "parse_mode": parse_mode,
            }
            if isinstance(reply_markup, dict) and reply_markup:
                payload["reply_markup"] = reply_markup
            resp = pooled_post(url, json=payload, requests_mod=requests, timeout=10)

        if resp.status_code == 200:
            data = resp.json() if resp.content else {}
            if isinstance(data, dict) and data.get("ok"):
                return True, "ok"
            return False, str((data or {}).get("description") or "Telegram sendPhoto returned not-ok")
        return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        logger.warning("[customer_bot sendPhoto error] chat=%s: %s", chat_id, exc)
        return False, str(exc)


def answer_callback_query(callback_query_id: str, text: str = "") -> bool:
    token = _get_customer_bot_token()
    cb_id = str(callback_query_id or "").strip()
    if not token or not cb_id:
        return False
    url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
    payload = {"callback_query_id": cb_id}
    if text:
        payload["text"] = _scrub_partner_brands(text)[:200]
    try:
        resp = pooled_post(url, json=payload, requests_mod=requests, timeout=5)
        return resp.status_code == 200
    except Exception:
        return False


# ==============================================================================
# 3. PERSISTENT DB SESSION HELPERS
# ==============================================================================


def _get_or_create_customer_session(db, chat_id: str) -> models.TelegramCustomerSession:
    cid = str(chat_id).strip()[:64]
    row = (
        db.query(models.TelegramCustomerSession)
        .filter(models.TelegramCustomerSession.chat_id == cid)
        .first()
    )
    if row is not None:
        return row
    row = models.TelegramCustomerSession(
        chat_id=cid,
        state=STATE_IDLE,
        draft_json="{}",
        zalo_phone="",
        updated_at=now_gmt7(),
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
        db.commit()
        return row
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(models.TelegramCustomerSession)
            .filter(models.TelegramCustomerSession.chat_id == cid)
            .first()
        )
        if existing is not None:
            return existing
        raise


def _update_customer_session(
    db,
    sess_row: models.TelegramCustomerSession,
    state: str,
    draft: dict | None = None,
    zalo_phone: str | None = None,
) -> None:
    sess_row.state = str(state or STATE_IDLE)[:48]
    if draft is not None:
        sess_row.set_draft(draft)
    if zalo_phone is not None:
        sess_row.zalo_phone = str(zalo_phone or "").strip()[:32]
    sess_row.updated_at = now_gmt7()
    db.commit()


def _extract_telegram_user_profile(obj: dict | None, fallback_chat: dict | None = None) -> tuple[str, str]:
    """Extract clean `(username, first_name)` from a Telegram message or callback_query payload."""
    from_obj = obj.get("from") if isinstance(obj, dict) and isinstance(obj.get("from"), dict) else {}
    chat_obj = fallback_chat if isinstance(fallback_chat, dict) else {}
    username = str(from_obj.get("username") or chat_obj.get("username") or "").strip().lstrip("@")[:80]
    first_name = str(from_obj.get("first_name") or chat_obj.get("first_name") or "").strip()[:120]
    return username, first_name


def _sync_broadcast_subscriber_safe(
    chat_id: str,
    username: str = "",
    first_name: str = "",
    zalo_phone: str = "",
    db=None,
    force_subscribe: bool = False,
) -> dict | None:
    """Safely register/update `TelegramSubscriber` (never breaks main customer bot flow)."""
    try:
        from services.telegram_broadcast_service import register_or_update_subscriber

        res = register_or_update_subscriber(
            chat_id=chat_id,
            username=username,
            first_name=first_name,
            zalo_phone=zalo_phone,
            db=db,
        )
        if force_subscribe:
            from services.telegram_broadcast_service import set_subscriber_mute_status
            res = set_subscriber_mute_status(chat_id=chat_id, mute=False, db=db) or res
        return res
    except Exception as exc:
        logger.warning("[customer_bot subscriber sync warning] chat=%s: %s", chat_id, exc)
        return None


def _normalize_zalo_digits(raw_phone: str) -> str:
    digits = re.sub(r"\D+", "", str(raw_phone or ""))
    if digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    return digits[:32]


def notify_customer_order_status(
    order,
    event_type: str = "PAID",
    extra_info: dict | None = None,
    db=None,
) -> dict:
    """
    Safely push instant order status alert to linked Telegram customers (`timeout=3s`, zero partner leaks).
    Triggers cleanly on:
      - `PAID` / `PAYMENT_CONFIRMED` : Payment matched & order processing started
      - `COMPLETED` / `DONE`         : Order completed
      - `VOUCHER_REFUND`             : Order refunded to discount voucher
    Silently no-ops if Customer Bot token is unconfigured.
    """
    own_db = db is None
    sess = None
    try:
        sess = _new_session() if own_db else db
        bot_token = get_customer_bot_config(db=sess)["token"]
        if not bot_token:
            return {"ok": True, "sent": 0, "skipped": True, "reason": "token_not_configured"}

        if order is None:
            return {"ok": True, "sent": 0, "skipped": True, "reason": "empty_order"}

        if isinstance(order, dict):
            oid = str(order.get("order_id") or order.get("order_code") or order.get("batch_code") or "").strip().upper()
            raw_zalo = str(order.get("zalo") or order.get("zalo_phone") or "").strip()
            pkg_name = str(order.get("package_name") or order.get("service_name") or order.get("service_type") or "Dịch vụ DTHub").strip()
            amount = safe_int(order.get("amount") or order.get("total_amount"), default=0, min_v=0)
            direct_chat_id = str(order.get("customer_tg_chat_id") or order.get("telegram_chat_id") or "").strip()
        else:
            oid = str(getattr(order, "order_id", None) or getattr(order, "batch_code", None) or "").strip().upper()
            raw_zalo = str(getattr(order, "zalo", None) or "").strip()
            pkg_name = str(
                getattr(order, "package_name", None)
                or getattr(order, "service_type", None)
                or "Dịch vụ DTHub"
            ).strip()
            amount = safe_int(
                getattr(order, "amount", None) or getattr(order, "total_amount", None),
                default=0,
                min_v=0,
            )
            direct_chat_id = ""
            if hasattr(order, "get_extra"):
                try:
                    direct_chat_id = str(
                        order.get_extra("customer_tg_chat_id") or order.get_extra("telegram_chat_id") or ""
                    ).strip()
                except Exception:
                    direct_chat_id = ""

        clean_zalo = _normalize_zalo_digits(raw_zalo)
        if not clean_zalo and not direct_chat_id:
            return {"ok": True, "sent": 0, "skipped": True, "reason": "no_recipient_key"}

        ev = str(event_type or "PAID").strip().upper()
        info = extra_info if isinstance(extra_info, dict) else {}
        safe_oid = _esc(oid or "DTH")
        safe_pkg = _esc(pkg_name)
        amt_str = _esc(format_currency_vnd(amount)) if amount > 0 else ""

        if ev in ("COMPLETED", "DONE", "SUCCESS"):
            lines = [
                f"<b>Đơn hàng #{safe_oid} đã hoàn tất!</b>",
                f"• Dịch vụ: <b>{safe_pkg}</b>",
            ]
            if amt_str:
                lines.append(f"• Giá trị: <b>{amt_str}</b>")
            lines.append("• Trạng thái: <b>Hoàn thành</b>")
            lines.append("\nCảm ơn bạn đã tin tưởng DTHub. Bấm nút bên dưới nếu cần kiểm tra chi tiết hoặc đặt thêm đơn:")
        elif ev in ("VOUCHER_REFUND", "REFUND_VOUCHER", "REFUNDED"):
            v_code = str(info.get("code") or info.get("voucher_code") or "").strip().upper()
            v_amt = safe_int(info.get("amount") or info.get("refund_amount"), default=amount, min_v=0)
            lines = [
                f"<b>Đơn hàng #{safe_oid} đã được hoàn mã Voucher!</b>",
                f"• Dịch vụ: <b>{safe_pkg}</b>",
            ]
            if v_code:
                lines.append(f"• Mã Voucher: <code>{_esc(v_code)}</code>")
            if v_amt > 0:
                lines.append(f"• Giá trị hoàn: <b>{_esc(format_currency_vnd(v_amt))}</b>")
            lines.append("\nBạn có thể nhập mã Voucher này ở lần đặt tiếp theo trên DTHub để được trừ tiền ngay!")
        else:
            lines = [
                f"<b>Đã nhận thanh toán đơn #{safe_oid}!</b>",
                f"• Dịch vụ: <b>{safe_pkg}</b>",
            ]
            if amt_str:
                lines.append(f"• Số tiền: <b>{amt_str}</b>")
            lines.append("• Trạng thái: <b>Đã khớp chuyển khoản — hệ thống đang tự động chạy</b>")
            lines.append("\nDTHub sẽ nhắn ngay cho bạn khi đơn hoàn tất!")

        msg_text = "\n".join(lines)
        public_base = str(os.environ.get("PUBLIC_BASE_URL") or "https://dth206.vercel.app").strip().rstrip("/")
        track_url = f"{public_base}/track/{urllib.parse.quote(oid)}" if oid else public_base
        kb = {
            "inline_keyboard": [
                [{"text": "Xem chi tiết đơn trên DTHub", "url": track_url}],
                [{"text": "Đặt thêm dịch vụ nhanh", "callback_data": "menu:cancel"}],
            ]
        }

        sent_count = 0
        try:
            target_subs: dict[str, models.TelegramSubscriber | None] = {}
            if clean_zalo:
                rows = (
                    sess.query(models.TelegramSubscriber)
                    .filter(
                        models.TelegramSubscriber.zalo_phone == clean_zalo,
                        models.TelegramSubscriber.is_blocked == False,  # noqa: E712
                    )
                    .all()
                )
                for row in rows:
                    cid = str(row.chat_id or "").strip()
                    if cid:
                        target_subs[cid] = row

            if direct_chat_id and direct_chat_id not in target_subs:
                direct_row = (
                    sess.query(models.TelegramSubscriber)
                    .filter(models.TelegramSubscriber.chat_id == direct_chat_id)
                    .first()
                )
                if direct_row is None or not bool(direct_row.is_blocked):
                    target_subs[direct_chat_id] = direct_row

            for cid, sub_row in target_subs.items():
                ok_send, err_send = send_customer_message(
                    cid,
                    msg_text,
                    reply_markup=kb,
                    timeout=3.0,
                )
                if ok_send:
                    sent_count += 1
                    if sub_row is not None:
                        sub_row.last_active_at = now_gmt7()
                elif "403" in str(err_send or "") or "blocked" in str(err_send or "").lower():
                    if sub_row is not None:
                        sub_row.is_blocked = True
            if target_subs:
                sess.commit()
        except Exception as db_exc:
            try:
                sess.rollback()
            except Exception:
                pass
            logger.warning("[notify_customer_order_status db warning] order=%s: %s", oid, db_exc)

        return {"ok": True, "sent": sent_count, "event_type": ev, "order_id": oid}
    except Exception as exc:
        logger.warning("[notify_customer_order_status error] %s", exc)
        return {"ok": False, "sent": 0, "error": str(exc)}
    finally:
        if own_db and sess is not None:
            try:
                sess.close()
            except Exception:
                pass


def _handle_subscriber_mute_toggle(db, chat_id: str, mute: bool) -> dict:
    """Handle `/mute`, `sub:mute`, `/unmute`, `sub:unmute` for Customer Broadcast opt-in/out."""
    is_mute = bool(mute)
    sub_info = None
    try:
        from services.telegram_broadcast_service import set_subscriber_mute_status

        sub_info = set_subscriber_mute_status(chat_id=chat_id, mute=is_mute, db=db)
    except Exception as exc:
        logger.warning("[customer_bot mute toggle warning] chat=%s mute=%s: %s", chat_id, is_mute, exc)

    if is_mute:
        msg = (
            "<b>Đã tắt nhận tin khuyến mãi &amp; ưu đãi.</b>\n"
            "Bạn vẫn có thể tra cứu đơn hàng hoặc đặt dịch vụ tự động 24/7 tại đây.\n"
            "Nếu muốn nhận lại Giftcode &amp; Flash Sale, hãy bấm nút bên dưới hoặc gửi lệnh <code>/unmute</code>."
        )
        kb = {
            "inline_keyboard": [
                [{"text": "Bật lại nhận tin khuyến mãi", "callback_data": "sub:unmute"}],
                [{"text": "Quay lại Menu chính", "callback_data": "menu:cancel"}],
            ]
        }
        send_customer_message(chat_id, msg, reply_markup=kb)
        return {
            "action": "subscriber_muted",
            "is_subscribed": False,
            "subscriber": sub_info,
        }

    msg = (
        "<b>Đã bật lại thông báo ưu đãi &amp; khuyến mãi DTH Services!</b>\n"
        "Bạn sẽ nhận được Giftcode, Flash Sale và cập nhật mới nhất sớm nhất.\n"
        "Gửi <code>/mute</code> bất cứ lúc nào nếu bạn muốn tạm tắt."
    )
    kb = {
        "inline_keyboard": [
            [{"text": "Tắt nhận tin khuyến mãi", "callback_data": "sub:mute"}],
            [{"text": "Menu đặt đơn chính", "callback_data": "menu:cancel"}],
        ]
    }
    send_customer_message(chat_id, msg, reply_markup=kb)
    return {
        "action": "subscriber_unmuted",
        "is_subscribed": True,
        "subscriber": sub_info,
    }


# ==============================================================================
# 4. CATALOG, FIREWALL & VIETQR HELPERS
# ==============================================================================


def _main_menu_keyboard() -> dict:
    public_base = str(os.environ.get("PUBLIC_BASE_URL") or DEFAULT_PUBLIC_BASE_URL).strip().rstrip("/")
    return {
        "inline_keyboard": [
            [{"text": "🔥 Đặt Đơn Nhanh (TikTok)", "callback_data": "menu:tiktok"}],
            [{"text": "🔍 Kiểm Tra UID Liên Quân", "callback_data": "menu:lq_uid"}],
            [{"text": "🎁 Nhận GiftCode Trên Web", "url": f"{public_base}/?tab=giftcode"}],
            [{"text": "💬 Hỗ trợ & Tra cứu đơn", "callback_data": "menu:support"}],
            [{"text": "🔕 Tắt Thông Báo KM", "callback_data": "sub:mute"}],
        ]
    }


def _cancel_keyboard() -> dict:
    return {
        "inline_keyboard": [
            [{"text": "Hủy & Quay lại Menu chính", "callback_data": "menu:cancel"}],
        ]
    }


def _check_firewall_safe(phone: str = "", target: str = "", db=None) -> tuple[bool, str]:
    fw_mod = sys.modules.get("services.firewall_service")
    if fw_mod is None:
        try:
            fw_mod = importlib.import_module("services.firewall_service")
        except Exception:
            fw_mod = None
    check_fn = getattr(fw_mod, "check_firewall_block", None) if fw_mod is not None else None
    if callable(check_fn):
        try:
            blocked, reason, _rule = check_fn(ip="", phone=phone, target=target, db=db)
            if blocked:
                return True, _scrub_partner_brands(reason or "Yêu cầu bị chặn bởi tường lửa hệ thống.")
        except Exception as exc:
            logger.warning("[customer_bot firewall warning] %s", exc)

    is_bl, bl_reason = models.is_blacklisted(ip="", phone=phone)
    if is_bl:
        return True, _scrub_partner_brands(bl_reason or "Tài khoản đang bị hạn chế đặt đơn.")
    return False, ""


def _extract_tiktok_url(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    m = _TIKTOK_URL_RE.search(raw)
    if not m:
        return ""
    candidate = m.group(0).rstrip(".,);!?'\"")
    try:
        parsed = urllib.parse.urlparse(candidate)
    except Exception:
        return ""
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if host not in _TIKTOK_ALLOWED_HOSTS:
        return ""
    cleaned = clean_mxh_link(candidate)
    return cleaned or candidate


def _load_tiktok_packages_for_bot(limit: int = 6) -> list[dict]:
    """Load active TikTok MXH packages from live config (with clean fallback catalog, 0 partner brand)."""
    cfg = config_manager.load_config() or {}
    raw_sources = []
    if isinstance(cfg.get("featured_packages"), list):
        raw_sources.extend(cfg.get("featured_packages"))
    if isinstance(cfg.get("services"), list):
        raw_sources.extend(cfg.get("services"))

    margin_pct = safe_float((cfg.get("tangtim") or {}).get("margin_percent", 50), default=50.0, min_v=0.0, max_v=1000.0)
    usd_rate = safe_float((cfg.get("tangtim") or {}).get("usd_rate", 25500), default=25500.0, min_v=1000.0)

    seen_ids = set()
    packages: list[dict] = []
    for svc in raw_sources:
        if not isinstance(svc, dict):
            continue
        if svc.get("active", True) is False or svc.get("is_maintenance") is True:
            continue
        sid = safe_str(svc.get("service_id") or svc.get("service"), max_len=64)
        if not sid or sid in seen_ids:
            continue

        haystack = " ".join([
            str(svc.get("platform") or ""),
            str(svc.get("category") or ""),
            str(svc.get("name") or ""),
        ]).lower()
        if "tiktok" not in haystack:
            continue

        qty = safe_int(svc.get("default_qty") or svc.get("min") or 1000, default=1000, min_v=10, max_v=1_000_000)
        unit_p = safe_float(svc.get("price_per_unit") or svc.get("unit_price"), default=0.0, min_v=0.0)
        if unit_p <= 0 and svc.get("price"):
            unit_p = safe_float(svc.get("price"), default=0.0, min_v=0.0) / max(1, qty)
        if unit_p <= 0 and svc.get("base_price"):
            unit_p = safe_float(svc.get("base_price"), default=0.0, min_v=0.0) * (1.0 + margin_pct / 100.0)
        if unit_p <= 0 and svc.get("rate"):
            unit_p = safe_float(svc.get("rate"), default=0.0, min_v=0.0) * usd_rate / 1000.0 * (1.0 + margin_pct / 100.0)
        if unit_p <= 0:
            continue

        amount = max(2000, round_price_vnd(qty * unit_p, 1000))
        base_unit_cost = safe_float(svc.get("base_price") or svc.get("cost_price"), default=0.0, min_v=0.0)
        cost_amount = int(round(qty * base_unit_cost)) if base_unit_cost > 0 else 0

        raw_name = _scrub_partner_brands(safe_str(svc.get("name") or f"Gói TikTok #{sid}", max_len=120))
        clean_name = re.sub(
            r"^\s*\[\s*\d+(?:[.,]\d+)?\s*(?:đ|d|vnd|xu)?\s*(?:/\s*(?:lượt|luot|1k|1000|unit)?)?\s*\]\s*",
            "",
            raw_name,
            flags=re.IGNORECASE,
        ).strip() or f"Tương tác TikTok #{sid}"

        seen_ids.add(sid)
        packages.append({
            "service_type": "mxh",
            "package_id": sid,
            "package_type": "tiktok",
            "package_name": f"{clean_name} ({qty:,})",
            "short_label": f"{clean_name[:34]} ({qty:,})",
            "quantity": qty,
            "amount": int(amount),
            "cost_amount": int(cost_amount),
        })
        if len(packages) >= limit:
            break

    if not packages:
        packages = [
            {
                "service_type": "mxh",
                "package_id": "tt_like_1000",
                "package_type": "tiktok",
                "package_name": "Tăng 1.000 Tim TikTok Nhanh",
                "short_label": "1.000 Tim TikTok",
                "quantity": 1000,
                "amount": 15000,
                "cost_amount": 0,
            },
            {
                "service_type": "mxh",
                "package_id": "tt_view_5000",
                "package_type": "tiktok",
                "package_name": "Tăng 5.000 View TikTok Siêu Tốc",
                "short_label": "5.000 View TikTok",
                "quantity": 5000,
                "amount": 10000,
                "cost_amount": 0,
            },
            {
                "service_type": "mxh",
                "package_id": "tt_follow_500",
                "package_type": "tiktok",
                "package_name": "Tăng 500 Follow TikTok Thật",
                "short_label": "500 Follow TikTok",
                "quantity": 500,
                "amount": 25000,
                "cost_amount": 0,
            },
        ]
    return packages


def _build_hotlike_bot_packages() -> list[dict]:
    cfg = config_manager.load_config() or {}
    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}

    def _calc_hl(service_key: str, qty: int) -> tuple[int, int, str]:
        svc = hl_cfg.get(service_key) if isinstance(hl_cfg.get(service_key), dict) else {}
        sale_per_k = safe_int(svc.get("sale_price_per_thousand"), default=0, min_v=0)
        mother_per_k = safe_int(svc.get("mother_price_per_thousand"), default=0, min_v=0)
        if mother_per_k <= 0:
            mother_per_k = 1000 if service_key == "fire" else 800
        if sale_per_k <= 0:
            markup = safe_int(svc.get("markup_percent"), default=200, min_v=100, max_v=1000)
            sale_per_k = max(2000, (mother_per_k * markup + 99) // 100)
        amount = max(2000, int(math.ceil(qty * sale_per_k / 1000.0)))
        cost = max(0, int(math.ceil(qty * mother_per_k / 1000.0)))
        base_name = _scrub_partner_brands(
            safe_str(svc.get("name"), max_len=80)
            or ("Hot lửa Liên Quân" if service_key == "fire" else "Like khoảnh khắc Liên Quân")
        )
        return amount, cost, f"{base_name} ({qty:,})"

    out = []
    for key, qty, label in (
        ("fire", 2000, "Tăng 2.000 Hot Lửa"),
        ("fire", 5000, "Tăng 5.000 Hot Lửa"),
        ("moment", 2000, "Tăng 2.000 Like Khoảnh Khắc"),
    ):
        amt, cost, full_name = _calc_hl(key, qty)
        out.append({
            "service_type": "hotlike",
            "package_id": key,
            "package_type": key,
            "package_name": full_name,
            "short_label": label,
            "quantity": qty,
            "amount": amt,
            "cost_amount": cost,
        })
    return out


def _create_qr_for_bot_order(amount: int, order_id: str) -> dict:
    cfg = config_manager.load_config() or {}
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    bank_id = str(pay_cfg.get("bank_id") or "").strip() or "970454"
    bank_name = str(pay_cfg.get("bank_name") or "").strip() or "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    acc_no = str(pay_cfg.get("account_number") or "").strip() or "99ZP24261M43061759"
    acc_name = str(pay_cfg.get("account_name") or "").strip() or "ZALOPAY_DINH TUAN HUNG"

    qr_amount = max(2000, int(amount)) if 0 < int(amount) < 2000 else int(amount)
    details = None
    try:
        import services.bank as bank_mod
        details = bank_mod.create_zalopay_qr(qr_amount, order_id)
    except Exception as exc:
        logger.warning("[customer_bot QR fallback] %s: %s", order_id, exc)
        params = urllib.parse.urlencode({
            "amount": qr_amount,
            "addInfo": order_id,
            "accountName": acc_name,
        })
        details = {
            "qr_url": f"https://img.vietqr.io/image/{bank_id}-{acc_no}-compact2.png?{params}",
            "bank_name": "",
            "bank_number": "",
            "bank_holder_name": "",
        }

    if not isinstance(details, dict):
        details = {}
    resolved_bank = str(details.get("bank_name") or "").strip() or bank_name
    resolved_no = str(details.get("bank_number") or details.get("account_number") or "").strip() or acc_no
    resolved_holder = str(details.get("bank_holder_name") or details.get("account_name") or "").strip() or acc_name
    qr_url = str(details.get("qr_url") or "").strip()
    if not qr_url:
        params = urllib.parse.urlencode({
            "amount": qr_amount,
            "addInfo": order_id,
            "accountName": resolved_holder,
        })
        qr_url = f"https://img.vietqr.io/image/{bank_id}-{resolved_no}-compact2.png?{params}"

    return {
        "qr_url": qr_url,
        "bank_name": resolved_bank,
        "account_number": resolved_no,
        "account_name": resolved_holder,
    }


# ==============================================================================
# 5. ACTION HANDLERS (LQ UID, TIKTOK, PACKAGE SELECT, ZALO & ORDER CREATION)
# ==============================================================================


def _handle_start_or_cancel(
    db,
    sess_row: models.TelegramCustomerSession,
    chat_id: str,
    cancelled: bool = False,
    start_arg: str = "",
    username: str = "",
    first_name: str = "",
) -> dict:
    _update_customer_session(db, sess_row, STATE_IDLE, draft={})
    raw_arg = str(start_arg or "").strip()

    # Signed order deep-link: /start ord_<order_code>_<hmac8>
    if not cancelled and raw_arg.lower().startswith("ord_"):
        is_valid, order_code = verify_telegram_order_start_param(raw_arg)
        if not is_valid:
            send_customer_message(
                chat_id,
                "<b>Liên kết đơn hàng không hợp lệ hoặc đã hết hạn.</b>\n"
                "Vui lòng mở lại nút <b>Nhận thông báo Telegram</b> ngay trên trang thanh toán hoặc tra cứu đơn tại DTHub!",
                reply_markup=_main_menu_keyboard(),
            )
            return {"action": "deeplink_invalid_sig", "verified": False, "state": STATE_IDLE}

        order_obj = db.get(models.Order, order_code)
        batch_obj = db.get(models.CartBatch, order_code) if (order_obj is None and hasattr(models, "CartBatch")) else None
        if order_obj is None and batch_obj is None:
            send_customer_message(
                chat_id,
                f"Không tìm thấy đơn hàng <code>#{_esc(order_code)}</code> trên hệ thống. "
                "Bạn vẫn đã được bật nhận GiftCode &amp; ưu đãi mới nhất từ DTHub!",
                reply_markup=_main_menu_keyboard(),
            )
            return {"action": "order_link_not_found", "verified": True, "order_id": order_code, "state": STATE_IDLE}

        linked_zalo = ""
        if order_obj is not None:
            linked_zalo = _normalize_zalo_digits(getattr(order_obj, "zalo", "") or "")
            pkg_label = str(order_obj.package_name or order_obj.service_type or "Dịch vụ DTHub")
            amt_val = int(order_obj.amount or 0)
            st_raw = str(order_obj.status or "PENDING").upper()
            if hasattr(order_obj, "set_extra"):
                try:
                    order_obj.set_extra("customer_tg_chat_id", str(chat_id).strip()[:64])
                    db.commit()
                except Exception:
                    db.rollback()
        else:
            linked_zalo = _normalize_zalo_digits(getattr(batch_obj, "zalo", "") or "")
            first_child = db.query(models.Order).filter(models.Order.batch_code == order_code).first()
            if not linked_zalo and first_child is not None:
                linked_zalo = _normalize_zalo_digits(getattr(first_child, "zalo", "") or "")
            if first_child is not None and hasattr(first_child, "set_extra"):
                try:
                    first_child.set_extra("customer_tg_chat_id", str(chat_id).strip()[:64])
                    db.commit()
                except Exception:
                    db.rollback()
            pkg_label = f"Giỏ hàng {int(batch_obj.item_count or 1)} dịch vụ"
            amt_val = int(batch_obj.total_amount or 0)
            st_raw = str(batch_obj.status or "PENDING").upper()

        if linked_zalo:
            _update_customer_session(db, sess_row, STATE_IDLE, draft={}, zalo_phone=linked_zalo)
        _sync_broadcast_subscriber_safe(
            chat_id=chat_id,
            username=username,
            first_name=first_name,
            zalo_phone=linked_zalo,
            db=db,
            force_subscribe=True,
        )

        st_label = _STATUS_LABELS_VI.get(st_raw, st_raw)
        msg = (
            f"<b>Liên kết đơn hàng #{_esc(order_code)} thành công!</b>\n"
            f"• Dịch vụ: <b>{_esc(pkg_label)}</b>\n"
            f"• Số tiền: <b>{_esc(format_currency_vnd(amt_val))}</b>\n"
            f"• Trạng thái hiện tại: <b>{_esc(st_label)}</b>\n\n"
            "Bot sẽ <b>tự động nhắn báo ngay lập tức</b> khi thanh toán khớp, khi đơn hoàn tất, "
            "và gửi sớm nhất các đợt <b>Lì xì GiftCode &amp; Flash Sale</b> cho bạn!\n"
            "<i>(Gửi /mute bất cứ lúc nào nếu muốn tắt tin khuyến mãi.)</i>"
        )
        send_customer_message(chat_id, msg, reply_markup=_main_menu_keyboard())
        return {
            "action": "order_linked",
            "verified": True,
            "order_id": order_code,
            "zalo_linked": bool(linked_zalo),
            "status": st_raw,
            "state": STATE_IDLE,
        }

    if not cancelled:
        _sync_broadcast_subscriber_safe(
            chat_id=chat_id,
            username=username,
            first_name=first_name,
            db=db,
            force_subscribe=True,
        )

    if cancelled:
        msg = (
            "Đã hủy thao tác hiện tại.\n\n"
            "<b>DTHub — Trợ Lý Đặt Đơn Tự Động</b>\n"
            "Chọn tính năng bên dưới hoặc dán trực tiếp link TikTok / mã đơn để bắt đầu:"
        )
    elif raw_arg.lower() == "web":
        msg = (
            "<b>Đã bật thông báo Lì xì GiftCode &amp; Đơn hàng DTHub thành công!</b>\n"
            "Từ nay bạn sẽ nhận sớm nhất:\n"
            "• Lì xì GiftCode miễn phí &amp; Flash Sale giới hạn\n"
            "• Cảnh báo tự động ngay khi đơn khớp chuyển khoản hoặc hoàn tất\n"
            "• Đặt nhanh dịch vụ TikTok / Liên Quân ngay trong Telegram\n\n"
            "<i>(Gửi /mute nếu muốn tạm tắt tin khuyến mãi.)</i>\n"
            "Chọn thao tác nhanh bên dưới:"
        )
    else:
        msg = (
            "<b>Chào mừng bạn đến với DTHub!</b>\n"
            "Bạn đã bật nhận thông báo <b>Lì xì GiftCode, Giảm giá &amp; Tiến độ đơn hàng 24/7</b>:\n"
            "• Tra cứu nhanh UID Liên Quân\n"
            "• Dán link TikTok đặt Tăng Tim / View / Follow lấy mã VietQR ngay\n"
            "• Gửi mã đơn (VD: <code>#TT123456</code>, <code>#HL123456</code>) để xem tiến độ\n\n"
            "Hãy chọn thao tác bên dưới:"
        )
    send_customer_message(chat_id, msg, reply_markup=_main_menu_keyboard())
    return {
        "action": "cancel" if cancelled else ("start_web" if raw_arg.lower() == "web" else "start"),
        "state": STATE_IDLE,
    }


def _handle_order_status_lookup(db, chat_id: str, order_code: str) -> dict:
    code = str(order_code or "").strip().lstrip("#").upper()
    order = db.get(models.Order, code)
    if order is not None:
        st_label = _STATUS_LABELS_VI.get(str(order.status or "").upper(), str(order.status or "PENDING"))
        msg = (
            f"<b>Tra cứu đơn hàng #{_esc(order.order_id)}</b>\n"
            f"• Gói: <b>{_esc(order.package_name or order.service_type)}</b>\n"
            f"• Số tiền: <b>{_esc(format_currency_vnd(int(order.amount or 0)))}</b>\n"
            f"• Trạng thái: <b>{_esc(st_label)}</b>"
        )
        send_customer_message(chat_id, msg, reply_markup=_main_menu_keyboard())
        return {"action": "order_lookup", "found": True, "order_id": order.order_id}

    batch = db.get(models.CartBatch, code) if hasattr(models, "CartBatch") else None
    if batch is not None:
        st_label = _STATUS_LABELS_VI.get(str(batch.status or "").upper(), str(batch.status or "PENDING"))
        msg = (
            f"<b>Tra cứu đơn gộp / Combo #{_esc(batch.batch_code)}</b>\n"
            f"• Số dịch vụ: <b>{int(batch.item_count or 0)}</b>\n"
            f"• Tổng tiền: <b>{_esc(format_currency_vnd(int(batch.total_amount or 0)))}</b>\n"
            f"• Trạng thái: <b>{_esc(st_label)}</b>"
        )
        send_customer_message(chat_id, msg, reply_markup=_main_menu_keyboard())
        return {"action": "order_lookup", "found": True, "order_id": batch.batch_code}

    send_customer_message(
        chat_id,
        f"Không tìm thấy mã đơn <code>#{_esc(code)}</code>. Vui lòng kiểm tra lại hoặc chọn menu bên dưới.",
        reply_markup=_main_menu_keyboard(),
    )
    return {"action": "order_lookup", "found": False, "order_id": code}


def _handle_lq_uid_lookup(db, sess_row: models.TelegramCustomerSession, chat_id: str, raw_uid: str) -> dict:
    clean_uid = re.sub(r"\s+", "", str(raw_uid or ""))
    if not re.fullmatch(r"\d{9,20}", clean_uid):
        send_customer_message(
            chat_id,
            "UID Liên Quân chưa hợp lệ. Vui lòng nhập dãy số từ <b>9 đến 20 chữ số</b> (VD: <code>123456789012</code>):",
            reply_markup=_cancel_keyboard(),
        )
        return {"action": "lq_uid_invalid", "state": sess_row.state}

    profile = None
    try:
        from services.partners import fetch_mother_uid_profile
        profile = fetch_mother_uid_profile(uid=clean_uid, mode="fire")
    except Exception as exc:
        logger.warning("[customer_bot lq lookup error] uid=%s: %s", clean_uid, exc)
        profile = {"ok": False}

    if isinstance(profile, dict) and profile.get("not_found"):
        send_customer_message(
            chat_id,
            f"Không tìm thấy nhân vật Liên Quân với UID <code>{_esc(clean_uid)}</code>. "
            "Vui lòng kiểm tra lại UID và gửi lại nhé!",
            reply_markup=_cancel_keyboard(),
        )
        return {"action": "lq_uid_not_found", "uid": clean_uid, "state": sess_row.state}

    player_name = ""
    current_hot = None
    rank_label = ""
    if isinstance(profile, dict):
        player_name = _scrub_partner_brands(str(profile.get("player_name") or profile.get("name") or "")).strip()
        current_hot = profile.get("hot") if profile.get("hot") is not None else profile.get("current_hot")
        rank_label = _scrub_partner_brands(str(profile.get("rank") or "")).strip()

    hl_packages = _build_hotlike_bot_packages()
    draft = {
        "flow": "hotlike",
        "uid": clean_uid,
        "target": clean_uid,
        "player_name": player_name,
        "available_packages": hl_packages,
    }
    _update_customer_session(db, sess_row, STATE_AWAITING_PACKAGE, draft=draft)

    lines = [
        "<b>Thông tin tài khoản Liên Quân</b>",
        f"• UID: <code>{_esc(clean_uid)}</code>",
    ]
    if player_name:
        lines.append(f"• Tên nhân vật: <b>{_esc(player_name)}</b>")
    else:
        lines.append("• Trạng thái UID: <b>Hợp lệ — sẵn sàng nhận Tăng Hot</b>")
    if current_hot is not None and str(current_hot).strip() != "":
        lines.append(f"• Độ Hot hiện tại: <b>{_esc(current_hot)}</b>")
    if rank_label:
        lines.append(f"• Mức Rank: <b>{_esc(rank_label)}</b>")
    lines.append("\nChọn nhanh gói <b>Tăng Hot / Like</b> ngay bên dưới:")

    kb_rows = []
    for idx, pkg in enumerate(hl_packages):
        kb_rows.append([{
            "text": f"{pkg['short_label']} — {format_currency_vnd(pkg['amount'])}",
            "callback_data": f"pkg:sel:{idx}",
        }])
    kb_rows.append([{"text": "Hủy & Quay lại Menu chính", "callback_data": "menu:cancel"}])

    send_customer_message(chat_id, "\n".join(lines), reply_markup={"inline_keyboard": kb_rows})
    return {
        "action": "lq_uid_found",
        "uid": clean_uid,
        "player_name": player_name,
        "state": STATE_AWAITING_PACKAGE,
    }


def _handle_tiktok_link_input(db, sess_row: models.TelegramCustomerSession, chat_id: str, tiktok_url: str) -> dict:
    packages = _load_tiktok_packages_for_bot(limit=6)
    draft = {
        "flow": "mxh",
        "link": tiktok_url,
        "target": tiktok_url,
        "available_packages": packages,
    }
    _update_customer_session(db, sess_row, STATE_AWAITING_PACKAGE, draft=draft)

    kb_rows = []
    for idx, pkg in enumerate(packages):
        kb_rows.append([{
            "text": f"{pkg['short_label']} — {format_currency_vnd(pkg['amount'])}",
            "callback_data": f"pkg:sel:{idx}",
        }])
    kb_rows.append([{"text": "Hủy & Quay lại Menu chính", "callback_data": "menu:cancel"}])

    msg = (
        "<b>Đã nhận link TikTok!</b>\n"
        f"• Link: <code>{_esc(tiktok_url)}</code>\n\n"
        "Vui lòng chọn gói tăng tương tác bên dưới:"
    )
    send_customer_message(chat_id, msg, reply_markup={"inline_keyboard": kb_rows})
    return {
        "action": "tiktok_packages_shown",
        "link": tiktok_url,
        "package_count": len(packages),
        "state": STATE_AWAITING_PACKAGE,
    }


def _handle_package_selection(db, sess_row: models.TelegramCustomerSession, chat_id: str, pkg_idx_str: str) -> dict:
    draft = sess_row.get_draft()
    avail = draft.get("available_packages") if isinstance(draft.get("available_packages"), list) else []
    try:
        idx = int(pkg_idx_str)
    except (TypeError, ValueError):
        idx = -1

    if idx < 0 or idx >= len(avail) or not isinstance(avail[idx], dict):
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(
            chat_id,
            "Phiên chọn gói đã cũ. Vui lòng dán lại link TikTok hoặc chọn dịch vụ từ Menu chính!",
            reply_markup=_main_menu_keyboard(),
        )
        return {"action": "package_expired", "state": STATE_IDLE}

    chosen = dict(avail[idx])
    draft["selected_package"] = chosen
    _update_customer_session(db, sess_row, STATE_AWAITING_ZALO, draft=draft)

    kb_rows = []
    saved_zalo = str(sess_row.zalo_phone or "").strip()
    if saved_zalo and re.fullmatch(r"0[35789]\d{8}", saved_zalo):
        kb_rows.append([{"text": f"Dùng SĐT Zalo đã lưu: {saved_zalo}", "callback_data": "zalo:reuse"}])
    kb_rows.append([{"text": "Hủy đơn này", "callback_data": "menu:cancel"}])

    msg = (
        "<b>Xác nhận gói đã chọn</b>\n"
        f"• Gói: <b>{_esc(chosen.get('package_name'))}</b>\n"
        f"• Mục tiêu: <code>{_esc(draft.get('target') or '')}</code>\n"
        f"• Giá thanh toán: <b>{_esc(format_currency_vnd(int(chosen.get('amount') or 0)))}</b>\n\n"
        "Vui lòng nhập <b>Số điện thoại Zalo (10 chữ số, bắt đầu 03/05/07/08/09)</b> "
        "để tạo đơn &amp; nhận mã VietQR thanh toán:"
    )
    send_customer_message(chat_id, msg, reply_markup={"inline_keyboard": kb_rows})
    return {
        "action": "awaiting_zalo",
        "selected_package": chosen,
        "state": STATE_AWAITING_ZALO,
    }


def _handle_zalo_and_create_order(
    db,
    sess_row: models.TelegramCustomerSession,
    chat_id: str,
    raw_zalo: str,
    username: str = "",
    first_name: str = "",
) -> dict:
    draft = sess_row.get_draft()
    selected = draft.get("selected_package") if isinstance(draft.get("selected_package"), dict) else None
    target_val = str(draft.get("target") or draft.get("link") or draft.get("uid") or "").strip()

    if not selected or not target_val:
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(
            chat_id,
            "Không tìm thấy đơn nháp hiện tại. Hãy chọn dịch vụ mới từ Menu chính nhé!",
            reply_markup=_main_menu_keyboard(),
        )
        return {"action": "draft_missing", "state": STATE_IDLE}

    zalo_norm, zalo_err = validate_required_vn_zalo(str(raw_zalo or ""))
    if zalo_err or not zalo_norm:
        send_customer_message(
            chat_id,
            "<b>Số điện thoại Zalo chưa đúng định dạng!</b>\n"
            "Vui lòng nhập lại đúng 10 chữ số hợp lệ tại Việt Nam (VD: <code>0912345678</code>):",
            reply_markup=_cancel_keyboard(),
        )
        return {"action": "zalo_invalid", "state": STATE_AWAITING_ZALO}

    # Firewall & Blacklist check BEFORE creating any DB order
    fw_blocked, fw_reason = _check_firewall_safe(phone=zalo_norm, target=target_val, db=db)
    if fw_blocked:
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(
            chat_id,
            f"<b>Không thể tạo đơn:</b> {_esc(fw_reason)}\n"
            "Đơn nháp đã được hủy. Vui lòng liên hệ hỗ trợ nếu cần kiểm tra.",
            reply_markup=_main_menu_keyboard(),
        )
        return {"action": "firewall_blocked", "blocked": True, "state": STATE_IDLE}

    stype = str(selected.get("service_type") or "mxh").strip().lower()
    amount = max(2000, int(selected.get("amount") or 0))
    qty = max(1, int(selected.get("quantity") or 1))
    cost_amount = max(0, int(selected.get("cost_amount") or 0))
    pkg_id = str(selected.get("package_id") or "").strip()
    pkg_type = str(selected.get("package_type") or "").strip() or None
    pkg_name = _scrub_partner_brands(str(selected.get("package_name") or "Dịch Vụ DTH"))

    prefix = "HL" if stype == "hotlike" else "TT"
    order_id = generate_order_id(prefix)
    qr_info = _create_qr_for_bot_order(amount, order_id)
    now_dt = now_gmt7()
    expires_dt = now_dt + timedelta(minutes=15)

    extra_obj = {
        "source": "telegram_customer_bot",
        "telegram_chat_id": str(chat_id),
        "pkg_type": pkg_type or pkg_id,
        "service_id": pkg_id,
        "gross_amount": amount,
        "cash_paid_amount": amount,
        "voucher_used_amount": 0,
        "partner_cost_amount": cost_amount,
    }
    if stype == "hotlike":
        extra_obj["hotlike_type"] = pkg_type or pkg_id

    order = models.Order(
        order_id=order_id,
        service_type=stype,
        package_id=pkg_id,
        package_type=pkg_type,
        package_name=pkg_name,
        amount=amount,
        amount_formatted=format_currency_vnd(amount),
        status="PENDING",
        partner_status="WAITING",
        zalo=zalo_norm,
        uid=target_val if stype == "hotlike" else None,
        code=target_val if stype == "hotlike" else None,
        raw_code=target_val if stype == "hotlike" else None,
        link=target_val if stype == "mxh" else None,
        target=target_val,
        token=secrets.token_hex(16),
        qr_url=qr_info["qr_url"],
        quantity=qty,
        remains=qty,
        cost_amount=cost_amount,
        discount_pct=0,
        extra_data=json.dumps(extra_obj, ensure_ascii=False),
        created_at=now_dt,
        expires_at=expires_dt,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    # Reset conversational session to IDLE and remember verified Zalo phone
    _update_customer_session(db, sess_row, STATE_IDLE, draft={}, zalo_phone=zalo_norm)
    _sync_broadcast_subscriber_safe(
        chat_id=chat_id,
        username=username,
        first_name=first_name,
        zalo_phone=zalo_norm,
        db=db,
    )

    caption = (
        f"<b>ĐƠN HÀNG MỚI #{_esc(order_id)}</b>\n"
        f"• Dịch vụ: <b>{_esc(pkg_name)}</b>\n"
        f"• Mục tiêu: <code>{_esc(target_val)}</code>\n"
        f"• Số tiền: <b>{_esc(format_currency_vnd(amount))}</b>\n"
        f"• Ngân hàng: <b>{_esc(qr_info['bank_name'])}</b>\n"
        f"• Số tài khoản: <code>{_esc(qr_info['account_number'])}</code>\n"
        f"• Chủ TK: <b>{_esc(qr_info['account_name'])}</b>\n"
        f"• Nội dung CK (chính xác): <code>{_esc(order_id)}</code>\n\n"
        "Quét mã VietQR ở trên (hiệu lực 15 phút). Hệ thống tự động duyệt đơn sau 30–60 giây!"
    )

    photo_ok, _photo_err = send_customer_photo(
        chat_id,
        qr_info["qr_url"],
        caption=caption,
        reply_markup=_main_menu_keyboard(),
    )
    if not photo_ok:
        send_customer_message(chat_id, caption, reply_markup=_main_menu_keyboard())

    # Optional non-blocking admin notification (never breaks customer flow)
    try:
        from services.telegram_bot import notify_new_order
        notify_new_order(order.to_dict())
    except Exception:
        pass

    return {
        "action": "order_created",
        "order_id": order_id,
        "service_type": stype,
        "amount": amount,
        "photo_sent": bool(photo_ok),
        "state": STATE_IDLE,
    }


# ==============================================================================
# 6. MAIN WEBHOOK UPDATE DISPATCHER
# ==============================================================================


def process_customer_telegram_update(update: dict, db=None) -> dict:
    """
    Process a single Telegram Webhook Update dict for the Customer Order Bot.
    100% DB-backed via `models.TelegramCustomerSession` (Serverless-safe).
    """
    if not isinstance(update, dict):
        return {"handled": False, "reason": "invalid_update"}

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        # 1. Handle Inline Keyboard callback_query
        cb = update.get("callback_query")
        if isinstance(cb, dict):
            cb_id = str(cb.get("id") or "")
            cb_data = str(cb.get("data") or "").strip()
            msg_obj = cb.get("message") if isinstance(cb.get("message"), dict) else {}
            chat_obj = msg_obj.get("chat") if isinstance(msg_obj.get("chat"), dict) else {}
            chat_type = str(chat_obj.get("type") or "").strip().lower()
            if chat_type and chat_type != "private":
                return {"handled": False, "reason": "non_private_chat"}
            chat_id = str(chat_obj.get("id") or (cb.get("from") or {}).get("id") or "").strip()
            if not chat_id:
                return {"handled": False, "reason": "missing_chat_id"}

            cb_username, cb_first_name = _extract_telegram_user_profile(cb, fallback_chat=chat_obj)
            sess_row = _get_or_create_customer_session(sess, chat_id)
            _sync_broadcast_subscriber_safe(
                chat_id=chat_id,
                username=cb_username,
                first_name=cb_first_name,
                zalo_phone=str(sess_row.zalo_phone or ""),
                db=sess,
            )

            answer_callback_query(cb_id)

            if cb_data == "sub:mute":
                res = _handle_subscriber_mute_toggle(sess, chat_id, mute=True)
                return {"handled": True, **res}

            if cb_data == "sub:unmute":
                res = _handle_subscriber_mute_toggle(sess, chat_id, mute=False)
                return {"handled": True, **res}

            if cb_data == "menu:cancel":
                res = _handle_start_or_cancel(sess, sess_row, chat_id, cancelled=True)
                return {"handled": True, **res}

            if cb_data == "menu:lq_uid":
                _update_customer_session(sess, sess_row, STATE_AWAITING_LQ_UID, draft={})
                send_customer_message(
                    chat_id,
                    "Vui lòng gửi <b>UID Liên Quân</b> (9–20 chữ số, VD: <code>123456789012</code>) để tra cứu:",
                    reply_markup=_cancel_keyboard(),
                )
                return {"handled": True, "action": "prompt_lq_uid", "state": STATE_AWAITING_LQ_UID}

            if cb_data == "menu:tiktok":
                _update_customer_session(sess, sess_row, STATE_AWAITING_TIKTOK_LINK, draft={})
                send_customer_message(
                    chat_id,
                    "Vui lòng dán <b>link video hoặc kênh TikTok</b> (<code>tiktok.com</code>, <code>vt.tiktok.com</code>, <code>vm.tiktok.com</code>):",
                    reply_markup=_cancel_keyboard(),
                )
                return {"handled": True, "action": "prompt_tiktok_link", "state": STATE_AWAITING_TIKTOK_LINK}

            if cb_data == "menu:support":
                _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
                send_customer_message(
                    chat_id,
                    "<b>Hỗ Trợ &amp; Tra Cứu Đơn Hàng DTH Services</b>\n"
                    "• Gửi trực tiếp mã đơn (VD: <code>#TT123456</code>, <code>#HL123456</code>, <code>#LK123456</code>) tại đây để xem trạng thái.\n"
                    "• Hoặc chọn nhanh dịch vụ từ menu bên dưới:",
                    reply_markup=_main_menu_keyboard(),
                )
                return {"handled": True, "action": "support_info", "state": STATE_IDLE}

            if cb_data.startswith("pkg:sel:"):
                idx_str = cb_data.split("pkg:sel:", 1)[1].strip()
                res = _handle_package_selection(sess, sess_row, chat_id, idx_str)
                return {"handled": True, **res}

            if cb_data == "zalo:reuse":
                res = _handle_zalo_and_create_order(
                    sess,
                    sess_row,
                    chat_id,
                    sess_row.zalo_phone or "",
                    username=cb_username,
                    first_name=cb_first_name,
                )
                return {"handled": True, **res}

            return {"handled": False, "reason": "unknown_callback", "callback_data": cb_data}

        # 2. Handle standard text message
        message = update.get("message") or update.get("edited_message")
        if not isinstance(message, dict):
            return {"handled": False, "reason": "unsupported_update_type"}

        chat_obj = message.get("chat") if isinstance(message.get("chat"), dict) else {}
        chat_type = str(chat_obj.get("type") or "").strip().lower()
        if chat_type and chat_type != "private":
            return {"handled": False, "reason": "non_private_chat"}
        chat_id = str(chat_obj.get("id") or "").strip()
        text = str(message.get("text") or message.get("caption") or "").strip()
        if not chat_id:
            return {"handled": False, "reason": "missing_chat_id"}

        msg_username, msg_first_name = _extract_telegram_user_profile(message, fallback_chat=chat_obj)
        sess_row = _get_or_create_customer_session(sess, chat_id)
        _sync_broadcast_subscriber_safe(
            chat_id=chat_id,
            username=msg_username,
            first_name=msg_first_name,
            zalo_phone=str(sess_row.zalo_phone or ""),
            db=sess,
        )
        low_text = text.lower()
        cmd = low_text.split()[0].split("@")[0] if low_text else ""

        if cmd in ("/start", "/menu"):
            parts = text.split(None, 1)
            start_arg = parts[1].strip() if len(parts) > 1 else ""
            res = _handle_start_or_cancel(
                sess,
                sess_row,
                chat_id,
                cancelled=False,
                start_arg=start_arg,
                username=msg_username,
                first_name=msg_first_name,
            )
            return {"handled": True, **res}

        if cmd in ("/cancel", "/huy"):
            res = _handle_start_or_cancel(sess, sess_row, chat_id, cancelled=True)
            return {"handled": True, **res}

        if cmd in ("/mute", "/tatthongbao"):
            res = _handle_subscriber_mute_toggle(sess, chat_id, mute=True)
            return {"handled": True, **res}

        if cmd in ("/unmute", "/batthongbao"):
            res = _handle_subscriber_mute_toggle(sess, chat_id, mute=False)
            return {"handled": True, **res}

        cur_state = str(sess_row.state or STATE_IDLE).strip().upper()

        # State-specific handling
        if cur_state == STATE_AWAITING_ZALO:
            res = _handle_zalo_and_create_order(
                sess,
                sess_row,
                chat_id,
                text,
                username=msg_username,
                first_name=msg_first_name,
            )
            return {"handled": True, **res}

        if cur_state == STATE_AWAITING_LQ_UID:
            res = _handle_lq_uid_lookup(sess, sess_row, chat_id, text)
            return {"handled": True, **res}

        # Auto-detect TikTok URL in IDLE or AWAITING_TIKTOK_LINK (or even while browsing)
        detected_tiktok = _extract_tiktok_url(text)
        if detected_tiktok:
            res = _handle_tiktok_link_input(sess, sess_row, chat_id, detected_tiktok)
            return {"handled": True, **res}

        if cur_state == STATE_AWAITING_TIKTOK_LINK:
            send_customer_message(
                chat_id,
                "Link chưa phải đường dẫn TikTok hợp lệ. Vui lòng dán link từ <code>tiktok.com</code>, <code>vt.tiktok.com</code> hoặc <code>vm.tiktok.com</code>:",
                reply_markup=_cancel_keyboard(),
            )
            return {"handled": True, "action": "tiktok_link_invalid", "state": STATE_AWAITING_TIKTOK_LINK}

        # Order status lookup shortcut (e.g. #TT123456)
        m_ord = _ORDER_LOOKUP_RE.match(text.strip())
        if m_ord:
            res = _handle_order_status_lookup(sess, chat_id, m_ord.group(1))
            return {"handled": True, **res}

        # Standalone 9-20 digit UID in IDLE -> auto-trigger Liên Quân UID lookup
        compact_digits = re.sub(r"\s+", "", text)
        if cur_state == STATE_IDLE and re.fullmatch(r"\d{9,20}", compact_digits):
            res = _handle_lq_uid_lookup(sess, sess_row, chat_id, compact_digits)
            return {"handled": True, **res}

        # Fallback help message
        send_customer_message(
            chat_id,
            "Mình chưa hiểu yêu cầu này. Bạn có thể dán trực tiếp <b>link TikTok</b>, "
            "gửi <b>UID Liên Quân (9–20 số)</b>, hoặc chọn menu bên dưới:",
            reply_markup=_main_menu_keyboard(),
        )
        return {"handled": True, "action": "fallback_help", "state": cur_state}
    except Exception as exc:
        sess.rollback()
        logger.error("[process_customer_telegram_update error] %s", exc)
        return {"handled": False, "error": "internal_error"}
    finally:
        if own_db:
            sess.close()
