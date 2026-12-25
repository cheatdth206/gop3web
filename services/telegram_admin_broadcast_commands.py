# -*- coding: utf-8 -*-
"""
Admin Telegram Control Panel Commands for Customer Broadcast Hub (Đợt C — Track 2).

Security & Serverless Guarantees:
- Strict constant-time ADMIN_TELEGRAM_CHAT_ID verification via
  `telegram_broadcast_service.is_authorized_admin_chat` (fail-closed, zero hardcoded tokens/IDs).
  Unauthorized `/broadcast` commands or `bc:*` callbacks are rejected immediately with
  `{"ok": False, "denied": True}` and NEVER create/mutate/dispatch any campaign or state.
- Compose/CTA wizard state is persisted in SQL table `app_config` (`models.AppConfig`) with a
  30-minute TTL so Vercel Serverless cold starts & multi-container hops never lose admin draft state.
- Mandatory 2-step confirmation flow: every template or custom composition creates a `READY`
  campaign and renders a Preview card with audience count + 3 action buttons:
    * `🧪 Gửi Thử Cho Tôi` (`bc:test:<id>`)
    * `✅ Xác Nhận Gửi Toàn Bộ` (`bc:send:<id>`)
    * `❌ Hủy` (`bc:cancel:<id>`)
- Batch dispatch (`batch_size=25`) with live progress + `▶️ Gửi Tiếp Phần Còn Lại` (`bc:resume:<id>`)
  and final summary report (`Tổng mục tiêu / Đã gửi thành công / Khách đã chặn Bot / Lỗi`).
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import re
import threading
import time
import urllib.parse

import requests

import models
from services.http_pool import pooled_post
from services import telegram_broadcast_service as bc_svc
from services.telegram_bot import (
    _strip_html_plain,
    sanitize_inline_keyboard_markup,
    sanitize_telegram_html,
    truncate_telegram_html,
)

logger = logging.getLogger(__name__)
_BC_CB_TLS = threading.local()

BROADCAST_CALLBACK_PREFIX = "bc:"
BROADCAST_STATE_KEY_PREFIX = "tg_bc_state:"
BROADCAST_STATE_TTL_SEC = 1800  # 30 minutes
BROADCAST_FORCE_REPLY_PREFIX = "BC_"
DEFAULT_BATCH_SIZE = 25

_BROADCAST_COMMANDS = frozenset({"/broadcast", "/bc", "/thongbaokhach", "/guithongbao"})
_CANCEL_COMMANDS = frozenset({"/cancel", "/huy", "/stop"})
_CTA_PREFIX_RE = re.compile(r"^(?:cta|button|nut|nút)\s*:\s*", re.IGNORECASE)
_TITLE_PREFIX_RE = re.compile(r"^(?:title|tieu\s*de|tiêu\s*đề)\s*:\s*", re.IGNORECASE)
_PHOTO_PREFIX_RE = re.compile(r"^(?:photo|image|anh|ảnh|banner)\s*:\s*", re.IGNORECASE)
_HTTP_URL_RE = re.compile(r"^https?://[^\s<>\"'`]+$", re.IGNORECASE)
_FORCE_REPLY_ACTION_RE = re.compile(r"\[#ACTION:([^\]]+)\]")


def _esc(val) -> str:
    return html.escape(str(val if val is not None else ""))


def _fmt_int(val) -> str:
    try:
        return f"{int(val or 0):,}".replace(",", ".")
    except Exception:
        return "0"


def _scrub_secret(text: str, token: str = "") -> str:
    return bc_svc._scrub_token(str(text or ""), token)


def _new_db_session():
    factory = getattr(models.SessionLocal, "session_factory", None)
    if callable(factory):
        return factory()
    return models.SessionLocal()


def _state_key(chat_id) -> str:
    cid = str(chat_id or "").strip()
    raw = f"{BROADCAST_STATE_KEY_PREFIX}{cid}"
    if len(raw) <= 64:
        return raw
    digest = hashlib.sha256(cid.encode("utf-8")).hexdigest()[:48]
    return f"{BROADCAST_STATE_KEY_PREFIX}{digest}"


# ==============================================================================
# ADMIN AUTHORIZATION (STRICT FAIL-CLOSED)
# ==============================================================================

def is_broadcast_admin(chat_id=None, sender_id=None, cfg: dict | None = None) -> bool:
    """
    Verify that the caller is an authorized Broadcast Admin using constant-time comparison.
    If both sender_id (from.id) and chat_id (chat.id) are present, BOTH must be authorized
    so an attacker cannot trigger broadcast actions from a shared group or spoofed context.
    """
    cid = str(chat_id or "").strip()
    sid = str(sender_id or "").strip()
    if not cid and not sid:
        return False
    if sid and not bc_svc.is_authorized_admin_chat(sid, cfg=cfg):
        return False
    if cid and not bc_svc.is_authorized_admin_chat(cid, cfg=cfg):
        return False
    return True


def _extract_message_actors(message: dict) -> tuple[str, str]:
    if not isinstance(message, dict):
        return "", ""
    chat_id = str((message.get("chat") or {}).get("id") or "").strip()
    sender_id = str((message.get("from") or {}).get("id") or "").strip()
    return chat_id, sender_id


def _extract_callback_actors(cb: dict) -> tuple[str, str, int | None, str]:
    if not isinstance(cb, dict):
        return "", "", None, ""
    cb_id = str(cb.get("id") or "").strip()
    sender_id = str((cb.get("from") or {}).get("id") or "").strip()
    msg_obj = cb.get("message") if isinstance(cb.get("message"), dict) else {}
    chat_id = str((msg_obj.get("chat") or {}).get("id") or "").strip()
    msg_id_raw = msg_obj.get("message_id")
    try:
        message_id = int(msg_id_raw) if msg_id_raw is not None else None
    except (TypeError, ValueError):
        message_id = None
    return chat_id, sender_id, message_id, cb_id


# ==============================================================================
# SERVERLESS PERSISTENT DRAFT STATE (`app_config` TABLE)
# ==============================================================================

def get_admin_broadcast_state(chat_id, db=None) -> dict | None:
    """Load non-expired admin broadcast composer state from `models.AppConfig`."""
    cid = str(chat_id or "").strip()
    if not cid:
        return None
    key = _state_key(cid)
    own_db = db is None
    sess = _new_db_session() if own_db else db
    try:
        row = sess.get(models.AppConfig, key)
        if row is None or not row.value:
            return None
        try:
            data = json.loads(row.value)
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        updated_ts = float(data.get("updated_ts") or 0.0)
        if updated_ts > 0 and (time.time() - updated_ts) > BROADCAST_STATE_TTL_SEC:
            try:
                sess.delete(row)
                sess.commit()
            except Exception:
                sess.rollback()
            return None
        return data
    except Exception as exc:
        try:
            sess.rollback()
        except Exception:
            pass
        logger.warning("[tg_bc_state get] err=%s", exc)
        return None
    finally:
        if own_db:
            sess.close()


def set_admin_broadcast_state(chat_id, state_data: dict, db=None) -> dict:
    """Persist admin broadcast composer state into `models.AppConfig`."""
    cid = str(chat_id or "").strip()
    if not cid:
        raise ValueError("Thiếu chat_id để lưu trạng thái soạn Broadcast.")
    payload = dict(state_data or {})
    payload["updated_ts"] = time.time()
    key = _state_key(cid)
    encoded = json.dumps(payload, ensure_ascii=False)

    own_db = db is None
    sess = _new_db_session() if own_db else db
    try:
        row = sess.get(models.AppConfig, key)
        now_dt = models.now_gmt7()
        if row is None:
            sess.add(models.AppConfig(key=key, value=encoded, updated_at=now_dt))
        else:
            row.value = encoded
            row.updated_at = now_dt
        sess.commit()
        return payload
    except Exception:
        sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()


def clear_admin_broadcast_state(chat_id, db=None) -> None:
    """Clear persisted admin broadcast composer state."""
    cid = str(chat_id or "").strip()
    if not cid:
        return
    key = _state_key(cid)
    own_db = db is None
    sess = _new_db_session() if own_db else db
    try:
        row = sess.get(models.AppConfig, key)
        if row is not None:
            sess.delete(row)
            sess.commit()
    except Exception:
        sess.rollback()
    finally:
        if own_db:
            sess.close()


# ==============================================================================
# TELEGRAM ADMIN BOT API TRANSPORT (MOCKABLE & TOKEN-SAFE)
# ==============================================================================

def _tg_admin_api_call(
    method: str,
    payload: dict | None = None,
    cfg: dict | None = None,
    http_post=None,
    timeout: int = 8,
) -> dict:
    token = bc_svc.resolve_admin_test_bot_token(cfg)
    if not token:
        return {"ok": False, "description": "Chưa cấu hình TELEGRAM_BOT_TOKEN."}
    url = f"https://api.telegram.org/bot{token}/{method.lstrip('/')}"
    try:
        if callable(http_post):
            resp = http_post(url, json=(payload or {}), timeout=timeout)
        else:
            resp = pooled_post(url, json=(payload or {}), requests_mod=requests, timeout=timeout)
        try:
            data = resp.json() if hasattr(resp, "json") else {}
        except Exception:
            data = {"ok": False, "description": (getattr(resp, "text", "") or "")[:200]}
        if not isinstance(data, dict):
            data = {"ok": False, "description": str(data)}
        if not data.get("ok"):
            desc = _scrub_secret(data.get("description") or f"HTTP {getattr(resp, 'status_code', 0)}", token)
            data["description"] = desc
            logger.warning("[tg_bc_api %s] err=%s", method, desc)
        return data
    except Exception as exc:
        err = _scrub_secret(str(exc), token)
        logger.warning("[tg_bc_api %s] exception=%s", method, err)
        return {"ok": False, "description": err}


def _send_admin_message(
    chat_id,
    text: str,
    reply_markup: dict | None = None,
    cfg: dict | None = None,
    http_post=None,
    disable_web_page_preview: bool = True,
) -> dict:
    payload: dict = {
        "chat_id": str(chat_id),
        "text": truncate_telegram_html(str(text or ""), max_len=4096),
        "parse_mode": "HTML",
        "disable_web_page_preview": bool(disable_web_page_preview),
    }
    if reply_markup is not None:
        payload["reply_markup"] = sanitize_inline_keyboard_markup(reply_markup)
    return _tg_admin_api_call("sendMessage", payload=payload, cfg=cfg, http_post=http_post, timeout=8)


def _send_admin_photo(
    chat_id,
    photo: str,
    caption: str = "",
    reply_markup: dict | None = None,
    cfg: dict | None = None,
    http_post=None,
) -> dict:
    payload: dict = {
        "chat_id": str(chat_id),
        "photo": str(photo),
        "parse_mode": "HTML",
    }
    if caption:
        payload["caption"] = truncate_telegram_html(str(caption), max_len=1024)
    if reply_markup is not None:
        payload["reply_markup"] = sanitize_inline_keyboard_markup(reply_markup)
    return _tg_admin_api_call("sendPhoto", payload=payload, cfg=cfg, http_post=http_post, timeout=8)


def _edit_or_send_admin_message(
    chat_id,
    message_id: int | None,
    text: str,
    reply_markup: dict | None = None,
    cfg: dict | None = None,
    http_post=None,
) -> dict:
    if not message_id:
        return _send_admin_message(chat_id, text, reply_markup=reply_markup, cfg=cfg, http_post=http_post)
    payload: dict = {
        "chat_id": str(chat_id),
        "message_id": int(message_id),
        "text": truncate_telegram_html(str(text or ""), max_len=4096),
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup is not None:
        payload["reply_markup"] = sanitize_inline_keyboard_markup(reply_markup)
    res = _tg_admin_api_call("editMessageText", payload=payload, cfg=cfg, http_post=http_post, timeout=8)
    if res.get("ok"):
        return res
    desc = str(res.get("description") or "").lower()
    if "message is not modified" in desc:
        return {"ok": True, "not_modified": True}
    return _send_admin_message(chat_id, text, reply_markup=reply_markup, cfg=cfg, http_post=http_post)


def _answer_admin_callback(
    cb_id: str,
    text: str = "",
    show_alert: bool = False,
    cfg: dict | None = None,
    http_post=None,
) -> dict:
    if not cb_id:
        return {"ok": False}
    _BC_CB_TLS.answered = True
    from services.telegram_admin_bot import _TG_ADMIN_CB_TLS, tg_answer_callback
    if _TG_ADMIN_CB_TLS.answered_id == str(cb_id):  # Answered on arrival: an alert goes on the card.
        return tg_answer_callback(cb_id, text, show_alert=show_alert)
    return _tg_admin_api_call(
        "answerCallbackQuery",
        payload={
            "callback_query_id": str(cb_id),
            "text": _strip_html_plain(str(text or ""))[:200],
            "show_alert": bool(show_alert),
        },
        cfg=cfg,
        http_post=http_post,
        timeout=5,
    )


# ==============================================================================
# CONTENT & INLINE CTA PARSER
# ==============================================================================

def _parse_single_cta_line(line: str) -> tuple[str, str] | None:
    """Parse `<Nhãn nút> | https://...` (with optional `CTA:` prefix). Returns (label, url) or None."""
    cleaned = _CTA_PREFIX_RE.sub("", str(line or "").strip()).strip()
    if "|" not in cleaned:
        return None
    left, right = cleaned.rsplit("|", 1)
    label = left.strip()[:80]
    url = right.strip()
    if not label or not url:
        return None
    if not _HTTP_URL_RE.match(url):
        return None
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return label, url


def parse_broadcast_content_and_cta(raw_text: str) -> dict:
    """
    Parse Admin's composed broadcast message (HTML text or photo caption).
    Supports optional directives:
      - First line `TITLE: <tiêu đề>`
      - Line `PHOTO: https://...`
      - Last line (or `CTA:` line) `<Nhãn nút> | https://...`
    """
    text = str(raw_text or "").strip()
    if not text:
        return {"title": "", "message_html": "", "photo_url": "", "cta_label": "", "cta_url": ""}

    lines = text.splitlines()
    title = ""
    photo_url = ""
    cta_label = ""
    cta_url = ""
    kept_lines: list[str] = []

    for idx, ln in enumerate(lines):
        stripped = ln.strip()
        if idx == 0 and _TITLE_PREFIX_RE.match(stripped):
            title = _TITLE_PREFIX_RE.sub("", stripped).strip()[:160]
            continue
        if not photo_url and _PHOTO_PREFIX_RE.match(stripped):
            cand_photo = _PHOTO_PREFIX_RE.sub("", stripped).strip()
            if _HTTP_URL_RE.match(cand_photo):
                photo_url = cand_photo
                continue
        if _CTA_PREFIX_RE.match(stripped):
            parsed_cta = _parse_single_cta_line(stripped)
            if parsed_cta:
                cta_label, cta_url = parsed_cta
                continue
        kept_lines.append(ln)

    # Also support bare `<Nhãn nút> | https://...` on the last non-empty line
    if not cta_url:
        while kept_lines and not kept_lines[-1].strip():
            kept_lines.pop()
        if kept_lines:
            parsed_last = _parse_single_cta_line(kept_lines[-1])
            if parsed_last:
                cta_label, cta_url = parsed_last
                kept_lines.pop()

    message_html = sanitize_telegram_html("\n".join(kept_lines).strip()).strip()
    if not title and message_html:
        first_line = next((re.sub(r"<[^>]+>", "", l).strip() for l in message_html.splitlines() if l.strip()), "")
        title = (first_line[:80] + ("..." if len(first_line) > 80 else "")) if first_line else "Chiến dịch Broadcast Telegram"

    return {
        "title": title,
        "message_html": message_html,
        "photo_url": photo_url,
        "cta_label": cta_label,
        "cta_url": cta_url,
    }


def _extract_photo_file_id(message: dict) -> str:
    """Extract highest-resolution photo `file_id` from an incoming Telegram message."""
    photos = message.get("photo")
    if isinstance(photos, list) and photos:
        for item in reversed(photos):
            if isinstance(item, dict) and str(item.get("file_id") or "").strip():
                return str(item["file_id"]).strip()
    return ""


def _get_template(tpl_key: str) -> dict | None:
    key = str(tpl_key or "").strip().lower()
    templates = getattr(bc_svc, "BROADCAST_TEMPLATES", {}) or {}
    if isinstance(templates, dict):
        tpl = templates.get(key)
        return dict(tpl) if isinstance(tpl, dict) else None
    if isinstance(templates, list):
        for item in templates:
            if isinstance(item, dict) and str(item.get("key") or item.get("id") or "").lower() == key:
                return dict(item)
    return None


# ==============================================================================
# UI RENDERERS (MENU, PREVIEW, PROGRESS, FINAL REPORT, LIST)
# ==============================================================================

def _render_broadcast_menu(db=None) -> tuple[str, dict]:
    stats = bc_svc.get_broadcast_audience_stats(db=db)
    total = _fmt_int(stats.get("total_subscribers", 0))
    active = _fmt_int(stats.get("active_reachable", 0))
    muted = _fmt_int(stats.get("muted_count", 0))
    blocked = _fmt_int(stats.get("blocked_count", 0))
    with_zalo = _fmt_int(stats.get("with_zalo_count", 0))

    text = (
        "📢 <b>TRUNG TÂM BROADCAST TELEGRAM KHÁCH HÀNG</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 Tổng khách đã liên kết: <b>{total}</b>\n"
        f"✅ Đang nhận tin (Khả dụng): <b>{active}</b>\n"
        f"🔇 Đã tắt nhận KM (/mute): <b>{muted}</b>\n"
        f"🚫 Đã chặn Bot: <b>{blocked}</b>\n"
        f"📱 Có số Zalo liên kết: <b>{with_zalo}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Chọn <b>1 trong 3 mẫu có sẵn</b> bên dưới hoặc bấm <b>Soạn Tùy Chỉnh</b>.\n"
        "<i>Mọi chiến dịch đều đi qua bước Xem Trước &amp; Xác Nhận an toàn 2 bước trước khi phát.</i>"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": "🎁 Mẫu GiftCode", "callback_data": "bc:tpl:giftcode"},
                {"text": "⚡ Mẫu Flash Sale", "callback_data": "bc:tpl:flash_sale"},
            ],
            [
                {"text": "📣 Mẫu Thông Báo Hệ Thống", "callback_data": "bc:tpl:announcement"},
            ],
            [
                {"text": "✍️ Soạn Tin Tùy Chỉnh (Chữ / Ảnh + CTA)", "callback_data": "bc:compose"},
            ],
            [
                {"text": "📋 Chiến Dịch Gần Đây", "callback_data": "bc:list"},
                {"text": "🔄 Làm Mới", "callback_data": "bc:menu"},
            ],
        ]
    }
    return text, kb


def _build_preview_keyboard(campaign_id: int) -> dict:
    cid = int(campaign_id)
    return {
        "inline_keyboard": [
            [
                {"text": "🧪 Gửi Thử Cho Tôi", "callback_data": f"bc:test:{cid}"},
            ],
            [
                {"text": "✅ Xác Nhận Gửi Toàn Bộ", "callback_data": f"bc:send:{cid}"},
                {"text": "❌ Hủy", "callback_data": f"bc:cancel:{cid}"},
            ],
            [
                {"text": "🔗 Gắn / Sửa Nút CTA", "callback_data": f"bc:cta:{cid}"},
                {"text": "🔙 Menu Broadcast", "callback_data": "bc:menu"},
            ],
        ]
    }


def _render_campaign_preview_text(camp: dict, active_reachable: int | None = None) -> str:
    cid = int(camp.get("id") or 0)
    title = _esc(camp.get("title") or f"Chiến dịch #{cid}")
    msg_html = sanitize_telegram_html(str(camp.get("message_html") or ""))
    photo_url = str(camp.get("photo_url") or "").strip()
    cta_label = str(camp.get("cta_label") or "").strip()
    cta_url = str(camp.get("cta_url") or "").strip()
    targets = int(camp.get("total_targets") or 0)
    if active_reachable is not None and targets == 0:
        targets = int(active_reachable)

    lines = [
        f"👁️ <b>XEM TRƯỚC CHIẾN DỊCH #{cid}</b>",
        f"📌 Tiêu đề: <b>{title}</b>",
        f"👥 Số khách dự kiến nhận: <b>{_fmt_int(targets)}</b> khách đang bật nhận tin",
    ]
    if photo_url:
        photo_kind = "Ảnh banner (URL)" if photo_url.startswith(("http://", "https://")) else "Ảnh banner (Telegram file_id)"
        lines.append(f"🖼️ Đính kèm: <code>{_esc(photo_kind)}</code>")
    if cta_url:
        lines.append(f"🔗 Nút CTA: <b>{_esc(cta_label or 'Xem chi tiết')}</b> → <code>{_esc(cta_url)}</code>")
    else:
        lines.append("🔗 Nút CTA: <i>Chưa gắn (chỉ kèm nút Tắt nhận tin KM)</i>")

    lines.extend([
        "━━━━━━━━━━━━━━━━━━━━",
        msg_html,
        "━━━━━━━━━━━━━━━━━━━━",
        "⚠️ <i>Vui lòng bấm <b>Gửi Thử Cho Tôi</b> để kiểm tra giao diện thật trước khi <b>Xác Nhận Gửi Toàn Bộ</b>.</i>",
    ])
    return "\n".join(lines)


def _deliver_campaign_preview(
    chat_id,
    camp: dict,
    db=None,
    cfg: dict | None = None,
    http_post=None,
    message_id: int | None = None,
) -> dict:
    stats = bc_svc.get_broadcast_audience_stats(db=db)
    preview_text = _render_campaign_preview_text(camp, active_reachable=stats.get("active_reachable"))
    kb = _build_preview_keyboard(int(camp["id"]))
    photo_url = str(camp.get("photo_url") or "").strip()

    if photo_url and len(truncate_telegram_html(preview_text, max_len=4096)) <= 1000:
        photo_res = _send_admin_photo(
            chat_id,
            photo=photo_url,
            caption=preview_text,
            reply_markup=kb,
            cfg=cfg,
            http_post=http_post,
        )
        if photo_res.get("ok"):
            return photo_res
        # Fallback to text message if sendPhoto fails
        return _send_admin_message(chat_id, preview_text, reply_markup=kb, cfg=cfg, http_post=http_post)

    if message_id:
        return _edit_or_send_admin_message(chat_id, message_id, preview_text, reply_markup=kb, cfg=cfg, http_post=http_post)
    return _send_admin_message(chat_id, preview_text, reply_markup=kb, cfg=cfg, http_post=http_post)


def _render_batch_result_message(batch_res: dict) -> tuple[str, dict]:
    camp = batch_res.get("campaign") if isinstance(batch_res.get("campaign"), dict) else {}
    cid = int(camp.get("id") or 0)
    title = _esc(camp.get("title") or f"Chiến dịch #{cid}")
    total_targets = int(camp.get("total_targets") or 0)
    sent_count = int(camp.get("sent_count") or 0)
    blocked_count = int(camp.get("blocked_count") or 0)
    failed_count = int(camp.get("failed_count") or 0)
    remaining = int(batch_res.get("remaining_count") or 0)
    has_more = bool(batch_res.get("has_more"))
    rate_limited = bool(batch_res.get("rate_limited"))
    retry_after = int(batch_res.get("retry_after") or 0)
    batch_sent = int(batch_res.get("batch_sent") or 0)
    batch_blocked = int(batch_res.get("batch_blocked") or 0)
    batch_failed = int(batch_res.get("batch_failed") or 0)

    processed = sent_count + blocked_count + failed_count

    if has_more or remaining > 0:
        header = (
            f"⏸️ <b>TẠM DỪNG DO GIỚI HẠN TELEGRAM (429) — #{cid}</b>"
            if rate_limited
            else f"⏳ <b>TIẾN ĐỘ PHÁT CHIẾN DỊCH #{cid}</b>"
        )
        lines = [
            header,
            f"📌 Tiêu đề: <b>{title}</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"• Lô vừa chạy: <b>+{_fmt_int(batch_sent)}</b> thành công | <b>+{_fmt_int(batch_blocked)}</b> chặn | <b>+{_fmt_int(batch_failed)}</b> lỗi",
            f"• Tiến độ tổng: <b>{_fmt_int(processed)}/{_fmt_int(total_targets)}</b>",
            f"• Đã gửi thành công: <b>{_fmt_int(sent_count)}</b>",
            f"• Khách đã chặn Bot: <b>{_fmt_int(blocked_count)}</b>",
            f"• Lỗi gửi: <b>{_fmt_int(failed_count)}</b>",
            f"• Còn lại chưa gửi: <b>{_fmt_int(remaining)}</b> khách",
        ]
        if rate_limited and retry_after > 0:
            lines.append(f"⚠️ Telegram yêu cầu chờ khoảng <b>{retry_after} giây</b> rồi bấm tiếp tục.")
        lines.append("━━━━━━━━━━━━━━━━━━━━")
        lines.append("Bấm nút bên dưới để gửi tiếp lô 25 khách tiếp theo (tự động chống gửi trùng 100%).")

        kb = {
            "inline_keyboard": [
                [{"text": f"▶️ Gửi Tiếp Phần Còn Lại ({_fmt_int(remaining)})", "callback_data": f"bc:resume:{cid}"}],
                [
                    {"text": "❌ Dừng & Hủy Phần Còn Lại", "callback_data": f"bc:cancel:{cid}"},
                    {"text": "📢 Menu Broadcast", "callback_data": "bc:menu"},
                ],
            ]
        }
        return "\n".join(lines), kb

    # Completed final summary report
    lines = [
        f"✅ <b>HOÀN TẤT CHIẾN DỊCH BROADCAST #{cid}</b>",
        f"📌 Tiêu đề: <b>{title}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"• Tổng mục tiêu: <b>{_fmt_int(total_targets)}</b>",
        f"• Đã gửi thành công: <b>{_fmt_int(sent_count)}</b>",
        f"• Khách đã chặn Bot: <b>{_fmt_int(blocked_count)}</b>",
        f"• Lỗi: <b>{_fmt_int(failed_count)}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        "<i>Hệ thống đã tự động đánh dấu chặn Bot cho các tài khoản trả mã 403 để tránh lặp lỗi ở các chiến dịch sau.</i>",
    ]
    kb = {
        "inline_keyboard": [
            [
                {"text": "📢 Menu Broadcast", "callback_data": "bc:menu"},
                {"text": "📋 Lịch Sử Chiến Dịch", "callback_data": "bc:list"},
            ]
        ]
    }
    return "\n".join(lines), kb


def _render_campaigns_list(db=None) -> tuple[str, dict]:
    campaigns = bc_svc.list_campaigns(limit=8, db=db)
    status_badges = {
        "READY": "🟡 Chờ xác nhận",
        "DRAFT": "📝 Nháp",
        "SENDING": "🚀 Đang gửi",
        "PARTIAL": "⏳ Đang gửi dở",
        "PAUSED": "⏸️ Tạm dừng (429)",
        "COMPLETED": "✅ Hoàn tất",
        "CANCELLED": "❌ Đã hủy",
    }
    if not campaigns:
        text = (
            "📋 <b>LỊCH SỬ CHIẾN DỊCH BROADCAST</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<i>Chưa có chiến dịch nào được tạo.</i>"
        )
        return text, {"inline_keyboard": [[{"text": "🔙 Menu Broadcast", "callback_data": "bc:menu"}]]}

    lines = ["📋 <b>LỊCH SỬ CHIẾN DỊCH BROADCAST (8 gần nhất)</b>", "━━━━━━━━━━━━━━━━━━━━"]
    action_rows: list[list[dict]] = []
    for c in campaigns:
        cid = int(c.get("id") or 0)
        st = str(c.get("status") or "DRAFT").upper()
        badge = status_badges.get(st, st)
        title = _esc(str(c.get("title") or "")[:45])
        sent = _fmt_int(c.get("sent_count", 0))
        total = _fmt_int(c.get("total_targets", 0))
        blocked = _fmt_int(c.get("blocked_count", 0))
        failed = _fmt_int(c.get("failed_count", 0))
        lines.append(
            f"<b>#{cid}</b> • {badge}\n"
            f"  └ {title}\n"
            f"  └ Gửi: <b>{sent}/{total}</b> | Chặn: <b>{blocked}</b> | Lỗi: <b>{failed}</b>"
        )
        if st in ("PARTIAL", "PAUSED") and len(action_rows) < 3:
            action_rows.append([{"text": f"▶️ Gửi Tiếp #{cid}", "callback_data": f"bc:resume:{cid}"}])
        elif st in ("READY", "DRAFT") and len(action_rows) < 3:
            action_rows.append([{"text": f"👁️ Xem Trước #{cid}", "callback_data": f"bc:preview:{cid}"}])

    action_rows.append([
        {"text": "🔄 Làm Mới", "callback_data": "bc:list"},
        {"text": "🔙 Menu Broadcast", "callback_data": "bc:menu"},
    ])
    return "\n".join(lines), {"inline_keyboard": action_rows}


# ==============================================================================
# ROUTING GUARD: `is_broadcast_command_or_state`
# ==============================================================================

def _parse_slash_command(text: str) -> tuple[str, str]:
    raw = str(text or "").strip()
    if not raw.startswith("/"):
        return "", ""
    parts = raw.split(None, 1)
    cmd = parts[0].lower().split("@", 1)[0]
    arg = parts[1].strip() if len(parts) > 1 else ""
    return cmd, arg


def is_broadcast_command_or_state(
    chat_id,
    text: str = "",
    reply_to_text: str = "",
    db=None,
) -> bool:
    """
    Return True if an incoming Telegram message should be routed to the Admin Broadcast handler:
      1. Explicit `/broadcast`, `/bc`, `/thongbaokhach`, `/guithongbao` command (even for non-admins
         so `handle_admin_broadcast_message` returns `denied: True` instead of leaking to another handler).
      2. Reply to a broadcast ForceReply prompt (`[#ACTION:BC_...]`).
      3. `chat_id` has an active persistent compose/CTA state in `app_config` (unless user sent
         a different slash command like `/orders` or `/stats`).
    """
    raw_text = str(text or "").strip()
    cmd, _arg = _parse_slash_command(raw_text)
    if cmd in _BROADCAST_COMMANDS:
        return True

    reply_raw = str(reply_to_text or "")
    m = _FORCE_REPLY_ACTION_RE.search(reply_raw)
    if m and m.group(1).strip().upper().startswith(BROADCAST_FORCE_REPLY_PREFIX):
        return True

    state = get_admin_broadcast_state(chat_id, db=db)
    if not state:
        return False

    step = str(state.get("step") or "").upper()
    if step not in ("AWAITING_CONTENT", "AWAITING_CTA"):
        return False

    if cmd:
        return cmd in _CANCEL_COMMANDS
    return True


# ==============================================================================
# MESSAGE HANDLER: `handle_admin_broadcast_message`
# ==============================================================================

def _update_campaign_cta(campaign_id: int, cta_label: str, cta_url: str, db=None) -> tuple[bool, str, dict | None]:
    own_db = db is None
    sess = _new_db_session() if own_db else db
    try:
        camp = sess.query(models.TelegramBroadcastCampaign).filter_by(id=int(campaign_id)).first()
        if camp is None:
            return False, "Không tìm thấy chiến dịch.", None
        if str(camp.status or "").upper() in ("COMPLETED", "CANCELLED"):
            return False, "Chiến dịch đã kết thúc hoặc bị hủy, không thể sửa nút CTA.", camp.to_dict()

        clean_url = ""
        clean_label = ""
        if str(cta_url or "").strip():
            clean_url = bc_svc._sanitize_http_url(cta_url, field_label="Link nút CTA")
            clean_label = str(cta_label or "").strip()[:80] or "Xem chi tiết"

        camp.cta_label = clean_label
        camp.cta_url = clean_url
        sess.commit()
        sess.refresh(camp)
        return True, "", camp.to_dict()
    except ValueError as exc:
        sess.rollback()
        return False, str(exc), None
    except Exception as exc:
        sess.rollback()
        logger.warning("[tg_bc update_cta] err=%s", exc)
        return False, "Không thể cập nhật nút CTA lúc này.", None
    finally:
        if own_db:
            sess.close()


def handle_admin_broadcast_message(
    message: dict,
    cfg: dict | None = None,
    db=None,
    http_post=None,
    site_base_url: str = "",
    base_url: str = "",
) -> dict:
    """Handle `/broadcast` commands and persistent multi-step compose/CTA messages from Admin Telegram chat."""
    if not isinstance(message, dict):
        return {"ok": False, "handled": False, "denied": False, "error": "Invalid message payload"}

    chat_id, sender_id = _extract_message_actors(message)
    if not is_broadcast_admin(chat_id=chat_id, sender_id=sender_id, cfg=cfg):
        return {
            "ok": False,
            "handled": True,
            "denied": True,
            "forbidden": True,
            "is_admin": False,
            "error": "unauthorized_admin_chat",
            "text": "Từ chối truy cập: chat_id không thuộc ADMIN_TELEGRAM_CHAT_ID.",
        }

    actor_id = sender_id or chat_id
    raw_text = str(message.get("text") or "").strip()
    caption_text = str(message.get("caption") or "").strip()
    photo_file_id = _extract_photo_file_id(message)
    cmd, arg = _parse_slash_command(raw_text)

    # 1. `/broadcast` (or `/bc`, `/thongbaokhach`, `/guithongbao`)
    if cmd in _BROADCAST_COMMANDS:
        if not arg:
            clear_admin_broadcast_state(chat_id, db=db)
            menu_text, menu_kb = _render_broadcast_menu(db=db)
            _send_admin_message(chat_id, menu_text, reply_markup=menu_kb, cfg=cfg, http_post=http_post)
            return {
                "ok": True,
                "handled": True,
                "denied": False,
                "action": "menu",
            }

        arg_low = arg.strip().lower()
        if arg_low in ("compose", "soan", "new", "tao"):
            set_admin_broadcast_state(chat_id, {"step": "AWAITING_CONTENT", "template_key": "custom"}, db=db)
            prompt_text = (
                "✍️ <b>SOẠN TIN NHẮN BROADCAST TÙY CHỈNH</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "Gửi trực tiếp nội dung vào khung chat này:\n"
                "• <b>Tin chữ HTML</b> (hỗ trợ <code>&lt;b&gt;</code>, <code>&lt;i&gt;</code>, <code>&lt;code&gt;</code>, <code>&lt;a href=\"...\"&gt;</code>)\n"
                "• Hoặc <b>gửi 1 Ảnh Banner kèm Chú Thích (Caption)</b>\n"
                "• Muốn gắn nút bấm CTA: thêm dòng cuối cùng theo mẫu:\n"
                "  <code>Nhận Ưu Đãi Ngay | https://dth206.vercel.app/</code>\n"
                "• Gửi <code>/cancel</code> hoặc bấm nút bên dưới để hủy."
            )
            kb = {"inline_keyboard": [[{"text": "❌ Hủy Soạn", "callback_data": "bc:abort"}]]}
            _send_admin_message(chat_id, prompt_text, reply_markup=kb, cfg=cfg, http_post=http_post)
            return {"ok": True, "handled": True, "denied": False, "action": "compose_prompt"}

        if arg_low in ("list", "history", "lichsu"):
            clear_admin_broadcast_state(chat_id, db=db)
            list_text, list_kb = _render_campaigns_list(db=db)
            _send_admin_message(chat_id, list_text, reply_markup=list_kb, cfg=cfg, http_post=http_post)
            return {"ok": True, "handled": True, "denied": False, "action": "list"}

        # Quick inline compose: `/broadcast <HTML content + optional CTA line>` -> STILL goes through 2-step Preview!
        parsed = parse_broadcast_content_and_cta(arg)
        try:
            camp = bc_svc.create_campaign(
                title=parsed["title"],
                message_html=parsed["message_html"],
                photo_url=parsed["photo_url"],
                cta_label=parsed["cta_label"],
                cta_url=parsed["cta_url"],
                target_segment="all_active",
                created_by=f"tg_admin:{actor_id}",
                db=db,
            )
        except ValueError as exc:
            _send_admin_message(chat_id, f"❌ <b>Nội dung không hợp lệ:</b> {_esc(exc)}", cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": str(exc)}

        clear_admin_broadcast_state(chat_id, db=db)
        _deliver_campaign_preview(chat_id, camp, db=db, cfg=cfg, http_post=http_post)
        return {
            "ok": True,
            "handled": True,
            "denied": False,
            "action": "preview",
            "campaign": camp,
            "campaign_id": camp["id"],
        }

    # 2. Check active persisted state OR ForceReply tag
    state = get_admin_broadcast_state(chat_id, db=db) or {}
    step = str(state.get("step") or "").upper()
    if not step:
        reply_msg = message.get("reply_to_message") if isinstance(message.get("reply_to_message"), dict) else {}
        reply_raw = str(reply_msg.get("text") or reply_msg.get("caption") or "")
        m = _FORCE_REPLY_ACTION_RE.search(reply_raw)
        if m:
            tag = m.group(1).strip().upper()
            if tag.startswith("BC_COMPOSE"):
                step = "AWAITING_CONTENT"
            elif tag.startswith("BC_CTA:"):
                step = "AWAITING_CTA"
                try:
                    state["campaign_id"] = int(tag.split(":", 1)[1])
                except (TypeError, ValueError):
                    pass

    if step not in ("AWAITING_CONTENT", "AWAITING_CTA"):
        return {"ok": False, "handled": False, "denied": False}

    # Cancel active compose/CTA step
    if cmd in _CANCEL_COMMANDS:
        clear_admin_broadcast_state(chat_id, db=db)
        kb = {"inline_keyboard": [[{"text": "📢 Menu Broadcast", "callback_data": "bc:menu"}]]}
        _send_admin_message(chat_id, "✅ Đã hủy thao tác soạn Broadcast.", reply_markup=kb, cfg=cfg, http_post=http_post)
        return {"ok": True, "handled": True, "denied": False, "action": "aborted"}

    # 3. Handle `AWAITING_CTA` step
    if step == "AWAITING_CTA":
        cid = int(state.get("campaign_id") or 0)
        if cid <= 0:
            clear_admin_broadcast_state(chat_id, db=db)
            return {"ok": False, "handled": True, "denied": False, "error": "Thiếu campaign_id"}

        low = raw_text.lower()
        if low in ("xoa", "xóa", "clear", "none", "bo", "bỏ"):
            ok, err, updated = _update_campaign_cta(cid, "", "", db=db)
        else:
            parsed_cta = _parse_single_cta_line(raw_text)
            if not parsed_cta:
                kb = {"inline_keyboard": [[{"text": "❌ Hủy Sửa CTA", "callback_data": "bc:abort"}]]}
                _send_admin_message(
                    chat_id,
                    "❌ Sai cú pháp nút CTA.\n"
                    "Vui lòng gửi theo mẫu: <code>Nhãn nút | https://dth206.vercel.app/</code>\n"
                    "Hoặc gửi <code>xoa</code> để gỡ nút, <code>/cancel</code> để quay lại.",
                    reply_markup=kb,
                    cfg=cfg,
                    http_post=http_post,
                )
                return {"ok": False, "handled": True, "denied": False, "action": "cta_invalid", "campaign_id": cid}
            ok, err, updated = _update_campaign_cta(cid, parsed_cta[0], parsed_cta[1], db=db)

        if not ok or not updated:
            _send_admin_message(chat_id, f"❌ {_esc(err or 'Không thể cập nhật CTA.')}", cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": err, "campaign_id": cid}

        clear_admin_broadcast_state(chat_id, db=db)
        _deliver_campaign_preview(chat_id, updated, db=db, cfg=cfg, http_post=http_post)
        return {
            "ok": True,
            "handled": True,
            "denied": False,
            "action": "cta_updated",
            "campaign": updated,
            "campaign_id": updated["id"],
        }

    # 4. Handle `AWAITING_CONTENT` step (HTML text OR Photo Banner + Caption + optional CTA line)
    incoming_body = caption_text if photo_file_id else (raw_text or caption_text)
    parsed = parse_broadcast_content_and_cta(incoming_body)
    final_photo = photo_file_id or parsed["photo_url"]
    final_msg = parsed["message_html"]

    if not final_msg:
        kb = {"inline_keyboard": [[{"text": "❌ Hủy Soạn", "callback_data": "bc:abort"}]]}
        _send_admin_message(
            chat_id,
            "⚠️ Tin nhắn cần có nội dung chữ (hoặc chú thích caption nếu gửi kèm ảnh banner).\n"
            "Vui lòng gửi lại nội dung hoặc bấm <b>Hủy Soạn</b>.",
            reply_markup=kb,
            cfg=cfg,
            http_post=http_post,
        )
        return {"ok": False, "handled": True, "denied": False, "action": "content_empty"}

    try:
        camp = bc_svc.create_campaign(
            title=parsed["title"],
            message_html=final_msg,
            photo_url=final_photo,
            cta_label=parsed["cta_label"],
            cta_url=parsed["cta_url"],
            target_segment="all_active",
            created_by=f"tg_admin:{actor_id}",
            db=db,
        )
    except ValueError as exc:
        kb = {"inline_keyboard": [[{"text": "❌ Hủy Soạn", "callback_data": "bc:abort"}]]}
        _send_admin_message(
            chat_id,
            f"❌ <b>Không thể tạo bản nháp:</b> {_esc(exc)}\nVui lòng chỉnh sửa và gửi lại.",
            reply_markup=kb,
            cfg=cfg,
            http_post=http_post,
        )
        return {"ok": False, "handled": True, "denied": False, "error": str(exc)}

    clear_admin_broadcast_state(chat_id, db=db)
    _deliver_campaign_preview(chat_id, camp, db=db, cfg=cfg, http_post=http_post)
    return {
        "ok": True,
        "handled": True,
        "denied": False,
        "action": "preview",
        "campaign": camp,
        "campaign_id": camp["id"],
    }


# ==============================================================================
# CALLBACK HANDLER: `handle_admin_broadcast_callback`
# ==============================================================================

def _parse_int_id(val: str) -> int | None:
    try:
        num = int(str(val or "").strip())
        return num if num > 0 else None
    except (TypeError, ValueError):
        return None


def handle_admin_broadcast_callback(
    callback_query: dict,
    cfg: dict | None = None,
    db=None,
    http_post=None,
    site_base_url: str = "",
    base_url: str = "",
    batch_size: int = DEFAULT_BATCH_SIZE,
    delay_seconds: float = 0.05,
) -> dict:
    """Handle all `bc:*` inline callbacks from the Admin Telegram Control Panel."""
    if not isinstance(callback_query, dict):
        return {"ok": False, "handled": False, "denied": False, "error": "Invalid callback_query"}

    cb_data = str(callback_query.get("data") or "").strip()
    if not cb_data.startswith(BROADCAST_CALLBACK_PREFIX):
        return {"ok": False, "handled": False, "denied": False}

    chat_id, sender_id, _msg_id, cb_id = _extract_callback_actors(callback_query)
    _BC_CB_TLS.answered = False
    try:
        return _handle_admin_broadcast_callback_impl(
            callback_query=callback_query,
            cfg=cfg,
            db=db,
            http_post=http_post,
            site_base_url=site_base_url,
            base_url=base_url,
            batch_size=batch_size,
            delay_seconds=delay_seconds,
        )
    except Exception as exc:
        logger.exception("[handle_admin_broadcast_callback] unhandled error for %s: %s", cb_data, exc)
        if cb_id and not getattr(_BC_CB_TLS, "answered", False):
            _answer_admin_callback(
                cb_id,
                "❌ Lỗi hệ thống khi xử lý Broadcast.",
                show_alert=True,
                cfg=cfg,
                http_post=http_post,
            )
        return {"ok": False, "handled": True, "denied": False, "error": str(exc)}


def _handle_admin_broadcast_callback_impl(
    callback_query: dict,
    cfg: dict | None = None,
    db=None,
    http_post=None,
    site_base_url: str = "",
    base_url: str = "",
    batch_size: int = DEFAULT_BATCH_SIZE,
    delay_seconds: float = 0.05,
) -> dict:
    cb_data = str(callback_query.get("data") or "").strip()
    chat_id, sender_id, message_id, cb_id = _extract_callback_actors(callback_query)

    # STRICT ADMIN AUTHORIZATION (FAIL-CLOSED)
    if not is_broadcast_admin(chat_id=chat_id, sender_id=sender_id, cfg=cfg):
        _answer_admin_callback(cb_id, "⚠️ Bạn không có quyền sử dụng bảng điều khiển Broadcast!", show_alert=True, cfg=cfg, http_post=http_post)
        return {
            "ok": False,
            "handled": True,
            "denied": True,
            "forbidden": True,
            "is_admin": False,
            "error": "unauthorized_admin_chat",
            "text": "Từ chối truy cập: chat_id không thuộc ADMIN_TELEGRAM_CHAT_ID.",
        }

    actor_id = sender_id or chat_id
    parts = cb_data.split(":")
    action = parts[1].strip().lower() if len(parts) > 1 else ""
    arg = parts[2].strip() if len(parts) > 2 else ""

    # 1. `bc:menu`
    if action == "menu":
        clear_admin_broadcast_state(chat_id, db=db)
        _answer_admin_callback(cb_id, "Đã cập nhật bảng điều khiển Broadcast", cfg=cfg, http_post=http_post)
        menu_text, menu_kb = _render_broadcast_menu(db=db)
        _edit_or_send_admin_message(chat_id, message_id, menu_text, reply_markup=menu_kb, cfg=cfg, http_post=http_post)
        return {"ok": True, "handled": True, "denied": False, "action": "menu"}

    # 2. `bc:list`
    if action == "list":
        _answer_admin_callback(cb_id, "Đang tải lịch sử chiến dịch...", cfg=cfg, http_post=http_post)
        list_text, list_kb = _render_campaigns_list(db=db)
        _edit_or_send_admin_message(chat_id, message_id, list_text, reply_markup=list_kb, cfg=cfg, http_post=http_post)
        return {"ok": True, "handled": True, "denied": False, "action": "list"}

    # 3. `bc:compose`
    if action == "compose":
        set_admin_broadcast_state(chat_id, {"step": "AWAITING_CONTENT", "template_key": "custom"}, db=db)
        _answer_admin_callback(cb_id, "Hãy gửi nội dung chữ hoặc ảnh + caption", cfg=cfg, http_post=http_post)
        prompt_text = (
            "✍️ <b>SOẠN TIN NHẮN BROADCAST TÙY CHỈNH</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Hãy gửi tin nhắn mới ngay trong khung chat này:\n"
            "• <b>Tin nhắn chữ HTML</b> (hỗ trợ <code>&lt;b&gt;</code>, <code>&lt;i&gt;</code>, <code>&lt;code&gt;</code>, <code>&lt;a href=\"...\"&gt;</code>)\n"
            "• Hoặc <b>Ảnh Banner kèm Caption</b>\n"
            "• Để gắn <b>Nút CTA Inline</b>, thêm dòng cuối theo định dạng:\n"
            "  <code>Nhãn nút | https://dth206.vercel.app/</code>\n"
            "• Sau khi gửi, Bot sẽ tạo <b>Bản Xem Trước (Preview)</b> để bạn kiểm tra trước khi phát."
        )
        kb = {"inline_keyboard": [[{"text": "❌ Hủy Soạn", "callback_data": "bc:abort"}]]}
        _send_admin_message(chat_id, prompt_text, reply_markup=kb, cfg=cfg, http_post=http_post)
        return {"ok": True, "handled": True, "denied": False, "action": "compose"}

    # 4. `bc:abort`
    if action == "abort":
        clear_admin_broadcast_state(chat_id, db=db)
        _answer_admin_callback(cb_id, "Đã hủy soạn thảo", cfg=cfg, http_post=http_post)
        menu_text, menu_kb = _render_broadcast_menu(db=db)
        _edit_or_send_admin_message(chat_id, message_id, menu_text, reply_markup=menu_kb, cfg=cfg, http_post=http_post)
        return {"ok": True, "handled": True, "denied": False, "action": "abort"}

    # 5. `bc:tpl:<giftcode|flash_sale|announcement>`
    if action == "tpl":
        tpl_key = arg.lower()
        tpl = _get_template(tpl_key)
        if not tpl:
            _answer_admin_callback(cb_id, "⚠️ Không tìm thấy mẫu tin nhắn!", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": f"Unknown template: {tpl_key}"}

        clear_admin_broadcast_state(chat_id, db=db)
        camp = bc_svc.create_campaign(
            title=str(tpl.get("title") or tpl.get("label") or f"Mẫu {tpl_key}"),
            message_html=str(tpl.get("message_html") or ""),
            photo_url=str(tpl.get("photo_url") or ""),
            cta_label=str(tpl.get("cta_label") or ""),
            cta_url=str(tpl.get("cta_url") or ""),
            target_segment="all_active",
            created_by=f"tg_admin:{actor_id}",
            db=db,
        )
        _answer_admin_callback(cb_id, f"Đã tạo bản xem trước mẫu {tpl.get('label') or tpl_key}", cfg=cfg, http_post=http_post)
        _deliver_campaign_preview(chat_id, camp, db=db, cfg=cfg, http_post=http_post, message_id=message_id)
        return {
            "ok": True,
            "handled": True,
            "denied": False,
            "action": "template_preview",
            "template_key": tpl_key,
            "campaign": camp,
            "campaign_id": camp["id"],
        }

    # 6. `bc:preview:<id>`
    if action == "preview":
        cid = _parse_int_id(arg)
        if not cid:
            _answer_admin_callback(cb_id, "❌ Mã chiến dịch không hợp lệ.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": "Invalid campaign_id"}
        camp = bc_svc.get_campaign(cid, db=db)
        if not camp:
            _answer_admin_callback(cb_id, "❌ Không tìm thấy chiến dịch.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": "Campaign not found"}
        _answer_admin_callback(cb_id, f"Đang mở bản xem trước #{cid}", cfg=cfg, http_post=http_post)
        _deliver_campaign_preview(chat_id, camp, db=db, cfg=cfg, http_post=http_post, message_id=message_id)
        return {"ok": True, "handled": True, "denied": False, "action": "preview", "campaign": camp, "campaign_id": cid}

    # 7. `bc:cta:<id>`
    if action == "cta":
        cid = _parse_int_id(arg)
        if not cid:
            _answer_admin_callback(cb_id, "❌ Mã chiến dịch không hợp lệ.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": "Invalid campaign_id"}
        camp = bc_svc.get_campaign(cid, db=db)
        if not camp:
            _answer_admin_callback(cb_id, "❌ Không tìm thấy chiến dịch.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": "Campaign not found"}
        if str(camp.get("status") or "").upper() in ("COMPLETED", "CANCELLED"):
            _answer_admin_callback(cb_id, "⚠️ Chiến dịch đã hoàn tất hoặc bị hủy.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": "Campaign closed"}

        set_admin_broadcast_state(chat_id, {"step": "AWAITING_CTA", "campaign_id": cid}, db=db)
        _answer_admin_callback(cb_id, "Gửi: Nhãn nút | https://...", cfg=cfg, http_post=http_post)
        kb = {"inline_keyboard": [[{"text": "❌ Hủy Sửa CTA", "callback_data": "bc:abort"}]]}
        _send_admin_message(
            chat_id,
            f"🔗 <b>GẮN / SỬA NÚT CTA CHO CHIẾN DỊCH #{cid}</b>\n"
            "Gửi theo định dạng:\n"
            "<code>Nhãn nút | https://dth206.vercel.app/...</code>\n"
            "<i>(Gửi <code>xoa</code> để gỡ nút CTA, hoặc <code>/cancel</code> để hủy)</i>",
            reply_markup=kb,
            cfg=cfg,
            http_post=http_post,
        )
        return {"ok": True, "handled": True, "denied": False, "action": "cta_prompt", "campaign_id": cid}

    # 8. `bc:test:<id>`
    if action == "test":
        cid = _parse_int_id(arg)
        if not cid:
            _answer_admin_callback(cb_id, "❌ Mã chiến dịch không hợp lệ.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": "Invalid campaign_id"}
        camp = bc_svc.get_campaign(cid, db=db)
        if not camp:
            _answer_admin_callback(cb_id, "❌ Không tìm thấy chiến dịch.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": "Campaign not found"}

        test_res = bc_svc.send_test_to_admin(
            campaign_id=cid,
            admin_chat_id=chat_id,
            db=db,
            http_post=http_post,
        )
        if test_res.get("ok"):
            _answer_admin_callback(cb_id, f"🧪 Đã gửi bản test chiến dịch #{cid} cho bạn!", cfg=cfg, http_post=http_post)
            _send_admin_message(
                chat_id,
                f"🧪 <b>Đã gửi bản test của chiến dịch #{cid}</b> ở tin nhắn trên.\n"
                "Nếu nội dung đã ổn, hãy bấm <b>✅ Xác Nhận Gửi Toàn Bộ</b> trên khung xem trước.",
                reply_markup=_build_preview_keyboard(cid),
                cfg=cfg,
                http_post=http_post,
            )
            return {
                "ok": True,
                "handled": True,
                "denied": False,
                "action": "test_sent",
                "campaign_id": cid,
                "test_result": test_res,
            }
        err_msg = str(test_res.get("error") or "Gửi thử thất bại.")
        _answer_admin_callback(cb_id, f"❌ {err_msg[:180]}", show_alert=True, cfg=cfg, http_post=http_post)
        return {
            "ok": False,
            "handled": True,
            "denied": False,
            "action": "test_failed",
            "campaign_id": cid,
            "error": err_msg,
            "test_result": test_res,
        }

    # 9. `bc:send:<id>` and `bc:resume:<id>`
    if action in ("send", "resume"):
        cid = _parse_int_id(arg)
        if not cid:
            _answer_admin_callback(cb_id, "❌ Mã chiến dịch không hợp lệ.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": "Invalid campaign_id"}

        camp = bc_svc.get_campaign(cid, db=db)
        if not camp:
            _answer_admin_callback(cb_id, "❌ Không tìm thấy chiến dịch.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": "Campaign not found"}

        st = str(camp.get("status") or "").upper()
        if st == "CANCELLED":
            _answer_admin_callback(cb_id, "⚠️ Chiến dịch này đã bị hủy, không thể phát.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "action": action, "campaign_id": cid, "error": "Campaign cancelled"}

        clear_admin_broadcast_state(chat_id, db=db)
        batch_res = bc_svc.execute_campaign_batch(
            campaign_id=cid,
            batch_size=int(batch_size or DEFAULT_BATCH_SIZE),
            delay_seconds=float(delay_seconds if delay_seconds is not None else 0.05),
            db=db,
            http_post=http_post,
        )
        if not batch_res.get("ok"):
            err_msg = str(batch_res.get("error") or "Lỗi khi phát chiến dịch.")
            _answer_admin_callback(cb_id, f"❌ {err_msg[:180]}", show_alert=True, cfg=cfg, http_post=http_post)
            _send_admin_message(
                chat_id,
                f"❌ <b>Không thể phát chiến dịch #{cid}:</b> {_esc(err_msg)}",
                reply_markup={"inline_keyboard": [[{"text": "📢 Menu Broadcast", "callback_data": "bc:menu"}]]},
                cfg=cfg,
                http_post=http_post,
            )
            return {
                "ok": False,
                "handled": True,
                "denied": False,
                "action": action,
                "campaign_id": cid,
                "error": err_msg,
                "batch_result": batch_res,
            }

        has_more = bool(batch_res.get("has_more"))
        remaining = int(batch_res.get("remaining_count") or 0)
        cb_notice = (
            f"⏳ Đã gửi xong 1 lô! Còn lại {remaining} khách."
            if has_more
            else f"✅ Đã hoàn tất chiến dịch #{cid}!"
        )
        _answer_admin_callback(cb_id, cb_notice, cfg=cfg, http_post=http_post)

        report_text, report_kb = _render_batch_result_message(batch_res)
        _edit_or_send_admin_message(chat_id, message_id, report_text, reply_markup=report_kb, cfg=cfg, http_post=http_post)
        return {
            "ok": True,
            "handled": True,
            "denied": False,
            "action": "batch_partial" if has_more else "batch_completed",
            "campaign_id": cid,
            "campaign": batch_res.get("campaign"),
            "has_more": has_more,
            "remaining_count": remaining,
            "batch_result": batch_res,
        }

    # 10. `bc:cancel:<id>`
    if action == "cancel":
        cid = _parse_int_id(arg)
        if not cid:
            _answer_admin_callback(cb_id, "❌ Mã chiến dịch không hợp lệ.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": "Invalid campaign_id"}

        clear_admin_broadcast_state(chat_id, db=db)
        cancelled = bc_svc.cancel_campaign(cid, db=db)
        if not cancelled:
            _answer_admin_callback(cb_id, "❌ Không tìm thấy chiến dịch để hủy.", show_alert=True, cfg=cfg, http_post=http_post)
            return {"ok": False, "handled": True, "denied": False, "error": "Campaign not found"}

        st_after = str(cancelled.get("status") or "").upper()
        if st_after == "COMPLETED":
            _answer_admin_callback(cb_id, "ℹ️ Chiến dịch này đã hoàn tất từ trước.", show_alert=True, cfg=cfg, http_post=http_post)
            return {
                "ok": True,
                "handled": True,
                "denied": False,
                "action": "already_completed",
                "campaign_id": cid,
                "campaign": cancelled,
            }

        _answer_admin_callback(cb_id, f"❌ Đã hủy chiến dịch #{cid}", cfg=cfg, http_post=http_post)
        kb = {
            "inline_keyboard": [
                [
                    {"text": "📢 Menu Broadcast", "callback_data": "bc:menu"},
                    {"text": "📋 Lịch Sử", "callback_data": "bc:list"},
                ]
            ]
        }
        _edit_or_send_admin_message(
            chat_id,
            message_id,
            f"❌ <b>Đã hủy chiến dịch #{cid}</b> (<code>{_esc(cancelled.get('title'))}</code>).\n"
            f"• Đã gửi trước khi hủy: <b>{_fmt_int(cancelled.get('sent_count', 0))}/{_fmt_int(cancelled.get('total_targets', 0))}</b>",
            reply_markup=kb,
            cfg=cfg,
            http_post=http_post,
        )
        return {
            "ok": True,
            "handled": True,
            "denied": False,
            "action": "cancelled",
            "campaign_id": cid,
            "campaign": cancelled,
        }

    _answer_admin_callback(cb_id, "⚠️ Thao tác Broadcast không hợp lệ.", show_alert=True, cfg=cfg, http_post=http_post)
    return {"ok": False, "handled": True, "denied": False, "error": f"Unknown broadcast callback: {cb_data}"}
