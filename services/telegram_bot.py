import os
import hashlib
import hmac
import html
import json
import logging
import re
import threading
import time
import urllib.parse
import requests
from services.http_pool import DEFAULT_HTTP_TIMEOUT, pooled_get, pooled_post
from config_manager import config_manager
from utils import format_currency_vnd, normalize_phone_vn

_bot_username_cache = {"token": "", "username": "", "expires_at": 0.0}
_bot_username_lock = threading.Lock()
_LOW_BALANCE_QR_COOLDOWN = 1200  # 20 phút chống lặp spam mức cảnh báo thường
_low_balance_qr_last_sent = {}
_low_balance_qr_lock = threading.Lock()
_logger = logging.getLogger(__name__)
_ORDER_CODE = r"(?:CART|MXH|HL|LK|CS|TT|PR)[A-Z0-9-]{4,20}"
_ANY_ORDER_CODE = r"[A-Z0-9-]{4,32}"
_START_BIND_RE = re.compile(
    rf"(?:^|\s)(?:/start(?:@\w+)?\s+)?order[_-]({_ANY_ORDER_CODE})_([A-Za-z0-9]{{4,64}})(?:\b|$)",
    re.IGNORECASE,
)
_START_ORDER_RE = re.compile(rf"(?:^|\s)/start(?:@\w+)?\s+order_({_ANY_ORDER_CODE})\b", re.IGNORECASE)
_TRACK_LINK_RE = re.compile(rf"/track/({_ANY_ORDER_CODE})(?=$|[/?#\s])", re.IGNORECASE)
_DIRECT_ORDER_RE = re.compile(rf"#?\b({_ORDER_CODE})\b", re.IGNORECASE)
_PHONE_CANDIDATE_RE = re.compile(r"(?:\+?84|0)[0-9.\-\s]{8,14}")


_TAG_TOKEN_RE = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9-]*)(\s+[^<>]*)?>")
_BR_TAG_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_VALID_ENTITY_RE = re.compile(r"&(?:lt|gt|amp|quot|#\d+|#x[0-9a-fA-F]+);")
_HREF_ATTR_RE = re.compile(r"""href\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'<>]+))""", re.IGNORECASE)
_CLASS_ATTR_RE = re.compile(r"""class\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'<>]+))""", re.IGNORECASE)
_EMOJI_ID_ATTR_RE = re.compile(r"""emoji-id\s*=\s*(?:"([0-9]+)"|'([0-9]+)'|([0-9]+))""", re.IGNORECASE)
_TG_SIMPLE_HTML_TAGS = frozenset(
    {"b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "tg-spoiler", "pre"}
)
_TG_LANG_CLASS_RE = re.compile(r"^language-[A-Za-z0-9_+#.-]{1,32}$")
_SAFE_URL_SCHEME_RE = re.compile(r"^(?:https?://|tg://)", re.IGNORECASE)
_HTML_SERIALIZE_TOKEN_RE = re.compile(
    r"(<[^>]+>|&(?:lt|gt|amp|quot|#\d+|#x[0-9a-fA-F]+);|[^<&]+|.)",
    re.DOTALL,
)


def _esc(val) -> str:
    return html.escape(str(val if val is not None else ""))


def _escape_tg_plain_text(segment: str) -> str:
    """Escape raw `<` and unescaped `&` in plain text while preserving valid Telegram entities."""
    if not segment:
        return ""
    s = segment.replace("<", "&lt;").replace("&apos;", "&#39;")
    out = []
    pos = 0
    for m in _VALID_ENTITY_RE.finditer(s):
        if m.start() > pos:
            out.append(s[pos:m.start()].replace("&", "&amp;"))
        out.append(m.group(0))
        pos = m.end()
    if pos < len(s):
        out.append(s[pos:].replace("&", "&amp;"))
    return "".join(out)


def sanitize_telegram_html(raw_html: str) -> str:
    """Normalize arbitrary text/HTML into strictly valid, balanced Telegram Bot API HTML."""
    s = str(raw_html or "")
    if not s:
        return ""
    s = _BR_TAG_RE.sub("\n", s)

    out: list[str] = []
    open_stack: list[tuple[str, str]] = []  # (tag_name, normalized_open_tag)
    pos = 0

    for m in _TAG_TOKEN_RE.finditer(s):
        if m.start() > pos:
            out.append(_escape_tg_plain_text(s[pos:m.start()]))
        pos = m.end()

        is_close = bool(m.group(1))
        tag = m.group(2).lower()
        attrs = str(m.group(3) or "")
        raw_token = m.group(0)

        if is_close:
            match_idx = None
            for i in range(len(open_stack) - 1, -1, -1):
                if open_stack[i][0] == tag:
                    match_idx = i
                    break
            if match_idx is None:
                # Stray or unmatched closing tag -> render literally as escaped text
                out.append(_escape_tg_plain_text(raw_token.replace(">", "&gt;")))
                continue
            reopen: list[tuple[str, str]] = []
            while len(open_stack) - 1 > match_idx:
                inner_name, inner_open = open_stack.pop()
                out.append(f"</{inner_name}>")
                if inner_name != "a":
                    reopen.append((inner_name, inner_open))
            open_stack.pop()
            out.append(f"</{tag}>")
            for inner_name, inner_open in reversed(reopen):
                out.append(inner_open)
                open_stack.append((inner_name, inner_open))
            continue

        # Opening tag validation
        open_tag = None
        if tag in _TG_SIMPLE_HTML_TAGS:
            open_tag = f"<{tag}>"
        elif tag == "blockquote":
            open_tag = "<blockquote expandable>" if re.search(r"\bexpandable\b", attrs, re.IGNORECASE) else "<blockquote>"
        elif tag == "code":
            cm = _CLASS_ATTR_RE.search(attrs)
            cls_val = next((g for g in cm.groups() if g), "") if cm else ""
            if cls_val and _TG_LANG_CLASS_RE.match(cls_val.strip()):
                open_tag = f'<code class="{html.escape(cls_val.strip(), quote=True)}">'
            else:
                open_tag = "<code>"
        elif tag == "span":
            cm = _CLASS_ATTR_RE.search(attrs)
            cls_val = (next((g for g in cm.groups() if g), "") if cm else "").strip().lower()
            if cls_val == "tg-spoiler":
                open_tag = '<span class="tg-spoiler">'
        elif tag == "tg-emoji":
            em = _EMOJI_ID_ATTR_RE.search(attrs)
            eid = next((g for g in em.groups() if g), "") if em else ""
            if eid:
                open_tag = f'<tg-emoji emoji-id="{eid}">'
        elif tag == "a":
            hm = _HREF_ATTR_RE.search(attrs)
            raw_href = (next((g for g in hm.groups() if g), "") if hm else "").strip()
            unesc_href = html.unescape(raw_href).strip()
            if (
                unesc_href
                and _SAFE_URL_SCHEME_RE.match(unesc_href)
                and not any(c in unesc_href for c in ("\r", "\n", "\t", " "))
                and not any(t == "a" for t, _ in open_stack)
            ):
                open_tag = f'<a href="{html.escape(unesc_href, quote=True)}">'

        if open_tag is None:
            out.append(_escape_tg_plain_text(raw_token.replace(">", "&gt;")))
            continue

        out.append(open_tag)
        open_stack.append((tag, open_tag))

    if pos < len(s):
        out.append(_escape_tg_plain_text(s[pos:]))

    while open_stack:
        tname, _ = open_stack.pop()
        out.append(f"</{tname}>")

    return "".join(out)


def truncate_telegram_html(html_text: str, max_len: int = 4096, suffix: str = "...") -> str:
    """Sanitize and truncate Telegram HTML safely to <= max_len without breaking tags or entities."""
    limit = int(max_len or 0)
    if limit <= 0:
        return ""
    clean = sanitize_telegram_html(str(html_text or ""))
    if len(clean) <= limit:
        return clean

    suf = str(suffix or "...")
    if limit <= len(suf):
        return suf[:limit]

    parts: list[str] = []
    cur_len = 0
    stack: list[str] = []
    best_idx = 0
    best_close = ""

    def _closing_len(stk: list[str]) -> int:
        return sum(len(t) + 3 for t in stk)

    for tok in _HTML_SERIALIZE_TOKEN_RE.findall(clean):
        if tok.startswith("<") and tok.endswith(">"):
            tm = _TAG_TOKEN_RE.fullmatch(tok)
            if tm:
                is_close = bool(tm.group(1))
                tname = tm.group(2).lower()
                if cur_len + len(tok) > limit:
                    break
                parts.append(tok)
                cur_len += len(tok)
                if is_close:
                    for i in range(len(stack) - 1, -1, -1):
                        if stack[i] == tname:
                            del stack[i]
                            break
                else:
                    stack.append(tname)
                close_cost = _closing_len(stack)
                if cur_len + len(suf) + close_cost <= limit and (not is_close or True):
                    # Update snapshot if we closed a tag cleanly or before adding inner content
                    if is_close or cur_len == len(tok):
                        best_idx = len(parts)
                        best_close = "".join(f"</{t}>" for t in reversed(stack))
                continue

        # Entity or plain char
        close_cost = _closing_len(stack)
        if cur_len + len(tok) + len(suf) + close_cost > limit:
            break
        parts.append(tok)
        cur_len += len(tok)
        best_idx = len(parts)
        best_close = "".join(f"</{t}>" for t in reversed(stack))

    if best_idx > 0:
        cand = "".join(parts[:best_idx]) + suf + best_close
        if len(cand) <= limit:
            return cand
    return suf[:limit]


def safe_callback_data(prefix: str, value: str = "", suffix: str = "", max_bytes: int = 64) -> str:
    """Build callback_data preserving prefix and suffix strictly within <= max_bytes UTF-8."""
    p = str(prefix or "")
    v = str(value or "")
    s = str(suffix or "")
    p_bytes = p.encode("utf-8")
    s_bytes = s.encode("utf-8")
    if len(p_bytes) + len(s_bytes) >= max_bytes:
        raw = (p + s).encode("utf-8")[:max_bytes]
        while raw:
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                raw = raw[:-1]
        return ""
    rem = max_bytes - len(p_bytes) - len(s_bytes)
    out = []
    used = 0
    for ch in v:
        cb = ch.encode("utf-8")
        if used + len(cb) > rem:
            break
        out.append(ch)
        used += len(cb)
    return p + "".join(out) + s


def sanitize_inline_keyboard_markup(reply_markup):
    """Ensure every inline button callback_data fits within Telegram's 64-byte UTF-8 limit."""
    if not isinstance(reply_markup, dict):
        return reply_markup
    rows = reply_markup.get("inline_keyboard")
    if not isinstance(rows, list):
        return reply_markup
    new_rows = []
    for row in rows:
        if not isinstance(row, list):
            continue
        new_row = []
        for btn in row:
            if not isinstance(btn, dict):
                continue
            b = dict(btn)
            if "callback_data" in b and b["callback_data"] is not None:
                cb_str = str(b["callback_data"])
                if len(cb_str.encode("utf-8")) > 64:
                    b["callback_data"] = safe_callback_data(cb_str, max_bytes=64)
            new_row.append(b)
        if new_row:
            new_rows.append(new_row)
    res = dict(reply_markup)
    res["inline_keyboard"] = new_rows
    return res


def _strip_html_plain(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", str(text or ""))).strip()


def _resolve_target_chat_id(chat_id=None, default_chat_id=None) -> str:
    candidates = [
        chat_id,
        default_chat_id,
        os.getenv("TELEGRAM_ADMIN_CHAT_ID"),
        os.getenv("ADMIN_TELEGRAM_CHAT_ID"),
        os.getenv("ADMIN_TELEGRAM_IDS"),
    ]
    for cand in candidates:
        if cand is None:
            continue
        for part in str(cand).split(","):
            s = part.strip()
            if s:
                return s
    return ""


def _resolve_public_base_url() -> str:
    """Resolve trusted public base URL via validation helper, env, or canonical fallback."""
    try:
        from validation import resolve_trusted_public_base_url
        trusted = str(resolve_trusted_public_base_url() or "").strip().rstrip("/")
        if trusted.startswith(("http://", "https://")):
            return trusted
    except Exception:
        pass
    env_pub = str(os.getenv("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if env_pub.startswith(("http://", "https://")):
        return env_pub
    return "https://dth206.vercel.app"


def _build_order_review_url(order_code: str = "") -> str:
    base = _resolve_public_base_url()
    oid = str(order_code or "").strip().upper()
    if oid:
        return f"{base}/danh-gia?order={urllib.parse.quote(oid)}"
    return f"{base}/danh-gia"


def _new_independent_session(models_mod):
    factory = getattr(models_mod.SessionLocal, "session_factory", None)
    if callable(factory):
        return factory()
    return models_mod.SessionLocal()


def _get_tg_bind_secret_bytes() -> bytes:
    """Resolve app HMAC/secret key consistently without triggering heavy circular imports."""
    secret = str(
        os.getenv("HMAC_SECRET_KEY")
        or os.getenv("SECRET_KEY")
        or os.getenv("FLASK_SECRET_KEY")
        or ""
    ).strip()
    if not secret:
        import sys
        app_mod = sys.modules.get("app")
        if app_mod is not None:
            secret = str(getattr(getattr(app_mod, "app", None), "secret_key", "") or "").strip()
    if not secret:
        try:
            import models as _models
            secret = str(_models.get_or_create_persistent_secret_key() or "").strip()
        except Exception:
            secret = ""
    if not secret:
        seed = (
            os.getenv("TELEGRAM_BOT_TOKEN")
            or os.getenv("DATABASE_URL")
            or os.getenv("ADMIN_PASSWORD")
            or "dth_fallback_const"
        )
        secret = hashlib.sha256(f"dth_session_v1:{seed}".encode("utf-8")).hexdigest()
    return secret.encode("utf-8")


def generate_telegram_bind_token(order_code: str) -> str:
    """Return 16-hex HMAC-SHA256 signature for `tg_bind:<OID>`."""
    oid = str(order_code or "").strip().lstrip("#").upper()
    if not oid:
        return ""
    return hmac.new(_get_tg_bind_secret_bytes(), f"tg_bind:{oid}".encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def verify_telegram_bind_token(order_code: str, sig: str) -> bool:
    """Constant-time verification of 16-hex HMAC bind signature for `tg_bind:<OID>`."""
    oid = str(order_code or "").strip().lstrip("#").upper()
    provided = str(sig or "").strip().lower()
    if not oid or len(provided) != 16:
        return False
    expected = generate_telegram_bind_token(oid)
    if not expected:
        return False
    return hmac.compare_digest(provided, expected.lower())


def build_telegram_start_param(order_code: str) -> str:
    """Build signed Telegram deep-link start parameter: `order_<OID>_<sig>`."""
    oid = str(order_code or "").strip().lstrip("#").upper()
    if not oid:
        return ""
    sig = generate_telegram_bind_token(oid)
    return f"order_{oid}_{sig}" if sig else f"order_{oid}"
_TELEGRAM_TRACKING_HELP = (
    "Chào bạn! Hãy gửi trực tiếp mã đơn hàng "
    "(VD: HL..., LK..., CS...) vào đây để bot tự động theo dõi và báo tiến độ cho bạn."
)
_STATUS_LABELS = {
    "PENDING": "Chờ thanh toán",
    "WAITING_PAYMENT": "Chờ thanh toán",
    "PARTIAL_PAID": "Thanh toán một phần",
    "PAID": "Đã thanh toán",
    "PROCESSING": "Đang xử lý",
    "COMPLETED": "Hoàn thành",
    "DONE": "Hoàn thành",
    "SUCCESS": "Hoàn thành",
    "FAILED": "Lỗi — chờ Admin xử lý",
    "EXPIRED": "Đã hết hạn",
    "CANCELLED": "Đã hủy",
}
_SERVICE_LABELS = {
    "hotlike": "Tăng Hot",
    "locket": "Locket Gold",
    "chungsuc": "Chung Sức Liên Quân",
    "mxh": "Dịch vụ MXH",
    "premium": "Chợ Premium",
}


def get_telegram_config():
    cfg = config_manager.load_config()
    tg = cfg.get("telegram", {})
    return str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip(), tg.get("chat_id")


def get_telegram_bot_username(allow_remote: bool = True):
    env_username = str(os.getenv("TELEGRAM_BOT_USERNAME") or "").strip().lstrip("@")
    if env_username:
        return env_username

    token = str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        return ""

    now = time.monotonic()
    with _bot_username_lock:
        if _bot_username_cache["token"] == token and now < _bot_username_cache["expires_at"]:
            return _bot_username_cache["username"]
        if not allow_remote:
            return _bot_username_cache["username"] if _bot_username_cache["token"] == token else ""

        username = ""
        try:
            response = pooled_get(
                f"https://api.telegram.org/bot{token}/getMe",
                requests_mod=requests,
                timeout=5,
            )
            from services.partner_http import safe_parse_json_response
            ok_j, parsed_gm, _ = safe_parse_json_response(response, partner_name="Telegram", secret_values=(token,))
            data = parsed_gm if (response.status_code == 200 and ok_j and isinstance(parsed_gm, dict)) else {}
            if data.get("ok"):
                username = str((data.get("result") or {}).get("username") or "").strip().lstrip("@")
        except (requests.RequestException, ValueError):
            pass

        _bot_username_cache.update({
            "token": token,
            "username": username,
            "expires_at": now + (3600 if username else 30),
        })
        return username

def send_telegram_msg(text, reply_markup=None, chat_id=None, timeout=(2, 3)):
    """Gửi tin nhắn Telegram an toàn với timeout (2, 3) qua Connection Pool để tạo đơn < 1s."""
    bot_token, default_chat_id = get_telegram_config()
    target_chat = _resolve_target_chat_id(chat_id, default_chat_id)
    if not bot_token or not target_chat:
        return False, "Thiếu TELEGRAM_BOT_TOKEN hoặc chat_id"

    safe_text = truncate_telegram_html(str(text or ""), max_len=4096)
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": target_chat,
        "text": safe_text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    if reply_markup:
        payload["reply_markup"] = sanitize_inline_keyboard_markup(reply_markup)

    try:
        r = pooled_post(url, json=payload, requests_mod=requests, timeout=timeout)
        from services.partner_http import safe_parse_json_response
        ok_j, parsed_sm, _ = safe_parse_json_response(r, partner_name="Telegram", url=url, secret_values=(bot_token,))
        data = parsed_sm if (ok_j and isinstance(parsed_sm, dict)) else {}
        ok = r.status_code == 200 and bool(data.get("ok", False))
        if not ok:
            _logger.error(
                "[Telegram sendMessage failed] status=%s chat_id=%s body=%s",
                r.status_code,
                target_chat,
                (r.text or "")[:500],
            )
        return ok, _scrub_tg_secret(str(data.get("description") or r.text), bot_token)
    except Exception as e:
        safe_err = _scrub_tg_secret(str(e), bot_token)
        _logger.warning("[Telegram sendMessage exception] chat_id=%s err=%s", target_chat, safe_err)
        return False, safe_err


_ORIG_SEND_TELEGRAM_MSG = send_telegram_msg


def send_telegram_message(text, reply_markup=None, chat_id=None, timeout=(2, 3)):
    """Alias for `send_telegram_msg` accepting optional `reply_markup` Inline Keyboard dict."""
    return send_telegram_msg(text, reply_markup=reply_markup, chat_id=chat_id, timeout=timeout)

_TG_BOT_TOKEN_PATH_RE = re.compile(r"/bot[0-9]{5,}:[A-Za-z0-9_-]{8,}/")
_CUSTOMER_PARTNER_BRAND_RE = re.compile(
    r"(?:https?://\S*(?:autonhanh|autonanh|tangtim|tikwm|hotlike\.vn)\S*|autonhanh(?:\.com)?|autonanh(?:\.com)?|tangtim(?:\.vn)?|tikwm(?:\.com)?|hotlike\.vn)",
    re.IGNORECASE,
)


def _scrub_tg_secret(text: str, token: str = "") -> str:
    s = str(text or "")
    tok = str(token or "").strip()
    if tok:
        s = s.replace(tok, "[REDACTED]")
    return _TG_BOT_TOKEN_PATH_RE.sub("/bot[REDACTED]/", s)


def _scrub_customer_partner_text(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    if _CUSTOMER_PARTNER_BRAND_RE.search(s):
        return _CUSTOMER_PARTNER_BRAND_RE.sub("hệ thống", s)
    return s


def _send_msg_with_optional_markup(sender_fn, text, reply_markup=None, chat_id=None):
    """Call sender_fn with optional reply_markup/chat_id, falling back cleanly for 1-arg test mocks."""
    kwargs = {}
    if reply_markup is not None:
        kwargs["reply_markup"] = reply_markup
    if chat_id is not None:
        kwargs["chat_id"] = chat_id
    if kwargs:
        try:
            return sender_fn(text, **kwargs)
        except TypeError:
            if "reply_markup" in kwargs and "chat_id" in kwargs:
                try:
                    return sender_fn(text, chat_id=chat_id)
                except TypeError:
                    pass
            return sender_fn(text)
    return sender_fn(text)

def notify_new_order(order):
    oid = _esc(order.get("order_id") or "")
    stype = order.get("service_type")
    pkg_safe = _esc(order.get("package_name") or "")
    amt_str = _esc(order.get("amount_formatted") or format_currency_vnd(order.get("amount", 0)))

    if stype == "chungsuc":
        svc_name = f"Chung Sức Liên Quân ({pkg_safe})"
        target_info = f"Mã mời: <code>{_esc(order.get('code') or order.get('raw_code') or 'N/A')}</code>"
    elif stype == "hotlike":
        svc_name = f"Tăng Hot Liên Quân ({pkg_safe})"
        qty_val = int(order.get("quantity") or 0)
        target_info = f"UID: <code>{_esc(order.get('uid') or order.get('code') or 'N/A')}</code> | SL: <b>{qty_val:,}</b>"
    elif stype == "locket":
        svc_name = f"Locket Gold ({pkg_safe})"
        target_info = f"Username: <b>@{_esc(order.get('username') or 'N/A')}</b>"
    elif stype == "premium":
        svc_name = f"Chợ Premium ({pkg_safe})"
        target_info = f"Mục tiêu: <code>{_esc(order.get('target') or order.get('zalo') or 'N/A')}</code>"
    else:
        svc_name = f"Dịch Vụ MXH ({pkg_safe})"
        qty_val = int(order.get("quantity") or 0)
        target_info = f"Link/User: <code>{_esc(order.get('link') or 'N/A')}</code> | SL: <b>{qty_val:,}</b>"

    msg = (
        f"🛒 <b>[ĐƠN HÀNG MỚI: #{oid}]</b>\n"
        f"• Dịch vụ: <b>{svc_name}</b>\n"
        f"• {target_info}\n"
        f"• Giá tiền: <b>{amt_str}</b>\n"
        f"• Zalo: <code>{_esc(order.get('zalo') or 'N/A')}</code>\n"
        f"⏳ <i>Đang chờ khách thanh toán VietQR...</i>"
    )
    kb = None
    try:
        from services.telegram_admin_bot import build_order_alert_keyboard
        kb = build_order_alert_keyboard(order.get("order_id"), stype, status=order.get("status") or "PENDING")
    except Exception:
        kb = None
    _send_msg_with_optional_markup(send_telegram_msg, msg, reply_markup=kb)

def notify_payment_success(order, trans_id=None):
    if not order:
        return
    # Critical #16: Only skip when the order itself was ALREADY marked notified (never
    # short-circuit merely because bank.py recorded trans_id before sending this alert).
    if (order.get("telegram_paid_notified") is True or order.get("is_notified") is True) and order.get("status") in ("paid", "completed", "PAID", "COMPLETED"):
        return

    order["telegram_paid_notified"] = True
    order["is_notified"] = True
    raw_oid = order.get("order_id")
    oid = _esc(raw_oid or "")
    stype = order.get("service_type")
    pkg_safe = _esc(order.get("package_name") or "")
    amt_str = _esc(order.get("amount_formatted") or format_currency_vnd(order.get("amount", 0)))

    if stype == "chungsuc":
        svc_name = f"Chung Sức - {pkg_safe}"
    elif stype == "hotlike":
        svc_name = f"Tăng Hot Liên Quân - {pkg_safe}"
    elif stype == "locket":
        svc_name = f"Locket Gold - {pkg_safe} (@{_esc(order.get('username') or 'N/A')})"
    elif stype == "premium":
        svc_name = f"Chợ Premium - {pkg_safe}"
    else:
        svc_name = f"MXH - {pkg_safe}"

    msg = (
        f"💰 <b>[THANH TOÁN THÀNH CÔNG: #{oid}]</b> (+{amt_str})\n"
        f"• Dịch vụ: <b>{svc_name}</b>\n"
        f"• Zalo: <code>{_esc(order.get('zalo') or 'N/A')}</code> | GD: <code>{_esc(trans_id or 'Auto VietQR')}</code>\n"
        f"⚡ <i>Hệ thống đang tự động xử lý bàn giao...</i>"
    )
    kb = None
    try:
        from services.telegram_admin_bot import build_order_alert_keyboard
        kb = build_order_alert_keyboard(raw_oid, stype, status=order.get("status") or "PAID")
    except Exception:
        kb = None
    _send_msg_with_optional_markup(send_telegram_msg, msg, reply_markup=kb)

def notify_locket_gold_activated(order_id, username, uid):
    msg = (
        f"🎉 <b>[KÍCH HOẠT LOCKET GOLD THÀNH CÔNG]</b>\n"
        f"• Đơn: <b>#{_esc(order_id)}</b>\n"
        f"• Username: <b>@{_esc(username)}</b>\n"
        f"• UID: <code>{_esc(uid or 'N/A')}</code>\n"
        f"• Trạng thái: ✅ Gold Active (Đã cấp cấu hình DNS VIP)"
    )
    send_telegram_msg(msg)

def notify_popup_updated(title, content, enabled):
    st_icon = "🟢 ĐANG BẬT" if enabled else "🔴 ĐÃ TẮT"
    msg = (
        f"📢 <b>[CẬP NHẬT POPUP THÔNG BÁO TỪ ADMIN WEB]</b>\n"
        f"• Trạng thái: <b>{st_icon}</b>\n"
        f"• Tiêu đề: <b>{_esc(title)}</b>\n"
        f"• Nội dung: <i>{_esc(content)}</i>"
    )
    send_telegram_msg(msg)


def extract_telegram_order_code(text: str) -> str:
    """Extract a supported order code from a signed/unsigned bot deep link, tracking URL, or plain message."""
    raw_text = str(text or "").strip()
    if not raw_text:
        return ""

    # Signed deep link: /start order_<OID>_<16hex>
    signed_match = _START_BIND_RE.search(raw_text)
    if signed_match:
        return signed_match.group(1).lstrip("#").upper()

    # Strip /start deep-link prefix first so "_" in "order_LKIYG7J2" never breaks \b word boundary
    has_start_order_prefix = bool(
        re.match(r"^/start(?:@\w+)?\s+order[_-]", raw_text, re.IGNORECASE)
    )
    cleaned = re.sub(
        r"^/start(?:@\w+)?\s+(?:order[_-]?)?",
        "",
        raw_text,
        flags=re.IGNORECASE,
    ).strip()

    for candidate in (cleaned, raw_text):
        track_match = _TRACK_LINK_RE.search(candidate)
        if track_match:
            return track_match.group(1).lstrip("#").upper()

    direct_source = re.sub(r"\border[_-](?=[A-Za-z0-9])", "", cleaned, flags=re.IGNORECASE)
    direct_match = _DIRECT_ORDER_RE.search(direct_source)
    if direct_match:
        return direct_match.group(1).lstrip("#").upper()

    if has_start_order_prefix:
        # Stop before optional _<sig> suffix
        any_match = re.match(rf"^#?({_ANY_ORDER_CODE})(?:_[A-Za-z0-9]{{4,64}})?\b", cleaned, re.IGNORECASE)
        if any_match:
            return any_match.group(1).lstrip("#").upper()

    return ""


def extract_telegram_bind_info(text: str) -> tuple[str, str, str]:
    """Parse (order_code, hmac_bind_sig, normalized_zalo_phone) from a customer Telegram message."""
    raw_text = str(text or "").strip()
    if not raw_text:
        return "", "", ""

    bind_sig = ""
    order_code = ""
    signed_match = _START_BIND_RE.search(raw_text)
    if signed_match:
        order_code = signed_match.group(1).lstrip("#").upper()
        bind_sig = signed_match.group(2).lower()
    else:
        order_code = extract_telegram_order_code(raw_text)

    if not order_code:
        return "", "", ""

    # Strip /start prefix and the order_code token before scanning for a Zalo phone number
    remainder = re.sub(r"^/start(?:@\w+)?\s*", "", raw_text, flags=re.IGNORECASE)
    remainder = re.sub(rf"order[_-]?{re.escape(order_code)}(?:_[A-Za-z0-9]{{4,64}})?", " ", remainder, flags=re.IGNORECASE)
    remainder = re.sub(rf"#?{re.escape(order_code)}", " ", remainder, flags=re.IGNORECASE)

    phone_norm = ""
    for m in _PHONE_CANDIDATE_RE.finditer(remainder):
        cand = normalize_phone_vn(m.group(0))
        if cand:
            phone_norm = cand
            break

    return order_code, bind_sig, phone_norm


def handle_telegram_start(conn=None, chat_id: str = "", text: str = "") -> str:
    """
    Register Telegram tracking from a signed deep link (`/start order_<OID>_<sig>`)
    or an order code accompanied by verified customer Zalo phone (`<OID> <zalo>`).
    Critical #7:
    - Requires valid HMAC bind token OR explicit Zalo phone match against the order.
    - NEVER overwrites an existing different `order.telegram_chat_id`.
    """
    order_code, bind_sig, phone_candidate = extract_telegram_bind_info(text)
    if not order_code:
        return _TELEGRAM_TRACKING_HELP

    tg_chat_id = str(chat_id or "").strip()
    if not tg_chat_id:
        return _TELEGRAM_TRACKING_HELP

    import models
    own_session = conn is None
    db = _new_independent_session(models) if own_session else conn
    tracked_orders = []

    try:
        is_sa = hasattr(db, "query") and callable(getattr(db, "query", None))
        if is_sa:
            from sqlalchemy import func, or_
            if order_code.startswith("CART"):
                orders = (
                    db.query(models.Order)
                    .filter(func.upper(models.Order.batch_code) == order_code)
                    .order_by(models.Order.created_at.asc(), models.Order.order_id.asc())
                    .all()
                )
            else:
                single = db.query(models.Order).filter(func.upper(models.Order.order_id) == order_code).first()
                orders = [single] if single else []

            if not orders:
                return (
                    f"Không tìm thấy mã đơn {_esc(order_code)}. Vui lòng kiểm tra lại mã đơn "
                    "(VD: HL..., LK..., CS...) và gửi lại."
                )

            # Never overwrite an existing different telegram_chat_id (prevents Premium delivery hijacking)
            for o in orders:
                existing_cid = str(getattr(o, "telegram_chat_id", "") or "").strip()
                if existing_cid and not hmac.compare_digest(existing_cid, tg_chat_id):
                    return (
                        f"⚠️ Đơn hàng <b>#{_esc(order_code)}</b> đã được liên kết với một tài khoản Telegram khác. "
                        "Không thể ghi đè liên kết vì lý do bảo mật."
                    )

            already_owned = all(
                hmac.compare_digest(str(getattr(o, "telegram_chat_id", "") or "").strip(), tg_chat_id)
                for o in orders
            )

            if not already_owned:
                hmac_verified = bool(bind_sig) and verify_telegram_bind_token(order_code, bind_sig)
                phone_verified = False
                if not hmac_verified and phone_candidate:
                    order_phones = [
                        normalize_phone_vn(getattr(o, "zalo", None))
                        for o in orders
                        if normalize_phone_vn(getattr(o, "zalo", None))
                    ]
                    if order_phones and all(hmac.compare_digest(p, phone_candidate) for p in order_phones):
                        phone_verified = True

                if not (hmac_verified or phone_verified):
                    return (
                        f"🔐 Để bảo vệ thông tin đơn hàng <b>#{_esc(order_code)}</b>, vui lòng xác minh quyền sở hữu trước khi liên kết:\n"
                        f"1. Bấm nút <b>Nhận báo tiến độ qua Telegram</b> trực tiếp trên trang tra cứu đơn (link có mã xác thực).\n"
                        f"2. Hoặc gửi lại theo cú pháp: <code>{_esc(order_code)} SĐT_ZALO_ĐẶT_ĐƠN</code>"
                    )

                # Atomic conditional bind: only update rows where telegram_chat_id is empty/NULL or already ours
                target_oids = [o.order_id for o in orders]
                updated = (
                    db.query(models.Order)
                    .filter(
                        models.Order.order_id.in_(target_oids),
                        or_(
                            models.Order.telegram_chat_id.is_(None),
                            models.Order.telegram_chat_id == "",
                            models.Order.telegram_chat_id == tg_chat_id,
                        ),
                    )
                    .update({"telegram_chat_id": tg_chat_id}, synchronize_session=False)
                )
                db.commit()
                if updated < len(target_oids):
                    return (
                        f"⚠️ Đơn hàng <b>#{_esc(order_code)}</b> đã được liên kết với một tài khoản Telegram khác. "
                        "Không thể ghi đè liên kết vì lý do bảo mật."
                    )

            tracked_orders = [
                {
                    "order_id": o.order_id,
                    "service_type": o.service_type,
                    "status": o.status,
                    "quantity": int(o.quantity or 0),
                    "delivered": int(o.delivered or 0),
                }
                for o in orders
            ]
        else:
            # Raw DBAPI fallback (SQLite ? / Postgres %s)
            ph = models._db_ph(db) if hasattr(models, "_db_ph") else "?"
            cur = db.cursor()
            try:
                if order_code.startswith("CART"):
                    cur.execute(
                        f"SELECT order_id, service_type, status, quantity, delivered, zalo, telegram_chat_id FROM orders "
                        f"WHERE UPPER(batch_code) = {ph} ORDER BY created_at ASC, order_id ASC",
                        (order_code,),
                    )
                else:
                    cur.execute(
                        f"SELECT order_id, service_type, status, quantity, delivered, zalo, telegram_chat_id FROM orders "
                        f"WHERE UPPER(order_id) = {ph} LIMIT 1",
                        (order_code,),
                    )
                rows = cur.fetchall() or []
                if not rows:
                    return (
                        f"Không tìm thấy mã đơn {_esc(order_code)}. Vui lòng kiểm tra lại mã đơn "
                        "(VD: HL..., LK..., CS...) và gửi lại."
                    )

                parsed = []
                for r in rows:
                    parsed.append({
                        "order_id": r[0],
                        "service_type": r[1],
                        "status": r[2],
                        "quantity": int(r[3] or 0),
                        "delivered": int(r[4] or 0),
                        "zalo": r[5],
                        "telegram_chat_id": str(r[6] or "").strip(),
                    })

                for o in parsed:
                    if o["telegram_chat_id"] and not hmac.compare_digest(o["telegram_chat_id"], tg_chat_id):
                        return (
                            f"⚠️ Đơn hàng <b>#{_esc(order_code)}</b> đã được liên kết với một tài khoản Telegram khác. "
                            "Không thể ghi đè liên kết vì lý do bảo mật."
                        )

                already_owned = all(
                    hmac.compare_digest(o["telegram_chat_id"], tg_chat_id)
                    for o in parsed
                )
                if not already_owned:
                    hmac_verified = bool(bind_sig) and verify_telegram_bind_token(order_code, bind_sig)
                    phone_verified = False
                    if not hmac_verified and phone_candidate:
                        order_phones = [
                            normalize_phone_vn(o["zalo"])
                            for o in parsed
                            if normalize_phone_vn(o["zalo"])
                        ]
                        if order_phones and all(hmac.compare_digest(p, phone_candidate) for p in order_phones):
                            phone_verified = True
                    if not (hmac_verified or phone_verified):
                        return (
                            f"🔐 Để bảo vệ thông tin đơn hàng <b>#{_esc(order_code)}</b>, vui lòng xác minh quyền sở hữu trước khi liên kết:\n"
                            f"1. Bấm nút <b>Nhận báo tiến độ qua Telegram</b> trực tiếp trên trang tra cứu đơn (link có mã xác thực).\n"
                            f"2. Hoặc gửi lại theo cú pháp: <code>{_esc(order_code)} SĐT_ZALO_ĐẶT_ĐƠN</code>"
                        )

                    if order_code.startswith("CART"):
                        cur.execute(
                            f"UPDATE orders SET telegram_chat_id = {ph} WHERE UPPER(batch_code) = {ph} "
                            f"AND (telegram_chat_id IS NULL OR telegram_chat_id = '' OR telegram_chat_id = {ph})",
                            (tg_chat_id, order_code, tg_chat_id),
                        )
                    else:
                        cur.execute(
                            f"UPDATE orders SET telegram_chat_id = {ph} WHERE UPPER(order_id) = {ph} "
                            f"AND (telegram_chat_id IS NULL OR telegram_chat_id = '' OR telegram_chat_id = {ph})",
                            (tg_chat_id, order_code, tg_chat_id),
                        )
                    db.commit()

                tracked_orders = parsed
            finally:
                try:
                    cur.close()
                except Exception:
                    pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        _logger.exception("Could not link Telegram chat to order %s", order_code)
        return f"Không thể bật theo dõi mã đơn {_esc(order_code)} lúc này. Vui lòng thử lại sau."
    finally:
        if own_session:
            db.close()

    confirmations = []
    for order in tracked_orders:
        order_id = _esc(order["order_id"])
        service_name = _esc(_SERVICE_LABELS.get(order["service_type"], "Dịch vụ"))
        raw_status = str(order["status"] or "").strip().upper()
        status_label = _STATUS_LABELS.get(raw_status)
        status = _esc(f"{status_label} ({raw_status})" if status_label else (raw_status or "Không xác định"))
        detail = (
            f"• <b>#{order_id}</b> — {service_name} — Trạng thái: {status}"
        )
        quantity = order["quantity"]
        if quantity > 0:
            delivered = order["delivered"]
            detail += f" — Tiến độ: {delivered:,}/{quantity:,}".replace(",", ".")
        confirmations.append(detail)

    return (
        "✅ Đã liên kết theo dõi:\n"
        + "\n".join(confirmations)
        + "\nBot đã bật theo dõi tự động. Mọi thay đổi trạng thái sẽ được báo ngay tại đây."
    )


def notify_customer_order_event(conn, order_code: str, event_type: str, message: str = None) -> bool:
    """Send Telegram progress alert to linked customer chat_id on DONE / FAILED / HOT_TARGET_PAUSED."""
    oid = str(order_code or "").strip().upper()
    if not oid:
        return False
    import models
    own_session = conn is None
    db = _new_independent_session(models) if own_session else conn
    try:
        order = db.query(models.Order).filter_by(order_id=oid).first()
        if not order or not getattr(order, "telegram_chat_id", None):
            return False

        ev = str(event_type or "").strip().upper()
        last_ev = order.get_extra("last_tg_customer_event") if hasattr(order, "get_extra") else None
        if last_ev == ev:
            return False

        oid_safe = _esc(oid)
        msg_safe = _esc(_scrub_customer_partner_text(message)) if message else ""
        kb = None
        if ev in ("DONE", "COMPLETED", "SUCCESS"):
            review_url = _build_order_review_url(oid)
            base_msg = msg_safe or "Hệ thống đã xử lý xong đơn hàng của bạn. Cảm ơn bạn đã sử dụng DTH Services!"
            body = (
                f"🎉 <b>[ĐƠN #{oid_safe} ĐÃ HOÀN THÀNH]</b>\n"
                f"{base_msg}\n\n"
                f"⭐ Đánh giá đơn 1 chạm tại <a href=\"{_esc(review_url)}\">{_esc(review_url)}</a> "
                f"để nhận ngay <b>Voucher thưởng 3%–5%</b> (<code>2.000đ – 10.000đ</code>) cho đơn tiếp theo!"
            )
            kb = {
                "inline_keyboard": [
                    [{"text": "⭐ Đánh giá đơn nhận Voucher 3%–5%", "url": review_url}],
                ]
            }
        elif ev == "FAILED":
            body = f"⚠️ <b>[ĐƠN #{oid_safe} GẶP SỰ CỐ]</b>\n{msg_safe or 'Đơn hàng đang chờ Admin kiểm tra và hỗ trợ hoàn tiền. Vui lòng liên hệ hỗ trợ nếu cần.'}"
        elif ev == "HOT_TARGET_PAUSED":
            body = f"⏸️ <b>[ĐƠN #{oid_safe} TẠM DỪNG]</b>\n{msg_safe or 'UID đang online, vui lòng thoát game để hệ thống chạy tiếp!'}"
        else:
            body = f"🔔 <b>[CẬP NHẬT ĐƠN #{oid_safe}]</b>\n{msg_safe or _esc(ev)}"

        safe_body = truncate_telegram_html(body, max_len=4096)
        ok = False
        if send_telegram_msg is _ORIG_SEND_TELEGRAM_MSG:
            try:
                from services.telegram_customer_service import (
                    get_customer_bot_config,
                    send_customer_message,
                )
                if (get_customer_bot_config(db=db) or {}).get("has_token"):
                    cust_res = send_customer_message(
                        str(order.telegram_chat_id),
                        safe_body,
                        reply_markup=sanitize_inline_keyboard_markup(kb) if kb else None,
                        parse_mode="HTML",
                    )
                    ok = bool(cust_res[0]) if isinstance(cust_res, tuple) else bool(cust_res)
                else:
                    send_res = _send_msg_with_optional_markup(
                        send_telegram_msg,
                        safe_body,
                        reply_markup=kb,
                        chat_id=order.telegram_chat_id,
                    )
                    ok = bool(send_res[0]) if isinstance(send_res, tuple) else bool(send_res)
            except Exception:
                send_res = _send_msg_with_optional_markup(
                    send_telegram_msg,
                    safe_body,
                    reply_markup=kb,
                    chat_id=order.telegram_chat_id,
                )
                ok = bool(send_res[0]) if isinstance(send_res, tuple) else bool(send_res)
        else:
            send_res = _send_msg_with_optional_markup(
                send_telegram_msg,
                safe_body,
                reply_markup=kb,
                chat_id=order.telegram_chat_id,
            )
            ok = bool(send_res[0]) if isinstance(send_res, tuple) else bool(send_res)
        if ok and hasattr(order, "set_extra"):
            order.set_extra("last_tg_customer_event", ev)
            db.commit()
        return bool(ok)
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return False
    finally:
        if own_session:
            db.close()


def send_admin_order_alert(order_code: str, title: str, detail: str, target: str = "", ip: str = ""):
    """Send high-priority admin Telegram alert with 4 inline action buttons."""
    _, cfg_chat_id = get_telegram_config()
    bot_token = str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    admin_id = _resolve_target_chat_id(None, cfg_chat_id)
    if not bot_token or not admin_id:
        return False

    oid = str(order_code or "").strip().upper()
    lines = [
        f"🚨 <b>[{_esc(title)}]</b>",
        f"• Mã đơn: <b>#{_esc(oid)}</b>",
    ]
    if target:
        lines.append(f"• Mục tiêu: <code>{_esc(target)}</code>")
    if ip:
        lines.append(f"• IP: <code>{_esc(ip)}</code>")
    if detail:
        lines.append(f"• Chi tiết: {_esc(detail)}")

    reply_markup = sanitize_inline_keyboard_markup({
        "inline_keyboard": [
            [
                {"text": "Duyệt chạy ngay", "callback_data": safe_callback_data("adm:approve:", oid)},
                {"text": "Đặt lại web mẹ", "callback_data": safe_callback_data("adm:retry:", oid)},
            ],
            [
                {"text": "Cấp mã hoàn tiền", "callback_data": safe_callback_data("adm:refund:", oid)},
                {"text": "Chặn UID/IP", "callback_data": safe_callback_data("adm:ban:", oid)},
            ],
        ]
    })
    payload = {
        "chat_id": admin_id,
        "text": truncate_telegram_html("\n".join(lines), max_len=4096),
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
        "reply_markup": reply_markup,
    }
    try:
        r = pooled_post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json=payload,
            requests_mod=requests,
            timeout=DEFAULT_HTTP_TIMEOUT,
        )
        from services.partner_http import safe_parse_json_response
        ok_j, parsed_sm2, _ = safe_parse_json_response(r, partner_name="Telegram", secret_values=(bot_token,))
        data = parsed_sm2 if (r.status_code == 200 and ok_j and isinstance(parsed_sm2, dict)) else {}
        return bool(data.get("ok", False))
    except Exception:
        return False


def get_allowed_telegram_admin_ids(cfg=None) -> set:
    """Return allowed admin Telegram chat/user IDs from env ADMIN_TELEGRAM_CHAT_ID, TELEGRAM_ADMIN_CHAT_ID, ADMIN_TELEGRAM_IDS and Admin config."""
    allowed = set()
    for env_key in ("ADMIN_TELEGRAM_CHAT_ID", "TELEGRAM_ADMIN_CHAT_ID", "ADMIN_TELEGRAM_IDS"):
        env_val = os.getenv(env_key)
        if env_val:
            for part in str(env_val).split(","):
                s = part.strip()
                if s:
                    allowed.add(s)

    try:
        if cfg is None:
            from config_manager import load_config
            cfg = load_config()
    except Exception:
        cfg = {}

    if isinstance(cfg, dict):
        tg_block = cfg.get("telegram") if isinstance(cfg.get("telegram"), dict) else {}
        for raw_val in (
            tg_block.get("chat_id"),
            tg_block.get("tgChatId"),
            cfg.get("telegram_chat_id"),
            cfg.get("tgChatId"),
        ):
            if raw_val:
                for part in str(raw_val).split(","):
                    s = part.strip()
                    if s:
                        allowed.add(s)
    return allowed


def is_telegram_admin_user(sender_id, cfg=None) -> bool:
    """Constant-time check whether sender_id matches TELEGRAM_ADMIN_CHAT_ID or configured telegram_chat_id."""
    sid = str(sender_id or "").strip()
    if not sid:
        return False
    allowed = get_allowed_telegram_admin_ids(cfg)
    if not allowed:
        return False
    return any(hmac.compare_digest(sid, aid) for aid in allowed)


def handle_admin_callback(conn, callback_query: dict, cfg: dict = None) -> dict:
    """Authenticate admin Telegram inline callback and execute adm:<action>:<order_code>."""
    sender_id = str((callback_query.get("from") or {}).get("id", "")).strip()
    msg_chat_id = (callback_query.get("message") or {}).get("chat", {}).get("id")
    if not is_telegram_admin_user(sender_id, cfg=cfg) or (
        msg_chat_id is not None and str(msg_chat_id).strip() and not is_telegram_admin_user(msg_chat_id, cfg=cfg)
    ):
        return {"ok": False, "text": "Không có quyền thao tác."}

    data_str = str(callback_query.get("data") or "").strip()
    if data_str.startswith("adm:tkr:"):
        from services.telegram_admin_bot import handle_admin_ticket_reply_callback
        return handle_admin_ticket_reply_callback(callback_query, cfg=cfg)

    parts = data_str.split(":", 2)
    if len(parts) != 3 or parts[0] != "adm":
        return {"ok": False, "text": "Dữ liệu callback không hợp lệ."}

    action = parts[1].strip().lower()
    order_code = parts[2].strip().upper()
    if not order_code:
        return {"ok": False, "text": "Thiếu mã đơn hàng."}

    try:
        from services.telegram_admin_bot import (
            action_cart_batch_approve,
            action_cart_batch_ban,
            action_cart_batch_cancel,
            action_cart_batch_retry_failed,
            is_cart_batch_code,
            render_cart_batch_detail,
        )

        is_batch_target = is_cart_batch_code(order_code, db=conn)

        if action == "cart":
            if not is_batch_target:
                return {"ok": False, "text": f"Không tìm thấy giỏ hàng #{order_code}."}
            detail_html, detail_kb = render_cart_batch_detail(order_code)
            return {
                "ok": True,
                "batch_code": order_code,
                "text": detail_html,
                "html_text": detail_html,
                "alert_text": f"📋 Chi tiết giỏ hàng #{order_code}",
                "reply_markup": detail_kb,
            }

        if action in ("cancel", "reject"):
            if is_batch_target:
                res_c = action_cart_batch_cancel(order_code)
                ok_c = bool(res_c.get("ok"))
                return {
                    "ok": ok_c,
                    "batch_code": order_code,
                    "already_processed": bool(res_c.get("already_processed")),
                    "voucher_released": bool(res_c.get("voucher_released")),
                    "text": res_c.get("html_text") if ok_c else str(res_c.get("text") or ""),
                    "html_text": res_c.get("html_text") or str(res_c.get("text") or ""),
                    "alert_text": str(res_c.get("alert_text") or res_c.get("text") or ""),
                    "reply_markup": res_c.get("reply_markup"),
                }
            # Fallback: allow single-order cancel if not a CartBatch
            import models
            own_s = conn is None
            db_c = models.SessionLocal() if own_s else conn
            try:
                ord_c = db_c.query(models.Order).filter_by(order_id=order_code).first()
                if not ord_c:
                    return {"ok": False, "text": f"Không tìm thấy giỏ hàng/đơn #{order_code}."}
                st_c = str(ord_c.status or "PENDING").strip().upper()
                if st_c == "CANCELLED":
                    return {"ok": False, "already_processed": True, "text": f"Đơn #{order_code} đã hủy trước đó."}
                if st_c in ("PAID", "COMPLETED", "DONE", "SUCCESS", "PROCESSING"):
                    return {"ok": False, "already_processed": True, "text": f"Đơn #{order_code} đang ở trạng thái {st_c}, không thể hủy."}
                ord_c.status = "CANCELLED"
                ord_c.partner_status = "CANCELLED"
                ord_c.cancel_reason = "Admin hủy qua Telegram"
                models.release_refund_voucher_for_order(db_c, order_id=order_code)
                db_c.commit()
                return {"ok": True, "text": f"❌ ĐÃ HỦY ĐƠN #{order_code}."}
            except Exception:
                try:
                    db_c.rollback()
                except Exception:
                    pass
                raise
            finally:
                if own_s:
                    db_c.close()

        if action == "approve":
            if is_batch_target:
                res_a = action_cart_batch_approve(order_code)
                ok_a = bool(res_a.get("ok"))
                return {
                    "ok": ok_a,
                    "batch_code": order_code,
                    "already_processed": bool(res_a.get("already_processed")),
                    "stats": res_a.get("stats"),
                    "text": res_a.get("html_text") if ok_a else str(res_a.get("text") or ""),
                    "html_text": res_a.get("html_text") or str(res_a.get("text") or ""),
                    "alert_text": str(res_a.get("alert_text") or res_a.get("text") or ""),
                    "reply_markup": res_a.get("reply_markup"),
                }
            from routes.admin import approve_admin_order_in_db
            res, status_code = approve_admin_order_in_db(order_code)
            ok = bool(res.get("ok")) and status_code < 400
            return {"ok": ok, "text": res.get("msg") or res.get("error") or f"Đã duyệt đơn #{order_code}."}

        if action == "retry":
            if is_batch_target:
                ok_r, msg_r = action_cart_batch_retry_failed(order_code)
                detail_html, detail_kb = render_cart_batch_detail(
                    order_code,
                    banner=f"{'🔁' if ok_r else '⚠️'} {_esc(msg_r)}",
                )
                return {
                    "ok": ok_r,
                    "batch_code": order_code,
                    "text": msg_r,
                    "html_text": detail_html,
                    "alert_text": msg_r,
                    "reply_markup": detail_kb,
                }
            import models
            from services.partners import autonhanh_process_order, tangtim_process_order
            own_session = conn is None
            db = models.SessionLocal() if own_session else conn
            try:
                order = db.query(models.Order).filter_by(order_id=order_code).first()
                if not order:
                    return {"ok": False, "text": f"Không tìm thấy đơn #{order_code}."}
                order_dict = order.to_dict()
                stype = str(order.service_type or "").strip().lower()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
                raise
            finally:
                if own_session:
                    db.close()

            if stype == "locket" or order_code.startswith("LK"):
                import re as _re
                from services.partners import LOCKET_SHADOW_MODULE_URL
                own_lk = conn is None
                db_lk = models.SessionLocal() if own_lk else conn
                try:
                    ord_lk = db_lk.query(models.Order).filter_by(order_id=order_code).first()
                    if not ord_lk:
                        return {"ok": False, "text": f"Không tìm thấy đơn #{order_code}."}
                    clean_u = _re.sub(r"[^A-Za-z0-9_.-]", "", str(ord_lk.username or "").lstrip("@")) or "VIP"
                    ord_lk.status = "COMPLETED"
                    ord_lk.partner_status = "SUCCESS"
                    ord_lk.dns_link = ord_lk.dns_link or f"/download-config?u={clean_u}"
                    ord_lk.module_link = ord_lk.module_link or LOCKET_SHADOW_MODULE_URL
                    ord_lk.completed_at = models.now_gmt7()
                    db_lk.commit()
                except Exception:
                    try:
                        db_lk.rollback()
                    except Exception:
                        pass
                    raise
                finally:
                    if own_lk:
                        db_lk.close()
                return {"ok": True, "text": f"Đã hoàn tất đơn Locket Gold #{order_code} (Module/DNS VIP)."}
            if stype == "mxh" or order_code.startswith("TT"):
                ok_p, res_p = tangtim_process_order(order_dict)
            else:
                ok_p, res_p = autonhanh_process_order(order_dict, force=True)
            if ok_p:
                return {"ok": True, "text": f"Đã đặt lại đơn #{order_code} lên web mẹ ({res_p})."}
            return {"ok": False, "text": f"Đặt lại đơn #{order_code} thất bại: {res_p}"}

        if action == "refund":
            import models
            if not hasattr(models, "issue_refund_voucher_internal"):
                return {"ok": False, "text": "Chức năng cấp mã hoàn tiền chưa sẵn sàng."}
            voucher = models.issue_refund_voucher_internal(conn, order_code)
            if not isinstance(voucher, dict) or not voucher.get("code"):
                return {"ok": False, "text": f"Không thể cấp mã hoàn tiền cho đơn #{order_code}."}
            amt = int(voucher.get("amount") or 0)
            return {"ok": True, "text": f"Đã cấp mã hoàn tiền {voucher['code']} ({amt:,}đ)."}

        if action == "ban":
            if is_batch_target:
                res_b = action_cart_batch_ban(order_code)
                ban_txt = str(res_b.get("text") or "")
                return {
                    "ok": bool(res_b.get("ok")),
                    "batch_code": order_code,
                    "banned": res_b.get("banned") or [],
                    "text": ban_txt,
                    "alert_text": ban_txt,
                }
            import models
            own_session = conn is None
            db = models.SessionLocal() if own_session else conn
            try:
                order = db.query(models.Order).filter_by(order_id=order_code).first()
                if not order:
                    return {"ok": False, "text": f"Không tìm thấy đơn #{order_code}."}
                uid_val = str(order.uid or order.code or order.target or "").strip()
                zalo_val = str(order.zalo or "").strip()
                ip_val = str(
                    getattr(order, "ip_address", None)
                    or (order.get_extra("ip") if hasattr(order, "get_extra") else None)
                    or ""
                ).strip()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
                raise
            finally:
                if own_session:
                    db.close()

            reason = f"Admin chặn qua Telegram (đơn #{order_code})"
            banned = []
            if uid_val and uid_val.upper() != "GIFT_PENDING":
                models.add_to_blacklist("uid", uid_val, reason=reason)
                banned.append(f"UID:{uid_val}")
            if zalo_val:
                models.add_to_blacklist("phone", zalo_val, reason=reason)
                banned.append(f"Zalo:{zalo_val}")
            if ip_val:
                models.add_to_blacklist("ip", ip_val, reason=reason)
                banned.append(f"IP:{ip_val}")

            if not banned:
                return {"ok": False, "text": f"Đơn #{order_code} không có UID, Zalo hoặc IP hợp lệ để chặn."}
            return {"ok": True, "text": f"Đã chặn từ đơn #{order_code}: {', '.join(banned)}."}

        return {"ok": False, "text": f"Hành động không hỗ trợ: {action}"}
    except Exception as exc:
        return {"ok": False, "text": f"Lỗi xử lý {action}: {exc}"}


def format_daily_digest(summary: dict, mother_balance: str) -> str:
    """Format daily operations and revenue digest message for admin Telegram."""
    s = summary if isinstance(summary, dict) else {}
    today_block = s.get("today") if isinstance(s.get("today"), dict) else {}

    date_str = str(s.get("date") or s.get("day") or "").strip()
    success_cnt = int(
        s.get("success_count")
        if s.get("success_count") is not None
        else (s.get("completed_count") or s.get("paid_count") or 0)
    )
    failed_cnt = int(
        s.get("failed_count")
        if s.get("failed_count") is not None
        else (s.get("fail_count") or 0)
    )
    revenue = int(s.get("revenue") if s.get("revenue") is not None else (today_block.get("revenue") or 0))
    cost = int(
        s.get("cost")
        if s.get("cost") is not None
        else (s.get("cost_amount") if s.get("cost_amount") is not None else (today_block.get("cost") or 0))
    )
    profit = int(
        s.get("profit")
        if s.get("profit") is not None
        else (
            s.get("net_profit")
            if s.get("net_profit") is not None
            else (today_block.get("profit") if today_block.get("profit") is not None else (revenue - cost))
        )
    )

    top_raw = s.get("top_service") if s.get("top_service") is not None else s.get("top_services")
    if isinstance(top_raw, list) and top_raw:
        first = top_raw[0]
        if isinstance(first, dict):
            top_str = f"{first.get('name') or first.get('service') or 'N/A'} ({int(first.get('count') or 0)} đơn)"
        elif isinstance(first, (tuple, list)) and len(first) >= 2:
            top_str = f"{first[0]} ({first[1]} đơn)"
        else:
            top_str = str(first)
    elif isinstance(top_raw, dict):
        top_str = f"{top_raw.get('name') or top_raw.get('service') or 'N/A'} ({int(top_raw.get('count') or 0)} đơn)"
    elif top_raw:
        top_str = str(top_raw)
    else:
        top_str = "Chưa có dữ liệu"

    bal_str = str(mother_balance or "N/A").strip() or "N/A"
    header = f"📊 <b>[BÁO CÁO TÓM TẮT NGÀY{(' ' + _esc(date_str)) if date_str else ''}]</b>"
    return truncate_telegram_html(
        (
            f"{header}\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"• Đơn thành công: <b>{success_cnt:,}</b>\n"
            f"• Đơn thất bại: <b>{failed_cnt:,}</b>\n"
            f"• Doanh thu: <b>{_esc(format_currency_vnd(revenue))}</b>\n"
            f"• Giá vốn: <b>{_esc(format_currency_vnd(cost))}</b>\n"
            f"• Lãi ròng: <b>{_esc(format_currency_vnd(profit))}</b>\n"
            f"• Top service: <b>{_esc(top_str)}</b>\n"
            f"• Số dư web mẹ: <b>{_esc(bal_str)}</b>\n"
            f"━━━━━━━━━━━━━━━━━━"
        ),
        max_len=4096,
    )


def build_partner_topup_qr(partner_cfg: dict = None, suggested_amount: int = None, scraped_qr_url: str = "") -> str | None:
    """
    Tạo URL ảnh QR nạp tiền web mẹ:
    1. Ưu tiên ảnh QR trực tiếp lấy từ trang nạp Xu hoặc cấu hình qr_image_url.
    2. Fallback sinh ảnh VietQR chuẩn từ bank_bin + account_no + account_name + transfer_memo.
    """
    cfg = partner_cfg if isinstance(partner_cfg, dict) else {}
    direct_url = str(scraped_qr_url or cfg.get("qr_image_url") or "").strip()
    if direct_url.startswith(("http://", "https://")):
        return direct_url

    bank_bin = re.sub(r"[^A-Za-z0-9]", "", str(cfg.get("bank_bin") or "").strip())
    account_no = re.sub(r"[^A-Za-z0-9]", "", str(cfg.get("account_no") or "").strip())
    if not bank_bin or not account_no:
        return None

    try:
        amount_val = int(suggested_amount if suggested_amount is not None else (cfg.get("topup_amount_vnd") or 100000))
    except (TypeError, ValueError):
        amount_val = 100000
    amount_val = max(0, amount_val)

    memo = str(cfg.get("transfer_memo") or "").strip()
    account_name = str(cfg.get("account_name") or "").strip()

    params = {}
    if amount_val > 0:
        params["amount"] = str(amount_val)
    if memo:
        params["addInfo"] = memo
    if account_name:
        params["accountName"] = account_name

    qs = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    base_url = f"https://img.vietqr.io/image/{bank_bin}-{account_no}-compact2.png"
    return f"{base_url}?{qs}" if qs else base_url


def send_telegram_photo(photo_url: str, caption: str, chat_id=None, timeout=8, reply_markup=None):
    """Gửi ảnh kèm caption HTML qua Telegram Bot API sendPhoto."""
    bot_token, default_chat_id = get_telegram_config()
    target_chat = _resolve_target_chat_id(chat_id, default_chat_id)
    if not bot_token or not target_chat:
        return False, "Thiếu TELEGRAM_BOT_TOKEN hoặc TELEGRAM_ADMIN_CHAT_ID"

    safe_caption = truncate_telegram_html(str(caption or ""), max_len=1024) if caption else ""
    url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"
    payload = {
        "chat_id": target_chat,
        "photo": photo_url,
        "parse_mode": "HTML",
    }
    if safe_caption:
        payload["caption"] = safe_caption
    if reply_markup:
        payload["reply_markup"] = sanitize_inline_keyboard_markup(reply_markup)
    try:
        r = pooled_post(url, json=payload, requests_mod=requests, timeout=timeout)
        from services.partner_http import safe_parse_json_response
        ok_j, parsed_sp, _ = safe_parse_json_response(r, partner_name="Telegram", url=url, secret_values=(bot_token,))
        data = parsed_sp if (r.status_code == 200 and ok_j and isinstance(parsed_sp, dict)) else {}
        return bool(data.get("ok", False)), _scrub_tg_secret(str(data.get("description") or r.text), bot_token)
    except Exception as exc:
        return False, _scrub_tg_secret(str(exc), bot_token)


def send_low_balance_alert_with_qr(
    partner: str = "autonhanh",
    balance=None,
    threshold=None,
    suggested_amount: int = None,
    reason: str = "",
    force: bool = False,
    partner_cfg: dict = None,
    scraped_qr_url: str = "",
    send_msg_fn=None,
    order_id: str = "",
    batch_code: str = "",
) -> dict:
    """
    Gửi cảnh báo số dư web mẹ thấp về Telegram Admin kèm ảnh QR nạp (sendPhoto).
    Fallback sang sendMessage nếu chưa cấu hình thông tin QR nạp. Giữ cooldown 30 phút.
    """
    pkey = str(partner or "autonhanh").strip().lower() or "autonhanh"
    cfg = {}
    try:
        cfg = config_manager.load_config() or {}
    except Exception:
        cfg = {}

    if not force and cfg.get("low_balance_alert_enabled") is False:
        return {
            "ok": True,
            "skipped_disabled": True,
            "method": "disabled",
            "qr_url": None,
            "detail": "Cảnh báo cạn vốn tự động đang tắt trong cài đặt.",
        }

    now_mono = time.monotonic()
    with _low_balance_qr_lock:
        last_ts = _low_balance_qr_last_sent.get(pkey, 0.0)
        if not force and last_ts > 0.0 and (now_mono - last_ts) < _LOW_BALANCE_QR_COOLDOWN:
            return {
                "ok": True,
                "skipped_cooldown": True,
                "method": "cooldown",
                "qr_url": None,
                "detail": "Đang trong thời gian cooldown 20 phút.",
            }
        _low_balance_qr_last_sent[pkey] = now_mono

    if partner_cfg is None:
        all_topup = cfg.get("partner_topup") if isinstance(cfg.get("partner_topup"), dict) else {}
        partner_cfg = all_topup.get(pkey) if isinstance(all_topup.get(pkey), dict) else {}

    try:
        amount_vnd = int(
            suggested_amount
            if suggested_amount is not None
            else (partner_cfg.get("topup_amount_vnd") or 100000)
        )
    except (TypeError, ValueError):
        amount_vnd = 100000

    partner_title = "AutoNhanh" if pkey == "autonhanh" else ("TangTim" if pkey == "tangtim" else pkey.upper())
    unit_label = "Xu" if pkey == "autonhanh" else "VNĐ"
    bal_display = f"{int(balance):,} {unit_label}" if balance is not None else "Chưa xác định"
    thresh_display = f"{int(threshold):,} {unit_label}" if threshold is not None else "N/A"
    memo = str(partner_cfg.get("transfer_memo") or "").strip()
    bank_bin = str(partner_cfg.get("bank_bin") or "").strip()
    acc_no = str(partner_cfg.get("account_no") or "").strip()
    acc_name = str(partner_cfg.get("account_name") or "").strip()

    oid_clean = str(order_id or "").strip().upper()[:32]
    bcode_clean = str(batch_code or "").strip().upper()[:32]
    lines = [
        f"🚨 <b>[CẢNH BÁO SỐ DƯ WEB MẸ THẤP - {html.escape(partner_title)}]</b>",
    ]
    if oid_clean:
        lines.append(f"• Đơn đang chờ: <code>#{html.escape(oid_clean)}</code>")
    if bcode_clean and bcode_clean != oid_clean:
        lines.append(f"• Lô giỏ hàng: <code>{html.escape(bcode_clean)}</code>")
    lines.extend([
        f"• Số dư hiện tại: <b>{html.escape(bal_display)}</b>",
        f"• Ngưỡng cảnh báo: <b>{html.escape(thresh_display)}</b>",
        f"• Gợi ý nạp nhanh: <b>{format_currency_vnd(amount_vnd)}</b>",
    ])
    if reason:
        lines.append(f"• Lý do: <i>{html.escape(str(reason))}</i>")
    if acc_no:
        lines.append(f"• STK nạp: <code>{html.escape(acc_no)}</code>" + (f" (BIN: {html.escape(bank_bin)})" if bank_bin else ""))
    if acc_name:
        lines.append(f"• Chủ TK: <b>{html.escape(acc_name)}</b>")
    if memo:
        lines.append(f"• Nội dung CK: <code>{html.escape(memo)}</code>")
    lines.append("👉 Quét mã QR hoặc chuyển khoản để không gián đoạn đơn tự động!")

    caption = truncate_telegram_html("\n".join(lines), max_len=1024)
    qr_url = build_partner_topup_qr(partner_cfg, suggested_amount=amount_vnd, scraped_qr_url=scraped_qr_url)
    admin_chat = _resolve_target_chat_id(None, cfg.get("telegram", {}).get("chat_id") if isinstance(cfg.get("telegram"), dict) else None) or None

    msg_sender = send_msg_fn if callable(send_msg_fn) else send_telegram_msg
    kb = None
    try:
        from services.telegram_admin_bot import build_low_balance_keyboard
        try:
            kb = build_low_balance_keyboard(pkey, order_id=oid_clean)
        except TypeError:
            kb = build_low_balance_keyboard(pkey)
    except Exception:
        kb = None

    if qr_url:
        try:
            ok, detail = send_telegram_photo(qr_url, caption, chat_id=admin_chat, reply_markup=kb)
        except TypeError:
            ok, detail = send_telegram_photo(qr_url, caption, chat_id=admin_chat)
        if ok:
            return {
                "ok": True,
                "skipped_cooldown": False,
                "method": "sendPhoto",
                "qr_url": qr_url,
                "detail": detail,
            }
        # Fallback to sendMessage if sendPhoto failed
        ok_msg, msg_detail = _send_msg_with_optional_markup(
            msg_sender,
            caption + f"\n🔗 QR nạp: {html.escape(qr_url)}",
            reply_markup=kb,
            chat_id=admin_chat,
        )
        return {
            "ok": bool(ok_msg),
            "skipped_cooldown": False,
            "method": "sendMessage",
            "qr_url": qr_url,
            "detail": msg_detail or detail,
        }

    fallback_text = caption + "\nℹ️ <i>Chưa cấu hình QR nạp web mẹ trong Admin → Cài đặt hệ thống.</i>"
    ok_msg, msg_detail = _send_msg_with_optional_markup(
        msg_sender,
        fallback_text,
        reply_markup=kb,
        chat_id=admin_chat,
    )
    return {
        "ok": bool(ok_msg),
        "skipped_cooldown": False,
        "method": "sendMessage",
        "qr_url": None,
        "detail": msg_detail,
    }


def notify_unmatched_transaction(trans_id: str, amount: int, description: str, bank_name: str = ""):
    """Gửi cảnh báo Telegram kèm nút [🔗 Gán Vào Mã Đơn] khi phát hiện giao dịch chưa khớp lệnh."""
    s_tid = str(trans_id or "").strip()
    try:
        amt_val = int(amount or 0)
    except (TypeError, ValueError):
        amt_val = 0
    amt_str = format_currency_vnd(amt_val)
    desc_safe = html.escape(str(description or "").strip()[:300] or "(Trống)")
    bank_safe = html.escape(str(bank_name or "").strip() or "Ngân hàng")
    tid_safe = html.escape(s_tid or "N/A")

    msg = (
        f"🔔 <b>[GIAO DỊCH CHƯA KHỚP LỆNH]</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"• Số tiền: <b>+{amt_str}</b>\n"
        f"• Mã GD: <code>{tid_safe}</code>\n"
        f"• Ngân hàng: <b>{bank_safe}</b>\n"
        f"• Nội dung CK: <code>{desc_safe}</code>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"👉 Bấm nút bên dưới để gán nhanh giao dịch vào mã đơn hàng!"
    )
    kb = None
    try:
        from services.telegram_admin_bot import build_unmatched_alert_keyboard
        kb = build_unmatched_alert_keyboard(s_tid)
    except Exception:
        kb = None
    return _send_msg_with_optional_markup(send_telegram_msg, msg, reply_markup=kb)
