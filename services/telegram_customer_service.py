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
import threading
import time
import urllib.parse
from datetime import datetime, timedelta

import requests
from sqlalchemy.exc import IntegrityError

from config_manager import config_manager, payment_default
import models
from services import telegram_customer_account as customer_account
from services.lumi import cards as lumi_cards
from services.telegram_cards import TapLock
from services.http_pool import pooled_get, pooled_post
from utils import (
    apply_vietqr_minimum,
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
STATE_AWAITING_LINK = "AWAITING_LINK"
STATE_AWAITING_LOCKET_TARGET = "AWAITING_LOCKET_TARGET"
STATE_AWAITING_SERVICE_TARGET = "AWAITING_SERVICE_TARGET"
STATE_AWAITING_ACTION_GROUP = "AWAITING_ACTION_GROUP"
STATE_AWAITING_PACKAGE = "AWAITING_PACKAGE"
STATE_AWAITING_QUANTITY = "AWAITING_QUANTITY"
STATE_AWAITING_ZALO = "AWAITING_ZALO"
STATE_AWAITING_ORDER_CONFIRM = "AWAITING_ORDER_CONFIRM"
STATE_AWAITING_SUPPORT_MSG = "AWAITING_SUPPORT_MSG"
STATE_SUPPORT_CHAT = "SUPPORT_CHAT"
STATE_AWAITING_STOCK_QTY = "AWAITING_STOCK_QTY"
STATE_AWAITING_STOCK_CONFIRM = "AWAITING_STOCK_CONFIRM"
STATE_AWAITING_STOCK_COUPON = "AWAITING_STOCK_COUPON"
STATE_AWAITING_PREORDER_QTY = "AWAITING_PREORDER_QTY"
STATE_AWAITING_PREORDER_CONFIRM = "AWAITING_PREORDER_CONFIRM"
STATE_AWAITING_DEPOSIT_VND = "AWAITING_DEPOSIT_VND"
STATE_AWAITING_USDT_ORDER_ID = "AWAITING_USDT_ORDER_ID"
STATE_AWAITING_USDT_AMOUNT = "AWAITING_USDT_AMOUNT"

_PARTNER_BRAND_RE = re.compile(
    r"(?:autonhanh(?:\.com)?|tangtim(?:\.vn)?|tikwm(?:\.com)?|hotlike\.vn)",
    re.IGNORECASE,
)

_DRAFT_TEST_PKG_RE = re.compile(r"(?:\btest\b|\bdemo\b|test_|_test|nháp)", re.IGNORECASE)

_TIKTOK_URL_RE = re.compile(
    r"https?://(?:www\.|m\.|vt\.|vm\.)?tiktok\.com(?:/[^\s<>\"']*)?",
    re.IGNORECASE,
)

_ANY_SOCIAL_URL_RE = re.compile(
    r"https?://(?:[A-Za-z0-9-]+\.)*"
    r"(?:tiktok\.com|tiktokv\.com|facebook\.com|fb\.watch|fb\.com|instagram\.com|instagr\.am|"
    r"youtube\.com|youtu\.be|threads\.net|threads\.com|shopee\.vn|shp\.ee|t\.me|telegram\.me|"
    r"locket\.cam|locket\.com|locket\.camera|x\.com|twitter\.com)(?:/[^\s<>\"']*)?",
    re.IGNORECASE,
)

_LOCKET_URL_RE = re.compile(
    r"https?://(?:www\.)?(?:locket\.cam|locket\.com|locket\.camera)/[^\s<>\"']+",
    re.IGNORECASE,
)

_ACTION_GROUP_META = (
    ("like", "❤️ Tăng Tim / Like / Cảm xúc", ("like", "tim", "cảm xúc", "cam xuc", "reaction", "tym", "heart", "love")),
    ("view", "👁️ Tăng View / Lượt Xem", ("view", "lượt xem", "luot xem", "mắt xem", "mat xem", "watch")),
    ("follow", "➕ Tăng Follow / Sub", ("follow", "sub", "người theo dõi", "nguoi theo doi", "theo dõi", "member", "thành viên", "thanh vien")),
    ("comment", "💬 Tăng Comment / Bình Luận", ("comment", "bình luận", "binh luan", "cmt")),
    ("share", "🔁 Share / Lưu / Yêu Thích", ("share", "chia sẻ", "chia se", "save", "lưu", "luu", "favorite", "repost")),
)
_ACTION_GROUP_LABELS = {k: lbl for k, lbl, _ in _ACTION_GROUP_META}
_PLATFORM_LABELS_VI = {
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "instagram": "Instagram",
    "youtube": "YouTube",
    "threads": "Threads",
    "shopee": "Shopee",
    "telegram": "Telegram",
    "twitter": "X (Twitter)",
    "locket": "Locket",
}
_TARGET_KIND_LABELS_VI = {
    "video": "Video",
    "post": "Bài viết",
    "profile": "Kênh / Trang cá nhân",
    "live": "Livestream",
    "story": "Story",
    "unknown": "Liên kết",
}
_BOT_PKG_PAGE_SIZE = 7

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
_ORDER_CODE_INLINE_RE = re.compile(
    r"#?\b((?:CARTB?|HL|CS|LK|TT|PR|GC)[A-Z0-9-]{4,18})\b",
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
    try:
        parsed = urllib.parse.urlparse(raw)
        if parsed.scheme.lower() == "tg":
            qs = urllib.parse.parse_qs(parsed.query)
            dom = str((qs.get("domain") or [""])[0] or "").strip()
            if dom:
                raw = dom
    except Exception:
        pass
    raw = re.sub(r"^https?://(?:t\.me|telegram\.me)/", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"^(?:t\.me|telegram\.me)/", "", raw, flags=re.IGNORECASE)
    raw = raw.split("?", 1)[0].split("/", 1)[0].strip().lstrip("@")
    cleaned = re.sub(r"[^A-Za-z0-9_]", "", raw)
    return cleaned or DEFAULT_CUSTOMER_BOT_USERNAME


def _resolve_public_base_url() -> str:
    """Resolve trusted public base URL via validation helper, env, or DEFAULT_PUBLIC_BASE_URL."""
    try:
        from validation import resolve_trusted_public_base_url
        trusted = str(resolve_trusted_public_base_url() or "").strip().rstrip("/")
        if trusted.startswith(("http://", "https://")):
            return trusted
    except Exception:
        pass
    env_pub = str(os.environ.get("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if env_pub.startswith(("http://", "https://")):
        return env_pub
    return DEFAULT_PUBLIC_BASE_URL


def _build_order_review_url(order_code: str = "") -> str:
    base = _resolve_public_base_url()
    oid = str(order_code or "").strip().upper()
    if oid:
        return f"{base}/danh-gia?order={urllib.parse.quote(oid)}"
    return f"{base}/danh-gia"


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
        if sess is not None:
            try:
                sess.rollback()
            except Exception:
                pass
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
    from services.telegram_env_migration import switched
    env_only = str(os.environ.get("DTH_TELEGRAM_ENV_ONLY") or "").lower() in ("1", "true", "yes") or switched("customer", db)
    keys = (SETTING_KEY_BOT_USERNAME, SETTING_KEY_WEBHOOK_STRICT)
    if not env_only:
        keys += (SETTING_KEY_BOT_TOKEN, SETTING_KEY_WEBHOOK_SECRET)
    db_vals = _read_db_settings_map(keys, db=db)
    db_tok = "" if env_only else str(db_vals.get(SETTING_KEY_BOT_TOKEN) or "").strip()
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

    db_sec = "" if env_only else str(db_vals.get(SETTING_KEY_WEBHOOK_SECRET) or "").strip()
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
        or ""
    )
    return raw.encode("utf-8")


def _compute_order_hmac8(order_code: str) -> str:
    clean_code = re.sub(r"[^A-Za-z0-9_-]", "", str(order_code or "").strip().lstrip("#")).upper()
    digest = hmac.new(_get_deeplink_signing_secret(), clean_code.encode("utf-8"), hashlib.sha256).hexdigest()
    return digest[:8]


def build_telegram_order_start_param(order_code: str) -> str:
    """Build signed Telegram ?start= payload (`ord_<order_code>_<hmac8>`, strictly <= 64 chars)."""
    clean_code = re.sub(r"[^A-Za-z0-9_-]", "", str(order_code or "").strip().lstrip("#")).upper()
    if not clean_code or not _get_deeplink_signing_secret():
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
    if not raw.lower().startswith("ord_") or not _get_deeplink_signing_secret():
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
    retry_after_limit: float = 5.0,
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
            if retry_after_limit > 0 and max(1.2, ra) <= retry_after_limit:
                time.sleep(max(1.2, ra))
                last_code, last_body, last_err = effective_code, body, err_desc
                continue
            return False, 429, body, f"Telegram giới hạn tốc độ (retry_after={int(ra)}s)."

        return False, effective_code, body, err_desc

    return False, last_code, last_body, last_err


def _sync_customer_env_migration(bot_token="", bot_username="", db=None, http_get=None, http_post=None):
    from services.telegram_env_migration import env_secret, expected_url, read_settings, mark_switched
    def fail(code, msg):
        return {"ok": False, "success": False, "status_code": 400, "error": code, "msg": msg}
    token = str(os.getenv("CUSTOMER_TELEGRAM_BOT_TOKEN") or "").strip()
    secret = env_secret("customer")
    if not token or not secret or not env_secret("admin"):
        return fail("migration_env_missing", "Thiếu token/secret ENV hợp lệ; chưa đổi webhook.")
    if bot_token and not _is_masked_placeholder(bot_token):
        return fail("migration_use_env", "Dùng token ENV hiện có, không nhập token vào biểu mẫu.")
    try:
        settings = read_settings([SETTING_KEY_BOT_TOKEN, SETTING_KEY_BOT_USERNAME], db)
    except Exception:
        return fail("migration_db_unavailable", "Chưa đọc được cấu hình cũ; chưa đổi webhook.")
    old = settings.get(SETTING_KEY_BOT_TOKEN, "")
    if old and not _is_masked_placeholder(old) and not hmac.compare_digest(old, token):
        return fail("migration_token_mismatch", "Token ENV không khớp bot hiện có; chưa đổi webhook.")
    expected_name = _clean_bot_username(settings.get(SETTING_KEY_BOT_USERNAME) or os.getenv("CUSTOMER_TELEGRAM_BOT_USERNAME") or DEFAULT_CUSTOMER_BOT_USERNAME)
    ok, _, me, _ = _call_telegram_bot_method_with_retry(token, "getMe", use_get=True, http_get=http_get, http_post=http_post, timeout=5)
    actual_raw = str((me.get("result") or {}).get("username") or "").strip() if ok else ""
    actual_name = _clean_bot_username(actual_raw) if re.fullmatch(r"[A-Za-z0-9_]{5,32}", actual_raw) else ""
    if not actual_name or actual_name.lower() != expected_name.lower():
        return fail("migration_identity_mismatch", "Chưa xác minh ENV đúng bot khách hiện có; chưa đổi webhook.")
    url = expected_url("customer")
    ok, _, _, _ = _call_telegram_bot_method_with_retry(token, "setWebhook", payload={"url": url, "secret_token": secret, "allowed_updates": ["message", "callback_query"], "drop_pending_updates": False}, http_get=http_get, http_post=http_post, timeout=5)
    if not ok:
        return fail("migration_setup_failed", "Telegram chưa xác nhận webhook; giữ chế độ tương thích.")
    ok, _, info, _ = _call_telegram_bot_method_with_retry(token, "getWebhookInfo", use_get=True, http_get=http_get, http_post=http_post, timeout=5)
    remote = (info.get("result") or {}) if ok else {}
    if not ok or remote.get("url") != url or not mark_switched("customer", url, db):
        return fail("migration_confirmation_failed", "Chưa xác nhận URL/marker; giữ chế độ tương thích.")
    # Persist only public metadata; never overwrite either legacy credential.
    _write_db_settings_map({SETTING_KEY_BOT_USERNAME: actual_name, SETTING_KEY_WEBHOOK_STRICT: "1",
        SETTING_KEY_WEBHOOK_INFO: json.dumps({"url": url, "expected_url": url, "bot_username": actual_name,
            "pending_update_count": int(remote.get("pending_update_count") or 0),
            "synced_at": models.format_datetime_vn(now_gmt7())}, ensure_ascii=False)}, db=db)
    return {"ok": True, "success": True, "migration_complete": True, "configured": True, "has_token": True,
            "has_webhook_secret": True, "token_source": "env", "bot_username": actual_name,
            "webhook_url": url, "expected_url": url, "url_matches": True,
            "pending_update_count": int(remote.get("pending_update_count") or 0),
            "msg": "Đã xác minh webhook ENV của bot khách; khóa cũ được giữ để hoàn tác."}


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
    from services.telegram_env_migration import migration_enabled
    if migration_enabled():
        return _sync_customer_env_migration(bot_token, bot_username, db=db, http_get=http_get, http_post=http_post)
    cur_cfg = get_customer_bot_config(db=db)
    raw_input_token = str(bot_token or "").strip()
    env_only = str(os.environ.get("DTH_TELEGRAM_ENV_ONLY") or "").lower() in ("1", "true", "yes")
    if env_only and (not cur_cfg.get("has_webhook_secret") or (raw_input_token and not _is_masked_placeholder(raw_input_token))):
        return {"ok": False, "success": False, "error": "env_credentials_required", "status_code": 400,
                "msg": "Cấu hình lại token và webhook secret trong biến môi trường; không lưu khóa vào DB."}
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
        timeout=5.0,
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

    webhook_secret = str(cur_cfg.get("webhook_secret") or "").strip() or secrets.token_urlsafe(32)
    webhook_url = _resolve_customer_webhook_url()

    # Persist generated secret BEFORE calling Telegram setWebhook so the DB is always in sync
    # with the secret sent to Telegram (prevents 403 mismatch if DB write fails after setWebhook).
    if not env_only and (not str(cur_cfg.get("webhook_secret") or "").strip() or using_new_token):
        pre_updates = {
            SETTING_KEY_WEBHOOK_SECRET: webhook_secret,
            SETTING_KEY_BOT_USERNAME: real_username,
        }
        if using_new_token:
            pre_updates[SETTING_KEY_BOT_TOKEN] = token
        _write_db_settings_map(pre_updates, db=db)

    ok_set, code_set, _body_set, err_set = _call_telegram_bot_method_with_retry(
        token=token,
        method="setWebhook",
        payload={
            "url": webhook_url,
            "secret_token": webhook_secret,
            "allowed_updates": ["message", "callback_query"],
            "drop_pending_updates": False,
        },
        use_get=False,
        http_get=http_get,
        http_post=http_post,
        timeout=5.0,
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

    # Register slash commands menu (/start, /menu, /nap, /sodu, /lichsu, /dattruoc, /partner, /help)
    commands_synced = False
    try:
        from services.tg_shop_keyboards import get_bot_commands_payload

        ok_cmds, _c_code, _c_body, _c_err = _call_telegram_bot_method_with_retry(
            token=token,
            method="setMyCommands",
            payload={"commands": get_bot_commands_payload()},
            use_get=False,
            http_get=http_get,
            http_post=http_post,
            timeout=5.0,
        )
        commands_synced = bool(ok_cmds)
    except Exception as cmd_exc:
        logger.warning("[sync_customer_bot_webhook setMyCommands warning] %s", cmd_exc)

    ok_info, _code_info, body_info, err_info = _call_telegram_bot_method_with_retry(
        token=token,
        method="getWebhookInfo",
        use_get=True,
        http_get=http_get,
        http_post=http_post,
        timeout=5.0,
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
    if env_only:
        db_updates.pop(SETTING_KEY_WEBHOOK_SECRET, None)
        db_updates.pop(SETTING_KEY_BOT_TOKEN, None)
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
        "commands_synced": commands_synced,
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


_TG_HTML_TAG_RE = re.compile(r"<(/?)([a-zA-Z0-9-]+)(?:\s[^>]*)?>")


def _safe_truncate_telegram_html(raw_html: str, max_len: int) -> str:
    """Scrub partner brands and truncate Telegram HTML safely within `max_len` without breaking tags or entities."""
    s = _scrub_partner_brands(raw_html)
    if len(s) <= max_len:
        return s

    out_parts: list[str] = []
    out_len = 0
    stack: list[str] = []

    def _closing_len(stk: list[str]) -> int:
        return sum(len(t) + 3 for t in stk)

    def _append_ellipsis() -> None:
        nonlocal out_len
        if out_len + 3 + _closing_len(stack) <= max_len:
            out_parts.append("...")
            out_len += 3

    pos = 0
    for m in _TG_HTML_TAG_RE.finditer(s):
        plain = s[pos : m.start()]
        if plain:
            avail = max_len - 3 - _closing_len(stack) - out_len
            if len(plain) > avail:
                piece = plain[: max(0, avail)]
                amp_idx = piece.rfind("&")
                if amp_idx != -1 and ";" not in piece[amp_idx:]:
                    piece = piece[:amp_idx]
                lt_idx = piece.rfind("<")
                if lt_idx != -1:
                    piece = piece[:lt_idx]
                if piece:
                    out_parts.append(piece)
                    out_len += len(piece)
                _append_ellipsis()
                break
            out_parts.append(plain)
            out_len += len(plain)

        tag_str = m.group(0)
        is_close = m.group(1) == "/"
        tag_name = m.group(2).lower()
        if not is_close:
            close_cost = len(tag_name) + 3
            if out_len + len(tag_str) + 3 + _closing_len(stack) + close_cost > max_len:
                _append_ellipsis()
                break
            out_parts.append(tag_str)
            out_len += len(tag_str)
            stack.append(tag_name)
        else:
            if stack and stack[-1] == tag_name:
                if out_len + len(tag_str) <= max_len:
                    out_parts.append(tag_str)
                    out_len += len(tag_str)
                    stack.pop()
                else:
                    break
        pos = m.end()
    else:
        tail = s[pos:]
        if tail:
            avail = max_len - 3 - _closing_len(stack) - out_len
            if len(tail) > avail:
                piece = tail[: max(0, avail)]
                amp_idx = piece.rfind("&")
                if amp_idx != -1 and ";" not in piece[amp_idx:]:
                    piece = piece[:amp_idx]
                lt_idx = piece.rfind("<")
                if lt_idx != -1:
                    piece = piece[:lt_idx]
                if piece:
                    out_parts.append(piece)
                    out_len += len(piece)
                _append_ellipsis()
            else:
                out_parts.append(tail)
                out_len += len(tail)

    for tag_name in reversed(stack):
        out_parts.append(f"</{tag_name}>")
    return "".join(out_parts)[:max_len]


def _sanitize_reply_markup(reply_markup: dict | None, for_edit: bool = False) -> dict | None:
    """Ensure inline_keyboard callback_data strictly <= 64 UTF-8 bytes and skip non-inline markups on edits."""
    if not isinstance(reply_markup, dict) or not reply_markup:
        return None
    if for_edit and "inline_keyboard" not in reply_markup:
        return None
    if "inline_keyboard" not in reply_markup or not isinstance(reply_markup["inline_keyboard"], list):
        return reply_markup
    clean_rows = []
    for row in reply_markup["inline_keyboard"]:
        if not isinstance(row, list):
            continue
        clean_row = []
        for btn in row:
            if not isinstance(btn, dict):
                continue
            b = dict(btn)
            if "callback_data" in b and b["callback_data"] is not None:
                cb_str = str(b["callback_data"])
                cb_bytes = cb_str.encode("utf-8")
                if len(cb_bytes) > 64:
                    cb_str = cb_bytes[:64].decode("utf-8", errors="ignore")
                b["callback_data"] = cb_str
            clean_row.append(b)
        if clean_row:
            clean_rows.append(clean_row)
    out = dict(reply_markup)
    out["inline_keyboard"] = clean_rows
    return out


def send_customer_message_with_id(
    chat_id: str,
    text: str,
    reply_markup: dict | None = None,
    parse_mode: str = "HTML",
    timeout: float = 8.0,
    retry_after_limit: float = 2.0,
) -> tuple[bool, int | None, str]:
    token = _get_customer_bot_token()
    if not token:
        return False, None, "CUSTOMER_TELEGRAM_BOT_TOKEN is not configured."

    safe_text = _safe_truncate_telegram_html(text, 4096) if str(parse_mode).upper() == "HTML" else _scrub_partner_brands(text)[:4096]
    safe_markup = _sanitize_reply_markup(reply_markup, for_edit=False)
    payload: dict = {
        "chat_id": str(chat_id),
        "text": safe_text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    if safe_markup:
        payload["reply_markup"] = safe_markup

    ok, code, data, reason = _call_telegram_bot_method_with_retry(token, "sendMessage", payload, timeout=timeout, retry_after_limit=retry_after_limit)
    if ok:
        result = data.get("result") if isinstance(data.get("result"), dict) else {}
        try:
            msg_id = int(result["message_id"]) if result.get("message_id") is not None else None
        except (TypeError, ValueError):
            msg_id = None
        return True, msg_id, "ok"
    logger.warning("Customer Telegram sendMessage failed (status=%s)", code)
    return False, None, reason or f"HTTP {code}"


def send_customer_message(
    chat_id: str,
    text: str,
    reply_markup: dict | None = None,
    parse_mode: str = "HTML",
    timeout: float = 8.0,
    retry_after_limit: float = 2.0,
) -> tuple[bool, str]:
    ok, _msg_id, err = send_customer_message_with_id(
        chat_id,
        text,
        reply_markup=reply_markup,
        parse_mode=parse_mode,
        timeout=timeout,
        retry_after_limit=retry_after_limit,
    )
    return ok, err


def edit_customer_message(
    chat_id: str,
    message_id: int | None,
    text: str,
    reply_markup: dict | None = None,
    parse_mode: str = "HTML",
    timeout: float = 8.0,
) -> tuple[bool, str]:
    """Update an existing bot message in place (`editMessageText`), falling back to `sendMessage` if needed."""
    token = _get_customer_bot_token()
    if not token:
        return False, "CUSTOMER_TELEGRAM_BOT_TOKEN is not configured."

    if message_id is None:
        return send_customer_message(chat_id, text, reply_markup=reply_markup, parse_mode=parse_mode, timeout=timeout)

    safe_text = _safe_truncate_telegram_html(text, 4096) if str(parse_mode).upper() == "HTML" else _scrub_partner_brands(text)[:4096]
    safe_markup = _sanitize_reply_markup(reply_markup, for_edit=True)
    payload: dict = {
        "chat_id": str(chat_id),
        "message_id": int(message_id),
        "text": safe_text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    if safe_markup:
        payload["reply_markup"] = safe_markup

    url = f"https://api.telegram.org/bot{token}/editMessageText"
    try:
        resp = pooled_post(url, json=payload, requests_mod=requests, timeout=timeout)
        data = {}
        try:
            data = resp.json() if resp.content else {}
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}
        if resp.status_code == 200 and data.get("ok"):
            return True, "ok"
        if resp.status_code == 429:
            return False, "Telegram giới hạn tốc độ. Vui lòng thử lại sau."
        desc_low = str(data.get("description") or "").lower()
        if "message is not modified" in desc_low:
            return True, "not_modified"
    except Exception as exc:
        logger.warning(
            "[customer_bot editMessageText fallback] chat=%s msg=%s: %s",
            chat_id,
            message_id,
            _scrub_token_text(str(exc), token),
        )
    return send_customer_message(chat_id, text, reply_markup=reply_markup, parse_mode=parse_mode, timeout=timeout)


def send_customer_document(
    chat_id: str,
    filename: str,
    file_bytes: bytes,
    caption: str = "",
    reply_markup: dict | None = None,
    parse_mode: str = "HTML",
    timeout: float = 12.0,
) -> tuple[bool, str]:
    """Send a `.txt` or binary document to a customer via isolated `CUSTOMER_TELEGRAM_BOT_TOKEN`."""
    token = _get_customer_bot_token()
    if not token:
        return False, "CUSTOMER_TELEGRAM_BOT_TOKEN is not configured."

    safe_caption = _safe_truncate_telegram_html(caption, 1024) if str(parse_mode).upper() == "HTML" else _scrub_partner_brands(caption)[:1024]
    safe_markup = _sanitize_reply_markup(reply_markup, for_edit=False)
    url = f"https://api.telegram.org/bot{token}/sendDocument"
    form_data: dict = {
        "chat_id": str(chat_id),
        "parse_mode": parse_mode,
    }
    if safe_caption:
        form_data["caption"] = safe_caption
    if safe_markup:
        form_data["reply_markup"] = json.dumps(safe_markup, ensure_ascii=False)

    try:
        resp = pooled_post(
            url,
            data=form_data,
            files={"document": (str(filename or "delivery.txt"), file_bytes, "text/plain; charset=utf-8")},
            requests_mod=requests,
            timeout=timeout,
        )
        if resp.status_code == 200:
            data = resp.json() if resp.content else {}
            if isinstance(data, dict) and data.get("ok"):
                return True, "ok"
            return False, str((data or {}).get("description") or "Telegram sendDocument returned not-ok")
        return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        safe_err = _scrub_token_text(str(exc), token)
        logger.warning("[customer_bot sendDocument error] chat=%s: %s", chat_id, safe_err)
        return False, safe_err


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

    safe_caption = _safe_truncate_telegram_html(caption, 1024) if str(parse_mode).upper() == "HTML" else _scrub_partner_brands(caption)[:1024]
    safe_markup = _sanitize_reply_markup(reply_markup, for_edit=False)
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
            if safe_markup:
                form_data["reply_markup"] = json.dumps(safe_markup, ensure_ascii=False)
            resp = pooled_post(
                url,
                data=form_data,
                files={"photo": ("vietqr.png", img_bytes, "image/png")},
                requests_mod=requests,
                timeout=5,
            )
        else:
            payload: dict = {
                "chat_id": str(chat_id),
                "photo": raw_photo,
                "caption": safe_caption,
                "parse_mode": parse_mode,
            }
            if safe_markup:
                payload["reply_markup"] = safe_markup
            resp = pooled_post(url, json=payload, requests_mod=requests, timeout=5)

        if resp.status_code == 200:
            data = resp.json() if resp.content else {}
            if isinstance(data, dict) and data.get("ok"):
                return True, "ok"
            return False, str((data or {}).get("description") or "Telegram sendPhoto returned not-ok")
        return False, f"HTTP {resp.status_code}"
    except Exception as exc:
        safe_err = _scrub_token_text(str(exc), token)
        logger.warning("[customer_bot sendPhoto error] chat=%s: %s", chat_id, safe_err)
        return False, safe_err


def send_customer_chat_action(chat_id: str, action: str = "typing", timeout: float = 1.5) -> bool:
    """Send live typing/upload indicator so the customer bot feels responsive."""
    token = _get_customer_bot_token()
    cid = str(chat_id or "").strip()
    if not token or not cid or action not in ("typing", "upload_photo", "upload_document"):
        return False
    url = f"https://api.telegram.org/bot{token}/sendChatAction"
    try:
        resp = pooled_post(
            url,
            json={"chat_id": cid, "action": action},
            requests_mod=requests,
            timeout=timeout,
        )
        return resp.status_code == 200
    except Exception:
        return False


def answer_callback_query(callback_query_id: str, text: str = "", show_alert: bool = False, url: str = "",
                          token: str = "") -> bool:
    token = token or _get_customer_bot_token()
    cb_id = str(callback_query_id or "").strip()
    if not token or not cb_id:
        return False
    endpoint = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
    payload: dict = {"callback_query_id": cb_id}
    if text:
        payload["text"] = _scrub_partner_brands(text)[:200]
    if show_alert:
        payload["show_alert"] = True
    if url:
        payload["url"] = url
    try:
        resp = pooled_post(endpoint, json=payload, requests_mod=requests, timeout=3)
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


def broadcast_new_stock_to_customers(
    product_id: int,
    event_type: str = "restock",
    added_count: int = 0,
    db=None,
    max_recipients: int = 200,
) -> dict:
    """
    Notify ALL Telegram-linked customers (active subscribed `TelegramSubscriber` + non-banned
    `TelegramWalletUser`, deduplicated by chat_id) when a new item is added or restocked.
    """
    token = _get_customer_bot_token(db=db)
    if not token:
        return {"ok": False, "skipped": True, "reason": "no_token", "sent": 0, "total_targets": 0}

    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        from services.tg_shop_i18n import fmt_usdt, fmt_vnd
        from services.tg_shop_stock_service import get_product_detail
        from services.tg_shop_wallet_service import get_exchange_rate_usdt

        rate = get_exchange_rate_usdt(db=sess)
        detail = get_product_detail(int(product_id), lang="vi", exchange_rate_usdt=rate, db=sess)
        if detail is None or not bool(detail.get("is_active", True)):
            return {"ok": False, "skipped": True, "reason": "product_inactive", "sent": 0, "total_targets": 0}

        targets: set[str] = set()
        if hasattr(models, "TelegramSubscriber"):
            subs = (
                sess.query(models.TelegramSubscriber.chat_id)
                .filter(
                    models.TelegramSubscriber.is_subscribed == True,  # noqa: E712
                    models.TelegramSubscriber.is_blocked == False,  # noqa: E712
                )
                .all()
            )
            for (cid,) in subs:
                c = str(cid or "").strip()
                if c:
                    targets.add(c)
        if hasattr(models, "TelegramWalletUser"):
            users = (
                sess.query(models.TelegramWalletUser.chat_id)
                .filter(models.TelegramWalletUser.is_banned == False)  # noqa: E712
                .all()
            )
            for (cid,) in users:
                c = str(cid or "").strip()
                if c:
                    targets.add(c)

        target_list = sorted(targets)[: max(1, int(max_recipients or 200))]
        if not target_list:
            return {"ok": True, "sent": 0, "failed": 0, "total_targets": 0}

        pid = int(detail["id"])
        is_unlim = bool(detail.get("unlimited_stock"))
        stock_cnt = int(detail.get("stock") or 0)
        headline = (
            "🆕 <b>MẶT HÀNG MỚI VỀ KHO DTHUB!</b>"
            if event_type == "new_item"
            else "🔥 <b>KHO DTHUB VỪA BỔ SUNG HÀNG MỚI!</b>"
        )
        qty_line = (
            "∞ <b>Không giới hạn (luôn sẵn sàng)</b>"
            if is_unlim
            else (
                f"<b>+{int(added_count)}</b> (Sẵn sàng: <b>{stock_cnt}</b>)"
                if added_count > 0
                else f"<b>{stock_cnt}</b> sản phẩm"
            )
        )
        msg = (
            f"{headline}\n"
            "<blockquote>"
            f"• Sản phẩm: <b>{_esc(detail['name'])}</b>\n"
            f"• Danh mục: <b>{_esc(detail.get('category_name') or 'Kho số')}</b>\n"
            f"• Giá bán: <b>{fmt_vnd(detail['price_vnd'])}</b> (≈ <b>{fmt_usdt(detail['price_vnd'], rate)} USDT</b>)\n"
            f"• Tồn kho: {qty_line}\n"
            f"• Bảo hành: {_esc(detail.get('warranty_desc') or 'DTHub 24/7')}"
            "</blockquote>\n"
            "👇 <i>Bấm nút bên dưới để xem &amp; đặt mua ngay trên Telegram!</i>"
        )
        kb = {
            "inline_keyboard": [
                [
                    {"text": "🛒 Xem & Mua Ngay", "callback_data": f"shop:prod:{pid}"},
                    {"text": "🛍 Mở Kho Hàng", "callback_data": "shop:cats:1"},
                ]
            ]
        }
        sent = 0
        failed = 0
        for cid in target_list:
            ok, _err = send_customer_message(cid, msg, reply_markup=kb, timeout=3.0)
            if ok:
                sent += 1
            else:
                failed += 1
        return {
            "ok": True,
            "sent": sent,
            "failed": failed,
            "total_targets": len(target_list),
            "product_id": pid,
            "event_type": event_type,
        }
    except Exception as exc:
        logger.warning("[broadcast_new_stock_to_customers error] prod=%s: %s", product_id, exc)
        return {"ok": False, "sent": 0, "error": str(exc)}
    finally:
        if own_db:
            sess.close()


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
            order_svc_type = str(order.get("service_type") or "").strip().lower()
        else:
            oid = str(getattr(order, "order_id", None) or getattr(order, "batch_code", None) or "").strip().upper()
            raw_zalo = str(getattr(order, "zalo", None) or "").strip()
            pkg_name = str(
                getattr(order, "package_name", None)
                or getattr(order, "service_type", None)
                or "Dịch vụ DTHub"
            ).strip()
            order_svc_type = str(getattr(order, "service_type", None) or "").strip().lower()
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

        from services.telegram_order_access import order_recipient_chat
        direct_chat_id = order_recipient_chat(sess, oid)
        if not direct_chat_id:
            return {"ok": True, "sent": 0, "skipped": True, "reason": "no_verified_recipient"}

        from services.telegram_order_notifications import normalized_event, claim_notification, finish_notification
        ev = normalized_event(event_type or "PAID")
        info = extra_info if isinstance(extra_info, dict) else {}
        safe_oid = _esc(oid or "DTH")
        safe_pkg = _esc(pkg_name)
        amt_str = _esc(format_currency_vnd(amount)) if amount > 0 else ""

        public_base = _resolve_public_base_url()
        track_url = (f"{public_base}/tra-cuu" if oid.startswith("CART") else f"{public_base}/track/{urllib.parse.quote(oid)}") if oid else public_base
        review_url = _build_order_review_url(oid)

        if ev in ("COMPLETED", "DONE", "SUCCESS"):
            lines = [
                f"<b>Đơn hàng #{safe_oid} đã hoàn tất!</b>",
                f"• Dịch vụ: <b>{safe_pkg}</b>",
            ]
            if amt_str:
                lines.append(f"• Giá trị: <b>{amt_str}</b>")
            lines.append("• Trạng thái: <b>Hoàn thành</b>")
            lines.append(
                f"\n⭐ <a href=\"{_esc(review_url)}\">Đánh giá đơn</a> để nhận <b>voucher 3%–5%</b> (2.000đ – 10.000đ) cho lần sau."
            )
            lines.append("Cảm ơn bạn đã sử dụng DTHub!")
        elif ev in ("VOUCHER_REFUND", "REFUND_VOUCHER", "VOUCHER_ISSUED") or (ev == "REFUNDED" and (info.get("code") or info.get("voucher_code"))):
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
        elif ev == "REFUNDED":
            lines = [f"<b>Đơn #{safe_oid} đã được hoàn tiền.</b>", f"• Dịch vụ: <b>{safe_pkg}</b>", "• Kiểm tra thông tin hoàn tiền trên DTHub."]
        elif ev in ("FAILED", "CANCELLED", "CANCELED", "EXPIRED", "HOT_TARGET_PAUSED"):
            detail = {"FAILED": "Đơn gặp sự cố, đang chờ hỗ trợ.", "CANCELLED": "Đơn đã được hủy.", "CANCELED": "Đơn đã được hủy.", "EXPIRED": "Đơn đã hết hạn.", "HOT_TARGET_PAUSED": "Đơn đang tạm dừng."}[ev]
            lines = [f"<b>Cập nhật đơn #{safe_oid}</b>", f"• Dịch vụ: <b>{safe_pkg}</b>", f"• {detail}"]
        elif ev in ("PROCESSING", "IN_PROGRESS", "RUNNING", "PARTIAL"):
            lines = [f"<b>Cập nhật đơn #{safe_oid}</b>", f"• Dịch vụ: <b>{safe_pkg}</b>", "• Đơn đang xử lý."]
        elif ev in ("PAID", "PAYMENT_CONFIRMED"):
            lines = [
                f"<b>Đã nhận thanh toán đơn #{safe_oid}!</b>",
                f"• Dịch vụ: <b>{safe_pkg}</b>",
            ]
            if amt_str:
                lines.append(f"• Số tiền: <b>{amt_str}</b>")
            if str(order_svc_type or "").strip().lower() == "premium":
                lines.append("• Trạng thái: <b>Đã khớp chuyển khoản — chờ Admin bàn giao</b>")
                lines.append("\n📩 Vui lòng nhắn riêng cho Admin qua Telegram <b>@dth260106</b> kèm mã đơn <code>#" + safe_oid + "</code> để nhận hàng!")
            else:
                lines.append("• Trạng thái: <b>Đã khớp chuyển khoản — hệ thống đang tự động chạy</b>")
                lines.append("\nDTHub sẽ nhắn ngay cho bạn khi đơn hoàn tất!")

        else:
            return {"ok": False, "sent": 0, "reason": "unknown_event_type"}

        msg_text = "\n".join(lines)
        kb_rows = []
        if ev in ("PAID", "PAYMENT_CONFIRMED") and order_svc_type == "premium":
            prefill = urllib.parse.quote(f"Xin chào Admin, mình gửi mã đơn #{oid} để nhận hàng ạ!")
            kb_rows.append([{"text": "📩 Nhắn Admin @dth260106", "url": f"https://t.me/dth260106?text={prefill}"}])
        if ev in ("COMPLETED", "DONE", "SUCCESS"):
            kb_rows.append([{"text": "⭐ Đánh giá đơn nhận Voucher 3%–5%", "url": review_url}])
        if ev in ("PAID", "PAYMENT_CONFIRMED", "COMPLETED", "DONE", "SUCCESS"):
            points_note, lumi_row = customer_account.order_note(oid, direct_chat_id)
            msg_text += "" if ev.startswith("PA") else points_note  # Told once, when the order is done.
            if lumi_row:
                kb_rows.append(lumi_row)
        kb_rows.extend([
            [{"text": "Xem chi tiết đơn trên DTHub", "url": track_url}],
            [{"text": "Đặt thêm dịch vụ nhanh", "callback_data": "menu:new"}],
        ])
        kb = {"inline_keyboard": kb_rows}

        sent_count = 0
        try:
            target_subs: dict[str, models.TelegramSubscriber | None] = {}
            if direct_chat_id and direct_chat_id not in target_subs:
                direct_row = (
                    sess.query(models.TelegramSubscriber)
                    .filter(models.TelegramSubscriber.chat_id == direct_chat_id)
                    .first()
                )
                if direct_row is None or not bool(direct_row.is_blocked):
                    target_subs[direct_chat_id] = direct_row

            for cid, sub_row in target_subs.items():
                receipt = claim_notification(oid, ev, cid, info)
                if not receipt:
                    continue
                ok_send = False
                blocked = False
                try:
                    ok_send, err_send = send_customer_message(cid, msg_text, reply_markup=kb, timeout=3.0, retry_after_limit=0)
                    blocked = not ok_send and ("403" in str(err_send or "") or "blocked" in str(err_send or "").lower())
                    if ok_send:
                        sent_count += 1
                        if sub_row is not None:
                            sub_row.last_active_at = now_gmt7()
                    elif blocked and sub_row is not None:
                        sub_row.is_blocked = True
                finally:
                    finish_notification(receipt, bool(ok_send), blocked=blocked)
            if target_subs:
                sess.commit()
        except Exception as db_exc:
            try:
                sess.rollback()
            except Exception:
                pass
            logger.warning("[notify_customer_order_status db warning] order=%s: %s", oid, db_exc)

        return {"ok": sent_count > 0, "sent": sent_count, "event_type": ev, "order_id": oid}
    except Exception as exc:
        if sess is not None:
            try:
                sess.rollback()
            except Exception:
                pass
        logger.warning("[notify_customer_order_status error] %s", exc)
        return {"ok": False, "sent": 0, "error": str(exc)}
    finally:
        if own_db and sess is not None:
            try:
                sess.close()
            except Exception:
                pass


_MAINTENANCE_SERVICE_META: dict[str, tuple[str, str]] = {
    "hotlike": ("Tăng Hot Liên Quân", "hotlike"),
    "fire": ("Tăng Hot Lửa Liên Quân", "hotlike"),
    "moment": ("Tăng Hot Khoảnh Khắc Liên Quân", "hotlike"),
    "locket": ("Locket Gold iOS", "locket"),
    "chungsuc": ("Chung Sức Liên Quân", "chungsuc"),
    "mxh": ("Dịch Vụ MXH", "mxh"),
    "premium": ("Chợ Premium", "premium"),
}


def _phone_lookup_variants(clean_zalo: str) -> list[str]:
    if not clean_zalo:
        return []
    variants = [clean_zalo]
    if clean_zalo.startswith("0") and len(clean_zalo) >= 9:
        variants.append("84" + clean_zalo[1:])
        variants.append("+84" + clean_zalo[1:])
    return variants


def _resolve_subscriber_row_for_chat(sess, chat_id: str):
    sub_cls = getattr(models, "TelegramSubscriber", None)
    if sub_cls is None or not chat_id:
        return None
    try:
        return sess.query(sub_cls).filter(sub_cls.chat_id == chat_id).first()
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        return None


def _resolve_chat_id_for_maintenance_phone(
    sess,
    clean_zalo: str,
    cache: dict[str, tuple[str, object | None]],
) -> tuple[str, object | None]:
    """Lookup linked Telegram chat_id for a Zalo phone across active subscriber/link models."""
    if not clean_zalo:
        return "", None
    if clean_zalo in cache:
        return cache[clean_zalo]

    variants = _phone_lookup_variants(clean_zalo)
    sub_cls = getattr(models, "TelegramSubscriber", None)
    if sub_cls is not None:
        try:
            sub_rows = sess.query(sub_cls).filter(sub_cls.zalo_phone.in_(variants)).all()
            for srow in sub_rows:
                cid = str(getattr(srow, "chat_id", "") or "").strip()
                if cid and not bool(getattr(srow, "is_blocked", False)):
                    res = (cid, srow)
                    cache[clean_zalo] = res
                    return res
            if sub_rows and all(bool(getattr(srow, "is_blocked", False)) for srow in sub_rows):
                cache[clean_zalo] = ("", sub_rows[0])
                return cache[clean_zalo]
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass

    for cls_name in ("TelegramCustomerLink", "TelegramUser", "TelegramWalletUser", "TelegramCustomerSession"):
        cls_obj = getattr(models, cls_name, None)
        if cls_obj is None:
            continue
        phone_col = getattr(cls_obj, "zalo_phone", None) or getattr(cls_obj, "phone", None)
        if phone_col is None:
            continue
        try:
            rows = sess.query(cls_obj).filter(phone_col.in_(variants)).all()
            for r in rows:
                if bool(getattr(r, "is_banned", False)) or bool(getattr(r, "is_blocked", False)):
                    continue
                cid = str(getattr(r, "telegram_chat_id", None) or getattr(r, "chat_id", None) or "").strip()
                if cid:
                    sub_row = _resolve_subscriber_row_for_chat(sess, cid)
                    if sub_row is not None and bool(getattr(sub_row, "is_blocked", False)):
                        continue
                    cache[clean_zalo] = (cid, sub_row)
                    return cache[clean_zalo]
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass

    cache[clean_zalo] = ("", None)
    return "", None


def _resolve_chat_id_for_maintenance_username(
    sess,
    raw_username: str,
    cache: dict[str, tuple[str, object | None]],
) -> tuple[str, object | None]:
    """Case-insensitive Telegram @username lookup fallback via TelegramSubscriber and wallet/session tables."""
    clean_uname = str(raw_username or "").strip().lstrip("@").lower()
    if not clean_uname:
        return "", None
    if clean_uname in cache:
        return cache[clean_uname]

    from sqlalchemy import func

    sub_cls = getattr(models, "TelegramSubscriber", None)
    if sub_cls is not None and hasattr(sub_cls, "username"):
        try:
            sub_rows = (
                sess.query(sub_cls)
                .filter(func.lower(sub_cls.username) == clean_uname)
                .all()
            )
            for srow in sub_rows:
                cid = str(getattr(srow, "chat_id", "") or "").strip()
                if cid and not bool(getattr(srow, "is_blocked", False)):
                    res = (cid, srow)
                    cache[clean_uname] = res
                    return res
            if sub_rows and all(bool(getattr(srow, "is_blocked", False)) for srow in sub_rows):
                cache[clean_uname] = ("", sub_rows[0])
                return cache[clean_uname]
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass

    for cls_name in ("TelegramWalletUser", "TelegramCustomerSession", "TelegramUser"):
        cls_obj = getattr(models, cls_name, None)
        if cls_obj is None:
            continue
        uname_col = getattr(cls_obj, "username", None) or getattr(cls_obj, "telegram_username", None)
        if uname_col is None:
            continue
        try:
            rows = sess.query(cls_obj).filter(func.lower(uname_col) == clean_uname).all()
            for r in rows:
                if bool(getattr(r, "is_banned", False)) or bool(getattr(r, "is_blocked", False)):
                    continue
                cid = str(getattr(r, "telegram_chat_id", None) or getattr(r, "chat_id", None) or "").strip()
                if cid:
                    sub_row = _resolve_subscriber_row_for_chat(sess, cid)
                    if sub_row is not None and bool(getattr(sub_row, "is_blocked", False)):
                        continue
                    cache[clean_uname] = (cid, sub_row)
                    return cache[clean_uname]
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass

    cache[clean_uname] = ("", None)
    return "", None


def notify_maintenance_reopen_for_service(
    service_key: str,
    service_label: str = "",
    db=None,
) -> dict:
    """
    Notify subscribers with PENDING `MaintenanceAlert` rows when a service reopens after maintenance.
    Safe no-op when `MaintenanceAlert` model/table is missing or Customer Bot token is unconfigured.
    """
    s_key = str(service_key or "").strip().lower()[:64]
    if not s_key:
        return {
            "ok": True,
            "service_key": "",
            "total": 0,
            "sent": 0,
            "notified": 0,
            "skipped": True,
            "reason": "empty_service_key",
        }

    alert_cls = getattr(models, "MaintenanceAlert", None)
    if alert_cls is None:
        try:
            models_mod = importlib.import_module("models")
            alert_cls = getattr(models_mod, "MaintenanceAlert", None)
        except Exception:
            alert_cls = None
    if alert_cls is None:
        return {
            "ok": True,
            "service_key": s_key,
            "total": 0,
            "sent": 0,
            "notified": 0,
            "skipped": True,
            "reason": "maintenance_alert_model_unavailable",
        }

    own_db = db is None
    sess = None
    try:
        sess = _new_session() if own_db else db
        bot_cfg = get_customer_bot_config(db=sess)
        bot_token = str(bot_cfg.get("token") or "").strip()

        email_sent_count = 0
        try:
            from services.revenue_automation import dispatch_email_reopen_alerts
            default_lbl_tmp, default_tab_tmp = _MAINTENANCE_SERVICE_META.get(s_key, (s_key, urllib.parse.quote(s_key)))
            em_res = dispatch_email_reopen_alerts(
                s_key,
                str(service_label or "").strip() or default_lbl_tmp,
                f"{_resolve_public_base_url()}/?tab={default_tab_tmp}",
                db=sess,
                defer_status_for_telegram=bool(bot_token),
            )
            email_sent_count = int(em_res.get("email_sent") or 0)
            if email_sent_count > 0 and own_db and not bot_token:
                sess.commit()
        except Exception as em_exc:
            logger.debug("[notify_maintenance_reopen email hook skipped] %s: %s", s_key, em_exc)

        if not bot_token:
            return {
                "ok": True,
                "service_key": s_key,
                "total": email_sent_count,
                "sent": 0,
                "email_sent": email_sent_count,
                "notified": email_sent_count,
                "skipped": email_sent_count == 0,
                "reason": "token_not_configured",
            }

        from sqlalchemy import func
        try:
            pending_rows = (
                sess.query(alert_cls)
                .filter(
                    func.lower(alert_cls.service_key) == s_key,
                    func.upper(alert_cls.status) == "PENDING",
                )
                .order_by(alert_cls.id.asc())
                .all()
            )
        except Exception as query_exc:
            try:
                sess.rollback()
            except Exception:
                pass
            logger.warning("[notify_maintenance_reopen query skipped] service=%s: %s", s_key, query_exc)
            return {
                "ok": True,
                "service_key": s_key,
                "total": 0,
                "sent": 0,
                "notified": 0,
                "skipped": True,
                "reason": "table_unavailable",
            }

        default_label, default_tab = _MAINTENANCE_SERVICE_META.get(s_key, (s_key, urllib.parse.quote(s_key)))
        resolved_label = str(service_label or "").strip() or default_label
        public_base = _resolve_public_base_url()
        service_url = f"{public_base}/?tab={default_tab}"

        if not pending_rows:
            return {
                "ok": True,
                "service_key": s_key,
                "service_label": resolved_label,
                "total": 0,
                "sent": 0,
                "notified": 0,
                "service_url": service_url,
            }

        bot_username = _clean_bot_username(bot_cfg.get("bot_username") or DEFAULT_CUSTOMER_BOT_USERNAME)
        bot_web_url = f"https://t.me/{bot_username}?start=web"
        msg_text = (
            f"🟢 <b>Dịch vụ {_esc(resolved_label)} đã hoạt động trở lại!</b>\n\n"
            f"• Hệ thống vừa hoàn tất bảo trì cho <b>{_esc(resolved_label)}</b> và đã mở nhận đơn tự động 24/7.\n"
            f"• Đặt đơn ngay tại: <a href=\"{_esc(service_url)}\">{_esc(service_url)}</a>\n"
            f"• Bot CSKH DTHub: @{_esc(bot_username)}"
        )
        kb = {
            "inline_keyboard": [
                [{"text": f"🚀 Đặt {_scrub_partner_brands(resolved_label)} ngay", "url": service_url}],
                [{"text": f"🤖 Mở Bot @{bot_username}", "url": bot_web_url}],
            ]
        }

        now_dt = now_gmt7()
        phone_cache: dict[str, tuple[str, object | None]] = {}
        username_cache: dict[str, tuple[str, object | None]] = {}
        delivered_cids: dict[str, bool] = {}
        sent_count = 0
        notified_count = 0
        failed_count = 0
        skipped_no_recipient = 0

        for row in pending_rows:
            cid = str(getattr(row, "telegram_chat_id", None) or getattr(row, "chat_id", None) or "").strip()
            clean_zalo = _normalize_zalo_digits(getattr(row, "zalo_phone", "") or "")
            raw_tg_username = str(getattr(row, "telegram_username", "") or "").strip()
            sub_row = None

            if cid:
                sub_row = _resolve_subscriber_row_for_chat(sess, cid)
                if sub_row is not None and bool(getattr(sub_row, "is_blocked", False)):
                    skipped_no_recipient += 1
                    continue
            elif clean_zalo:
                cid, sub_row = _resolve_chat_id_for_maintenance_phone(sess, clean_zalo, phone_cache)

            if not cid and raw_tg_username:
                cid, sub_row = _resolve_chat_id_for_maintenance_username(sess, raw_tg_username, username_cache)

            if not cid:
                skipped_no_recipient += 1
                continue

            if cid in delivered_cids:
                if delivered_cids[cid]:
                    row.status = "NOTIFIED"
                    row.notified_at = now_dt
                    notified_count += 1
                continue

            ok_send, err_send = send_customer_message(
                cid,
                msg_text,
                reply_markup=kb,
                timeout=3.0,
            )
            delivered_cids[cid] = bool(ok_send)
            if ok_send:
                sent_count += 1
                row.status = "NOTIFIED"
                row.notified_at = now_dt
                notified_count += 1
                if sub_row is not None:
                    sub_row.last_active_at = now_dt
            else:
                failed_count += 1
                err_low = str(err_send or "").lower()
                if "403" in err_low or "blocked" in err_low:
                    if sub_row is not None:
                        sub_row.is_blocked = True

        if notified_count > 0 or failed_count > 0:
            try:
                sess.commit()
            except Exception as commit_exc:
                try:
                    sess.rollback()
                except Exception:
                    pass
                logger.warning("[notify_maintenance_reopen commit warning] service=%s: %s", s_key, commit_exc)
                return {
                    "ok": False,
                    "service_key": s_key,
                    "service_label": resolved_label,
                    "total": len(pending_rows),
                    "sent": sent_count,
                    "notified": 0,
                    "failed": failed_count,
                    "skipped_no_recipient": skipped_no_recipient,
                    "service_url": service_url,
                    "error": str(commit_exc),
                }

        return {
            "ok": True,
            "service_key": s_key,
            "service_label": resolved_label,
            "total": len(pending_rows),
            "sent": sent_count,
            "notified": notified_count,
            "failed": failed_count,
            "skipped_no_recipient": skipped_no_recipient,
            "service_url": service_url,
        }
    except Exception as exc:
        if sess is not None:
            try:
                sess.rollback()
            except Exception:
                pass
        logger.warning("[notify_maintenance_reopen_for_service error] service=%s: %s", s_key, exc)
        return {
            "ok": False,
            "service_key": s_key,
            "total": 0,
            "sent": 0,
            "notified": 0,
            "error": str(exc),
        }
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


def _main_menu_keyboard(lang: str = "vi") -> dict:
    from services.tg_shop_keyboards import build_main_inline_menu

    menu = build_main_inline_menu(lang)
    if customer_account.enabled():
        seen, rows = set(), []
        for row in customer_account.menu_rows(lang) + menu["inline_keyboard"]:  # Two labels for one place: keep the first.
            fresh = [item for item in row if item.get("callback_data") is None or item["callback_data"] not in seen]
            seen.update(item.get("callback_data") for item in fresh)
            rows += [fresh] if fresh else []
        menu["inline_keyboard"] = rows
        return menu
    menu["inline_keyboard"].append([{"text": "📦 Đơn của tôi", "callback_data": "ord:mine"}, {"text": "Liên kết tài khoản", "url": f"{_resolve_public_base_url()}/tai-khoan"}])
    return menu


def _get_live_services_enabled_for_bot(db=None) -> dict[str, bool]:
    """Read live ON/OFF service flags aligned with Web storefront (`ServiceConfig` -> `config.services_enabled`)."""
    cfg = config_manager.load_config() or {}
    raw_se = cfg.get("services_enabled") if isinstance(cfg.get("services_enabled"), dict) else {}
    flags: dict[str, bool] = {
        "chungsuc": bool(raw_se.get("chungsuc", True)),
        "hotlike": bool(raw_se.get("hotlike", True)),
        "locket": bool(raw_se.get("locket", True)),
        "mxh": bool(raw_se.get("mxh", True)),
        "premium": bool(raw_se.get("premium", True)),
    }
    own_db = db is None
    sess = _new_session() if own_db else db
    try:
        rows = sess.query(models.ServiceConfig).all()
        for r in rows:
            sk = str(getattr(r, "service_key", "") or "").strip().lower()
            if sk in flags:
                st_upper = str(getattr(r, "status_state", "") or "").strip().upper()
                flags[sk] = bool(r.is_active) and st_upper != "MAINTENANCE"
    except Exception:
        pass
    finally:
        if own_db:
            sess.close()
    return flags


def _fmt_min_price_tag(pkgs: list[dict]) -> str:
    prices = [int(p.get("amount") or 0) for p in pkgs if int(p.get("amount") or 0) > 0]
    if not prices:
        return ""
    return f"Từ {format_currency_vnd(min(prices))}"


def _build_live_service_hub_summary(db=None) -> tuple[str, dict]:
    """Build synchronized live Service Hub message & keyboard matching dth206.vercel.app 100%."""
    flags = _get_live_services_enabled_for_bot(db=db)
    lk_pkgs = _load_locket_packages_for_bot()
    prem_pkgs = _load_premium_packages_for_bot()
    cs_pkgs = _load_chungsuc_packages_for_bot() if flags.get("chungsuc") else []
    hl_pkgs = _build_hotlike_bot_packages()
    mxh_count = len(_load_mxh_packages_for_bot(platform="facebook", limit=200)) + len(
        _load_mxh_packages_for_bot(platform="tiktok", limit=200)
    )
    cfg = config_manager.load_config() or {}
    raw_mxh = cfg.get("services") if isinstance(cfg.get("services"), list) else []
    active_mxh_total = sum(
        1
        for s in raw_mxh
        if isinstance(s, dict)
        and s.get("active", True) is not False
        and s.get("is_active", True) is not False
        and s.get("is_maintenance") is not True
    )
    if active_mxh_total <= 0:
        active_mxh_total = mxh_count

    bundle_cnt = 0
    if db is not None:
        try:
            bundle_cnt = len(_load_bundle_packages_for_bot(db))
        except Exception:
            bundle_cnt = 0

    lines = [
        "<b>🛒 ĐẶT ĐƠN NHANH — ĐỒNG BỘ 100% VỚI DTHUB WEB</b>",
        "<blockquote>",
    ]
    rows: list[list[dict]] = [
        [{"text": "🛒 Kho Tài Khoản Giao Ngay (24/7)", "callback_data": "shop:cats:1"}]
    ]

    if flags.get("locket", True):
        lk_tag = f" ({len(lk_pkgs)} gói • {_fmt_min_price_tag(lk_pkgs)})" if lk_pkgs else ""
        lines.append(f"• 👑 Locket Gold: 🟢 Đang mở{lk_tag}")
        rows.append([{"text": f"👑 Nâng Cấp Locket Gold{lk_tag}", "callback_data": "menu:locket"}])
    else:
        lines.append("• 👑 Locket Gold: 🔧 Tạm bảo trì")
        rows.append([{"text": "👑 Locket Gold (Tạm bảo trì)", "callback_data": "menu:locket"}])

    if flags.get("premium", True):
        pr_tag = f" ({len(prem_pkgs)} gói • {_fmt_min_price_tag(prem_pkgs)})" if prem_pkgs else ""
        lines.append(f"• 💎 Chợ Premium: 🟢 Đang mở{pr_tag}")
        rows.append([{"text": f"💎 Tài Khoản Premium{pr_tag}", "callback_data": "menu:premium"}])
    else:
        lines.append("• 💎 Chợ Premium: 🔧 Tạm bảo trì")
        rows.append([{"text": "💎 Tài Khoản Premium (Tạm bảo trì)", "callback_data": "menu:premium"}])

    if flags.get("mxh", True):
        mxh_tag = f" ({active_mxh_total} dịch vụ)" if active_mxh_total > 0 else ""
        lines.append(f"• 🚀 MXH (8 nền tảng): 🟢 Đang mở{mxh_tag}")
        rows.append([{"text": "🚀 Tăng Tương Tác MXH (TikTok/FB/IG/YT/Threads/Shopee/TG/X)", "callback_data": "menu:mxh"}])
    else:
        lines.append("• 🚀 Mạng Xã Hội: 🔧 Tạm bảo trì")

    if flags.get("chungsuc", False):
        cs_tag = f" ({len(cs_pkgs)} gói • {_fmt_min_price_tag(cs_pkgs)})" if cs_pkgs else ""
        lines.append(f"• 🎮 Chung Sức LQ: 🟢 Đang mở{cs_tag}")
        rows.append([{"text": f"🎮 Chung Sức Liên Quân{cs_tag}", "callback_data": "menu:chungsuc"}])

    if flags.get("hotlike", True):
        hl_tag = f" ({_fmt_min_price_tag(hl_pkgs)})" if hl_pkgs else ""
        lines.append(f"• 🔥 Tăng Hot LQ: 🟢 Đang mở{hl_tag}")
        rows.append([{"text": "🔥 Tăng Hot Liên Quân (Full Gói)", "callback_data": "menu:lq_uid"}])
    else:
        lines.append("• 🔥 Tăng Hot LQ: 🔧 Tạm bảo trì")
        rows.append([{"text": "🔥 Tăng Hot Liên Quân (Tạm bảo trì)", "callback_data": "menu:lq_uid"}])

    if bundle_cnt > 0:
        lines.append(f"• 🎁 Combo Ưu Đãi: 🟢 {bundle_cnt} gói")
        rows.append([{"text": f"🎁 Gói Combo Ưu Đãi ({bundle_cnt} gói)", "callback_data": "menu:bundles"}])

    lines.append("</blockquote>")
    lines.append("👇 <i>Chọn nhóm dịch vụ hoặc dán thẳng link MXH / Locket / UID Liên Quân vào khung chat:</i>")
    rows.append([{"text": "⬅️ Quay lại Menu chính", "callback_data": "menu:cancel"}])
    return "\n".join(lines), {"inline_keyboard": rows}


def _service_hub_keyboard(db=None) -> dict:
    _txt, kb = _build_live_service_hub_summary(db=db)
    return kb


def _cancel_keyboard() -> dict:
    return {
        "inline_keyboard": [
            [{"text": "Hủy & Quay lại Menu chính", "callback_data": "menu:cancel"}],
        ]
    }


def _support_chat_keyboard() -> dict:
    return {
        "inline_keyboard": [
            [{"text": "✅ Kết thúc hỗ trợ / Về Menu", "callback_data": "support:end"}],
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


def _is_draft_test_package(name: str, pkg_id: str = "") -> bool:
    hay = f"{name or ''} {pkg_id or ''}"
    return bool(_DRAFT_TEST_PKG_RE.search(hay))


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


def _extract_any_social_url(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    m = _ANY_SOCIAL_URL_RE.search(raw)
    if not m:
        return ""
    candidate = m.group(0).rstrip(".,);!?'\"")
    return candidate


def _classify_mxh_action_group(name: str, category: str = "") -> str:
    hay = f"{category or ''} {name or ''}".lower()
    for key, _lbl, keywords in _ACTION_GROUP_META:
        if any(kw in hay for kw in keywords):
            return key
    return "like"


def _clean_mxh_bot_package_name(raw_name, fallback):
    return re.sub(
        r"^\s*\[\s*\d+(?:[.,]\d+)?\s*(?:đ|d|vnd|xu)?\s*(?:/\s*(?:lượt|luot|1k|1000|unit)?)?\s*\]\s*",
        "",
        _scrub_partner_brands(raw_name),
        flags=re.IGNORECASE,
    ).strip() or fallback


def _load_mxh_packages_for_bot(
    platform: str = "tiktok",
    action_group: str | None = None,
    limit: int = 200,
) -> list[dict]:
    """
    Load ALL active MXH packages for a given platform (and optional action group) from live config/DB.
    Filters out inactive/maintenance items and any draft packages containing `test`/`demo`.
    Scrubs 100% of internal partner names.
    """
    plat = str(platform or "tiktok").strip().lower()
    plat_aliases = {
        "tiktok": ("tiktok", "tik tok"),
        "facebook": ("facebook", "fb"),
        "instagram": ("instagram", "insta", " ig "),
        "youtube": ("youtube", "ytb"),
        "threads": ("threads",),
        "shopee": ("shopee",),
        "telegram": ("telegram", "tele"),
        "twitter": ("twitter", "x.com", "tweet"),
    }.get(plat, (plat,))

    cfg = config_manager.load_config() or {}
    from utils import compute_mxh_unit_and_total
    from services.tangtim_client import canonical_mxh_services_by_id, is_mxh_service_tangtim_ready
    raw_sources = canonical_mxh_services_by_id(cfg).values()

    seen_ids = set()
    packages: list[dict] = []
    for svc in raw_sources:
        if not isinstance(svc, dict):
            continue
        if (svc.get("active", True) is False or svc.get("admin_disabled") or
                svc.get("enabled", True) is False or svc.get("is_active", True) is False or
                svc.get("upstream_available", True) is False or svc.get("is_maintenance") or
                not is_mxh_service_tangtim_ready(svc, cfg=cfg)):
            continue
        sid = safe_str(svc.get("service_id") or svc.get("service") or svc.get("id"), max_len=64)
        if not sid or sid in seen_ids:
            continue

        raw_name_orig = safe_str(svc.get("name") or f"Gói {plat.title()} #{sid}", max_len=140)
        if _is_draft_test_package(raw_name_orig, sid):
            continue

        haystack = " " + " ".join([
            str(svc.get("platform") or ""),
            str(svc.get("category") or ""),
            raw_name_orig,
        ]).lower() + " "
        if not any(alias in haystack for alias in plat_aliases):
            continue

        grp = _classify_mxh_action_group(raw_name_orig, str(svc.get("category") or ""))
        if action_group and grp != action_group:
            continue

        min_qty = safe_int(svc.get("min") or svc.get("min_qty") or 100, default=100, min_v=10, max_v=1_000_000)
        max_qty = safe_int(svc.get("max") or svc.get("max_qty") or max(min_qty, 100000), default=max(min_qty, 100000), min_v=min_qty, max_v=50_000_000)
        qty = safe_int(svc.get("default_qty") or min_qty or 1000, default=max(min_qty, 1000), min_v=min_qty, max_v=max_qty)

        pricing = compute_mxh_unit_and_total(svc, cfg, qty)
        unit_p = float(pricing["effective_unit_price"])
        if unit_p <= 0 or pricing["amount"] <= 0:
            continue
        amount = int(pricing["amount"])
        price_per_1k = int(round(unit_p * 1000.0))
        cost_amount = int(pricing["cost_amount"])
        base_unit_cost = cost_amount / qty if qty else 0

        clean_name = _clean_mxh_bot_package_name(raw_name_orig, f"Tương tác {plat.title()} #{sid}")

        seen_ids.add(sid)
        packages.append({
            "service_type": "mxh",
            "package_id": sid,
            "package_type": plat,
            "action_group": grp,
            "base_name": clean_name,
            "package_name": f"{clean_name} ({qty:,})",
            "short_label": clean_name[:38],
            "quantity": qty,
            "min_qty": min_qty,
            "max_qty": max_qty,
            "unit_price": unit_p,
            "base_unit_cost": base_unit_cost,
            "price_per_1k": price_per_1k,
            "amount": int(amount),
            "cost_amount": int(cost_amount),
            "variable_qty": True,
        })
        if len(packages) >= limit:
            break

    return packages


def _load_tiktok_packages_for_bot(limit: int = 6) -> list[dict]:
    return _load_mxh_packages_for_bot(platform="tiktok", action_group=None, limit=limit)


def _build_hotlike_bot_packages() -> list[dict]:
    """Load ALL active Tăng Hot Liên Quân packages & tier presets from live config (filter out test/demo)."""
    cfg = config_manager.load_config() or {}
    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}

    from routes.orders import calculate_cart_item_server, CartUpstreamMaintenanceError
    out = []
    for key, service in hl_cfg.items():
        if key not in ("fire", "moment") or not isinstance(service, dict) or service.get("enabled", True) is False or service.get("active", True) is False:
            continue
        tiers = service.get("presets") or service.get("tiers") or service.get("packages") or []
        quantities = []
        if isinstance(tiers, list):
            for item in tiers:
                raw = (item.get("qty") or item.get("quantity")) if isinstance(item, dict) else item
                qty = safe_int(raw, default=0, min_v=0)
                if qty:
                    quantities.append(qty)
        if not quantities:
            minimum = safe_int(service.get("min_quantity", 2000), default=2000, min_v=2000)
            quantities = [minimum, max(minimum, 5000), max(minimum, 10000)]
        for qty in sorted(set(quantities)):
            try:
                quote = calculate_cart_item_server(cfg, {"service_type": "hotlike", "service_key": key, "quantity": qty}, quote_only=True)
            except (ValueError, CartUpstreamMaintenanceError):
                continue
            name = _scrub_partner_brands(str(quote["package_name"]))
            if _is_draft_test_package(name, key):
                continue
            out.append({"service_type": "hotlike", "package_id": key, "package_type": key,
                        "package_name": name, "short_label": name[:40], "quantity": int(quote["quantity"]),
                        "amount": int(quote["amount"]), "cost_amount": int(quote["cost_amount"])})
    return out


def _load_chungsuc_packages_for_bot() -> list[dict]:
    """Load ALL active Chung Sức Liên Quân packages from live config."""
    cfg = config_manager.load_config() or {}
    raw_pkgs = cfg.get("chungsuc_packages") if isinstance(cfg.get("chungsuc_packages"), dict) else {}
    out: list[dict] = []
    for k in sorted(raw_pkgs.keys()):
        v = raw_pkgs.get(k)
        if not isinstance(v, dict):
            continue
        if v.get("active", True) is False or v.get("is_active", True) is False or v.get("enabled", True) is False:
            continue
        pid = safe_str(v.get("id") or k, max_len=64)
        name = _scrub_partner_brands(safe_str(v.get("name") or pid, max_len=120))
        if not name or _is_draft_test_package(name, pid):
            continue
        price = safe_int(v.get("price") or v.get("amount"), default=0, min_v=0)
        if price < 2000:
            continue
        out.append({
            "service_type": "chungsuc",
            "package_id": pid,
            "package_type": pid,
            "package_name": name,
            "short_label": name[:38],
            "quantity": safe_int(v.get("turns"), default=1, min_v=1),
            "amount": price,
            "cost_amount": safe_int(v.get("cost_price") or v.get("cost"), default=0, min_v=0),
        })
    return out


def _load_locket_packages_for_bot() -> list[dict]:
    """Load ALL active Locket Gold packages from ALL 4 config sources (exact match with web #panel-locket)."""
    cfg = config_manager.load_config() or {}
    from utils import resolve_locket_package_pricing
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    catalog = cfg.get("locket_packages") or pay_cfg.get("locket_packages") or pay_cfg.get("packages") or {}
    out = []
    if not isinstance(catalog, dict):
        return out
    for pid, item in catalog.items():
        if not isinstance(item, dict) or item.get("active", True) is False or item.get("enabled", True) is False:
            continue
        quote = resolve_locket_package_pricing(cfg, str(pid))
        if not quote["found"] or quote["amount"] <= 0 or _is_draft_test_package(quote["package_name"], str(pid)):
            continue
        name = _scrub_partner_brands(quote["package_name"])
        out.append({"service_type": "locket", "package_id": str(pid), "package_type": quote["package_type"],
                    "package_name": name, "short_label": name[:38], "quantity": 1,
                    "amount": int(quote["amount"]), "cost_amount": int(quote["cost_amount"])})
    return out


def _load_bundle_packages_for_bot(db) -> list[dict]:
    """Load ALL active ServiceBundle rows from DB (filtering out test/demo drafts)."""
    out: list[dict] = []
    if not hasattr(models, "ServiceBundle"):
        return out
    try:
        rows = (
            db.query(models.ServiceBundle)
            .filter(models.ServiceBundle.is_active == True)  # noqa: E712
            .order_by(models.ServiceBundle.sort_order.asc(), models.ServiceBundle.id.asc())
            .all()
        )
        for b in rows:
            name = _scrub_partner_brands(str(getattr(b, "title", None) or getattr(b, "name", "") or "").strip())
            if not name or _is_draft_test_package(name, str(b.slug or b.id)):
                continue
            price = max(2000, int(getattr(b, "promo_price", None) or getattr(b, "bundle_price", 0) or 0))
            out.append({
                "service_type": "bundle",
                "package_id": str(b.slug or b.id),
                "package_type": "bundle",
                "package_name": f"Combo: {name}",
                "short_label": name[:38],
                "quantity": 1,
                "amount": price,
                "cost_amount": 0,
            })
    except Exception as exc:
        try:
            if db is not None:
                db.rollback()
        except Exception:
            pass
        logger.warning("[customer_bot bundles load warning] %s", exc)
    return out


def _load_premium_packages_for_bot() -> list[dict]:
    """Load ALL active Premium Account packages from DB/config (filtering out test/demo & out of stock)."""
    cfg = config_manager.load_config() or {}
    fallback = cfg.get("premium_services") if isinstance(cfg.get("premium_services"), dict) else {}
    prem_map = dict(fallback)
    try:
        import app as app_mod
        fn = getattr(app_mod, "_load_premium_services_from_db", None)
        if callable(fn):
            loaded = fn(fallback)
            if isinstance(loaded, dict) and loaded:
                prem_map = loaded
    except Exception:
        pass

    out: list[dict] = []
    for key in sorted(prem_map.keys()):
        svc = prem_map.get(key)
        if not isinstance(svc, dict):
            continue
        if svc.get("active", True) is False or svc.get("is_active", True) is False or svc.get("in_stock", True) is False:
            continue
        sid = str(svc.get("id") or key).strip().lower()
        name = _scrub_partner_brands(safe_str(svc.get("name") or sid, max_len=100))
        if not name or _is_draft_test_package(name, sid):
            continue
        tiers_raw = svc.get("packages") or svc.get("plans") or svc.get("tiers")
        tier_items: list[tuple[str, dict]] = []
        if isinstance(tiers_raw, dict):
            for pk in sorted(tiers_raw.keys()):
                pv = tiers_raw.get(pk)
                if isinstance(pv, dict):
                    tier_items.append((str(pv.get("id") or pk).strip(), pv))
        elif isinstance(tiers_raw, list):
            for idx, pv in enumerate(tiers_raw):
                if isinstance(pv, dict):
                    tier_items.append((str(pv.get("id") or f"pkg_{idx + 1}").strip(), pv))

        if tier_items:
            for t_id, t in tier_items:
                if t.get("active", True) is False or t.get("is_active", True) is False:
                    continue
                t_name = _scrub_partner_brands(safe_str(t.get("name") or t.get("duration") or "", max_len=60))
                t_price = safe_int(t.get("price") or t.get("amount"), default=0, min_v=0)
                if t_price < 2000 or _is_draft_test_package(t_name, sid):
                    continue
                full = f"{name} — {t_name}" if t_name else name
                out.append({
                    "service_type": "premium",
                    "package_id": f"{sid}:{t_id or t_name[:12]}",
                    "package_type": sid,
                    "package_name": full,
                    "short_label": full[:38],
                    "quantity": 1,
                    "amount": t_price,
                    "cost_amount": safe_int(t.get("cost_price") or t.get("cost"), default=0, min_v=0),
                })
        else:
            price = safe_int(svc.get("price") or svc.get("amount"), default=0, min_v=0)
            if price >= 2000:
                out.append({
                    "service_type": "premium",
                    "package_id": sid,
                    "package_type": sid,
                    "package_name": name,
                    "short_label": name[:38],
                    "quantity": 1,
                    "amount": price,
                    "cost_amount": safe_int(svc.get("cost_price") or svc.get("cost"), default=0, min_v=0),
                })
    return out


def _create_qr_for_bot_order(amount: int, order_id: str) -> dict:
    cfg = config_manager.load_config() or {}
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    bank_id = str(pay_cfg.get("bank_id") or "").strip() or "970454"
    bank_name = str(pay_cfg.get("bank_name") or "").strip() or "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    acc_no = str(pay_cfg.get("account_number") or "").strip() or payment_default("account_number")
    acc_name = str(pay_cfg.get("account_name") or "").strip() or payment_default("account_name")

    qr_amount = apply_vietqr_minimum(amount)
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


def _ensure_wallet_user_safe(
    db,
    chat_id: str,
    username: str = "",
    first_name: str = "",
    zalo_phone: str = "",
):
    from services.tg_shop_wallet_service import get_or_create_wallet_user

    try:
        user, _ = get_or_create_wallet_user(
            chat_id=chat_id,
            username=username,
            full_name=first_name,
            zalo_phone=zalo_phone,
            db=db,
        )
        db.commit()
        return user, str(user.lang or "vi")
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        logger.warning("[customer_bot wallet user sync warning] chat=%s: %s", chat_id, exc)
        return None, "vi"


def _build_shop_welcome_text(db, user, lang: str = "vi", prefix_notice: str = "") -> str:
    from services.tg_shop_i18n import fmt_usdt, fmt_vnd, get_public_shop_url, t
    from services.tg_shop_wallet_service import get_exchange_rate_usdt

    rate = get_exchange_rate_usdt(db=db)
    bal = int(getattr(user, "balance_vnd", 0) or 0) if user is not None else 0
    raw_name = str(getattr(user, "first_name", "") or "").strip()[:32] if user is not None else ""
    header = t("welcome_header", lang)
    if raw_name:
        if lang == "en":
            greet = f"👋 Hello <b>{_esc(raw_name)}</b> — welcome back!"
        elif lang == "zh":
            greet = f"👋 你好 <b>{_esc(raw_name)}</b> — 欢迎回来！"
        else:
            greet = f"👋 Xin chào <b>{_esc(raw_name)}</b> — chúc bạn trải nghiệm tuyệt vời!"
        header = f"{header}\n{greet}"
    body = t(
        "welcome_body",
        lang,
        shop_url=_esc(get_public_shop_url() + "/"),
        balance_vnd=fmt_vnd(bal),
        balance_usdt=fmt_usdt(bal, rate),
        rate_vnd=fmt_vnd(rate),
    )
    if user is not None and lang == "vi":
        try:
            from services.partner_tiers import get_partner_profile
            profile = get_partner_profile(db, chat_id=user.chat_id)
            rates = profile["discounts"]
            body += (f"\n\n🏅 <b>{_esc(profile['tier_name'])}</b>"
                     f"\nGiá sỉ: Locket -{rates['locket']}% · Premium -{rates['premium']}% · MXH -{rates['mxh']}%"
                     "\nChọn dịch vụ, nhập đích nhận và xác nhận giá để đặt nhanh. Giá cuối phụ thuộc giá vốn."
                     f'\n<a href="{_esc(get_public_shop_url() + "/ctv")}">Quyền lợi CTV / Đại lý</a>')
        except Exception:
            pass
    if prefix_notice:
        return f"{prefix_notice}\n\n{header}\n{body}"
    return f"{header}\n{body}"


def _handle_start_or_cancel(
    db,
    sess_row: models.TelegramCustomerSession,
    chat_id: str,
    cancelled: bool = False,
    start_arg: str = "",
    username: str = "",
    first_name: str = "",
    send_reply_kb: bool = False,
) -> dict:
    from services.tg_shop_i18n import t
    from services.tg_shop_keyboards import build_reply_keyboard
    from services.tg_shop_wallet_service import bind_user_referrer

    _update_customer_session(db, sess_row, STATE_IDLE, draft={})
    raw_arg = str(start_arg or "").strip()
    wallet_user, user_lang = _ensure_wallet_user_safe(
        db,
        chat_id,
        username=username,
        first_name=first_name,
        zalo_phone=str(sess_row.zalo_phone or ""),
    )

    # Login or account link started on the web: the code must be typed into that same browser.
    if not cancelled and raw_arg.startswith(("login_", "acct_")):
        from services.login_challenge import issue_telegram_code
        issued = None
        if raw_arg.startswith("login_"):
            issued = issue_telegram_code(db, raw_arg[6:], chat_id, first_name or (f"@{username}" if username else ""))
        if issued is None:
            send_customer_message(
                chat_id,
                "🔐 Yêu cầu đã hết hạn, đã dùng hoặc đã gửi quá nhiều mã. "
                "Hãy mở lại trang Đăng nhập hoặc Tài khoản trên DTHub để lấy yêu cầu mới.",
                reply_markup=_main_menu_keyboard(user_lang),
            )
            return {"action": "login_code_rejected", "state": STATE_IDLE}
        code, purpose = issued
        title = "Mã liên kết tài khoản DTHub" if purpose == "link" else "Mã đăng nhập DTHub"
        send_customer_message(
            chat_id,
            f"🔐 <b>{title}</b>\n\n<code>{code}</code>\n\n"
            "Nhập mã này vào đúng trang DTHub bạn vừa mở. Mã chỉ dùng một lần, hiệu lực trong 10 phút.\n\n"
            "⚠️ Không gửi mã cho bất kỳ ai. Nếu có người gửi cho bạn liên kết này, hãy bỏ qua.",
        )
        return {"action": "login_code_sent", "state": STATE_IDLE}

    # Explicit user-triggered CTV VietQR quote; no money moved until bank reconciliation.
    if not cancelled and raw_arg.lower() == "ctv300":
        return _send_vietqr_deposit_card(db, chat_id, user_lang, 300_000)

    # Signed order deep-link: /start ord_<order_code>_<hmac8>
    if not cancelled and raw_arg.lower().startswith("ord_"):
        is_valid, order_code = verify_telegram_order_start_param(raw_arg)
        if not is_valid:
            send_customer_message(
                chat_id,
                "<b>Liên kết đơn hàng không hợp lệ hoặc đã hết hạn.</b>\n"
                "Vui lòng mở lại nút <b>Nhận thông báo Telegram</b> ngay trên trang thanh toán hoặc tra cứu đơn tại DTHub!",
                reply_markup=_main_menu_keyboard(user_lang),
            )
            return {"action": "deeplink_invalid_sig", "verified": False, "state": STATE_IDLE}

        order_obj = db.get(models.Order, order_code)
        batch_obj = db.get(models.CartBatch, order_code) if (order_obj is None and hasattr(models, "CartBatch")) else None
        from services.telegram_order_access import customer_owns_order, customer_owns_batch
        owned = customer_owns_order(db, order_obj, chat_id) if order_obj is not None else customer_owns_batch(db, batch_obj, chat_id)
        if not owned:
            send_customer_message(chat_id, "🔐 Không tìm thấy đơn thuộc tài khoản Telegram này. Đăng nhập DTHub tại /tai-khoan và liên kết tài khoản để xem đơn.", reply_markup=_main_menu_keyboard(user_lang))
            return {"action": "order_link_not_authorized", "verified": False, "state": STATE_IDLE}

        linked_zalo = ""
        if order_obj is not None:
            linked_zalo = _normalize_zalo_digits(getattr(order_obj, "zalo", "") or "")
            pkg_label = str(order_obj.package_name or order_obj.service_type or "Dịch vụ DTHub")
            amt_val = int(order_obj.amount or 0)
            st_raw = str(order_obj.status or "PENDING").upper()
            # The account link is authoritative; this legacy URL never grants ownership.
        else:
            linked_zalo = _normalize_zalo_digits(getattr(batch_obj, "zalo", "") or "")
            first_child = db.query(models.Order).filter(models.Order.batch_code == order_code).first()
            if not linked_zalo and first_child is not None:
                linked_zalo = _normalize_zalo_digits(getattr(first_child, "zalo", "") or "")
            # Do not set an unverified chat ID on child orders.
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
        send_customer_message(chat_id, msg, reply_markup=_main_menu_keyboard(user_lang))
        return {
            "action": "order_linked",
            "verified": True,
            "order_id": order_code,
            "zalo_linked": bool(linked_zalo),
            "status": st_raw,
            "state": STATE_IDLE,
        }

    # Maintenance reopen alert deep-link: /start maint_<service_key>
    if not cancelled and raw_arg.lower().startswith("maint_"):
        _sync_broadcast_subscriber_safe(
            chat_id=chat_id,
            username=username,
            first_name=first_name,
            zalo_phone=str(sess_row.zalo_phone or ""),
            db=db,
            force_subscribe=True,
        )
        raw_maint_key = raw_arg[6:].strip().lower()[:64]
        maint_aliases = {
            "hotlike_fire": "fire",
            "hot_fire": "fire",
            "hotlike_moment": "moment",
            "hot_moment": "moment",
            "locket_gold": "locket",
            "chung_suc": "chungsuc",
            "cho_premium": "premium",
        }
        norm_maint_key = maint_aliases.get(raw_maint_key, raw_maint_key)
        if norm_maint_key.startswith("mxh_"):
            sub_mxh = norm_maint_key[4:].strip()
            norm_maint_key = sub_mxh if re.fullmatch(r"[a-z0-9_-]{1,48}", sub_mxh) else "mxh"
        norm_maint_key = re.sub(r"[^a-z0-9_-]", "", norm_maint_key)[:64]

        if not norm_maint_key:
            send_customer_message(
                chat_id,
                "<b>Mã dịch vụ theo dõi bảo trì không hợp lệ.</b>\n"
                "Bạn vui lòng bấm lại nút <b>Nhận thông báo khi mở lại</b> từ trang Trạng thái hệ thống DTHub!",
                reply_markup=_main_menu_keyboard(user_lang),
            )
            return {
                "action": "maintenance_alert_invalid",
                "service_key": "",
                "state": STATE_IDLE,
            }

        sub_res = {"ok": False}
        try:
            from services.growth_rewards import subscribe_maintenance_alert

            sub_res = subscribe_maintenance_alert(
                db,
                service_key=norm_maint_key,
                telegram_chat_id=str(chat_id),
                zalo_phone=str(sess_row.zalo_phone or ""),
                telegram_username=str(username or "").lstrip("@"),
            )
        except Exception as exc:
            logger.warning("[_handle_start_or_cancel maint_%s] subscribe failed: %s", norm_maint_key, exc)
            try:
                db.rollback()
            except Exception:
                pass
            sub_res = {"ok": False, "error": str(exc)}

        svc_label, svc_tab = _MAINTENANCE_SERVICE_META.get(
            norm_maint_key,
            (f"Dịch vụ #{norm_maint_key}", "mxh"),
        )
        public_base = _resolve_public_base_url()
        status_url = f"{public_base}/status"
        if sub_res.get("ok"):
            already = bool(sub_res.get("already_subscribed"))
            headline = (
                f"🔔 <b>Bạn đã đăng ký theo dõi {_esc(svc_label)} trước đó!</b>"
                if already
                else f"🔔 <b>Đăng ký nhận thông báo bảo trì thành công!</b>"
            )
            msg = (
                f"{headline}\n\n"
                f"• Dịch vụ theo dõi: <b>{_esc(svc_label)}</b>\n"
                f"• Ngay khi dịch vụ hoàn tất bảo trì và mở nhận đơn trở lại, Bot sẽ tự động nhắn báo cho bạn tại đây.\n"
                f"• Xem trạng thái trực tiếp: <a href=\"{_esc(status_url)}\">{_esc(status_url)}</a>"
            )
            send_customer_message(chat_id, msg, reply_markup=_main_menu_keyboard(user_lang))
            return {
                "action": "maintenance_alert_subscribed",
                "service_key": norm_maint_key,
                "created": bool(sub_res.get("created")),
                "already_subscribed": already,
                "id": sub_res.get("id"),
                "state": STATE_IDLE,
            }

        send_customer_message(
            chat_id,
            "<b>Không thể đăng ký thông báo bảo trì lúc này.</b>\n"
            f"Vui lòng thử lại sau hoặc theo dõi trực tiếp tại <a href=\"{_esc(status_url)}\">{_esc(status_url)}</a>.",
            reply_markup=_main_menu_keyboard(user_lang),
        )
        return {
            "action": "maintenance_alert_failed",
            "service_key": norm_maint_key,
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

    # Referral deep-link: /start ref_<referrer_chat_id> (strict anti-self-ref)
    referral_bound = False
    referral_reason = ""
    referrer_id_out = None
    prefix_notice = ""
    if not cancelled and raw_arg.lower().startswith("ref_"):
        cand_ref = raw_arg[4:].strip()
        ok_ref, ref_reason = bind_user_referrer(chat_id, cand_ref, db=db)
        try:
            db.commit()
        except Exception:
            db.rollback()
        referral_bound = bool(ok_ref)
        referral_reason = ref_reason
        if ok_ref:
            referrer_id_out = cand_ref
            prefix_notice = t("referral_recorded", user_lang)
        elif ref_reason == "self_referral":
            prefix_notice = t("referral_self_rejected", user_lang)

    if send_reply_kb:
        send_customer_message(
            chat_id,
            t("btn_reply_kb_ready", user_lang),
            reply_markup=build_reply_keyboard(user_lang),
        )

    if cancelled:
        msg = _build_shop_welcome_text(db, wallet_user, user_lang, prefix_notice=t("cancelled_notice", user_lang))
    elif raw_arg.lower() == "web":
        msg = (
            "<b>Đã bật thông báo Lì xì GiftCode &amp; Đơn hàng DTHub thành công!</b>\n"
            "Từ nay bạn sẽ nhận sớm nhất:\n"
            "• Lì xì GiftCode miễn phí &amp; Flash Sale giới hạn\n"
            "• Cảnh báo tự động ngay khi đơn khớp chuyển khoản hoặc hoàn tất\n"
            "• Kho tài khoản giao ngay 24/7 &amp; đặt nhanh TikTok / Liên Quân ngay trong Telegram\n\n"
            "<i>(Gửi /mute nếu muốn tạm tắt tin khuyến mãi.)</i>\n"
            "Chọn thao tác nhanh bên dưới:"
        )
    else:
        msg = _build_shop_welcome_text(db, wallet_user, user_lang, prefix_notice=prefix_notice)

    send_customer_message(chat_id, msg, reply_markup=_main_menu_keyboard(user_lang))
    out = {
        "action": "cancel" if cancelled else ("start_web" if raw_arg.lower() == "web" else "start"),
        "state": STATE_IDLE,
        "lang": user_lang,
    }
    if raw_arg.lower().startswith("ref_"):
        out["referral_bound"] = referral_bound
        out["referral_reason"] = referral_reason
        out["referrer_chat_id"] = referrer_id_out
    return out


def _build_customer_progress_bar(current: int, total: int, width: int = 10, *, percent: int | None = None) -> str:
    if total <= 0:
        return ""
    pct = max(0, min(100, int(percent if percent is not None else current * 100 / total)))
    filled = pct * width // 100
    return f"{'▰' * filled}{'▱' * (width - filled)} {pct}%"


def _build_order_timeline_line(status_raw: str) -> str:
    st = str(status_raw or "").upper()
    if st in ("COMPLETED", "DONE", "SUCCESS"):
        return "✅ Tạo đơn → ✅ Thanh toán → ✅ Xử lý → ✅ Hoàn tất"
    if st in ("PAID", "PROCESSING"):
        return "✅ Tạo đơn → ✅ Thanh toán → 🔄 Đang xử lý → ⏳ Hoàn tất"
    if st == "FAILED":
        return "✅ Tạo đơn → ✅ Thanh toán → ❌ Lỗi xử lý"
    if st in ("CANCELLED", "EXPIRED"):
        return "✅ Tạo đơn → 🗑 Đã hủy / Hết hạn"
    return "✅ Tạo đơn → ⏳ Chờ thanh toán → ⏳ Xử lý → ⏳ Hoàn tất"


def _build_order_lookup_keyboard(code: str, lang: str = "vi") -> dict:
    from services.tg_shop_i18n import get_public_shop_url, t
    from services.tg_shop_keyboards import _cap_cb

    clean_code = str(code or "").strip().lstrip("#").upper()
    track_url = (
        f"{get_public_shop_url()}/tra-cuu" if clean_code.startswith("CART")
        else f"{get_public_shop_url()}/track/{urllib.parse.quote(clean_code, safe='')}"
    )
    rows = [
        [
            {"text": "🔄 Làm mới trạng thái", "callback_data": _cap_cb("ord:chk:", clean_code)},
            {"text": "🌐 Xem trên Web", "url": track_url},
        ],
        [
            {"text": "📩 Cần hỗ trợ", "callback_data": "support:new_ticket"},
            {"text": t("btn_back_main", lang), "callback_data": "shop:home"},
        ],
    ]
    return {"inline_keyboard": rows}


def _handle_my_orders(db, chat_id, lang="vi", edit_msg_id=None):
    from services.telegram_order_access import owned_orders_query
    orders = owned_orders_query(db, chat_id).order_by(models.Order.created_at.desc()).limit(10).all()
    rows = [[{"text": f"#{o.order_id} • {_STATUS_LABELS_VI.get(str(o.status).upper(), str(o.status))}", "callback_data": f"ord:chk:{o.order_id}"}] for o in orders]
    rows.append([{"text": "🏠 Trang chủ", "callback_data": "shop:home"}])
    if not orders:
        rows.insert(0, [{"text": "Liên kết tài khoản web", "url": f"{_resolve_public_base_url()}/tai-khoan"}])
    text = "<b>📦 ĐƠN CỦA TÔI</b>\n" + ("Chọn một trong 10 đơn gần nhất để xem chi tiết." if orders else "Chưa có đơn thuộc tài khoản Telegram này.")
    _send_or_edit(chat_id, edit_msg_id, text, reply_markup={"inline_keyboard": rows})
    return {"action": "my_orders", "count": len(orders)}


def _handle_order_status_lookup(
    db,
    chat_id: str,
    order_code: str,
    lang: str = "vi",
    edit_msg_id: int | None = None,
) -> dict:
    code = str(order_code or "").strip().lstrip("#").upper()
    send_customer_chat_action(chat_id, "typing")
    from services.telegram_order_access import customer_owns_order, customer_owns_batch
    order = db.get(models.Order, code)
    if order is not None and customer_owns_order(db, order, chat_id):
        st_upper = str(order.status or "PENDING").upper()
        st_label = _STATUS_LABELS_VI.get(st_upper, st_upper)
        qty = int(getattr(order, "quantity", 0) or 0)
        gift_info = models.get_gift_link_summary_by_order(db, code)
        is_gift = bool(gift_info or models.is_gift_order(db, order) or order.get_extra("is_gift"))
        claim = str((gift_info or {}).get("claim_status") or "WAITING_PAYMENT").upper() if is_gift else ""
        if is_gift and claim == "WAITING_PAYMENT" and models._is_order_paid_status(order.status, order.paid_at):
            claim = "READY"
        tracking = models.compute_public_order_tracking_state(
            order, is_gift_waiting_claim=is_gift and claim in ("READY", "WAITING_PAYMENT"),
            gift_claim_status=claim, is_gift_waiting=is_gift and claim != "CLAIMED",
        )
        delivered = min(qty, int(tracking["actual_delivered"]))
        progress_line = (
            f"\n• Tiến độ: <code>{_build_customer_progress_bar(delivered, qty, percent=tracking['buff_percent'])}</code> ({delivered:,}/{qty:,})"
            if qty > 0
            else ""
        )
        msg = (
            f"📦 <b>Đơn hàng #{_esc(order.order_id)}</b>\n\n"
            f"<b>{_esc(order.package_name or order.service_type)}</b>\n"
            "<blockquote>"
            f"Giá trị đơn: <b>{_esc(format_currency_vnd(int(order.amount or 0)))}</b>\n"
            f"Trạng thái: <b>{_esc(st_label)}</b>"
            f"{progress_line}\n"
            f"\n<code>{_build_order_timeline_line(st_upper)}</code>"
            "</blockquote>\n"
            "<i>Bấm Làm mới để cập nhật.</i>"
        )
        _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=_build_order_lookup_keyboard(order.order_id, lang))
        return {"action": "order_lookup", "found": True, "order_id": order.order_id}

    batch = db.get(models.CartBatch, code) if hasattr(models, "CartBatch") else None
    if batch is not None and customer_owns_batch(db, batch, chat_id):
        st_upper = str(batch.status or "PENDING").upper()
        st_label = _STATUS_LABELS_VI.get(st_upper, st_upper)
        msg = (
            f"🎁 <b>TRA CỨU ĐƠN GỘP / COMBO <code>#{_esc(batch.batch_code)}</code></b>\n"
            "<blockquote>"
            f"• Số dịch vụ: <b>{int(batch.item_count or 0)}</b>\n"
            f"• Tổng tiền: <b>{_esc(format_currency_vnd(int(batch.total_amount or 0)))}</b>\n"
            f"• Trạng thái: <b>{_esc(st_label)}</b>\n"
            f"• Hành trình:\n<code>{_build_order_timeline_line(st_upper)}</code>"
            "</blockquote>"
        )
        _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=_build_order_lookup_keyboard(batch.batch_code, lang))
        return {"action": "order_lookup", "found": True, "order_id": batch.batch_code}

    _send_or_edit(
        chat_id,
        edit_msg_id,
        f"⚠️ Không tìm thấy mã đơn <code>#{_esc(code)}</code>.\n"
        "• Kiểm tra lại ký tự mã (VD: <code>#TT123456</code>, <code>#LK123456</code>, <code>#HL123456</code>).\n"
        "• Hoặc chọn thao tác nhanh từ menu bên dưới:",
        reply_markup=_main_menu_keyboard(lang),
    )
    return {"action": "order_lookup", "found": False, "order_id": code}


def _render_paginated_packages_keyboard(
    packages: list[dict],
    page: int,
    nav_prefix: str,
    sel_prefix: str,
    show_per_1k: bool = False,
    back_cb: str = "menu:cancel",
    back_label: str = "Hủy & Quay lại Menu chính",
) -> tuple[dict, int, int]:
    total = len(packages)
    total_pages = max(1, (total + _BOT_PKG_PAGE_SIZE - 1) // _BOT_PKG_PAGE_SIZE)
    cur_page = max(1, min(int(page or 1), total_pages))
    start = (cur_page - 1) * _BOT_PKG_PAGE_SIZE
    end = min(total, start + _BOT_PKG_PAGE_SIZE)

    kb_rows = []
    for idx in range(start, end):
        pkg = packages[idx]
        if show_per_1k and pkg.get("variable_qty") and pkg.get("price_per_1k"):
            price_str = f"{format_currency_vnd(int(pkg['price_per_1k']))}/1k"
        else:
            price_str = format_currency_vnd(int(pkg.get("amount") or 0))
        kb_rows.append([{
            "text": f"{pkg['short_label']} — {price_str}",
            "callback_data": f"{sel_prefix}:{idx}",
        }])

    if total_pages > 1:
        nav_row = []
        if cur_page > 1:
            nav_row.append({"text": "⬅️ Trước", "callback_data": f"{nav_prefix}:{cur_page - 1}"})
        nav_row.append({"text": f"Trang {cur_page}/{total_pages}", "callback_data": "noop"})
        if cur_page < total_pages:
            nav_row.append({"text": "Tiếp ➡️", "callback_data": f"{nav_prefix}:{cur_page + 1}"})
        kb_rows.append(nav_row)

    kb_rows.append([{"text": back_label, "callback_data": back_cb}])
    return {"inline_keyboard": kb_rows}, cur_page, total_pages


def _handle_lq_uid_lookup(db, sess_row: models.TelegramCustomerSession, chat_id: str, raw_uid: str) -> dict:
    clean_uid = re.sub(r"\s+", "", str(raw_uid or ""))
    if not re.fullmatch(r"\d{9,20}", clean_uid):
        send_customer_message(
            chat_id,
            "UID Liên Quân chưa hợp lệ. Vui lòng nhập dãy số từ <b>9 đến 20 chữ số</b> (VD: <code>123456789012</code>):",
            reply_markup=_cancel_keyboard(),
        )
        return {"action": "lq_uid_invalid", "state": sess_row.state}

    # Nhịp 1: Tức thì gửi trạng thái đang kiểm tra UID
    _ok_p, pending_msg_id, _err_p = send_customer_message_with_id(
        chat_id,
        "⏳ <b>Đang kiểm tra UID Liên Quân và thông tin nhân vật, vui lòng chờ 1–3 giây...</b>",
    )

    profile = None
    try:
        from services.partners import fetch_mother_uid_profile
        profile = fetch_mother_uid_profile(uid=clean_uid, mode="fire")
    except Exception as exc:
        logger.warning("[customer_bot lq lookup error] uid=%s: %s", clean_uid, exc)
        profile = {"ok": False}

    if isinstance(profile, dict) and profile.get("not_found"):
        edit_customer_message(
            chat_id,
            pending_msg_id,
            f"❌ Không tìm thấy nhân vật Liên Quân với UID <code>{_esc(clean_uid)}</code>.\n"
            "Vui lòng kiểm tra lại UID trong hồ sơ game và gửi lại nhé!",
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
        "✅ <b>Kiểm tra hoàn tất: Liên Quân Mobile • UID Hợp lệ</b>",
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
    lines.append(f"\nChọn gói <b>Tăng Hot / Like</b> ({len(hl_packages)} gói đang mở bán):")

    kb, _cp, _tp = _render_paginated_packages_keyboard(
        hl_packages,
        page=1,
        nav_prefix="cat:lq",
        sel_prefix="pkg:sel",
        show_per_1k=False,
    )
    edit_customer_message(chat_id, pending_msg_id, "\n".join(lines), reply_markup=kb)
    return {
        "action": "lq_uid_found",
        "uid": clean_uid,
        "player_name": player_name,
        "package_count": len(hl_packages),
        "state": STATE_AWAITING_PACKAGE,
    }


def _handle_locket_target_input(db, sess_row: models.TelegramCustomerSession, chat_id: str, raw_target: str) -> dict:
    raw = str(raw_target or "").strip()
    if not raw:
        send_customer_message(
            chat_id,
            "Vui lòng gửi link Locket (<code>locket.cam/username</code>, <code>locket.com/...</code>) hoặc nhập trực tiếp username Locket:",
            reply_markup=_cancel_keyboard(),
        )
        return {"action": "locket_target_invalid", "state": STATE_AWAITING_LOCKET_TARGET}

    _ok_p, pending_msg_id, _err_p = send_customer_message_with_id(
        chat_id,
        "⏳ <b>Đang kiểm tra tài khoản Locket và trạng thái mục tiêu, vui lòng chờ 1–3 giây...</b>",
    )

    clean_username = ""
    looks_like_url = bool(re.search(r"https?://", raw, re.IGNORECASE) or any(ch in raw for ch in ("/", "?", "=")))
    m_url = _LOCKET_URL_RE.search(raw)
    if m_url:
        try:
            from services.link_doctor import analyze_link
            ld = analyze_link(m_url.group(0), expected_platform="locket", check_public=False)
            if ld.get("status") == "INVALID":
                err_txt = _scrub_partner_brands(ld.get("message") or "Link Locket không hợp lệ.")
                edit_customer_message(
                    chat_id,
                    pending_msg_id,
                    f"❌ <b>Mục tiêu không hợp lệ:</b> {_esc(err_txt)}\n"
                    "Vui lòng gửi link <code>https://locket.cam/ten_cua_ban</code> hoặc nhập username Locket!",
                    reply_markup=_cancel_keyboard(),
                )
                return {"action": "target_invalid_blocked", "blocked": True, "state": STATE_AWAITING_LOCKET_TARGET}
            clean_username = str(ld.get("object_id") or "").strip().lstrip("@")
        except Exception:
            pass
        if not clean_username:
            p = urllib.parse.urlparse(m_url.group(0))
            segs = [s for s in (p.path or "").split("/") if s]
            clean_username = segs[-1].lstrip("@") if segs else ""
    elif looks_like_url:
        edit_customer_message(
            chat_id,
            pending_msg_id,
            "❌ <b>Mục tiêu không hợp lệ:</b> Link không phải trang cá nhân Locket hợp lệ.\n"
            "Vui lòng gửi link <code>https://locket.cam/ten_cua_ban</code> hoặc nhập username Locket!",
            reply_markup=_cancel_keyboard(),
        )
        return {"action": "target_invalid_blocked", "blocked": True, "state": STATE_AWAITING_LOCKET_TARGET}
    else:
        clean_username = re.sub(r"[^A-Za-z0-9._-]", "", raw.lstrip("@")).strip()

    if not clean_username or len(clean_username) < 2:
        edit_customer_message(
            chat_id,
            pending_msg_id,
            "❌ Username / Link Locket chưa hợp lệ. Vui lòng gửi dạng <code>locket.cam/username</code> hoặc <code>username</code> (tối thiểu 2 ký tự):",
            reply_markup=_cancel_keyboard(),
        )
        return {"action": "locket_target_invalid", "state": STATE_AWAITING_LOCKET_TARGET}

    locket_pkgs = _load_locket_packages_for_bot()
    draft = {
        "flow": "locket",
        "username": clean_username,
        "target": clean_username,
        "available_packages": locket_pkgs,
    }
    _update_customer_session(db, sess_row, STATE_AWAITING_PACKAGE, draft=draft)

    kb, _cp, _tp = _render_paginated_packages_keyboard(
        locket_pkgs,
        page=1,
        nav_prefix="cat:locket",
        sel_prefix="pkg:sel",
        show_per_1k=False,
    )
    msg = (
        "✅ <b>Kiểm tra hoàn tất: Locket Gold • Tài khoản hợp lệ</b>\n"
        f"• Username Locket: <code>{_esc(clean_username)}</code>\n\n"
        f"Chọn gói <b>Nâng Cấp Locket Gold</b> ({len(locket_pkgs)} gói đang mở bán):"
    )
    edit_customer_message(chat_id, pending_msg_id, msg, reply_markup=kb)
    return {
        "action": "locket_packages_shown",
        "username": clean_username,
        "package_count": len(locket_pkgs),
        "state": STATE_AWAITING_PACKAGE,
    }


def _handle_social_link_input(db, sess_row: models.TelegramCustomerSession, chat_id: str, raw_url: str, lang: str = "vi") -> dict:
    """
    2-step verified Link Doctor pipeline for ALL social platforms:
      Step 1: Send immediate "⏳ Đang kiểm tra mục tiêu và trạng thái công khai, vui lòng chờ 1–3 giây..."
      Step 2: Run Link Doctor -> block junk/search/root/PRIVATE_OR_LOCKED -> edit message in-place
              with "✅ Kiểm tra hoàn tất: [Nền tảng • Loại mục tiêu • Công khai]" and smart action groups.
    """
    # Nhịp 1: Tức thì gửi tin nhắn kiểm tra và giữ message_id
    _ok_p, pending_msg_id, _err_p = send_customer_message_with_id(
        chat_id,
        "⏳ <b>Đang kiểm tra mục tiêu và trạng thái công khai, vui lòng chờ 1–3 giây...</b>",
    )

    from services.link_doctor import analyze_link, check_non_target_junk_url

    # Deterministic pre-check (works even if offline or Link Doctor is degraded)
    try:
        parsed_raw = urllib.parse.urlparse(raw_url)
        host_raw = (parsed_raw.hostname or "").lower()
        pre_plat = ""
        for dom, pk in (
            ("tiktok.com", "tiktok"), ("tiktokv.com", "tiktok"),
            ("facebook.com", "facebook"), ("fb.watch", "facebook"), ("fb.com", "facebook"),
            ("instagram.com", "instagram"), ("instagr.am", "instagram"),
            ("youtube.com", "youtube"), ("youtu.be", "youtube"),
            ("threads.net", "threads"), ("threads.com", "threads"),
            ("shopee.vn", "shopee"), ("shp.ee", "shopee"),
            ("locket.cam", "locket"), ("locket.com", "locket"), ("locket.camera", "locket"),
            ("t.me", "telegram"), ("telegram.me", "telegram"),
            ("x.com", "twitter"), ("twitter.com", "twitter"),
        ):
            if host_raw == dom or host_raw.endswith("." + dom):
                pre_plat = pk
                break
        pre_junk = check_non_target_junk_url(pre_plat, parsed_raw) if pre_plat else None
        if pre_junk:
            _update_customer_session(db, sess_row, STATE_IDLE, draft={})
            edit_customer_message(
                chat_id,
                pending_msg_id,
                f"❌ <b>{_esc(pre_junk)}</b>",
                reply_markup=_main_menu_keyboard(lang),
            )
            return {"action": "target_invalid_blocked", "blocked": True, "reason": pre_junk, "state": STATE_IDLE}
    except Exception:
        pass

    ld_res = analyze_link(raw_url, check_public=True)
    status = str(ld_res.get("status") or "").upper()
    pub_status = str(ld_res.get("public_status") or "").upper()
    platform = str(ld_res.get("detected_platform") or "").strip().lower()
    target_kind = str(ld_res.get("link_kind") or "unknown").strip().lower()
    canonical_url = str(ld_res.get("canonical_url") or ld_res.get("clean_url") or raw_url).strip()

    # 1. Block invalid / search / junk / non-existent targets
    if status == "INVALID" or not platform:
        err_msg = _scrub_partner_brands(
            str(ld_res.get("message") or "Mục tiêu không hợp lệ. Vui lòng dán đúng link Video, Bài viết hoặc Trang cá nhân.")
        )
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        edit_customer_message(
            chat_id,
            pending_msg_id,
            f"❌ <b>{_esc(err_msg)}</b>",
            reply_markup=_main_menu_keyboard(lang),
        )
        return {"action": "target_invalid_blocked", "blocked": True, "reason": err_msg, "state": STATE_IDLE}

    # 2. Block private / locked targets
    if status == "PRIVATE_OR_LOCKED" or pub_status == "PRIVATE_OR_LOCKED" or ld_res.get("is_public") is False:
        priv_msg = _scrub_partner_brands(
            str(
                ld_res.get("message")
                or "Bài viết/Video đang để Riêng tư (hoặc đã bị xóa/khóa) — vui lòng bật Công khai rồi gửi lại link nhé!"
            )
        )
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        edit_customer_message(
            chat_id,
            pending_msg_id,
            f"🔒 <b>Không thể tạo đơn — Mục tiêu đang Riêng tư / Bị khóa:</b>\n{_esc(priv_msg)}\n\n"
            "Hãy chuyển bài viết/tài khoản sang chế độ <b>Công khai (Public)</b> rồi gửi lại link cho Bot nhé!",
            reply_markup=_main_menu_keyboard(lang),
        )
        return {"action": "target_private_blocked", "blocked": True, "reason": priv_msg, "state": STATE_IDLE}

    # Route Locket links straight to Locket Gold packages!
    if platform == "locket":
        return _handle_locket_target_input(db, sess_row, chat_id, canonical_url)

    # 3. Valid public (or unverified fallback) MXH target -> smart action group filtering!
    all_platform_pkgs = _load_mxh_packages_for_bot(platform=platform, action_group=None, limit=200)
    is_profile_target = (target_kind == "profile")

    if is_profile_target:
        allowed_groups = ["follow"]
        filtered_quick_pkgs = [p for p in all_platform_pkgs if p.get("action_group") == "follow"] or all_platform_pkgs[:6]
    else:
        present_groups = []
        for gkey, _glbl, _gkws in _ACTION_GROUP_META:
            if any(p.get("action_group") == gkey for p in all_platform_pkgs):
                present_groups.append(gkey)
        allowed_groups = present_groups or ["like", "view", "comment", "share"]
        filtered_quick_pkgs = [p for p in all_platform_pkgs if p.get("action_group") != "follow"] or all_platform_pkgs[:6]

    draft = {
        "flow": "mxh",
        "platform": platform,
        "target_kind": target_kind,
        "link": canonical_url,
        "target": canonical_url,
        "allowed_groups": allowed_groups,
        "available_packages": filtered_quick_pkgs[:12],
    }
    _update_customer_session(db, sess_row, STATE_AWAITING_ACTION_GROUP, draft=draft)

    plat_lbl = _PLATFORM_LABELS_VI.get(platform, platform.title())
    kind_lbl = _TARGET_KIND_LABELS_VI.get(target_kind, "Liên kết")
    pub_lbl = "Công khai" if pub_status == "PUBLIC" else "Hợp lệ"

    kb_rows = []
    for gkey in allowed_groups:
        cnt = sum(1 for p in all_platform_pkgs if p.get("action_group") == gkey)
        glbl = _ACTION_GROUP_LABELS.get(gkey, gkey.title())
        kb_rows.append([{
            "text": f"{glbl} ({cnt} gói)" if cnt else glbl,
            "callback_data": f"grp:sel:{gkey}:1",
        }])
    kb_rows.append([{"text": "Hủy & Quay lại Menu chính", "callback_data": "menu:cancel"}])

    profile_note = (
        "\n💡 <i>Đây là link Trang cá nhân / Kênh — hệ thống chỉ hiển thị nhóm Follow/Sub để tránh chọn nhầm. "
        "Muốn mua Tim/Like/View bài lẻ, hãy gửi link video/bài viết cụ thể nhé!</i>\n"
        if is_profile_target
        else ""
    )
    msg = (
        f"✅ <b>Kiểm tra hoàn tất: {_esc(plat_lbl)} • {_esc(kind_lbl)} • {_esc(pub_lbl)}</b>\n"
        f"• Mục tiêu: <code>{_esc(canonical_url)}</code>"
        f"{profile_note}\n"
        "Chọn <b>Nhóm nhu cầu</b> bên dưới để xem đầy đủ toàn bộ gói đang mở bán:"
    )
    edit_customer_message(chat_id, pending_msg_id, msg, reply_markup={"inline_keyboard": kb_rows})
    return {
        "action": "tiktok_packages_shown" if platform == "tiktok" else "mxh_groups_shown",
        "platform": platform,
        "target_kind": target_kind,
        "allowed_groups": allowed_groups,
        "link": canonical_url,
        "package_count": len(all_platform_pkgs),
        "state": STATE_AWAITING_ACTION_GROUP,
    }


def _handle_tiktok_link_input(db, sess_row: models.TelegramCustomerSession, chat_id: str, tiktok_url: str) -> dict:
    return _handle_social_link_input(db, sess_row, chat_id, tiktok_url)


def _handle_mxh_group_page(
    db,
    sess_row: models.TelegramCustomerSession,
    chat_id: str,
    group_key: str,
    page: int = 1,
    edit_msg_id: int | None = None,
) -> dict:
    draft = sess_row.get_draft()
    platform = str(draft.get("platform") or "tiktok").strip().lower()
    target_kind = str(draft.get("target_kind") or "video").strip().lower()
    target_url = str(draft.get("target") or draft.get("link") or "").strip()
    if not target_url:
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(chat_id, "Phiên đã hết hạn. Vui lòng dán lại link cần chạy nhé!", reply_markup=_main_menu_keyboard())
        return {"action": "session_expired", "state": STATE_IDLE}

    if target_kind == "profile" and group_key != "follow":
        send_customer_message(
            chat_id,
            "⚠️ Link trang cá nhân/kênh chỉ dùng được cho nhóm <b>Tăng Follow / Sub</b>. "
            "Vui lòng gửi link video/bài viết cụ thể nếu bạn muốn tăng Tim/View/Comment!",
            reply_markup=_cancel_keyboard(),
        )
        return {"action": "profile_group_blocked", "state": sess_row.state}

    pkgs = _load_mxh_packages_for_bot(platform=platform, action_group=group_key, limit=200)
    if not pkgs:
        send_customer_message(
            chat_id,
            f"Hiện nhóm <b>{_esc(_ACTION_GROUP_LABELS.get(group_key, group_key))}</b> của {_esc(_PLATFORM_LABELS_VI.get(platform, platform))} "
            "đang tạm bảo trì. Vui lòng chọn nhóm khác!",
            reply_markup=_cancel_keyboard(),
        )
        return {"action": "group_empty", "state": sess_row.state}

    draft["selected_group"] = group_key
    draft["group_packages"] = pkgs
    draft["available_packages"] = pkgs
    _update_customer_session(db, sess_row, STATE_AWAITING_PACKAGE, draft=draft)

    kb, cur_p, total_p = _render_paginated_packages_keyboard(
        pkgs,
        page=page,
        nav_prefix=f"grp:sel:{group_key}",
        sel_prefix="mpkg:sel",
        show_per_1k=True,
        back_cb="grp:back",
        back_label="⬅️ Chọn nhóm nhu cầu khác",
    )
    plat_lbl = _PLATFORM_LABELS_VI.get(platform, platform.title())
    grp_lbl = _ACTION_GROUP_LABELS.get(group_key, group_key)
    msg = (
        f"<b>{_esc(plat_lbl)} • {_esc(grp_lbl)}</b>\n"
        f"• Tổng số gói đang bán: <b>{len(pkgs)}</b> (Trang {cur_p}/{total_p})\n"
        f"• Link: <code>{_esc(target_url)}</code>\n\n"
        "Bấm chọn gói bạn muốn chạy (giá hiển thị theo 1.000 lượt):"
    )
    if edit_msg_id is not None:
        edit_customer_message(chat_id, edit_msg_id, msg, reply_markup=kb)
    else:
        send_customer_message(chat_id, msg, reply_markup=kb)
    return {
        "action": "group_packages_shown",
        "platform": platform,
        "group": group_key,
        "page": cur_p,
        "total_pages": total_p,
        "package_count": len(pkgs),
        "state": STATE_AWAITING_PACKAGE,
    }


def _handle_mxh_package_pick(db, sess_row: models.TelegramCustomerSession, chat_id: str, idx_str: str) -> dict:
    """Select an MXH package and prompt for flexible Quantity inside [min_qty, max_qty]."""
    draft = sess_row.get_draft()
    pkgs = draft.get("group_packages") or draft.get("available_packages") or []
    try:
        idx = int(idx_str)
    except (TypeError, ValueError):
        idx = -1
    if idx < 0 or idx >= len(pkgs) or not isinstance(pkgs[idx], dict):
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(chat_id, "Phiên chọn gói đã cũ. Vui lòng dán lại link nhé!", reply_markup=_main_menu_keyboard())
        return {"action": "package_expired", "state": STATE_IDLE}

    chosen = dict(pkgs[idx])
    min_q = max(10, int(chosen.get("min_qty") or 100))
    max_q = max(min_q, int(chosen.get("max_qty") or 100000))
    draft["pending_qty_package"] = chosen
    _update_customer_session(db, sess_row, STATE_AWAITING_QUANTITY, draft=draft)

    candidates = [min_q, 500, 1000, 2000, 5000, 10000]
    valid_presets = []
    for c in candidates:
        if min_q <= c <= max_q and c not in valid_presets:
            valid_presets.append(c)
    if not valid_presets:
        valid_presets = [min_q]

    preset_rows = []
    row_buf = []
    for q in valid_presets[:6]:
        lbl = f"Min ({q:,})" if q == min_q else f"{q:,}"
        row_buf.append({"text": lbl, "callback_data": f"qty:set:{q}"})
        if len(row_buf) == 3:
            preset_rows.append(row_buf)
            row_buf = []
    if row_buf:
        preset_rows.append(row_buf)
    preset_rows.append([{"text": "Hủy & Quay lại Menu chính", "callback_data": "menu:cancel"}])

    unit_p = float(chosen.get("unit_price") or 0)
    price_1k = int(chosen.get("price_per_1k") or round(unit_p * 1000))
    msg = (
        "<b>Chọn số lượng cần tăng</b>\n"
        f"• Gói: <b>{_esc(chosen.get('base_name') or chosen.get('package_name'))}</b>\n"
        f"• Đơn giá: <b>{_esc(format_currency_vnd(price_1k))} / 1.000</b>\n"
        f"• Giới hạn cho phép: <b>{min_q:,} — {max_q:,}</b>\n\n"
        "Bấm chọn nhanh mốc số lượng bên dưới HOẶC <b>gõ trực tiếp con số</b> bất kỳ vào khung chat:"
    )
    send_customer_message(chat_id, msg, reply_markup={"inline_keyboard": preset_rows})
    return {
        "action": "awaiting_quantity",
        "min_qty": min_q,
        "max_qty": max_q,
        "presets": valid_presets,
        "state": STATE_AWAITING_QUANTITY,
    }


def _handle_quantity_input(db, sess_row: models.TelegramCustomerSession, chat_id: str, raw_qty: str) -> dict:
    draft = sess_row.get_draft()
    pkg = draft.get("pending_qty_package") if isinstance(draft.get("pending_qty_package"), dict) else None
    if not pkg:
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(chat_id, "Phiên nhập số lượng đã hết hạn. Vui lòng dán lại link nhé!", reply_markup=_main_menu_keyboard())
        return {"action": "qty_expired", "state": STATE_IDLE}

    clean_num = re.sub(r"[.,\s]", "", str(raw_qty or ""))
    if not clean_num.isdigit():
        send_customer_message(
            chat_id,
            "⚠️ Vui lòng nhập <b>một số nguyên dương</b> hợp lệ (VD: <code>1000</code>) hoặc bấm nút chọn nhanh ở trên:",
            reply_markup=_cancel_keyboard(),
        )
        return {"action": "quantity_invalid", "state": STATE_AWAITING_QUANTITY}

    qty = int(clean_num)
    cfg = config_manager.load_config() or {}
    from utils import compute_mxh_unit_and_total
    from services.tangtim_client import canonical_mxh_services_by_id, is_mxh_service_tangtim_ready
    sid = str(pkg.get("package_id") or "")
    live = canonical_mxh_services_by_id(cfg).get(sid)
    if not live or live.get("active", True) is False or live.get("admin_disabled") or live.get("enabled", True) is False or live.get("is_active", True) is False or live.get("upstream_available", True) is False or live.get("is_maintenance") or not is_mxh_service_tangtim_ready(live, cfg=cfg):
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(chat_id, "Gói đã ngừng nhận đơn. Vui lòng chọn lại dịch vụ.", reply_markup=_main_menu_keyboard())
        return {"action": "service_unavailable", "state": STATE_IDLE}
    # A pre-release draft might still contain the wrong featured action/name.
    plat = str(pkg.get("package_type") or live.get("platform") or "")
    live_name_raw = safe_str(live.get("name") or f"Gói {plat.title()} #{sid}", max_len=140)
    live_name = _clean_mxh_bot_package_name(live_name_raw, f"Tương tác {plat.title()} #{sid}")
    if pkg.get("base_name") and pkg["base_name"] != live_name:
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(chat_id, "Thông tin gói đã thay đổi. Vui lòng chọn lại dịch vụ để tránh đặt nhầm.", reply_markup=_main_menu_keyboard())
        return {"action": "service_changed", "state": STATE_IDLE}

    min_q = safe_int(live.get("min") or live.get("min_qty") or 100, default=100, min_v=10, max_v=1_000_000)
    max_q = safe_int(live.get("max") or live.get("max_qty") or max(min_q, 100000), default=max(min_q, 100000), min_v=min_q, max_v=50_000_000)
    if qty < min_q or qty > max_q:
        send_customer_message(
            chat_id,
            f"⚠️ Số lượng <b>{qty:,}</b> nằm ngoài khoảng cho phép (<b>{min_q:,} — {max_q:,}</b>). Vui lòng nhập lại!",
            reply_markup=_cancel_keyboard(),
        )
        return {"action": "quantity_out_of_range", "min_qty": min_q, "max_qty": max_q, "state": STATE_AWAITING_QUANTITY}
    pricing = compute_mxh_unit_and_total(live, cfg, qty)
    amount = int(pricing["amount"])
    cost_amount = int(pricing["cost_amount"])
    if amount <= 0:
        send_customer_message(chat_id, "Gói chưa có giá hợp lệ. Vui lòng chọn lại.", reply_markup=_main_menu_keyboard())
        return {"action": "invalid_price", "state": STATE_AWAITING_QUANTITY}

    chosen = dict(pkg)
    chosen["quantity"] = qty
    chosen["amount"] = int(amount)
    chosen["cost_amount"] = int(cost_amount)
    chosen["base_name"] = live_name
    chosen["short_label"] = live_name[:38]
    chosen["min_qty"], chosen["max_qty"] = min_q, max_q
    chosen["unit_price"] = float(pricing["effective_unit_price"])
    chosen["price_per_1k"] = int(round(chosen["unit_price"] * 1000))
    chosen["package_name"] = f"{live_name} ({qty:,})"
    draft["selected_package"] = chosen
    _update_customer_session(db, sess_row, STATE_AWAITING_ZALO, draft=draft)

    return _prompt_for_zalo(sess_row, chat_id, draft, chosen)


def _prompt_for_zalo(sess_row: models.TelegramCustomerSession, chat_id: str, draft: dict, chosen: dict) -> dict:
    kb_rows = []
    saved_zalo = str(sess_row.zalo_phone or "").strip()
    amt_val = int(chosen.get("amount") or 0)
    if saved_zalo and re.fullmatch(r"0[35789]\d{8}", saved_zalo):
        kb_rows.append([{"text": f"📱 Dùng SĐT đã lưu: {saved_zalo}", "callback_data": "zalo:reuse"}])
        # Payment method is selected after the final quote, never before confirmation.
    kb_rows.append([{"text": "Hủy đơn này", "callback_data": "menu:cancel"}])

    target_disp = str(draft.get("target") or draft.get("link") or draft.get("uid") or draft.get("username") or "Nhận qua Zalo/Email")[:220]
    pkg_disp = str(chosen.get("package_name") or "Dịch vụ DTHub")[:140]
    msg = (
        "<b>Xác nhận gói đã chọn</b>\n"
        f"• Gói: <b>{_esc(pkg_disp)}</b>\n"
        f"• Số lượng: <b>{int(chosen.get('quantity') or 1):,}</b>\n"
        f"• Mục tiêu: <code>{_esc(target_disp)}</code>\n"
        f"• Tổng thanh toán: <b>{_esc(format_currency_vnd(amt_val))}</b>\n\n"
        "Chọn SĐT đã lưu hoặc nhập <b>Số điện thoại Zalo</b> để xem giá cuối cùng trước khi xác nhận:"
    )
    send_customer_message(chat_id, msg, reply_markup={"inline_keyboard": kb_rows})
    return {
        "action": "awaiting_zalo",
        "selected_package": chosen,
        "state": STATE_AWAITING_ZALO,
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
            "Phiên chọn gói đã cũ. Vui lòng dán lại link hoặc chọn dịch vụ từ Menu chính!",
            reply_markup=_main_menu_keyboard(),
        )
        return {"action": "package_expired", "state": STATE_IDLE}

    chosen = dict(avail[idx])
    draft["selected_package"] = chosen
    stype = str(chosen.get("service_type") or "")
    if stype == "bundle":
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(chat_id, f"<b>{_esc(chosen.get('package_name'))}</b>\nCombo cần nhập mục tiêu riêng cho từng dịch vụ và tạo giỏ hàng chung. Mở web DTHub để đặt đúng giá và nhận một mã VietQR.", reply_markup={"inline_keyboard": [
            [{"text": "Mở web DTHub", "url": _resolve_public_base_url()}],
            [{"text": "Trang chủ", "callback_data": "shop:home"}],
        ]})
        return {"action": "bundle_web_checkout", "state": STATE_IDLE}
    if not draft.get("target") and stype in ("premium", "chungsuc"):
        _update_customer_session(db, sess_row, STATE_AWAITING_SERVICE_TARGET, draft=draft)
        prompt = "Nhập email hoặc tài khoản nhận gói (không gửi mật khẩu)." if stype == "premium" else "Nhập mã mời hoặc đường dẫn Chung Sức Liên Quân."
        send_customer_message(chat_id, prompt, reply_markup=_cancel_keyboard())
        return {"action": "service_target_required", "state": STATE_AWAITING_SERVICE_TARGET}
    _update_customer_session(db, sess_row, STATE_AWAITING_ZALO, draft=draft)
    return _prompt_for_zalo(sess_row, chat_id, draft, chosen)


def _handle_catalog_listing(
    db,
    sess_row: models.TelegramCustomerSession,
    chat_id: str,
    catalog_kind: str,
    page: int = 1,
    edit_msg_id: int | None = None,
) -> dict:
    if catalog_kind == "bundles":
        pkgs = _load_bundle_packages_for_bot(db)
        title = "🎁 <b>GÓI COMBO ƯU ĐÃI ĐANG MỞ BÁN</b>"
        empty_msg = "Hiện chưa có gói Combo ưu đãi nào đang mở bán. Bạn có thể đặt lẻ từng dịch vụ nhé!"
    elif catalog_kind == "premium":
        pkgs = _load_premium_packages_for_bot()
        title = "💎 <b>TÀI KHOẢN PREMIUM ĐANG MỞ BÁN</b>"
        empty_msg = "Hiện kho Tài Khoản Premium đang cập nhật. Vui lòng thử lại sau ít phút nhé!"
    elif catalog_kind == "locket":
        draft = sess_row.get_draft()
        pkgs = draft.get("available_packages") or _load_locket_packages_for_bot()
        title = "👑 <b>GÓI NÂNG CẤP LOCKET GOLD</b>"
        empty_msg = "Hiện chưa có gói Locket Gold nào đang mở."
    elif catalog_kind == "chungsuc":
        pkgs = _load_chungsuc_packages_for_bot()
        title = "🎮 <b>GÓI CHUNG SỨC LIÊN QUÂN</b>"
        empty_msg = "Dịch vụ Chung Sức Liên Quân hiện đang tạm tắt / chờ mùa sự kiện mới."
    elif catalog_kind == "lq":
        draft = sess_row.get_draft()
        pkgs = draft.get("available_packages") or _build_hotlike_bot_packages()
        title = "🔥 <b>GÓI TĂNG HOT LIÊN QUÂN</b>"
        empty_msg = "Hiện chưa có gói Tăng Hot nào đang mở."
    else:
        return {"action": "unknown_catalog", "state": sess_row.state}

    if not pkgs:
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(chat_id, empty_msg, reply_markup=_main_menu_keyboard())
        return {"action": f"{catalog_kind}_empty", "state": STATE_IDLE}

    draft = sess_row.get_draft() if catalog_kind in ("locket", "lq") else {"flow": catalog_kind}
    draft["available_packages"] = pkgs
    _update_customer_session(db, sess_row, STATE_AWAITING_PACKAGE, draft=draft)

    kb, cur_p, total_p = _render_paginated_packages_keyboard(
        pkgs,
        page=page,
        nav_prefix=f"cat:{catalog_kind}",
        sel_prefix="pkg:sel",
        show_per_1k=False,
    )
    msg = f"{title}\n• Tổng số gói: <b>{len(pkgs)}</b> (Trang {cur_p}/{total_p})\n\nBấm chọn gói bạn muốn đặt ngay:"
    if edit_msg_id is not None:
        edit_customer_message(chat_id, edit_msg_id, msg, reply_markup=kb)
    else:
        send_customer_message(chat_id, msg, reply_markup=kb)
    return {
        "action": f"{catalog_kind}_catalog_shown",
        "package_count": len(pkgs),
        "page": cur_p,
        "state": STATE_AWAITING_PACKAGE,
    }


def _handle_zalo_and_create_order(
    db,
    sess_row: models.TelegramCustomerSession,
    chat_id: str,
    raw_zalo: str,
    username: str = "",
    first_name: str = "",
    lang: str = "vi",
    confirmed_nonce: str = "",
) -> dict:
    # Serialize final confirmation per private Telegram chat. The order PK and consumed draft commit together.
    sess_row = db.query(models.TelegramCustomerSession).filter_by(chat_id=str(chat_id)).populate_existing().with_for_update().first()
    if sess_row is None:
        return {"action": "draft_missing", "state": STATE_IDLE}
    draft = sess_row.get_draft()
    prior = draft.get("order_confirmation") if isinstance(draft.get("order_confirmation"), dict) else {}
    if confirmed_nonce:
        if sess_row.state != STATE_AWAITING_ORDER_CONFIRM or not hmac.compare_digest(str(prior.get("nonce") or ""), str(confirmed_nonce)) or int(prior.get("expires", 0)) <= int(now_gmt7().timestamp()):
            send_customer_message(chat_id, "Yêu cầu xác nhận cũ đã hết hạn hoặc đã được xử lý. Mở Đơn của tôi để kiểm tra.", reply_markup=_main_menu_keyboard(lang))
            return {"action": "confirmation_expired", "state": sess_row.state}
        raw_zalo = str(prior.get("zalo") or "")
    elif sess_row.state != STATE_AWAITING_ZALO:
        send_customer_message(chat_id, "Hãy xác nhận đơn hiện tại hoặc chọn lại dịch vụ.", reply_markup=_main_menu_keyboard(lang))
        return {"action": "confirmation_required", "state": sess_row.state}
    selected = draft.get("selected_package") if isinstance(draft.get("selected_package"), dict) else None
    target_val = str(draft.get("target") or draft.get("link") or draft.get("uid") or draft.get("username") or "").strip()

    if not selected or not target_val:
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(
            chat_id,
            "Không tìm thấy đơn nháp hiện tại. Hãy chọn dịch vụ mới từ Menu chính nhé!",
            reply_markup=_main_menu_keyboard(lang),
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
            reply_markup=_main_menu_keyboard(lang),
        )
        return {"action": "firewall_blocked", "blocked": True, "state": STATE_IDLE}

    stype = str(selected.get("service_type") or "mxh").strip().lower()
    base_amount = max(2000, int(selected.get("amount") or 0))
    qty = max(1, int(selected.get("quantity") or 1))
    cost_amount = max(0, int(selected.get("cost_amount") or 0))
    pkg_id = str(selected.get("package_id") or "").strip()
    pkg_type = str(selected.get("package_type") or "").strip() or None
    pkg_name = _scrub_partner_brands(str(selected.get("package_name") or "Dịch Vụ DTH"))

    # Wave 4 Dynamic VIP Discount alignment
    vip_pct = 0
    vip_tier_name = ""
    try:
        if hasattr(models, "get_vip_discount"):
            vip_info = (
                models.get_vip_discount(
                    None,
                    phone=zalo_norm,
                    uid=target_val if stype in ("hotlike", "mxh") else "",
                )
                or {}
            )
            from services.partner_tiers import group_vip
            vip_info = group_vip(vip_info, config_manager.load_config() or {}, stype, phone=zalo_norm, chat_id=chat_id, db=db)
            vip_pct = max(0, min(50, int(vip_info.get("discount_pct", 0) or 0)))
            vip_tier_name = str(
                vip_info.get("current_tier_name") or vip_info.get("tier_label") or ""
            ).strip()
    except Exception as exc:
        logger.warning("[customer_bot vip discount warning] %s", exc)
        vip_pct = 0

    amount = base_amount
    if vip_pct > 0:
        vip_disc_fn = getattr(models, "apply_vip_discount_vnd", None)
        if not callable(vip_disc_fn):
            from utils import apply_vip_discount_vnd as vip_disc_fn
        round_step = 0 if stype == "hotlike" else 1000
        amount = int(vip_disc_fn(base_amount, vip_pct, min_amount=1000, round_step=round_step))

    from services.partner_tiers import GROUPS, enabled, protect_price
    if stype in GROUPS and enabled(config_manager.load_config() or {}):
        quote = protect_price(base_amount, vip_pct, cost_amount if cost_amount > 0 else None)
        amount = quote["amount"]
        vip_pct = quote["discount_pct"]

    canonical = {}
    if stype == "bundle":
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(chat_id, "Combo cần đặt qua giỏ hàng web với mục tiêu từng dịch vụ.", reply_markup={"inline_keyboard": [[{"text": "Mở DTHub", "url": _resolve_public_base_url()}], [{"text": "Trang chủ", "callback_data": "shop:home"}]]})
        return {"action": "bundle_web_checkout", "state": STATE_IDLE}
    if stype in ("mxh", "hotlike", "locket", "premium", "chungsuc"):
        from routes.orders import calculate_cart_item_server
        cfg = config_manager.load_config() or {}
        canonical_pkg_id = pkg_id.split(":", 1)[1] if stype == "premium" and ":" in pkg_id else pkg_id
        if stype == "premium":
            # Resolve the same DB-backed premium catalog used by the storefront.
            from app import _load_premium_services_from_db
            cfg = dict(cfg, premium_services=_load_premium_services_from_db(cfg.get("premium_services") or {}))
        try:
            canonical = calculate_cart_item_server(cfg, {
                "service_type": stype, "package_id": canonical_pkg_id,
                "package_type": pkg_type, "service_key": pkg_type or pkg_id,
                "link": target_val, "target": target_val,
                "username": target_val if stype == "locket" else "",
                "uid": target_val if stype == "hotlike" else "",
                "quantity": qty, "platform": pkg_type if stype in ("mxh", "premium") else "",
                "code": target_val if stype == "chungsuc" else "",
            }, vip_pct=vip_pct, quote_only=False)
        except Exception:
            logger.exception("Customer order canonical validation failed (type=%s)", stype)
            _update_customer_session(db, sess_row, STATE_IDLE, draft={})
            send_customer_message(chat_id, "Không thể xác nhận dịch vụ hoặc mục tiêu hiện tại. Vui lòng kiểm tra lại trên web DTHub.", reply_markup=_main_menu_keyboard(lang))
            return {"action": "quote_unavailable", "state": STATE_IDLE}
        base_amount = int(canonical["base_amount"])
        amount = int(canonical["amount"])
        cost_amount = int(canonical["cost_amount"])
        qty = int(canonical["quantity"])
        pkg_id = str(canonical["package_id"])
        pkg_type = canonical.get("package_type")
        pkg_name = _scrub_partner_brands(str(canonical["package_name"]))
        target_val = str(canonical.get("target") or canonical.get("code") or target_val)
        vip_pct = int(canonical.get("discount_pct") or 0)

    prefix_map = {
        "hotlike": "HL",
        "chungsuc": "CS",
        "locket": "LK",
        "premium": "PR",
        "bundle": "TT",
        "mxh": "TT",
    }
    prefix = prefix_map.get(stype, "TT")
    # Persist the exact quote and an order identity before showing the confirm button.
    fingerprint = hashlib.sha256(json.dumps([stype, pkg_id, target_val, qty, amount, cost_amount, zalo_norm], ensure_ascii=False).encode("utf-8")).hexdigest()
    if not confirmed_nonce or prior.get("fingerprint") != fingerprint:
        nonce = secrets.token_hex(12)
        order_id = generate_order_id(prefix)
        draft["order_confirmation"] = {"nonce": nonce, "order_id": order_id, "fingerprint": fingerprint, "zalo": zalo_norm, "expires": int(now_gmt7().timestamp()) + 600}
        _update_customer_session(db, sess_row, STATE_AWAITING_ORDER_CONFIRM, draft=draft, zalo_phone=zalo_norm)
        price_line = f"• Giá đơn: <b>{_esc(format_currency_vnd(amount))}</b>"
        if amount < 2000:
            price_line += "\n• VietQR tối thiểu: <b>2.000đ</b>"
        send_customer_message(chat_id, "<b>✅ KIỂM TRA TRƯỚC KHI ĐẶT</b>\n"
            f"• Gói: <b>{_esc(pkg_name)}</b>\n• Số lượng: {qty:,}\n• Mục tiêu: <code>{_esc(target_val[:180])}</code>\n"
            f"{price_line}\n\nBấm xác nhận để tạo đơn. Chưa trừ tiền.", reply_markup={"inline_keyboard": [
                [{"text": "✅ Xác nhận tạo đơn", "callback_data": f"ord:confirm:{nonce}"}],
                [{"text": "Hủy • Trang chủ", "callback_data": "menu:cancel"}],
            ]})
        return {"action": "awaiting_order_confirmation", "state": STATE_AWAITING_ORDER_CONFIRM}
    order_id = str(prior["order_id"])
    qr_info = _create_qr_for_bot_order(amount, order_id)
    now_dt = now_gmt7()
    expires_dt = now_dt + timedelta(minutes=15)

    extra_obj = {
        "source": "telegram_customer_bot",
        "telegram_chat_id": str(chat_id),
        "customer_tg_chat_id": str(chat_id),
        "pkg_type": pkg_type or pkg_id,
        "service_id": pkg_id,
        "gross_amount": base_amount,
        "cash_paid_amount": amount,
        "vip_discount_pct": vip_pct,
        "vip_discount_amount": max(0, base_amount - amount),
        "voucher_used_amount": 0,
        "partner_cost_amount": cost_amount,
    }
    if stype == "hotlike":
        extra_obj["hotlike_type"] = pkg_type or pkg_id
    extra_obj.update(canonical.get("extra_fields") or {})
    linked_user = db.query(models.AuthUser).filter(models.AuthUser.telegram_id == str(chat_id)).first()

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
        username=canonical.get("username") if canonical else (target_val if stype == "locket" else None),
        uid=canonical.get("uid") if canonical else (target_val if stype == "hotlike" else None),
        code=canonical.get("code") if canonical else (target_val if stype == "hotlike" else None),
        raw_code=canonical.get("raw_code") if canonical else (target_val if stype == "hotlike" else None),
        link=canonical.get("link") if canonical else (target_val if stype == "mxh" else None),
        target=target_val,
        token=secrets.token_hex(16),
        qr_url=qr_info["qr_url"],
        quantity=qty,
        remains=qty,
        cost_amount=cost_amount,
        discount_pct=vip_pct,
        telegram_chat_id=str(chat_id),
        user_id=linked_user.id if linked_user else None,
        idempotency_key=hashlib.sha256(("tg-order:" + str(chat_id) + ":" + confirmed_nonce).encode()).hexdigest(),
        extra_data=json.dumps(extra_obj, ensure_ascii=False),
        created_at=now_dt,
        expires_at=expires_dt,
    )
    db.add(order)
    sess_row.state = STATE_IDLE
    sess_row.set_draft({})
    sess_row.zalo_phone = zalo_norm
    sess_row.updated_at = now_gmt7()
    db.commit()
    db.refresh(order)
    _sync_broadcast_subscriber_safe(
        chat_id=chat_id,
        username=username,
        first_name=first_name,
        zalo_phone=zalo_norm,
        db=db,
    )

    pay_kb_rows = [
        [{"text": f"💳 Thanh toán bằng Ví ({format_currency_vnd(amount)})", "callback_data": f"svc:wpay:{order_id}"}],
        [{"text": "Theo dõi đơn", "url": f"{_resolve_public_base_url()}/track/{urllib.parse.quote(order_id)}"}],
    ]
    pay_kb_rows.extend(_main_menu_keyboard(lang).get("inline_keyboard") or [])
    pay_kb = {"inline_keyboard": pay_kb_rows}

    vip_line = (
        f"• Ưu đãi VIP: <b>-{vip_pct}%{f' ({_esc(vip_tier_name[:40])})' if vip_tier_name else ''}</b>\n"
        if vip_pct > 0
        else ""
    )
    pkg_disp = pkg_name[:120]
    target_disp = target_val[:180]
    caption = (
        f"<b>🧾 Đơn mới #{_esc(order_id)}</b>\n\n"
        f"<b>{_esc(pkg_disp)}</b>\n"
        f"Mục tiêu: <code>{_esc(target_disp)}</code>\n"
        f"{vip_line}"
        f"\n<b>Thanh toán</b>\n"
        f"Giá đơn: <b>{_esc(format_currency_vnd(amount))}</b>\n"
        f"Chuyển khoản VietQR: <b>{_esc(format_currency_vnd(max(2000, amount)))}</b>\n"
        f"\n<b>Thông tin chuyển khoản</b>\n"
        f"Ngân hàng: <b>{_esc(qr_info['bank_name'][:80])}</b>\n"
        f"• Số tài khoản: <code>{_esc(qr_info['account_number'][:40])}</code>\n"
        f"• Chủ TK: <b>{_esc(qr_info['account_name'][:80])}</b>\n"
        f"• Nội dung CK (chính xác): <code>{_esc(order_id)}</code>\n\n"
        "Quét VietQR trong 15 phút hoặc chọn Thanh toán bằng Ví."
    )

    photo_ok, _photo_err = send_customer_photo(
        chat_id,
        qr_info["qr_url"],
        caption=caption,
        reply_markup=pay_kb,
    )
    if not photo_ok:
        send_customer_message(chat_id, caption, reply_markup=pay_kb)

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
        "discount_pct": vip_pct,
        "photo_sent": bool(photo_ok),
        "state": STATE_IDLE,
    }


def _to_vn_aware_dt(dt_val):
    """Normalize naive/aware datetimes (SQLite or PostgreSQL) to GMT+7 aware datetime."""
    if dt_val is None:
        return None
    if isinstance(dt_val, str):
        try:
            dt_val = datetime.fromisoformat(dt_val.replace("Z", "+00:00"))
        except Exception:
            return None
    if dt_val.tzinfo is None:
        return dt_val.replace(tzinfo=models.VN_TZ)
    return dt_val.astimezone(models.VN_TZ)


def _is_ticket_within_hours(ticket, now_dt, hours: int = 24) -> bool:
    ref_dt = _to_vn_aware_dt(getattr(ticket, "updated_at", None)) or _to_vn_aware_dt(getattr(ticket, "created_at", None))
    if ref_dt is None:
        return False
    now_vn = _to_vn_aware_dt(now_dt) or now_gmt7()
    return (now_vn - ref_dt) <= timedelta(hours=max(1, int(hours or 24)))


def upsert_customer_support_message(
    db,
    *,
    source: str = "telegram",
    body: str,
    telegram_chat_id: str = "",
    zalo_phone: str = "",
    order_code: str = "",
    subject: str = "",
    username: str = "",
    first_name: str = "",
    reuse_window_hours: int = 24,
    notify_admin: bool = True,
) -> dict:
    """
    Centralized, hardened SupportTicket + SupportMessage upsert shared by
    Telegram Customer Bot (`@huonglyai_bot`) and Web Support Intake.

    - Reuses customer's latest `OPEN`/`ANSWERED` ticket updated/created within 24h
      (matched by `telegram_chat_id` for Telegram, or `source='web'` + `zalo_phone`/`order_code` for Web).
    - Forces `ticket.status = 'OPEN'`, bumps `ticket.updated_at = now_gmt7()`, appends `SupportMessage`, commits.
    - Creates a fresh `SupportTicket` if none exists in the 24h window or previous ticket is `CLOSED`.
    - Immediately dispatches Admin Bot (`TELEGRAM_BOT_TOKEN`) alert with inline reply & web inbox buttons.
    """
    clean_body = safe_str(body, max_len=1500)
    if not clean_body:
        return {"ok": False, "error": "empty_body"}

    src = "telegram" if str(source or "web").strip().lower() == "telegram" else "web"
    cid = str(telegram_chat_id or "").strip()[:64]
    clean_phone = _normalize_zalo_digits(zalo_phone)
    clean_ord = safe_str(order_code, max_len=64).lstrip("#").upper()
    if not clean_ord:
        m_ord = _ORDER_CODE_INLINE_RE.search(clean_body)
        if m_ord:
            clean_ord = m_ord.group(1).upper()
    clean_subject = safe_str(subject, max_len=180)

    if not (hasattr(models, "SupportTicket") and hasattr(models, "SupportMessage")):
        return {"ok": False, "error": "support_models_unavailable"}

    own_db = db is None
    sess = _new_session() if own_db else db
    now_dt = now_gmt7()
    try:
        if src == "telegram" and clean_ord:
            from services.telegram_order_access import customer_owns_order, customer_owns_batch
            linked_order = sess.get(models.Order, clean_ord)
            linked_batch = sess.get(models.CartBatch, clean_ord) if linked_order is None else None
            if not (customer_owns_order(sess, linked_order, cid) or customer_owns_batch(sess, linked_batch, cid)):
                clean_ord = ""
        candidates = []
        if src == "telegram" and cid:
            candidates = (
                sess.query(models.SupportTicket)
                .filter(
                    models.SupportTicket.telegram_chat_id == cid,
                    models.SupportTicket.status.in_(["OPEN", "ANSWERED"]),
                )
                .order_by(models.SupportTicket.updated_at.desc(), models.SupportTicket.id.desc())
                .limit(5)
                .all()
            )
        elif src == "web":
            q_web = sess.query(models.SupportTicket).filter(
                models.SupportTicket.source == "web",
                models.SupportTicket.status.in_(["OPEN", "ANSWERED"]),
            )
            if clean_phone:
                q_web = q_web.filter(models.SupportTicket.zalo_phone == clean_phone)
            elif clean_ord:
                q_web = q_web.filter(models.SupportTicket.order_code == clean_ord)
            else:
                q_web = None
            if q_web is not None:
                candidates = (
                    q_web.order_by(models.SupportTicket.updated_at.desc(), models.SupportTicket.id.desc())
                    .limit(5)
                    .all()
                )

        existing = None
        for cand in candidates:
            if _is_ticket_within_hours(cand, now_dt, hours=reuse_window_hours):
                existing = cand
                break

        created_new = existing is None
        if existing is None:
            ticket_code = f"TK{secrets.token_hex(3).upper()}"
            for _ in range(5):
                if sess.query(models.SupportTicket).filter_by(ticket_code=ticket_code).first() is None:
                    break
                ticket_code = f"TK{secrets.token_hex(3).upper()}"
            ticket = models.SupportTicket(
                ticket_code=ticket_code,
                source=src,
                telegram_chat_id=cid if src == "telegram" else "",
                zalo_phone=clean_phone,
                order_code=clean_ord,
                subject=clean_subject or clean_body[:120],
                status="OPEN",
                created_at=now_dt,
                updated_at=now_dt,
            )
            sess.add(ticket)
            sess.flush()
        else:
            ticket = existing
            prev_up = _to_vn_aware_dt(ticket.updated_at)
            now_vn = _to_vn_aware_dt(now_dt)
            if prev_up is not None and now_vn is not None and now_vn <= prev_up:
                now_dt = prev_up + timedelta(microseconds=1000)
            if clean_ord and not ticket.order_code:
                ticket.order_code = clean_ord
            if clean_phone and not ticket.zalo_phone:
                ticket.zalo_phone = clean_phone
            ticket.status = "OPEN"
            ticket.updated_at = now_dt

        msg = models.SupportMessage(
            ticket_id=ticket.id,
            sender="customer",
            body=clean_body,
            created_at=now_dt,
        )
        sess.add(msg)
        sess.commit()
        sess.refresh(ticket)
        sess.refresh(msg)

        ticket_snapshot = ticket.to_dict()
        msg_snapshot = msg.to_dict()
        tcode = str(ticket.ticket_code or "")
        tid = ticket.id
    except Exception as exc:
        sess.rollback()
        logger.warning("[upsert_customer_support_message error] %s", exc)
        return {"ok": False, "error": str(exc)}
    finally:
        if own_db:
            sess.close()

    admin_alert = {"ok": False}
    if notify_admin:
        try:
            from services.telegram_admin_bot import notify_admin_support_ticket
            admin_alert = notify_admin_support_ticket(
                ticket_snapshot,
                clean_body,
                username=username,
                first_name=first_name,
                created_new=created_new,
            ) or {"ok": False}
        except Exception as exc:
            logger.warning("[upsert_customer_support_message admin alert warning] %s", exc)

    return {
        "ok": True,
        "ticket": ticket if not own_db else ticket_snapshot,
        "message": msg if not own_db else msg_snapshot,
        "ticket_dict": ticket_snapshot,
        "message_dict": msg_snapshot,
        "ticket_code": tcode,
        "ticket_id": tid,
        "created_new": created_new,
        "admin_notified": bool(admin_alert.get("ok")),
    }


def _handle_support_ticket_message(
    db,
    sess_row: models.TelegramCustomerSession,
    chat_id: str,
    body_text: str,
    username: str = "",
    first_name: str = "",
) -> dict:
    clean_body = safe_str(body_text, max_len=1500)
    if not clean_body:
        send_customer_message(
            chat_id,
            "Vui lòng nhập nội dung cần hỗ trợ (kèm mã đơn hàng nếu có):",
            reply_markup=_support_chat_keyboard(),
        )
        return {"action": "support_msg_too_short", "state": STATE_SUPPORT_CHAT}

    res = upsert_customer_support_message(
        db,
        source="telegram",
        body=clean_body,
        telegram_chat_id=str(chat_id),
        zalo_phone=str(sess_row.zalo_phone or ""),
        username=username,
        first_name=first_name,
        reuse_window_hours=24,
        notify_admin=True,
    )
    ticket_code = str(res.get("ticket_code") or "")
    ticket_id = res.get("ticket_id")
    created_new = bool(res.get("created_new", True))

    # Keep SUPPORT_CHAT active so consecutive customer messages never drop
    _update_customer_session(
        db,
        sess_row,
        STATE_SUPPORT_CHAT,
        draft={"ticket_code": ticket_code} if ticket_code else {},
    )

    if not created_new and ticket_code:
        reply_txt = (
            f"💬 <b>Đã gửi tiếp tới Admin (#{_esc(ticket_code)})</b>\n"
            "Admin đã nhận tin nhắn mới của bạn và sẽ phản hồi trực tiếp ngay tại đây. "
            "Bạn có thể nhắn thêm hoặc bấm nút bên dưới để quay về Menu chính:"
        )
        action_name = "support_ticket_appended"
    else:
        reply_txt = (
            f"✅ <b>Đã gửi yêu cầu hỗ trợ{f' #{_esc(ticket_code)}' if ticket_code else ''} tới Admin!</b>\n"
            "Đội ngũ DTHub đã nhận được tin nhắn và sẽ phản hồi trực tiếp ngay tại khung chat Telegram này. "
            "Bạn có thể tiếp tục nhắn thêm thông tin hoặc bấm nút bên dưới để quay về Menu chính:"
        )
        action_name = "support_ticket_created"

    send_customer_message(
        chat_id,
        reply_txt,
        reply_markup=_support_chat_keyboard(),
    )
    return {
        "action": action_name,
        "ticket_code": ticket_code,
        "ticket_id": ticket_id,
        "created_new": created_new,
        "state": STATE_SUPPORT_CHAT,
    }


# ==============================================================================
# 5B. PHASE 3.2 — AUTO DIGITAL SHOP 24/7, WALLET, PRE-ORDER & PARTNER API
# ==============================================================================


def _send_or_edit(chat_id: str, edit_msg_id: int | None, text: str, reply_markup: dict | None = None) -> tuple[bool, str]:
    if edit_msg_id is not None:
        return edit_customer_message(chat_id, edit_msg_id, text, reply_markup=reply_markup)
    return send_customer_message(chat_id, text, reply_markup=reply_markup)


def _render_wallet_balance_view(db, chat_id: str, user, lang: str, edit_msg_id: int | None = None) -> dict:
    from services.tg_shop_i18n import fmt_usdt, fmt_vnd, t
    from services.tg_shop_keyboards import build_balance_keyboard
    from services.tg_shop_wallet_service import get_exchange_rate_usdt

    rate = get_exchange_rate_usdt(db=db)
    bal = int(getattr(user, "balance_vnd", 0) or 0)
    tot_dep = int(getattr(user, "total_deposited_vnd", 0) or 0)
    ref_earn = int(getattr(user, "referral_earned_vnd", 0) or 0)
    is_partner = bool(getattr(user, "is_partner", False))
    disc_pct = float(getattr(user, "partner_discount_pct", 0.0) or 0.0)
    badge = t("partner_badge_yes", lang, discount_pct=f"{disc_pct:g}") if is_partner else t("partner_badge_no", lang)

    msg = t(
        "balance_body",
        lang,
        chat_id=_esc(chat_id),
        balance_vnd=fmt_vnd(bal),
        balance_usdt=fmt_usdt(bal, rate),
        total_deposited_vnd=fmt_vnd(tot_dep),
        referral_earned_vnd=fmt_vnd(ref_earn),
        partner_badge=badge,
        rate_vnd=fmt_vnd(rate),
    )
    _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=build_balance_keyboard(lang))
    return {"action": "wallet_balance_shown", "balance_vnd": bal, "state": STATE_IDLE}


def _render_deposit_channel_view(db, chat_id: str, user, lang: str, edit_msg_id: int | None = None) -> dict:
    from services.tg_shop_i18n import fmt_usdt, fmt_vnd, t
    from services.tg_shop_keyboards import build_deposit_channel_keyboard
    from services.tg_shop_wallet_service import get_exchange_rate_usdt

    rate = get_exchange_rate_usdt(db=db)
    bal = int(getattr(user, "balance_vnd", 0) or 0)
    msg = t(
        "deposit_choose_channel",
        lang,
        balance_vnd=fmt_vnd(bal),
        balance_usdt=fmt_usdt(bal, rate),
        rate_vnd=fmt_vnd(rate),
    )
    _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=build_deposit_channel_keyboard(lang))
    return {"action": "deposit_channels_shown", "state": STATE_IDLE}


def _render_wallet_history_view(db, chat_id: str, lang: str, page: int = 1, edit_msg_id: int | None = None) -> dict:
    from services.tg_shop_i18n import fmt_vnd, t
    from services.tg_shop_keyboards import build_history_keyboard
    from services.tg_shop_wallet_service import list_wallet_transactions

    res = list_wallet_transactions(chat_id, page=page, per_page=8, db=db)
    items = res["items"]
    if not items:
        msg = f"{t('history_title', lang)}\n\n{t('history_empty', lang)}"
    else:
        lines = [f"{t('history_title', lang)} ({res['page']}/{res['total_pages']})", "━━━━━━━━━━━━━━━━━━"]
        for it in items:
            amt = int(it.get("amount_vnd") or 0)
            sign = "+" if amt > 0 else ""
            ttype = str(it.get("tx_type") or "")
            tstat = str(it.get("status") or "").lower()
            s_ico = "✅" if tstat in ("completed", "paid", "approved", "success") else ("⏳" if tstat == "pending" else "❌")
            type_lbl = t(f"tx_type_{ttype}", lang)
            stat_lbl = t(f"tx_status_{tstat}", lang)
            lines.append(
                f"{s_ico} <code>{_esc(it.get('tx_code'))}</code> • <b>{_esc(type_lbl)}</b>\n"
                f"   <b>{sign}{fmt_vnd(amt)}</b> • {_esc(stat_lbl)} • <i>{_esc(it.get('created_at') or '')}</i>"
            )
        msg = "\n".join(lines)
    kb = build_history_keyboard(res["page"], res["total_pages"], lang=lang)
    _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=kb)
    return {"action": "wallet_history_shown", "count": len(items), "page": res["page"], "state": STATE_IDLE}


def _render_stock_categories_view(db, chat_id: str, user, lang: str, page: int = 1, edit_msg_id: int | None = None) -> dict:
    from services.tg_shop_i18n import fmt_usdt, fmt_vnd, t
    from services.tg_shop_keyboards import build_back_home_keyboard, build_categories_keyboard
    from services.tg_shop_stock_service import list_categories_with_counts, sync_premium_catalog_to_stock_vault
    from services.tg_shop_wallet_service import get_exchange_rate_usdt

    try:
        sync_res = sync_premium_catalog_to_stock_vault(db=db, force=False)
        db.commit()
        if sync_res.get("synced"):
            logger.info("[_render_stock_categories_view] auto-synced premium vault: %s", sync_res)
    except Exception as sync_exc:
        logger.warning("[_render_stock_categories_view] sync warning: %s", sync_exc)
        try:
            db.rollback()
        except Exception:
            pass
    cats = list_categories_with_counts(lang=lang, active_only=True, db=db)
    rate = get_exchange_rate_usdt(db=db)
    bal = int(getattr(user, "balance_vnd", 0) or 0)
    if not cats:
        _send_or_edit(chat_id, edit_msg_id, t("stock_cats_empty", lang), reply_markup=build_back_home_keyboard(lang))
        return {"action": "stock_cats_empty", "count": 0, "state": STATE_IDLE}

    kb, cur_p, tot_p = build_categories_keyboard(cats, page=page, lang=lang)
    msg = t(
        "stock_cats_title",
        lang,
        balance_vnd=fmt_vnd(bal),
        balance_usdt=fmt_usdt(bal, rate),
    )
    _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=kb)
    return {"action": "stock_cats_shown", "count": len(cats), "page": cur_p, "total_pages": tot_p, "state": STATE_IDLE}


def _render_stock_products_view(
    db,
    chat_id: str,
    user,
    lang: str,
    category_id: int,
    page: int = 1,
    edit_msg_id: int | None = None,
) -> dict:
    from services.tg_shop_i18n import fmt_vnd, t
    from services.tg_shop_keyboards import build_back_home_keyboard, build_products_keyboard
    from services.tg_shop_stock_service import list_products_in_category
    from services.tg_shop_wallet_service import get_exchange_rate_usdt

    cat = db.get(models.DigitalStockCategory, int(category_id))
    cat_name = cat.get_name(lang) if cat is not None else f"#{category_id}"
    rate = get_exchange_rate_usdt(db=db)
    disc_pct = float(getattr(user, "partner_discount_pct", 0.0) or 0.0) if bool(getattr(user, "is_partner", False)) else 0.0
    from services.tg_shop_stock_service import _stock_partner_rate
    disc_pct = _stock_partner_rate(db, user, disc_pct) if user is not None else 0
    prods = list_products_in_category(
        category_id=int(category_id),
        lang=lang,
        active_only=True,
        partner_discount_pct=disc_pct,
        exchange_rate_usdt=rate,
        db=db,
    )
    if not prods:
        msg = t("stock_prods_empty", lang, category_name=_esc(cat_name))
        _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=build_back_home_keyboard(lang, back_cb="shop:cats:1"))
        return {"action": "stock_prods_empty", "category_id": int(category_id), "count": 0, "state": STATE_IDLE}

    kb, cur_p, tot_p = build_products_keyboard(
        category_id=int(category_id),
        products=prods,
        page=page,
        lang=lang,
        exchange_rate_usdt=rate,
    )
    bal = int(getattr(user, "balance_vnd", 0) or 0)
    msg = t(
        "stock_prods_title",
        lang,
        category_name=_esc(cat_name),
        balance_vnd=fmt_vnd(bal),
    )
    _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=kb)
    return {
        "action": "stock_prods_shown",
        "category_id": int(category_id),
        "count": len(prods),
        "page": cur_p,
        "total_pages": tot_p,
        "state": STATE_IDLE,
    }


def _render_stock_product_detail_view(
    db,
    sess_row: models.TelegramCustomerSession,
    chat_id: str,
    user,
    lang: str,
    product_id: int,
    edit_msg_id: int | None = None,
    banner: str = "",
) -> dict:
    from services.tg_shop_i18n import fmt_usdt, fmt_vnd, t
    from services.tg_shop_keyboards import build_back_home_keyboard, build_product_detail_keyboard
    from services.tg_shop_stock_service import get_product_detail
    from services.tg_shop_wallet_service import get_exchange_rate_usdt

    rate = get_exchange_rate_usdt(db=db)
    is_partner = bool(getattr(user, "is_partner", False))
    disc_pct = float(getattr(user, "partner_discount_pct", 0.0) or 0.0) if is_partner else 0.0
    from services.tg_shop_stock_service import _stock_partner_rate
    disc_pct = _stock_partner_rate(db, user, disc_pct) if user is not None else 0
    is_partner = is_partner or disc_pct > 0
    detail = get_product_detail(
        product_id=int(product_id),
        lang=lang,
        partner_discount_pct=disc_pct,
        exchange_rate_usdt=rate,
        db=db,
    )
    if detail is None:
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        _send_or_edit(chat_id, edit_msg_id, t("session_expired", lang), reply_markup=build_back_home_keyboard(lang, back_cb="shop:cats:1"))
        return {"action": "stock_prod_not_found", "product_id": int(product_id), "state": STATE_IDLE}

    draft = sess_row.get_draft()
    coupon_code = str(draft.get("stock_coupon_code") or "").strip().upper()
    coupon_val = int(draft.get("stock_coupon_amount") or 0)
    coupon_line = (
        t("stock_coupon_line", lang, coupon_code=_esc(coupon_code), coupon_discount_vnd=fmt_vnd(coupon_val))
        if coupon_code
        else ""
    )
    partner_line = (
        t("stock_partner_line", lang, discount_pct=f"{disc_pct:g}", final_price_vnd=fmt_vnd(detail["partner_price_vnd"]))
        if (is_partner and disc_pct > 0)
        else ""
    )
    stock_cnt = int(detail.get("stock") or 0)
    is_unlim = bool(detail.get("unlimited_stock"))
    bal = int(getattr(user, "balance_vnd", 0) or 0)
    can_buy = (stock_cnt > 0) or is_unlim
    action_prompt = (
        "Sau khi thanh toán, vui lòng nhắn riêng cho Admin qua Telegram <b>@dth260106</b> kèm mã đơn để nhận hàng!"
        if is_unlim
        else (t("stock_action_in_stock", lang) if can_buy else t("stock_action_out_of_stock", lang))
    )
    stock_display = (
        f"∞ ({stock_cnt} giao ngay)" if (is_unlim and stock_cnt > 0) else ("∞ Không giới hạn" if is_unlim else stock_cnt)
    )
    body = t(
        "stock_detail_body",
        lang,
        product_name=_esc(detail["name"]),
        category_name=_esc(detail.get("category_name") or ""),
        price_vnd=fmt_vnd(detail["price_vnd"]),
        price_usdt=fmt_usdt(detail["price_vnd"], rate),
        partner_line=partner_line,
        coupon_line=coupon_line,
        stock_status_icon="🟢" if can_buy else "🔴",
        stock_count=stock_display,
        warranty_desc=_esc(detail.get("warranty_desc") or "DTHub"),
        balance_vnd=fmt_vnd(bal),
        action_prompt=action_prompt,
    )
    full_msg = f"{banner}\n\n{body}" if banner else body
    kb = build_product_detail_keyboard(
        product_id=int(detail["id"]),
        category_id=int(detail["category_id"]),
        stock=stock_cnt,
        lang=lang,
        has_coupon=bool(coupon_code),
        unlimited_stock=is_unlim,
    )
    _send_or_edit(chat_id, edit_msg_id, full_msg, reply_markup=kb)
    return {
        "action": "stock_prod_detail_shown",
        "product_id": int(detail["id"]),
        "stock": stock_cnt,
        "state": sess_row.state,
    }


def _execute_stock_buy_flow(
    db,
    sess_row: models.TelegramCustomerSession,
    chat_id: str,
    user,
    lang: str,
    product_id: int,
    quantity: int,
    edit_msg_id: int | None = None,
    confirmed_nonce: str = "",
) -> dict:
    from services.tg_shop_i18n import fmt_vnd, t
    from services.tg_shop_keyboards import (
        build_back_home_keyboard,
        build_insufficient_balance_keyboard,
        build_preorder_qty_keyboard,
    )
    from services.tg_shop_stock_service import deliver_items_to_customer, purchase_digital_stock, quote_digital_stock

    draft = sess_row.get_draft()
    coupon_code = str(draft.get("stock_coupon_code") or "").strip().upper()
    pending = draft.get("stock_confirmation") if isinstance(draft.get("stock_confirmation"), dict) else {}
    if not confirmed_nonce:
        quote = quote_digital_stock(db, chat_id, product_id, quantity, coupon_code)
        if not quote.get("ok"):
            _send_or_edit(chat_id, edit_msg_id, _esc(quote.get("error") or "Không thể tạo báo giá."), reply_markup=build_back_home_keyboard(lang))
            return {"action": "stock_quote_failed", "state": sess_row.state}
        nonce = secrets.token_hex(12)
        draft["stock_confirmation"] = {"nonce": nonce, "pid": int(product_id), "qty": int(quantity), "total": int(quote["total"]), "coupon": coupon_code, "expires": int(now_gmt7().timestamp()) + 600}
        _update_customer_session(db, sess_row, STATE_AWAITING_STOCK_CONFIRM, draft=draft)
        _send_or_edit(chat_id, edit_msg_id, f"<b>XÁC NHẬN MUA HÀNG</b>\n• Sản phẩm: {_esc(quote['product_name'])}\n• Số lượng: {quantity}\n• Trừ ví: <b>{_esc(fmt_vnd(quote['total']))}</b>\nChưa trừ tiền.",
            reply_markup={"inline_keyboard": [[{"text": "✅ Xác nhận trừ ví", "callback_data": f"shop:buycf:{nonce}"}], [{"text": "Quay lại", "callback_data": f"shop:prod:{product_id}"}], [{"text": "Trang chủ", "callback_data": "shop:home"}]]})
        return {"action": "stock_awaiting_confirm", "state": STATE_AWAITING_STOCK_CONFIRM}
    if (sess_row.state != STATE_AWAITING_STOCK_CONFIRM or not hmac.compare_digest(str(pending.get("nonce") or ""), str(confirmed_nonce))
        or int(pending.get("expires", 0)) <= int(now_gmt7().timestamp())):
        _send_or_edit(chat_id, edit_msg_id, "Xác nhận đã hết hạn hoặc đã được xử lý. Kiểm tra Đơn của tôi trước khi mua lại.", reply_markup=build_back_home_keyboard(lang))
        return {"action": "stock_confirm_expired", "state": sess_row.state}
    product_id = int(pending["pid"])
    quantity = int(pending["qty"])
    coupon_code = str(pending["coupon"])
    db.commit()
    res = purchase_digital_stock(
        chat_id=chat_id,
        product_id=int(product_id),
        quantity=int(quantity),
        coupon_code=coupon_code,
        apply_partner_discount=True,
        source="telegram_bot",
        db=None,
        request_nonce=confirmed_nonce,
        expected_total=int(pending["total"]),
    )
    db.expire_all()

    if not res.get("ok"):
        err_code = str(res.get("error_code") or "")
        next_draft = dict(draft)
        if err_code == "invalid_coupon":
            next_draft.pop("stock_coupon_code", None)
            next_draft.pop("stock_coupon_amount", None)
        _update_customer_session(db, sess_row, STATE_IDLE, draft=next_draft)
        if err_code == "insufficient_balance":
            msg = t(
                "err_insufficient_balance",
                lang,
                needed_vnd=fmt_vnd(res.get("needed_vnd") or 0),
                balance_vnd=fmt_vnd(res.get("balance_vnd") or 0),
                shortfall_vnd=fmt_vnd(res.get("shortfall_vnd") or 0),
            )
            _send_or_edit(
                chat_id,
                edit_msg_id,
                msg,
                reply_markup=build_insufficient_balance_keyboard(lang, back_cb=f"shop:prod:{product_id}"),
            )
            return {"action": "stock_buy_insufficient", **res, "state": STATE_IDLE}
        if err_code == "out_of_stock":
            msg = t("err_out_of_stock_race", lang, stock_count=int(res.get("available_stock") or 0))
            _send_or_edit(
                chat_id,
                edit_msg_id,
                msg,
                reply_markup=build_preorder_qty_keyboard(int(product_id), int(res.get("category_id") or 1), lang=lang),
            )
            return {"action": "stock_buy_out_of_stock", **res, "state": STATE_IDLE}
        _send_or_edit(
            chat_id,
            edit_msg_id,
            t("err_purchase_failed", lang, error=_esc(res.get("error") or "Error")),
            reply_markup=build_back_home_keyboard(lang, back_cb=f"shop:prod:{product_id}"),
        )
        return {"action": "stock_buy_failed", **res, "state": STATE_IDLE}

    # Purchase succeeded! Clear draft coupon & deliver items (+ .txt doc if qty >= 10)
    _update_customer_session(db, sess_row, STATE_IDLE, draft={})
    delivery = deliver_items_to_customer(
        chat_id=chat_id,
        order_code=res["order_code"],
        product_name=res["product_name"],
        items=res["items"],
        total_paid_vnd=res["total_paid_vnd"],
        balance_after_vnd=res["balance_after_vnd"],
        warranty_desc=res.get("warranty_desc") or "",
        lang=lang,
        exchange_rate_usdt=float(res.get("exchange_rate_usdt") or 25500.0),
        coupon_code=res.get("coupon_code") or "",
        coupon_discount_vnd=int(res.get("coupon_discount_vnd") or 0),
        is_preorder=False,
        manual_admin_dm=bool(res.get("manual_admin_dm") or res.get("unlimited_backorder")),
        quantity=int(res.get("quantity") or quantity),
    )
    return {
        "action": "stock_purchased",
        "order_code": res["order_code"],
        "quantity": res["quantity"],
        "total_paid_vnd": res["total_paid_vnd"],
        "balance_after_vnd": res["balance_after_vnd"],
        "document_sent": bool(delivery.get("document_sent")),
        "state": STATE_IDLE,
    }


def _render_preorders_view(db, chat_id: str, lang: str, edit_msg_id: int | None = None, banner: str = "") -> dict:
    from services.tg_shop_i18n import fmt_vnd, t
    from services.tg_shop_keyboards import build_preorders_keyboard
    from services.tg_shop_stock_service import list_user_preorders

    rows = list_user_preorders(chat_id, lang=lang, limit=15, db=db)
    if not rows:
        body = f"{t('preorders_list_title', lang)}\n\n{t('preorders_empty', lang)}"
    else:
        lines = [t("preorders_list_title", lang), "━━━━━━━━━━━━━━━━━━"]
        for po in rows:
            st = str(po.get("status") or "")
            st_icon = "⏳" if st == "preorder_pending" else ("✅" if st == "fulfilled" else "❌")
            lines.append(
                f"{st_icon} <code>{_esc(po.get('preorder_code'))}</code> | <b>{_esc(po.get('product_name'))}</b> ×{int(po.get('quantity') or 1)}\n"
                f"   • <b>{fmt_vnd(po.get('total_paid_vnd') or 0)}</b> • {_esc(st)} • {_esc(po.get('created_at') or '')}"
            )
        body = "\n".join(lines)
    msg = f"{banner}\n\n{body}" if banner else body
    _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=build_preorders_keyboard(rows, lang=lang))
    return {"action": "preorders_shown", "count": len(rows), "state": STATE_IDLE}


def _render_referral_view(db, chat_id: str, user, lang: str, edit_msg_id: int | None = None) -> dict:
    from services.tg_shop_i18n import fmt_vnd, t
    from services.tg_shop_keyboards import build_back_home_keyboard
    from services.tg_shop_wallet_service import count_referred_users, get_referral_percent

    bot_username = get_customer_bot_username(db=db)
    ref_link = f"https://t.me/{bot_username}?start=ref_{chat_id}"
    ref_pct = get_referral_percent(db=db)
    ref_cnt = count_referred_users(chat_id, db=db)
    ref_earned = int(getattr(user, "referral_earned_vnd", 0) or 0)
    msg = t(
        "referral_body",
        lang,
        ref_pct=f"{ref_pct:g}",
        ref_link=_esc(ref_link),
        referred_count=ref_cnt,
        referral_earned_vnd=fmt_vnd(ref_earned),
    )
    _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=build_back_home_keyboard(lang))
    return {"action": "referral_shown", "ref_link": ref_link, "referred_count": ref_cnt, "state": STATE_IDLE}


def _render_partner_view(db, chat_id: str, user, lang: str, edit_msg_id: int | None = None) -> dict:
    from services.tg_shop_i18n import get_public_shop_url, t
    from services.tg_shop_keyboards import build_partner_keyboard

    is_partner = bool(getattr(user, "is_partner", False))
    disc_pct = float(getattr(user, "partner_discount_pct", 0.0) or 0.0)
    badge = t("partner_badge_yes", lang, discount_pct=f"{disc_pct:g}") if is_partner else t("partner_badge_no", lang)
    has_key = bool(getattr(user, "api_key_hash", None))
    prefix = str(getattr(user, "api_key_prefix", "") or "")
    key_status = f"{prefix}••••••••" if has_key and prefix else (t("partner_no_key", lang) if not has_key else "••••••••")

    msg = t(
        "partner_body",
        lang,
        partner_badge=badge,
        discount_pct=f"{disc_pct:g}",
        key_status=_esc(key_status),
        base_url=_esc(get_public_shop_url()),
    )
    if lang == "vi":
        try:
            from services.partner_tiers import get_partner_profile
            profile = get_partner_profile(db, chat_id=chat_id)
            rates = profile["discounts"]
            msg += (f"\n\nHạng: <b>{_esc(profile['tier_name'])}</b>"
                    f"\nLocket -{rates['locket']}% | Premium -{rates['premium']}% | MXH -{rates['mxh']}%"
                    "\nGiá sỉ được xác nhận khi chọn gói và có giá vốn hợp lệ.")
        except Exception:
            pass
    _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=build_partner_keyboard(has_key, lang=lang))
    return {"action": "partner_shown", "has_api_key": has_key, "state": STATE_IDLE}


def _render_help_view(chat_id: str, lang: str, edit_msg_id: int | None = None) -> dict:
    from services.tg_shop_i18n import SUPPORT_TELEGRAM, SUPPORT_ZALO, get_public_shop_url, t
    from services.tg_shop_keyboards import build_help_keyboard

    msg = t(
        "help_body",
        lang,
        shop_url=_esc(get_public_shop_url() + "/"),
        support_tg=_esc(SUPPORT_TELEGRAM),
        support_zalo=_esc(SUPPORT_ZALO),
    )
    _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=build_help_keyboard(lang))
    return {"action": "help_shown", "state": STATE_IDLE}


def _send_vietqr_deposit_card(db, chat_id: str, lang: str, amount_vnd: int) -> dict:
    from services.tg_shop_i18n import fmt_usdt, fmt_vnd, t
    from services.tg_shop_keyboards import build_back_home_keyboard
    from services.tg_shop_wallet_service import create_vietqr_deposit_request

    send_customer_chat_action(chat_id, "upload_photo")
    dep = create_vietqr_deposit_request(chat_id, amount_vnd, db=db)
    if not dep.get("ok"):
        send_customer_message(
            chat_id,
            t("err_min_deposit_vnd", lang),
            reply_markup=build_back_home_keyboard(lang, back_cb="wallet:vqr"),
        )
        return {"action": "vietqr_deposit_invalid", "error": dep.get("error"), "state": STATE_IDLE}

    caption = t(
        "deposit_vietqr_caption",
        lang,
        tx_code=_esc(dep["tx_code"]),
        amount_vnd=fmt_vnd(dep["amount_vnd"]),
        amount_usdt=fmt_usdt(dep["amount_vnd"], dep["exchange_rate_usdt"]),
        bank_name=_esc(dep["bank_name"]),
        account_number=_esc(dep["account_number"]),
        account_name=_esc(dep["account_name"]),
    )
    kb = build_back_home_keyboard(lang, back_cb="wallet:bal")
    photo_ok, _ = send_customer_photo(chat_id, dep["qr_url"], caption=caption, reply_markup=kb)
    if not photo_ok:
        send_customer_message(chat_id, caption, reply_markup=kb)
    return {
        "action": "vietqr_deposit_created",
        "tx_code": dep["tx_code"],
        "amount_vnd": dep["amount_vnd"],
        "photo_sent": bool(photo_ok),
        "state": STATE_IDLE,
    }


def _handle_service_wallet_pay_order(
    db,
    chat_id: str,
    order_id: str,
    lang: str = "vi",
    edit_msg_id: int | None = None,
) -> dict:
    """1-tap pay an existing PENDING LQ/Locket/MXH/Bundle/Premium order from Telegram Wallet + fulfill immediately."""
    from services.tg_shop_i18n import fmt_vnd, t
    from services.tg_shop_keyboards import build_back_home_keyboard, build_insufficient_balance_keyboard
    from services.tg_shop_wallet_service import (
        atomic_debit_wallet,
        award_tg_referral_bonus,
        get_exchange_rate_usdt,
        notify_referral_bonus_safe,
    )

    oid = str(order_id or "").strip().upper()
    order = db.get(models.Order, oid)
    if order is None:
        _send_or_edit(chat_id, edit_msg_id, f"❌ Không tìm thấy đơn hàng <code>#{_esc(oid)}</code>.", reply_markup=build_back_home_keyboard(lang))
        return {"action": "svc_wpay_not_found", "order_id": oid, "state": STATE_IDLE}

    from services.telegram_order_access import customer_owns_order
    if not customer_owns_order(db, order, chat_id):
        _send_or_edit(chat_id, edit_msg_id, f"❌ Không tìm thấy đơn hàng <code>#{_esc(oid)}</code>.", reply_markup=build_back_home_keyboard(lang))
        return {"action": "svc_wpay_not_found", "order_id": oid, "state": STATE_IDLE}

    if str(order.status or "").upper() != "PENDING":
        _send_or_edit(
            chat_id,
            edit_msg_id,
            f"ℹ️ Đơn <code>#{_esc(oid)}</code> hiện đang ở trạng thái <b>{_esc(order.status)}</b>.",
            reply_markup=build_back_home_keyboard(lang),
        )
        return {"action": "svc_wpay_not_pending", "order_id": oid, "status": order.status, "state": STATE_IDLE}

    expires = _to_vn_aware_dt(order.expires_at or (order.created_at + timedelta(minutes=15) if order.created_at else None))
    if expires is not None and expires <= now_gmt7():
        _send_or_edit(chat_id, edit_msg_id, "Đơn đã hết hạn thanh toán; vui lòng tạo đơn mới.", reply_markup=build_back_home_keyboard(lang))
        return {"action": "svc_wpay_expired", "state": STATE_IDLE}
    amt = max(0, int(order.amount or 0))
    pkg_name_disp = str(order.package_name or order.service_type or "DTHub")[:140]
    target_disp = str(order.target or order.uid or order.username or order.link or order.code or "N/A")[:220]
    tx_code = f"SVC_{oid}"[:64]
    rate = get_exchange_rate_usdt(db=db)
    now_dt = now_gmt7()

    try:
        # Atomic status flip PENDING -> PAID first (or within same tx as debit)
        ord_upd = (
            db.query(models.Order)
            .filter(models.Order.order_id == oid, models.Order.status == "PENDING")
            .filter((models.Order.expires_at.is_(None)) | (models.Order.expires_at > now_dt))
            .update(
                {
                    "status": "PAID",
                    "paid_at": now_dt,
                    "bank_trans_id": f"WALLET:{tx_code}",
                    "updated_at": now_dt,
                },
                synchronize_session=False,
            )
        )
        if int(ord_upd or 0) != 1:
            db.rollback()
            return {"action": "svc_wpay_race", "order_id": oid, "state": STATE_IDLE}

        deb_ok, bal_after, deb_reason = atomic_debit_wallet(
            db=db,
            chat_id=chat_id,
            amount_vnd=amt,
            tx_type="purchase",
            tx_code=tx_code,
            note=f"Thanh toán ví dịch vụ #{oid} ({pkg_name_disp})",
            amount_usdt=round(amt / rate, 4) if rate > 0 else 0.0,
            auto_commit=False,
        )
        if not deb_ok:
            db.rollback()
            msg = t(
                "err_insufficient_balance",
                lang,
                needed_vnd=fmt_vnd(amt),
                balance_vnd=fmt_vnd(bal_after),
                shortfall_vnd=fmt_vnd(max(0, amt - bal_after)),
            )
            send_customer_message(chat_id, msg, reply_markup=build_insufficient_balance_keyboard(lang))
            return {"action": "svc_wpay_insufficient", "order_id": oid, "balance_vnd": bal_after, "state": STATE_IDLE}

        bonus_info = award_tg_referral_bonus(db=db, buyer_chat_id=chat_id, purchase_amount_vnd=amt, order_code=oid)
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error("[_handle_service_wallet_pay_order error] oid=%s: %s", oid, exc)
        send_customer_message(chat_id, f"❌ Lỗi thanh toán bằng ví: {_esc(exc)}", reply_markup=build_back_home_keyboard(lang))
        return {"action": "svc_wpay_error", "order_id": oid, "error": str(exc), "state": STATE_IDLE}

    notify_referral_bonus_safe(bonus_info)

    dispatch_status = "Đang khởi chạy tự động"
    try:
        from services.fulfillment import fulfill_single_order

        fres = fulfill_single_order(oid, force=False, resolve_uid_remote=True, notify_fail=True) or {}
        if fres.get("ok"):
            dispatch_status = "Đã kích hoạt tự động"
    except Exception as f_exc:
        logger.warning("[svc_wpay fulfill warning] oid=%s: %s", oid, f_exc)

    receipt = t(
        "service_wallet_paid_body",
        lang,
        order_id=_esc(oid),
        package_name=_esc(pkg_name_disp),
        target=_esc(target_disp),
        amount_vnd=fmt_vnd(amt),
        balance_after_vnd=fmt_vnd(bal_after),
        dispatch_status=_esc(dispatch_status),
    )
    send_customer_message(chat_id, receipt, reply_markup=_main_menu_keyboard(lang))
    return {
        "action": "service_wallet_paid",
        "order_id": oid,
        "amount_vnd": amt,
        "balance_after_vnd": bal_after,
        "state": STATE_IDLE,
    }


def _execute_preorder_confirmation(db, sess_row, chat_id, lang, product_id=0, quantity=1, edit_msg_id=None, confirmed_nonce=""):
    from services.tg_shop_i18n import fmt_vnd, t
    from services.tg_shop_keyboards import build_back_home_keyboard, build_insufficient_balance_keyboard
    from services.tg_shop_stock_service import quote_digital_stock, create_digital_preorder
    draft = sess_row.get_draft()
    pending = draft.get("preorder_confirmation") if isinstance(draft.get("preorder_confirmation"), dict) else {}
    if not confirmed_nonce:
        if not 1 <= int(quantity) <= 100:
            return {"action": "preorder_qty_invalid", "state": sess_row.state}
        quote = quote_digital_stock(db, chat_id, product_id, quantity)
        if not quote.get("ok"):
            _send_or_edit(chat_id, edit_msg_id, _esc(quote.get("error") or "Không thể báo giá."), reply_markup=build_back_home_keyboard(lang))
            return {"action": "preorder_quote_failed", "state": sess_row.state}
        nonce = secrets.token_hex(12)
        draft["preorder_confirmation"] = {"nonce": nonce, "pid": int(product_id), "qty": int(quantity), "total": int(quote["total"]), "expires": int(now_gmt7().timestamp()) + 600}
        _update_customer_session(db, sess_row, STATE_AWAITING_PREORDER_CONFIRM, draft=draft)
        _send_or_edit(chat_id, edit_msg_id,
            f"<b>XÁC NHẬN ĐẶT TRƯỚC</b>\n• Sản phẩm: {_esc(quote['product_name'])}\n• Số lượng: {quantity}\n• Tạm giữ ví: <b>{_esc(fmt_vnd(quote['total']))}</b>\nChưa trừ tiền.",
            reply_markup={"inline_keyboard": [[{"text": "✅ Xác nhận giữ tiền", "callback_data": f"shop:precf:{nonce}"}], [{"text": "Trang chủ", "callback_data": "shop:home"}]]})
        return {"action": "preorder_awaiting_confirm", "state": STATE_AWAITING_PREORDER_CONFIRM}
    if (sess_row.state != STATE_AWAITING_PREORDER_CONFIRM or not hmac.compare_digest(str(pending.get("nonce") or ""), str(confirmed_nonce))
            or int(pending.get("expires", 0)) <= int(now_gmt7().timestamp())):
        _send_or_edit(chat_id, edit_msg_id, "Xác nhận đã hết hạn hoặc đã xử lý. Kiểm tra lịch sử đặt trước.", reply_markup=build_back_home_keyboard(lang, back_cb="shop:pre:1"))
        return {"action": "preorder_confirmation_expired", "state": sess_row.state}
    pid, qty = int(pending["pid"]), int(pending["qty"])
    db.commit()
    res = create_digital_preorder(chat_id, pid, quantity=qty, request_nonce=confirmed_nonce, expected_total=int(pending["total"]))
    db.expire_all()
    _update_customer_session(db, sess_row, STATE_IDLE, draft={})
    if not res.get("ok"):
        if res.get("error_code") == "insufficient_balance":
            msg = t("err_insufficient_balance", lang, needed_vnd=fmt_vnd(res.get("needed_vnd") or 0), balance_vnd=fmt_vnd(res.get("balance_vnd") or 0), shortfall_vnd=fmt_vnd(res.get("shortfall_vnd") or 0))
            kb = build_insufficient_balance_keyboard(lang, back_cb=f"shop:prod:{pid}")
        else:
            msg = _esc(res.get("error") or "Không thể đặt trước.")
            kb = build_back_home_keyboard(lang, back_cb=f"shop:prod:{pid}")
        _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=kb)
        return {"action": "preorder_failed", **res, "state": STATE_IDLE}
    msg = t("preorder_created_body", lang, preorder_code=_esc(res["preorder_code"]), product_name=_esc(res["product_name"]), quantity=res["quantity"], total_paid_vnd=fmt_vnd(res["total_paid_vnd"]), balance_after_vnd=fmt_vnd(res["balance_after_vnd"]))
    _send_or_edit(chat_id, edit_msg_id, msg, reply_markup=build_back_home_keyboard(lang, back_cb="shop:pre:1"))
    return {"action": "preorder_created", **res, "state": STATE_IDLE}


def _handle_shop_or_wallet_callback(
    db,
    sess_row: models.TelegramCustomerSession,
    chat_id: str,
    cb_data: str,
    wallet_user,
    lang: str,
    cb_msg_id: int | None = None,
) -> dict | None:
    """Handle all `shop:*`, `wallet:*`, and `svc:wpay:*` callbacks (returns None if unmatched)."""
    from services.tg_shop_i18n import SUPPORT_TELEGRAM, fmt_vnd, normalize_lang, t
    from services.tg_shop_keyboards import (
        build_back_home_keyboard,
        build_cancel_shop_keyboard,
        build_insufficient_balance_keyboard,
        build_language_picker_keyboard,
        build_preorder_qty_keyboard,
        build_reply_keyboard,
        build_vietqr_amount_keyboard,
    )
    from services.tg_shop_stock_service import cancel_digital_preorder, create_digital_preorder, get_product_detail
    from services.tg_shop_wallet_service import (
        generate_partner_api_key,
        get_binance_pay_id,
        get_exchange_rate_usdt,
        set_user_lang,
    )

    if cb_data == "shop:home":
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        msg = _build_shop_welcome_text(db, wallet_user, lang)
        _send_or_edit(chat_id, cb_msg_id, msg, reply_markup=_main_menu_keyboard(lang))
        return {"action": "shop_home", "state": STATE_IDLE}

    if cb_data == "shop:lang":
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        _send_or_edit(
            chat_id,
            cb_msg_id,
            t("language_picker_title", lang),
            reply_markup=build_language_picker_keyboard(lang, include_back=True),
        )
        return {"action": "lang_picker_shown", "state": STATE_IDLE}

    if cb_data.startswith("shop:setlang:"):
        chosen_lang = normalize_lang(cb_data.split(":", 2)[2])
        set_user_lang(chat_id, chosen_lang, db=db)
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        send_customer_message(
            chat_id,
            t("language_updated", chosen_lang),
            reply_markup=build_reply_keyboard(chosen_lang),
        )
        msg = _build_shop_welcome_text(db, wallet_user, chosen_lang)
        send_customer_message(chat_id, msg, reply_markup=_main_menu_keyboard(chosen_lang))
        return {"action": "lang_updated", "lang": chosen_lang, "state": STATE_IDLE}

    if cb_data.startswith("shop:cats:"):
        pg = safe_int(cb_data.split(":", 2)[2], default=1, min_v=1, max_v=99)
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        return _render_stock_categories_view(db, chat_id, wallet_user, lang, page=pg, edit_msg_id=cb_msg_id)

    if cb_data.startswith("shop:cat:"):
        parts = cb_data.split(":")
        cid = safe_int(parts[2] if len(parts) >= 3 else 0, default=0, min_v=0)
        pg = safe_int(parts[3] if len(parts) >= 4 else 1, default=1, min_v=1, max_v=99)
        _update_customer_session(db, sess_row, STATE_IDLE, draft=sess_row.get_draft())
        return _render_stock_products_view(db, chat_id, wallet_user, lang, category_id=cid, page=pg, edit_msg_id=cb_msg_id)

    if cb_data.startswith("shop:prod:"):
        pid = safe_int(cb_data.split(":", 2)[2], default=0, min_v=0)
        _update_customer_session(db, sess_row, STATE_IDLE, draft=sess_row.get_draft())
        return _render_stock_product_detail_view(db, sess_row, chat_id, wallet_user, lang, product_id=pid, edit_msg_id=cb_msg_id)

    if cb_data.startswith("shop:buycf:"):
        return _execute_stock_buy_flow(db, sess_row, chat_id, wallet_user, lang, product_id=0, quantity=1, edit_msg_id=cb_msg_id, confirmed_nonce=cb_data.split(":", 2)[2])

    if cb_data.startswith("shop:buy:"):
        parts = cb_data.split(":")
        pid = safe_int(parts[2] if len(parts) >= 3 else 0, default=0, min_v=0)
        qty = safe_int(parts[3] if len(parts) >= 4 else 1, default=1, min_v=1, max_v=500)
        return _execute_stock_buy_flow(db, sess_row, chat_id, wallet_user, lang, product_id=pid, quantity=qty, edit_msg_id=cb_msg_id)

    if cb_data.startswith("shop:cqty:"):
        pid = safe_int(cb_data.split(":", 2)[2], default=0, min_v=0)
        detail = get_product_detail(pid, lang=lang, db=db)
        if detail is None or (int(detail.get("stock") or 0) <= 0 and not bool(detail.get("unlimited_stock"))):
            return _render_stock_product_detail_view(db, sess_row, chat_id, wallet_user, lang, product_id=pid, edit_msg_id=cb_msg_id)
        draft = sess_row.get_draft()
        draft["stock_product_id"] = pid
        _update_customer_session(db, sess_row, STATE_AWAITING_STOCK_QTY, draft=draft)
        msg = t(
            "prompt_custom_qty",
            lang,
            product_name=_esc(detail["name"]),
            stock_count=int(detail["stock"]),
            max_qty=min(500, int(detail["stock"])),
        )
        _send_or_edit(chat_id, cb_msg_id, msg, reply_markup=build_cancel_shop_keyboard(lang, back_cb=f"shop:prod:{pid}"))
        return {"action": "prompt_stock_qty", "product_id": pid, "state": STATE_AWAITING_STOCK_QTY}

    if cb_data.startswith("shop:cpn:"):
        pid = safe_int(cb_data.split(":", 2)[2], default=0, min_v=0)
        draft = sess_row.get_draft()
        draft["stock_product_id"] = pid
        _update_customer_session(db, sess_row, STATE_AWAITING_STOCK_COUPON, draft=draft)
        _send_or_edit(
            chat_id,
            cb_msg_id,
            t("prompt_coupon_code", lang),
            reply_markup=build_cancel_shop_keyboard(lang, back_cb=f"shop:prod:{pid}"),
        )
        return {"action": "prompt_stock_coupon", "product_id": pid, "state": STATE_AWAITING_STOCK_COUPON}

    if cb_data.startswith("shop:clrcpn:"):
        pid = safe_int(cb_data.split(":", 2)[2], default=0, min_v=0)
        draft = sess_row.get_draft()
        draft.pop("stock_coupon_code", None)
        draft.pop("stock_coupon_amount", None)
        _update_customer_session(db, sess_row, STATE_IDLE, draft=draft)
        return _render_stock_product_detail_view(
            db, sess_row, chat_id, wallet_user, lang, product_id=pid, edit_msg_id=cb_msg_id, banner=t("coupon_removed", lang)
        )

    if cb_data.startswith("shop:preask:"):
        pid = safe_int(cb_data.split(":", 2)[2], default=0, min_v=0)
        detail = get_product_detail(pid, lang=lang, db=db)
        if detail is None:
            _send_or_edit(chat_id, cb_msg_id, t("session_expired", lang), reply_markup=build_back_home_keyboard(lang))
            return {"action": "preorder_prod_missing", "state": STATE_IDLE}
        draft = sess_row.get_draft()
        draft["preorder_product_id"] = pid
        _update_customer_session(db, sess_row, STATE_AWAITING_PREORDER_QTY, draft=draft)
        bal = int(getattr(wallet_user, "balance_vnd", 0) or 0)
        msg = t(
            "prompt_preorder_qty",
            lang,
            product_name=_esc(detail["name"]),
            price_vnd=fmt_vnd(detail["price_vnd"]),
            balance_vnd=fmt_vnd(bal),
        )
        _send_or_edit(
            chat_id,
            cb_msg_id,
            msg,
            reply_markup=build_preorder_qty_keyboard(pid, int(detail["category_id"]), lang=lang),
        )
        return {"action": "prompt_preorder_qty", "product_id": pid, "state": STATE_AWAITING_PREORDER_QTY}

    if cb_data.startswith("shop:precf:"):
        return _execute_preorder_confirmation(db, sess_row, chat_id, lang, edit_msg_id=cb_msg_id, confirmed_nonce=cb_data.split(":", 2)[2])

    if cb_data.startswith("shop:premk:"):
        parts = cb_data.split(":")
        pid = safe_int(parts[2] if len(parts) >= 3 else 0, default=0, min_v=0)
        qty = safe_int(parts[3] if len(parts) >= 4 else 1, default=1, min_v=1, max_v=100)
        return _execute_preorder_confirmation(db, sess_row, chat_id, lang, product_id=pid, quantity=qty, edit_msg_id=cb_msg_id)

    if cb_data.startswith("shop:pre:"):
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        return _render_preorders_view(db, chat_id, lang, edit_msg_id=cb_msg_id)

    if cb_data.startswith("shop:precan:"):
        pcode = cb_data.split(":", 2)[2].strip().upper()
        try:
            db.commit()
        except Exception:
            db.rollback()
        res = cancel_digital_preorder(chat_id, pcode, allow_admin=False, db=None)
        db.expire_all()
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        if res.get("ok"):
            banner = t(
                "preorder_cancelled_msg",
                lang,
                preorder_code=_esc(pcode),
                refund_vnd=fmt_vnd(res["refund_vnd"]),
                balance_after_vnd=fmt_vnd(res["balance_after_vnd"]),
            )
            return _render_preorders_view(db, chat_id, lang, edit_msg_id=cb_msg_id, banner=banner)
        banner = t("preorder_cancel_failed", lang, error=_esc(res.get("error") or ""))
        return _render_preorders_view(db, chat_id, lang, edit_msg_id=cb_msg_id, banner=banner)

    if cb_data == "shop:ref":
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        return _render_referral_view(db, chat_id, wallet_user, lang, edit_msg_id=cb_msg_id)

    if cb_data == "shop:partner":
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        return _render_partner_view(db, chat_id, wallet_user, lang, edit_msg_id=cb_msg_id)

    if cb_data == "shop:genkey":
        raw_key, _prefix = generate_partner_api_key(chat_id, db=db)
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        msg = t("partner_key_created", lang, raw_api_key=_esc(raw_key))
        send_customer_message(chat_id, msg, reply_markup=build_back_home_keyboard(lang, back_cb="shop:partner"))
        return {"action": "partner_key_generated", "api_key_prefix": _prefix, "state": STATE_IDLE}

    if cb_data == "shop:help":
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        return _render_help_view(chat_id, lang, edit_msg_id=cb_msg_id)

    if cb_data == "wallet:bal":
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        return _render_wallet_balance_view(db, chat_id, wallet_user, lang, edit_msg_id=cb_msg_id)

    if cb_data == "wallet:dep":
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        return _render_deposit_channel_view(db, chat_id, wallet_user, lang, edit_msg_id=cb_msg_id)

    if cb_data == "wallet:vqr":
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        _send_or_edit(chat_id, cb_msg_id, t("deposit_vietqr_choose_amt", lang), reply_markup=build_vietqr_amount_keyboard(lang))
        return {"action": "deposit_vietqr_presets_shown", "state": STATE_IDLE}

    if cb_data.startswith("wallet:vqramt:"):
        amt = safe_int(cb_data.split(":", 2)[2], default=0, min_v=0)
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        return _send_vietqr_deposit_card(db, chat_id, lang, amt)

    if cb_data == "wallet:vqrcustom":
        _update_customer_session(db, sess_row, STATE_AWAITING_DEPOSIT_VND, draft={})
        _send_or_edit(
            chat_id,
            cb_msg_id,
            t("prompt_custom_deposit_vnd", lang),
            reply_markup=build_cancel_shop_keyboard(lang, back_cb="wallet:vqr"),
        )
        return {"action": "prompt_custom_deposit_vnd", "state": STATE_AWAITING_DEPOSIT_VND}

    if cb_data == "wallet:usdt":
        pay_id = get_binance_pay_id(db=db)
        if not pay_id:
            _update_customer_session(db, sess_row, STATE_IDLE, draft={})
            _send_or_edit(
                chat_id,
                cb_msg_id,
                t("deposit_usdt_unconfigured", lang, support_tg=_esc(SUPPORT_TELEGRAM)),
                reply_markup=build_back_home_keyboard(lang, back_cb="wallet:dep"),
            )
            return {"action": "usdt_unconfigured", "state": STATE_IDLE}
        rate = get_exchange_rate_usdt(db=db)
        _update_customer_session(db, sess_row, STATE_AWAITING_USDT_ORDER_ID, draft={})
        msg = t(
            "deposit_usdt_guide",
            lang,
            binance_pay_id=_esc(pay_id),
            rate_vnd=fmt_vnd(rate),
            tx_hint=_esc(f"DTH{chat_id}"),
        )
        # Same manual receipt flow: QR merely displays the pre-configured
        # receiver. A changed Pay ID or unavailable image falls back to text.
        from services.binance_receive_qr import get_binance_receive_qr
        qr = get_binance_receive_qr(pay_id)
        keyboard = build_cancel_shop_keyboard(lang, back_cb="wallet:dep")
        photo_sent = False
        if qr:
            photo_sent, _ = send_customer_photo(chat_id, qr, caption=msg, reply_markup=keyboard)
        if not photo_sent:
            _send_or_edit(chat_id, cb_msg_id, msg, reply_markup=keyboard)
        return {"action": "prompt_usdt_order_id", "state": STATE_AWAITING_USDT_ORDER_ID, "photo_sent": bool(photo_sent)}

    if cb_data.startswith("wallet:hist:"):
        pg = safe_int(cb_data.split(":", 2)[2], default=1, min_v=1, max_v=99)
        _update_customer_session(db, sess_row, STATE_IDLE, draft={})
        return _render_wallet_history_view(db, chat_id, lang, page=pg, edit_msg_id=cb_msg_id)

    if cb_data.startswith("svc:wpay:"):
        oid = cb_data.split(":", 2)[2].strip().upper()
        return _handle_service_wallet_pay_order(db, chat_id, oid, lang=lang, edit_msg_id=cb_msg_id)

    return None


# ==============================================================================
# 6. MAIN WEBHOOK UPDATE DISPATCHER
# ==============================================================================


_taps = TapLock()
_answered = threading.local()  # The press the webhook already answered before handing the update over.


def ack_customer_callback(cb: dict, cfg: dict | None = None) -> None:
    """Stop the button's spinner before any work. From a group it leads to the private chat instead."""
    cfg = cfg or get_customer_bot_config()
    chat = (cb.get("message") or {}).get("chat") or {}
    private = str(chat.get("type") or "") == "private"
    link = "" if private or not customer_account.enabled() else customer_account.group_link(cfg["bot_username"])
    answer_callback_query(str(cb.get("id") or ""), url=link, token=cfg["token"])
    _answered.callback_id = str(cb.get("id") or "")


def _apologise(update: dict) -> None:
    source = update.get("callback_query") or update.get("message") or {}
    chat = (source.get("message") or source).get("chat") or {}
    if chat.get("type") == "private":
        send_customer_message(str(chat["id"]), "⚠️ Bot vừa gặp trục trặc nên chưa làm được việc này. Bạn thử lại sau ít phút nhé.",
                              reply_markup={"inline_keyboard": [[{"text": "🏠 Mở lại menu", "callback_data": "menu:new"}]]})


def _point_group_to_private_chat(chat_id: str, text: str) -> None:
    """Commands about an account work only in private; the group learns nothing about the sender."""
    command = text.lower().split()[0].split("@")[0] if text else ""
    if customer_account.enabled() and chat_id and command in customer_account.GROUP_COMMANDS:
        send_customer_message(chat_id, "🔐 Đơn hàng, điểm và LUMI chỉ mở trong chat riêng với bot.",
                              reply_markup={"inline_keyboard": [[{"text": "Mở chat riêng", "url": customer_account.group_link(get_customer_bot_username())}]]})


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
            cb_id = str(cb.get("id") or "").strip()
            if cb_id and getattr(_answered, "callback_id", "") != cb_id:
                ack_customer_callback(cb)
            _answered.callback_id = ""
            cb_data = str(cb.get("data") or "").strip()
            msg_obj = cb.get("message") if isinstance(cb.get("message"), dict) else {}
            cb_msg_id = msg_obj.get("message_id")
            chat_obj = msg_obj.get("chat") if isinstance(msg_obj.get("chat"), dict) else {}
            chat_type = str(chat_obj.get("type") or "").strip().lower()
            chat_id = str(chat_obj.get("id") or "").strip()
            sender_id = str((cb.get("from") or {}).get("id") or "").strip()
            if chat_type != "private" or not chat_id or sender_id != chat_id:
                return {"handled": False, "reason": "non_private_or_mismatched_sender"}

            cb_username, cb_first_name = _extract_telegram_user_profile(cb, fallback_chat=chat_obj)
            sess_row = _get_or_create_customer_session(sess, chat_id)
            wallet_user, user_lang = _ensure_wallet_user_safe(
                sess,
                chat_id,
                username=cb_username,
                first_name=cb_first_name,
                zalo_phone=str(sess_row.zalo_phone or ""),
            )
            _sync_broadcast_subscriber_safe(
                chat_id=chat_id,
                username=cb_username,
                first_name=cb_first_name,
                zalo_phone=str(sess_row.zalo_phone or ""),
                db=sess,
            )

            if wallet_user is not None and bool(wallet_user.is_banned):
                from services.tg_shop_i18n import SUPPORT_TELEGRAM, SUPPORT_ZALO, t

                send_customer_message(
                    chat_id,
                    t("banned_notice", user_lang, support_tg=_esc(SUPPORT_TELEGRAM), support_zalo=_esc(SUPPORT_ZALO)),
                )
                return {"handled": True, "action": "user_banned", "state": STATE_IDLE}

            if cb_data == "noop":
                return {"handled": True, "action": "noop", "state": sess_row.state}
            if _taps.again(chat_id, cb_msg_id, cb_data):
                return {"handled": True, "action": "double_tap", "state": sess_row.state}

            customer_account.set_chat(chat_id)
            if customer_account.enabled() and cb_data.startswith(("acc:", "lumi:", "ord:find")):
                _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
                sess.commit()  # Verifying writes from its own transaction.
                text, markup = customer_account.handle(cb_data, chat_id, cb_username, cb_first_name)
                _send_or_edit(chat_id, cb_msg_id, text, reply_markup=markup)
                return {"handled": True, "action": cb_data.split(":", 2)[0] + "_" + cb_data.split(":")[1], "state": STATE_IDLE}

            # Phase 3.2 Shop, Wallet, Pre-Order, Partner & Service Wallet-Pay callbacks
            if cb_data.startswith(("shop:", "wallet:", "svc:wpay:")):
                shop_res = _handle_shop_or_wallet_callback(
                    sess,
                    sess_row,
                    chat_id,
                    cb_data,
                    wallet_user,
                    user_lang,
                    cb_msg_id=cb_msg_id,
                )
                if shop_res is not None:
                    return {"handled": True, **shop_res}

            if cb_data == "ord:mine":
                res = _handle_my_orders(sess, chat_id, user_lang, cb_msg_id)
                return {"handled": True, **res}

            if cb_data.startswith("ord:chk:"):
                ocode = cb_data.split("ord:chk:", 1)[1].strip()
                res = _handle_order_status_lookup(sess, chat_id, ocode, lang=user_lang, edit_msg_id=cb_msg_id)
                return {"handled": True, **res}

            if cb_data == "sub:mute":
                res = _handle_subscriber_mute_toggle(sess, chat_id, mute=True)
                return {"handled": True, **res}

            if cb_data == "sub:unmute":
                res = _handle_subscriber_mute_toggle(sess, chat_id, mute=False)
                return {"handled": True, **res}

            if cb_data == "menu:cancel":
                res = _handle_start_or_cancel(sess, sess_row, chat_id, cancelled=True)
                return {"handled": True, **res}

            if cb_data == "menu:new":  # Below a receipt or delivered goods, which must stay readable.
                _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
                send_customer_message(chat_id, _build_shop_welcome_text(sess, wallet_user, user_lang),
                                      reply_markup=_main_menu_keyboard(user_lang))
                return {"handled": True, "action": "menu_shown", "state": STATE_IDLE}

            if cb_data == "menu:order_hub":
                _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
                hub_text, hub_kb = _build_live_service_hub_summary(db=sess)
                _send_or_edit(chat_id, cb_msg_id, hub_text, reply_markup=hub_kb)
                return {"handled": True, "action": "order_hub_shown", "state": STATE_IDLE}

            if cb_data == "menu:chungsuc":
                res = _handle_catalog_listing(sess, sess_row, chat_id, "chungsuc", page=1, edit_msg_id=cb_msg_id)
                return {"handled": True, **res}

            if cb_data == "menu:lq_uid":
                _update_customer_session(sess, sess_row, STATE_AWAITING_LQ_UID, draft={})
                _send_or_edit(
                    chat_id,
                    cb_msg_id,
                    "Vui lòng gửi <b>UID Liên Quân</b> (9–20 chữ số, VD: <code>123456789012</code>) để kiểm tra nhân vật &amp; chọn gói Tăng Hot:",
                    reply_markup=_cancel_keyboard(),
                )
                return {"handled": True, "action": "prompt_lq_uid", "state": STATE_AWAITING_LQ_UID}

            if cb_data == "menu:locket":
                _update_customer_session(sess, sess_row, STATE_AWAITING_LOCKET_TARGET, draft={})
                _send_or_edit(
                    chat_id,
                    cb_msg_id,
                    "👑 <b>Nâng Cấp Locket Gold</b>\n"
                    "Vui lòng dán <b>link Locket</b> (<code>locket.cam/username</code>, <code>locket.com/...</code>) hoặc nhập trực tiếp <b>username Locket</b> của bạn:",
                    reply_markup=_cancel_keyboard(),
                )
                return {"handled": True, "action": "prompt_locket_target", "state": STATE_AWAITING_LOCKET_TARGET}

            if cb_data in ("menu:tiktok", "menu:mxh"):
                _update_customer_session(sess, sess_row, STATE_AWAITING_LINK, draft={})
                _send_or_edit(
                    chat_id,
                    cb_msg_id,
                    "🚀 <b>Đặt Dịch Vụ Mạng Xã Hội Đa Nền Tảng</b>\n"
                    "Vui lòng dán <b>link Video, Bài viết hoặc Kênh công khai</b> (TikTok, Facebook, Instagram, YouTube, Threads, Shopee, Telegram).\n"
                    "<i>(Lưu ý: Bot tự kiểm tra trạng thái công khai và chặn các link trang tìm kiếm / riêng tư.)</i>",
                    reply_markup=_cancel_keyboard(),
                )
                return {"handled": True, "action": "prompt_tiktok_link", "state": STATE_AWAITING_LINK}

            if cb_data == "menu:bundles":
                res = _handle_catalog_listing(sess, sess_row, chat_id, "bundles", page=1, edit_msg_id=cb_msg_id)
                return {"handled": True, **res}

            if cb_data == "menu:premium":
                res = _handle_catalog_listing(sess, sess_row, chat_id, "premium", page=1, edit_msg_id=cb_msg_id)
                return {"handled": True, **res}

            if cb_data == "menu:support":
                _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
                support_kb = {
                    "inline_keyboard": [
                        [{"text": "📩 Gửi Tin Nhắn Hỗ Trợ Cho Admin", "callback_data": "support:new_ticket"}],
                        [{"text": "⬅️ Quay lại Menu chính", "callback_data": "menu:cancel"}],
                    ]
                }
                _send_or_edit(
                    chat_id,
                    cb_msg_id,
                    "<b>Hỗ Trợ &amp; Tra Cứu Đơn Hàng DTH Services</b>\n"
                    "• Gửi trực tiếp mã đơn (VD: <code>#TT123456</code>, <code>#HL123456</code>, <code>#LK123456</code>) tại đây để xem trạng thái.\n"
                    "• Hoặc bấm nút bên dưới để nhắn trực tiếp cho Admin DTHub:",
                    reply_markup=support_kb,
                )
                return {"handled": True, "action": "support_info", "state": STATE_IDLE}

            if cb_data == "support:new_ticket":
                _update_customer_session(sess, sess_row, STATE_SUPPORT_CHAT, draft={})
                # A new message: the card above may hold the order code, or the answer from support.
                send_customer_message(
                    chat_id,
                    "📩 Hãy nhập <b>nội dung cần hỗ trợ</b> (kèm mã đơn hàng nếu có) gửi ngay tại đây — Admin sẽ phản hồi trực tiếp trong khung chat này:",
                    reply_markup=_support_chat_keyboard(),
                )
                return {"handled": True, "action": "prompt_support_msg", "state": STATE_SUPPORT_CHAT}

            if cb_data == "support:end":
                _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
                send_customer_message(
                    chat_id,
                    "✅ <b>Đã kết thúc phiên hỗ trợ và quay về Menu chính.</b>\n"
                    "Bạn có thể chọn dịch vụ bên dưới hoặc nhắn lại bất cứ lúc nào cần hỗ trợ nhé!",
                    reply_markup=_main_menu_keyboard(user_lang),
                )
                return {"handled": True, "action": "support_chat_ended", "state": STATE_IDLE}

            if cb_data == "grp:back":
                draft = sess_row.get_draft()
                link_val = str(draft.get("link") or draft.get("target") or "").strip()
                if link_val:
                    res = _handle_social_link_input(sess, sess_row, chat_id, link_val, lang=user_lang)
                    return {"handled": True, **res}
                res = _handle_start_or_cancel(sess, sess_row, chat_id, cancelled=True)
                return {"handled": True, **res}

            if cb_data.startswith("grp:sel:"):
                parts = cb_data.split(":")
                gkey = parts[2].strip() if len(parts) >= 3 else "like"
                pg = safe_int(parts[3] if len(parts) >= 4 else 1, default=1, min_v=1, max_v=99)
                res = _handle_mxh_group_page(sess, sess_row, chat_id, gkey, page=pg, edit_msg_id=cb_msg_id)
                return {"handled": True, **res}

            if cb_data.startswith("cat:"):
                parts = cb_data.split(":")
                ckind = parts[1].strip() if len(parts) >= 2 else ""
                pg = safe_int(parts[2] if len(parts) >= 3 else 1, default=1, min_v=1, max_v=99)
                res = _handle_catalog_listing(sess, sess_row, chat_id, ckind, page=pg, edit_msg_id=cb_msg_id)
                return {"handled": True, **res}

            if cb_data.startswith("mpkg:sel:"):
                idx_str = cb_data.split("mpkg:sel:", 1)[1].strip()
                res = _handle_mxh_package_pick(sess, sess_row, chat_id, idx_str)
                return {"handled": True, **res}

            if cb_data.startswith("qty:set:"):
                q_str = cb_data.split("qty:set:", 1)[1].strip()
                res = _handle_quantity_input(sess, sess_row, chat_id, q_str)
                return {"handled": True, **res}

            if cb_data.startswith("pkg:sel:"):
                idx_str = cb_data.split("pkg:sel:", 1)[1].strip()
                res = _handle_package_selection(sess, sess_row, chat_id, idx_str)
                return {"handled": True, **res}

            if cb_data.startswith("ord:confirm:"):
                res = _handle_zalo_and_create_order(sess, sess_row, chat_id, "", username=cb_username, first_name=cb_first_name, lang=user_lang, confirmed_nonce=cb_data.split(":", 2)[2])
                return {"handled": True, **res}

            if cb_data == "zalo:reuse":
                res = _handle_zalo_and_create_order(
                    sess,
                    sess_row,
                    chat_id,
                    sess_row.zalo_phone or "",
                    username=cb_username,
                    first_name=cb_first_name,
                    lang=user_lang,
                )
                return {"handled": True, **res}

            if cb_data == "zalo:wpay":
                res = _handle_zalo_and_create_order(
                    sess,
                    sess_row,
                    chat_id,
                    sess_row.zalo_phone or "",
                    username=cb_username,
                    first_name=cb_first_name,
                    lang=user_lang,
                )
                return {"handled": True, **res}

            send_customer_message(chat_id, "Nút này đã cũ. Đây là menu mới nhất:", reply_markup=_main_menu_keyboard(user_lang))
            return {"handled": False, "reason": "unknown_callback", "callback_data": cb_data}

        # 2. Handle standard text message
        message = update.get("message")
        if not isinstance(message, dict):
            return {"handled": False, "reason": "unsupported_update_type"}

        chat_obj = message.get("chat") if isinstance(message.get("chat"), dict) else {}
        chat_type = str(chat_obj.get("type") or "").strip().lower()
        chat_id = str(chat_obj.get("id") or "").strip()
        sender_id = str((message.get("from") or {}).get("id") or "").strip()
        text = str(message.get("text") or message.get("caption") or "").strip()
        if chat_type != "private" or not chat_id or sender_id != chat_id:
            if chat_type in ("group", "supergroup"):
                _point_group_to_private_chat(chat_id, text)
            return {"handled": False, "reason": "non_private_or_mismatched_sender"}

        customer_account.set_chat(chat_id)
        msg_username, msg_first_name = _extract_telegram_user_profile(message, fallback_chat=chat_obj)
        sess_row = _get_or_create_customer_session(sess, chat_id)
        wallet_user, user_lang = _ensure_wallet_user_safe(
            sess,
            chat_id,
            username=msg_username,
            first_name=msg_first_name,
            zalo_phone=str(sess_row.zalo_phone or ""),
        )
        _sync_broadcast_subscriber_safe(
            chat_id=chat_id,
            username=msg_username,
            first_name=msg_first_name,
            zalo_phone=str(sess_row.zalo_phone or ""),
            db=sess,
        )

        if wallet_user is not None and bool(wallet_user.is_banned):
            from services.tg_shop_i18n import SUPPORT_TELEGRAM, SUPPORT_ZALO, t

            send_customer_message(
                chat_id,
                t("banned_notice", user_lang, support_tg=_esc(SUPPORT_TELEGRAM), support_zalo=_esc(SUPPORT_ZALO)),
            )
            return {"handled": True, "action": "user_banned", "state": STATE_IDLE}

        low_text = text.lower()
        cmd = low_text.split()[0].split("@")[0] if low_text else ""

        if cmd == "/start" and not (customer_account.enabled()
                                    and re.fullmatch(r"/start(@\w+)? (lumi(_[a-z0-9]{8})?|visit_[a-z0-9]{6,12})", low_text)):
            parts = text.split(None, 1)
            start_arg = parts[1].strip() if len(parts) > 1 else ""
            if re.fullmatch(r"webnap_[a-f0-9]{32}", start_arg):
                # The authenticated customer webhook must prove this is the actual private-chat sender.
                sender = message.get("from") if isinstance(message.get("from"), dict) else {}
                if chat_type != "private" or str(sender.get("id") or "") != chat_id or wallet_user is None or wallet_user.is_banned:
                    return {"handled": True, "action": "web_wallet_link_denied"}
                from services.web_wallet_auth import issue_wallet_link_code
                try:
                    link_code = issue_wallet_link_code(chat_id, start_arg.removeprefix("webnap_"))
                except (ValueError, RuntimeError):
                    send_customer_message(chat_id, "Xác thực ví web đang tạm gián đoạn. Vui lòng thử lại sau.")
                    return {"handled": True, "action": "web_wallet_link_unavailable"}
                send_customer_message(
                    chat_id,
                    "🔐 <b>Mã xác thực ví DTHub trên web</b>\n\n"
                    f"<code>{html.escape(link_code)}</code>\n\n"
                    "Sao chép mã và dán vào đúng trình duyệt đã yêu cầu xác thực. "
                    "Mã chỉ dùng một lần, hiệu lực 10 phút. Không gửi mã cho người khác. "
                    "Bạn chưa cần chuyển tiền ở bước này.",
                )
                return {"handled": True, "action": "web_wallet_link_issued"}
            res = _handle_start_or_cancel(
                sess,
                sess_row,
                chat_id,
                cancelled=False,
                start_arg=start_arg,
                username=msg_username,
                first_name=msg_first_name,
                send_reply_kb=False,
            )
            return {"handled": True, **res}

        if customer_account.enabled() and cmd in ("/lumi", "/diem", "/start"):
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            sess.commit()
            visit = lumi_cards.visit_code(text.split()[-1]) if cmd == "/start" else ""
            if cmd == "/start" and "_" in low_text and not visit and wallet_user is not None:
                customer_account.invite(chat_id, text.rsplit("_", 1)[1])
            card, markup = (customer_account.visit(chat_id, visit) if visit else
                            customer_account.handle("acc:me" if cmd == "/diem" else "lumi:open", chat_id))
            send_customer_message(chat_id, card, reply_markup=markup)
            return {"handled": True, "action": "lumi_card", "state": STATE_IDLE}

        if cmd == "/menu":
            res = _handle_start_or_cancel(
                sess,
                sess_row,
                chat_id,
                cancelled=False,
                start_arg="",
                username=msg_username,
                first_name=msg_first_name,
                send_reply_kb=True,
            )
            return {"handled": True, **res}

        if cmd in ("/nap", "/deposit"):
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _render_deposit_channel_view(sess, chat_id, wallet_user, user_lang)
            return {"handled": True, **res}

        if cmd in ("/sodu", "/balance"):
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _render_wallet_balance_view(sess, chat_id, wallet_user, user_lang)
            return {"handled": True, **res}

        if cmd in ("/lichsu", "/history"):
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _render_wallet_history_view(sess, chat_id, user_lang, page=1)
            return {"handled": True, **res}

        if cmd in ("/dattruoc", "/preorders"):
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _render_preorders_view(sess, chat_id, user_lang)
            return {"handled": True, **res}

        if cmd in ("/partner", "/api"):
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _render_partner_view(sess, chat_id, wallet_user, user_lang)
            return {"handled": True, **res}

        if cmd in ("/help", "/trogiup"):
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _render_help_view(chat_id, user_lang)
            return {"handled": True, **res}

        if cmd in ("/kho", "/shop"):
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _render_stock_categories_view(sess, chat_id, wallet_user, user_lang, page=1)
            return {"handled": True, **res}

        if cmd in ("/don", "/order", "/check"):
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            parts = text.split(None, 1)
            ocode = parts[1].strip().lstrip("#") if len(parts) > 1 else ""
            if not ocode:
                send_customer_message(
                    chat_id,
                    "🔍 <b>Tra cứu đơn hàng nhanh</b>\nGõ cú pháp: <code>/don MÃ_ĐƠN</code> (VD: <code>/don TT123456</code>) hoặc dán trực tiếp mã đơn vào khung chat!",
                    reply_markup=_main_menu_keyboard(user_lang),
                )
                return {"handled": True, "action": "order_lookup_prompt", "state": STATE_IDLE}
            res = _handle_order_status_lookup(sess, chat_id, ocode, lang=user_lang)
            return {"handled": True, **res}

        if cmd in ("/hotro", "/support"):
            _update_customer_session(sess, sess_row, STATE_SUPPORT_CHAT, draft={})
            send_customer_message(
                chat_id,
                "📩 <b>Kết nối trực tiếp Admin DTHub</b>\nHãy nhập nội dung cần hỗ trợ (kèm mã đơn nếu có) — Admin sẽ phản hồi ngay tại khung chat này:",
                reply_markup=_support_chat_keyboard(),
            )
            return {"handled": True, "action": "prompt_support_msg", "state": STATE_SUPPORT_CHAT}

        if cmd in ("/lang", "/ngonngu"):
            from services.tg_shop_i18n import t
            from services.tg_shop_keyboards import build_language_picker_keyboard

            send_customer_message(
                chat_id,
                t("language_picker_title", user_lang),
                reply_markup=build_language_picker_keyboard(user_lang, include_back=True),
            )
            return {"handled": True, "action": "lang_picker_shown", "state": STATE_IDLE}

        if cmd in ("/cancel", "/huy"):
            res = _handle_start_or_cancel(sess, sess_row, chat_id, cancelled=True)
            return {"handled": True, **res}

        if cmd in ("/mute", "/tatthongbao"):
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _handle_subscriber_mute_toggle(sess, chat_id, mute=True)
            return {"handled": True, **res}

        if cmd in ("/unmute", "/batthongbao"):
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _handle_subscriber_mute_toggle(sess, chat_id, mute=False)
            return {"handled": True, **res}

        # Persistent 2x2 Reply Keyboard shortcuts (vi / en / zh)
        from services.tg_shop_i18n import match_reply_keyboard_action

        rk_act = match_reply_keyboard_action(text)
        if rk_act == "menu":
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            send_customer_message(
                chat_id,
                _build_shop_welcome_text(sess, wallet_user, user_lang),
                reply_markup=_main_menu_keyboard(user_lang),
            )
            return {"handled": True, "action": "rk_menu", "state": STATE_IDLE}
        if rk_act == "deposit":
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _render_deposit_channel_view(sess, chat_id, wallet_user, user_lang)
            return {"handled": True, **res}
        if rk_act == "balance":
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _render_wallet_balance_view(sess, chat_id, wallet_user, user_lang)
            return {"handled": True, **res}
        if rk_act == "history":
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _render_wallet_history_view(sess, chat_id, user_lang, page=1)
            return {"handled": True, **res}

        cur_state = str(sess_row.state or STATE_IDLE).strip().upper()

        # Phase 3.2 stateful shop & wallet text inputs
        if cur_state == STATE_AWAITING_STOCK_QTY:
            from services.tg_shop_i18n import t
            from services.tg_shop_keyboards import build_cancel_shop_keyboard
            from services.tg_shop_stock_service import get_product_detail

            draft = sess_row.get_draft()
            pid = safe_int(draft.get("stock_product_id"), default=0, min_v=0)
            clean_num = re.sub(r"[.,\s]", "", text)
            if not clean_num.isdigit() or int(clean_num) < 1:
                send_customer_message(chat_id, t("err_invalid_qty", user_lang), reply_markup=build_cancel_shop_keyboard(user_lang, back_cb=f"shop:prod:{pid}"))
                return {"handled": True, "action": "stock_qty_invalid", "state": STATE_AWAITING_STOCK_QTY}
            qty = int(clean_num)
            det = get_product_detail(pid, lang=user_lang, db=sess)
            if det is None:
                _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
                send_customer_message(chat_id, t("session_expired", user_lang), reply_markup=_main_menu_keyboard(user_lang))
                return {"handled": True, "action": "stock_prod_missing", "state": STATE_IDLE}
            if (not bool(det.get("unlimited_stock"))) and qty > int(det["stock"]):
                send_customer_message(
                    chat_id,
                    t("err_qty_exceeds_stock", user_lang, stock_count=int(det["stock"])),
                    reply_markup=build_cancel_shop_keyboard(user_lang, back_cb=f"shop:prod:{pid}"),
                )
                return {"handled": True, "action": "stock_qty_exceeds", "state": STATE_AWAITING_STOCK_QTY}
            if qty > 500:
                send_customer_message(
                    chat_id,
                    t(
                        "prompt_custom_qty",
                        user_lang,
                        product_name=_esc(det["name"]),
                        stock_count=int(det["stock"]),
                        max_qty=min(500, int(det["stock"])),
                    ),
                    reply_markup=build_cancel_shop_keyboard(user_lang, back_cb=f"shop:prod:{pid}"),
                )
                return {"handled": True, "action": "stock_qty_invalid", "state": STATE_AWAITING_STOCK_QTY}
            res = _execute_stock_buy_flow(sess, sess_row, chat_id, wallet_user, user_lang, product_id=pid, quantity=qty)
            return {"handled": True, **res}

        if cur_state == STATE_AWAITING_STOCK_COUPON:
            from services.tg_shop_i18n import fmt_vnd, t
            from services.tg_shop_keyboards import build_cancel_shop_keyboard

            draft = sess_row.get_draft()
            pid = safe_int(draft.get("stock_product_id"), default=0, min_v=0)
            code_in = text.strip().upper()
            v_cands = [x for x in (getattr(wallet_user, "zalo_phone", ""), sess_row.zalo_phone, chat_id) if str(x or "").strip()]
            vres = models.validate_refund_voucher(sess, code=code_in, order_amount=0, candidates=v_cands)
            if not vres.get("ok"):
                send_customer_message(
                    chat_id,
                    t("coupon_invalid", user_lang, error=_esc(vres.get("error") or "")),
                    reply_markup=build_cancel_shop_keyboard(user_lang, back_cb=f"shop:prod:{pid}"),
                )
                return {"handled": True, "action": "coupon_invalid", "state": STATE_AWAITING_STOCK_COUPON}
            draft["stock_coupon_code"] = str(vres.get("code") or code_in).upper()
            draft["stock_coupon_amount"] = int(vres.get("remaining_amount") or vres.get("voucher_amount") or 0)
            _update_customer_session(sess, sess_row, STATE_IDLE, draft=draft)
            banner = t(
                "coupon_applied",
                user_lang,
                coupon_code=_esc(draft["stock_coupon_code"]),
                voucher_amount_vnd=fmt_vnd(draft["stock_coupon_amount"]),
            )
            res = _render_stock_product_detail_view(sess, sess_row, chat_id, wallet_user, user_lang, product_id=pid, banner=banner)
            return {"handled": True, **res}

        if cur_state == STATE_AWAITING_PREORDER_QTY:
            from services.tg_shop_i18n import t
            from services.tg_shop_keyboards import build_cancel_shop_keyboard
            draft = sess_row.get_draft()
            pid = safe_int(draft.get("preorder_product_id"), default=0, min_v=0)
            clean_num = re.sub(r"[.,\s]", "", text)
            if not clean_num.isdigit() or not (1 <= int(clean_num) <= 100):
                send_customer_message(chat_id, t("err_invalid_qty", user_lang), reply_markup=build_cancel_shop_keyboard(user_lang, back_cb=f"shop:prod:{pid}"))
                return {"handled": True, "action": "preorder_qty_invalid", "state": STATE_AWAITING_PREORDER_QTY}
            return {"handled": True, **_execute_preorder_confirmation(sess, sess_row, chat_id, user_lang, product_id=pid, quantity=int(clean_num))}

        if cur_state == STATE_AWAITING_DEPOSIT_VND:
            from services.tg_shop_i18n import t
            from services.tg_shop_keyboards import build_cancel_shop_keyboard
            from services.tg_shop_wallet_service import MIN_VIETQR_DEPOSIT_VND

            clean_num = re.sub(r"[.,\sđdVNDvnd]", "", text)
            if not clean_num.isdigit() or int(clean_num) < MIN_VIETQR_DEPOSIT_VND:
                send_customer_message(
                    chat_id,
                    t("err_min_deposit_vnd", user_lang),
                    reply_markup=build_cancel_shop_keyboard(user_lang, back_cb="wallet:vqr"),
                )
                return {"handled": True, "action": "deposit_vnd_invalid", "state": STATE_AWAITING_DEPOSIT_VND}
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            res = _send_vietqr_deposit_card(sess, chat_id, user_lang, int(clean_num))
            return {"handled": True, **res}

        if cur_state == STATE_AWAITING_USDT_ORDER_ID:
            from services.tg_shop_i18n import t
            from services.tg_shop_keyboards import build_cancel_shop_keyboard

            clean_oid = re.sub(r"[^A-Za-z0-9._-]", "", text.strip())[:80]
            if len(clean_oid) < 4:
                send_customer_message(
                    chat_id,
                    t("err_invalid_usdt_order_id", user_lang),
                    reply_markup=build_cancel_shop_keyboard(user_lang, back_cb="wallet:dep"),
                )
                return {"handled": True, "action": "usdt_order_id_invalid", "state": STATE_AWAITING_USDT_ORDER_ID}
            _update_customer_session(sess, sess_row, STATE_AWAITING_USDT_AMOUNT, draft={"usdt_order_id": clean_oid})
            send_customer_message(
                chat_id,
                t("prompt_usdt_amount", user_lang, order_id=_esc(clean_oid)),
                reply_markup=build_cancel_shop_keyboard(user_lang, back_cb="wallet:dep"),
            )
            return {"handled": True, "action": "prompt_usdt_amount", "order_id": clean_oid, "state": STATE_AWAITING_USDT_AMOUNT}

        if cur_state == STATE_AWAITING_USDT_AMOUNT:
            from services.tg_shop_i18n import fmt_vnd, t
            from services.tg_shop_keyboards import build_back_home_keyboard, build_cancel_shop_keyboard
            from services.tg_shop_wallet_service import create_usdt_deposit_request

            draft = sess_row.get_draft()
            clean_oid = str(draft.get("usdt_order_id") or "").strip()
            raw_amt = text.strip().replace(",", ".").replace("USDT", "").replace("usdt", "").strip()
            try:
                usdt_amt = float(raw_amt)
            except (TypeError, ValueError):
                usdt_amt = 0.0
            if not math.isfinite(usdt_amt) or usdt_amt <= 0 or usdt_amt > 1_000_000:
                send_customer_message(
                    chat_id,
                    t("err_invalid_usdt_amount", user_lang),
                    reply_markup=build_cancel_shop_keyboard(user_lang, back_cb="wallet:dep"),
                )
                return {"handled": True, "action": "usdt_amount_invalid", "state": STATE_AWAITING_USDT_AMOUNT}
            res = create_usdt_deposit_request(chat_id, clean_oid, usdt_amt, db=sess, notify_admin=True)
            _update_customer_session(sess, sess_row, STATE_IDLE, draft={})
            if not res.get("ok"):
                send_customer_message(
                    chat_id,
                    f"❌ {_esc(res.get('error') or '')}",
                    reply_markup=build_back_home_keyboard(user_lang, back_cb="wallet:dep"),
                )
                return {"handled": True, "action": "usdt_deposit_failed", **res, "state": STATE_IDLE}
            send_customer_message(
                chat_id,
                t(
                    "deposit_usdt_submitted",
                    user_lang,
                    tx_code=_esc(res["tx_code"]),
                    order_id=_esc(res["binance_order_id"]),
                    amount_usdt=f"{res['amount_usdt']:g}",
                    estimated_vnd=fmt_vnd(res["estimated_vnd"]),
                    rate_vnd=fmt_vnd(res["exchange_rate_usdt"]),
                ),
                reply_markup=build_back_home_keyboard(user_lang, back_cb="wallet:bal"),
            )
            return {"handled": True, "action": "usdt_deposit_submitted", **res, "state": STATE_IDLE}

        # State-specific handling
        if cur_state == STATE_AWAITING_SERVICE_TARGET:
            draft = sess_row.get_draft()
            chosen = draft.get("selected_package") or {}
            if not chosen or not text or len(text) > 256 or text.startswith("/"):
                send_customer_message(chat_id, "Mục tiêu không hợp lệ. Nhập lại email/tài khoản hoặc mã mời.", reply_markup=_cancel_keyboard())
                return {"handled": True, "action": "service_target_invalid", "state": cur_state}
            draft["target"] = text
            _update_customer_session(sess, sess_row, STATE_AWAITING_ZALO, draft=draft)
            return {"handled": True, **_prompt_for_zalo(sess_row, chat_id, draft, chosen)}

        if cur_state in (STATE_AWAITING_ORDER_CONFIRM, STATE_AWAITING_STOCK_CONFIRM, STATE_AWAITING_PREORDER_CONFIRM):
            send_customer_message(chat_id, "Vui lòng bấm Xác nhận hoặc Hủy trong tin nhắn báo giá.", reply_markup=_cancel_keyboard())
            return {"handled": True, "action": "confirmation_pending", "state": cur_state}

        if cur_state == STATE_AWAITING_ZALO:
            res = _handle_zalo_and_create_order(
                sess,
                sess_row,
                chat_id,
                text,
                username=msg_username,
                first_name=msg_first_name,
                lang=user_lang,
            )
            return {"handled": True, **res}

        if cur_state == STATE_AWAITING_QUANTITY:
            res = _handle_quantity_input(sess, sess_row, chat_id, text)
            return {"handled": True, **res}

        if cur_state in (STATE_SUPPORT_CHAT, STATE_AWAITING_SUPPORT_MSG):
            if text.startswith("/"):
                res = _handle_start_or_cancel(
                    sess,
                    sess_row,
                    chat_id,
                    cancelled=False,
                    username=msg_username,
                    first_name=msg_first_name,
                )
                return {"handled": True, **res}
            res = _handle_support_ticket_message(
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

        if cur_state == STATE_AWAITING_LOCKET_TARGET:
            res = _handle_locket_target_input(sess, sess_row, chat_id, text)
            return {"handled": True, **res}

        # Auto-detect ANY supported social / Locket URL (TikTok, FB, IG, YT, Threads, Shopee, Tele, Locket)
        detected_social_url = _extract_any_social_url(text)
        if detected_social_url:
            res = _handle_social_link_input(sess, sess_row, chat_id, detected_social_url, lang=user_lang)
            return {"handled": True, **res}

        if cur_state in (STATE_AWAITING_TIKTOK_LINK, STATE_AWAITING_LINK):
            send_customer_message(
                chat_id,
                "❌ Đường dẫn chưa hợp lệ hoặc chưa thuộc nền tảng được hỗ trợ.\n"
                "Vui lòng dán link công khai từ <code>TikTok</code>, <code>Facebook</code>, <code>Instagram</code>, "
                "<code>YouTube</code>, <code>Threads</code>, <code>Shopee</code>, <code>Telegram</code> hoặc <code>Locket</code>:",
                reply_markup=_cancel_keyboard(),
            )
            return {"handled": True, "action": "tiktok_link_invalid", "state": cur_state}

        # Order status lookup shortcut (e.g. #TT123456)
        m_ord = _ORDER_LOOKUP_RE.match(text.strip())
        if m_ord:
            res = _handle_order_status_lookup(sess, chat_id, m_ord.group(1), lang=user_lang)
            return {"handled": True, **res}

        # Standalone 9-20 digit UID in IDLE -> auto-trigger Liên Quân UID lookup
        compact_digits = re.sub(r"\s+", "", text)
        if cur_state == STATE_IDLE and re.fullmatch(r"\d{9,20}", compact_digits):
            res = _handle_lq_uid_lookup(sess, sess_row, chat_id, compact_digits)
            return {"handled": True, **res}

        # Normal/default state anti-drop: free text (not /command, not URL, not menu button)
        # When Feature 76 (ai_telegram_complaint_router) is enabled, classify intent via AI
        # (khieu_nai -> ticket + admin alert, hoi_don -> live order status, hoi_gia -> real pricing).
        if (
            cur_state == STATE_IDLE
            and text
            and not text.startswith("/")
            and not re.search(r"https?://", text, re.IGNORECASE)
        ):
            try:
                from config.features import is_feature_enabled as _is_feat_enabled
                from services.telegram_price_consult import parse_price_request, get_context, is_locket_price_question
                price_intent = parse_price_request(text, get_context(sess_row))
                conversational = str(os.getenv("DTH_CUSTOMER_AI_CHAT_ENABLED", "true")).lower() not in ("0", "false", "off", "no")
                if price_intent is not None or is_locket_price_question(text) or conversational or _is_feat_enabled("ai_telegram_complaint_router"):
                    from services.ai_telegram_classifier import handle_classified_telegram_message
                    res = handle_classified_telegram_message(
                        sess,
                        sess_row,
                        chat_id,
                        text,
                        username=msg_username,
                        first_name=msg_first_name,
                    )
                    return {"handled": True, **res}
            except Exception as exc:
                logger.warning("Telegram conversational router failed (%s)", type(exc).__name__)

            res = _handle_support_ticket_message(
                sess,
                sess_row,
                chat_id,
                text,
                username=msg_username,
                first_name=msg_first_name,
            )
            return {"handled": True, **res}

        # Fallback help message
        send_customer_message(
            chat_id,
            "Mình chưa hiểu yêu cầu này. Bạn có thể dán trực tiếp <b>link MXH / Locket</b>, "
            "gửi <b>UID Liên Quân (9–20 số)</b>, gửi mã đơn (VD: <code>#TT123456</code>), hoặc chọn menu bên dưới:",
            reply_markup=_main_menu_keyboard(user_lang),
        )
        return {"handled": True, "action": "fallback_help", "state": cur_state}
    except Exception as exc:
        sess.rollback()
        logger.error("[process_customer_telegram_update error] %s", exc)
        _apologise(update)
        return {"handled": False, "error": "internal_error"}
    finally:
        customer_account.set_chat("")
        if own_db:
            sess.close()
