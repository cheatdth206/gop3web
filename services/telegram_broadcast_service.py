# -*- coding: utf-8 -*-
"""
Telegram Customer Broadcast Engine & Subscriber Service (Đợt C — Track 1).
- Tuyệt đối KHÔNG hardcode bất kỳ Bot Token hay Chat ID nào.
- Chống gửi trùng 100% nhờ UniqueConstraint(campaign_id, chat_id) trong TelegramBroadcastLog.
- Xử lý an toàn batch_size=25, delay 50ms, 403 Forbidden -> is_blocked=True,
  429 Too Many Requests -> tôn trọng parameters.retry_after (<= 2s retry 1 lần; > 2s PAUSED).
"""

import hmac
import os
import re
import time
import urllib.parse
from datetime import timedelta

from sqlalchemy.exc import IntegrityError

import models
from config_manager import config_manager
from services.http_pool import pooled_post
from services.telegram_bot import (
    sanitize_inline_keyboard_markup,
    sanitize_telegram_html,
    truncate_telegram_html,
)

_VALID_SEGMENTS = frozenset({"all_active", "with_zalo", "recent_30d"})
_TELEGRAM_FILE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,240}$")
_FORBIDDEN_SCHEMES_RE = re.compile(r"^(?:javascript|data|vbscript|file|blob):", re.IGNORECASE)
_FORBIDDEN_CHARS_RE = re.compile(r"[<>\"'`\r\n\x00-\x1f]")

BROADCAST_TEMPLATES = {
    "giftcode": {
        "key": "giftcode",
        "label": "Phát GiftCode 0đ",
        "title": "Quà Tặng GiftCode 0đ Hôm Nay",
        "message_html": (
            "<b>QUÀ TẶNG GIFTCODE 0Đ TỪ DTH206</b>\n\n"
            "Hệ thống vừa mở đợt phát mã quà tặng miễn phí dành riêng cho khách hàng theo dõi Bot.\n"
            "• Nhận ngay ưu đãi Tăng Hot Liên Quân / Locket Gold / MXH.\n"
            "• Số lượng lượt nhận có hạn — bấm nút bên dưới để đổi ngay!"
        ),
        "photo_url": "",
        "cta_label": "Nhận GiftCode Ngay",
        "cta_url": "https://dth206.vercel.app/?tab=giftcode",
    },
    "flash_sale": {
        "key": "flash_sale",
        "label": "Flash Sale Giảm Giá",
        "title": "Flash Sale Ưu Đãi Đặc Biệt",
        "message_html": (
            "<b>FLASH SALE ĐẶC BIỆT HÔM NAY</b>\n\n"
            "Giảm giá trực tiếp các gói dịch vụ hot nhất tại DTH206:\n"
            "• Tăng Độ Hot Liên Quân xử lý tự động 24/7.\n"
            "• Locket Gold iOS giữ vĩnh viễn &amp; Combo Tiết Kiệm.\n"
            "Nhấn nút bên dưới để chọn gói giá ưu đãi ngay!"
        ),
        "photo_url": "",
        "cta_label": "Xem Gói Flash Sale",
        "cta_url": "https://dth206.vercel.app/?tab=hotlike",
    },
    "announcement": {
        "key": "announcement",
        "label": "Thông Báo Hệ Thống",
        "title": "Thông Báo Cập Nhật Dịch Vụ DTH206",
        "message_html": (
            "<b>THÔNG BÁO CẬP NHẬT TỪ DTH206</b>\n\n"
            "Hệ thống vừa hoàn tất nâng cấp tốc độ xử lý đơn và bổ sung nhiều công cụ miễn phí mới "
            "(Tạo Bio cá nhân, So kè PK Độ Hot, Chấm điểm kênh TikTok).\n"
            "Ghé trang chủ để trải nghiệm ngay hôm nay!"
        ),
        "photo_url": "",
        "cta_label": "Mở Trang Chủ DTH206",
        "cta_url": "https://dth206.vercel.app/",
    },
}


def _load_cfg_safe(cfg=None) -> dict:
    if isinstance(cfg, dict):
        return cfg
    try:
        loaded = config_manager.load_config()
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def _scrub_token(text_val: str, token: str = "") -> str:
    out = str(text_val or "")
    tok = str(token or "").strip()
    if tok:
        out = out.replace(tok, "[REDACTED_TOKEN]")
    out = re.sub(r"/bot[0-9]{5,}:[A-Za-z0-9_-]{10,}/", "/bot[REDACTED_TOKEN]/", out)
    return out


def resolve_customer_bot_token(cfg=None) -> str:
    """
    Read Customer Bot token via unified `get_customer_bot_config()`
    (DB Setting -> CUSTOMER_TELEGRAM_BOT_TOKEN env -> optional cfg.telegram.customer_bot_token).
    """
    try:
        from services.telegram_customer_service import get_customer_bot_config
        unified_tok = str((get_customer_bot_config() or {}).get("token") or "").strip()
        if unified_tok:
            return unified_tok
    except Exception:
        pass
    env_tok = str(os.getenv("CUSTOMER_TELEGRAM_BOT_TOKEN") or "").strip()
    if env_tok:
        return env_tok
    c = _load_cfg_safe(cfg)
    tg = c.get("telegram") if isinstance(c.get("telegram"), dict) else {}
    cfg_tok = str(tg.get("customer_bot_token") or "").strip()
    if cfg_tok and not ("••" in cfg_tok or "****" in cfg_tok):
        return cfg_tok
    return ""


def resolve_admin_test_bot_token(cfg=None) -> str:
    """Read bot token for sending admin preview tests (TELEGRAM_BOT_TOKEN -> CUSTOMER_TELEGRAM_BOT_TOKEN)."""
    admin_env = str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    if admin_env:
        return admin_env
    return resolve_customer_bot_token(cfg)


def resolve_admin_chat_ids(cfg=None) -> list[str]:
    """Collect authorized Admin Telegram chat IDs from env/config (never hardcoded)."""
    raw_sources = [
        os.getenv("ADMIN_TELEGRAM_CHAT_ID") or "",
        os.getenv("TELEGRAM_ADMIN_CHAT_ID") or "",
        os.getenv("ADMIN_TELEGRAM_IDS") or "",
        os.getenv("TELEGRAM_CHAT_ID") or "",
    ]
    c = _load_cfg_safe(cfg)
    tg = c.get("telegram") if isinstance(c.get("telegram"), dict) else {}
    raw_sources.append(str(tg.get("chat_id") or ""))
    raw_sources.append(str(c.get("telegram_chat_id") or ""))

    out: list[str] = []
    seen: set[str] = set()
    for src in raw_sources:
        for part in str(src).split(","):
            cid = part.strip()
            if cid and cid not in seen:
                seen.add(cid)
                out.append(cid)
    return out


def is_authorized_admin_chat(chat_id, cfg=None) -> bool:
    """Constant-time check whether chat_id matches any configured Admin Telegram chat ID."""
    cand = str(chat_id or "").strip()
    if not cand:
        return False
    allowed_ids = resolve_admin_chat_ids(cfg)
    if not allowed_ids:
        return False
    cand_bytes = cand.encode("utf-8")
    for allowed in allowed_ids:
        if hmac.compare_digest(cand_bytes, allowed.encode("utf-8")):
            return True
    return False


def get_broadcast_bot_config_status(cfg=None) -> dict:
    """Safe readiness snapshot for Admin UI (NEVER leaks token or chat_id values)."""
    return {
        "has_customer_bot_token": bool(resolve_customer_bot_token(cfg)),
        "has_admin_bot_token": bool(resolve_admin_test_bot_token(cfg)),
        "has_admin_chat_id": bool(resolve_admin_chat_ids(cfg)),
    }


def _sanitize_http_url(raw_url: str, field_label: str = "URL") -> str:
    u = str(raw_url or "").strip()
    if not u:
        return ""
    if len(u) > 512 or _FORBIDDEN_CHARS_RE.search(u) or _FORBIDDEN_SCHEMES_RE.match(u):
        raise ValueError(f"{field_label} không hợp lệ (chỉ chấp nhận http:// hoặc https://).")
    try:
        parsed = urllib.parse.urlparse(u)
    except Exception as exc:
        raise ValueError(f"{field_label} không đúng định dạng.") from exc
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"{field_label} phải bắt đầu bằng http:// hoặc https:// hợp lệ.")
    return u


def _sanitize_photo_ref(raw_photo: str) -> str:
    val = str(raw_photo or "").strip()
    if not val:
        return ""
    if len(val) > 512 or _FORBIDDEN_CHARS_RE.search(val) or _FORBIDDEN_SCHEMES_RE.match(val):
        raise ValueError("Ảnh banner không hợp lệ (chỉ nhận link http(s):// hoặc Telegram file_id).")
    if "://" in val:
        return _sanitize_http_url(val, field_label="Link ảnh banner")
    if _TELEGRAM_FILE_ID_RE.fullmatch(val):
        return val
    raise ValueError("Ảnh banner phải là URL http(s):// hợp lệ hoặc Telegram file_id hợp lệ.")


def _normalize_zalo_digits(raw_phone: str) -> str:
    digits = re.sub(r"\D+", "", str(raw_phone or "").strip())
    if not digits:
        return ""
    if digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    return digits[:32]


def register_or_update_subscriber(
    chat_id,
    username: str = "",
    first_name: str = "",
    zalo_phone: str = "",
    is_subscribed=None,
    db=None,
) -> dict:
    """Register or update a TelegramSubscriber row by chat_id."""
    cid = str(chat_id or "").strip()[:64]
    if not cid:
        raise ValueError("Thiếu chat_id Telegram hợp lệ.")

    clean_user = str(username or "").strip().lstrip("@")[:80]
    clean_first = str(first_name or "").strip()[:120]
    clean_zalo = _normalize_zalo_digits(zalo_phone)
    now_dt = models.now_gmt7()

    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        sub = sess.query(models.TelegramSubscriber).filter_by(chat_id=cid).first()
        if sub is None:
            sub = models.TelegramSubscriber(
                chat_id=cid,
                username=clean_user,
                first_name=clean_first,
                zalo_phone=clean_zalo,
                is_subscribed=True if is_subscribed is None else bool(is_subscribed),
                is_blocked=False,
                created_at=now_dt,
                last_active_at=now_dt,
            )
            sess.add(sub)
        else:
            if clean_user:
                sub.username = clean_user
            if clean_first:
                sub.first_name = clean_first
            if clean_zalo:
                sub.zalo_phone = clean_zalo
            sub.is_blocked = False
            if is_subscribed is not None:
                sub.is_subscribed = bool(is_subscribed)
            sub.last_active_at = now_dt

        sess.commit()
        sess.refresh(sub)
        return sub.to_dict()
    except Exception:
        sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()


def set_subscriber_mute_status(chat_id, mute: bool, db=None) -> dict:
    """Toggle subscriber opt-out (/mute -> is_subscribed=False; /unmute -> is_subscribed=True, is_blocked=False)."""
    cid = str(chat_id or "").strip()[:64]
    if not cid:
        raise ValueError("Thiếu chat_id Telegram hợp lệ.")

    is_mute = bool(mute)
    now_dt = models.now_gmt7()

    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        sub = sess.query(models.TelegramSubscriber).filter_by(chat_id=cid).first()
        if sub is None:
            sub = models.TelegramSubscriber(
                chat_id=cid,
                username="",
                first_name="",
                zalo_phone="",
                is_subscribed=not is_mute,
                is_blocked=False,
                created_at=now_dt,
                last_active_at=now_dt,
            )
            sess.add(sub)
        else:
            sub.is_subscribed = not is_mute
            if not is_mute:
                sub.is_blocked = False
            sub.last_active_at = now_dt

        sess.commit()
        sess.refresh(sub)
        return sub.to_dict()
    except Exception:
        sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()


def backfill_subscribers_from_sessions(db=None) -> dict:
    """
    Idempotent backfill: sync every `TelegramCustomerSession.chat_id` into `TelegramSubscriber`
    so zero prior customers are missed in Broadcast overview or campaigns.
    """
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    inserted = 0
    updated = 0
    try:
        session_rows = sess.query(models.TelegramCustomerSession).all()
        if not session_rows:
            return {"ok": True, "inserted": 0, "updated": 0}

        existing_map = {
            str(r.chat_id or "").strip(): r
            for r in sess.query(models.TelegramSubscriber).all()
            if str(r.chat_id or "").strip()
        }
        now_dt = models.now_gmt7()
        for srow in session_rows:
            cid = str(getattr(srow, "chat_id", "") or "").strip()[:64]
            if not cid:
                continue
            s_zalo = _normalize_zalo_digits(getattr(srow, "zalo_phone", "") or "")
            sub = existing_map.get(cid)
            if sub is None:
                ts = getattr(srow, "updated_at", None) or now_dt
                new_sub = models.TelegramSubscriber(
                    chat_id=cid,
                    username="",
                    first_name="",
                    zalo_phone=s_zalo,
                    is_subscribed=True,
                    is_blocked=False,
                    created_at=ts,
                    last_active_at=ts,
                )
                sess.add(new_sub)
                existing_map[cid] = new_sub
                inserted += 1
            elif s_zalo and not str(sub.zalo_phone or "").strip():
                sub.zalo_phone = s_zalo
                updated += 1

        if inserted > 0 or updated > 0:
            sess.commit()
        return {"ok": True, "inserted": inserted, "updated": updated}
    except IntegrityError:
        sess.rollback()
        return {"ok": True, "inserted": inserted, "updated": updated}
    except Exception:
        sess.rollback()
        return {"ok": False, "inserted": 0, "updated": 0}
    finally:
        if own_db:
            sess.close()


def get_broadcast_audience_stats(db=None) -> dict:
    """Return subscriber audience breakdown for Admin Console & Telegram Control Panel."""
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        rows = sess.query(models.TelegramSubscriber).all()
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()

    total = len(rows)
    active_reachable = 0
    muted_count = 0
    blocked_count = 0
    with_zalo_count = 0

    for row in rows:
        is_blk = bool(row.is_blocked)
        is_sub = bool(row.is_subscribed)
        if is_blk:
            blocked_count += 1
        elif is_sub:
            active_reachable += 1
        else:
            muted_count += 1
        if str(row.zalo_phone or "").strip():
            with_zalo_count += 1

    return {
        "total_subscribers": total,
        "active_reachable": active_reachable,
        "muted_count": muted_count,
        "blocked_count": blocked_count,
        "with_zalo_count": with_zalo_count,
    }


def list_recent_subscribers(limit: int = 30, db=None) -> list[dict]:
    """Return most recently active TelegramSubscriber records."""
    cap = max(1, min(100, int(limit or 30)))
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        rows = (
            sess.query(models.TelegramSubscriber)
            .order_by(models.TelegramSubscriber.last_active_at.desc(), models.TelegramSubscriber.id.desc())
            .limit(cap)
            .all()
        )
        return [r.to_dict() for r in rows]
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def _query_eligible_subscribers(sess, target_segment: str, exclude_campaign_id: int | None = None) -> list:
    seg = str(target_segment or "all_active").strip().lower()
    if seg not in _VALID_SEGMENTS:
        seg = "all_active"

    q = sess.query(models.TelegramSubscriber).filter(
        models.TelegramSubscriber.is_subscribed == True,  # noqa: E712
        models.TelegramSubscriber.is_blocked == False,  # noqa: E712
    )
    if seg == "with_zalo":
        q = q.filter(models.TelegramSubscriber.zalo_phone != "")
    elif seg == "recent_30d":
        cutoff_dt = models.now_gmt7() - timedelta(days=30)
        q = q.filter(models.TelegramSubscriber.last_active_at >= cutoff_dt)

    if exclude_campaign_id is not None:
        sent_subq = (
            sess.query(models.TelegramBroadcastLog.chat_id)
            .filter(models.TelegramBroadcastLog.campaign_id == int(exclude_campaign_id))
        )
        q = q.filter(~models.TelegramSubscriber.chat_id.in_(sent_subq))

    return q.order_by(models.TelegramSubscriber.id.asc()).all()


def create_campaign(
    title: str,
    message_html: str,
    photo_url: str = "",
    cta_label: str = "",
    cta_url: str = "",
    target_segment: str = "all_active",
    created_by: str = "admin",
    db=None,
) -> dict:
    """Validate and create a READY TelegramBroadcastCampaign with computed total_targets."""
    clean_title = str(title or "").strip()[:160]
    raw_msg = str(message_html or "").strip()
    if not raw_msg:
        raise ValueError("Nội dung tin nhắn thông báo không được để trống.")
    clean_msg = sanitize_telegram_html(raw_msg).strip()
    if not clean_msg:
        raise ValueError("Nội dung tin nhắn thông báo không được để trống.")
    if len(clean_msg) > 4096:
        raise ValueError("Nội dung tin nhắn vượt quá giới hạn 4.096 ký tự của Telegram.")

    clean_photo = _sanitize_photo_ref(photo_url)
    if clean_photo and len(clean_msg) > 1024:
        raise ValueError("Tin nhắn kèm ảnh banner tối đa 1.024 ký tự (giới hạn caption Telegram).")

    clean_cta_url = _sanitize_http_url(cta_url, field_label="Link nút CTA") if str(cta_url or "").strip() else ""
    clean_cta_label = str(cta_label or "").strip()[:80]
    if clean_cta_url and not clean_cta_label:
        clean_cta_label = "Xem chi tiết"
    if not clean_cta_url:
        clean_cta_label = ""

    seg = str(target_segment or "all_active").strip().lower()
    if seg not in _VALID_SEGMENTS:
        seg = "all_active"

    if not clean_title:
        plain_preview = re.sub(r"<[^>]+>", "", clean_msg).strip()
        clean_title = (plain_preview[:60] + ("..." if len(plain_preview) > 60 else "")) or "Thông báo Telegram"

    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        backfill_subscribers_from_sessions(db=sess)
        eligible = _query_eligible_subscribers(sess, seg)
        camp = models.TelegramBroadcastCampaign(
            title=clean_title,
            message_html=clean_msg,
            photo_url=clean_photo,
            cta_label=clean_cta_label,
            cta_url=clean_cta_url,
            target_segment=seg,
            total_targets=len(eligible),
            sent_count=0,
            failed_count=0,
            blocked_count=0,
            status="READY",
            created_by=str(created_by or "admin").strip()[:64],
            created_at=models.now_gmt7(),
            completed_at=None,
        )
        sess.add(camp)
        sess.commit()
        sess.refresh(camp)
        return camp.to_dict()
    except Exception:
        sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()


def list_campaigns(limit: int = 30, db=None) -> list[dict]:
    """List broadcast campaigns newest first."""
    cap = max(1, min(100, int(limit or 30)))
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        rows = (
            sess.query(models.TelegramBroadcastCampaign)
            .order_by(models.TelegramBroadcastCampaign.id.desc())
            .limit(cap)
            .all()
        )
        return [r.to_dict() for r in rows]
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def get_campaign(campaign_id: int, db=None) -> dict | None:
    """Fetch a single broadcast campaign by ID."""
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        row = sess.query(models.TelegramBroadcastCampaign).filter_by(id=int(campaign_id)).first()
        return row.to_dict() if row is not None else None
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def cancel_campaign(campaign_id: int, db=None) -> dict | None:
    """Cancel a broadcast campaign if not already COMPLETED."""
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        camp = sess.query(models.TelegramBroadcastCampaign).filter_by(id=int(campaign_id)).first()
        if camp is None:
            return None
        if str(camp.status or "").upper() != "COMPLETED":
            camp.status = "CANCELLED"
            camp.completed_at = models.now_gmt7()
            sess.commit()
            sess.refresh(camp)
        return camp.to_dict()
    except Exception:
        sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()


def build_broadcast_reply_markup(
    cta_label: str = "",
    cta_url: str = "",
    include_mute_button: bool = True,
) -> dict | None:
    """Build Telegram inline_keyboard markup with optional CTA link + 'Tắt nhận tin KM' (sub:mute)."""
    rows: list[list[dict]] = []
    clean_url = ""
    if str(cta_url or "").strip():
        try:
            clean_url = _sanitize_http_url(cta_url, field_label="Link nút CTA")
        except ValueError:
            clean_url = ""

    if clean_url:
        label = str(cta_label or "").strip()[:80] or "Xem chi tiết"
        rows.append([{"text": label, "url": clean_url}])

    if include_mute_button:
        rows.append([{"text": "Tắt nhận tin KM", "callback_data": "sub:mute"}])

    return {"inline_keyboard": rows} if rows else None


def _invoke_telegram_api(
    bot_token: str,
    chat_id: str,
    message_html: str,
    photo_url: str = "",
    reply_markup: dict | None = None,
    http_post=None,
) -> tuple[bool, int, dict, str]:
    """
    Send either sendPhoto (when photo_url provided) or sendMessage (HTML) to Telegram Bot API.
    Returns (ok, http_status_code, json_body, error_message) with token scrubbed from all errors.
    """
    token = str(bot_token or "").strip()
    if not token:
        return False, 0, {}, "Chưa cấu hình Bot Token Telegram."

    if photo_url:
        method = "sendPhoto"
        payload = {
            "chat_id": str(chat_id),
            "photo": photo_url,
            "caption": truncate_telegram_html(str(message_html or ""), max_len=1024),
            "parse_mode": "HTML",
        }
    else:
        method = "sendMessage"
        payload = {
            "chat_id": str(chat_id),
            "text": truncate_telegram_html(str(message_html or ""), max_len=4096),
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        }

    if reply_markup:
        payload["reply_markup"] = sanitize_inline_keyboard_markup(reply_markup)

    api_url = f"https://api.telegram.org/bot{token}/{method}"
    try:
        if callable(http_post):
            resp = http_post(api_url, json=payload, timeout=(3, 8))
        else:
            resp = pooled_post(api_url, json=payload, timeout=(3, 8))
    except Exception as exc:
        return False, 0, {}, _scrub_token(f"Lỗi kết nối Telegram: {exc}", token)

    status_code = int(getattr(resp, "status_code", 0) or 0)
    try:
        body = resp.json() if hasattr(resp, "json") else {}
        if not isinstance(body, dict):
            body = {}
    except Exception:
        body = {}

    if status_code == 200 and body.get("ok") is True:
        return True, 200, body, ""

    err_desc = _scrub_token(
        str(body.get("description") or f"Telegram API HTTP {status_code}"),
        token,
    )
    effective_code = int(body.get("error_code") or status_code or 0)
    return False, effective_code, body, err_desc


def send_test_to_admin(
    campaign_id=None,
    preview_payload: dict | None = None,
    admin_chat_id=None,
    db=None,
    http_post=None,
) -> dict:
    """Send a preview test message of a campaign or draft directly to the Admin's Telegram chat."""
    target_chat = str(admin_chat_id or "").strip()
    if not target_chat:
        admin_ids = resolve_admin_chat_ids()
        target_chat = admin_ids[0] if admin_ids else ""
    if not target_chat:
        return {
            "ok": False,
            "sent": False,
            "error": "Chưa cấu hình ADMIN_TELEGRAM_CHAT_ID / TELEGRAM_CHAT_ID để gửi thử.",
        }

    bot_token = resolve_admin_test_bot_token()
    if not bot_token:
        return {
            "ok": False,
            "sent": False,
            "error": "Chưa cấu hình TELEGRAM_BOT_TOKEN hoặc CUSTOMER_TELEGRAM_BOT_TOKEN.",
        }

    msg_html = ""
    photo_url = ""
    cta_label = ""
    cta_url = ""

    if campaign_id is not None:
        camp = get_campaign(int(campaign_id), db=db)
        if camp is None:
            return {"ok": False, "sent": False, "error": "Không tìm thấy chiến dịch để gửi thử."}
        msg_html = str(camp.get("message_html") or "")
        photo_url = str(camp.get("photo_url") or "")
        cta_label = str(camp.get("cta_label") or "")
        cta_url = str(camp.get("cta_url") or "")
    elif isinstance(preview_payload, dict):
        msg_html = str(preview_payload.get("message_html") or "").strip()
        try:
            photo_url = _sanitize_photo_ref(preview_payload.get("photo_url") or "")
            cta_url = _sanitize_http_url(preview_payload.get("cta_url") or "", field_label="Link nút CTA")
        except ValueError as exc:
            return {"ok": False, "sent": False, "error": str(exc)}
        cta_label = str(preview_payload.get("cta_label") or "").strip()[:80]
    else:
        return {"ok": False, "sent": False, "error": "Thiếu campaign_id hoặc preview_payload."}

    if not msg_html:
        return {"ok": False, "sent": False, "error": "Nội dung tin nhắn gửi thử không được để trống."}

    prefix = "<b>[BẢN GỬI THỬ ADMIN]</b>\n\n"
    max_body = 1024 if photo_url else 4096
    safe_msg_html = sanitize_telegram_html(msg_html)
    test_text = truncate_telegram_html(prefix + safe_msg_html, max_len=max_body)
    markup = build_broadcast_reply_markup(cta_label=cta_label, cta_url=cta_url, include_mute_button=True)

    ok, status_code, _body, err_msg = _invoke_telegram_api(
        bot_token=bot_token,
        chat_id=target_chat,
        message_html=test_text,
        photo_url=photo_url,
        reply_markup=markup,
        http_post=http_post,
    )
    return {
        "ok": ok,
        "sent": ok,
        "status_code": status_code,
        "error": "" if ok else err_msg,
    }


def _record_broadcast_log(sess, campaign_id: int, chat_id: str, status: str, error_message: str = "") -> bool:
    """Insert a unique (campaign_id, chat_id) log row; returns False if already logged (anti-duplicate)."""
    log_row = models.TelegramBroadcastLog(
        campaign_id=int(campaign_id),
        chat_id=str(chat_id),
        status=str(status or "SENT"),
        error_message=str(error_message or "")[:500],
        sent_at=models.now_gmt7(),
    )
    sess.add(log_row)
    try:
        sess.commit()
        return True
    except IntegrityError:
        sess.rollback()
        return False


def execute_campaign_batch(
    campaign_id: int,
    batch_size: int = 25,
    delay_seconds: float = 0.05,
    max_runtime_sec: float = 25.0,
    db=None,
    http_post=None,
) -> dict:
    """
    Execute one safe, idempotent batch (default 25 recipients, 50ms delay) for a campaign:
      - Filters active non-blocked subscribers not yet in TelegramBroadcastLog for campaign_id.
      - Anti-duplicate guaranteed by UniqueConstraint(campaign_id, chat_id).
      - Handles 403 Forbidden -> subscriber.is_blocked = True, blocked_count += 1.
      - Handles 429 Too Many Requests -> respects parameters.retry_after (<=2s retries once; >2s PAUSED).
      - Updates status to COMPLETED (remaining == 0), PARTIAL (has_more=True), or PAUSED (rate_limited).
    """
    b_size = max(1, min(100, int(batch_size or 25)))
    delay_s = max(0.0, float(delay_seconds if delay_seconds is not None else 0.05))
    max_rt = max(1.0, float(max_runtime_sec if max_runtime_sec is not None else 25.0))

    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        camp = sess.query(models.TelegramBroadcastCampaign).filter_by(id=int(campaign_id)).first()
        if camp is None:
            return {"ok": False, "error": "Không tìm thấy chiến dịch broadcast."}

        cur_status = str(camp.status or "DRAFT").upper()
        if cur_status == "CANCELLED":
            return {
                "ok": False,
                "error": "Chiến dịch đã bị hủy, không thể tiếp tục gửi.",
                "campaign": camp.to_dict(),
                "remaining_count": 0,
                "has_more": False,
                "rate_limited": False,
                "retry_after": 0,
            }

        if cur_status == "COMPLETED":
            return {
                "ok": True,
                "already_completed": True,
                "campaign": camp.to_dict(),
                "batch_sent": 0,
                "batch_failed": 0,
                "batch_blocked": 0,
                "remaining_count": 0,
                "has_more": False,
                "rate_limited": False,
                "retry_after": 0,
            }

        bot_token = resolve_customer_bot_token()
        if not bot_token:
            return {
                "ok": False,
                "status_code": 400,
                "error": "Chưa cấu hình Token Bot Khách (@huonglyai_bot) để gửi tin cho khách hàng.",
                "msg": "Chưa cấu hình Token Bot Khách (@huonglyai_bot) để gửi tin cho khách hàng.",
                "campaign": camp.to_dict(),
                "remaining_count": 0,
                "has_more": False,
                "rate_limited": False,
                "retry_after": 0,
            }

        backfill_subscribers_from_sessions(db=sess)
        pending_subs = _query_eligible_subscribers(
            sess,
            camp.target_segment,
            exclude_campaign_id=camp.id,
        )
        already_processed = int(camp.sent_count or 0) + int(camp.failed_count or 0) + int(camp.blocked_count or 0)
        computed_total = already_processed + len(pending_subs)
        if computed_total > int(camp.total_targets or 0):
            camp.total_targets = computed_total

        if not pending_subs:
            if already_processed == 0:
                return {
                    "ok": False,
                    "status_code": 400,
                    "error": "Chưa có người nhận hợp lệ nào trong danh sách (khách cần bấm /start tại @huonglyai_bot trước khi phát tin).",
                    "msg": "Chưa có người nhận hợp lệ nào (0 subscriber) để phát thông báo.",
                    "campaign": camp.to_dict(),
                    "batch_sent": 0,
                    "batch_failed": 0,
                    "batch_blocked": 0,
                    "remaining_count": 0,
                    "has_more": False,
                    "rate_limited": False,
                    "retry_after": 0,
                }
            camp.status = "COMPLETED"
            camp.completed_at = camp.completed_at or models.now_gmt7()
            sess.commit()
            sess.refresh(camp)
            return {
                "ok": True,
                "campaign": camp.to_dict(),
                "batch_sent": 0,
                "batch_failed": 0,
                "batch_blocked": 0,
                "remaining_count": 0,
                "has_more": False,
                "rate_limited": False,
                "retry_after": 0,
            }

        camp.status = "SENDING"
        sess.commit()

        markup = build_broadcast_reply_markup(
            cta_label=camp.cta_label,
            cta_url=camp.cta_url,
            include_mute_button=True,
        )
        batch = pending_subs[:b_size]
        started_mono = time.monotonic()

        batch_sent = 0
        batch_failed = 0
        batch_blocked = 0
        rate_limited = False
        retry_after_out = 0

        for idx, sub in enumerate(batch):
            if idx > 0 and (time.monotonic() - started_mono) >= max_rt:
                break

            ok, status_code, body, err_msg = _invoke_telegram_api(
                bot_token=bot_token,
                chat_id=sub.chat_id,
                message_html=camp.message_html,
                photo_url=camp.photo_url,
                reply_markup=markup,
                http_post=http_post,
            )

            # Handle 429 Too Many Requests with retry_after respect
            if not ok and status_code == 429:
                params = body.get("parameters") if isinstance(body.get("parameters"), dict) else {}
                try:
                    retry_after = max(1, int(params.get("retry_after") or 1))
                except (TypeError, ValueError):
                    retry_after = 1

                if retry_after <= 2 and ((time.monotonic() - started_mono) + retry_after) < max_rt:
                    time.sleep(float(retry_after))
                    ok, status_code, body, err_msg = _invoke_telegram_api(
                        bot_token=bot_token,
                        chat_id=sub.chat_id,
                        message_html=camp.message_html,
                        photo_url=camp.photo_url,
                        reply_markup=markup,
                        http_post=http_post,
                    )

                if not ok and status_code == 429:
                    params2 = body.get("parameters") if isinstance(body.get("parameters"), dict) else {}
                    try:
                        retry_after_out = max(1, int(params2.get("retry_after") or retry_after))
                    except (TypeError, ValueError):
                        retry_after_out = retry_after
                    rate_limited = True
                    # Do NOT log recipient as FAILED so resuming retries this exact subscriber
                    break

            if ok:
                if _record_broadcast_log(sess, camp.id, sub.chat_id, "SENT"):
                    camp.sent_count = int(camp.sent_count or 0) + 1
                    batch_sent += 1
                    sess.commit()
            elif status_code == 403:
                sub.is_blocked = True
                if _record_broadcast_log(sess, camp.id, sub.chat_id, "BLOCKED", err_msg):
                    camp.blocked_count = int(camp.blocked_count or 0) + 1
                    batch_blocked += 1
                    sess.commit()
            else:
                if _record_broadcast_log(sess, camp.id, sub.chat_id, "FAILED", err_msg):
                    camp.failed_count = int(camp.failed_count or 0) + 1
                    batch_failed += 1
                    sess.commit()

            if delay_s > 0 and idx < (len(batch) - 1):
                time.sleep(delay_s)

        remaining_subs = _query_eligible_subscribers(
            sess,
            camp.target_segment,
            exclude_campaign_id=camp.id,
        )
        remaining_count = len(remaining_subs)

        if rate_limited:
            camp.status = "PAUSED"
            has_more = remaining_count > 0
        elif remaining_count == 0:
            camp.status = "COMPLETED"
            camp.completed_at = models.now_gmt7()
            has_more = False
        else:
            camp.status = "PARTIAL"
            has_more = True

        sess.commit()
        sess.refresh(camp)

        return {
            "ok": True,
            "campaign": camp.to_dict(),
            "batch_sent": batch_sent,
            "batch_failed": batch_failed,
            "batch_blocked": batch_blocked,
            "remaining_count": remaining_count,
            "has_more": has_more,
            "rate_limited": rate_limited,
            "retry_after": retry_after_out,
        }
    except Exception:
        sess.rollback()
        raise
    finally:
        if own_db:
            sess.close()
