import csv
import hashlib
import hmac
import html
import io
import json
import logging
import os
import re
import threading
import time
import urllib.parse
from datetime import datetime

import requests
from services.http_pool import DEFAULT_HTTP_TIMEOUT, pooled_get, pooled_post
from services.telegram_bot import (
    _strip_html_plain,
    safe_callback_data,
    sanitize_inline_keyboard_markup,
    truncate_telegram_html,
)
from services.telegram_cards import button, keyboard, when

logger = logging.getLogger(__name__)


class _CallbackState(threading.local):
    """The button press being handled by this thread."""
    answered_id = ""   # answerCallbackQuery was already sent for this callback
    early_id = ""      # ... by the webhook, before any database work
    notice = ""        # an alert raised after the answer; it goes on the card instead
    stamp = ""         # who confirmed and when, written once under the result


_TG_ADMIN_CB_TLS = _CallbackState()

CONSOLE_CALLBACK_PREFIXES = ("m:", "d:", "o:", "ol:", "u:", "s:", "v:", "p:", "y:", "bc:", "sh:", "cf:", "lm:")

_SERVICE_LABELS = {
    "chungsuc": "Chung Sức",
    "hotlike": "Tăng Hot",
    "locket": "Locket Gold",
    "mxh": "Mạng Xã Hội",
    "premium": "Chợ Premium",
    "all": "Tất Cả",
    "gf": "Đơn Quà Tặng",
}

_SVC_FILTER_MAP = {
    "all": "all",
    "cs": "chungsuc",
    "chungsuc": "chungsuc",
    "hl": "hotlike",
    "hotlike": "hotlike",
    "lk": "locket",
    "locket": "locket",
    "mxh": "mxh",
    "pr": "premium",
    "premium": "premium",
    "tg": "tg",
    "gf": "gf",
    "gift": "gf",
}

_STATUS_SHORT_MAP = {
    "A": "ALL",
    "P": "PENDING",
    "R": "RUNNING",
    "C": "COMPLETED",
    "F": "FAILED",
    "G": "GIFT",
}

_DELIVERY_TEMPLATES = {
    "yt": (
        "YouTube Premium",
        "🎬 Tài khoản / Link kích hoạt YouTube Premium:\n"
        "• Email/Link: Đã gửi lời mời Family qua email đặt hàng\n"
        "• Lưu ý: Vui lòng kiểm tra hộp thư đến / Spam và bấm Chấp nhận lời mời. Bảo hành trọn gói!",
    ),
    "sp": (
        "Spotify Premium",
        "🎵 Thông tin bàn giao Spotify Premium:\n"
        "• Trạng thái: Đã nâng cấp gói Premium chính chủ\n"
        "• Lưu ý: Đăng xuất và đăng nhập lại app Spotify để cập nhật Premium. Bảo hành trọn gói!",
    ),
    "nf": (
        "Netflix Premium",
        "🍿 Thông tin tài khoản Netflix 4K:\n"
        "• Tài khoản: (Xem thông tin được cấp)\n"
        "• Lưu ý: Vui lòng sử dụng đúng Profile được chỉ định, không đổi mật khẩu tài khoản dùng chung.",
    ),
    "gpt": (
        "ChatGPT Plus",
        "🤖 Thông tin bàn giao ChatGPT Plus:\n"
        "• Trạng thái: Tài khoản đã kích hoạt gói Plus thành công\n"
        "• Lưu ý: Đăng nhập và sử dụng bình thường, liên hệ Zalo Shop nếu cần hỗ trợ bảo hành.",
    ),
    "cv": (
        "Canva Pro",
        "🎨 Thông tin bàn giao Canva Pro:\n"
        "• Trạng thái: Đã mời vào Team Canva Pro bản quyền\n"
        "• Lưu ý: Kiểm tra Email để chấp nhận lời mời và chuyển sang Team Pro ở góc trên bên trái.",
    ),
}


# ==============================================================================
# SECURITY & WEBHOOK CONFIGURATION
# ==============================================================================

def get_telegram_webhook_secret(bot_token: str = None) -> str:
    """Deterministic webhook secret token derived solely from TELEGRAM_BOT_TOKEN (consistent across all Vercel containers)."""
    env_secret = str(os.getenv("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    if env_secret:
        return env_secret
    if str(os.environ.get("DTH_TELEGRAM_ENV_ONLY") or "").lower() in ("1", "true", "yes"):
        return ""
    token = str(bot_token if bot_token is not None else (os.getenv("TELEGRAM_BOT_TOKEN") or "")).strip()
    if not token:
        return ""
    return hashlib.sha256(f"dth_tg_webhook_v1:{token}".encode("utf-8")).hexdigest()[:48]


def compute_telegram_webhook_secret(bot_token: str = None) -> str:
    return get_telegram_webhook_secret(bot_token)


def _extract_header_case_insensitive(headers, name: str) -> str:
    if not headers:
        return ""
    val = None
    try:
        val = headers.get(name)
    except Exception:
        val = None
    if val:
        return str(val).strip()
    target_low = name.lower()
    if hasattr(headers, "items"):
        try:
            for k, v in headers.items():
                if str(k).lower() == target_low and v:
                    return str(v).strip()
        except Exception:
            pass
    return ""


def verify_telegram_webhook_secret(headers, bot_token: str, cfg: dict = None) -> bool:
    """Critical #5: Always fail-closed verification of X-Telegram-Bot-Api-Secret-Token (Vercel & non-Vercel)."""
    from services.telegram_env_migration import migration_enabled, accepted_secret
    expected = compute_telegram_webhook_secret(bot_token)
    if migration_enabled():
        expected = hashlib.sha256(f"dth_tg_webhook_v1:{bot_token}".encode("utf-8")).hexdigest()[:48] if bot_token else ""
    incoming = _extract_header_case_insensitive(headers, "X-Telegram-Bot-Api-Secret-Token")
    return accepted_secret("admin", incoming, expected)


# ==============================================================================
# CONFIG & TELEGRAM REST HELPERS (STATELESS SERVERLESS)
# ==============================================================================

def _get_bot_token() -> str:
    return str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()


def _get_cfg() -> dict:
    try:
        import app as app_mod
        cfg = app_mod.load_config()
        if isinstance(cfg, dict):
            return cfg
    except Exception:
        pass
    try:
        from config_manager import config_manager
        cfg = config_manager.load()
        if isinstance(cfg, dict):
            return cfg
    except Exception:
        pass
    return {}


def _save_cfg(cfg: dict, sync_github: bool = True) -> bool:
    try:
        import app as app_mod
        return bool(app_mod.save_config(cfg, sync_github=sync_github))
    except Exception:
        pass
    try:
        from config_manager import config_manager
        return bool(config_manager.save_config(cfg))
    except Exception:
        return False


def _esc(val) -> str:
    return html.escape(str(val if val is not None else ""))


def _fmt_vnd(amount) -> str:
    try:
        return f"{int(round(float(amount or 0))):,}".replace(",", ".") + "đ"
    except Exception:
        return f"{amount}đ"


def _admin_progress_bar(current: int, total: int, width: int = 8) -> str:
    if total <= 0:
        return "▱" * width + " 0%"
    ratio = max(0.0, min(1.0, float(current) / float(total)))
    filled = int(round(ratio * width))
    pct = int(round(ratio * 100))
    return f"{'▰' * filled}{'▱' * (width - filled)} {pct}%"


def _fmt_margin_pct(profit: int, revenue: int) -> str:
    if revenue <= 0:
        return ""
    pct = (float(profit) * 100.0) / float(revenue)
    return f" ({pct:.1f}%)"


def _fmt_profit(bucket: dict) -> str:
    """Escaped profit text; profit over orders with a known cost only is labelled as such."""
    profit = int(bucket.get("known_cost_net_profit") or bucket.get("profit") or 0)
    unknown = int(bucket.get("unknown_cost_orders") or 0)
    if unknown:
        return f"<b>{_esc(_fmt_vnd(profit))}</b> (chưa tính {unknown} đơn thiếu giá vốn)"
    return f"<b>{_esc(_fmt_vnd(profit))}</b>{_fmt_margin_pct(profit, int(bucket.get('revenue') or 0))}"


def tg_send_chat_action(chat_id, action: str = "typing") -> dict:
    if not chat_id or action not in ("typing", "upload_photo", "upload_document"):
        return {"ok": False}
    return tg_api_call("sendChatAction", payload={"chat_id": chat_id, "action": action}, timeout=3)


def _safe_cb(prefix: str, value: str = "", max_bytes: int = 64) -> str:
    return safe_callback_data(prefix, value, max_bytes=max_bytes)


def _resolve_site_base_url(site_base_url: str = "", cfg: dict = None) -> str:
    raw = str(site_base_url or "").strip().rstrip("/")
    if raw:
        return raw
    env_url = str(os.getenv("PUBLIC_BASE_URL") or os.getenv("SITE_URL") or "").strip().rstrip("/")
    if env_url:
        if not env_url.startswith(("http://", "https://")):
            env_url = f"https://{env_url}"
        return env_url
    tg = (cfg or {}).get("telegram") if isinstance(cfg, dict) else {}
    if isinstance(tg, dict):
        wh = str(tg.get("webhook_url") or "").strip()
        if wh.startswith(("http://", "https://")):
            parsed = urllib.parse.urlparse(wh)
            if parsed.scheme and parsed.netloc:
                return f"{parsed.scheme}://{parsed.netloc}"
    vercel_url = str(os.getenv("VERCEL_URL") or "").strip().rstrip("/")
    if vercel_url:
        if not vercel_url.startswith(("http://", "https://")):
            vercel_url = f"https://{vercel_url}"
        return vercel_url
    return ""


def _clear_status_cache():
    try:
        import routes.orders as orders_mod
        orders_mod._STATUS_CACHE["ts"] = 0.0
        orders_mod._STATUS_CACHE["data"] = None
    except Exception:
        pass


def tg_api_call(method: str, payload=None, files=None, timeout: int = 8) -> dict:
    bot_token = _get_bot_token()
    if not bot_token:
        return {"ok": False, "description": "Thiếu TELEGRAM_BOT_TOKEN"}
    clean_method = str(method or "").strip().lstrip("/")
    if not clean_method or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,63}", clean_method):
        return {"ok": False, "description": "Phương thức Telegram API không hợp lệ"}

    def _scrub_secret(raw_txt: str) -> str:
        s = str(raw_txt or "")
        for secret in (bot_token, os.getenv("TELEGRAM_WEBHOOK_SECRET"), os.getenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET"),
                       (payload or {}).get("secret_token") if isinstance(payload, dict) else ""):
            if secret:
                s = s.replace(str(secret), "[REDACTED]")
        return re.sub(r"/bot[0-9]{5,}:[A-Za-z0-9_-]{8,}/", "/bot[REDACTED]/", s)

    safe_payload = dict(payload) if isinstance(payload, dict) else {}
    if clean_method in ("sendMessage", "editMessageText") and "text" in safe_payload and safe_payload["text"] is not None:
        safe_payload["text"] = truncate_telegram_html(str(safe_payload["text"]), max_len=4096)
    elif clean_method == "answerCallbackQuery" and "text" in safe_payload and safe_payload["text"] is not None:
        safe_payload["text"] = _strip_html_plain(str(safe_payload["text"]))[:200]
    if safe_payload.get("caption"):
        safe_payload["caption"] = truncate_telegram_html(str(safe_payload["caption"]), max_len=1024)
    if isinstance(safe_payload.get("reply_markup"), dict):
        safe_payload["reply_markup"] = sanitize_inline_keyboard_markup(safe_payload["reply_markup"])

    url = f"https://api.telegram.org/bot{bot_token}/{clean_method}"
    try:
        if files:
            data_fields = {}
            for k, v in safe_payload.items():
                if v is None:
                    continue
                data_fields[k] = json.dumps(v) if isinstance(v, (dict, list)) else str(v)
            resp = pooled_post(url, data=data_fields, files=files, requests_mod=requests, timeout=timeout)
        else:
            resp = pooled_post(url, json=safe_payload, requests_mod=requests, timeout=timeout)
        try:
            data = resp.json()
        except ValueError:
            data = {"ok": False, "description": _scrub_secret((resp.text or "")[:300])}
        # On an explicit Telegram 429, only retry replayable JSON, once, within a short deadline.
        if not files and isinstance(data, dict) and int(data.get("error_code") or resp.status_code or 0) == 429:
            try:
                retry_after = float((data.get("parameters") or {}).get("retry_after") or 1)
            except (ValueError, TypeError):
                retry_after = 1
            if 0 < retry_after <= 2:
                time.sleep(retry_after)
                resp = pooled_post(url, json=safe_payload, requests_mod=requests, timeout=min(timeout, 4))
                try:
                    data = resp.json()
                except ValueError:
                    data = {"ok": False, "description": "Telegram trả phản hồi không hợp lệ."}
        if not isinstance(data, dict):
            data = {"ok": False, "description": _scrub_secret(str(data))}
        if not data.get("ok"):
            logger.warning(
                "[tg_api_call %s] status=%s desc=%s",
                clean_method,
                resp.status_code,
                _scrub_secret(str(data.get("description") or "")),
            )
        return data
    except Exception as exc:
        safe_err = _scrub_secret(str(exc))
        logger.warning("[tg_api_call %s] exception=%s", clean_method, safe_err)
        return {"ok": False, "description": safe_err}


def _with_notice_and_stamp(text) -> str:
    """A press is answered before the work starts, so what used to be an alert is written on the card."""
    state, text = _TG_ADMIN_CB_TLS, str(text or "")
    if state.notice:
        if _esc(state.notice) not in text and state.notice not in _strip_html_plain(text):
            text = f"⚠️ <b>{_esc(state.notice)}</b>\n\n{text}"
        state.notice = ""
    if state.stamp:
        text, state.stamp = f"{text}\n\n{state.stamp}", ""
    return text


def tg_send_message(chat_id, text: str, reply_markup=None) -> dict:
    text = _with_notice_and_stamp(text)
    payload = {
        "chat_id": chat_id,
        "text": truncate_telegram_html(str(text or ""), max_len=4096),
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup is not None:
        payload["reply_markup"] = sanitize_inline_keyboard_markup(reply_markup)
    return tg_api_call("sendMessage", payload=payload, timeout=8)


def tg_edit_message(chat_id, message_id, text: str, reply_markup=None) -> dict:
    text = _with_notice_and_stamp(text)
    if not chat_id or not message_id:
        return tg_send_message(chat_id, text, reply_markup=reply_markup)
    payload = {
        "chat_id": chat_id,
        "message_id": int(message_id),
        "text": truncate_telegram_html(str(text or ""), max_len=4096),
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup is not None:
        payload["reply_markup"] = sanitize_inline_keyboard_markup(reply_markup)
    res = tg_api_call("editMessageText", payload=payload, timeout=8)
    if res.get("ok"):
        return res
    if int(res.get("error_code") or 0) == 429:
        return res
    desc = str(res.get("description") or "").lower()
    if "message is not modified" in desc:
        return {"ok": True, "not_modified": True}
    return tg_send_message(chat_id, text, reply_markup=reply_markup)


def tg_answer_callback(cb_id, text: str = "", show_alert: bool = False) -> dict:
    """Answer once. Telegram shows only the first answer, so a later alert waits for the next card."""
    if not cb_id:
        return {"ok": False}
    state = _TG_ADMIN_CB_TLS
    if state.answered_id == str(cb_id):
        if show_alert and text:
            state.notice = _strip_html_plain(str(text))[:300]
        return {"ok": True, "already_answered": True}
    state.answered_id = str(cb_id)
    return tg_api_call(
        "answerCallbackQuery",
        payload={
            "callback_query_id": str(cb_id),
            "text": _strip_html_plain(str(text or ""))[:200],
            "show_alert": bool(show_alert),
        },
        timeout=3,
    )


def ack_callback(cb: dict, cfg: dict = None, new_request: bool = False) -> None:
    """Stop the spinner right after the source and the sender are checked, before anything slow."""
    state, cb_id = _TG_ADMIN_CB_TLS, str(cb.get("id") or "")
    if new_request:
        state.answered_id = ""  # A worker thread keeps the marker of the press before.
    if not cb_id or state.answered_id == cb_id:
        return
    data = str(cb.get("data") or "")
    if not _callback_allowed(cb, cfg):
        tg_answer_callback(cb_id, "Không có quyền quản trị.", show_alert=True)
    elif data.startswith("cf:y:"):
        tg_answer_callback(cb_id, "Đang xử lý...")
    elif data.startswith(("d:bal:", "d:csv", "y:hlth", "y:qr:", "lm:home")):
        tg_answer_callback(cb_id, "Đang kiểm tra...")
    else:
        tg_answer_callback(cb_id)
    state.early_id = cb_id


def _callback_allowed(cb: dict, cfg: dict = None) -> bool:
    actor = str((cb.get("from") or {}).get("id") or "")
    chat = (cb.get("message") or {}).get("chat") or {}
    return bool(actor and str(chat.get("id") or "") == actor
                and str(chat.get("type") or "").lower() == "private" and _is_admin(actor, cfg))


def tg_send_document(chat_id, filename: str, file_bytes: bytes, caption: str = "", reply_markup=None) -> dict:
    payload = {"chat_id": chat_id}
    if caption:
        payload["caption"] = truncate_telegram_html(str(caption), max_len=1024)
        payload["parse_mode"] = "HTML"
    if reply_markup is not None:
        payload["reply_markup"] = sanitize_inline_keyboard_markup(reply_markup)
    files = {"document": (filename, file_bytes)}
    return tg_api_call("sendDocument", payload=payload, files=files, timeout=12)


def tg_send_photo(chat_id, photo_url: str, caption: str = "", reply_markup=None) -> dict:
    payload = {
        "chat_id": chat_id,
        "photo": photo_url,
        "parse_mode": "HTML",
    }
    if caption:
        payload["caption"] = truncate_telegram_html(str(caption), max_len=1024)
    if reply_markup is not None:
        payload["reply_markup"] = sanitize_inline_keyboard_markup(reply_markup)
    return tg_api_call("sendPhoto", payload=payload, timeout=8)


def tg_download_file_text(file_id: str) -> str:
    bot_token = _get_bot_token()
    if not bot_token or not file_id:
        return ""
    res = tg_api_call("getFile", payload={"file_id": str(file_id)}, timeout=8)
    if not res.get("ok"):
        return ""
    file_path = str((res.get("result") or {}).get("file_path") or "").strip()
    if not file_path:
        return ""
    dl_url = f"https://api.telegram.org/file/bot{bot_token}/{file_path}"
    try:
        r = pooled_get(dl_url, requests_mod=requests, timeout=DEFAULT_HTTP_TIMEOUT)
        if r.status_code == 200:
            return r.content.decode("utf-8", errors="replace")
    except Exception as exc:
        safe_err = str(exc).replace(bot_token, "[REDACTED]")
        safe_err = re.sub(r"/bot[0-9]{5,}:[A-Za-z0-9_-]{8,}/", "/bot[REDACTED]/", safe_err)
        logger.warning("[tg_download_file_text] err=%s", safe_err)
    return ""


def tg_send_force_reply(chat_id, action_tag: str, prompt_text: str, placeholder: str = "") -> dict:
    msg_text = f"<code>[#ACTION:{_esc(action_tag)}]</code>\n\n{prompt_text}"
    reply_markup = {
        "force_reply": True,
        "selective": True,
    }
    if placeholder:
        reply_markup["input_field_placeholder"] = str(placeholder)[:64]
    return tg_send_message(chat_id, msg_text, reply_markup=reply_markup)


def parse_force_reply_action(message: dict):
    if not isinstance(message, dict):
        return None
    reply_msg = message.get("reply_to_message")
    if not isinstance(reply_msg, dict):
        return None
    raw_text = str(reply_msg.get("text") or reply_msg.get("caption") or "")
    m = re.search(r"\[#ACTION:([^\]]+)\]", raw_text)
    if m:
        return m.group(1).strip().split(":")
    m_tkr = re.search(r"\[#TICKET_REPLY:#?([A-Za-z0-9_-]+)\]", raw_text, re.IGNORECASE)
    if m_tkr:
        return ["TICKET_REPLY", m_tkr.group(1).strip().upper()]
    return None


def build_support_ticket_alert_keyboard(ticket_code: str, site_base_url: str = "", cfg: dict = None) -> dict:
    """Build Admin Bot inline keyboard for a customer support ticket alert (callback_data <= 64 bytes)."""
    tcode = str(ticket_code or "").strip().lstrip("#").upper()
    reply_cb = _safe_cb("adm:tkr:", tcode)
    done_cb = _safe_cb("adm:tkd:", tcode)
    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
    inbox_base = _resolve_site_base_url(site_base_url, cfg=active_cfg) or "https://dth206.vercel.app"
    if inbox_base.startswith(("http://", "https://")):
        inbox_url = f"{inbox_base.rstrip('/')}/admin/inbox?ticket={urllib.parse.quote(tcode)}"
        inbox = {"text": "📥 Mở Hộp Thư Web", "url": inbox_url}
    else:
        inbox = {"text": "📥 Mở Hộp Thư Web", "callback_data": reply_cb}
    return keyboard([button("💬 Trả lời khách ngay", reply_cb)],
                    [button("🙋 Nhận phiếu", _safe_cb("adm:tkt:", tcode)), button("✅ Đã xử lý", done_cb)],
                    [inbox])


def handle_admin_ticket_done_callback(cb: dict, cfg: dict = None) -> dict:
    """Handle Admin Bot inline callback `adm:tkd:<ticket_code>` marking SupportTicket as CLOSED."""
    if not isinstance(cb, dict):
        return {"ok": False, "text": "Invalid callback"}

    cb_id = cb.get("id")
    cb_data = str(cb.get("data") or "").strip()
    from_id = str((cb.get("from") or {}).get("id") or "").strip()
    msg_obj = cb.get("message") or {}
    chat_id = (msg_obj.get("chat") or {}).get("id") or from_id
    msg_id = msg_obj.get("message_id")
    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()

    if not _is_admin(from_id, active_cfg) or (
        chat_id is not None and str(chat_id).strip() and not _is_admin(chat_id, active_cfg)
    ):
        if cb_id:
            tg_answer_callback(cb_id, "⚠️ Bạn không có quyền quản trị!", show_alert=True)
        return {"ok": False, "forbidden": True, "text": "Không có quyền thao tác."}

    ticket_code = cb_data.split("adm:tkd:", 1)[1].strip().lstrip("#").upper() if "adm:tkd:" in cb_data else ""
    if not ticket_code:
        if cb_id:
            tg_answer_callback(cb_id, "❌ Thiếu mã phiếu hỗ trợ.", show_alert=True)
        return {"ok": False, "text": "Thiếu mã phiếu hỗ trợ."}

    import models
    from sqlalchemy import func

    db = models.SessionLocal()
    try:
        ticket = (
            db.query(models.SupportTicket)
            .filter(func.upper(models.SupportTicket.ticket_code) == ticket_code)
            .first()
        )
        if ticket is None:
            if cb_id:
                tg_answer_callback(cb_id, f"❌ Không tìm thấy phiếu #{ticket_code}.", show_alert=True)
            return {"ok": False, "text": f"Không tìm thấy phiếu #{ticket_code}."}

        ticket.status = "CLOSED"
        ticket.updated_at = models.now_gmt7()
        db.commit()
    except Exception as exc:
        db.rollback()
        if cb_id:
            tg_answer_callback(cb_id, f"❌ Lỗi cập nhật phiếu: {exc}", show_alert=True)
        return {"ok": False, "text": str(exc)}
    finally:
        db.close()

    if cb_id:
        tg_answer_callback(cb_id, f"✅ Đã đánh dấu xử lý xong phiếu #{ticket_code}!", show_alert=False)
    if chat_id and msg_id:
        try:
            card, markup = _render_ticket_card(ticket_code)
            tg_edit_message(chat_id, msg_id, card, reply_markup=markup)
        except Exception:
            logger.exception("Ticket card refresh failed")
    return {"ok": True, "ticket_code": ticket_code, "status": "CLOSED"}


def _render_ticket_card(ticket_code: str) -> tuple[str, dict]:
    import models
    from services.telegram_admin_cards import ticket_card

    db = models.SessionLocal()
    try:
        return ticket_card(db, ticket_code)
    finally:
        db.close()


def _handle_ticket_card_callback(cb: dict) -> dict:
    """``adm:tkv:`` shows a ticket, ``adm:tkt:`` takes it. The first to press keeps it."""
    from services.telegram_admin_confirm import take

    _, action, ticket_code = str(cb.get("data") or "").split(":", 2)
    ticket_code = ticket_code.strip().lstrip("#").upper()
    message, actor, note, ok = cb.get("message") or {}, str(cb["from"]["id"]), "", True
    if action == "tkt":
        held = take(f"ticket:{ticket_code}", actor, _actor_name(cb))
        ok = held.holder_id == actor
        note = "🙋 <b>Bạn đang nhận phiếu này.</b>" if ok else f"⚠️ <b>{_esc(held.holder_name)} đã nhận trước.</b>"
    text, markup = _render_ticket_card(ticket_code)
    tg_edit_message(message["chat"]["id"], message.get("message_id"), f"{note}\n\n{text}" if note else text,
                    reply_markup=markup)
    return {"ok": ok, "ticket_code": ticket_code, "text": note, "html_text": text}


def notify_admin_support_ticket(
    ticket,
    message_body: str,
    *,
    username: str = "",
    first_name: str = "",
    created_new: bool = True,
    site_base_url: str = "",
    cfg: dict = None,
    chat_id=None,
) -> dict:
    """Immediately alert Admin Bot (`TELEGRAM_BOT_TOKEN`) whenever a customer opens/updates a SupportTicket."""
    try:
        if isinstance(ticket, dict):
            tcode = str(ticket.get("ticket_code") or "").strip().lstrip("#").upper()
            src_raw = str(ticket.get("source") or "web").strip().lower()
            zalo_val = str(ticket.get("zalo_phone") or "").strip()
            ord_code = str(ticket.get("order_code") or "").strip().upper()
            tg_cid = str(ticket.get("telegram_chat_id") or "").strip()
        else:
            tcode = str(getattr(ticket, "ticket_code", "") or "").strip().lstrip("#").upper()
            src_raw = str(getattr(ticket, "source", "web") or "web").strip().lower()
            zalo_val = str(getattr(ticket, "zalo_phone", "") or "").strip()
            ord_code = str(getattr(ticket, "order_code", "") or "").strip().upper()
            tg_cid = str(getattr(ticket, "telegram_chat_id", "") or "").strip()

        if not tcode:
            return {"ok": False, "detail": "missing_ticket_code", "ticket_code": ""}

        active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
        src_label = "Telegram (@huonglyai_bot)" if src_raw == "telegram" else "Web"
        clean_user = str(username or "").strip().lstrip("@")
        clean_first = str(first_name or "").strip()
        user_disp = f"@{clean_user}" if clean_user else (clean_first or ("Khách Telegram" if src_raw == "telegram" else "Khách Web"))
        zalo_disp = zalo_val or "Chưa có"
        body_preview = str(message_body or "").strip()[:1000] or "(Trống)"
        tag_hint = "Phiếu mới" if created_new else "Tin nhắn tiếp theo"

        lines = [
            f"📩 <b>[HỖ TRỢ KHÁCH HÀNG #{_esc(tcode)}]</b> ({_esc(tag_hint)})",
            "━━━━━━━━━━━━━━━━━━",
            f"• Nguồn: <b>{_esc(src_label)}</b>",
            f"• SĐT Zalo: <code>{_esc(zalo_disp)}</code>",
        ]
        from services.telegram_admin_cards import alerts_go_to_group
        if not alerts_go_to_group(chat_id):
            lines.append(f"• Tài khoản: <b>{_esc(user_disp)}</b>")
        if tg_cid:
            lines.append(f"• Tele Chat ID: <code>{_esc(tg_cid)}</code>")
        if ord_code:
            lines.append(f"• Mã đơn: <code>#{_esc(ord_code)}</code>")
        lines.append(f"• Nội dung:\n<blockquote>{_esc(body_preview)}</blockquote>")
        lines.append(f"🕒 {when(time.time())}\n➡️ Khách đang chờ trả lời.")
        alert_text = "\n".join(lines)
        kb = build_support_ticket_alert_keyboard(tcode, site_base_url=site_base_url, cfg=active_cfg)

        from services.telegram_bot import send_telegram_msg

        target_chat = chat_id
        if target_chat is None:
            raw_admin_env = str(os.getenv("TELEGRAM_ADMIN_CHAT_ID") or "").strip()
            if "," in raw_admin_env:
                first_part = next((p.strip() for p in raw_admin_env.split(",") if p.strip()), "")
                if first_part:
                    target_chat = first_part

        try:
            if target_chat is not None:
                ok, detail = send_telegram_msg(alert_text, reply_markup=kb, chat_id=target_chat)
            else:
                ok, detail = send_telegram_msg(alert_text, reply_markup=kb)
        except TypeError:
            try:
                ok, detail = send_telegram_msg(alert_text, reply_markup=kb)
            except TypeError:
                ok, detail = send_telegram_msg(alert_text)
        return {
            "ok": bool(ok),
            "detail": str(detail or ""),
            "ticket_code": tcode,
            "reply_markup": kb,
        }
    except Exception as exc:
        logger.warning("[notify_admin_support_ticket warning] %s", exc)
        return {"ok": False, "detail": str(exc), "ticket_code": ""}


def handle_admin_ticket_reply_callback(cb: dict, cfg: dict = None, site_base_url: str = "") -> dict:
    """Handle Admin Bot inline callback `adm:tkr:<ticket_code>` by sending a ForceReply prompt."""
    if not isinstance(cb, dict):
        return {"ok": False, "text": "Invalid callback"}

    cb_id = cb.get("id")
    cb_data = str(cb.get("data") or "").strip()
    from_id = str((cb.get("from") or {}).get("id") or "").strip()
    msg_obj = cb.get("message") or {}
    chat_id = (msg_obj.get("chat") or {}).get("id") or from_id
    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()

    if not _is_admin(from_id, active_cfg) or (
        chat_id is not None and str(chat_id).strip() and not _is_admin(chat_id, active_cfg)
    ):
        if cb_id:
            tg_answer_callback(cb_id, "⚠️ Bạn không có quyền quản trị!", show_alert=True)
        return {"ok": False, "forbidden": True, "text": "Không có quyền thao tác."}

    ticket_code = cb_data.split("adm:tkr:", 1)[1].strip().lstrip("#").upper() if "adm:tkr:" in cb_data else ""
    if not ticket_code:
        if cb_id:
            tg_answer_callback(cb_id, "❌ Thiếu mã phiếu hỗ trợ.", show_alert=True)
        return {"ok": False, "text": "Thiếu mã phiếu hỗ trợ."}

    import models
    from sqlalchemy import func

    db = models.SessionLocal()
    try:
        ticket = (
            db.query(models.SupportTicket)
            .filter(func.upper(models.SupportTicket.ticket_code) == ticket_code)
            .first()
        )
        if ticket is None:
            if cb_id:
                tg_answer_callback(cb_id, f"❌ Không tìm thấy phiếu #{ticket_code}.", show_alert=True)
            return {"ok": False, "text": f"Không tìm thấy phiếu hỗ trợ #{ticket_code}."}

        latest_cust = (
            db.query(models.SupportMessage)
            .filter(
                models.SupportMessage.ticket_id == ticket.id,
                models.SupportMessage.sender == "customer",
            )
            .order_by(models.SupportMessage.created_at.desc(), models.SupportMessage.id.desc())
            .first()
        )
        saved_code = str(ticket.ticket_code or ticket_code).upper()
        ticket_id = ticket.id
        src_label = "Telegram (@huonglyai_bot)" if str(ticket.source or "").lower() == "telegram" else "Web"
        zalo_disp = str(ticket.zalo_phone or "").strip() or "Chưa có"
        ord_disp = str(ticket.order_code or "").strip()
        preview_body = str((latest_cust.body if latest_cust else ticket.subject) or "(Trống)").strip()[:350]
    except Exception as exc:
        db.rollback()
        logger.warning("[handle_admin_ticket_reply_callback error] %s", exc)
        if cb_id:
            tg_answer_callback(cb_id, "❌ Lỗi tải thông tin phiếu.", show_alert=True)
        return {"ok": False, "text": f"Lỗi tải thông tin phiếu #{ticket_code}."}
    finally:
        db.close()

    if cb_id:
        tg_answer_callback(cb_id, f"💬 Nhập nội dung trả lời cho #{saved_code}")

    ord_line = f" | Đơn: <code>#{_esc(ord_disp)}</code>" if ord_disp else ""
    prompt_text = (
        f"<code>[#TICKET_REPLY:{_esc(saved_code)}]</code>\n\n"
        f"💬 <b>TRẢ LỜI KHÁCH HÀNG — PHIẾU #{_esc(saved_code)}</b>\n"
        f"• Nguồn: <b>{_esc(src_label)}</b> | Zalo: <code>{_esc(zalo_disp)}</code>{ord_line}\n"
        f"• Tin khách gần nhất:\n<blockquote>{_esc(preview_body)}</blockquote>\n"
        f"👉 <b>Reply trực tiếp</b> tin nhắn này để gửi câu trả lời ngay cho khách!"
    )
    force_markup = {
        "force_reply": True,
        "selective": True,
        "input_field_placeholder": f"Nhập câu trả lời cho #{saved_code}..."[:64],
    }
    send_res = tg_send_message(chat_id, prompt_text, reply_markup=force_markup)
    return {
        "ok": True,
        "action": "ticket_reply_prompted",
        "ticket_code": saved_code,
        "ticket_id": ticket_id,
        "text": f"💬 Đã mở khung trả lời phiếu #{saved_code}.",
        "send_result": send_res,
    }


def _action_admin_reply_support_ticket(ticket_code: str, reply_text: str, chat_id) -> dict:
    """Save Admin's Telegram ForceReply answer to SupportTicket and push directly to customer bot."""
    code = str(ticket_code or "").strip().lstrip("#").upper()
    clean_body = str(reply_text or "").strip()[:2000]
    if not code:
        tg_send_message(chat_id, "❌ Thiếu mã phiếu hỗ trợ để trả lời.")
        return {"ok": False, "error": "missing_ticket_code"}
    if not clean_body:
        tg_send_message(chat_id, f"❌ Nội dung trả lời cho phiếu <code>#{_esc(code)}</code> không được để trống.")
        return {"ok": False, "error": "empty_reply"}

    import models
    from sqlalchemy import func
    from utils import now_gmt7

    db = models.SessionLocal()
    try:
        ticket = (
            db.query(models.SupportTicket)
            .filter(func.upper(models.SupportTicket.ticket_code) == code)
            .first()
        )
        if ticket is None:
            tg_send_message(chat_id, f"❌ Không tìm thấy phiếu hỗ trợ <code>#{_esc(code)}</code>.")
            return {"ok": False, "error": "ticket_not_found", "ticket_code": code}

        now_dt = now_gmt7()
        msg = models.SupportMessage(
            ticket_id=ticket.id,
            sender="admin",
            body=clean_body,
            created_at=now_dt,
        )
        db.add(msg)
        ticket.status = "ANSWERED"
        ticket.updated_at = now_dt
        db.commit()
        db.refresh(ticket)
        db.refresh(msg)

        saved_code = str(ticket.ticket_code or code).upper()
        ticket_id = ticket.id
        tg_chat_id = str(ticket.telegram_chat_id or "").strip()
        msg_id = msg.id
    except Exception as exc:
        db.rollback()
        logger.warning("[_action_admin_reply_support_ticket error] %s", exc)
        tg_send_message(chat_id, f"❌ Không thể lưu phản hồi phiếu <code>#{_esc(code)}</code>: {_esc(exc)}")
        return {"ok": False, "error": str(exc), "ticket_code": code}
    finally:
        db.close()

    telegram_pushed = False
    telegram_err = ""
    if tg_chat_id:
        try:
            from services.telegram_customer_service import send_customer_message
            tg_txt = (
                f"💬 <b>Phản hồi từ Admin DTHub (Phiếu #{_esc(saved_code)})</b>\n"
                f"{_esc(clean_body)}"
            )
            support_end_kb = {
                "inline_keyboard": [
                    [{"text": "✅ Kết thúc hỗ trợ / Về Menu", "callback_data": "support:end"}],
                ]
            }
            try:
                telegram_pushed, telegram_err = send_customer_message(
                    tg_chat_id,
                    tg_txt,
                    reply_markup=support_end_kb,
                )
            except TypeError:
                telegram_pushed, telegram_err = send_customer_message(tg_chat_id, tg_txt)
        except Exception as exc:
            telegram_err = str(exc)

    if tg_chat_id:
        delivery_line = (
            "📨 Đã đẩy thẳng câu trả lời về Telegram <b>@huonglyai_bot</b> của khách!"
            if telegram_pushed
            else f"⚠️ Đã lưu Hộp Thư Web nhưng đẩy Telegram chưa thành công ({_esc(telegram_err or 'offline')})."
        )
    else:
        delivery_line = "🌐 Đã lưu phản hồi vào Hộp Thư Web (khách tra cứu theo mã phiếu)."

    confirm_kb = build_support_ticket_alert_keyboard(saved_code)
    tg_send_message(
        chat_id,
        f"✅ <b>Đã trả lời phiếu #{_esc(saved_code)}</b> (Trạng thái: <b>ANSWERED</b>)\n"
        f"• Nội dung đã gửi:\n<blockquote>{_esc(clean_body[:600])}</blockquote>\n"
        f"{delivery_line}",
        reply_markup=confirm_kb,
    )
    return {
        "ok": True,
        "action": "ticket_replied",
        "ticket_code": saved_code,
        "ticket_id": ticket_id,
        "message_id": msg_id,
        "status": "ANSWERED",
        "telegram_pushed": bool(telegram_pushed),
        "telegram_error": str(telegram_err or ""),
    }


# ==============================================================================
# WEBHOOK & BOT COMMANDS REGISTRATION
# ==============================================================================

def _normalize_webhook_base_url(base_url: str) -> tuple[str, bool]:
    raw = str(base_url or "").strip().rstrip("/")
    if not raw:
        return "", False
    if not raw.startswith(("http://", "https://")):
        is_local = raw.startswith(("localhost", "127.0.0.1"))
        raw = f"http://{raw}" if is_local else f"https://{raw}"
    parsed = urllib.parse.urlparse(raw)
    host_only = (parsed.hostname or "").lower()
    is_local = host_only in ("localhost", "127.0.0.1", "0.0.0.0")
    if parsed.scheme == "http" and not is_local:
        raw = "https://" + raw[len("http://"):]
    return raw.rstrip("/"), is_local


def setup_telegram_webhook_and_commands(base_url: str, cfg: dict = None) -> dict:
    bot_token = _get_bot_token()
    if not bot_token:
        return {
            "ok": False,
            "success": False,
            "msg": "Chưa cấu hình biến môi trường TELEGRAM_BOT_TOKEN.",
        }

    base, is_local = _normalize_webhook_base_url(base_url)
    if not base:
        return {
            "ok": False,
            "success": False,
            "msg": "Thiếu domain / base_url hợp lệ để đăng ký Webhook.",
        }

    webhook_url = f"{base}/api/telegram/webhook"
    secret_token = get_telegram_webhook_secret(bot_token)
    from services.telegram_env_migration import migration_enabled, expected_url, env_secret, mark_switched
    migrating = migration_enabled()
    strict_env = str(os.environ.get("DTH_TELEGRAM_ENV_ONLY") or "").lower() in ("1", "true", "yes")
    if migrating or strict_env:
        from services.telegram_bot import get_allowed_telegram_admin_ids
        existing_ids = get_allowed_telegram_admin_ids(cfg if isinstance(cfg, dict) else _get_cfg())
        env_ids = {item.strip() for key in ("ADMIN_TELEGRAM_CHAT_ID","TELEGRAM_ADMIN_CHAT_ID","ADMIN_TELEGRAM_IDS")
                   for item in str(os.getenv(key) or "").split(",") if re.fullmatch(r"[1-9][0-9]{0,18}", item.strip())}
        secret_token = env_secret("admin")
        if not secret_token or not env_secret("customer") or webhook_url != expected_url("admin") or not env_ids or not existing_ids.issubset(env_ids):
            return {"ok": False, "success": False, "msg": "Thiếu ENV/URL/whitelist hợp lệ; chưa thay đổi webhook."}

    wh_res = tg_api_call(
        "setWebhook",
        payload={
            "url": webhook_url,
            "secret_token": secret_token,
            "allowed_updates": ["message", "callback_query"],
            "drop_pending_updates": False if (migrating or strict_env) else True,
        },
        timeout=10,
    )
    if not wh_res.get("ok"):
        desc = "Telegram chưa xác nhận webhook ENV." if (migrating or strict_env) else str(wh_res.get("description") or "Telegram từ chối setWebhook")
        if is_local:
            desc += " (Lưu ý: Telegram yêu cầu domain HTTPS công khai, không hỗ trợ localhost)"
        return {
            "ok": False,
            "success": False,
            "webhook_url": webhook_url,
            "msg": f"Đăng ký Webhook thất bại: {desc}",
        }

    if migrating or strict_env:
        info = tg_api_call("getWebhookInfo", timeout=5)
        if not info.get("ok") or (info.get("result") or {}).get("url") != webhook_url:
            return {"ok": False, "success": False, "msg": "Chưa xác minh URL webhook ENV."}
        if migrating and not mark_switched("admin", webhook_url):
            return {"ok": False, "success": False, "msg": "Chưa lưu marker; giữ chế độ tương thích."}

    commands_list = [
        {"command": "admin", "description": "Bảng Điều Khiển Executive Admin"},
        {"command": "start", "description": "Menu chính / Tổng quan nhanh"},
        {"command": "tim", "description": "Tìm đơn theo mã, Zalo, UID"},
        {"command": "stats", "description": "Doanh thu, lãi ròng & tỷ trọng"},
        {"command": "ai", "description": "Trợ lý AI: doanh thu, đơn lỗi, lịch sử Zalo"},
        {"command": "ops", "description": "Vận hành hôm nay: đơn, LUMI, token AI"},
        {"command": "qua", "description": "Tặng quà LUMI: /qua, hoặc /qua SĐT"},
        {"command": "report", "description": "Báo cáo điều hành ngày (Brief)"},
        {"command": "kpi", "description": "Xuất thẻ ảnh KPI 1080x1350"},
        {"command": "orders", "description": "Quản lý đơn hàng 6 mảng"},
        {"command": "unmatched", "description": "Duyệt dòng tiền chưa khớp đơn"},
        {"command": "services", "description": "Bật/tắt dịch vụ & bảng giá"},
        {"command": "vouchers", "description": "Quản lý & tạo mã hoàn tiền"},
        {"command": "delvoucher", "description": "Xóa mã hoàn tiền (/delvoucher MÃ)"},
        {"command": "bank", "description": "Quét giao dịch ngân hàng ngay"},
        {"command": "export", "description": "Xuất file CSV toàn bộ đơn hàng"},
        {"command": "popup", "description": "Quản lý popup thông báo web"},
        {"command": "broadcast", "description": "Phát thông báo tới khách hàng"},
        {"command": "shopadmin", "description": "Kho Tài Khoản Số, Ví Bot & USDT"},
        {"command": "system", "description": "Hệ thống, Webhook & sao lưu"},
    ]
    cmd_res = tg_api_call("setMyCommands", payload={"commands": commands_list}, timeout=8)
    commands_set = bool(cmd_res.get("ok"))

    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
    tg_block = active_cfg.setdefault("telegram", {})
    tg_block["webhook_url"] = webhook_url
    tg_block["webhook_secret_enabled"] = True
    try:
        import models
        tg_block["webhook_updated_at"] = models.format_datetime_vn(models.now_gmt7())
    except Exception:
        import models as _models_ts
        tg_block["webhook_updated_at"] = _models_ts.now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
    _save_cfg(active_cfg, sync_github=False)

    bot_username = ""
    try:
        from services.telegram_bot import get_telegram_bot_username
        bot_username = get_telegram_bot_username() or ""
    except Exception:
        pass

    return {
        "ok": True,
        "success": True,
        "webhook_url": webhook_url,
        "secret_active": True,
        "migration_complete": bool(migrating),
        "commands_set": commands_set,
        "bot_username": bot_username,
        "msg": f"Đã kích hoạt Webhook ({webhook_url}) & đồng bộ menu lệnh thành công!",
    }


def get_telegram_webhook_status(current_base_url: str = "", cfg: dict = None) -> dict:
    bot_token = _get_bot_token()
    if not bot_token:
        return {
            "ok": True,
            "token_configured": False,
            "active": False,
            "msg": "Chưa cấu hình TELEGRAM_BOT_TOKEN",
        }

    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
    tg = active_cfg.get("telegram") if isinstance(active_cfg.get("telegram"), dict) else {}

    info_res = tg_api_call("getWebhookInfo", payload={}, timeout=6)
    info = info_res.get("result") if isinstance(info_res.get("result"), dict) else {}
    url = str(info.get("url") or "").strip()

    expected_url = ""
    if current_base_url:
        norm_base, _ = _normalize_webhook_base_url(current_base_url)
        if norm_base:
            expected_url = f"{norm_base}/api/telegram/webhook"
    elif tg.get("webhook_url"):
        expected_url = str(tg.get("webhook_url") or "").strip()

    bot_username = ""
    try:
        from services.telegram_bot import get_telegram_bot_username
        bot_username = get_telegram_bot_username() or ""
    except Exception:
        pass

    secret_active = bool(compute_telegram_webhook_secret(bot_token))

    return {
        "ok": True,
        "token_configured": True,
        "active": bool(url),
        "webhook_url": url,
        "expected_url": expected_url,
        "matches_current_host": bool(url and expected_url and url == expected_url),
        "pending_update_count": int(info.get("pending_update_count") or 0),
        "last_error_message": str(info.get("last_error_message") or ""),
        "secret_active": secret_active,
        "bot_username": bot_username,
        "updated_at": str(tg.get("webhook_updated_at") or ""),
    }


# ==============================================================================
# INLINE KEYBOARDS FOR ALERTS
# ==============================================================================

def build_order_alert_keyboard(order_id: str, service_type: str = "", status: str = "", is_gift: bool = False) -> dict:
    from services.telegram_admin_cards import order_keyboard

    return order_keyboard(str(order_id or "").strip().upper()[:32], str(service_type or "").strip().lower(), status)


def build_unmatched_alert_keyboard(trans_id: str) -> dict:
    tid = str(trans_id or "").strip()
    return {
        "inline_keyboard": [
            [
                {"text": "🔗 Gán Vào Mã Đơn", "callback_data": _safe_cb("u:m:", tid[:48])},
                {"text": "⚠️ DS Dòng Tiền Lệch", "callback_data": "d:unm"},
            ]
        ]
    }


def build_low_balance_keyboard(partner: str = "autonhanh", order_id: str = "") -> dict:
    pkey = str(partner or "autonhanh").strip().lower()[:12] or "autonhanh"
    oid = str(order_id or "").strip().upper()[:32]
    rows = []
    if oid:
        rows.append([
            {"text": "🚀 Đẩy Lại Đơn Ngay", "callback_data": _safe_cb("o:rt:", oid)},
            {"text": "📋 Chi Tiết Đơn", "callback_data": _safe_cb("o:v:", oid)},
        ])
    rows.append([
        {"text": "🚀 Đẩy lại toàn bộ đơn đang chờ vốn", "callback_data": _safe_cb("d:rall:", pkey)},
    ])
    rows.append([
        {"text": "🔄 Kiểm tra lại số dư ngay", "callback_data": _safe_cb("d:bal:", pkey)},
        {"text": "🏠 Menu Admin", "callback_data": "m:home"},
    ])
    return {"inline_keyboard": rows}


def _action_retry_pending_partner_orders(partner: str = "autonhanh") -> tuple[bool, str, dict]:
    """Quét và đẩy bù hàng loạt các đơn đã thanh toán / lỗi thiếu vốn của đối tác tương ứng (atomic lock)."""
    import models
    from services.fulfillment import fulfill_single_order

    pkey = str(partner or "autonhanh").strip().lower()
    target_services = ("mxh",) if pkey == "tangtim" else ("chungsuc", "hotlike")
    partner_title = "TangTim MXH" if pkey == "tangtim" else "AutoNhanh"

    db = models.SessionLocal()
    candidates = []
    try:
        rows = (
            db.query(models.Order)
            .filter(
                models.Order.service_type.in_(list(target_services)),
                models.Order.status.in_(["PAID", "FAILED", "MANUAL_REVIEW"]),
            )
            .order_by(models.Order.created_at.asc())
            .limit(30)
            .all()
        )
        for o in rows:
            from routes.admin import admin_order_has_payment, admin_order_has_provider
            if not admin_order_has_payment(o) or admin_order_has_provider(o):
                continue
            if models.is_gift_order(db, o) and str(o.partner_status or "").upper() == "GIFT_READY":
                continue
            candidates.append(o.to_dict())
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()

    kb = {
        "inline_keyboard": [
            [
                {"text": "🔄 Kiểm tra lại số dư", "callback_data": _safe_cb("d:bal:", pkey[:12])},
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ]
        ]
    }

    if not candidates:
        return True, f"ℹ️ Hiện không có đơn <b>{_esc(partner_title)}</b> nào đang chờ vốn để đẩy lại.", kb

    succeeded = []
    failed = []
    for od in candidates:
        oid = str(od.get("order_id") or "")
        try:
            res = fulfill_single_order(oid, force=False, notify_fail=False)
            if res.get("ok"):
                if not res.get("skipped"):
                    succeeded.append(oid)
            else:
                failed.append((oid, str(res.get("error") or "Thất bại")[:80]))
        except Exception as exc:
            failed.append((oid, str(exc)[:80]))

    lines = [
        f"🚀 <b>KẾT QUẢ ĐẨY BÙ ĐƠN CHỜ VỐN ({_esc(partner_title)})</b>",
        f"• Tổng đơn quét: <b>{len(candidates)}</b>",
        f"• Thành công: <b>{len(succeeded)}</b>" + (f" ({', '.join(_esc(s) for s in succeeded[:8])}" + (f" +{len(succeeded) - 8} đơn khác" if len(succeeded) > 8 else "") + ")" if succeeded else ""),
        f"• Còn lỗi: <b>{len(failed)}</b>",
    ]
    for fid, ferr in failed[:5]:
        lines.append(f"  ❌ <code>{_esc(fid)}</code>: {_esc(ferr)}")
    return len(succeeded) > 0, "\n".join(lines), kb


# ==============================================================================
# DATA HELPERS (DB-FIRST + CONFIG SYNC)
# ==============================================================================

def _to_vn_dt(dt_val):
    if dt_val is None:
        return None
    import models
    if dt_val.tzinfo is None:
        return dt_val.replace(tzinfo=models.VN_TZ)
    return dt_val.astimezone(models.VN_TZ)


def _get_locket_tokens_list(cfg: dict = None) -> list:
    tokens = []
    seen = set()

    def _add_lines(raw_items):
        for item in raw_items or []:
            s = str(item or "").strip()
            if s and not s.startswith("#") and s not in seen:
                seen.add(s)
                tokens.append(s)

    try:
        import models
        db = models.SessionLocal()
        try:
            row = db.query(models.AppConfig).filter_by(key="locket_tokens").first()
            if row and row.value:
                parsed = json.loads(row.value)
                if isinstance(parsed, list):
                    _add_lines(parsed)
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        finally:
            db.close()
    except Exception:
        pass

    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
    cfg_toks = active_cfg.get("locket_tokens")
    if isinstance(cfg_toks, list):
        _add_lines(cfg_toks)
    elif isinstance(cfg_toks, str):
        _add_lines(cfg_toks.splitlines())

    tokens_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tokens.txt")
    if os.path.exists(tokens_file):
        try:
            with open(tokens_file, "r", encoding="utf-8", errors="replace") as f:
                _add_lines(f.read().splitlines())
        except Exception:
            pass
    return tokens


def _save_locket_tokens_list(new_tokens: list) -> tuple[int, int]:
    existing = _get_locket_tokens_list()
    seen = set(existing)
    added = 0
    merged = list(existing)
    for raw in new_tokens or []:
        t = str(raw or "").strip()
        if not t or t.startswith("#"):
            continue
        if t not in seen:
            seen.add(t)
            merged.append(t)
            added += 1

    try:
        import models
        db = models.SessionLocal()
        try:
            payload = json.dumps(merged, ensure_ascii=False)
            row = db.query(models.AppConfig).filter_by(key="locket_tokens").first()
            if row:
                row.value = payload
            else:
                db.add(models.AppConfig(key="locket_tokens", value=payload))
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
            raise
        finally:
            db.close()
    except Exception as exc:
        logger.warning("[_save_locket_tokens_list DB] %s", exc)

    cfg = _get_cfg()
    cfg["locket_tokens"] = merged
    _save_cfg(cfg, sync_github=False)

    if os.getenv("VERCEL") != "1":
        tokens_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tokens.txt")
        try:
            with open(tokens_file, "w", encoding="utf-8") as f:
                f.write("\n".join(merged) + ("\n" if merged else ""))
        except Exception:
            pass
    return added, len(merged)


def _toggle_service_flag(key: str, new_state: bool = None) -> tuple[bool, bool, str]:
    try:
        from routes import admin as admin_routes
        fn = getattr(admin_routes, "toggle_service_flag_core", None)
        if callable(fn):
            res = fn(key, new_state)
            if isinstance(res, dict):
                return bool(res.get("ok", True)), bool(res.get("enabled")), str(res.get("msg") or "")
    except Exception:
        pass

    import models
    norm_key = str(key or "").strip().lower()
    if norm_key not in ("chungsuc", "hotlike", "locket", "mxh", "premium"):
        return False, True, f"Dịch vụ không hợp lệ: {norm_key}"

    cfg = _get_cfg()
    se = cfg.setdefault("services_enabled", {})
    current = se.get(norm_key, True) is not False

    db = models.SessionLocal()
    try:
        row = db.query(models.ServiceConfig).filter_by(service_key=norm_key).first()
        if row:
            current = bool(row.is_active)
        target_state = (not current) if new_state is None else bool(new_state)
        if not row:
            row = models.ServiceConfig(service_key=norm_key)
            db.add(row)
        row.is_active = target_state
        row.status_state = "OPERATIONAL" if target_state else "MAINTENANCE"
        row.reopen_at = None
        db.commit()
    except Exception as exc:
        db.rollback()
        return False, current, str(exc)
    finally:
        db.close()

    se[norm_key] = target_state
    if norm_key == "premium":
        cfg["market_enabled"] = target_state
        try:
            import app as app_mod
            app_mod._persist_premium_state_to_db(market_enabled=target_state)
        except Exception:
            pass
    _save_cfg(cfg, sync_github=False)
    _clear_status_cache()
    state_label = "ĐANG BẬT 🟢" if target_state else "ĐÃ TẮT 🔴"
    return True, target_state, f"Đã chuyển {_SERVICE_LABELS.get(norm_key, norm_key)} sang {state_label}"


def _manual_match_transaction(tid_or_prefix: str, order_id: str) -> tuple[bool, str]:
    tid = str(tid_or_prefix or "").strip()
    oid = str(order_id or "").strip().upper()
    if not tid or not oid:
        return False, "Thiếu mã giao dịch hoặc mã đơn hàng."

    import models
    # Resolve full trans_id if truncated in callback_data
    db = models.SessionLocal()
    try:
        unm = db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).first()
        if not unm and len(tid) >= 8:
            unm = (
                db.query(models.UnmatchedTransaction)
                .filter(models.UnmatchedTransaction.trans_id.like(f"{tid}%"))
                .order_by(models.UnmatchedTransaction.trans_time.desc())
                .first()
            )
        if unm:
            tid = unm.trans_id
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()

    try:
        from routes import admin as admin_routes
        fn = getattr(admin_routes, "manual_match_transaction_core", None)
        if callable(fn):
            res = fn(tid, oid)
            if isinstance(res, tuple):
                payload, sc = res
                ok = bool(payload.get("ok")) and int(sc) < 400
                return ok, str(payload.get("msg") or payload.get("error") or "")
            if isinstance(res, dict):
                return bool(res.get("ok")), str(res.get("msg") or res.get("error") or "")
    except Exception:
        pass

    from services.bank import reconcile_manual_unmatched_transaction
    payload, sc = reconcile_manual_unmatched_transaction(tid, oid)
    ok = bool(payload.get("ok")) and int(sc) < 400
    return ok, str(payload.get("msg") or payload.get("error") or "")


def _build_orders_csv_bytes() -> bytes:
    try:
        from routes import admin as admin_routes
        fn = getattr(admin_routes, "build_orders_csv_bytes", None)
        if callable(fn):
            raw = fn()
            if isinstance(raw, (bytes, bytearray)):
                return bytes(raw)
    except Exception:
        pass

    import models
    db = models.SessionLocal()
    try:
        orders = db.query(models.Order).order_by(models.Order.created_at.desc()).all()
        output = io.StringIO()
        writer = csv.writer(output, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        writer.writerow(["Mã Đơn", "Dịch Vụ", "Tên Gói", "Số Tiền", "Trạng Thái", "Zalo", "Đích/Username/Code", "Mã GD Bank", "Thời Gian"])
        for o in orders:
            writer.writerow([
                o.order_id,
                o.service_type,
                o.package_name or "",
                o.amount or 0,
                o.status or "",
                o.zalo or "",
                o.username or o.code or o.uid or o.link or o.target or "",
                o.bank_trans_id or "",
                models.format_datetime_vn(o.created_at) or "",
            ])
        return output.getvalue().encode("utf-8-sig")
    finally:
        db.close()


def _sync_order_json_mirror(order_id: str, updates: dict):
    try:
        import app as app_mod
        orders = app_mod.load_orders()
        if order_id in orders and isinstance(orders[order_id], dict):
            orders[order_id].update(updates)
            app_mod.save_orders(orders, sync_github=False)
    except Exception:
        pass


def _load_premium_services_live(cfg: dict = None) -> dict:
    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
    fallback = active_cfg.get("premium_services") if isinstance(active_cfg.get("premium_services"), dict) else {}
    try:
        import app as app_mod
        res = app_mod._load_premium_services_from_db(fallback)
        if isinstance(res, dict):
            return res
    except Exception:
        pass
    return dict(fallback)


def _save_premium_services_live(services: dict, cfg: dict = None):
    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
    active_cfg["premium_services"] = services
    try:
        import app as app_mod
        app_mod._persist_premium_state_to_db(premium_services=services)
    except Exception:
        pass
    _save_cfg(active_cfg, sync_github=False)
    _clear_status_cache()


# ==============================================================================
# HOME SCREEN
# ==============================================================================

def _render_home_screen(cfg: dict = None, site_base_url: str = "") -> tuple[str, dict]:
    import models
    from services.telegram_admin_lumi import lumi_lines
    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
    base_url = _resolve_site_base_url(site_base_url, active_cfg)

    usdt_pending = 0
    shop_stock_avail = 0
    preorders_pending = 0
    db = models.SessionLocal()
    try:
        profit_info = models.get_profit_summary(db)
        today_blk = profit_info.get("today") or {}
        today_rev = int(today_blk.get("revenue") or 0)
        pending_cnt = db.query(models.Order).filter(models.Order.status == "PENDING").count()
        running_cnt = db.query(models.Order).filter(models.Order.status.in_(["PAID", "PROCESSING"])).count()
        failed_cnt = db.query(models.Order).filter(models.Order.status == "FAILED").count()
        unmatched_cnt = db.query(models.UnmatchedTransaction).filter(models.UnmatchedTransaction.status == "PENDING").count()
        try:
            if hasattr(models, "TelegramWalletTx"):
                usdt_pending = (
                    db.query(models.TelegramWalletTx)
                    .filter(
                        models.TelegramWalletTx.tx_type == "deposit_usdt",
                        models.TelegramWalletTx.status == "pending",
                    )
                    .count()
                )
            if hasattr(models, "DigitalStockItem"):
                shop_stock_avail = (
                    db.query(models.DigitalStockItem)
                    .filter(models.DigitalStockItem.status == "available")
                    .count()
                )
            if hasattr(models, "DigitalPreOrder"):
                preorders_pending = (
                    db.query(models.DigitalPreOrder)
                    .filter(models.DigitalPreOrder.status == "preorder_pending")
                    .count()
                )
        except Exception:
            pass
    finally:
        db.close()

    alert_total = failed_cnt + unmatched_cnt + usdt_pending
    pulse_badge = "🟢 <b>Ổn định</b>" if alert_total == 0 else f"🟠 <b>Cần xử lý ({alert_total})</b>"
    now_str = when(models.now_gmt7())
    lines = [
        "🎛 <b>DTH EXECUTIVE ADMIN CONSOLE</b>",
        f"🕒 <i>{_esc(now_str)}</i> • {pulse_badge}",
        "<blockquote>"
        f"💰 Doanh thu hôm nay: <b>{_esc(_fmt_vnd(today_rev))}</b>\n"
        f"📈 Lãi ròng hôm nay: {_fmt_profit(today_blk)}\n"
        f"⏳ Chờ TT: <b>{pending_cnt}</b> • ⚙️ Chạy: <b>{running_cnt}</b> • ❌ Lỗi: <b>{failed_cnt}</b>\n"
        f"⚠️ Chưa khớp Bank: <b>{unmatched_cnt}</b> • 💛 USDT chờ: <b>{usdt_pending}</b>\n"
        f"🏪 Kho số sẵn: <b>{shop_stock_avail:,}</b> • Đặt trước: <b>{preorders_pending}</b>"
        "</blockquote>",
        *lumi_lines(),
        "💡 <i>Gõ nhanh:</i> <code>/tim MÃ</code> • <code>/ops</code> • <code>/report</code> • <code>/kpi</code> • <code>/bank</code> • <code>/ai</code>",
    ]

    rows = []
    if base_url.startswith("https://"):
        rows.append([{"text": "🖥 Mở Web Admin Trong Tele", "web_app": {"url": f"{base_url}/admin"}}])
    elif base_url.startswith("http://"):
        rows.append([{"text": "🖥 Mở Web Admin Trong Tele", "url": f"{base_url}/admin"}])

    unm_lbl = f" ({unmatched_cnt})" if unmatched_cnt > 0 else ""
    usdt_lbl = f" ({usdt_pending})" if usdt_pending > 0 else ""
    rows.extend([
        [
            {"text": f"📊 Tổng Quan{unm_lbl}", "callback_data": "m:dash"},
            {"text": "📦 Quản Lý Đơn Hàng", "callback_data": "m:ord"},
        ],
        [
            {"text": "🎛 Dịch Vụ & Bảng Giá", "callback_data": "m:svc"},
            {"text": f"🏪 Kho Số & Ví{usdt_lbl}", "callback_data": "sh:home"},
        ],
        [
            {"text": "🎟 Mã Hoàn Tiền", "callback_data": "m:vch"},
            {"text": "📢 Popup & Khách", "callback_data": "m:pop"},
        ],
        [
            {"text": "📣 Phát Tin Khách", "callback_data": "bc:menu"},
            {"text": "⚙️ Hệ Thống", "callback_data": "m:sys"},
        ],
        [
            {"text": "👤 Khách & LUMI", "callback_data": "lm:home"},
            {"text": "🐉 Vận hành hôm nay", "callback_data": "lm:ops"},
        ],
        [
            {"text": "🩺 Kiểm tra nhanh", "callback_data": "y:hlth"},
            {"text": "🔄 Làm Mới", "callback_data": "m:home"},
        ],
    ])
    return "\n".join(lines), {"inline_keyboard": rows}


# ==============================================================================
# PHÂN KHU 1: TỔNG QUAN & DÒNG TIỀN (m:dash, d:*)
# ==============================================================================

def _render_dash_screen() -> tuple[str, dict]:
    import models
    db = models.SessionLocal()
    try:
        profit = models.get_profit_summary(db)
        from datetime import timedelta
        from sqlalchemy import func
        all_b = profit.get("all_time") or {}
        total_rev = int(all_b.get("cash_revenue") or 0)
        svc = all_b.get("by_service") or {}
        svc_rev = {k: int((svc.get(k) or {}).get("cash_revenue") or 0) for k in ("chungsuc", "hotlike", "locket", "mxh", "premium")}
        svc_cnt = {k: int((svc.get(k) or {}).get("orders") or 0) for k in svc_rev}
        now = models.now_gmt7()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        created_today = db.query(models.Order).filter(models.Order.created_at >= today_start).count()
        failed_cnt = db.query(models.Order).filter(models.Order.status == "FAILED").count()
        delayed = db.query(models.Order).filter(models.Order.status.in_(["PAID", "PROCESSING", "DISPATCHING", "COORDINATING"]),
            func.coalesce(models.Order.updated_at, models.Order.paid_at, models.Order.created_at) <= now - timedelta(hours=1)).count()
        unmatched_cnt = db.query(models.UnmatchedTransaction).filter(models.UnmatchedTransaction.status == "PENDING").count()
    finally:
        db.close()

    today_b = profit.get("today") or {}
    month_b = profit.get("month") or {}
    t_rev = int(today_b.get("revenue", 0) or 0)
    m_rev = int(month_b.get("revenue", 0) or 0)

    lines = [
        "📊 <b>TỔNG QUAN DOANH THU &amp; DÒNG TIỀN</b>",
        "<blockquote>"
        f"📅 <b>Hôm nay:</b> {_esc(_fmt_vnd(t_rev))} • Lãi {_fmt_profit(today_b)}\n"
        f"🗓 <b>Tháng này:</b> {_esc(_fmt_vnd(m_rev))} • Lãi {_fmt_profit(month_b)}\n"
        f"🏦 <b>Lũy kế:</b> {_esc(_fmt_vnd(total_rev))} • Lãi {_fmt_profit(all_b)}"
        "</blockquote>",
        "📦 <b>Tỷ trọng 5 mảng dịch vụ:</b>",
    ]
    for k in ("chungsuc", "hotlike", "locket", "mxh", "premium"):
        rev_val = svc_rev[k]
        bar = _admin_progress_bar(rev_val, total_rev, width=8) if total_rev > 0 else "▱" * 8 + " 0%"
        lines.append(
            f"• {_esc(_SERVICE_LABELS[k])}: <b>{_esc(_fmt_vnd(rev_val))}</b> ({svc_cnt[k]} đơn)\n"
            f"  <code>{bar}</code>"
        )
    lines.append(f"\n📦 Đơn tạo hôm nay: <b>{created_today}</b> • Lỗi: <b>{failed_cnt}</b> • Đang chạy chưa cập nhật ≥ 1 giờ: <b>{delayed}</b>")
    lines.append(f"⚠️ Giao dịch chưa khớp đang chờ: <b>{unmatched_cnt}</b>")
    if int(all_b.get("unknown_cost_orders") or 0):
        lines.append(f"⚠️ {int(all_b['unknown_cost_orders'])} đơn thiếu giá vốn; lãi ròng chưa đầy đủ.")
    from services.admin_executive_kpi import _get_partner_balances_snapshot
    balances = _get_partner_balances_snapshot()
    left = _fmt_vnd(int(balances["autonhanh"])) if isinstance(balances.get("autonhanh"), (int, float)) else "Chưa đồng bộ"
    right = _fmt_vnd(int(balances["tangtim"])) if isinstance(balances.get("tangtim"), (int, float)) else "Chưa đồng bộ"
    lines.append(f"💳 Ví nguồn (lần đồng bộ gần nhất): AutoNhanh <b>{_esc(left)}</b> • TangTim <b>{_esc(right)}</b>")
    lines.append("Bấm Kiểm tra ví để làm mới. • /receipts: lượt webhook cần kiểm tra.")
    from services.telegram_admin_lumi import lumi_lines
    lines += lumi_lines()

    kb = {
        "inline_keyboard": [
            [
                {"text": "🏦 Quét Ngân Hàng Ngay", "callback_data": "d:bank"},
                {"text": "🔄 Đồng Bộ Đơn MXH", "callback_data": "d:sync"},
            ],
            [
                {"text": "💰 Kiểm Tra Ví AutoNhanh & TangTim", "callback_data": "d:bal:all"},
            ],
            [
                {"text": f"⚠️ Dòng Tiền Chưa Khớp ({unmatched_cnt})", "callback_data": "d:unm"},
                {"text": "📥 Xuất File CSV Đơn Hàng", "callback_data": "d:csv"},
            ],
            [
                {"text": "🐉 Vận hành & LUMI hôm nay", "callback_data": "lm:ops"},
            ],
            [
                {"text": "🔄 Làm Mới", "callback_data": "m:dash"},
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ],
        ]
    }
    return "\n".join(lines), kb


def _action_bank_scan() -> str:
    """High #14: Call SQLAlchemy DB-backed bank scanner (services.bank.fetch_and_sync_zalopay_bank)."""
    try:
        from services.bank import fetch_and_sync_zalopay_bank
        res = fetch_and_sync_zalopay_bank(force=True) or {}
        matched = res.get("matched") or []
        if matched:
            codes = ", ".join(f"#{_esc(m)}" for m in matched)
            return f"🎉 <b>Quét ngân hàng thành công!</b>\n• Đã khớp: <b>{len(matched)} đơn</b> ({codes})"
        status = str(res.get("status") or "")
        msg = str(res.get("msg") or res.get("error") or "Không có giao dịch mới khớp mã đơn.")
        return f"🏦 <b>Quét Ngân Hàng ({_esc(status or 'OK')})</b>\n• {_esc(msg)}"
    except Exception as exc:
        return f"❌ Lỗi quét ngân hàng: {_esc(exc)}"


def _action_sync_mxh() -> str:
    try:
        import app as app_mod
        res = app_mod.check_web_me_orders_status() or {}
        completed = res.get("completed_orders") or []
        checked = int(res.get("checked_count") or 0)
        if completed:
            codes = ", ".join(f"#{_esc(c)}" for c in completed)
            return f"✅ <b>Đồng bộ MXH & AutoNhanh hoàn tất!</b>\n• Đã kiểm tra: <b>{checked}</b> đơn\n• Mới hoàn thành: <b>{len(completed)}</b> ({codes})"
        return f"🔄 <b>Đã đồng bộ đơn MXH & Web Mẹ</b>\n• Đã kiểm tra: <b>{checked}</b> đơn đang chạy\n• Chưa có đơn mới chuyển hoàn thành."
    except Exception as exc:
        return f"❌ Lỗi đồng bộ đơn MXH: {_esc(exc)}"


def _action_check_balances(chat_id, target_partner: str = "all") -> tuple[str, dict]:
    cfg = _get_cfg()
    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
    an_thresh = int(hl_cfg.get("balance_alert_threshold") or cfg.get("min_mother_balance") or 2000)
    tt_cfg = cfg.get("tangtim") if isinstance(cfg.get("tangtim"), dict) else {}
    tt_thresh = int(tt_cfg.get("balance_alert_threshold_vnd") or 50000)

    lines = ["💰 <b>KIỂM TRA SỐ DƯ VÍ WEB MẸ</b>", "━━━━━━━━━━━━━━━━━━"]

    if target_partner in ("all", "autonhanh"):
        an_bal = None
        an_err = None
        try:
            from services.partners import autonhanh_fetch_balance
            an_bal, an_err = autonhanh_fetch_balance()
        except Exception as exc:
            an_err = str(exc)

        if an_bal is not None:
            lines.append(f"• <b>AutoNhanh:</b> <code>{int(an_bal):,} Xu</code> (Ngưỡng: {an_thresh:,} Xu)")
            if int(an_bal) < an_thresh:
                lines.append("  ⚠️ <i>Thấp hơn ngưỡng — đã gửi kèm QR nạp AutoNhanh!</i>")
                try:
                    from services.telegram_bot import send_low_balance_alert_with_qr
                    send_low_balance_alert_with_qr(
                        partner="autonhanh",
                        balance=an_bal,
                        threshold=an_thresh,
                        reason="Kiểm tra ví từ Telegram Admin Console",
                        force=True,
                    )
                except Exception:
                    pass
        else:
            lines.append(f"• <b>AutoNhanh:</b> ❌ {_esc(an_err or 'Không lấy được số dư')}")

    if target_partner in ("all", "tangtim"):
        tt_vnd = None
        tt_usd = None
        try:
            import app as app_mod
            tt_vnd, _, tt_usd = app_mod.tangtim_fetch_balance()
        except Exception:
            pass
        if tt_vnd is not None:
            lines.append(f"• <b>TangTim MXH:</b> <code>{_esc(_fmt_vnd(tt_vnd))}</code> (~{float(tt_usd or 0):.2f}$)")
            if int(tt_vnd) < tt_thresh:
                lines.append("  ⚠️ <i>Thấp hơn ngưỡng — đã gửi kèm QR nạp TangTim!</i>")
                try:
                    from services.telegram_bot import send_low_balance_alert_with_qr
                    send_low_balance_alert_with_qr(
                        partner="tangtim",
                        balance=tt_vnd,
                        threshold=tt_thresh,
                        reason="Kiểm tra ví TangTim từ Telegram Admin Console",
                        force=True,
                    )
                except Exception:
                    pass
        else:
            lines.append("• <b>TangTim MXH:</b> ❌ Chưa cấu hình API Key hoặc lỗi kết nối")

    kb = {
        "inline_keyboard": [
            [
                {"text": "🔄 Kiểm Tra Lại", "callback_data": _safe_cb("d:bal:", target_partner[:12])},
                {"text": "📱 QR Nạp AutoNhanh", "callback_data": "y:qr:autonhanh"},
            ],
            [
                {"text": "📊 Tổng Quan", "callback_data": "m:dash"},
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ],
        ]
    }
    return "\n".join(lines), kb


def _render_unmatched_screen() -> tuple[str, dict]:
    import models
    db = models.SessionLocal()
    try:
        items = (
            db.query(models.UnmatchedTransaction)
            .filter(models.UnmatchedTransaction.status == "PENDING")
            .order_by(models.UnmatchedTransaction.trans_time.desc())
            .limit(8)
            .all()
        )
        rows_data = [i.to_dict() for i in items]
    finally:
        db.close()

    if not rows_data:
        return (
            "✅ <b>KHÔNG CÓ DÒNG TIỀN LỆCH CHỜ XỬ LÝ</b>\nMọi giao dịch ngân hàng đều đã khớp hoặc xử lý xong.",
            {"inline_keyboard": [[{"text": "🏦 Quét Bank", "callback_data": "d:bank"}, {"text": "📊 Tổng Quan", "callback_data": "m:dash"}], [{"text": "🏠 Menu Admin", "callback_data": "m:home"}]]},
        )

    lines = [f"⚠️ <b>DÒNG TIỀN CHƯA KHỚP ({len(rows_data)} GD gần nhất)</b>", "━━━━━━━━━━━━━━━━━━"]
    kb_rows = []
    for item in rows_data:
        tid = str(item.get("trans_id") or "")
        short_tid = tid[:12] + ("…" if len(tid) > 12 else "")
        amt_fmt = item.get("amount_formatted") or _fmt_vnd(item.get("amount", 0))
        desc = str(item.get("description") or "").strip()
        if len(desc) > 45:
            desc = desc[:42] + "..."
        t_str = str(item.get("trans_time") or "")
        lines.append(
            f"• <code>{_esc(short_tid)}</code> | <b>+{_esc(amt_fmt)}</b>\n"
            f"  ND: <i>{_esc(desc or 'Trống')}</i> ({_esc(t_str)})"
        )
        kb_rows.append([{"text": f"🔗 Gán {short_tid} ({amt_fmt})", "callback_data": _safe_cb("u:m:", tid[:48])}])

    kb_rows.append([
        {"text": "🔄 Làm Mới", "callback_data": "d:unm"},
        {"text": "📊 Tổng Quan", "callback_data": "m:dash"},
    ])
    kb_rows.append([{"text": "🏠 Menu Admin", "callback_data": "m:home"}])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


# ==============================================================================
# PHÂN KHU 2: QUẢN LÝ ĐƠN HÀNG (m:ord, ol:*, o:*, /tim)
# ==============================================================================

def _render_orders_hub() -> tuple[str, dict]:
    import models
    db = models.SessionLocal()
    try:
        all_cnt = db.query(models.Order).count()
        pending_cnt = db.query(models.Order).filter(models.Order.status == "PENDING").count()
        running_cnt = db.query(models.Order).filter(models.Order.status.in_(["PAID", "PROCESSING"])).count()
        failed_cnt = db.query(models.Order).filter(models.Order.status == "FAILED").count()
        counts = {}
        for k in ("chungsuc", "hotlike", "locket", "mxh", "premium"):
            counts[k] = db.query(models.Order).filter(models.Order.service_type == k).count()
        gift_cnt = db.query(models.GiftLink).count()
        tg_wait_cnt = 0
        try:
            from services.tg_shop_stock_service import list_telegram_orders
            tg_wait_cnt = int((list_telegram_orders(limit=200, db=db).get("stats") or {}).get("total") or 0)
        except Exception:
            tg_wait_cnt = 0
    finally:
        db.close()

    text = (
        "📦 <b>QUẢN LÝ ĐƠN HÀNG 6 MẢNG</b>\n"
        "<blockquote>"
        f"• Tổng đơn: <b>{all_cnt:,}</b> (⏳ <b>{pending_cnt}</b> • ⚙️ <b>{running_cnt}</b> • ❌ <b>{failed_cnt}</b>)\n"
        f"• Chung Sức: <b>{counts['chungsuc']}</b> | Tăng Hot: <b>{counts['hotlike']}</b>\n"
        f"• Locket Gold: <b>{counts['locket']}</b> | MXH: <b>{counts['mxh']}</b>\n"
        f"• Chợ Premium: <b>{counts['premium']}</b> | Quà Tặng: <b>{gift_cnt}</b> | 🤖 Tele: <b>{tg_wait_cnt}</b>"
        "</blockquote>\n"
        "👇 <i>Chọn mảng dịch vụ hoặc tìm nhanh đơn hàng:</i>"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": f"🎮 Chung Sức ({counts['chungsuc']})", "callback_data": "ol:cs:A:1"},
                {"text": f"🔥 Tăng Hot ({counts['hotlike']})", "callback_data": "ol:hl:A:1"},
            ],
            [
                {"text": f"💛 Locket Gold ({counts['locket']})", "callback_data": "ol:lk:A:1"},
                {"text": f"🚀 MXH ({counts['mxh']})", "callback_data": "ol:mxh:A:1"},
            ],
            [
                {"text": f"💎 Chợ Premium ({counts['premium']})", "callback_data": "ol:pr:A:1"},
                {"text": f"🎁 Đơn Quà Tặng ({gift_cnt})", "callback_data": "ol:gf:A:1"},
            ],
            [
                {"text": f"🤖 Đơn Mua Tele ({tg_wait_cnt})", "callback_data": "sh:ord:A:1"},
                {"text": f"📋 Tất Cả ({all_cnt})", "callback_data": "ol:all:A:1"},
            ],
            [
                {"text": "🔍 Tìm Đơn (/tim)", "callback_data": "o:find"},
                {"text": "⚡ Đẩy/Xóa Hàng Loạt", "callback_data": "o:bulk"},
            ],
            [
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ],
        ]
    }
    return text, kb


def _order_target_display(order) -> str:
    stype = str(getattr(order, "service_type", "") or "").lower()
    if stype == "chungsuc":
        return str(order.code or order.raw_code or order.target or "")
    if stype == "locket":
        return str(order.username or order.uid or order.target or "")
    if stype == "mxh":
        return str(order.link or order.target or order.uid or "")
    if stype == "hotlike":
        return str(order.uid or order.target or order.code or "")
    return str(order.target or order.username or order.zalo or order.code or order.link or "")


def _status_icon(st: str) -> str:
    s = str(st or "").upper()
    if s in ("COMPLETED", "DONE", "SUCCESS"):
        return "✅"
    if s in ("PAID", "PROCESSING"):
        return "⚙️"
    if s == "FAILED":
        return "❌"
    if s in ("CANCELLED", "EXPIRED"):
        return "🗑"
    return "⏳"


def _render_orders_list(svc: str = "all", st: str = "A", page: int = 1) -> tuple[str, dict]:
    import models
    svc_code = str(svc or "all").lower()
    st_code = str(st or "A").upper()
    if st_code not in _STATUS_SHORT_MAP:
        st_code = "A"
    pg = max(1, int(page or 1))
    per_page = 5

    mapped_svc = _SVC_FILTER_MAP.get(svc_code, "all")
    db = models.SessionLocal()
    try:
        q = db.query(models.Order)
        gift_order_ids = {
            str(r[0] or "").strip().upper()
            for r in db.query(models.GiftLink.order_code).all()
            if r and r[0]
        }

        if mapped_svc == "gf":
            from sqlalchemy import or_
            conds = [models.Order.partner_status == "GIFT_READY", models.Order.target == "GIFT_PENDING"]
            if gift_order_ids:
                conds.append(models.Order.order_id.in_(list(gift_order_ids)))
            q = q.filter(or_(*conds))
        elif mapped_svc == "tg":
            from sqlalchemy import or_
            q = q.filter(
                or_(
                    models.Order.order_id.like("BUY%"),
                    models.Order.extra_data.like("%telegram_bot%"),
                    models.Order.extra_data.like("%customer_tg_chat_id%"),
                    models.Order.extra_data.like("%telegram_chat_id%"),
                    models.Order.extra_data.like("%manual_admin_dm%"),
                )
            )
        elif mapped_svc != "all":
            q = q.filter(models.Order.service_type == mapped_svc)

        if st_code == "P":
            q = q.filter(models.Order.status.in_(["PENDING", "WAITING_PAYMENT", "PARTIAL_PAID"]))
        elif st_code == "R":
            q = q.filter(models.Order.status.in_(["PAID", "PROCESSING"]))
        elif st_code == "C":
            q = q.filter(models.Order.status.in_(["COMPLETED", "DONE", "SUCCESS"]))
        elif st_code == "F":
            q = q.filter(models.Order.status == "FAILED")
        elif st_code == "G":
            from sqlalchemy import or_
            conds = [models.Order.partner_status == "GIFT_READY", models.Order.target == "GIFT_PENDING"]
            if gift_order_ids:
                conds.append(models.Order.order_id.in_(list(gift_order_ids)))
            q = q.filter(or_(*conds))

        total = q.count()
        total_pages = max(1, (total + per_page - 1) // per_page)
        if pg > total_pages:
            pg = total_pages
        items = (
            q.order_by(models.Order.created_at.desc())
            .offset((pg - 1) * per_page)
            .limit(per_page)
            .all()
        )
    finally:
        db.close()

    svc_title = _SERVICE_LABELS.get(mapped_svc, "Tất Cả")
    lines = [
        f"📦 <b>ĐƠN HÀNG: {_esc(svc_title.upper())}</b> (Trang {pg}/{total_pages} • {total} đơn)",
        "━━━━━━━━━━━━━━━━━━",
    ]
    kb_rows = [
        [
            {"text": ("• Tất cả •" if st_code == "A" else "Tất cả"), "callback_data": f"ol:{svc_code}:A:1"},
            {"text": ("• Chờ TT •" if st_code == "P" else "Chờ TT"), "callback_data": f"ol:{svc_code}:P:1"},
        ],
        [
            {"text": ("• Đang chạy •" if st_code == "R" else "Đang chạy"), "callback_data": f"ol:{svc_code}:R:1"},
            {"text": ("• Hoàn tất •" if st_code == "C" else "Hoàn tất"), "callback_data": f"ol:{svc_code}:C:1"},
        ],
        [
            {"text": ("• Thất bại •" if st_code == "F" else "Thất bại"), "callback_data": f"ol:{svc_code}:F:1"},
            {"text": ("• Quà tặng •" if st_code == "G" else "Quà tặng"), "callback_data": f"ol:{svc_code}:G:1"},
        ],
    ]

    if not items:
        lines.append("<i>Không có đơn hàng nào khớp bộ lọc này.</i>")
    else:
        for o in items:
            oid = o.order_id
            st_str = str(o.status or "PENDING").upper()
            amt = o.amount_formatted or _fmt_vnd(o.amount)
            tgt = _order_target_display(o)
            if len(tgt) > 24:
                tgt = tgt[:21] + "..."
            lines.append(
                f"{_status_icon(st_str)} <b>#{_esc(oid)}</b> [{_esc(st_str)}] • <b>{_esc(amt)}</b>\n"
                f"   {_esc(o.package_name or o.service_type)} | <code>{_esc(tgt or 'N/A')}</code>"
            )
            kb_rows.append([
                {"text": f"{_status_icon(st_str)} #{oid} • {amt}", "callback_data": _safe_cb("o:v:", oid)}
            ])

    nav_row = []
    if pg > 1:
        nav_row.append({"text": "⬅️ Trước", "callback_data": f"ol:{svc_code}:{st_code}:{pg - 1}"})
    if pg < total_pages:
        nav_row.append({"text": "Sau ➡️", "callback_data": f"ol:{svc_code}:{st_code}:{pg + 1}"})
    if nav_row:
        kb_rows.append(nav_row)

    kb_rows.append([
        {"text": "🔙 Chọn Mảng", "callback_data": "m:ord"},
        {"text": "🔍 Tìm Đơn", "callback_data": "o:find"},
    ])
    kb_rows.append([{"text": "🏠 Menu Admin", "callback_data": "m:home"}])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def _render_order_detail(order_id: str, banner: str = "") -> tuple[str, dict]:
    import models
    oid = str(order_id or "").strip().upper()
    db = models.SessionLocal()
    try:
        o = db.query(models.Order).filter_by(order_id=oid).first()
        if not o:
            return (
                f"❌ Không tìm thấy đơn hàng <b>#{_esc(oid)}</b>.",
                {"inline_keyboard": [[{"text": "📦 Danh Sách Đơn", "callback_data": "m:ord"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}]]},
            )
        is_gift = models.is_gift_order(db, o)
        d = o.to_dict()
        deliv_info = o.get_extra("delivery_info") if hasattr(o, "get_extra") else None
        stype = str(o.service_type or "").lower()
    finally:
        db.close()

    from services.telegram_admin_cards import order_detail

    total, sent = int(d.get("quantity") or 0), int(d.get("delivered") or 0)
    progress = f"<code>{_admin_progress_bar(sent, total)}</code> {sent}/{total}" if total else ""
    text = order_detail(d, is_gift, str(deliv_info or ""), progress)
    kb = build_order_alert_keyboard(oid, service_type=stype, status=str(d.get("status") or ""), is_gift=is_gift)
    kb["inline_keyboard"][-1] = [button("🔄 Đổi trạng thái", _safe_cb("o:st:", oid)),
                                 button("📦 Danh sách đơn", "m:ord")]
    kb["inline_keyboard"].append([button("🏠 Menu", "m:home")])
    return f"{banner}\n\n{text}" if banner else text, kb


def _action_order_approve(oid: str) -> tuple[bool, str]:
    from routes.admin import approve_admin_order_in_db
    payload, sc = approve_admin_order_in_db(oid)
    ok = bool(payload.get("ok")) and int(sc) < 400
    msg = str(payload.get("msg") or payload.get("error") or f"Đã duyệt đơn #{oid}.")
    return ok, msg


def _action_order_retry(oid: str) -> tuple[bool, str]:
    # Same paid/terminal/provider guards as the Web Admin endpoint.
    from app import app, _admin_push_order_db_core
    with app.app_context():
        payload, sc = _admin_push_order_db_core(oid)
    return bool(payload.get("ok")) and sc < 400, str(payload.get("msg") or payload.get("error") or "Không thể đẩy đơn.")


def _render_delivery_menu(oid: str) -> tuple[str, dict]:
    oid = str(oid or "").strip().upper()
    text = (
        f"🔑 <b>BÀN GIAO TÀI KHOẢN — #{_esc(oid)}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Chọn mẫu bàn giao nhanh hoặc tự nhập nội dung tài khoản gửi cho khách:"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": "🎬 YouTube", "callback_data": safe_callback_data("o:dt:", oid, ":yt")},
                {"text": "🎵 Spotify", "callback_data": safe_callback_data("o:dt:", oid, ":sp")},
            ],
            [
                {"text": "🍿 Netflix", "callback_data": safe_callback_data("o:dt:", oid, ":nf")},
                {"text": "🤖 ChatGPT", "callback_data": safe_callback_data("o:dt:", oid, ":gpt")},
            ],
            [
                {"text": "🎨 Canva Pro", "callback_data": safe_callback_data("o:dt:", oid, ":cv")},
            ],
            [
                {"text": "✍️ Tự Nhập Nội Dung", "callback_data": _safe_cb("o:dli:", oid)},
            ],
            [
                {"text": "🔙 Chi Tiết Đơn", "callback_data": _safe_cb("o:v:", oid)},
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ],
        ]
    }
    return text, kb


def _action_order_deliver(oid: str, delivery_info: str) -> tuple[bool, str]:
    import models
    oid = str(oid or "").strip().upper()
    info = str(delivery_info or "").strip()
    if not info:
        return False, "Nội dung bàn giao không được để trống."
    db = models.SessionLocal()
    try:
        o = db.query(models.Order).filter_by(order_id=oid).first()
        if not o:
            return False, f"Không tìm thấy đơn #{oid}."
        from routes.admin import admin_order_has_payment, _ADMIN_COMPLETE_STATES
        prior = str(o.status or "PENDING").upper()
        if prior == "COMPLETED" and o.get_extra("delivery_info") == info:
            return True, "Đơn đã bàn giao."
        if not admin_order_has_payment(o) or prior not in _ADMIN_COMPLETE_STATES:
            return False, "Đơn chưa được đối soát hoặc không thể bàn giao ở trạng thái hiện tại."
        now_dt = models.now_gmt7()
        o.set_extra("delivery_info", info)
        o.status = "COMPLETED"
        o.partner_status = "SUCCESS"
        o.completed_at = o.completed_at or now_dt
        if hasattr(o, "updated_at"):
            o.updated_at = now_dt
        db.commit()
        _sync_order_json_mirror(oid, {
            "delivery_info": info,
            "status": "COMPLETED",
            "partner_status": "SUCCESS",
            "completed_at": models.format_datetime_vn(o.completed_at),
        })
        try:
            from services.telegram_bot import notify_customer_order_event
            notify_customer_order_event(None, oid, "DONE", message=f"Đơn #{oid} đã hoàn tất bàn giao:\n{info}")
        except Exception:
            pass
        return True, f"Đã bàn giao & hoàn tất đơn #{oid}!"
    except Exception as exc:
        db.rollback()
        return False, f"Lỗi bàn giao: {exc}"
    finally:
        db.close()


def _action_order_edit_target(oid: str, new_val: str) -> tuple[bool, str]:
    from app import app
    from routes.admin import _admin_update_order_target_impl
    with app.app_context():
        result = app.make_response(_admin_update_order_target_impl({"order_id": oid, "target": new_val}))
        payload = result.get_json() or {}
    return result.status_code < 400 and bool(payload.get("success")), str(payload.get("msg") or "Không thể cập nhật mục tiêu đơn.")


def _render_order_status_menu(oid: str) -> tuple[str, dict]:
    oid = str(oid or "").strip().upper()
    text = f"🔄 <b>ĐỔI TRẠNG THÁI ĐƠN #{_esc(oid)}</b>\nChọn trạng thái mới:"
    kb = {
        "inline_keyboard": [
            [
                {"text": "💰 PAID", "callback_data": safe_callback_data("o:ss:", oid, ":P")},
                {"text": "⚙️ PROCESSING", "callback_data": safe_callback_data("o:ss:", oid, ":R")},
            ],
            [
                {"text": "✅ COMPLETED", "callback_data": safe_callback_data("o:ss:", oid, ":C")},
                {"text": "❌ FAILED", "callback_data": safe_callback_data("o:ss:", oid, ":F")},
            ],
            [
                {"text": "🚫 CANCELLED", "callback_data": safe_callback_data("o:ss:", oid, ":X")},
                {"text": "🔙 Chi Tiết", "callback_data": _safe_cb("o:v:", oid)},
            ],
        ]
    }
    return text, kb


def _action_order_set_status(oid: str, st_code: str) -> tuple[bool, str]:
    import models
    status_map = {
        "P": "PAID",
        "R": "PROCESSING",
        "C": "COMPLETED",
        "F": "FAILED",
        "X": "CANCELLED",
    }
    target_st = status_map.get(str(st_code or "").upper())
    if not target_st:
        return False, "Trạng thái không hợp lệ."

    from app import app, _admin_update_order_status_impl
    with app.app_context():
        result = app.make_response(_admin_update_order_status_impl({"order_id": oid, "status": target_st, "reason": "Admin Telegram"}))
        payload = result.get_json() or {}
    return result.status_code < 400 and bool(payload.get("success")), str(payload.get("msg") or "Không thể cập nhật đơn.")


def _action_order_refund(oid: str) -> tuple[bool, str]:
    import models
    oid = str(oid or "").strip().upper()
    db = models.SessionLocal()
    try:
        o = db.query(models.Order).filter_by(order_id=oid).first()
        from routes.admin import admin_order_has_payment
        if not o or not admin_order_has_payment(o) or str(o.status or "").upper() in ("PENDING", "WAITING_PAYMENT", "EXPIRED", "DISPATCHING", "REFUNDED"):
            return False, "Không thể hoàn tiền đơn chưa được đối soát hoặc đang ở trạng thái không hợp lệ."
        parts = []
        cash_amt = int(getattr(o, "amount", 0) or 0) if o else 0
        if o is not None:
            v_res = models.refund_voucher_for_order_item(
                db, o, reason=f"Admin hoàn tiền đơn #{oid} qua Telegram"
            )
            if v_res.get("refunded") and int(v_res.get("amount") or 0) > 0:
                code_orig = str(v_res.get("code") or "")
                amt_orig = int(v_res.get("amount") or 0)
                rem_after = int(v_res.get("remaining_after") or 0)
                if str(o.status or "").upper() not in ("CANCELLED", "COMPLETED", "DONE"):
                    o.status = "CANCELLED"
                db.commit()
                try:
                    from services.telegram_customer_service import notify_customer_order_status
                    notify_customer_order_status(o, "VOUCHER_REFUND", extra_info=v_res, db=db)
                except Exception:
                    pass
                parts.append(
                    f"🎟 Đã hoàn <b>{_esc(_fmt_vnd(amt_orig))}</b> về voucher gốc "
                    f"<code>{_esc(code_orig)}</code> (Số dư mới: <b>{_esc(_fmt_vnd(rem_after))}</b>)"
                )
            elif v_res.get("already_refunded"):
                parts.append(f"ℹ️ Số dư voucher gốc của đơn #{_esc(oid)} đã được hoàn trước đó.")
        if cash_amt > 0 or not parts:
            voucher = models.issue_refund_voucher_internal(db, oid)
            if isinstance(voucher, dict) and voucher.get("code"):
                code = voucher["code"]
                amt = int(voucher.get("amount") or 0)
                if amt > 0 or not parts:
                    parts.append(
                        f"🎟 Đã cấp voucher hoàn tiền cho #{_esc(oid)}: <code>{_esc(code)}</code> (<b>{_esc(_fmt_vnd(amt))}</b>)"
                    )
            elif not parts:
                return False, f"Không thể cấp voucher hoàn tiền cho đơn #{_esc(oid)}."
        return True, "\n".join(parts)
    except Exception as exc:
        db.rollback()
        return False, f"Lỗi cấp voucher: {_esc(exc)}"
    finally:
        db.close()


def _render_bulk_menu() -> tuple[str, dict]:
    import models
    db = models.SessionLocal()
    try:
        failed_cnt = db.query(models.Order).filter(models.Order.status == "FAILED").count()
        expired_cnt = db.query(models.Order).filter(models.Order.status == "EXPIRED").count()
    finally:
        db.close()

    text = (
        "⚡ <b>XỬ LÝ ĐƠN HÀNG HÀNG LOẠT</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"• Đơn đang lỗi (FAILED): <b>{failed_cnt}</b>\n"
        f"• Đơn quá hạn QR (EXPIRED): <b>{expired_cnt}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Chọn thao tác hàng loạt bên dưới:"
    )
    kb = {
        "inline_keyboard": [
            [{"text": f"🚀 Đẩy Lại Tất Cả Đơn Lỗi ({min(failed_cnt, 15)})", "callback_data": "o:b_rt"}],
            [{"text": f"🗑 Xóa Đơn Quá Hạn / Chờ Cũ ({expired_cnt})", "callback_data": "o:b_cl"}],
            [{"text": "🔙 Quản Lý Đơn", "callback_data": "m:ord"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}],
        ]
    }
    return text, kb


def _action_bulk_retry() -> tuple[str, dict]:
    import models
    db = models.SessionLocal()
    try:
        failed_orders = (
            db.query(models.Order)
            .filter(models.Order.status == "FAILED")
            .order_by(models.Order.created_at.desc())
            .limit(15)
            .all()
        )
        oids = [o.order_id for o in failed_orders]
    finally:
        db.close()

    if not oids:
        return "✅ Hiện không có đơn FAILED nào cần đẩy lại.", {"inline_keyboard": [[{"text": "🔙 Hàng Loạt", "callback_data": "o:bulk"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}]]}

    ok_list, err_list = [], []
    for oid in oids:
        ok, msg = _action_order_retry(oid)
        if ok:
            ok_list.append(oid)
        else:
            err_list.append(f"#{oid}: {msg[:40]}")

    lines = [
        f"🚀 <b>KẾT QUẢ ĐẨY LẠI {len(oids)} ĐƠN LỖI</b>",
        f"• Thành công: <b>{len(ok_list)}</b> | Thất bại: <b>{len(err_list)}</b>",
    ]
    if ok_list:
        lines.append("• Đã đẩy: " + ", ".join(f"<code>#{_esc(x)}</code>" for x in ok_list))
    if err_list:
        lines.append("• Lỗi:\n" + "\n".join(f"  - {_esc(e)}" for e in err_list[:6]))
    return "\n".join(lines), {"inline_keyboard": [[{"text": "🔙 Hàng Loạt", "callback_data": "o:bulk"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}]]}


def _action_bulk_clean_expired() -> tuple[str, dict]:
    import models
    from routes.admin import _execute_bulk_delete_orders

    db = models.SessionLocal()
    try:
        exp_orders = (
            db.query(models.Order.order_id)
            .filter(models.Order.status == "EXPIRED")
            .order_by(models.Order.created_at.asc())
            .limit(100)
            .all()
        )
        oids = [r[0] for r in exp_orders if r and r[0]]
    finally:
        db.close()

    if not oids:
        return "✅ Không có đơn EXPIRED nào cần dọn dẹp.", {"inline_keyboard": [[{"text": "🔙 Hàng Loạt", "callback_data": "o:bulk"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}]]}

    res_body, _ = _execute_bulk_delete_orders(oids)
    deleted = int(res_body.get("deleted") or 0)
    return (
        f"🗑 <b>ĐÃ DỌN DẸP {deleted} ĐƠN QUÁ HẠN (EXPIRED)</b>",
        {"inline_keyboard": [[{"text": "🔙 Hàng Loạt", "callback_data": "o:bulk"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}]]},
    )


def _action_find_orders(query_str: str) -> tuple[str, dict]:
    import models
    from sqlalchemy import or_, func
    q_clean = str(query_str or "").strip()
    if not q_clean:
        return "⚠️ Vui lòng nhập từ khóa tìm kiếm (Mã đơn, Mã giỏ CART..., SĐT Zalo, UID, Username).", {"inline_keyboard": [[{"text": "🏠 Menu Admin", "callback_data": "m:home"}]]}

    q_norm = q_clean.lstrip("#").strip()
    q_upper = q_norm.upper()
    like_pat = f"%{q_norm.lower()}%"
    db = models.SessionLocal()
    try:
        exact_batch = db.query(models.CartBatch).filter(func.upper(models.CartBatch.batch_code) == q_upper).first()
        if exact_batch is not None:
            return render_cart_batch_detail(
                exact_batch.batch_code,
                banner=f"🔍 Kết quả tìm kiếm giỏ hàng <code>{_esc(q_clean)}</code>",
            )
        if hasattr(models, "BundleOrderMap"):
            has_bmap = (
                db.query(models.BundleOrderMap.id)
                .filter(func.upper(models.BundleOrderMap.parent_order_code) == q_upper)
                .first()
                is not None
            )
            if has_bmap:
                return render_cart_batch_detail(
                    q_upper,
                    banner=f"🔍 Kết quả tìm kiếm giỏ/combo <code>{_esc(q_clean)}</code>",
                )

        batch_rows = (
            db.query(models.CartBatch)
            .filter(
                or_(
                    func.lower(func.coalesce(models.CartBatch.batch_code, "")).like(like_pat),
                    func.lower(func.coalesce(models.CartBatch.zalo, "")).like(like_pat),
                )
            )
            .order_by(models.CartBatch.created_at.desc())
            .limit(4)
            .all()
        )

        order_filters = [
            func.lower(func.coalesce(models.Order.order_id, "")).like(like_pat),
            func.lower(func.coalesce(models.Order.zalo, "")).like(like_pat),
            func.lower(func.coalesce(models.Order.uid, "")).like(like_pat),
            func.lower(func.coalesce(models.Order.username, "")).like(like_pat),
            func.lower(func.coalesce(models.Order.code, "")).like(like_pat),
            func.lower(func.coalesce(models.Order.link, "")).like(like_pat),
            func.lower(func.coalesce(models.Order.target, "")).like(like_pat),
        ]
        if hasattr(models.Order, "batch_code"):
            order_filters.append(func.lower(func.coalesce(models.Order.batch_code, "")).like(like_pat))

        rows = (
            db.query(models.Order)
            .filter(or_(*order_filters))
            .order_by(models.Order.created_at.desc())
            .limit(8)
            .all()
        )
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()

    if not rows and not batch_rows:
        return (
            f"🔍 Không tìm thấy đơn hàng hoặc giỏ hàng nào khớp <code>{_esc(q_clean)}</code>.",
            {"inline_keyboard": [[{"text": "🔍 Tìm Lại", "callback_data": "o:find"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}]]},
        )
    if len(batch_rows) == 1 and not rows:
        return render_cart_batch_detail(batch_rows[0].batch_code, banner=f"🔍 Kết quả tìm kiếm cho <code>{_esc(q_clean)}</code>")
    if len(rows) == 1 and not batch_rows:
        return _render_order_detail(rows[0].order_id, banner=f"🔍 Kết quả tìm kiếm cho <code>{_esc(q_clean)}</code>")

    total_found = len(batch_rows) + len(rows)
    lines = [f"🔍 <b>KẾT QUẢ TÌM KIẾM: <code>{_esc(q_clean)}</code> ({total_found} mục)</b>", "━━━━━━━━━━━━━━━━━━"]
    kb_rows = []
    for b in batch_rows:
        b_amt = b.amount_formatted or _fmt_vnd(b.total_amount)
        b_st = str(b.status or "PENDING").upper()
        lines.append(
            f"🛒 {_status_icon(b_st)} <b>#{_esc(b.batch_code)}</b> [{_esc(b_st)}] • {_esc(b_amt)} ({int(b.item_count or 0)} món) | Zalo: <code>{_esc(b.zalo or 'N/A')}</code>"
        )
        kb_rows.append([{"text": f"🛒 #{b.batch_code} [{b_st}] • {b_amt}", "callback_data": _safe_cb("adm:cart:", b.batch_code)}])
    for o in rows:
        amt = o.amount_formatted or _fmt_vnd(o.amount)
        tgt = _order_target_display(o)
        if len(tgt) > 22:
            tgt = tgt[:19] + "..."
        lines.append(f"{_status_icon(o.status)} <b>#{_esc(o.order_id)}</b> [{_esc(o.status)}] • {_esc(amt)} | <code>{_esc(tgt or 'N/A')}</code>")
        kb_rows.append([{"text": f"{_status_icon(o.status)} #{o.order_id} • {amt}", "callback_data": _safe_cb("o:v:", o.order_id)}])
    kb_rows.append([{"text": "🔍 Tìm Lại", "callback_data": "o:find"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


# ==============================================================================
# PHÂN KHU 2B: QUẢN LÝ GIỎ HÀNG CART BATCH (adm:approve/cancel/reject/cart/ban)
# ==============================================================================


def _invalidate_leaderboard_cache_safe() -> None:
    """Safely invalidate leaderboard & runtime caches (calls routes.orders.invalidate_leaderboard_cache + Wave 2 hooks)."""
    for mod_name in ("routes.orders", "services.leaderboard_service", "routes.viral_tools", "services.fulfillment", "app", "models"):
        try:
            mod = __import__(mod_name, fromlist=["invalidate_leaderboard_cache"])
            fn = getattr(mod, "invalidate_leaderboard_cache", None)
            if callable(fn):
                fn()
        except Exception:
            pass
    try:
        _clear_status_cache()
    except Exception:
        pass
    try:
        import app as _app_mod
        inv_rt = getattr(_app_mod, "invalidate_runtime_caches", None)
        if callable(inv_rt):
            inv_rt()
    except Exception:
        pass


def is_cart_batch_code(code: str, db=None) -> bool:
    """Return True if `code` identifies an existing CartBatch or BundleOrderMap parent batch."""
    bc = str(code or "").strip().lstrip("#").upper()
    if not bc:
        return False
    import models
    own = db is None
    sess = models.SessionLocal() if own else db
    try:
        if sess.query(models.CartBatch.batch_code).filter(models.CartBatch.batch_code == bc).first() is not None:
            return True
        if hasattr(models, "BundleOrderMap"):
            if sess.query(models.BundleOrderMap.id).filter(models.BundleOrderMap.parent_order_code == bc).first() is not None:
                return True
        if hasattr(models.Order, "batch_code"):
            if sess.query(models.Order.order_id).filter(models.Order.batch_code == bc).first() is not None:
                return True
        return False
    except Exception:
        if own:
            try:
                sess.rollback()
            except Exception:
                pass
        return False
    finally:
        if own:
            sess.close()


def _load_cart_batch_and_children(db, batch_code: str):
    """Fetch (CartBatch | None, list[Order], has_bundle_maps: bool) for `batch_code`."""
    import models
    from sqlalchemy import or_

    bc = str(batch_code or "").strip().lstrip("#").upper()
    batch = db.query(models.CartBatch).filter(models.CartBatch.batch_code == bc).first()

    bundle_child_codes: list[str] = []
    has_bundle_maps = False
    if hasattr(models, "BundleOrderMap"):
        bmaps = (
            db.query(models.BundleOrderMap)
            .filter(models.BundleOrderMap.parent_order_code == bc)
            .order_by(models.BundleOrderMap.id.asc())
            .all()
        )
        if bmaps:
            has_bundle_maps = True
            bundle_child_codes = [str(m.child_order_code or "").strip().upper() for m in bmaps if m.child_order_code]

    conds = [models.Order.order_id.like(f"{bc}-%")]
    if hasattr(models.Order, "batch_code"):
        conds.append(models.Order.batch_code == bc)
    if bundle_child_codes:
        conds.append(models.Order.order_id.in_(bundle_child_codes))

    children = (
        db.query(models.Order)
        .filter(or_(*conds))
        .order_by(models.Order.order_id.asc())
        .all()
    )
    return batch, children, has_bundle_maps


def render_cart_batch_detail(batch_code: str, banner: str = "") -> tuple[str, dict]:
    """Render detailed CartBatch view with child orders, execution statuses, and action buttons."""
    import models

    bc = str(batch_code or "").strip().lstrip("#").upper()
    db = models.SessionLocal()
    try:
        batch, children, is_bundle = _load_cart_batch_and_children(db, bc)
        if batch is None and not children:
            return (
                f"❌ Không tìm thấy giỏ hàng <b>#{_esc(bc)}</b>.",
                {"inline_keyboard": [[{"text": "📦 Danh Sách Đơn", "callback_data": "m:ord"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}]]},
            )
        b_status = str(getattr(batch, "status", None) or (children[0].status if children else "PENDING")).strip().upper()
        total_amt = int(getattr(batch, "total_amount", None) or sum(int(c.amount or 0) for c in children))
        amt_fmt = getattr(batch, "amount_formatted", None) or _fmt_vnd(total_amt)
        zalo_str = str(getattr(batch, "zalo", None) or next((c.zalo for c in children if c.zalo), "") or "").strip()
        voucher_code = str(getattr(batch, "voucher_code", None) or "").strip()
        voucher_disc = int(getattr(batch, "voucher_discount", None) or 0)
        created_str = when(getattr(batch, "created_at", None))
        paid_str = when(batch.paid_at) if getattr(batch, "paid_at", None) else ""

        child_views = []
        failed_cnt = 0
        for ch in children:
            c_st = str(ch.status or "PENDING").strip().upper()
            p_st = str(ch.partner_status or "WAITING").strip().upper()
            if c_st == "FAILED" or p_st == "FAILED":
                failed_cnt += 1
            child_views.append({
                "order_id": ch.order_id,
                "service_type": str(ch.service_type or "").strip().lower(),
                "package_name": str(ch.package_name or ch.service_type or "Dịch vụ").strip(),
                "target": _order_target_display(ch) or "N/A",
                "amount_fmt": ch.amount_formatted or _fmt_vnd(ch.amount),
                "status": c_st,
                "partner_status": p_st,
            })
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()

    lines = []
    if banner:
        lines.append(banner)
        lines.append("━━━━━━━━━━━━━━━━━━")
    title_label = "COMBO / GIỎ HÀNG" if is_bundle or bc.startswith("CARTB") else "GIỎ HÀNG"
    lines.extend([
        f"🛒 <b>CHI TIẾT {title_label} #{_esc(bc)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"• Trạng thái: {_status_icon(b_status)} <b>{_esc(b_status)}</b>",
        f"• Tổng thực thu: <b>{_esc(amt_fmt)}</b> ({len(child_views)} đơn con)",
        f"• Zalo khách: <code>{_esc(zalo_str or 'N/A')}</code>",
    ])
    if voucher_code:
        lines.append(f"• Voucher: <code>{_esc(voucher_code)}</code> (-{_esc(_fmt_vnd(voucher_disc))})")
    lines.append(f"• Tạo lúc: <code>{_esc(created_str)}</code>")
    if paid_str:
        lines.append(f"• Thanh toán: <code>{_esc(paid_str)}</code>")

    lines.append("━━━━━━━━━━━━━━━━━━")
    lines.append("<b>📋 Danh sách đơn con:</b>")
    for idx, cv in enumerate(child_views, 1):
        svc_lbl = _SERVICE_LABELS.get(cv["service_type"], cv["service_type"] or "DV")
        tgt_disp = cv["target"]
        if len(tgt_disp) > 30:
            tgt_disp = tgt_disp[:27] + "..."
        lines.append(
            f"{idx}. {_status_icon(cv['status'])} <b>#{_esc(cv['order_id'])}</b> — {_esc(svc_lbl)} ({_esc(cv['package_name'])})\n"
            f"   └ Đích: <code>{_esc(tgt_disp)}</code> • {_esc(cv['amount_fmt'])} • <b>{_esc(cv['status'])}</b> ({_esc(cv['partner_status'])})"
        )

    kb_rows = []
    if b_status in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID"):
        kb_rows.append([
            {"text": "✅ Duyệt Cả Giỏ", "callback_data": _safe_cb("adm:approve:", bc)},
            {"text": "❌ Hủy Giỏ", "callback_data": _safe_cb("adm:cancel:", bc)},
        ])
    if failed_cnt > 0:
        kb_rows.append([
            {"text": f"🔁 Thử Lại Đơn Lỗi ({failed_cnt})", "callback_data": _safe_cb("o:cartretry:", bc)},
        ])

    child_btns = []
    for cv in child_views[:6]:
        child_btns.append({"text": f"{_status_icon(cv['status'])} #{cv['order_id']}", "callback_data": _safe_cb("o:v:", cv["order_id"])})
    for i in range(0, len(child_btns), 2):
        kb_rows.append(child_btns[i : i + 2])

    kb_rows.append([
        {"text": "🚫 Chặn SĐT/IP", "callback_data": _safe_cb("adm:ban:", bc)},
        {"text": "🔄 Làm Mới", "callback_data": _safe_cb("adm:cart:", bc)},
    ])
    kb_rows.append([
        {"text": "🔙 Quay Lại", "callback_data": "m:ord"},
        {"text": "🏠 Menu Admin", "callback_data": "m:home"},
    ])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def action_cart_batch_approve(batch_code: str) -> dict:
    """
    Atomically approve a CartBatch (`CART...` / `CARTB...`) preventing double-approval races:
      1. Conditional SQL `UPDATE cart_batches SET status='PAID', paid_at=... WHERE batch_code=:bc AND status IN ('PENDING',...)`
         checking `rowcount == 1`. If already PAID/COMPLETED -> return `already_processed=True` without fulfilling or awarding affiliate!
      2. Transition all PENDING child orders -> PAID.
      3. Run `fulfill_cart_batch(bc)` (and `dispatch_bundle_children(bc)` for `CARTB...`/bundles).
      4. Award eligible affiliate commissions + notify customer via `@huonglyai_bot` + invalidate leaderboard & runtime caches.
    """
    import random
    import models
    from sqlalchemy.exc import OperationalError

    bc = str(batch_code or "").strip().lstrip("#").upper()
    if not bc:
        return {"ok": False, "text": "Thiếu mã giỏ hàng."}

    claimed_batch = False
    is_bundle = bc.startswith("CARTB")
    has_bundle_maps = False
    zalo_for_notify = ""
    total_amt_for_notify = 0
    child_ids: list[str] = []
    direct_tg_chat_id = ""

    max_attempts = 10
    for attempt in range(max_attempts):
        db = models.SessionLocal()
        try:
            batch, children, has_bundle_maps = _load_cart_batch_and_children(db, bc)
            if has_bundle_maps:
                is_bundle = True

            if batch is None and not children:
                return {"ok": False, "not_found": True, "text": f"Không tìm thấy giỏ hàng #{bc}."}

            from routes.admin import admin_order_has_payment, admin_order_has_provider
            if not children or any(not admin_order_has_payment(ch) for ch in children) or (batch is not None and not batch.paid_at):
                return {"ok": False, "batch_code": bc, "text": "Giỏ chưa được đối soát thanh toán.", "alert_text": "Cần đối soát thanh toán trước."}
            eligible = [ch for ch in children if str(ch.status or "").upper() in ("PAID", "FAILED", "MANUAL_REVIEW") and not admin_order_has_provider(ch) and str(ch.partner_status or "").upper() not in ("APPROVED", "GIFT_READY")]
            if not eligible:
                return {"ok": False, "already_processed": True, "batch_code": bc, "text": f"Giỏ hàng này đã được duyệt trước đó (#{bc}).", "alert_text": "Giỏ hàng này đã được duyệt trước đó!"}
            if batch is not None:
                cur_st = str(batch.status or "").upper()
                if cur_st not in ("PAID", "FAILED", "MANUAL_REVIEW"):
                    return {"ok": False, "already_processed": True, "batch_code": bc, "text": f"Giỏ hàng #{bc} đang ở trạng thái {cur_st}, không thể duyệt lại."}
                upd_cnt = db.query(models.CartBatch).filter(models.CartBatch.batch_code == bc, models.CartBatch.status == cur_st, models.CartBatch.paid_at.is_not(None)).update({models.CartBatch.status: "PROCESSING"}, synchronize_session=False)
                if upd_cnt != 1:
                    db.rollback()
                    return {"ok": False, "already_processed": True, "batch_code": bc, "text": f"Giỏ hàng này đã được duyệt trước đó (#{bc})."}
                zalo_for_notify = str(batch.zalo or "").strip()
                total_amt_for_notify = int(batch.total_amount or 0)
            else:
                total_amt_for_notify = sum(int(c.amount or 0) for c in children)
            eligible_ids = [ch.order_id for ch in eligible]
            claimed = db.query(models.Order).filter(models.Order.order_id.in_(eligible_ids), models.Order.status.in_(("PAID", "FAILED", "MANUAL_REVIEW")), ~models.Order.partner_status.in_(("APPROVED", "GIFT_READY"))).update({models.Order.partner_status: "APPROVED"}, synchronize_session=False)
            if not claimed:
                db.rollback()
                return {"ok": False, "already_processed": True, "batch_code": bc, "text": f"Giỏ hàng này đã được duyệt trước đó (#{bc})."}

            for ch in children:
                child_ids.append(ch.order_id)
                if not zalo_for_notify and ch.zalo:
                    zalo_for_notify = str(ch.zalo).strip()
                if not direct_tg_chat_id:
                    direct_tg_chat_id = str(
                        getattr(ch, "telegram_chat_id", None)
                        or (ch.get_extra("customer_tg_chat_id") if hasattr(ch, "get_extra") else None)
                        or ""
                    ).strip()

            db.commit()
            claimed_batch = True
            break
        except OperationalError as op_exc:
            try:
                db.rollback()
            except Exception:
                pass
            if "locked" in str(op_exc).lower() and attempt < max_attempts - 1:
                time.sleep(random.uniform(0.01, 0.04))
                continue
            logger.error("[action_cart_batch_approve locked] bc=%s: %s", bc, op_exc)
            return {"ok": False, "batch_code": bc, "text": f"Lỗi khóa DB khi duyệt giỏ #{bc}, vui lòng thử lại."}
        except Exception as exc:
            try:
                db.rollback()
            except Exception:
                pass
            logger.error("[action_cart_batch_approve error] bc=%s: %s", bc, exc)
            return {"ok": False, "batch_code": bc, "text": f"Lỗi duyệt giỏ hàng #{bc}: {exc}"}
        finally:
            db.close()

    if not claimed_batch:
        return {
            "ok": False,
            "already_processed": True,
            "batch_code": bc,
            "text": f"Giỏ hàng này đã được duyệt trước đó (#{bc}).",
            "alert_text": "Giỏ hàng này đã được duyệt trước đó!",
        }

    # Step 2: Dispatch bundle children (CARTB...) or fulfill cart batch
    fulfill_err = ""
    try:
        if is_bundle and has_bundle_maps:
            from services.bundle_service import dispatch_bundle_children
            dispatch_bundle_children(bc, db=None, force=False)
        else:
            from services.fulfillment import fulfill_cart_batch
            fulfill_cart_batch(bc, force=False)
            if bc.startswith("CARTB"):
                try:
                    from services.bundle_service import dispatch_bundle_children
                    dispatch_bundle_children(bc, db=None, force=False)
                except Exception:
                    pass
    except Exception as f_exc:
        fulfill_err = str(f_exc)
        logger.warning("[action_cart_batch_approve fulfill warning] bc=%s: %s", bc, f_exc)

    # Step 3: Award affiliate commission for eligible children (strictly idempotent)
    db_post = models.SessionLocal()
    completed_cnt = 0
    processing_cnt = 0
    failed_cnt = 0
    total_cnt = 0
    child_lines: list[str] = []
    final_batch_status = "PAID"
    try:
        from services.fulfillment import award_affiliate_commission_if_eligible, sync_cart_batch_status
        batch_fresh, children_fresh, _ = _load_cart_batch_and_children(db_post, bc)
        for ch in children_fresh:
            try:
                award_affiliate_commission_if_eligible(db_post, ch)
            except Exception as aff_exc:
                logger.warning("[action_cart_batch_approve affiliate warning] oid=%s: %s", ch.order_id, aff_exc)
        try:
            db_post.commit()
        except Exception:
            db_post.rollback()

        if batch_fresh is not None:
            try:
                sync_cart_batch_status(db_post, bc)
                db_post.refresh(batch_fresh)
            except Exception:
                pass
            final_batch_status = str(batch_fresh.status or "PAID").strip().upper()
            total_amt_for_notify = int(batch_fresh.total_amount or total_amt_for_notify)

        total_cnt = len(children_fresh)
        for idx, ch in enumerate(children_fresh, 1):
            st_u = str(ch.status or "PAID").strip().upper()
            ps_u = str(ch.partner_status or "").strip().upper()
            if st_u in ("COMPLETED", "DONE", "SUCCESS"):
                completed_cnt += 1
            elif st_u == "FAILED" or ps_u == "FAILED":
                failed_cnt += 1
            else:
                processing_cnt += 1
            svc_lbl = _SERVICE_LABELS.get(str(ch.service_type or "").lower(), str(ch.service_type or "DV"))
            tgt_d = _order_target_display(ch) or "N/A"
            if len(tgt_d) > 26:
                tgt_d = tgt_d[:23] + "..."
            child_lines.append(
                f"{idx}. {_status_icon(st_u)} <b>#{_esc(ch.order_id)}</b> — {_esc(svc_lbl)} (<code>{_esc(tgt_d)}</code>) → <b>{_esc(st_u)}</b>"
            )
    except Exception as post_exc:
        try:
            db_post.rollback()
        except Exception:
            pass
        logger.warning("[action_cart_batch_approve post warning] bc=%s: %s", bc, post_exc)
    finally:
        db_post.close()

    # Step 4: Notify customer via @huonglyai_bot
    try:
        from services.telegram_customer_service import notify_customer_order_status
        notify_customer_order_status(
            {
                "batch_code": bc,
                "order_id": bc,
                "zalo": zalo_for_notify,
                "total_amount": total_amt_for_notify,
                "amount": total_amt_for_notify,
                "package_name": f"Giỏ hàng #{bc} ({total_cnt} dịch vụ)",
                "customer_tg_chat_id": direct_tg_chat_id,
            },
            event_type="PAID",
        )
    except Exception as notify_exc:
        logger.warning("[action_cart_batch_approve customer notify warning] bc=%s: %s", bc, notify_exc)

    # Step 5: Invalidate leaderboard & runtime caches
    _invalidate_leaderboard_cache_safe()

    activated_cnt = completed_cnt + processing_cnt
    html_lines = [
        f"✅ <b>ĐÃ DUYỆT GIỎ HÀNG #{_esc(bc)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"• Tổng thanh toán: <b>{_esc(_fmt_vnd(total_amt_for_notify))}</b>",
        f"• Kích hoạt thành công: <b>{activated_cnt}/{total_cnt}</b> đơn con (Hoàn tất: <b>{completed_cnt}</b> • Đang chạy: <b>{processing_cnt}</b> • Lỗi: <b>{failed_cnt}</b>)",
        f"• Trạng thái giỏ: <b>{_esc(final_batch_status)}</b>",
    ]
    if zalo_for_notify:
        html_lines.append(f"• Zalo khách: <code>{_esc(zalo_for_notify)}</code>")
    if fulfill_err:
        html_lines.append(f"• ⚠️ Lưu ý chạy đơn: <code>{_esc(fulfill_err[:140])}</code>")
    if child_lines:
        html_lines.append("━━━━━━━━━━━━━━━━━━")
        html_lines.extend(child_lines[:12])
        if len(child_lines) > 12:
            html_lines.append(f"<i>...và {len(child_lines) - 12} đơn con khác</i>")

    kb_rows = []
    act_row = [{"text": "📋 Xem Đơn Con", "callback_data": _safe_cb("adm:cart:", bc)}]
    if failed_cnt > 0:
        act_row.append({"text": f"🔁 Thử Lại Lỗi ({failed_cnt})", "callback_data": _safe_cb("o:cartretry:", bc)})
    kb_rows.append(act_row)
    kb_rows.append([{"text": "🏠 Menu Admin", "callback_data": "m:home"}])

    alert_text = f"✅ Đã duyệt giỏ #{bc}: kích hoạt {activated_cnt}/{total_cnt} đơn con!"
    return {
        "ok": True,
        "batch_code": bc,
        "status": final_batch_status,
        "stats": {
            "total": total_cnt,
            "activated": activated_cnt,
            "completed": completed_cnt,
            "processing": processing_cnt,
            "failed": failed_cnt,
        },
        "alert_text": alert_text,
        "text": alert_text,
        "html_text": "\n".join(html_lines),
        "reply_markup": {"inline_keyboard": kb_rows},
    }


def action_cart_batch_cancel(batch_code: str) -> dict:
    """
    Atomically cancel a PENDING CartBatch + all PENDING child orders, and idempotently
    release any consumed `RefundVoucher` balance back to ACTIVE (safe against double-cancel).
    """
    import random
    import models
    from sqlalchemy.exc import OperationalError

    bc = str(batch_code or "").strip().lstrip("#").upper()
    if not bc:
        return {"ok": False, "text": "Thiếu mã giỏ hàng."}

    cancellable_statuses = ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID", "EXPIRED")
    cancelled_children = 0
    voucher_released = False
    voucher_code = ""
    total_amt = 0

    max_attempts = 10
    for attempt in range(max_attempts):
        db = models.SessionLocal()
        try:
            batch, children, _ = _load_cart_batch_and_children(db, bc)
            if batch is None and not children:
                return {"ok": False, "not_found": True, "text": f"Không tìm thấy giỏ hàng #{bc}."}

            if batch is not None:
                cur_st = str(batch.status or "PENDING").strip().upper()
                if cur_st == "CANCELLED":
                    return {
                        "ok": False,
                        "already_processed": True,
                        "status": "CANCELLED",
                        "batch_code": bc,
                        "text": f"Giỏ hàng #{bc} đã được hủy trước đó.",
                        "alert_text": f"Giỏ hàng #{bc} đã hủy trước đó!",
                    }
                if cur_st in ("PAID", "COMPLETED", "DONE", "SUCCESS", "PROCESSING", "PARTIAL_COMPLETED"):
                    return {
                        "ok": False,
                        "already_processed": True,
                        "status": cur_st,
                        "batch_code": bc,
                        "text": f"Giỏ hàng #{bc} đã ở trạng thái {cur_st}, không thể hủy.",
                        "alert_text": f"Giỏ #{bc} đã {cur_st}, không thể hủy!",
                    }
                upd_cnt = (
                    db.query(models.CartBatch)
                    .filter(
                        models.CartBatch.batch_code == bc,
                        models.CartBatch.status.in_(cancellable_statuses),
                    )
                    .update({models.CartBatch.status: "CANCELLED"}, synchronize_session=False)
                )
                if upd_cnt != 1:
                    db.rollback()
                    return {
                        "ok": False,
                        "already_processed": True,
                        "batch_code": bc,
                        "text": f"Giỏ hàng #{bc} đã được xử lý trước đó.",
                        "alert_text": f"Giỏ hàng #{bc} đã xử lý trước đó!",
                    }
                voucher_code = str(batch.voucher_code or "").strip().upper()
                total_amt = int(batch.total_amount or 0)
            else:
                pend_ids = [
                    ch.order_id
                    for ch in children
                    if str(ch.status or "PENDING").strip().upper() in cancellable_statuses
                ]
                if not pend_ids:
                    return {
                        "ok": False,
                        "already_processed": True,
                        "batch_code": bc,
                        "text": f"Giỏ hàng #{bc} đã được xử lý trước đó.",
                        "alert_text": f"Giỏ hàng #{bc} đã xử lý trước đó!",
                    }
                total_amt = sum(int(c.amount or 0) for c in children)

            now_dt = models.now_gmt7()
            for ch in children:
                ch_st = str(ch.status or "PENDING").strip().upper()
                if ch_st in cancellable_statuses:
                    ch.status = "CANCELLED"
                    ch.partner_status = "CANCELLED"
                    ch.cancel_reason = "Admin hủy giỏ hàng qua Telegram"
                    if hasattr(ch, "updated_at"):
                        ch.updated_at = now_dt
                    cancelled_children += 1

            if hasattr(models, "BundleOrderMap"):
                db.query(models.BundleOrderMap).filter(
                    models.BundleOrderMap.parent_order_code == bc,
                    models.BundleOrderMap.status.in_(("PENDING", "WAITING_PAYMENT")),
                ).update({models.BundleOrderMap.status: "CANCELLED"}, synchronize_session=False)

            # Idempotent RefundVoucher release (batch code + any child order codes)
            if models.release_refund_voucher_for_order(db, order_id=bc):
                voucher_released = True
            for ch in children:
                if models.release_refund_voucher_for_order(db, order_id=ch.order_id):
                    voucher_released = True

            db.commit()
            break
        except OperationalError as op_exc:
            try:
                db.rollback()
            except Exception:
                pass
            if "locked" in str(op_exc).lower() and attempt < max_attempts - 1:
                time.sleep(random.uniform(0.01, 0.04))
                continue
            logger.error("[action_cart_batch_cancel locked] bc=%s: %s", bc, op_exc)
            return {"ok": False, "batch_code": bc, "text": f"Lỗi khóa DB khi hủy giỏ #{bc}."}
        except Exception as exc:
            try:
                db.rollback()
            except Exception:
                pass
            logger.error("[action_cart_batch_cancel error] bc=%s: %s", bc, exc)
            return {"ok": False, "batch_code": bc, "text": f"Lỗi hủy giỏ hàng #{bc}: {exc}"}
        finally:
            db.close()

    _invalidate_leaderboard_cache_safe()

    html_lines = [
        f"❌ <b>ĐÃ HỦY GIỎ HÀNG #{_esc(bc)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"• Giá trị giỏ: <b>{_esc(_fmt_vnd(total_amt))}</b>",
        f"• Đã hủy: <b>{cancelled_children}</b> đơn con",
    ]
    if voucher_released:
        v_note = f"<code>{_esc(voucher_code)}</code>" if voucher_code else "Voucher đã tạm trừ"
        html_lines.append(f"• 🎟 Hoàn trả Voucher: {v_note} → <b>ACTIVE</b> (hoàn 100% số dư tạm trừ)")
    elif voucher_code:
        html_lines.append(f"• 🎟 Voucher: <code>{_esc(voucher_code)}</code> (đã kiểm tra trạng thái)")

    kb = {
        "inline_keyboard": [[
            {"text": "📋 Xem Đơn Con", "callback_data": _safe_cb("adm:cart:", bc)},
            {"text": "🏠 Menu Admin", "callback_data": "m:home"},
        ]]
    }
    alert_text = f"❌ Đã hủy giỏ hàng #{bc} ({cancelled_children} đơn con)."
    return {
        "ok": True,
        "batch_code": bc,
        "status": "CANCELLED",
        "cancelled_children": cancelled_children,
        "voucher_released": voucher_released,
        "voucher_code": voucher_code,
        "alert_text": alert_text,
        "text": alert_text,
        "html_text": "\n".join(html_lines),
        "reply_markup": kb,
    }


def action_cart_batch_ban(batch_code: str) -> dict:
    """Ban customer Zalo phone and IP address extracted from CartBatch/first child in both FirewallRule and Blacklist."""
    import models

    bc = str(batch_code or "").strip().lstrip("#").upper()
    if not bc:
        return {"ok": False, "text": "Thiếu mã giỏ hàng."}

    db = models.SessionLocal()
    try:
        batch, children, _ = _load_cart_batch_and_children(db, bc)
        if batch is None and not children:
            return {"ok": False, "text": f"Không tìm thấy giỏ hàng #{bc}."}
        first_ch = children[0] if children else None
        zalo_val = str(getattr(batch, "zalo", None) or "").strip()
        ip_val = str(getattr(batch, "ip_address", None) or "").strip()
        for ch in children:
            if not zalo_val and ch.zalo:
                zalo_val = str(ch.zalo).strip()
            if not ip_val:
                cand_ip = str(
                    getattr(ch, "ip_address", None)
                    or (ch.get_extra("ip") if hasattr(ch, "get_extra") else None)
                    or ""
                ).strip()
                if cand_ip:
                    ip_val = cand_ip
            if zalo_val and ip_val:
                break
        if not ip_val and first_ch is not None:
            ip_val = str(getattr(first_ch, "ip_address", None) or "").strip()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()

    reason = f"Admin chặn qua Telegram (giỏ hàng #{bc})"
    banned: list[str] = []

    if zalo_val:
        try:
            from services.firewall_service import add_firewall_rule
            add_firewall_rule("phone", zalo_val, reason=reason)
        except Exception as fw_exc:
            logger.warning("[action_cart_batch_ban firewall phone warning] bc=%s: %s", bc, fw_exc)
        try:
            models.add_to_blacklist("phone", zalo_val, reason=reason)
        except Exception as bl_exc:
            logger.warning("[action_cart_batch_ban blacklist phone warning] bc=%s: %s", bc, bl_exc)
        banned.append(f"Zalo:{zalo_val}")

    if ip_val:
        try:
            from services.firewall_service import add_firewall_rule
            add_firewall_rule("ip", ip_val, reason=reason)
        except Exception as fw_exc:
            logger.warning("[action_cart_batch_ban firewall ip warning] bc=%s: %s", bc, fw_exc)
        try:
            models.add_to_blacklist("ip", ip_val, reason=reason)
        except Exception as bl_exc:
            logger.warning("[action_cart_batch_ban blacklist ip warning] bc=%s: %s", bc, bl_exc)
        banned.append(f"IP:{ip_val}")

    if not banned:
        return {"ok": False, "batch_code": bc, "text": f"Giỏ hàng #{bc} không có SĐT Zalo hoặc IP hợp lệ để chặn."}

    return {
        "ok": True,
        "batch_code": bc,
        "banned": banned,
        "text": f"🚫 Đã chặn từ giỏ hàng #{bc}: {', '.join(banned)}.",
    }


def action_cart_batch_retry_failed(batch_code: str) -> tuple[bool, str]:
    """Retry all FAILED child orders inside a CartBatch."""
    import models
    bc = str(batch_code or "").strip().lstrip("#").upper()
    db = models.SessionLocal()
    try:
        _, children, _ = _load_cart_batch_and_children(db, bc)
        failed_ids = [
            ch.order_id
            for ch in children
            if str(ch.status or "").strip().upper() == "FAILED"
            or str(ch.partner_status or "").strip().upper() == "FAILED"
        ]
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()

    if not failed_ids:
        return True, f"Giỏ #{bc} không có đơn con nào bị lỗi (FAILED)."

    ok_cnt = 0
    for oid in failed_ids:
        ok_one, _ = _action_order_retry(oid)
        if ok_one:
            ok_cnt += 1
    try:
        from services.fulfillment import sync_cart_batch_status
        sync_cart_batch_status(None, bc)
    except Exception:
        pass
    return ok_cnt > 0, f"Đã thử lại {len(failed_ids)} đơn lỗi trong giỏ #{bc} (thành công {ok_cnt}/{len(failed_ids)})."


# ==============================================================================
# PHÂN KHU 3: DỊCH VỤ & BẢNG GIÁ (m:svc, s:*)
# ==============================================================================

def _get_live_services_enabled(cfg: dict = None) -> dict:
    try:
        from routes.admin import get_services_enabled
        active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
        se = get_services_enabled(active_cfg.get("services_enabled"))
        if isinstance(se, dict):
            return se
    except Exception:
        pass
    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
    se = active_cfg.get("services_enabled") if isinstance(active_cfg.get("services_enabled"), dict) else {}
    return {k: (se.get(k, True) is not False) for k in ("chungsuc", "hotlike", "locket", "mxh", "premium")}


def _render_services_hub() -> tuple[str, dict]:
    cfg = _get_cfg()
    se = _get_live_services_enabled(cfg)
    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
    if "hotlike" not in se:
        se["hotlike"] = bool((hl_cfg.get("fire") or {}).get("enabled", True) or (hl_cfg.get("moment") or {}).get("enabled", True))

    def _badge(val):
        return "🟢 BẬT" if val else "🔴 TẮT"

    text = (
        "🎛 <b>DỊCH VỤ & BẢNG GIÁ</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Bấm công tắc bên dưới để Bật/Tắt nhanh từng mảng (đồng bộ tức thì lên Web & DB):\n"
        f"• Chung Sức: <b>{_badge(se.get('chungsuc', True))}</b>\n"
        f"• Tăng Hot: <b>{_badge(se.get('hotlike', True))}</b>\n"
        f"• Locket Gold: <b>{_badge(se.get('locket', True))}</b>\n"
        f"• Mạng Xã Hội: <b>{_badge(se.get('mxh', True))}</b>\n"
        f"• Chợ Premium: <b>{_badge(se.get('premium', True))}</b>"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": f"{'🟢' if se.get('chungsuc', True) else '🔴'} Chung Sức", "callback_data": "s:tg:chungsuc"},
                {"text": f"{'🟢' if se.get('hotlike', True) else '🔴'} Tăng Hot", "callback_data": "s:tg:hotlike"},
            ],
            [
                {"text": f"{'🟢' if se.get('locket', True) else '🔴'} Locket Gold", "callback_data": "s:tg:locket"},
                {"text": f"{'🟢' if se.get('mxh', True) else '🔴'} MXH", "callback_data": "s:tg:mxh"},
            ],
            [
                {"text": f"{'🟢' if se.get('premium', True) else '🔴'} Chợ Premium", "callback_data": "s:tg:premium"},
            ],
            [
                {"text": "🎮 Giá Chung Sức & Hot", "callback_data": "s:cs"},
                {"text": "💛 Locket & Token", "callback_data": "s:lk"},
            ],
            [
                {"text": "🚀 Giá & Nền Tảng MXH", "callback_data": "s:mxh"},
                {"text": "💎 Quản Lý Chợ Premium", "callback_data": "s:pr"},
            ],
            [
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ],
        ]
    }
    return text, kb


def _render_chungsuc_hotlike_screen() -> tuple[str, dict]:
    cfg = _get_cfg()
    pkgs = cfg.get("chungsuc_packages") if isinstance(cfg.get("chungsuc_packages"), dict) else {}
    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
    mg_cfg = cfg.get("margin_guard") if isinstance(cfg.get("margin_guard"), dict) else {}
    mg_on = mg_cfg.get("enabled", True) is not False

    lines = ["🎮 <b>BẢNG GIÁ CHUNG SỨC & TĂNG HOT</b>", "━━━━━━━━━━━━━━━━━━"]
    edit_btns = []
    if pkgs:
        lines.append("<b>1. Các gói Chung Sức:</b>")
        for k, p in pkgs.items():
            if not isinstance(p, dict):
                continue
            pname = str(p.get("name") or k)
            price = int(p.get("price") or 0)
            lines.append(f"• {_esc(pname)} (<code>{_esc(k)}</code>): <b>{_esc(_fmt_vnd(price))}</b>")
            cb = _safe_cb("s:cse:", k)
            if len(edit_btns) < 6:
                edit_btns.append({"text": f"✏️ {pname[:14]}", "callback_data": cb})
    else:
        lines.append("<i>Chưa có gói Chung Sức trong config.</i>")

    lines.append("\n<b>2. Tăng Hot (/1.000):</b>")
    for hl_key, hl_name in (("fire", "Hot Lửa"), ("moment", "Hot Khoảnh Khắc")):
        sc = hl_cfg.get(hl_key) if isinstance(hl_cfg.get(hl_key), dict) else {}
        mother = int(sc.get("mother_price_per_thousand") or 0)
        markup = int(sc.get("markup_percent") or 200)
        sale_p = int(sc.get("sale_price_per_thousand") or ((mother * markup + 99) // 100 if mother else 0))
        lines.append(f"• {hl_name}: Bán <b>{_esc(_fmt_vnd(sale_p))}/1k</b> (Gốc {_esc(_fmt_vnd(mother))} • Markup {markup}%)")

    lines.append(f"\n🛡 <b>Margin Guard:</b> {'🟢 BẬT' if mg_on else '🔴 TẮT'} (Lãi min {mg_cfg.get('min_margin_pct', 20)}%)")

    kb_rows = [
        [
            {"text": "-10% CS", "callback_data": "s:csp:-10"},
            {"text": "-5% CS", "callback_data": "s:csp:-5"},
        ],
        [
            {"text": "+5% CS", "callback_data": "s:csp:5"},
            {"text": "+10% CS", "callback_data": "s:csp:10"},
        ],
    ]
    for i in range(0, len(edit_btns), 2):
        kb_rows.append(edit_btns[i:i + 2])
    kb_rows.append([
        {"text": "✏️ Giá Hot Lửa", "callback_data": "s:cse:hl_fire"},
        {"text": "✏️ Giá Hot Khoảnh Khắc", "callback_data": "s:cse:hl_moment"},
    ])
    kb_rows.append([
        {"text": "🔄 Refresh Hotlike", "callback_data": "s:hlref"},
        {"text": f"🛡 {'Tắt' if mg_on else 'Bật'} Margin Guard", "callback_data": "s:mgtg"},
    ])
    kb_rows.append([
        {"text": "⚡ Chạy Margin Guard", "callback_data": "s:mgrun"},
    ])
    kb_rows.append([
        {"text": "🔙 Dịch Vụ", "callback_data": "m:svc"},
        {"text": "🏠 Menu", "callback_data": "m:home"},
    ])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def _action_chungsuc_percent(pct: float) -> tuple[bool, str]:
    cfg = _get_cfg()
    pkgs = cfg.get("chungsuc_packages")
    if not isinstance(pkgs, dict) or not pkgs:
        return False, "Chưa có gói Chung Sức để điều chỉnh."
    mult = 1.0 + (pct / 100.0)
    for _, p in pkgs.items():
        if isinstance(p, dict):
            old_p = int(p.get("price") or 0)
            new_p = max(1000, int(round((old_p * mult) / 1000.0) * 1000))
            p["price"] = new_p
            p["price_formatted"] = _fmt_vnd(new_p)
    _save_cfg(cfg, sync_github=False)
    sign = "+" if pct > 0 else ""
    return True, f"Đã điều chỉnh giá Chung Sức {sign}{pct:g}%!"


def _action_chungsuc_or_hotlike_price(key: str, raw_input: str) -> tuple[bool, str]:
    txt = str(raw_input or "").strip()
    is_pct = txt.endswith("%")
    num_str = re.sub(r"[^0-9]", "", txt)
    if not num_str:
        return False, "Vui lòng nhập số tiền hợp lệ (VD: 25000 hoặc 180%)."
    val = int(num_str)
    if val <= 0:
        return False, "Giá trị phải lớn hơn 0."

    cfg = _get_cfg()
    if key in ("hl_fire", "hl_moment"):
        hl_key = "fire" if key == "hl_fire" else "moment"
        hl_cfg = cfg.setdefault("hotlike_services", {})
        svc = hl_cfg.setdefault(hl_key, {"enabled": True, "min_quantity": 2000})
        mother = int(svc.get("mother_price_per_thousand") or 0)
        if is_pct:
            svc["markup_percent"] = max(0, min(1000, val))
            if mother > 0:
                svc["sale_price_per_thousand"] = (mother * svc["markup_percent"] + 99) // 100
        else:
            svc["sale_price_per_thousand"] = val
            if mother > 0:
                svc["markup_percent"] = max(0, min(1000, int(round(val * 100.0 / mother))))
        _save_cfg(cfg, sync_github=False)
        return True, f"Đã cập nhật giá Tăng Hot ({hl_key}): {val:,}{'%' if is_pct else 'đ/1k'}"

    pkgs = cfg.get("chungsuc_packages") if isinstance(cfg.get("chungsuc_packages"), dict) else {}
    if key not in pkgs or not isinstance(pkgs[key], dict):
        return False, f"Không tìm thấy gói Chung Sức '{key}'."
    pkgs[key]["price"] = val
    pkgs[key]["price_formatted"] = _fmt_vnd(val)
    _save_cfg(cfg, sync_github=False)
    return True, f"Đã cập nhật gói {pkgs[key].get('name', key)} → {_fmt_vnd(val)}"


def _render_locket_screen() -> tuple[str, dict]:
    cfg = _get_cfg()
    pay = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    l_pkgs = cfg.get("locket_packages") or pay.get("locket_packages") or pay.get("packages") or {}
    with_dns = l_pkgs.get("with_dns") if isinstance(l_pkgs.get("with_dns"), dict) else {}
    no_dns = l_pkgs.get("no_dns") if isinstance(l_pkgs.get("no_dns"), dict) else {}
    price_with = int(with_dns.get("price") or 30000)
    price_no = int(no_dns.get("price") or 10000)
    toks = _get_locket_tokens_list(cfg)

    text = (
        "💛 <b>LOCKET GOLD & KHO TOKEN</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"• <b>Giữ Gold (with_dns):</b> {_esc(_fmt_vnd(price_with))}\n"
        f"• <b>Không Giữ Gold (no_dns):</b> {_esc(_fmt_vnd(price_no))}\n"
        f"• <b>Token Locket khả dụng:</b> <code>{len(toks)}</code> token\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<i>Bấm 'Nạp Token Locket' rồi dán danh sách token hoặc gửi file .txt trực tiếp!</i>"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": "✏️ Sửa Giá Giữ Gold", "callback_data": "s:lkp:with_dns"},
                {"text": "✏️ Sửa Giá Không Giữ", "callback_data": "s:lkp:no_dns"},
            ],
            [
                {"text": "🔑 Nạp Token Locket (.txt / dán)", "callback_data": "s:lktok"},
            ],
            [
                {"text": "🔙 Dịch Vụ", "callback_data": "m:svc"},
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ],
        ]
    }
    return text, kb


def _action_locket_price(pkg_id: str, raw_price: str) -> tuple[bool, str]:
    digits = re.sub(r"[^0-9]", "", str(raw_price or ""))
    if not digits:
        return False, "Giá tiền phải là số nguyên dương."
    price = int(digits)
    if price <= 0:
        return False, "Giá tiền phải lớn hơn 0."

    cfg = _get_cfg()
    l_pkgs = cfg.setdefault("locket_packages", {})
    if pkg_id not in l_pkgs or not isinstance(l_pkgs[pkg_id], dict):
        l_pkgs[pkg_id] = {
            "id": pkg_id,
            "name": "Giữ Gold (Vĩnh Viễn)" if pkg_id == "with_dns" else "Không Giữ Gold",
        }
    l_pkgs[pkg_id]["price"] = price
    l_pkgs[pkg_id]["price_formatted"] = _fmt_vnd(price)

    pay_pkgs = cfg.get("payment", {}).get("packages")
    if isinstance(pay_pkgs, dict) and isinstance(pay_pkgs.get(pkg_id), dict):
        pay_pkgs[pkg_id]["price"] = price
        pay_pkgs[pkg_id]["price_formatted"] = _fmt_vnd(price)

    _save_cfg(cfg, sync_github=False)
    return True, f"Đã cập nhật giá Locket ({pkg_id}) → {_fmt_vnd(price)}"


def _render_mxh_screen() -> tuple[str, dict]:
    cfg = _get_cfg()
    tt_cfg = cfg.get("tangtim") if isinstance(cfg.get("tangtim"), dict) else {}
    margin_pct = float(tt_cfg.get("margin_percent", 50))
    services = cfg.get("services") if isinstance(cfg.get("services"), list) else []

    plat_stats = {}
    active_total = 0
    for s in services:
        if not isinstance(s, dict):
            continue
        plat = str(s.get("platform") or "other").strip().lower()
        is_act = bool(s.get("active", True))
        if is_act:
            active_total += 1
        bucket = plat_stats.setdefault(plat, {"total": 0, "active": 0})
        bucket["total"] += 1
        if is_act:
            bucket["active"] += 1

    lines = [
        "🚀 <b>DỊCH VỤ MẠNG XÃ HỘI (TANGTIM)</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"• Biên lợi nhuận hiện tại: <b>+{margin_pct:g}%</b>",
        f"• Dịch vụ MXH đang bật: <b>{active_total}/{len(services)}</b>",
    ]
    plat_btns = []
    for plat, st in sorted(plat_stats.items()):
        icon = "🟢" if st["active"] > 0 else "🔴"
        lines.append(f"  {icon} <b>{_esc(plat.upper())}</b>: {st['active']}/{st['total']} đang bật")
        plat_btns.append({"text": f"{icon} {plat.title()} ({st['active']}/{st['total']})", "callback_data": _safe_cb("s:mxhpl:", plat)})

    kb_rows = [
        [
            {"text": "✏️ Sửa % Biên Lợi Nhuận", "callback_data": "s:mxhmk"},
            {"text": "🔄 Đồng Bộ Giá TangTim", "callback_data": "s:mxhsync"},
        ]
    ]
    for i in range(0, len(plat_btns), 2):
        kb_rows.append(plat_btns[i:i + 2])
    kb_rows.append([{"text": "🔙 Dịch Vụ", "callback_data": "m:svc"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def _action_mxh_margin(raw_val: str) -> tuple[bool, str]:
    try:
        pct = float(str(raw_val or "").replace("%", "").strip())
    except ValueError:
        return False, "Tỷ lệ % không hợp lệ (VD: 50)."
    if pct < 0 or pct > 1000:
        return False, "Tỷ lệ % phải từ 0 đến 1000."
    cfg = _get_cfg()
    cfg.setdefault("tangtim", {})["margin_percent"] = pct
    try:
        import app as app_mod
        cfg = app_mod.recalculate_service_prices(cfg)
    except Exception:
        pass
    _save_cfg(cfg, sync_github=False)
    return True, f"Đã cập nhật biên lợi nhuận MXH thành +{pct:g}%!"


def _action_mxh_sync() -> tuple[bool, str]:
    try:
        import app as app_mod
        raw_services = app_mod.tangtim_fetch_all_services()
        if not raw_services or not isinstance(raw_services, list):
            return False, "Không thể kết nối máy chủ TangTim."
        cfg = _get_cfg()
        tt_cfg = cfg.get("tangtim", {})
        margin_percent = float(tt_cfg.get("margin_percent", 50))
        multiplier = 1.0 + (margin_percent / 100.0)
        usd_rate = float(tt_cfg.get("usd_rate", 25500))
        existing = {str(s.get("id") or s.get("service_id")): s for s in cfg.get("services", []) if isinstance(s, dict)}
        updated_cnt = 0
        for rs in raw_services:
            sid = str(rs.get("service") or rs.get("service_id") or "")
            if sid in existing:
                rate_usd = float(rs.get("rate") or 0)
                base_p = round(rate_usd * usd_rate / 1000.0, 4)
                sell_p = max(0.01, round(base_p * multiplier, 2))
                existing[sid]["base_price"] = base_p
                existing[sid]["price_per_unit"] = sell_p
                existing[sid]["is_maintenance"] = bool(rs.get("is_maintenance", False))
                updated_cnt += 1
        _save_cfg(cfg, sync_github=False)
        return True, f"Đã đồng bộ giá & bảo trì {updated_cnt} dịch vụ từ TangTim!"
    except Exception as exc:
        return False, f"Lỗi đồng bộ TangTim: {exc}"


def _action_mxh_platform_toggle(plat: str) -> tuple[bool, str]:
    target = str(plat or "").strip().lower()
    cfg = _get_cfg()
    services = cfg.get("services") if isinstance(cfg.get("services"), list) else []
    matching = [s for s in services if isinstance(s, dict) and str(s.get("platform") or "other").strip().lower() == target]
    if not matching:
        return False, f"Không có dịch vụ thuộc nền tảng {target}."
    any_active = any(bool(s.get("active", True)) for s in matching)
    new_state = not any_active
    for s in matching:
        s["active"] = new_state
    _save_cfg(cfg, sync_github=False)
    return True, f"Đã {'BẬT' if new_state else 'TẮT'} {len(matching)} dịch vụ {target.upper()}!"


def _render_premium_screen() -> tuple[str, dict]:
    cfg = _get_cfg()
    se = _get_live_services_enabled(cfg)
    market_on = se.get("premium", True)
    prem = _load_premium_services_live(cfg)

    lines = [
        "💎 <b>QUẢN LÝ CHỢ PREMIUM</b>",
        f"• Công tắc tổng Chợ Premium: <b>{'🟢 ĐANG BẬT' if market_on else '🔴 ĐÃ TẮT'}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    kb_rows = [
        [{"text": f"{'🔴 Tắt' if market_on else '🟢 Bật'} Tổng Chợ Premium", "callback_data": "s:tg:premium"}]
    ]
    if not prem:
        lines.append("<i>Chưa có dịch vụ nào trong Chợ Premium.</i>")
    else:
        for sid, svc in prem.items():
            if not isinstance(svc, dict):
                continue
            active = svc.get("active", True) is not False
            sname = str(svc.get("name") or sid)
            pkg_cnt = len(svc.get("packages") or {})
            lines.append(f"{'🟢' if active else '🔴'} <b>{_esc(sname)}</b> (<code>{_esc(sid)}</code> • {pkg_cnt} gói)")
            kb_rows.append([
                {"text": f"{'🟢' if active else '🔴'} {sname[:16]}", "callback_data": _safe_cb("s:prt:", sid)},
                {"text": f"📦 Xem Gói ({pkg_cnt})", "callback_data": _safe_cb("s:prv:", sid)},
            ])

    kb_rows.append([{"text": "🔙 Dịch Vụ", "callback_data": "m:svc"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def _render_premium_service_detail(sid: str) -> tuple[str, dict]:
    cfg = _get_cfg()
    prem = _load_premium_services_live(cfg)
    svc = prem.get(sid)
    if not isinstance(svc, dict):
        return f"❌ Không tìm thấy dịch vụ Premium '{_esc(sid)}'.", {"inline_keyboard": [[{"text": "🔙 Chợ Premium", "callback_data": "s:pr"}]]}

    sname = str(svc.get("name") or sid)
    pkgs = svc.get("packages") if isinstance(svc.get("packages"), dict) else {}
    lines = [
        f"💎 <b>DỊCH VỤ: {_esc(sname)}</b> (<code>{_esc(sid)}</code>)",
        "━━━━━━━━━━━━━━━━━━",
    ]
    kb_rows = []
    svc_keys = list(prem.keys())
    svc_idx = svc_keys.index(sid) if sid in svc_keys else 0
    for idx, (pid, pkg) in enumerate(pkgs.items()):
        if not isinstance(pkg, dict):
            continue
        active = pkg.get("active", True) is not False
        pname = str(pkg.get("name") or pid)
        price = int(pkg.get("price") or 0)
        dur = str(pkg.get("duration") or "")
        lines.append(f"{'🟢' if active else '🔴'} <b>{_esc(pname)}</b> ({_esc(dur)}) — <b>{_esc(_fmt_vnd(price))}</b>")
        cb_tog = f"s:prpt:{sid}:{pid}"
        if len(cb_tog.encode("utf-8")) > 64:
            cb_tog = f"s:prpi:{svc_idx}:{idx}"
        cb_ed = f"s:prpe:{sid}:{pid}"
        if len(cb_ed.encode("utf-8")) > 64:
            cb_ed = f"s:prpi:{svc_idx}:{idx}:e"
        kb_rows.append([
            {"text": f"{'🟢' if active else '🔴'} {pname[:15]}", "callback_data": cb_tog},
            {"text": f"✏️ {_fmt_vnd(price)}", "callback_data": cb_ed},
        ])

    kb_rows.append([{"text": "➕ Thêm Gói Mới", "callback_data": _safe_cb("s:prpa:", sid)}])
    kb_rows.append([{"text": "🔙 Chợ Premium", "callback_data": "s:pr"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def _resolve_prem_pkg_by_idx(prem: dict, svc_idx: int, pkg_idx: int) -> tuple[str, str]:
    s_keys = list(prem.keys())
    if 0 <= svc_idx < len(s_keys):
        sid = s_keys[svc_idx]
        pkgs = (prem.get(sid) or {}).get("packages") or {}
        p_keys = list(pkgs.keys())
        if 0 <= pkg_idx < len(p_keys):
            return sid, p_keys[pkg_idx]
    return "", ""


# ==============================================================================
# PHÂN KHU 4: MÃ HOÀN TIỀN / VOUCHERS (m:vch, v:*)
# ==============================================================================

def _render_vouchers_screen(page: int = 1) -> tuple[str, dict]:
    import models
    res = models.list_refund_vouchers(None, status="ALL") or {}
    vouchers = res.get("vouchers") or []
    stats = res.get("stats") or {}

    pg = max(1, int(page or 1))
    per_page = 6
    total = len(vouchers)
    total_pages = max(1, (total + per_page - 1) // per_page)
    if pg > total_pages:
        pg = total_pages
    page_items = vouchers[(pg - 1) * per_page: pg * per_page]

    active_cnt = int(stats.get("active_count") or 0)
    active_rem = int(stats.get("active_remaining_amount") or stats.get("active_amount") or 0)

    lines = [
        f"🎟 <b>QUẢN LÝ MÃ HOÀN TIỀN (Trang {pg}/{total_pages})</b>",
        f"• Tổng mã: <b>{total}</b> | Đang khả dụng: <b>{active_cnt}</b> (Tổng dư: <b>{_esc(_fmt_vnd(active_rem))}</b>)",
        "━━━━━━━━━━━━━━━━━━",
    ]
    kb_rows = [[{"text": "➕ Tạo Voucher Mới", "callback_data": "v:new"}]]

    if not page_items:
        lines.append("<i>Chưa có mã hoàn tiền nào.</i>")
    else:
        for v in page_items:
            code = str(v.get("code") or "")
            st = str(v.get("status") or "").upper()
            rem = int(v.get("remaining_amount") if v.get("remaining_amount") is not None else (v.get("amount") or 0))
            init_amt = int(v.get("initial_amount") if v.get("initial_amount") is not None else (v.get("amount") or rem))
            st_icon = "🟢" if st == "ACTIVE" else ("✅" if st == "USED" else "🚫")
            bound = f" • SĐT: <code>{_esc(v.get('bound_target'))}</code>" if v.get("bound_target") else ""
            lines.append(
                f"{st_icon} <code>{_esc(code)}</code> | <b>{_esc(_fmt_vnd(rem))} / {_esc(_fmt_vnd(init_amt))}</b> [{_esc(st)}]{bound}"
            )
            row_btns = [
                {"text": f"🔍 {code}", "callback_data": _safe_cb("v:dt:", code)},
                {"text": "➕ Cộng Thêm Tiền", "callback_data": _safe_cb("v:tp:", code)},
            ]
            if st == "ACTIVE":
                row_btns.append({"text": "🚫 Thu Hồi", "callback_data": _safe_cb("v:rv:", code)})
            kb_rows.append(row_btns)

    nav = []
    if pg > 1:
        nav.append({"text": "⬅️ Trước", "callback_data": f"v:ls:{pg - 1}"})
    if pg < total_pages:
        nav.append({"text": "Sau ➡️", "callback_data": f"v:ls:{pg + 1}"})
    if nav:
        kb_rows.append(nav)
    kb_rows.append([{"text": "🔄 Làm Mới", "callback_data": "m:vch"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def _render_voucher_detail_screen(code: str, banner: str = "") -> tuple[str, dict]:
    import models
    clean_code = str(code or "").strip().upper()
    v = models.get_refund_voucher_by_code(None, clean_code)
    if not v:
        return (
            f"❌ Không tìm thấy mã voucher <code>{_esc(clean_code)}</code>.",
            {"inline_keyboard": [[{"text": "🔙 DS Voucher", "callback_data": "m:vch"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}]]},
        )

    st = str(v.get("status") or "ACTIVE").upper()
    rem = int(v.get("remaining_amount") if v.get("remaining_amount") is not None else (v.get("amount") or 0))
    init_amt = int(v.get("initial_amount") if v.get("initial_amount") is not None else (v.get("amount") or rem))
    used_amt = int(v.get("used_amount") if v.get("used_amount") is not None else max(0, init_amt - rem))
    st_icon = "🟢" if st == "ACTIVE" else ("✅" if st == "USED" else "🚫")
    bound = str(v.get("bound_target") or "").strip() or "Không ràng buộc"
    origin_order = str(v.get("order_code") or v.get("order_id") or "").strip() or "Tạo thủ công"
    note = str(v.get("note") or "").strip()
    history = v.get("usage_history") if isinstance(v.get("usage_history"), list) else []

    lines = []
    if banner:
        lines.append(banner)
        lines.append("━━━━━━━━━━━━━━━━━━")
    lines.extend([
        f"🎟 <b>CHI TIẾT VOUCHER <code>{_esc(v.get('code') or clean_code)}</code></b>",
        "━━━━━━━━━━━━━━━━━━",
        f"• Trạng thái: {st_icon} <b>{_esc(st)}</b>",
        f"• Số dư còn lại: <b>{_esc(_fmt_vnd(rem))} / {_esc(_fmt_vnd(init_amt))}</b>",
        f"• Đã sử dụng: <b>{_esc(_fmt_vnd(used_amt))}</b>",
        f"• Đơn gốc: <code>{_esc(origin_order)}</code>",
        f"• Ràng buộc: <code>{_esc(bound)}</code>",
    ])
    if note:
        lines.append(f"• Ghi chú: <i>{_esc(note[:220])}</i>")

    if history:
        lines.append("\n📜 <b>Lịch sử gần nhất:</b>")
        for h in history[-6:]:
            if not isinstance(h, dict):
                continue
            htype = str(h.get("type") or "").upper()
            if htype == "TOPUP":
                h_amt = int(h.get("amount") or 0)
                h_note = str(h.get("note") or "").strip()
                extra = f" — {_esc(h_note[:60])}" if h_note else ""
                lines.append(f"  🟢 <b>+{_esc(_fmt_vnd(h_amt))}</b> nạp thêm{extra}")
            else:
                h_oid = str(h.get("order_id") or h.get("order_code") or "Đơn hàng").strip()
                h_ded = int(h.get("deducted_amount") or h.get("deducted") or h.get("amount") or 0)
                lines.append(f"  🔹 Trừ <code>#{_esc(h_oid)}</code> (-{_esc(_fmt_vnd(h_ded))})")

    vcode = str(v.get("code") or clean_code)
    kb_rows = [
        [{"text": "➕ Cộng Thêm Tiền", "callback_data": _safe_cb("v:tp:", vcode)}],
    ]
    if st == "ACTIVE":
        kb_rows.append([
            {"text": "🚫 Thu Hồi Mã", "callback_data": _safe_cb("v:rv:", vcode)},
            {"text": "🗑 Xóa Vĩnh Viễn", "callback_data": _safe_cb("v:dl:", vcode)},
        ])
    else:
        kb_rows.append([{"text": "🗑 Xóa Vĩnh Viễn", "callback_data": _safe_cb("v:dl:", vcode)}])
    kb_rows.append([
        {"text": "🔙 DS Voucher", "callback_data": "m:vch"},
        {"text": "🏠 Menu Admin", "callback_data": "m:home"},
    ])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def _action_delete_voucher(code: str, force: bool = True) -> tuple[bool, str]:
    import models
    clean_code = str(code or "").strip().upper()
    if not clean_code:
        return False, "Thiếu mã voucher cần xóa. Cú pháp: /delvoucher &lt;MÃ&gt;"
    try:
        res = models.delete_refund_voucher(None, clean_code, force=force)
        if not isinstance(res, dict) or not res.get("ok"):
            err_msg = str((res or {}).get("error") or f"Không thể xóa mã {clean_code}.")
            return False, _esc(err_msg)
        try:
            import app as app_mod
            inv = getattr(app_mod, "invalidate_runtime_caches", None)
            if callable(inv):
                inv()
        except Exception:
            pass
        v = res.get("deleted_voucher") or {}
        vcode = str(v.get("code") or clean_code)
        st = str(v.get("status") or "").upper() or "UNKNOWN"
        rem = int(v.get("remaining_amount", v.get("amount", 0)) or 0)
        init_amt = int(v.get("initial_amount", rem) or rem)
        return True, (
            f"🗑 <b>ĐÃ XÓA VĨNH VIỄN VOUCHER <code>{_esc(vcode)}</code></b>\n"
            f"• Trạng thái lúc xóa: <b>{_esc(st)}</b>\n"
            f"• Số dư / Mệnh giá gốc: <b>{_esc(_fmt_vnd(rem))} / {_esc(_fmt_vnd(init_amt))}</b>\n"
            f"<i>(Các đơn hàng lịch sử từng áp mã này vẫn được bảo toàn nguyên vẹn.)</i>"
        )
    except Exception as exc:
        return False, f"Lỗi xóa voucher: {_esc(str(exc)[:180])}"


def _render_voucher_topup_menu(code: str, banner: str = "") -> tuple[str, dict]:
    import models
    clean_code = str(code or "").strip().upper()
    v = models.get_refund_voucher_by_code(None, clean_code)
    if not v:
        return (
            f"❌ Không tìm thấy mã voucher <code>{_esc(clean_code)}</code>.",
            {"inline_keyboard": [[{"text": "🔙 DS Voucher", "callback_data": "m:vch"}]]},
        )
    vcode = str(v.get("code") or clean_code)
    st = str(v.get("status") or "ACTIVE").upper()
    rem = int(v.get("remaining_amount") if v.get("remaining_amount") is not None else (v.get("amount") or 0))
    init_amt = int(v.get("initial_amount") if v.get("initial_amount") is not None else (v.get("amount") or rem))

    lines = []
    if banner:
        lines.append(banner)
        lines.append("━━━━━━━━━━━━━━━━━━")
    lines.extend([
        f"➕ <b>CỘNG THÊM TIỀN CHO VOUCHER <code>{_esc(vcode)}</code></b>",
        "━━━━━━━━━━━━━━━━━━",
        f"• Số dư hiện tại: <b>{_esc(_fmt_vnd(rem))} / {_esc(_fmt_vnd(init_amt))}</b>",
        f"• Trạng thái: <b>{_esc(st)}</b>",
    ])
    if st != "ACTIVE":
        lines.append("⚡ <i>Cộng tiền thành công sẽ tự động kích hoạt lại mã về ACTIVE.</i>")
    lines.append("\nChọn nhanh mệnh giá cộng thêm hoặc nhập số tiền tùy ý:")

    kb = {
        "inline_keyboard": [
            [
                {"text": "➕ +10.000đ", "callback_data": safe_callback_data("v:tpa:", vcode, ":10000")},
                {"text": "➕ +20.000đ", "callback_data": safe_callback_data("v:tpa:", vcode, ":20000")},
            ],
            [
                {"text": "➕ +50.000đ", "callback_data": safe_callback_data("v:tpa:", vcode, ":50000")},
                {"text": "➕ +100.000đ", "callback_data": safe_callback_data("v:tpa:", vcode, ":100000")},
            ],
            [
                {"text": "✍️ Nhập Số Tiền Tùy Ý", "callback_data": _safe_cb("v:tpc:", vcode)},
            ],
            [
                {"text": "🔍 Chi Tiết Mã", "callback_data": _safe_cb("v:dt:", vcode)},
                {"text": "🔙 DS Voucher", "callback_data": "m:vch"},
            ],
        ]
    }
    return "\n".join(lines), kb


def _action_topup_voucher(code: str, amount, note: str = "") -> tuple[bool, str]:
    import models
    clean_code = str(code or "").strip().upper()
    try:
        res = models.topup_refund_voucher(
            None,
            clean_code,
            amount,
            note=(str(note or "").strip() or "Cộng tiền từ Telegram Admin Console"),
        )
        if not isinstance(res, dict) or not res.get("ok"):
            return False, _esc(str((res or {}).get("error") or "Không thể cộng tiền vào mã voucher."))
        try:
            import app as app_mod
            inv = getattr(app_mod, "invalidate_runtime_caches", None)
            if callable(inv):
                inv()
        except Exception:
            pass

        v = res.get("voucher") or {}
        added = int(res.get("added_amount") or 0)
        rem = int(v.get("remaining_amount", v.get("amount", 0)) or 0)
        init_amt = int(v.get("initial_amount", rem) or rem)
        reactivated_line = (
            "\n⚡ <b>Đã tự động kích hoạt lại mã về ACTIVE!</b>"
            if res.get("reactivated")
            else ""
        )
        return True, (
            f"✅ <b>ĐÃ CỘNG TIỀN VOUCHER <code>{_esc(v.get('code') or clean_code)}</code></b>\n"
            f"• Cộng thêm: <b>+{_esc(_fmt_vnd(added))}</b>\n"
            f"• Số dư mới: <b>{_esc(_fmt_vnd(rem))} / {_esc(_fmt_vnd(init_amt))}</b>"
            f"{reactivated_line}"
        )
    except Exception as exc:
        return False, f"Lỗi cộng tiền voucher: {_esc(exc)}"


def _render_voucher_new_menu() -> tuple[str, dict]:
    text = (
        "➕ <b>TẠO MÃ VOUCHER HOÀN TIỀN NHANH</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Chọn mệnh giá tạo tức thì hoặc chọn Tùy Chỉnh để gắn SĐT & ghi chú:"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": "💵 10.000đ", "callback_data": "v:mk:10000"},
                {"text": "💵 20.000đ", "callback_data": "v:mk:20000"},
            ],
            [
                {"text": "💵 50.000đ", "callback_data": "v:mk:50000"},
                {"text": "💵 100.000đ", "callback_data": "v:mk:100000"},
            ],
            [
                {"text": "✍️ Tùy Chỉnh (Số tiền | SĐT | Ghi chú)", "callback_data": "v:mkc"},
            ],
            [
                {"text": "🔙 DS Voucher", "callback_data": "m:vch"},
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ],
        ]
    }
    return text, kb


def _action_create_voucher(amount: int, bound_target: str = "", note: str = "") -> tuple[bool, str]:
    import models
    try:
        res = models.create_refund_voucher_manual(
            None,
            amount=int(amount),
            bound_target=(bound_target.strip() or None),
            note=(note.strip() or "Tạo từ Telegram Admin Console"),
        )
        v = res.get("voucher") if isinstance(res, dict) and isinstance(res.get("voucher"), dict) else res
        code = str((v or {}).get("code") or "")
        amt = int((v or {}).get("initial_amount") or (v or {}).get("amount") or amount)
        if not code:
            return False, "Không tạo được mã voucher."
        extra = f"\n• Gắn khách: <code>{_esc(bound_target)}</code>" if bound_target else ""
        return True, (
            f"✅ <b>ĐÃ TẠO VOUCHER HOÀN TIỀN</b>\n"
            f"• Mã (chạm để copy): <code>{_esc(code)}</code>\n"
            f"• Giá trị: <b>{_esc(_fmt_vnd(amt))}</b>{extra}"
        )
    except Exception as exc:
        return False, f"Lỗi tạo voucher: {_esc(exc)}"


# ==============================================================================
# PHÂN KHU 5: POPUP & KHÁCH HÀNG (m:pop, p:*)
# ==============================================================================

def _render_popup_screen() -> tuple[str, dict]:
    import models
    ann = models.get_popup_announcement() or {}
    enabled = bool(ann.get("enabled", True))
    title = str(ann.get("title") or "(Chưa có tiêu đề)")
    content = str(ann.get("content") or "(Chưa có nội dung)")
    updated_raw = str(ann.get("updated_at") or "").strip()
    updated_disp = when(updated_raw) if updated_raw else ""
    updated_line = f"\n• Cập nhật: <code>{_esc(updated_disp)}</code>" if updated_disp else ""
    text = (
        "📢 <b>POPUP THÔNG BÁO & KHÁCH HÀNG</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"• Trạng thái Popup: <b>{'🟢 ĐANG BẬT' if enabled else '🔴 ĐÃ TẮT'}</b>\n"
        f"• Tiêu đề: <b>{_esc(title)}</b>{updated_line}\n"
        f"• Nội dung:\n<blockquote>{_esc(content)}</blockquote>"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": "🔄 Bật/Tắt Popup", "callback_data": "p:tg"},
                {"text": "✏️ Sửa Tiêu Đề & Nội Dung", "callback_data": "p:ed"},
            ],
            [
                {"text": "🗑 Xóa Nội Dung", "callback_data": "p:cl"},
            ],
            [
                {"text": "🚫 Danh Sách Đen (Blacklist)", "callback_data": "p:bl"},
                {"text": "👑 Chương Trình VIP", "callback_data": "p:vip"},
            ],
            [
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ],
        ]
    }
    return text, kb


def _render_blacklist_screen() -> tuple[str, dict]:
    import models
    db = models.SessionLocal()
    try:
        items = (
            db.query(models.Blacklist)
            .order_by(models.Blacklist.created_at.desc(), models.Blacklist.id.desc())
            .limit(8)
            .all()
        )
        rows = [i.to_dict() for i in items]
    finally:
        db.close()

    lines = [f"🚫 <b>DANH SÁCH ĐEN ({len(rows)} mục mới nhất)</b>", "━━━━━━━━━━━━━━━━━━"]
    kb_rows = [[{"text": "➕ Thêm Chặn (IP/Phone/UID)", "callback_data": "p:bla"}]]
    if not rows:
        lines.append("<i>Danh sách đen hiện đang trống.</i>")
    else:
        for r in rows:
            eid = r.get("id")
            btype = str(r.get("type") or "").upper()
            val = str(r.get("value") or "")
            reason = str(r.get("reason") or "")
            lines.append(f"• <b>#{eid}</b> [{_esc(btype)}] <code>{_esc(val)}</code> — <i>{_esc(reason)}</i>")
            kb_rows.append([{"text": f"🔓 Gỡ #{eid} ({val[:18]})", "callback_data": f"p:bld:{eid}"}])

    kb_rows.append([{"text": "🔙 Popup & Khách", "callback_data": "m:pop"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def _render_vip_screen() -> tuple[str, dict]:
    import models
    cfg = _get_cfg()
    vip_enabled = cfg.get("vip_enabled", True) is not False
    tiers = models._load_vip_tiers() or []

    lines = [
        "👑 <b>CHƯƠNG TRÌNH KHÁCH HÀNG VIP</b>",
        f"• Trạng thái: <b>{'🟢 ĐANG BẬT' if vip_enabled else '🔴 ĐÃ TẮT'}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    for t in tiers:
        if not isinstance(t, dict):
            continue
        lines.append(
            f"• <b>{_esc(t.get('name'))}</b> ({_esc(t.get('tier', ''))}): "
            f"Chi tiêu ≥ <b>{_esc(_fmt_vnd(t.get('min_spent', 0)))}</b> → Giảm <b>{int(t.get('discount_pct') or 0)}%</b>"
        )
    kb = {
        "inline_keyboard": [
            [{"text": f"🔄 {'Tắt' if vip_enabled else 'Bật'} Chương Trình VIP", "callback_data": "p:viptg"}],
            [{"text": "🔙 Popup & Khách", "callback_data": "m:pop"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}],
        ]
    }
    return "\n".join(lines), kb


# ==============================================================================
# PHÂN KHU 6: HỆ THỐNG & SAO LƯU (m:sys, y:*)
# ==============================================================================

def _render_system_screen(site_base_url: str = "") -> tuple[str, dict]:
    cfg = _get_cfg()
    pay = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    thueapi = pay.get("thueapibank") if isinstance(pay.get("thueapibank"), dict) else {}
    bank_on = thueapi.get("enabled", True) is not False
    gh = cfg.get("github") if isinstance(cfg.get("github"), dict) else {}
    repo = str(gh.get("repo") or cfg.get("github_repo") or os.getenv("GITHUB_REPO") or "Chưa cấu hình")
    wh_status = get_telegram_webhook_status(site_base_url, cfg)

    db_engine = "SQLite"
    try:
        import models
        db_url = str(getattr(models, "DATABASE_URL", "") or os.getenv("DATABASE_URL") or "").lower()
        if "postgres" in db_url:
            db_engine = "PostgreSQL (Neon/Cloud)"
    except Exception:
        pass

    text = (
        "⚙️ <b>HỆ THỐNG & SAO LƯU</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"• Bank / ThueAPIBank: <b>{'🟢 ĐANG BẬT' if bank_on else '🔴 ĐÃ TẮT'}</b>\n"
        f"• Telegram Webhook: <b>{'🟢 ACTIVE' if wh_status.get('active') else '🔴 CHƯA BẬT'}</b>"
        f" (Secret: {'🔒' if wh_status.get('secret_active') else '🔓'})\n"
        f"• Pending updates: <b>{int(wh_status.get('pending_update_count') or 0)}</b>\n"
        f"• GitHub Repo: <code>{_esc(repo)}</code>\n"
        f"• DB Engine: <b>{_esc(db_engine)}</b>"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": "📱 Lấy QR Nạp AutoNhanh", "callback_data": "y:qr:autonhanh"},
                {"text": "📱 Lấy QR Nạp TangTim", "callback_data": "y:qr:tangtim"},
            ],
            [
                {"text": "☁️ Đồng Bộ GitHub Ngay", "callback_data": "y:gh"},
                {"text": "🩺 Kiểm Tra Sức Khỏe", "callback_data": "y:hlth"},
            ],
            [
                {"text": "🔄 Làm Mới", "callback_data": "m:sys"},
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ],
        ]
    }
    return text, kb


def _action_send_partner_qr(chat_id, partner: str) -> tuple[bool, str]:
    pkey = "tangtim" if str(partner).strip().lower() == "tangtim" else "autonhanh"
    cfg = _get_cfg()
    all_topup = cfg.get("partner_topup") if isinstance(cfg.get("partner_topup"), dict) else {}
    pcfg = all_topup.get(pkey) if isinstance(all_topup.get(pkey), dict) else {}
    from services.telegram_bot import build_partner_topup_qr
    qr_url = build_partner_topup_qr(pcfg)
    title = "AutoNhanh" if pkey == "autonhanh" else "TangTim"
    if not qr_url:
        return False, f"Chưa cấu hình STK/QR nạp cho {title} trong Cài đặt hệ thống."

    amt = int(pcfg.get("topup_amount_vnd") or 100000)
    caption = (
        f"📱 <b>QR NẠP TIỀN WEB MẸ — {_esc(title)}</b>\n"
        f"• Số tiền gợi ý: <b>{_esc(_fmt_vnd(amt))}</b>\n"
        f"• STK: <code>{_esc(pcfg.get('account_no') or 'N/A')}</code> (BIN: {_esc(pcfg.get('bank_bin') or 'N/A')})\n"
        f"• Chủ TK: <b>{_esc(pcfg.get('account_name') or 'N/A')}</b>\n"
        f"• Nội dung CK: <code>{_esc(pcfg.get('transfer_memo') or '')}</code>"
    )
    res = tg_send_photo(chat_id, qr_url, caption=caption, reply_markup=build_low_balance_keyboard(pkey))
    if res.get("ok"):
        return True, f"Đã gửi ảnh QR nạp {title}!"
    return False, f"Gửi ảnh QR thất bại: {res.get('description')}"


def _action_github_sync() -> tuple[bool, str]:
    try:
        import app as app_mod
        ok1, msg1 = app_mod.sync_file_to_github_now("config.json")
        ok2, msg2 = app_mod.sync_file_to_github_now("orders.json")
        if ok1 or ok2:
            return True, f"☁️ Đã đồng bộ lên GitHub!\n• config.json: {'✅' if ok1 else '⚠️ ' + _esc(msg1)}\n• orders.json: {'✅' if ok2 else '⚠️ ' + _esc(msg2)}"
        return False, f"Đồng bộ GitHub thất bại: {_esc(msg1)}"
    except Exception as exc:
        return False, f"Lỗi đồng bộ GitHub: {_esc(exc)}"


def _action_health_check() -> tuple[str, dict]:
    """Both bots, the database, points and AI measured now, then the order services over the last hour."""
    from services.telegram_admin_lumi import system_check

    lines = [system_check(), "", "<b>Dịch vụ đặt đơn, 1 giờ gần nhất</b>"]
    try:
        from routes.orders import build_system_status_payload

        for service in (build_system_status_payload() or {}).get("services") or []:
            state = str(service.get("state") or "OPERATIONAL").upper()
            icon = {"OPERATIONAL": "🟢", "DEGRADED": "🟡"}.get(state, "🔴")
            seconds = service.get("avg_seconds")
            lines.append(f"{icon} {_esc(service.get('name') or service.get('code'))}: {_esc(service.get('label') or state)}"
                         + (f", {seconds}s" if seconds is not None else ""))
    except Exception:
        logger.exception("Order service status failed")
        lines.append("⚪ Chưa kiểm tra được dịch vụ đặt đơn.")
    return "\n".join(lines), keyboard([button("🔄 Đo lại", "y:hlth"), button("🌟 LUMI", "lm:home")],
                                      [button("« Hệ thống", "m:sys"), button("🏠 Menu", "m:home")])


# ==============================================================================
# PHÂN KHU 7: SHOP KHO SỐ, VÍ BOT, BINANCE USDT & ĐẠI LÝ (/shopadmin, sh:*)
# ==============================================================================


def _render_shopadmin_home() -> tuple[str, dict]:
    import models
    from sqlalchemy import func
    from services.tg_shop_stock_service import ensure_categories_seeded, is_stock_vault_unlimited
    from services.tg_shop_wallet_service import get_binance_pay_id, get_exchange_rate_usdt

    db = models.SessionLocal()
    try:
        ensure_categories_seeded(db=db)
        unlim_on = is_stock_vault_unlimited(db=db)
        cat_cnt = db.query(models.DigitalStockCategory).count()
        prod_cnt = db.query(models.DigitalStockProduct).filter(models.DigitalStockProduct.is_active == True).count()  # noqa: E712
        avail_cnt = db.query(models.DigitalStockItem).filter(models.DigitalStockItem.status == "available").count()
        pre_cnt = db.query(models.DigitalPreOrder).filter(models.DigitalPreOrder.status == "preorder_pending").count()
        usdt_cnt = (
            db.query(models.TelegramWalletTx)
            .filter(
                models.TelegramWalletTx.tx_type == "deposit_usdt",
                models.TelegramWalletTx.status == "pending",
            )
            .count()
        )
        user_cnt = db.query(models.TelegramWalletUser).count()
        tot_bal = int(db.query(func.coalesce(func.sum(models.TelegramWalletUser.balance_vnd), 0)).scalar() or 0)
        rate = get_exchange_rate_usdt(db=db)
        pay_id = get_binance_pay_id(db=db)
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()

    text = (
        "🏪 <b>QUẢN TRỊ KHO SỐ &amp; VÍ @huonglyai_bot (/shopadmin)</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"• Danh mục / SP đang bán: <b>{cat_cnt}</b> danh mục • <b>{prod_cnt}</b> SP\n"
        f"• Tồn kho giao ngay: <b>{avail_cnt:,}</b> items\n"
        f"• Chế độ Không giới hạn (∞): <b>{'🟢 BẬT (toàn bộ kho)' if unlim_on else '⚡ Tự động cho Chợ Premium'}</b>\n"
        f"• Đơn đặt trước (FIFO): <b>{pre_cnt}</b> đang chờ\n"
        f"• Phiếu nạp Binance USDT chờ duyệt: <b>{usdt_cnt}</b>\n"
        f"• Ví người dùng: <b>{user_cnt}</b> user • Tổng số dư <b>{_esc(_fmt_vnd(tot_bal))}</b>\n"
        f"• Tỷ giá USDT: <code>1 USDT = {_esc(_fmt_vnd(rate))}</code>\n"
        f"• Binance Pay ID: <code>{_esc(pay_id or 'Chưa cấu hình')}</code>"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": "🤖 Đơn Mua Tele", "callback_data": "sh:ord:R:1"},
                {"text": "📂 Danh Mục & SP", "callback_data": "sh:cats"},
            ],
            [
                {"text": "📦 Nhập Kho Nhanh", "callback_data": "sh:stk"},
                {"text": f"💛 Duyệt USDT ({usdt_cnt})", "callback_data": "sh:usdt"},
            ],
            [
                {"text": "💱 Đổi Tỷ Giá USDT", "callback_data": "sh:rate"},
                {"text": "💰 Cộng/Trừ Ví", "callback_data": "sh:wal"},
            ],
            [
                {"text": "🤝 Đại Lý / Ban User", "callback_data": "sh:usr"},
                {"text": "➕ Thêm Danh Mục", "callback_data": "sh:addcat"},
            ],
            [
                {"text": "➕ Thêm Sản Phẩm", "callback_data": "sh:addprd"},
                {"text": f"∞ Không GH: {'🟢 BẬT' if unlim_on else 'Mặc định'}", "callback_data": "sh:unlim"},
            ],
            [
                {"text": "🔄 Làm Mới", "callback_data": "sh:home"},
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ],
        ]
    }
    return text, kb


def _render_tg_orders_screen(st_code: str = "A", page: int = 1, banner: str = "") -> tuple[str, dict]:
    from services.tg_shop_stock_service import list_telegram_orders

    st_f = str(st_code or "A").strip().upper()
    if st_f not in ("A", "R", "C", "P", "F"):
        st_f = "A"
    pg = max(1, int(page or 1))
    per_page = 5

    res = list_telegram_orders(status_filter=st_f, limit=200)
    stats = res.get("stats") or {}
    items_all = res.get("orders") or []
    total = len(items_all)
    total_pages = max(1, (total + per_page - 1) // per_page)
    pg = min(pg, total_pages)
    slice_items = items_all[(pg - 1) * per_page : pg * per_page]

    lines = []
    if banner:
        lines.append(banner)
        lines.append("━━━━━━━━━━━━━━━━━━")
    lines.extend([
        f"🤖 <b>QUẢN LÝ ĐƠN MUA QUA TELEGRAM</b> (Trang {pg}/{total_pages})",
        "<blockquote>"
        f"• Tổng: <b>{stats.get('total', 0)}</b> • Chờ giao: <b>{stats.get('paid_waiting', 0)}</b> • Xong: <b>{stats.get('completed', 0)}</b>\n"
        f"• Doanh thu: <b>{_esc(_fmt_vnd(stats.get('revenue_vnd', 0)))}</b>"
        "</blockquote>",
    ])
    kb_rows = [
        [
            {"text": ("• Tất cả •" if st_f == "A" else "Tất cả"), "callback_data": "sh:ord:A:1"},
            {"text": ("• Chờ giao •" if st_f == "R" else "Chờ giao"), "callback_data": "sh:ord:R:1"},
        ],
        [
            {"text": ("• Hoàn tất •" if st_f == "C" else "Hoàn tất"), "callback_data": "sh:ord:C:1"},
            {"text": ("• Chờ TT •" if st_f == "P" else "Chờ TT"), "callback_data": "sh:ord:P:1"},
        ],
        [
            {"text": ("• Hủy/Lỗi •" if st_f == "F" else "Hủy/Lỗi"), "callback_data": "sh:ord:F:1"},
        ],
    ]
    if not slice_items:
        lines.append("<i>Không có đơn Telegram nào khớp bộ lọc.</i>")
    else:
        for o in slice_items:
            oid = str(o.get("order_id") or "")
            st_u = str(o.get("status") or "").upper()
            lines.append(
                f"{_status_icon(st_u)} <code>#{_esc(oid)}</code> — <b>{_esc(o.get('amount_formatted') or _fmt_vnd(o.get('amount')))}</b>\n"
                f"   {_esc(str(o.get('package_name') or '')[:36])} × {o.get('quantity', 1)} • TG: <code>{_esc(o.get('tg_chat_id') or '—')}</code>"
            )
            act_row = [{"text": f"📋 #{oid}", "callback_data": _safe_cb("o:v:", oid)}]
            if st_u not in ("COMPLETED", "DONE", "SUCCESS", "CANCELLED", "EXPIRED"):
                act_row.append({"text": "✅ Đã giao", "callback_data": _safe_cb("sh:odone:", oid)})
            if st_u not in ("CANCELLED", "EXPIRED") and not o.get("tg_refunded") and o.get("tg_chat_id"):
                act_row.append({"text": "↩️ Hoàn ví", "callback_data": _safe_cb("sh:oref:", oid)})
            kb_rows.append(act_row)

    if total_pages > 1:
        nav = []
        if pg > 1:
            nav.append({"text": "◀️ Trước", "callback_data": f"sh:ord:{st_f}:{pg - 1}"})
        if pg < total_pages:
            nav.append({"text": "Sau ▶️", "callback_data": f"sh:ord:{st_f}:{pg + 1}"})
        kb_rows.append(nav)

    kb_rows.append([
        {"text": "🔄 Làm mới", "callback_data": f"sh:ord:{st_f}:{pg}"},
        {"text": "🔙 ShopAdmin", "callback_data": "sh:home"},
    ])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def _render_shopadmin_catalog(pick_for_stock: bool = False) -> tuple[str, dict]:
    import models
    from services.tg_shop_stock_service import list_categories_with_counts, list_products_in_category

    db = models.SessionLocal()
    try:
        cats = list_categories_with_counts(lang="vi", active_only=False, db=db)
        prods = list_products_in_category(category_id=None, lang="vi", active_only=False, db=db)
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()

    cat_map = {int(c["id"]): c["name_vi"] for c in cats}
    title = "📦 <b>CHỌN SẢN PHẨM ĐỂ NHẬP KHO NHANH</b>" if pick_for_stock else "📂 <b>DANH MỤC &amp; SẢN PHẨM KHO SỐ</b>"
    lines = [title, "━━━━━━━━━━━━━━━━━━"]
    for c in cats[:12]:
        lines.append(f"• [#{c['id']}] <b>{_esc(c['name_vi'])}</b> ({c['product_count']} SP • tồn {c['total_stock']})")

    kb_rows = []
    if prods:
        lines.append("\n<b>Sản phẩm (tối đa 15 mới nhất):</b>")
        for p in prods[:15]:
            pid = int(p["id"])
            is_unlim = bool(p.get("unlimited_stock"))
            st_icon = "🟢" if (p["is_active"] and (int(p["stock"]) > 0 or is_unlim)) else ("🟡" if p["is_active"] else "🔴")
            stock_txt = (
                f"∞ (sẵn {p['stock']})"
                if (is_unlim and int(p["stock"]) > 0)
                else ("∞" if is_unlim else str(p["stock"]))
            )
            cname = cat_map.get(int(p["category_id"]), f"#{p['category_id']}")
            lines.append(
                f"{st_icon} <code>#{pid}</code> <b>{_esc(p['name_vi'])}</b> [{_esc(cname)}] — "
                f"<b>{_esc(_fmt_vnd(p['price_vnd']))}</b> • Tồn: <b>{stock_txt}</b>"
            )
            if pick_for_stock:
                kb_rows.append([
                    {"text": f"📦 Nhập kho #{pid}: {str(p['name_vi'])[:26]} ({stock_txt})", "callback_data": f"sh:stkp:{pid}"}
                ])
            else:
                kb_rows.append([
                    {"text": f"📦 Nhập #{pid}", "callback_data": f"sh:stkp:{pid}"},
                    {"text": f"📣 Báo khách #{pid}", "callback_data": f"sh:bcrest:{pid}"},
                ])
                kb_rows.append([
                    {"text": f"{'🔴 Tắt' if p['is_active'] else '🟢 Bật'} #{pid}", "callback_data": f"sh:ptg:{pid}"},
                ])
    else:
        lines.append("\n<i>Chưa có sản phẩm nào. Bấm ➕ Thêm Sản Phẩm để tạo mới!</i>")

    kb_rows.append([
        {"text": "➕ Thêm SP", "callback_data": "sh:addprd"},
        {"text": "🔙 ShopAdmin", "callback_data": "sh:home"},
    ])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def _render_shopadmin_pending_usdt() -> tuple[str, dict]:
    import models
    from services.tg_shop_wallet_service import get_exchange_rate_usdt

    db = models.SessionLocal()
    try:
        rows = (
            db.query(models.TelegramWalletTx)
            .filter(
                models.TelegramWalletTx.tx_type == "deposit_usdt",
                models.TelegramWalletTx.status == "pending",
            )
            .order_by(models.TelegramWalletTx.created_at.asc())
            .limit(12)
            .all()
        )
        rate = get_exchange_rate_usdt(db=db)
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()

    lines = [
        f"💛 <b>PHIẾU NẠP BINANCE PAY USDT CHỜ DUYỆT ({len(rows)})</b>",
        f"• Tỷ giá hiện tại: <code>1 USDT = {_esc(_fmt_vnd(rate))}</code>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    kb_rows = []
    if not rows:
        lines.append("<i>Không có phiếu nạp USDT nào đang chờ duyệt.</i>")
    else:
        for tx in rows:
            est = int(round(float(tx.amount_usdt or 0) * rate))
            lines.append(
                f"• <code>{_esc(tx.tx_code)}</code> | User <code>{_esc(tx.chat_id)}</code>\n"
                f"  <b>{float(tx.amount_usdt or 0):g} USDT</b> ≈ <b>{_esc(_fmt_vnd(est))}</b> • {_esc(tx.note or '')}"
            )
            kb_rows.append([
                {"text": f"✅ Duyệt {tx.tx_code}", "callback_data": _safe_cb("sh:uap:", tx.tx_code)},
                {"text": f"❌ Từ chối {tx.tx_code}", "callback_data": _safe_cb("sh:urj:", tx.tx_code)},
            ])
    kb_rows.append([
        {"text": "🔄 Làm Mới", "callback_data": "sh:usdt"},
        {"text": "🔙 ShopAdmin", "callback_data": "sh:home"},
    ])
    return "\n".join(lines), {"inline_keyboard": kb_rows}


def _render_shopadmin_user_card(target_chat_id: str, banner: str = "") -> tuple[str, dict]:
    import models
    from services.tg_shop_wallet_service import get_or_create_wallet_user

    cid = str(target_chat_id or "").strip()[:64]
    db = models.SessionLocal()
    try:
        user, _ = get_or_create_wallet_user(cid, db=db)
        db.commit()
        d = user.to_dict()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()

    lines = []
    if banner:
        lines.append(banner)
        lines.append("━━━━━━━━━━━━━━━━━━")
    lines.extend([
        f"👤 <b>HỒ SƠ VÍ USER <code>{_esc(cid)}</code></b>",
        f"• Username: <b>{_esc(d['username'] or 'N/A')}</b> | Tên: <b>{_esc(d['full_name'] or 'N/A')}</b>",
        f"• Số dư ví: <b>{_esc(_fmt_vnd(d['balance_vnd']))}</b> | Tổng nạp: <b>{_esc(_fmt_vnd(d['total_deposited_vnd']))}</b>",
        f"• Đại lý API: <b>{'🤝 CÓ' if d['is_partner'] else 'Không'}</b> • Chiết khấu: <b>{d['partner_discount_pct']:g}%</b>",
        f"• Trạng thái: <b>{'🚫 ĐANG BỊ KHÓA (BAN)' if d['is_banned'] else '🟢 Hoạt động'}</b>",
    ])
    kb = {
        "inline_keyboard": [
            [
                {"text": "💰 Cộng/Trừ Ví", "callback_data": _safe_cb("sh:walu:", cid)},
                {"text": f"{'🔓 Gỡ Ban' if d['is_banned'] else '🚫 Ban User'}", "callback_data": _safe_cb("sh:ban:", cid)},
            ],
            [
                {"text": f"{'❌ Tắt Partner' if d['is_partner'] else '🤝 Bật Partner'}", "callback_data": _safe_cb("sh:ptn:", cid)},
                {"text": "🎯 Sửa % Chiết Khấu", "callback_data": _safe_cb("sh:pdc:", cid)},
            ],
            [{"text": "🔙 ShopAdmin", "callback_data": "sh:home"}],
        ]
    }
    return "\n".join(lines), kb


def _handle_shopadmin_callback(cb_id, cb_data: str, chat_id, message_id, from_id: str) -> dict:
    import models
    from services.tg_shop_wallet_service import approve_usdt_deposit, reject_usdt_deposit

    if cb_data.startswith("sh:ord:"):
        parts = cb_data.split(":")
        st_f = parts[2].strip().upper() if len(parts) >= 3 else "A"
        pg = int(parts[3]) if (len(parts) >= 4 and parts[3].isdigit()) else 1
        tg_answer_callback(cb_id)
        text, kb = _render_tg_orders_screen(st_code=st_f, page=pg)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("sh:odone:"):
        oid = cb_data.split("sh:odone:", 1)[1].strip().upper()
        from services.tg_shop_stock_service import complete_telegram_order

        res = complete_telegram_order(oid, admin_actor=f"tg:{from_id}")
        tg_answer_callback(cb_id, res.get("msg") or res.get("error") or "Xong!", show_alert=not bool(res.get("ok")))
        banner = f"✅ {_esc(res.get('msg'))}" if res.get("ok") else f"❌ {_esc(res.get('error'))}"
        text, kb = _render_tg_orders_screen(st_code="A", page=1, banner=banner)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return res

    if cb_data.startswith("sh:oref:"):
        oid = cb_data.split("sh:oref:", 1)[1].strip().upper()
        from services.tg_shop_stock_service import refund_telegram_order

        res = refund_telegram_order(oid, reason="Admin hoàn từ bot", admin_actor=f"tg:{from_id}")
        tg_answer_callback(cb_id, res.get("msg") or res.get("error") or "Xong!", show_alert=not bool(res.get("ok")))
        banner = f"↩️ {_esc(res.get('msg'))}" if res.get("ok") else f"❌ {_esc(res.get('error'))}"
        text, kb = _render_tg_orders_screen(st_code="A", page=1, banner=banner)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return res

    if cb_data == "sh:home":
        tg_answer_callback(cb_id)
        text, kb = _render_shopadmin_home()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "sh:unlim":
        from services.tg_shop_stock_service import is_stock_vault_unlimited, set_stock_vault_unlimited

        cur = is_stock_vault_unlimited()
        new_val = set_stock_vault_unlimited(not cur)
        tg_answer_callback(
            cb_id,
            f"∞ Tồn kho không giới hạn toàn bộ: {'BẬT' if new_val else 'TẮT (chỉ tự động Chợ Premium)'}",
        )
        text, kb = _render_shopadmin_home()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True, "unlimited_mode": new_val}

    if cb_data.startswith("sh:bcrest:"):
        try:
            pid = int(cb_data.split(":", 2)[2])
        except ValueError:
            pid = 0
        tg_answer_callback(cb_id, "📣 Đang gửi thông báo hàng mới tới khách...")
        tg_send_chat_action(chat_id, "typing")
        from services.telegram_customer_service import broadcast_new_stock_to_customers

        bc = broadcast_new_stock_to_customers(pid, event_type="restock", added_count=0)
        if bc.get("ok"):
            tg_send_message(
                chat_id,
                f"📣 <b>Đã thông báo hàng mới SP #{pid}</b>\n"
                f"• Gửi thành công: <b>{bc.get('sent', 0)}/{bc.get('total_targets', 0)}</b> khách hàng Telegram.",
            )
        else:
            tg_send_message(chat_id, f"⚠️ Không thể gửi thông báo: {_esc(bc.get('reason') or bc.get('error') or 'Lỗi')}")
        return bc

    if cb_data == "sh:cats":
        tg_answer_callback(cb_id)
        text, kb = _render_shopadmin_catalog(pick_for_stock=False)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "sh:stk":
        tg_answer_callback(cb_id)
        text, kb = _render_shopadmin_catalog(pick_for_stock=True)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("sh:stkp:"):
        pid = cb_data.split(":", 2)[2].strip()
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            f"SH_STOCK:{pid}",
            f"📦 <b>NHẬP KHO NHANH CHO SẢN PHẨM #{_esc(pid)}</b>\n"
            f"Reply tin nhắn này bằng cách:\n"
            f"• Dán nhiều dòng <code>email|pass|2fa</code> (mỗi dòng 1 sản phẩm), HOẶC\n"
            f"• Gửi kèm file <code>.txt</code>!\n"
            f"<i>(Hệ thống tự lọc trùng &amp; tự giao FIFO cho đơn đặt trước!)</i>",
            placeholder="Dán list tài khoản hoặc đính kèm .txt...",
        )
        return {"ok": True}

    if cb_data.startswith("sh:ptg:"):
        try:
            pid = int(cb_data.split(":", 2)[2])
        except ValueError:
            pid = 0
        db = models.SessionLocal()
        try:
            prod = db.get(models.DigitalStockProduct, pid)
            if prod is None:
                tg_answer_callback(cb_id, "Không tìm thấy sản phẩm", show_alert=True)
                return {"ok": False}
            prod.is_active = not bool(prod.is_active)
            db.commit()
            st_lbl = "🟢 BẬT" if prod.is_active else "🔴 TẮT"
        except Exception as exc:
            db.rollback()
            tg_answer_callback(cb_id, f"Lỗi: {exc}"[:180], show_alert=True)
            return {"ok": False}
        finally:
            db.close()
        tg_answer_callback(cb_id, f"SP #{pid}: {st_lbl}")
        text, kb = _render_shopadmin_catalog(pick_for_stock=False)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "sh:usdt":
        tg_answer_callback(cb_id)
        text, kb = _render_shopadmin_pending_usdt()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("sh:uap:"):
        tx_code = cb_data.split(":", 2)[2].strip().upper()
        res = approve_usdt_deposit(tx_code, admin_actor=f"tg:{from_id}")
        if res.get("ok"):
            tg_answer_callback(cb_id, f"✅ Đã duyệt +{res['credited_vnd']:,}đ!")
            done_txt = (
                f"✅ <b>ĐÃ DUYỆT NẠP BINANCE PAY USDT — <code>{_esc(tx_code)}</code></b>\n"
                f"• Khách hàng: <code>{_esc(res['chat_id'])}</code>\n"
                f"• Số lượng: <b>{res['amount_usdt']:g} USDT</b> × <code>{_esc(_fmt_vnd(res['exchange_rate_usdt']))}</code>\n"
                f"• Đã cộng ví: <b>+{_esc(_fmt_vnd(res['credited_vnd']))}</b>\n"
                f"• Số dư mới: <b>{_esc(_fmt_vnd(res['balance_after_vnd']))}</b>"
            )
            tg_edit_message(chat_id, message_id, done_txt, reply_markup={"inline_keyboard": [[{"text": "💛 DS USDT Chờ", "callback_data": "sh:usdt"}, {"text": "🏪 ShopAdmin", "callback_data": "sh:home"}]]})
            return {"ok": True, **res}
        tg_answer_callback(cb_id, str(res.get("error") or "Thất bại")[:180], show_alert=True)
        return {"ok": False, **res}

    if cb_data.startswith("sh:urj:"):
        tx_code = cb_data.split(":", 2)[2].strip().upper()
        res = reject_usdt_deposit(tx_code, admin_actor=f"tg:{from_id}")
        if res.get("ok"):
            tg_answer_callback(cb_id, f"❌ Đã từ chối {tx_code}")
            rej_txt = (
                f"❌ <b>ĐÃ TỪ CHỐI PHIẾU NẠP USDT <code>{_esc(tx_code)}</code></b>\n"
                f"• Khách hàng: <code>{_esc(res['chat_id'])}</code>\n"
                f"• Ví không bị thay đổi và đã thông báo cho khách."
            )
            tg_edit_message(chat_id, message_id, rej_txt, reply_markup={"inline_keyboard": [[{"text": "💛 DS USDT Chờ", "callback_data": "sh:usdt"}, {"text": "🏪 ShopAdmin", "callback_data": "sh:home"}]]})
            return {"ok": True, **res}
        tg_answer_callback(cb_id, str(res.get("error") or "Thất bại")[:180], show_alert=True)
        return {"ok": False, **res}

    if cb_data == "sh:rate":
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            "SH_RATE",
            "💱 <b>CẬP NHẬT TỶ GIÁ USDT (VNĐ / 1 USDT)</b>\nReply số tỷ giá mới (VD: <code>25500</code> hoặc <code>25800</code>):",
            placeholder="VD: 25500",
        )
        return {"ok": True}

    if cb_data == "sh:wal":
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            "SH_WAL",
            "💰 <b>CỘNG / TRỪ SỐ DƯ VÍ KHÁCH HÀNG</b>\nReply theo cú pháp:\n<code>chat_id | +50000 hoặc -20000 | Lý do</code>",
            placeholder="chat_id | +50000 | Lý do",
        )
        return {"ok": True}

    if cb_data.startswith("sh:walu:"):
        cid = cb_data.split(":", 2)[2].strip()
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            f"SH_WALU:{cid}",
            f"💰 <b>CỘNG / TRỪ VÍ USER <code>{_esc(cid)}</code></b>\nReply theo cú pháp:\n<code>+50000 | Lý do</code> (hoặc <code>-20000 | Lý do</code>)",
            placeholder="+50000 | Lý do",
        )
        return {"ok": True}

    if cb_data == "sh:usr":
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            "SH_USR",
            "🤝 <b>TRA CỨU / CẤU HÌNH ĐẠI LÝ &amp; BAN USER</b>\nReply tin nhắn này kèm <b>Telegram Chat ID</b> của khách hàng:",
            placeholder="VD: 123456789",
        )
        return {"ok": True}

    if cb_data.startswith("sh:ptn:"):
        cid = cb_data.split(":", 2)[2].strip()
        from services.tg_shop_wallet_service import get_or_create_wallet_user

        db = models.SessionLocal()
        try:
            u, _ = get_or_create_wallet_user(cid, db=db)
            u.is_partner = not bool(u.is_partner)
            db.commit()
            banner = f"🤝 User <code>{_esc(cid)}</code>: Partner = <b>{'BẬT' if u.is_partner else 'TẮT'}</b>"
        except Exception as exc:
            db.rollback()
            tg_answer_callback(cb_id, f"Lỗi: {exc}"[:180], show_alert=True)
            return {"ok": False}
        finally:
            db.close()
        tg_answer_callback(cb_id, "✅ Đã cập nhật Partner!")
        text, kb = _render_shopadmin_user_card(cid, banner=banner)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("sh:usr:"):
        text, kb = _render_shopadmin_user_card(cb_data.split(":", 2)[2].strip())
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("sh:pdc:"):
        cid = cb_data.split(":", 2)[2].strip()
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            f"SH_PDC:{cid}",
            f"🎯 <b>CẬP NHẬT % CHIẾT KHẤU ĐẠI LÝ CHO <code>{_esc(cid)}</code></b>\nReply số % (0–90, VD: <code>10</code> hoặc <code>15.5</code>):",
            placeholder="VD: 10",
        )
        return {"ok": True}

    if cb_data.startswith("sh:ban:"):
        cid = cb_data.split(":", 2)[2].strip()
        from services.tg_shop_wallet_service import get_or_create_wallet_user

        db = models.SessionLocal()
        try:
            u, _ = get_or_create_wallet_user(cid, db=db)
            u.is_banned = not bool(u.is_banned)
            db.commit()
            banner = f"{'🚫 Đã BAN' if u.is_banned else '🔓 Đã GỠ BAN'} user <code>{_esc(cid)}</code>!"
        except Exception as exc:
            db.rollback()
            tg_answer_callback(cb_id, f"Lỗi: {exc}"[:180], show_alert=True)
            return {"ok": False}
        finally:
            db.close()
        tg_answer_callback(cb_id, "✅ Đã cập nhật trạng thái user!")
        text, kb = _render_shopadmin_user_card(cid, banner=banner)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "sh:addcat":
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            "SH_ADDCAT",
            "➕ <b>THÊM DANH MỤC KHO SỐ MỚI</b>\nReply theo cú pháp:\n<code>Tên VI | Tên EN (tùy chọn) | Tên ZH (tùy chọn)</code>",
            placeholder="VD: Netflix & Spotify | Netflix & Spotify",
        )
        return {"ok": True}

    if cb_data == "sh:addprd":
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            "SH_ADDPRD",
            "➕ <b>THÊM SẢN PHẨM KHO SỐ MỚI</b>\nReply theo cú pháp:\n<code>category_id | Tên sản phẩm | Giá VNĐ | Mô tả bảo hành</code>\n<i>VD: 1 | ChatGPT Plus 1 Tháng | 120000 | Bảo hành 30 ngày</i>",
            placeholder="category_id | Tên SP | Giá VNĐ | Bảo hành",
        )
        return {"ok": True}

    tg_answer_callback(cb_id, "Lệnh ShopAdmin không hợp lệ.")
    return {"ok": False}


# ==============================================================================
# MAIN CALLBACK & MESSAGE DISPATCHERS
# ==============================================================================

def _is_admin(sender_id, cfg: dict = None) -> bool:
    try:
        from services.telegram_bot import is_telegram_admin_user
        return bool(is_telegram_admin_user(sender_id, cfg))
    except Exception:
        return False


def _confirmation_prompt(chat_id, action, payload, subject, message_id=None):
    """Ask on the card itself. A typed command has no card yet, so it gets one."""
    from services.telegram_admin_confirm import prompt, read
    from services.telegram_admin_intents import INTENT_SECONDS, create_intent

    seen = read(subject.resource)
    bound = {**payload, "resource": subject.resource, "version": subject.version, "title": subject.title,
             "back": subject.back, "revision": seen.revision if seen else 0}
    token = create_intent(str(chat_id), action, bound, summary=subject.title)
    sent = tg_edit_message(
        chat_id, message_id, prompt(subject, time.time() + INTENT_SECONDS),
        reply_markup=keyboard([button("✅ Xác nhận", f"cf:y:{token}")],
                              [button("✕ Hủy", f"cf:n:{token}"), button("🏠 Menu", "m:home")]))
    ok = isinstance(sent, dict) and bool(sent.get("ok"))
    return {"ok": ok, "handled": True, "confirmation_required": True, "is_admin": True}


def _render_view(data: str, cfg: dict = None, site_base_url: str = "") -> tuple[str, dict]:
    """The current state of the thing a confirmation was about."""
    head, _, rest = data.partition(":")
    kind, _, value = rest.partition(":")
    detail = {("o", "v"): _render_order_detail, ("adm", "cart"): render_cart_batch_detail,
              ("adm", "tkv"): _render_ticket_card, ("sh", "usr"): _render_shopadmin_user_card,
              ("v", "dt"): _render_voucher_detail_screen}.get((head, kind))
    if detail and value:
        return detail(value)
    if head == "lm":
        from services.telegram_admin_lumi import render
        return render(data)
    return {
        "m:svc": _render_services_hub, "m:ord": _render_orders_hub, "m:dash": _render_dash_screen,
        "m:vch": lambda: _render_vouchers_screen(1), "m:pop": _render_popup_screen,
        "m:sys": lambda: _render_system_screen(site_base_url), "o:bulk": _render_bulk_menu,
        "s:cs": _render_chungsuc_hotlike_screen, "s:mxh": _render_mxh_screen, "s:pr": _render_premium_screen,
        "sh:home": _render_shopadmin_home, "sh:ord:A:1": lambda: _render_tg_orders_screen(st_code="A", page=1),
    }.get(data, lambda: _render_home_screen(cfg, site_base_url))()


def _actor_name(cb: dict) -> str:
    sender = cb.get("from") or {}
    return f"{str(sender.get('first_name') or 'Admin').strip()[:40]} ({sender.get('id')})"


def _claimed_by(resource: str) -> str:
    from services.telegram_admin_confirm import read

    row = read(resource)
    if row is None or not row.last_at:
        return "Dữ liệu đã đổi so với lúc bạn mở thẻ."
    verb = "đang xử lý" if row.busy_until >= time.time() else "vừa xử lý"
    return f"{_esc(row.last_actor)} {verb}: {_esc(row.last_action)} ({when(row.last_at)})."


def process_telegram_callback(cb: dict, cfg: dict = None, site_base_url: str = "", base_url: str = "") -> dict:
    if not isinstance(cb, dict):
        return {"ok": False, "text": "Invalid callback"}
    state, cb_id = _TG_ADMIN_CB_TLS, str(cb.get("id") or "")
    if not cb_id or state.early_id != cb_id:
        state.answered_id = ""
    state.early_id = state.notice = state.stamp = ""
    try:
        active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
        ack_callback(cb, active_cfg)
        if not _callback_allowed(cb, active_cfg):
            logger.warning("Telegram admin callback denied")
            return {"ok": False, "forbidden": True}
        result = _run_callback(cb, active_cfg, site_base_url or base_url)
        if state.notice:
            _append_notice(cb, state.notice)
        return result
    except Exception:
        logger.exception("Telegram admin callback failed")
        _append_notice(cb, "Lỗi hệ thống khi xử lý thao tác. Mở lại thẻ để xem trạng thái trước khi thử lại.")
        return {"ok": False, "text": "Lỗi hệ thống. Kiểm tra lịch sử thao tác trước khi thử lại."}
    finally:
        state.answered_id = state.early_id = state.notice = state.stamp = ""


def _append_notice(cb: dict, notice: str) -> None:
    """Write below the card as it stands, keeping its formatting and buttons."""
    _TG_ADMIN_CB_TLS.notice = ""
    message = cb.get("message") or {}
    chat_id = (message.get("chat") or {}).get("id")
    if message.get("text") and message.get("message_id"):
        payload = {"chat_id": chat_id, "message_id": message["message_id"],
                   "text": f"{message['text']}\n\n⚠️ {notice}"[:4096], "disable_web_page_preview": True}
        for name in ("entities", "reply_markup"):
            if message.get(name):
                payload[name] = message[name]
        if tg_api_call("editMessageText", payload=payload, timeout=8).get("ok"):
            return
    tg_send_message(chat_id, f"⚠️ {_esc(notice)}", reply_markup=keyboard([button("🏠 Menu", "m:home")]))


def report_callback_failure(cb: dict, cfg: dict = None) -> None:
    """For an error outside ``process_telegram_callback``: the press was answered, so the card says it."""
    if _callback_allowed(cb, cfg):
        _append_notice(cb, "Lỗi hệ thống khi xử lý thao tác. Mở lại thẻ để xem trạng thái trước khi thử lại.")


def _run_callback(cb: dict, cfg: dict, site_base_url: str) -> dict:
    from services.telegram_admin_confirm import subject_of
    from services.telegram_admin_intents import callback_requires_confirmation

    data = str(cb.get("data") or "").strip()
    message = cb.get("message") or {}
    if data.startswith(("cf:y:", "cf:n:")):
        return _answer_confirmation(cb, cfg, site_base_url)
    if callback_requires_confirmation(data):
        return _confirmation_prompt(message["chat"]["id"], data[:64], {"type": "callback", "data": data},
                                    subject_of(data), message_id=message.get("message_id"))
    return _process_telegram_callback_impl(cb, cfg=cfg, site_base_url=site_base_url)


def _answer_confirmation(cb: dict, cfg: dict, site_base_url: str) -> dict:
    from services import telegram_admin_confirm as confirm
    from services.telegram_admin_intents import action_of, claim_intent, finish_intent

    _, answer, token = str(cb.get("data") or "").strip().split(":", 2)
    actor = str(cb["from"]["id"])
    message = cb["message"]
    chat_id, message_id = message["chat"]["id"], message.get("message_id")

    def show(back: str, banner: str) -> None:
        text, markup = _render_view(back, cfg, site_base_url)
        tg_edit_message(chat_id, message_id, f"{banner}\n\n{text}", reply_markup=markup)

    pending = claim_intent(actor, token, cancel=answer == "n")
    if pending is None:
        old = action_of(actor, token)
        back = confirm.subject_of(old).back if ":" in old else "m:home"
        show(back, "⌛ <b>Xác nhận này đã dùng hoặc hết hạn.</b> Đây là trạng thái mới nhất.")
        return {"ok": False, "expired": True}
    if answer == "n":
        show(pending.get("back", "m:home"), "↩️ <b>Đã hủy.</b> Chưa có gì thay đổi.")
        return {"ok": True, "cancelled": True}

    done, lock, resource = False, "", pending["resource"]
    try:
        lock = confirm.begin(resource, pending["revision"], _actor_name(cb), pending["title"])
        fresh = lock and (
            confirm.subject_of(pending["data"]) if pending["type"] == "callback" else
            confirm.subject_of_message(pending["message"], parse_force_reply_action(pending["message"]),
                                       pending["title"]))
        if not lock or fresh.version != pending["version"]:
            why = _claimed_by(resource) if not lock else "Dữ liệu đã đổi so với lúc bạn mở thẻ."
            if lock:
                confirm.release(resource, lock)
                lock = ""
            show(pending["back"], f"⚠️ <b>Chưa thực hiện.</b> {why} Đây là trạng thái mới nhất.")
            return {"ok": False, "stale": True}
        _TG_ADMIN_CB_TLS.stamp = f"👤 {_esc(_actor_name(cb))}, {when(time.time())}"
        if pending["type"] == "callback":
            result = _process_telegram_callback_impl(dict(cb, data=pending["data"], intent_token=token), cfg=cfg,
                                                     site_base_url=site_base_url)
        else:
            original = dict(pending["message"], chat={"id": chat_id, "type": "private"},
                            **{"from": {"id": cb["from"]["id"]}}, intent_token=token)
            result = _process_telegram_message_impl(original, cfg=cfg, site_base_url=site_base_url, confirmed=True)
        done = bool((result or {}).get("ok"))
        if pending["type"] != "callback" and message_id:
            # The answer arrived as a new card; the question must not keep live buttons.
            _TG_ADMIN_CB_TLS.stamp = ""
            tg_edit_message(chat_id, message_id,
                            f"{'✅ <b>Đã thực hiện</b>' if done else '❌ <b>Chưa thực hiện được</b>'}: {_esc(pending['title'])}\n"
                            f"👤 {_esc(_actor_name(cb))}, {when(time.time())}",
                            reply_markup=keyboard([button("🔎 Xem hiện tại", pending["back"])], [button("🏠 Menu", "m:home")]))
        return result
    finally:
        if lock:
            confirm.finish(resource, lock, done)
        finish_intent(actor, token, done)


def _handle_lumi_callback(data: str, chat_id, message_id, intent_token: str = "") -> dict:
    from services import telegram_admin_lumi as lumi

    action, _, value = data[3:].partition(":")
    if action == "find":
        return tg_send_force_reply(chat_id, "LMFIND", lumi.FIND_FORM, placeholder="CS12AB34 hoặc 0987654321")
    if action == "adj":
        return tg_send_force_reply(chat_id, f"LMADJ:{value}", lumi.adjust_form(value), placeholder="+50 Lý do")
    ok, note, view = True, "", data
    if action == "syn":
        ok, note = lumi.sync(value)
        view = f"lm:c:{value}"
    elif action == "retry":
        ok, note = lumi.retry_messages()
        view = "lm:home"
    elif action == "gv":
        ok, note = lumi.give(value, intent_token, f"telegram:{chat_id}")
        view = lumi.after_gift(value)
    text, markup = lumi.render(view)
    tg_edit_message(chat_id, message_id, f"{'✅' if ok else '❌'} <b>{_esc(note)}</b>\n\n{text}" if note else text,
                    reply_markup=markup)
    return {"ok": ok}


def _process_telegram_callback_impl(cb: dict, cfg: dict = None, site_base_url: str = "", base_url: str = "") -> dict:
    site_base_url = site_base_url or base_url

    cb_id = cb.get("id")
    cb_data = str(cb.get("data") or "").strip()
    from_id = str((cb.get("from") or {}).get("id") or "").strip()
    msg_obj = cb.get("message") or {}
    chat_id = (msg_obj.get("chat") or {}).get("id")
    message_id = msg_obj.get("message_id")

    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
    if not (chat_id and str(chat_id) == from_id and str((msg_obj.get("chat") or {}).get("type") or "").lower() == "private" and _is_admin(from_id, active_cfg)):
        logger.warning("Telegram admin callback denied")
        tg_answer_callback(cb_id, "Không có quyền quản trị.", show_alert=True)
        return {"ok": False, "forbidden": True, "text": "Không có quyền thao tác."}
    if cb_data.startswith("bc:"):
        from services.telegram_admin_broadcast_commands import handle_admin_broadcast_callback
        return handle_admin_broadcast_callback(
            cb,
            cfg=active_cfg,
            site_base_url=site_base_url,
            base_url=base_url or site_base_url,
        )

    if not _is_admin(from_id, active_cfg) or (
        chat_id is not None and str(chat_id).strip() and not _is_admin(chat_id, active_cfg)
    ):
        tg_answer_callback(cb_id, "⚠️ Bạn không có quyền quản trị!", show_alert=True)
        return {"ok": False, "forbidden": True, "text": "Không có quyền thao tác."}

    if cb_data.startswith("adm:tkr:"):
        return handle_admin_ticket_reply_callback(cb, cfg=active_cfg, site_base_url=site_base_url)

    if cb_data.startswith("adm:tkd:"):
        return handle_admin_ticket_done_callback(cb, cfg=active_cfg)

    if cb_data.startswith(("adm:tkv:", "adm:tkt:")):
        return _handle_ticket_card_callback(cb)

    if cb_data.startswith("lm:"):
        return _handle_lumi_callback(cb_data, chat_id, message_id, str(cb.get("intent_token") or ""))

    if cb_data.startswith("adm:"):
        from services.telegram_bot import handle_admin_callback
        try:
            res = handle_admin_callback(None, cb, cfg=active_cfg) or {}
        except TypeError:
            res = handle_admin_callback(None, cb) or {}
        alert_txt = str(res.get("alert_text") or res.get("text") or "")[:200]
        if cb_data.startswith("adm:cart:") and not res.get("ok"):
            tg_answer_callback(cb_id, alert_txt, show_alert=True)
            return res
        card, markup = res.get("html_text"), res.get("reply_markup")
        if not (res.get("ok") and card):
            # No card of its own: show the order or basket as it is now, with what happened on top.
            code_part = cb_data.split(":", 2)[2].strip().upper()
            render = render_cart_batch_detail if is_cart_batch_code(code_part) else _render_order_detail
            card, markup = render(code_part, banner=f"{'✅' if res.get('ok') else '⚠️'} {_esc(_strip_html_plain(alert_txt))}")
        tg_edit_message(chat_id, message_id, str(card), reply_markup=markup)
        return {**res, "html_text": card}

    if cb_data.startswith("sh:"):
        return _handle_shopadmin_callback(cb_id, cb_data, chat_id, message_id, from_id)

    # ---- Navigation Menus (m:*) ----
    if cb_data == "m:home":
        tg_answer_callback(cb_id)
        text, kb = _render_home_screen(active_cfg, site_base_url)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "m:dash":
        tg_answer_callback(cb_id)
        text, kb = _render_dash_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "m:ord":
        tg_answer_callback(cb_id)
        text, kb = _render_orders_hub()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "m:svc":
        tg_answer_callback(cb_id)
        text, kb = _render_services_hub()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "m:vch":
        tg_answer_callback(cb_id)
        text, kb = _render_vouchers_screen(1)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "m:pop":
        tg_answer_callback(cb_id)
        text, kb = _render_popup_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "m:sys":
        tg_answer_callback(cb_id)
        text, kb = _render_system_screen(site_base_url)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    # ---- Dashboard & Cashflow (d:*) ----
    if cb_data == "d:bank":
        tg_answer_callback(cb_id, "🏦 Đang quét ngân hàng...")
        tg_send_chat_action(chat_id, "typing")
        banner = _action_bank_scan()
        text, kb = _render_dash_screen()
        tg_edit_message(chat_id, message_id, f"{banner}\n━━━━━━━━━━━━━━━━━━\n{text}", reply_markup=kb)
        return {"ok": True}

    if cb_data == "d:sync":
        tg_answer_callback(cb_id, "🔄 Đang đồng bộ đơn MXH...")
        tg_send_chat_action(chat_id, "typing")
        banner = _action_sync_mxh()
        text, kb = _render_dash_screen()
        tg_edit_message(chat_id, message_id, f"{banner}\n━━━━━━━━━━━━━━━━━━\n{text}", reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("d:bal:"):
        partner = cb_data.split(":", 2)[2] or "all"
        tg_answer_callback(cb_id, "💰 Đang kiểm tra số dư ví...")
        tg_send_chat_action(chat_id, "typing")
        text, kb = _action_check_balances(chat_id, partner)
        edit_res = tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        if not (isinstance(edit_res, dict) and edit_res.get("ok")):
            tg_send_message(chat_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("d:rall:"):
        partner = cb_data.split(":", 2)[2] or "autonhanh"
        tg_answer_callback(cb_id, "🚀 Đang quét & đẩy lại các đơn chờ vốn...")
        tg_send_chat_action(chat_id, "typing")
        ok, text, kb = _action_retry_pending_partner_orders(partner)
        tg_send_message(chat_id, text, reply_markup=kb)
        return {"ok": ok}

    if cb_data == "d:unm":
        tg_answer_callback(cb_id)
        text, kb = _render_unmatched_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "d:csv":
        tg_answer_callback(cb_id, "📥 Đang xuất file CSV...")
        tg_send_chat_action(chat_id, "upload_document")
        csv_bytes = _build_orders_csv_bytes()
        import models as _models_csv
        fname = f"dth_orders_{_models_csv.now_gmt7().strftime('%Y%m%d_%H%M%S')}.csv"
        tg_send_document(chat_id, fname, csv_bytes, caption="📥 <b>Xuất toàn bộ đơn hàng DTH Portal</b>")
        return {"ok": True}

    # ---- Unmatched Transaction ForceReply (u:*) ----
    if cb_data.startswith("u:m:"):
        tid = cb_data[4:].strip()
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            f"MATCH:{tid}",
            f"🔗 <b>GÁN GIAO DỊCH <code>{_esc(tid)}</code></b>\nHãy reply tin nhắn này kèm <b>Mã Đơn Hàng</b> (VD: <code>CS12AB34</code>):",
            placeholder="Nhập mã đơn hàng (VD: CS12AB34)",
        )
        return {"ok": True}

    # ---- Paginated Orders List (ol:<svc>:<st>:<pg>) ----
    if cb_data.startswith("ol:"):
        parts = cb_data.split(":")
        svc = parts[1] if len(parts) > 1 else "all"
        st = parts[2] if len(parts) > 2 else "A"
        try:
            pg = int(parts[3]) if len(parts) > 3 else 1
        except ValueError:
            pg = 1
        tg_answer_callback(cb_id)
        text, kb = _render_orders_list(svc, st, pg)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    # ---- Orders Actions (o:*) ----
    if cb_data == "o:find":
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            "FIND",
            "🔍 <b>TÌM KIẾM ĐƠN HÀNG</b>\nReply tin nhắn này kèm <b>Mã đơn, SĐT Zalo, UID hoặc Username</b>:",
            placeholder="VD: CS12AB34 hoặc 0987654321",
        )
        return {"ok": True}

    if cb_data == "o:bulk":
        tg_answer_callback(cb_id)
        text, kb = _render_bulk_menu()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "o:b_rt":
        tg_answer_callback(cb_id, "🚀 Đang đẩy lại các đơn lỗi...")
        text, kb = _action_bulk_retry()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "o:b_cl":
        tg_answer_callback(cb_id, "🗑 Đang dọn dẹp đơn quá hạn...")
        text, kb = _action_bulk_clean_expired()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("o:"):
        parts = cb_data.split(":")
        act = parts[1] if len(parts) > 1 else ""
        oid = parts[2].strip().upper() if len(parts) > 2 else ""

        if act == "cart" and oid:
            tg_answer_callback(cb_id)
            text, kb = render_cart_batch_detail(oid)
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": True, "batch_code": oid}

        if act == "cartretry" and oid:
            ok_r, msg_r = action_cart_batch_retry_failed(oid)
            tg_answer_callback(cb_id, msg_r[:200], show_alert=not ok_r)
            text, kb = render_cart_batch_detail(oid, banner=f"{'🔁' if ok_r else '⚠️'} {_esc(msg_r)}")
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": ok_r, "batch_code": oid}

        if act == "v" and oid:
            tg_answer_callback(cb_id)
            text, kb = _render_order_detail(oid)
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": True}

        if act == "ap" and oid:
            ok, msg = _action_order_approve(oid)
            tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
            text, kb = _render_order_detail(oid, banner=f"{'✅' if ok else '❌'} {_esc(msg)}")
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": ok}

        if act == "rt" and oid:
            ok, msg = _action_order_retry(oid)
            tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
            text, kb = _render_order_detail(oid, banner=f"{'🚀' if ok else '❌'} {_esc(msg)}")
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": ok}

        if act == "dl" and oid:
            tg_answer_callback(cb_id)
            text, kb = _render_delivery_menu(oid)
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": True}

        if act == "dt" and oid and len(parts) > 3:
            tpl_key = parts[3].strip().lower()
            tpl = _DELIVERY_TEMPLATES.get(tpl_key)
            if not tpl:
                tg_answer_callback(cb_id, "Mẫu không tồn tại", show_alert=True)
                return {"ok": False}
            ok, msg = _action_order_deliver(oid, tpl[1])
            tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
            text, kb = _render_order_detail(oid, banner=f"{'🔑' if ok else '❌'} {_esc(msg)}")
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": ok}

        if act == "dli" and oid:
            tg_answer_callback(cb_id)
            tg_send_force_reply(
                chat_id,
                f"DELIV:{oid}",
                f"🔑 <b>BÀN GIAO TÀI KHOẢN CHO ĐƠN #{_esc(oid)}</b>\nReply tin nhắn này kèm thông tin tài khoản / hướng dẫn bàn giao cho khách:",
                placeholder="Email | Pass hoặc link kích hoạt...",
            )
            return {"ok": True}

        if act == "ed" and oid:
            tg_answer_callback(cb_id)
            tg_send_force_reply(
                chat_id,
                f"EDIT:{oid}",
                f"✏️ <b>SỬA ĐÍCH / MÃ MỜI / UID / LINK CHO ĐƠN #{_esc(oid)}</b>\nReply tin nhắn này kèm giá trị mới:",
                placeholder="Nhập mã mời / UID / username / link mới",
            )
            return {"ok": True}

        if act == "st" and oid:
            tg_answer_callback(cb_id)
            text, kb = _render_order_status_menu(oid)
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": True}

        if act == "ss" and oid and len(parts) > 3:
            ok, msg = _action_order_set_status(oid, parts[3])
            tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
            text, kb = _render_order_detail(oid, banner=f"{'🔄' if ok else '❌'} {_esc(msg)}")
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": ok}

        if act == "rf" and oid:
            ok, msg = _action_order_refund(oid)
            tg_answer_callback(cb_id, "✅ Đã xử lý hoàn voucher" if ok else msg[:200], show_alert=not ok)
            text, kb = _render_order_detail(oid, banner=msg)
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": ok}

        if act == "dn" and oid:
            ok, msg = _action_order_set_status(oid, "C")
            tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
            text, kb = _render_order_detail(oid, banner=f"{'✔️' if ok else '❌'} {_esc(msg)}")
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": ok}

        if act == "rm" and oid:
            tg_answer_callback(cb_id)
            text = f"⚠️ <b>XÁC NHẬN XÓA VĨNH VIỄN ĐƠN #{_esc(oid)}?</b>\nHành động này sẽ xóa đơn khỏi DB và không thể hoàn tác."
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "🗑 XÁC NHẬN XÓA", "callback_data": _safe_cb("o:rmc:", oid)},
                        {"text": "🔙 Hủy Bỏ", "callback_data": _safe_cb("o:v:", oid)},
                    ]
                ]
            }
            tg_edit_message(chat_id, message_id, text, reply_markup=kb)
            return {"ok": True}

        if act == "rmc" and oid:
            from routes.admin import _execute_bulk_delete_orders
            res_body, sc = _execute_bulk_delete_orders([oid])
            ok = bool(res_body.get("ok")) and int(sc) < 400
            msg = str(res_body.get("msg") or f"Đã xóa đơn #{oid}")
            tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
            text, kb = _render_orders_hub()
            tg_edit_message(chat_id, message_id, f"🗑 <b>{_esc(msg)}</b>\n━━━━━━━━━━━━━━━━━━\n{text}", reply_markup=kb)
            return {"ok": ok}

    # ---- Services & Pricing (s:*) ----
    if cb_data.startswith("s:tg:"):
        skey = cb_data.split(":", 2)[2].strip().lower()
        ok, _, msg = _toggle_service_flag(skey)
        tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
        text, kb = _render_services_hub()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": ok}

    if cb_data == "s:cs":
        tg_answer_callback(cb_id)
        text, kb = _render_chungsuc_hotlike_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("s:csp:"):
        try:
            pct = float(cb_data.split(":", 2)[2])
        except ValueError:
            pct = 0
        ok, msg = _action_chungsuc_percent(pct)
        tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
        text, kb = _render_chungsuc_hotlike_screen()
        tg_edit_message(chat_id, message_id, f"{'✅' if ok else '❌'} {_esc(msg)}\n━━━━━━━━━━━━━━━━━━\n{text}", reply_markup=kb)
        return {"ok": ok}

    if cb_data.startswith("s:cse:"):
        key = cb_data.split(":", 2)[2]
        tg_answer_callback(cb_id)
        hint = "Nhập giá bán /1.000 mới (VD: 10000) hoặc % markup (VD: 150%)" if key.startswith("hl_") else "Nhập giá mới bằng VNĐ (VD: 25000)"
        tg_send_force_reply(
            chat_id,
            f"CSPRICE:{key}",
            f"✏️ <b>SỬA GIÁ GÓI <code>{_esc(key)}</code></b>\n{hint}:",
            placeholder="VD: 25000",
        )
        return {"ok": True}

    if cb_data == "s:hlref":
        tg_answer_callback(cb_id, "🔄 Đang kiểm tra trạng thái Hotlike...")
        banner = "🔄 Đã làm mới trạng thái Hotlike."
        try:
            from services.partners import sync_hotlike_dual_maintenance
            st = sync_hotlike_dual_maintenance(force_refresh=True) or {}
            banner = f"🔄 Hotlike: Fire={'Bảo trì' if st.get('fire_maintenance') else 'OK'} | Moment={'Bảo trì' if st.get('moment_maintenance') else 'OK'}"
        except Exception as exc:
            banner = f"⚠️ Không thể kiểm tra Hotlike: {exc}"
        text, kb = _render_chungsuc_hotlike_screen()
        tg_edit_message(chat_id, message_id, f"{_esc(banner)}\n━━━━━━━━━━━━━━━━━━\n{text}", reply_markup=kb)
        return {"ok": True}

    if cb_data == "s:mgtg":
        cur_cfg = _get_cfg()
        mg = cur_cfg.setdefault("margin_guard", {"enabled": True, "min_margin_pct": 20, "action_mode": "auto_raise", "round_step": 500})
        mg["enabled"] = not bool(mg.get("enabled", True))
        _save_cfg(cur_cfg, sync_github=False)
        msg = f"🛡 Margin Guard: {'🟢 ĐÃ BẬT' if mg['enabled'] else '🔴 ĐÃ TẮT'}"
        tg_answer_callback(cb_id, msg)
        text, kb = _render_chungsuc_hotlike_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "s:mgrun":
        tg_answer_callback(cb_id, "⚡ Đang chạy Margin Guard...")
        cur_cfg = _get_cfg()
        hl_cfg = cur_cfg.get("hotlike_services") if isinstance(cur_cfg.get("hotlike_services"), dict) else {}
        try:
            from services.partners import _resolve_hotlike_mother_cost, enforce_hotlike_margin_guard
            mother_prices = {}
            for k, sc in hl_cfg.items():
                if isinstance(sc, dict):
                    c = _resolve_hotlike_mother_cost(sc)
                    if c > 0:
                        mother_prices[k] = c
            run_cfg = json.loads(json.dumps(cur_cfg))
            run_cfg.setdefault("margin_guard", {})["enabled"] = True
            res = enforce_hotlike_margin_guard(mother_prices, cfg=run_cfg) or {}
            if isinstance(run_cfg.get("hotlike_services"), dict):
                cur_cfg["hotlike_services"] = run_cfg["hotlike_services"]
                _save_cfg(cur_cfg, sync_github=False)
            trig = int(res.get("triggered_count") or 0)
            banner = f"⚡ Margin Guard xong: {trig} gói được điều chỉnh/bảo vệ."
        except Exception as exc:
            banner = f"❌ Lỗi Margin Guard: {exc}"
        text, kb = _render_chungsuc_hotlike_screen()
        tg_edit_message(chat_id, message_id, f"{_esc(banner)}\n━━━━━━━━━━━━━━━━━━\n{text}", reply_markup=kb)
        return {"ok": True}

    if cb_data == "s:lk":
        tg_answer_callback(cb_id)
        text, kb = _render_locket_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("s:lkp:"):
        pkg_id = cb_data.split(":", 2)[2]
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            f"LKPRICE:{pkg_id}",
            f"✏️ <b>SỬA GIÁ LOCKET GOLD (<code>{_esc(pkg_id)}</code>)</b>\nReply tin nhắn này kèm giá mới (VNĐ):",
            placeholder="VD: 30000",
        )
        return {"ok": True}

    if cb_data == "s:lktok":
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            "LKTOK",
            "🔑 <b>NẠP TOKEN LOCKET</b>\nReply tin nhắn này bằng cách:\n• Dán danh sách token (mỗi token 1 dòng), HOẶC\n• Đính kèm gửi thẳng file <code>.txt</code> chứa token!",
            placeholder="Dán token hoặc gửi file .txt...",
        )
        return {"ok": True}

    if cb_data == "s:mxh":
        tg_answer_callback(cb_id)
        text, kb = _render_mxh_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "s:mxhmk":
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            "MXHMK",
            "✏️ <b>SỬA % BIÊN LỢI NHUẬN MXH</b>\nReply tin nhắn này kèm % lợi nhuận mới (VD: <code>50</code> cho +50%):",
            placeholder="VD: 50",
        )
        return {"ok": True}

    if cb_data == "s:mxhsync":
        tg_answer_callback(cb_id, "🔄 Đang đồng bộ giá TangTim...")
        ok, msg = _action_mxh_sync()
        text, kb = _render_mxh_screen()
        tg_edit_message(chat_id, message_id, f"{'✅' if ok else '❌'} {_esc(msg)}\n━━━━━━━━━━━━━━━━━━\n{text}", reply_markup=kb)
        return {"ok": ok}

    if cb_data.startswith("s:mxhpl:"):
        plat = cb_data.split(":", 2)[2]
        ok, msg = _action_mxh_platform_toggle(plat)
        tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
        text, kb = _render_mxh_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": ok}

    if cb_data == "s:pr":
        tg_answer_callback(cb_id)
        text, kb = _render_premium_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("s:prt:"):
        sid = cb_data.split(":", 2)[2]
        prem = _load_premium_services_live(active_cfg)
        if sid not in prem:
            tg_answer_callback(cb_id, "Không tìm thấy dịch vụ", show_alert=True)
            return {"ok": False}
        cur = prem[sid].get("active", True) is not False
        prem[sid]["active"] = not cur
        _save_premium_services_live(prem, active_cfg)
        tg_answer_callback(cb_id, f"Đã {'BẬT' if not cur else 'TẮT'} {prem[sid].get('name', sid)}")
        text, kb = _render_premium_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("s:prv:"):
        sid = cb_data.split(":", 2)[2]
        tg_answer_callback(cb_id)
        text, kb = _render_premium_service_detail(sid)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("s:prpt:"):
        parts = cb_data.split(":", 3)
        sid = parts[2] if len(parts) > 2 else ""
        pid = parts[3] if len(parts) > 3 else ""
        prem = _load_premium_services_live(active_cfg)
        pkg = ((prem.get(sid) or {}).get("packages") or {}).get(pid)
        if not isinstance(pkg, dict):
            tg_answer_callback(cb_id, "Không tìm thấy gói", show_alert=True)
            return {"ok": False}
        pkg["active"] = not (pkg.get("active", True) is not False)
        _save_premium_services_live(prem, active_cfg)
        tg_answer_callback(cb_id, f"Đã {'BẬT' if pkg['active'] else 'TẮT'} {pkg.get('name', pid)}")
        text, kb = _render_premium_service_detail(sid)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("s:prpi:"):
        parts = cb_data.split(":")
        try:
            s_idx, p_idx = int(parts[2]), int(parts[3])
        except (IndexError, ValueError):
            tg_answer_callback(cb_id, "Dữ liệu không hợp lệ", show_alert=True)
            return {"ok": False}
        is_edit = len(parts) > 4 and parts[4] == "e"
        prem = _load_premium_services_live(active_cfg)
        sid, pid = _resolve_prem_pkg_by_idx(prem, s_idx, p_idx)
        if not sid or not pid:
            tg_answer_callback(cb_id, "Không tìm thấy gói", show_alert=True)
            return {"ok": False}
        if is_edit:
            tg_answer_callback(cb_id)
            tg_send_force_reply(
                chat_id,
                f"PRPRICE:{sid}:{pid}",
                f"✏️ <b>SỬA GIÁ GÓI <code>{_esc(pid)}</code> ({_esc(sid)})</b>\nReply tin nhắn này kèm giá mới (VNĐ):",
                placeholder="VD: 49000",
            )
            return {"ok": True}
        pkg = prem[sid]["packages"][pid]
        pkg["active"] = not (pkg.get("active", True) is not False)
        _save_premium_services_live(prem, active_cfg)
        tg_answer_callback(cb_id, f"Đã {'BẬT' if pkg['active'] else 'TẮT'} {pkg.get('name', pid)}")
        text, kb = _render_premium_service_detail(sid)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("s:prpe:"):
        parts = cb_data.split(":", 3)
        sid = parts[2] if len(parts) > 2 else ""
        pid = parts[3] if len(parts) > 3 else ""
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            f"PRPRICE:{sid}:{pid}",
            f"✏️ <b>SỬA GIÁ GÓI <code>{_esc(pid)}</code> ({_esc(sid)})</b>\nReply tin nhắn này kèm giá mới (VNĐ):",
            placeholder="VD: 49000",
        )
        return {"ok": True}

    if cb_data.startswith("s:prpa:"):
        sid = cb_data.split(":", 2)[2]
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            f"PRADD:{sid}",
            f"➕ <b>THÊM GÓI MỚI VÀO <code>{_esc(sid)}</code></b>\nReply theo đúng cú pháp:\n<code>Tên gói | Thời hạn | Giá</code>\n<i>VD: YouTube 6 Tháng | 6 Tháng | 180000</i>",
            placeholder="Tên gói | Thời hạn | Giá",
        )
        return {"ok": True}

    # ---- Vouchers (v:*) ----
    if cb_data.startswith("v:ls:"):
        try:
            pg = int(cb_data.split(":", 2)[2])
        except ValueError:
            pg = 1
        tg_answer_callback(cb_id)
        text, kb = _render_vouchers_screen(pg)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "v:new":
        tg_answer_callback(cb_id)
        text, kb = _render_voucher_new_menu()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("v:mk:"):
        try:
            amt = int(cb_data.split(":", 2)[2])
        except ValueError:
            amt = 0
        ok, msg = _action_create_voucher(amt)
        tg_answer_callback(cb_id, "✅ Đã tạo voucher!" if ok else msg[:200], show_alert=not ok)
        text, kb = _render_vouchers_screen(1)
        tg_edit_message(chat_id, message_id, f"{msg}\n━━━━━━━━━━━━━━━━━━\n{text}", reply_markup=kb)
        return {"ok": ok}

    if cb_data == "v:mkc":
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            "VCHNEW",
            "🎟 <b>TẠO VOUCHER TÙY CHỈNH</b>\nReply theo cú pháp:\n<code>Số tiền | SĐT Zalo (tuỳ chọn) | Ghi chú</code>\n<i>VD: 35000 | 0987654321 | Hoàn lỗi đơn CS</i>",
            placeholder="Số tiền | SĐT | Ghi chú",
        )
        return {"ok": True}

    if cb_data.startswith("v:dt:"):
        code = cb_data.split(":", 2)[2].strip().upper()
        tg_answer_callback(cb_id)
        text, kb = _render_voucher_detail_screen(code)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("v:tp:"):
        code = cb_data.split(":", 2)[2].strip().upper()
        tg_answer_callback(cb_id)
        text, kb = _render_voucher_topup_menu(code)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data.startswith("v:tpa:"):
        rest = cb_data.split(":", 2)[2].strip()
        if ":" in rest:
            code_part, amt_part = rest.rsplit(":", 1)
        else:
            code_part, amt_part = rest, ""
        code = code_part.strip().upper()
        ok, msg = _action_topup_voucher(code, amt_part.strip())
        tg_answer_callback(cb_id, "✅ Đã cộng tiền voucher!" if ok else msg[:200], show_alert=not ok)
        text, kb = _render_voucher_detail_screen(code, banner=msg)
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": ok}

    if cb_data.startswith("v:tpc:"):
        code = cb_data.split(":", 2)[2].strip().upper()
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            f"VOUCHER_TOPUP:{code}",
            f"➕ <b>CỘNG THÊM TIỀN CHO VOUCHER <code>{_esc(code)}</code></b>\n"
            f"Reply theo cú pháp:\n"
            f"<code>Số tiền | Ghi chú (tuỳ chọn)</code>\n"
            f"<i>VD: 50000 | Bù lỗi đơn hàng</i>\n"
            f"<i>(Số nguyên VNĐ tối thiểu 1.000đ)</i>",
            placeholder="Số tiền | Ghi chú (tuỳ chọn)",
        )
        return {"ok": True}

    if cb_data.startswith("v:rv:"):
        code = cb_data.split(":", 2)[2].strip()
        import models
        res = models.revoke_refund_voucher(None, code) or {}
        ok = bool(res.get("ok", True))
        msg = str(res.get("error") or f"Đã thu hồi mã {code}!")
        tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
        text, kb = _render_vouchers_screen(1)
        tg_edit_message(chat_id, message_id, f"{'🚫' if ok else '❌'} {_esc(msg)}\n━━━━━━━━━━━━━━━━━━\n{text}", reply_markup=kb)
        return {"ok": ok}

    if cb_data.startswith("v:dl:"):
        code = cb_data.split(":", 2)[2].strip().upper()
        import models
        v = models.get_refund_voucher_by_code(None, code)
        if not v:
            tg_answer_callback(cb_id, "Không tìm thấy mã hoàn tiền.", show_alert=True)
            return {"ok": False}
        rem = int(v.get("remaining_amount", v.get("amount", 0)) or 0)
        init_amt = int(v.get("initial_amount", rem) or rem)
        st = str(v.get("status") or "").upper()
        warn_line = (
            f"\n⚠️ <b>Cảnh báo:</b> Mã đang <b>ACTIVE</b> và vẫn còn <b>{_esc(_fmt_vnd(rem))}</b> chưa sử dụng!"
            if st == "ACTIVE" and rem > 0
            else ""
        )
        tg_answer_callback(cb_id)
        confirm_text = (
            f"🗑 <b>XÁC NHẬN XÓA VĨNH VIỄN VOUCHER <code>{_esc(code)}</code></b>\n"
            f"• Trạng thái: <b>{_esc(st)}</b>\n"
            f"• Số dư: <b>{_esc(_fmt_vnd(rem))} / {_esc(_fmt_vnd(init_amt))}</b>"
            f"{warn_line}\n\n"
            f"Hành động này không thể hoàn tác. Bạn chắc chắn muốn xóa?"
        )
        confirm_kb = {
            "inline_keyboard": [
                [{"text": "🗑 Xác Nhận Xóa Vĩnh Viễn", "callback_data": _safe_cb("v:dlc:", code)}],
                [
                    {"text": "⬅️ Quay Lại", "callback_data": _safe_cb("v:dt:", code)},
                    {"text": "🔙 DS Voucher", "callback_data": "m:vch"},
                ],
            ]
        }
        tg_edit_message(chat_id, message_id, confirm_text, reply_markup=confirm_kb)
        return {"ok": True}

    if cb_data.startswith("v:dlc:"):
        code = cb_data.split(":", 2)[2].strip().upper()
        ok, html_msg = _action_delete_voucher(code, force=True)
        tg_answer_callback(cb_id, f"Đã xóa mã {code}!" if ok else "Xóa voucher thất bại", show_alert=not ok)
        text, kb = _render_vouchers_screen(1)
        tg_edit_message(chat_id, message_id, f"{html_msg}\n━━━━━━━━━━━━━━━━━━\n{text}", reply_markup=kb)
        return {"ok": ok}

    # ---- Popup, Blacklist, VIP (p:*) ----
    if cb_data == "p:tg":
        import models
        ann = models.save_popup_announcement(action="toggle")
        tg_answer_callback(cb_id, f"Popup: {'🟢 BẬT' if ann.get('enabled') else '🔴 TẮT'}")
        text, kb = _render_popup_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "p:ed":
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            "POPUP",
            "📢 <b>CẬP NHẬT POPUP THÔNG BÁO</b>\nReply theo cú pháp:\n<code>Tiêu đề | Nội dung thông báo</code>\n<i>(Hoặc chỉ nhập nội dung để giữ tiêu đề hiện tại)</i>",
            placeholder="Tiêu đề | Nội dung thông báo...",
        )
        return {"ok": True}

    if cb_data == "p:cl":
        import models
        models.save_popup_announcement(action="clear")
        tg_answer_callback(cb_id, "🗑 Đã xóa sạch nội dung popup!")
        text, kb = _render_popup_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "p:bl":
        tg_answer_callback(cb_id)
        text, kb = _render_blacklist_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "p:bla":
        tg_answer_callback(cb_id)
        tg_send_force_reply(
            chat_id,
            "BLADD",
            "🚫 <b>THÊM VÀO DANH SÁCH ĐEN</b>\nReply theo cú pháp:\n<code>ip|phone|uid | giá_trị | lý_do</code>\n<i>VD: phone | 0987654321 | Spam đơn ảo</i>",
            placeholder="ip|phone|uid | giá_trị | lý_do",
        )
        return {"ok": True}

    if cb_data.startswith("p:bld:"):
        try:
            eid = int(cb_data.split(":", 2)[2])
        except ValueError:
            eid = 0
        import models
        db = models.SessionLocal()
        try:
            entry = db.query(models.Blacklist).filter_by(id=eid).first()
            if entry:
                pair = (entry.type, entry.value)
                db.delete(entry)
                db.commit()
                try:
                    from routes.admin import _remove_blacklist_from_json_mirror
                    _remove_blacklist_from_json_mirror([pair])
                except Exception:
                    pass
                msg = f"🔓 Đã gỡ #{eid} ({pair[1]}) khỏi blacklist!"
                ok = True
            else:
                msg = f"Không tìm thấy mục #{eid}."
                ok = False
        except Exception as exc:
            try:
                db.rollback()
            except Exception:
                pass
            msg = f"Lỗi gỡ blacklist #{eid}: {exc}"
            ok = False
        finally:
            db.close()
        tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
        text, kb = _render_blacklist_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": ok}

    if cb_data == "p:vip":
        tg_answer_callback(cb_id)
        text, kb = _render_vip_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    if cb_data == "p:viptg":
        cur_cfg = _get_cfg()
        cur_state = cur_cfg.get("vip_enabled", True) is not False
        cur_cfg["vip_enabled"] = not cur_state
        _save_cfg(cur_cfg, sync_github=False)
        tg_answer_callback(cb_id, f"👑 VIP: {'🟢 BẬT' if not cur_state else '🔴 TẮT'}")
        text, kb = _render_vip_screen()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    # ---- System & Backup (y:*) ----
    if cb_data.startswith("y:qr:"):
        partner = cb_data.split(":", 2)[2]
        ok, msg = _action_send_partner_qr(chat_id, partner)
        tg_answer_callback(cb_id, msg[:200], show_alert=not ok)
        return {"ok": ok}

    if cb_data == "y:gh":
        tg_answer_callback(cb_id, "☁️ Đang đồng bộ GitHub...")
        ok, msg = _action_github_sync()
        text, kb = _render_system_screen(site_base_url)
        tg_edit_message(chat_id, message_id, f"{msg}\n━━━━━━━━━━━━━━━━━━\n{text}", reply_markup=kb)
        return {"ok": ok}

    if cb_data == "y:hlth":
        tg_answer_callback(cb_id, "🩺 Đang kiểm tra sức khỏe...")
        text, kb = _action_health_check()
        tg_edit_message(chat_id, message_id, text, reply_markup=kb)
        return {"ok": True}

    tg_answer_callback(cb_id, "Nút này đã cũ. Mở menu để dùng nút mới.", show_alert=True)
    return {"ok": False, "text": f"Unsupported callback: {cb_data}"}


# ==============================================================================
# FORCE REPLY & ADMIN COMMAND MESSAGE HANDLER
# ==============================================================================

def _handle_force_reply_submission(action_parts: list, message: dict, chat_id) -> dict:
    act = str(action_parts[0] if action_parts else "").upper()
    text = str(message.get("text") or message.get("caption") or "").strip()

    if act == "TICKET_REPLY":
        tcode = action_parts[1] if len(action_parts) > 1 else ""
        return _action_admin_reply_support_ticket(tcode, text, chat_id)

    if act == "MATCH":
        tid = ":".join(action_parts[1:]) if len(action_parts) > 1 else ""
        ok, msg = _manual_match_transaction(tid, text)
        kb = {"inline_keyboard": [[{"text": "⚠️ DS Dòng Tiền Lệch", "callback_data": "d:unm"}, {"text": "🏠 Menu Admin", "callback_data": "m:home"}]]}
        tg_send_message(chat_id, f"{'✅' if ok else '❌'} {_esc(msg)}", reply_markup=kb)
        return {"ok": ok}

    if act == "LMFIND":
        from services.telegram_admin_lumi import find
        resp_text, kb = find(text)
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True}

    if act == "LMADJ":
        from services import telegram_admin_lumi as lumi
        user_id = action_parts[1] if len(action_parts) > 1 else ""
        sender = str((message.get("from") or {}).get("id") or "")
        ok, note = lumi.adjust(user_id, text, str(message.get("intent_token") or ""), f"telegram:{sender}")
        resp_text, kb = lumi.render(f"lm:c:{user_id}")
        tg_send_message(chat_id, f"{'✅' if ok else '❌'} <b>{_esc(note)}</b>\n\n{resp_text}", reply_markup=kb)
        return {"ok": ok}

    if act == "FIND":
        resp_text, kb = _action_find_orders(text)
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True}

    if act == "DELIV":
        oid = action_parts[1] if len(action_parts) > 1 else ""
        ok, msg = _action_order_deliver(oid, text)
        resp_text, kb = _render_order_detail(oid, banner=f"{'🔑' if ok else '❌'} {_esc(msg)}")
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": ok}

    if act == "EDIT":
        oid = action_parts[1] if len(action_parts) > 1 else ""
        ok, msg = _action_order_edit_target(oid, text)
        resp_text, kb = _render_order_detail(oid, banner=f"{'✏️' if ok else '❌'} {msg}")
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": ok}

    if act == "CSPRICE":
        key = action_parts[1] if len(action_parts) > 1 else ""
        ok, msg = _action_chungsuc_or_hotlike_price(key, text)
        resp_text, kb = _render_chungsuc_hotlike_screen()
        tg_send_message(chat_id, f"{'✅' if ok else '❌'} {_esc(msg)}\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": ok}

    if act == "LKPRICE":
        pkg_id = action_parts[1] if len(action_parts) > 1 else ""
        ok, msg = _action_locket_price(pkg_id, text)
        resp_text, kb = _render_locket_screen()
        tg_send_message(chat_id, f"{'✅' if ok else '❌'} {_esc(msg)}\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": ok}

    if act == "LKTOK":
        doc = message.get("document") or {}
        raw_content = text
        if isinstance(doc, dict) and doc.get("file_id"):
            file_txt = tg_download_file_text(doc["file_id"])
            if file_txt:
                raw_content = f"{raw_content}\n{file_txt}".strip()
        lines = [ln.strip() for ln in raw_content.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        if not lines:
            tg_send_message(chat_id, "❌ Không tìm thấy token nào trong tin nhắn hoặc file gửi lên.")
            return {"ok": False}
        added, total = _save_locket_tokens_list(lines)
        resp_text, kb = _render_locket_screen()
        tg_send_message(chat_id, f"✅ Đã nạp thêm <b>{added}</b> token mới (Tổng kho: <b>{total}</b>)!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True}

    if act == "MXHMK":
        ok, msg = _action_mxh_margin(text)
        resp_text, kb = _render_mxh_screen()
        tg_send_message(chat_id, f"{'✅' if ok else '❌'} {_esc(msg)}\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": ok}

    if act == "PRPRICE":
        sid = action_parts[1] if len(action_parts) > 1 else ""
        pid = action_parts[2] if len(action_parts) > 2 else ""
        digits = re.sub(r"[^0-9]", "", text)
        if not digits or int(digits) <= 0:
            tg_send_message(chat_id, "❌ Giá gói phải là số nguyên dương.")
            return {"ok": False}
        price = int(digits)
        cfg = _get_cfg()
        prem = _load_premium_services_live(cfg)
        pkg = ((prem.get(sid) or {}).get("packages") or {}).get(pid)
        if not isinstance(pkg, dict):
            tg_send_message(chat_id, f"❌ Không tìm thấy gói '{_esc(pid)}' trong '{_esc(sid)}'.")
            return {"ok": False}
        pkg["price"] = price
        pkg["price_formatted"] = _fmt_vnd(price)
        _save_premium_services_live(prem, cfg)
        resp_text, kb = _render_premium_service_detail(sid)
        tg_send_message(chat_id, f"✅ Đã cập nhật giá <b>{_esc(pkg.get('name', pid))}</b> → <b>{_esc(_fmt_vnd(price))}</b>!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True}

    if act == "PRADD":
        sid = action_parts[1] if len(action_parts) > 1 else ""
        segs = [s.strip() for s in text.split("|")]
        if len(segs) < 3:
            tg_send_message(chat_id, "❌ Sai cú pháp! Nhập: <code>Tên gói | Thời hạn | Giá</code>")
            return {"ok": False}
        pname, dur, raw_p = segs[0], segs[1] or "1 Tháng", segs[2]
        digits = re.sub(r"[^0-9]", "", raw_p)
        if not pname or not digits or int(digits) <= 0:
            tg_send_message(chat_id, "❌ Tên gói hoặc giá tiền không hợp lệ.")
            return {"ok": False}
        price = int(digits)
        cfg = _get_cfg()
        prem = _load_premium_services_live(cfg)
        if sid not in prem or not isinstance(prem[sid], dict):
            tg_send_message(chat_id, f"❌ Không tìm thấy dịch vụ '{_esc(sid)}'.")
            return {"ok": False}
        slug = re.sub(r"[^a-z0-9]+", "_", pname.lower()).strip("_")[:24] or "pkg"
        pid = f"{sid}_{slug}_{int(time.time()) % 1000}"
        prem[sid].setdefault("packages", {})[pid] = {
            "id": pid,
            "name": pname,
            "duration": dur,
            "price": price,
            "price_formatted": _fmt_vnd(price),
            "badge": "",
            "desc": f"{pname} ({dur})",
            "active": True,
        }
        _save_premium_services_live(prem, cfg)
        resp_text, kb = _render_premium_service_detail(sid)
        tg_send_message(chat_id, f"✅ Đã thêm gói <b>{_esc(pname)}</b> ({_esc(_fmt_vnd(price))})!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True}

    if act == "VCHNEW":
        segs = [s.strip() for s in text.split("|")]
        digits = re.sub(r"[^0-9]", "", segs[0] if segs else "")
        if not digits or int(digits) <= 0:
            tg_send_message(chat_id, "❌ Số tiền voucher phải là số nguyên dương.")
            return {"ok": False}
        bound = segs[1] if len(segs) > 1 else ""
        note = segs[2] if len(segs) > 2 else ""
        ok, msg = _action_create_voucher(int(digits), bound_target=bound, note=note)
        resp_text, kb = _render_vouchers_screen(1)
        tg_send_message(chat_id, f"{msg}\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": ok}

    if act == "VOUCHER_TOPUP":
        code = action_parts[1].strip().upper() if len(action_parts) > 1 else ""
        if not code:
            tg_send_message(chat_id, "❌ Thiếu mã voucher cần cộng thêm tiền.")
            return {"ok": False}
        segs = [s.strip() for s in text.split("|", 1)]
        raw_amt = segs[0] if segs else ""
        note = segs[1] if len(segs) > 1 else ""
        ok, msg = _action_topup_voucher(code, raw_amt, note=note)
        if not ok:
            resp_text, kb = _render_voucher_topup_menu(code, banner=f"❌ {_esc(msg)}")
            tg_send_message(chat_id, resp_text, reply_markup=kb)
            return {"ok": False}
        resp_text, kb = _render_voucher_detail_screen(code, banner=msg)
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True}

    if act == "POPUP":
        import models
        if "|" in text:
            t_part, c_part = [p.strip() for p in text.split("|", 1)]
            models.save_popup_announcement(enabled=True, title=(t_part or None), content=c_part)
        else:
            models.save_popup_announcement(enabled=True, content=text)
        resp_text, kb = _render_popup_screen()
        tg_send_message(chat_id, f"✅ Đã lưu & bật Popup!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True}

    if act == "BLADD":
        segs = [s.strip() for s in text.split("|")]
        if len(segs) < 2:
            tg_send_message(chat_id, "❌ Sai cú pháp! Nhập: <code>ip|phone|uid | giá_trị | lý_do</code>")
            return {"ok": False}
        b_type = segs[0].lower()
        val = segs[1]
        reason = segs[2] if len(segs) > 2 and segs[2] else "Chặn từ Telegram Admin"
        if b_type not in ("ip", "phone", "uid") or not val:
            tg_send_message(chat_id, "❌ Loại phải là <code>ip</code>, <code>phone</code> hoặc <code>uid</code> và giá trị không được trống.")
            return {"ok": False}
        import models
        models.add_to_blacklist(b_type, val, reason)
        resp_text, kb = _render_blacklist_screen()
        tg_send_message(chat_id, f"✅ Đã thêm [{_esc(b_type.upper())}] <code>{_esc(val)}</code> vào Blacklist!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True}

    if act == "SH_STOCK":
        try:
            pid = int(action_parts[1]) if len(action_parts) > 1 else 0
        except ValueError:
            pid = 0
        doc = message.get("document") or {}
        raw_content = text
        if isinstance(doc, dict) and doc.get("file_id"):
            file_txt = tg_download_file_text(doc["file_id"])
            if file_txt:
                raw_content = f"{raw_content}\n{file_txt}".strip()
        from services.tg_shop_stock_service import bulk_import_stock_items
        res = bulk_import_stock_items(pid, raw_content, trigger_fifo=True)
        resp_text, kb = _render_shopadmin_home()
        if not res.get("ok"):
            tg_send_message(chat_id, f"❌ Nhập kho thất bại: {_esc(res.get('error') or '')}\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
            return {"ok": False}
        banner = (
            f"✅ <b>NHẬP KHO THÀNH CÔNG — SP #{pid} ({_esc(res.get('product_name') or '')})</b>\n"
            f"• Thêm mới: <b>{res['added']}</b> | Bỏ qua trùng: <b>{res['skipped_duplicates']}</b>\n"
            f"• Tự giao FIFO Pre-order: <b>{res['fifo_fulfilled_count']}</b> đơn\n"
            f"• Tồn kho hiện tại: <b>{res['available_stock']}</b>"
        )
        tg_send_message(chat_id, f"{banner}\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True}

    if act == "SH_RATE":
        from services.tg_shop_wallet_service import set_exchange_rate_usdt
        raw_r = re.sub(r"[^0-9.]", "", text.replace(",", ""))
        try:
            new_rate = set_exchange_rate_usdt(float(raw_r))
        except Exception as exc:
            tg_send_message(chat_id, f"❌ Tỷ giá không hợp lệ: {_esc(exc)}")
            return {"ok": False}
        resp_text, kb = _render_shopadmin_home()
        tg_send_message(chat_id, f"✅ Đã cập nhật tỷ giá: <code>1 USDT = {_esc(_fmt_vnd(new_rate))}</code>!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True}

    if act in ("SH_WAL", "SH_WALU"):
        from services.tg_shop_wallet_service import admin_adjust_wallet
        segs = [s.strip() for s in text.split("|")]
        if act == "SH_WALU":
            target_cid = action_parts[1].strip() if len(action_parts) > 1 else ""
            raw_delta = segs[0] if segs else ""
            reason = segs[1] if len(segs) > 1 else "Admin điều chỉnh qua Telegram"
        else:
            if len(segs) < 2:
                tg_send_message(chat_id, "❌ Sai cú pháp! Nhập: <code>chat_id | +50000 | Lý do</code>")
                return {"ok": False}
            target_cid = segs[0]
            raw_delta = segs[1]
            reason = segs[2] if len(segs) > 2 else "Admin điều chỉnh qua Telegram"
        try:
            raw_digits = re.sub(r"[.,\sđdDĐ]|vnd|VND", "", raw_delta)
            if not re.fullmatch(r"[+-]?\d+", raw_digits):
                raise ValueError("invalid delta")
            delta_val = int(raw_digits)
        except ValueError:
            tg_send_message(chat_id, "❌ Số tiền điều chỉnh phải là số nguyên (VD: <code>+50000</code> hoặc <code>-20000</code>).")
            return {"ok": False}
        res = admin_adjust_wallet(target_cid, delta_val, reason=reason)
        if not res.get("ok"):
            tg_send_message(chat_id, f"❌ {_esc(res.get('error') or '')}")
            return {"ok": False}
        sign = "+" if delta_val > 0 else ""
        resp_text, kb = _render_shopadmin_user_card(
            target_cid,
            banner=f"✅ Đã điều chỉnh ví <b>{sign}{_esc(_fmt_vnd(delta_val))}</b> (Số dư mới: <b>{_esc(_fmt_vnd(res['balance_after_vnd']))}</b>)",
        )
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True}

    if act == "SH_USR":
        target_cid = text.strip().split()[0] if text.strip() else ""
        if not target_cid:
            tg_send_message(chat_id, "❌ Vui lòng nhập Telegram Chat ID.")
            return {"ok": False}
        resp_text, kb = _render_shopadmin_user_card(target_cid)
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True}

    if act == "SH_PDC":
        target_cid = action_parts[1].strip() if len(action_parts) > 1 else ""
        try:
            pct = float(text.strip().replace("%", "").replace(",", "."))
            if pct < 0 or pct > 90:
                raise ValueError("0-90%")
        except Exception:
            tg_send_message(chat_id, "❌ % chiết khấu phải nằm trong khoảng 0 đến 90.")
            return {"ok": False}
        import models
        from services.tg_shop_wallet_service import get_or_create_wallet_user
        db = models.SessionLocal()
        try:
            u, _ = get_or_create_wallet_user(target_cid, db=db)
            u.partner_discount_pct = round(pct, 2)
            if pct > 0:
                u.is_partner = True
            db.commit()
        except Exception as exc:
            db.rollback()
            tg_send_message(chat_id, f"❌ Lỗi cập nhật: {_esc(exc)}")
            return {"ok": False}
        finally:
            db.close()
        resp_text, kb = _render_shopadmin_user_card(target_cid, banner=f"✅ Đã cập nhật chiết khấu đại lý: <b>{pct:g}%</b>")
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True}

    if act == "SH_ADDCAT":
        segs = [s.strip() for s in text.split("|")]
        n_vi = segs[0] if segs else ""
        if not n_vi:
            tg_send_message(chat_id, "❌ Tên danh mục không được để trống.")
            return {"ok": False}
        n_en = segs[1] if len(segs) > 1 and segs[1] else n_vi
        n_zh = segs[2] if len(segs) > 2 and segs[2] else n_vi
        import models
        db = models.SessionLocal()
        try:
            cat = models.DigitalStockCategory(name_vi=n_vi[:120], name_en=n_en[:120], name_zh=n_zh[:120], sort_order=10, is_active=True)
            db.add(cat)
            db.commit()
            cid = cat.id
        except Exception as exc:
            db.rollback()
            tg_send_message(chat_id, f"❌ Lỗi tạo danh mục: {_esc(exc)}")
            return {"ok": False}
        finally:
            db.close()
        resp_text, kb = _render_shopadmin_catalog(pick_for_stock=False)
        tg_send_message(chat_id, f"✅ Đã tạo danh mục #{cid} <b>{_esc(n_vi)}</b>!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True}

    if act == "SH_ADDPRD":
        segs = [s.strip() for s in text.split("|")]
        if len(segs) < 3:
            tg_send_message(chat_id, "❌ Sai cú pháp! Nhập: <code>category_id | Tên SP | Giá VNĐ | Bảo hành</code>")
            return {"ok": False}
        try:
            cat_id = int(re.sub(r"[^0-9]", "", segs[0]))
            price = int(re.sub(r"[^0-9]", "", segs[2]))
        except ValueError:
            tg_send_message(chat_id, "❌ category_id và Giá VNĐ phải là số nguyên.")
            return {"ok": False}
        pname = segs[1][:160]
        if not pname:
            tg_send_message(chat_id, "❌ Tên sản phẩm không được để trống.")
            return {"ok": False}
        warranty = segs[3][:500] if len(segs) > 3 else "Bảo hành theo quy định DTHub"
        import models
        db = models.SessionLocal()
        try:
            if db.get(models.DigitalStockCategory, cat_id) is None:
                tg_send_message(chat_id, f"❌ Không tìm thấy danh mục #{cat_id}.")
                return {"ok": False}
            prod = models.DigitalStockProduct(
                category_id=cat_id,
                name_vi=pname,
                name_en=pname,
                name_zh=pname,
                price_vnd=max(0, price),
                warranty_desc=warranty,
                is_active=True,
                sort_order=10,
            )
            db.add(prod)
            db.commit()
            pid = prod.id
        except Exception as exc:
            db.rollback()
            tg_send_message(chat_id, f"❌ Lỗi tạo sản phẩm: {_esc(exc)}")
            return {"ok": False}
        finally:
            db.close()
        resp_text, kb = _render_shopadmin_catalog(pick_for_stock=False)
        tg_send_message(chat_id, f"✅ Đã tạo sản phẩm #{pid} <b>{_esc(pname)}</b> ({_esc(_fmt_vnd(price))})!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True}

    return {"ok": False, "text": f"Unknown ForceReply action: {act}"}


def process_telegram_message(message: dict, cfg: dict = None, site_base_url: str = "", base_url: str = "") -> dict:
    return _process_telegram_message_impl(message, cfg=cfg, site_base_url=site_base_url, base_url=base_url)


def _process_telegram_message_impl(message: dict, cfg: dict = None, site_base_url: str = "", base_url: str = "", *, confirmed=False) -> dict:
    if not isinstance(message, dict):
        return {"ok": False, "handled": False}
    site_base_url = site_base_url or base_url

    active_cfg = cfg if isinstance(cfg, dict) else _get_cfg()
    from_id = str((message.get("from") or {}).get("id") or "").strip()
    chat_id = (message.get("chat") or {}).get("id")
    if not (chat_id and str(chat_id) == from_id and str((message.get("chat") or {}).get("type") or "").lower() == "private" and _is_admin(from_id, active_cfg)):
        logger.warning("Telegram admin message denied")
        return {"ok": False, "handled": False, "is_admin": False}

    action_parts = parse_force_reply_action(message)
    from services.telegram_admin_intents import message_requires_confirmation
    if not confirmed and message_requires_confirmation(message, action_parts):
        if action_parts and str(action_parts[0]).upper() == "LMADJ":
            from services import telegram_admin_lumi as lumi
            try:
                lumi.parse_adjust(message.get("text"))
            except lumi.staff.StaffError as exc:
                user_id = str(action_parts[1] if len(action_parts) > 1 else "")
                tg_send_force_reply(chat_id, f"LMADJ:{user_id}", lumi.adjust_form(user_id, str(exc)),
                                    placeholder="+50 Lý do")
                return {"ok": False, "handled": True, "is_admin": True}
        safe_message = {k: message[k] for k in ("text", "caption", "document", "reply_to_message") if k in message}
        cmd = str(message.get("text") or "").strip().split()
        action = str(action_parts[0] if action_parts else (cmd[0] if cmd else "document"))[:64]
        # Never repeat delivery credentials, tokens, phone numbers, or raw file contents in a confirmation.
        preview = f"Thao tác: {action}"
        if action.upper() in ("CSPRICE", "LKPRICE", "MXHMK", "PRPRICE", "SH_RATE"):
            value = str(message.get("text") or "").strip()
            if re.fullmatch(r"[0-9.,%\s]+", value):
                preview += f" • Giá trị: {value[:40]}"
        if action.upper() in ("VCHNEW", "VOUCHER_TOPUP", "SH_WALU", "SH_PDC"):
            amount_part = str(message.get("text") or "").split("|", 1)[0].strip()
            if re.fullmatch(r"[+\-0-9.,%\s]+", amount_part):
                preview += f" • Giá trị: {amount_part[:40]}"
        if action.upper() == "MATCH" and action_parts and len(action_parts) >= 2:
            safe_order = str(message.get("text") or "").strip().upper()
            if re.fullmatch(r"[#A-Z0-9_-]{3,64}", safe_order):
                preview += f" • Gán giao dịch {str(action_parts[1])[:32]} cho {safe_order}"
        if action.upper() in ("VOUCHER_TOPUP", "SH_WALU", "SH_PDC") and action_parts and len(action_parts) >= 2:
            preview += f" • Mã: {str(action_parts[1])[:64]}"
        if len(cmd) >= 4 and cmd[0].lower().split("@", 1)[0] in ("/shopadmin", "/khoso", "/shop") and cmd[1].lower() == "wallet":
            if re.fullmatch(r"[0-9]{1,19}", cmd[2]) and re.fullmatch(r"[+\-0-9.,]+", cmd[3]):
                preview += f" • Điều chỉnh ví {cmd[2]}: {cmd[3]}"
        try:
            from services.telegram_admin_confirm import subject_of_message
            return _confirmation_prompt(chat_id, action, {"type": "message", "message": safe_message},
                                        subject_of_message(message, action_parts, preview))
        except Exception:
            logger.exception("Telegram admin confirmation creation failed")
            tg_send_message(chat_id, "Không thể tạo xác nhận an toàn. Chưa có dữ liệu nào thay đổi.")
            return {"ok": False, "handled": True, "is_admin": True}
    is_non_bc_force_reply = bool(
        action_parts and not str(action_parts[0] or "").strip().upper().startswith("BC_")
    )
    if not is_non_bc_force_reply:
        raw_text = str(message.get("text") or "").strip()
        caption_text = str(message.get("caption") or "").strip()
        reply_msg = message.get("reply_to_message") if isinstance(message.get("reply_to_message"), dict) else {}
        reply_to_text = str(reply_msg.get("text") or reply_msg.get("caption") or "")
        has_photo = bool(message.get("photo"))
        if raw_text or caption_text or has_photo:
            from services.telegram_admin_broadcast_commands import (
                get_admin_broadcast_state,
                handle_admin_broadcast_message,
                is_broadcast_command_or_state,
            )
            if is_broadcast_command_or_state(chat_id, text=(raw_text or caption_text), reply_to_text=reply_to_text) or (
                has_photo and bool(get_admin_broadcast_state(chat_id))
            ):
                return handle_admin_broadcast_message(
                    message,
                    cfg=active_cfg,
                    site_base_url=site_base_url,
                    base_url=base_url or site_base_url,
                )

    if not _is_admin(from_id, active_cfg) or not _is_admin(chat_id, active_cfg):
        return {"ok": False, "handled": False, "is_admin": False}

    # 1. Check stateless ForceReply action first
    if action_parts:
        res = _handle_force_reply_submission(action_parts, message, chat_id)
        return {**res, "handled": True, "is_admin": True}

    # 2. Check standalone .txt file upload for Locket tokens
    doc = message.get("document")
    caption = str(message.get("caption") or "").strip()
    if isinstance(doc, dict) and doc.get("file_id"):
        fname = str(doc.get("file_name") or "").lower()
        if fname.endswith(".txt") or "token" in caption.lower() or "locket" in caption.lower():
            file_txt = tg_download_file_text(doc["file_id"])
            lines = [ln.strip() for ln in file_txt.splitlines() if ln.strip() and not ln.strip().startswith("#")]
            if lines:
                added, total = _save_locket_tokens_list(lines)
                resp_text, kb = _render_locket_screen()
                tg_send_message(chat_id, f"✅ Đã nạp <b>{added}</b> token Locket từ file <code>{_esc(doc.get('file_name'))}</code> (Tổng: <b>{total}</b>)!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
                return {"ok": True, "handled": True, "is_admin": True}

    text = str(message.get("text") or "").strip()
    if not text:
        return {"ok": True, "handled": False, "is_admin": True}

    # If customer-style order code is sent without slash, let caller or detail view handle;
    # Wait: if admin sends /start order_XYZ, let caller handle tracking if needed, else bare /start opens console.
    if re.match(r"^/start(?:@\w+)?\s+order[_-]", text, re.IGNORECASE):
        return {"ok": False, "handled": False, "is_admin": True}

    parts = text.split(None, 1)
    raw_cmd = parts[0].lower()
    cmd = raw_cmd.split("@", 1)[0]
    arg = parts[1].strip() if len(parts) > 1 else ""

    # Read-only assistant; existing commands and ForceReply retain priority.
    from services.ai_admin_assistant import handle_admin_ai_message
    ai_result = handle_admin_ai_message(
        message, active_cfg, is_admin=_is_admin, send_message=tg_send_message,
        run_command=lambda synthetic: _process_telegram_message_impl(
            synthetic, cfg=active_cfg, site_base_url=site_base_url, base_url=base_url))
    if ai_result is not None:
        return ai_result

    if cmd in ("/receipts", "/tele_errors"):
        import models
        from datetime import timedelta
        from sqlalchemy import and_, or_
        db = models.SessionLocal()
        try:
            cutoff = models.now_gmt7() - timedelta(minutes=15)
            rows = db.query(models.TelegramUpdateReceipt).filter(or_(
                models.TelegramUpdateReceipt.state == "FAILED",
                and_(models.TelegramUpdateReceipt.state == "PROCESSING", models.TelegramUpdateReceipt.created_at <= cutoff),
            )).order_by(models.TelegramUpdateReceipt.created_at.desc()).limit(20).all()
            lines = ["<b>Telegram • lượt xử lý cần kiểm tra</b>"]
            if not rows:
                lines.append("Không có lượt lỗi hoặc quá 15 phút chưa hoàn tất.")
            for row in rows:
                lines.append(f"• {_esc(row.bot)} / <code>{row.update_id}</code> — {_esc(row.state)}")
            notifications = db.query(models.TelegramOrderNotification).filter(models.TelegramOrderNotification.state.in_(["FAILED", "BLOCKED"])).order_by(models.TelegramOrderNotification.last_attempt_at.desc()).limit(20).all()
            if notifications:
                lines.append("<b>Thông báo khách chưa gửi được:</b>")
                for notice in notifications:
                    lines.append(f"• #{_esc(notice.order_code)} • {_esc(notice.event_type)} • {_esc(notice.state)} ({notice.attempts} lần)")
            lines.append("Kiểm tra đơn/giao dịch thật trên web trước khi thao tác lại. Bot không tự chạy lại tác vụ có thể đã chuyển tiền.")
            tg_send_message(chat_id, "\n".join(lines), reply_markup={"inline_keyboard": [[{"text": "Trang chủ", "callback_data": "m:home"}]]})
            return {"ok": True, "handled": True, "is_admin": True}
        finally:
            db.close()

    if cmd == "/start" and re.fullmatch(r"[ot]_[A-Za-z0-9_-]{1,50}", arg):
        # The button under an alert in a group leads here.
        resp_text, kb = _render_view(("o:v:" if arg[0] == "o" else "adm:tkv:") + arg[2:].upper(), active_cfg)
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/admin", "/start", "/menu", "/help"):
        resp_text, kb = _render_home_screen(active_cfg, site_base_url)
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/tim", "/find", "/search"):
        if not arg:
            tg_send_force_reply(
                chat_id,
                "FIND",
                "🔍 <b>TÌM KIẾM ĐƠN HÀNG</b>\nNhập Mã đơn, SĐT Zalo, UID hoặc Username cần tìm:",
                placeholder="VD: CS12AB34 hoặc 0987654321",
            )
        else:
            resp_text, kb = _action_find_orders(arg)
            tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/khach", "/customer", "/lumi", "/diem"):
        from services import telegram_admin_lumi as lumi
        if arg:
            resp_text, kb = lumi.find(arg)
        elif cmd in ("/khach", "/customer"):
            tg_send_force_reply(chat_id, "LMFIND", lumi.FIND_FORM, placeholder="CS12AB34 hoặc 0987654321")
            return {"ok": True, "handled": True, "is_admin": True}
        else:
            resp_text, kb = lumi.render("lm:home")
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/ops", "/vanhanh", "/qua", "/tang"):
        from services import telegram_admin_lumi as lumi
        resp_text, kb = lumi.render("lm:ops" if cmd in ("/ops", "/vanhanh") else "lm:gift:all") if not arg else lumi.find(arg, gift=True)
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/health", "/suckhoe"):
        resp_text, kb = _action_health_check()
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/stats", "/thongke"):
        resp_text, kb = _render_dash_screen()
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/report", "/baocao"):
        tg_send_chat_action(chat_id, "typing")
        from services.admin_executive_kpi import send_admin_executive_brief_telegram
        res_rep = send_admin_executive_brief_telegram(chat_id=chat_id)
        if isinstance(res_rep, dict) and res_rep.get("ok") is False:
            tg_send_message(chat_id, f"⚠️ Không thể gửi báo cáo điều hành: {_esc(res_rep.get('error') or 'Lỗi nội bộ')}")
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/kpi", "/kpicard"):
        tg_send_chat_action(chat_id, "upload_photo")
        from services.admin_executive_kpi import send_admin_kpi_card_telegram
        res_kpi = send_admin_kpi_card_telegram(chat_id=chat_id)
        if not res_kpi.get("ok"):
            tg_send_message(chat_id, f"⚠️ Không thể gửi thẻ ảnh KPI: {_esc(res_kpi.get('error') or 'Lỗi nội bộ')}")
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/unmatched", "/dongtien", "/chokhop"):
        resp_text, kb = _render_unmatched_screen()
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/export", "/csv"):
        tg_send_chat_action(chat_id, "upload_document")
        csv_bytes = _build_orders_csv_bytes()
        import models as _models_csv
        fname = f"dth_orders_{_models_csv.now_gmt7().strftime('%Y%m%d_%H%M%S')}.csv"
        tg_send_document(chat_id, fname, csv_bytes, caption="📥 <b>Xuất toàn bộ đơn hàng DTH Portal</b>")
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/orders", "/don", "/pending", "/order", "/donhang"):
        if arg:
            arg_code = arg.split()[0].strip().lstrip("#").upper()
            if is_cart_batch_code(arg_code):
                resp_text, kb = render_cart_batch_detail(arg_code)
            else:
                resp_text, kb = _action_find_orders(arg)
            tg_send_message(chat_id, resp_text, reply_markup=kb)
            return {"ok": True, "handled": True, "is_admin": True}
        resp_text, kb = _render_orders_hub()
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/services", "/dichvu"):
        resp_text, kb = _render_services_hub()
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/vouchers", "/voucher"):
        resp_text, kb = _render_vouchers_screen(1)
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/delvoucher", "/xoavoucher"):
        code_arg = arg.split()[0].strip().lstrip("#").upper() if arg else ""
        if not code_arg:
            tg_send_message(
                chat_id,
                "❓ Thiếu mã hoàn tiền cần xóa.\n• Cú pháp: <code>/delvoucher MÃ_VOUCHER</code> (VD: <code>/delvoucher RF123456</code>)",
            )
            return {"ok": False, "handled": True, "is_admin": True}
        ok, html_msg = _action_delete_voucher(code_arg, force=True)
        kb = {
            "inline_keyboard": [[
                {"text": "🎟 DS Voucher", "callback_data": "m:vch"},
                {"text": "🏠 Menu Admin", "callback_data": "m:home"},
            ]]
        }
        tg_send_message(chat_id, html_msg if ok else f"❌ {html_msg}", reply_markup=kb)
        return {"ok": ok, "handled": True, "is_admin": True}

    if cmd in ("/giftcode", "/gc"):
        import models
        toks = arg.split() if arg else []
        if not toks:
            tg_send_message(
                chat_id,
                "🎁 <b>QUẢN LÝ LƯỢT DÙNG GIFTCODE</b>\n"
                "• Cộng lượt: <code>/giftcode DTH206 +10</code>\n"
                "• Trừ lượt: <code>/giftcode DTH206 -5</code>\n"
                "• Chốt hết lượt ngay: <code>/giftcode DTH206 0</code>\n"
                "• Xem trạng thái: <code>/giftcode DTH206</code>",
            )
            return {"ok": True, "handled": True, "is_admin": True}
        gc_code = models.normalize_giftcode_code(toks[0])
        if not gc_code:
            tg_send_message(chat_id, "❌ Mã GiftCode không hợp lệ.")
            return {"ok": False, "handled": True, "is_admin": True}
        if len(toks) == 1:
            db_gc = models.SessionLocal()
            try:
                gc_row = db_gc.query(models.GiftCodeCampaign).filter(models.GiftCodeCampaign.code == gc_code).first()
                if not gc_row:
                    tg_send_message(chat_id, f"❌ Không tìm thấy GiftCode <code>{_esc(gc_code)}</code>.")
                    return {"ok": False, "handled": True, "is_admin": True}
                d = gc_row.to_admin_dict()
                tg_send_message(
                    chat_id,
                    f"🎁 <b>GIFTCODE {_esc(d['code'])}</b> ({_esc(d['status_label'])})\n"
                    f"• Tiêu đề: {_esc(d['title'])}\n"
                    f"• Đã dùng: <b>{d['used_count']}/{d['max_uses']}</b> (Còn lại: <b>{d['remaining_uses']}</b> suất)\n"
                    f"• Số dịch vụ tặng: <b>{len(d['rewards'])}</b> ({_esc(d['reward_mode'])})",
                )
                return {"ok": True, "handled": True, "is_admin": True}
            finally:
                db_gc.close()
        raw_delta = toks[1].strip()
        if raw_delta == "0":
            ok_adj, adj_msg, _ = models.adjust_giftcode_max_uses(None, code=gc_code, close_remaining=True)
        else:
            try:
                delta_int = int(raw_delta)
            except ValueError:
                tg_send_message(chat_id, "❌ Số lượt cộng/trừ phải là số nguyên (VD: <code>+10</code> hoặc <code>-5</code>).")
                return {"ok": False, "handled": True, "is_admin": True}
            ok_adj, adj_msg, _ = models.adjust_giftcode_max_uses(None, code=gc_code, delta=delta_int)
        tg_send_message(chat_id, f"✅ {_esc(adj_msg)}" if ok_adj else f"❌ {_esc(adj_msg)}")
        return {"ok": ok_adj, "handled": True, "is_admin": True}

    if cmd in ("/bank", "/quet"):
        tg_send_chat_action(chat_id, "typing")
        banner = _action_bank_scan()
        resp_text, kb = _render_dash_screen()
        tg_send_message(chat_id, f"{banner}\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/check", "/checkweb", "/sync"):
        if arg:
            arg_code = arg.split()[0].strip().lstrip("#").upper()
            if is_cart_batch_code(arg_code):
                resp_text, kb = render_cart_batch_detail(arg_code)
                tg_send_message(chat_id, resp_text, reply_markup=kb)
                return {"ok": True, "handled": True, "is_admin": True}
            resp_text, kb = _action_find_orders(arg)
            tg_send_message(chat_id, resp_text, reply_markup=kb)
            return {"ok": True, "handled": True, "is_admin": True}
        banner = _action_sync_mxh()
        resp_text, kb = _render_dash_screen()
        tg_send_message(chat_id, f"{banner}\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/popup", "/thongbao"):
        import models
        if arg:
            models.save_popup_announcement(enabled=True, content=arg)
            resp_text, kb = _render_popup_screen()
            tg_send_message(chat_id, f"✅ Đã lưu & bật Popup trên website!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        else:
            resp_text, kb = _render_popup_screen()
            tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/popup_on", "/popup_bat", "/popupon", "/popupbat"):
        import models
        models.save_popup_announcement(enabled=True)
        resp_text, kb = _render_popup_screen()
        tg_send_message(chat_id, f"🟢 Đã bật Popup thông báo!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/popup_off", "/popup_tat", "/popupoff", "/popuptat"):
        import models
        models.save_popup_announcement(enabled=False)
        resp_text, kb = _render_popup_screen()
        tg_send_message(chat_id, f"🔴 Đã tắt Popup thông báo!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/popup_clear", "/popup_xoa", "/popupclear", "/popupxoa"):
        import models
        models.save_popup_announcement(action="clear")
        resp_text, kb = _render_popup_screen()
        tg_send_message(chat_id, f"🗑 Đã xóa sạch nội dung Popup & tắt hiển thị!\n━━━━━━━━━━━━━━━━━━\n{resp_text}", reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/popup_status", "/popupstatus", "/trangthaipopup"):
        resp_text, kb = _render_popup_screen()
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/system", "/hethong"):
        resp_text, kb = _render_system_screen(site_base_url)
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/tgorders", "/dontele", "/don_tele"):
        resp_text, kb = _render_tg_orders_screen(st_code="A", page=1)
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/shopadmin", "/khoso", "/shop"):
        if arg:
            sub_toks = arg.split()
            sub_cmd = sub_toks[0].lower()
            if sub_cmd == "rate" and len(sub_toks) >= 2:
                from services.tg_shop_wallet_service import set_exchange_rate_usdt
                try:
                    nr = set_exchange_rate_usdt(float(sub_toks[1].replace(",", "")))
                    tg_send_message(chat_id, f"✅ Đã đặt tỷ giá: <code>1 USDT = {_esc(_fmt_vnd(nr))}</code>")
                    return {"ok": True, "handled": True, "is_admin": True}
                except Exception as exc:
                    tg_send_message(chat_id, f"❌ Lỗi tỷ giá: {_esc(exc)}")
                    return {"ok": False, "handled": True, "is_admin": True}
            if sub_cmd == "wallet" and len(sub_toks) >= 3:
                from services.tg_shop_wallet_service import admin_adjust_wallet
                try:
                    delta = int(sub_toks[2].replace(",", "").replace(".", ""))
                except ValueError:
                    tg_send_message(chat_id, "❌ Sai cú pháp: <code>/shopadmin wallet &lt;chat_id&gt; +50000 [lý do]</code>")
                    return {"ok": False, "handled": True, "is_admin": True}
                reason = " ".join(sub_toks[3:]) if len(sub_toks) > 3 else "Admin /shopadmin"
                wres = admin_adjust_wallet(sub_toks[1], delta, reason=reason)
                if wres.get("ok"):
                    tg_send_message(chat_id, f"✅ Ví <code>{_esc(sub_toks[1])}</code>: số dư mới <b>{_esc(_fmt_vnd(wres['balance_after_vnd']))}</b>")
                    return {"ok": True, "handled": True, "is_admin": True}
                tg_send_message(chat_id, f"❌ {_esc(wres.get('error') or '')}")
                return {"ok": False, "handled": True, "is_admin": True}
            if sub_cmd in ("ban", "unban") and len(sub_toks) >= 2:
                import models
                from services.tg_shop_wallet_service import get_or_create_wallet_user
                db = models.SessionLocal()
                try:
                    u, _ = get_or_create_wallet_user(sub_toks[1], db=db)
                    u.is_banned = (sub_cmd == "ban")
                    db.commit()
                except Exception:
                    db.rollback()
                    raise
                finally:
                    db.close()
                resp_text, kb = _render_shopadmin_user_card(sub_toks[1])
                tg_send_message(chat_id, resp_text, reply_markup=kb)
                return {"ok": True, "handled": True, "is_admin": True}
            if sub_cmd == "partner" and len(sub_toks) >= 2:
                import models
                from services.tg_shop_wallet_service import get_or_create_wallet_user
                pct_val = None
                if len(sub_toks) >= 3:
                    try:
                        pct_val = max(0.0, min(90.0, float(sub_toks[2].replace("%", ""))))
                    except ValueError:
                        pct_val = None
                db = models.SessionLocal()
                try:
                    u, _ = get_or_create_wallet_user(sub_toks[1], db=db)
                    u.is_partner = True if pct_val is None or pct_val > 0 else False
                    if pct_val is not None:
                        u.partner_discount_pct = pct_val
                    db.commit()
                except Exception:
                    db.rollback()
                    raise
                finally:
                    db.close()
                resp_text, kb = _render_shopadmin_user_card(sub_toks[1])
                tg_send_message(chat_id, resp_text, reply_markup=kb)
                return {"ok": True, "handled": True, "is_admin": True}
        resp_text, kb = _render_shopadmin_home()
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": True, "handled": True, "is_admin": True}

    if cmd in ("/duyet", "/accept"):
        if not arg:
            tg_send_message(
                chat_id,
                "❓ Thiếu mã đơn hoặc mã giỏ hàng cần duyệt.\n• Cú pháp: <code>/duyet MÃ_ĐƠN_HOẶC_MÃ_GIỎ</code> (VD: <code>/duyet CART123456</code>)",
            )
            return {"ok": False, "handled": True, "is_admin": True}
        target_code = arg.split()[0].strip().lstrip("#").upper()
        if is_cart_batch_code(target_code):
            res_b = action_cart_batch_approve(target_code)
            ok_b = bool(res_b.get("ok"))
            if ok_b:
                tg_send_message(chat_id, str(res_b.get("html_text") or res_b.get("text") or ""), reply_markup=res_b.get("reply_markup"))
            else:
                resp_text, kb = render_cart_batch_detail(target_code, banner=f"⚠️ {_esc(res_b.get('text') or '')}")
                tg_send_message(chat_id, resp_text, reply_markup=kb)
            return {"ok": ok_b, "handled": True, "is_admin": True, "batch_code": target_code}
        ok, msg = _action_order_approve(target_code)
        resp_text, kb = _render_order_detail(target_code, banner=f"{'✅' if ok else '❌'} {_esc(msg)}")
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": ok, "handled": True, "is_admin": True}

    if cmd in ("/day", "/push"):
        if not arg:
            tg_send_message(chat_id, "❓ Thiếu mã đơn cần đẩy lại.\n• Cú pháp: <code>/day MÃ_ĐƠN</code> (VD: <code>/day CS22445</code>)")
            return {"ok": False, "handled": True, "is_admin": True}
        ok, msg = _action_order_retry(arg.upper())
        resp_text, kb = _render_order_detail(arg.upper(), banner=f"{'🚀' if ok else '❌'} {_esc(msg)}")
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": ok, "handled": True, "is_admin": True}

    if cmd in ("/sua", "/update", "/doima", "/doilink"):
        sub = arg.split(None, 1) if arg else []
        if len(sub) < 2:
            tg_send_message(chat_id, "❓ Sai cú pháp.\n• Cú pháp: <code>/sua MÃ_ĐƠN giá_trị_mới</code>")
            return {"ok": False, "handled": True, "is_admin": True}
        ok, msg = _action_order_edit_target(sub[0].upper(), sub[1])
        resp_text, kb = _render_order_detail(sub[0].upper(), banner=f"{'✏️' if ok else '❌'} {msg}")
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": ok, "handled": True, "is_admin": True}

    if cmd in ("/hoanthanh", "/done"):
        if not arg:
            tg_send_message(chat_id, "❓ Thiếu mã đơn cần hoàn thành.\n• Cú pháp: <code>/hoanthanh MÃ_ĐƠN</code>")
            return {"ok": False, "handled": True, "is_admin": True}
        ok, msg = _action_order_set_status(arg.upper(), "C")
        resp_text, kb = _render_order_detail(arg.upper(), banner=f"{'✔️' if ok else '❌'} {_esc(msg)}")
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": ok, "handled": True, "is_admin": True}

    if cmd in ("/huy", "/cancel"):
        if not arg:
            tg_send_message(chat_id, "❓ Thiếu mã đơn hoặc mã giỏ hàng cần hủy.\n• Cú pháp: <code>/huy MÃ_ĐƠN_HOẶC_MÃ_GIỎ</code>")
            return {"ok": False, "handled": True, "is_admin": True}
        target_code = arg.split()[0].strip().lstrip("#").upper()
        if is_cart_batch_code(target_code):
            res_c = action_cart_batch_cancel(target_code)
            ok_c = bool(res_c.get("ok"))
            if ok_c:
                tg_send_message(chat_id, str(res_c.get("html_text") or res_c.get("text") or ""), reply_markup=res_c.get("reply_markup"))
            else:
                resp_text, kb = render_cart_batch_detail(target_code, banner=f"⚠️ {_esc(res_c.get('text') or '')}")
                tg_send_message(chat_id, resp_text, reply_markup=kb)
            return {"ok": ok_c, "handled": True, "is_admin": True, "batch_code": target_code}
        ok, msg = _action_order_set_status(target_code, "X")
        resp_text, kb = _render_order_detail(target_code, banner=f"{'🚫' if ok else '❌'} {_esc(msg)}")
        tg_send_message(chat_id, resp_text, reply_markup=kb)
        return {"ok": ok, "handled": True, "is_admin": True}

    if cmd in ("/xoa", "/delete"):
        if not arg:
            tg_send_message(chat_id, "❓ Thiếu mã đơn cần xóa.\n• Cú pháp: <code>/xoa MÃ_ĐƠN</code>")
            return {"ok": False, "handled": True, "is_admin": True}
        from routes.admin import _execute_bulk_delete_orders
        res_body, sc = _execute_bulk_delete_orders([arg.upper()])
        ok = bool(res_body.get("ok")) and int(sc) < 400
        tg_send_message(chat_id, f"🗑 {_esc(res_body.get('msg') or '')}")
        return {"ok": ok, "handled": True, "is_admin": True}

    # Direct order/cart code sent by admin -> open detail card or hand back if unknown
    if not text.startswith("/"):
        from services.telegram_bot import extract_telegram_order_code
        extracted = extract_telegram_order_code(text)
        if extracted:
            if is_cart_batch_code(extracted):
                resp_text, kb = render_cart_batch_detail(extracted)
            else:
                resp_text, kb = _render_order_detail(extracted)
            tg_send_message(chat_id, resp_text, reply_markup=kb)
            return {"ok": True, "handled": True, "is_admin": True}

    resp_text, kb = _render_home_screen(active_cfg, site_base_url)
    tg_send_message(chat_id, f"❓ Lệnh: <code>{_esc(text)}</code>\n\n{resp_text}", reply_markup=kb)
    return {"ok": True, "handled": True, "is_admin": True}
