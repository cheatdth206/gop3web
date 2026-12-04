import os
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
from utils import format_currency_vnd

_bot_username_cache = {"token": "", "username": "", "expires_at": 0.0}
_bot_username_lock = threading.Lock()
_LOW_BALANCE_QR_COOLDOWN = 1200  # 20 phút chống lặp spam mức cảnh báo thường
_low_balance_qr_last_sent = {}
_low_balance_qr_lock = threading.Lock()
_logger = logging.getLogger(__name__)
_ORDER_CODE = r"(?:CART|MXH|HL|LK|CS|TT|PR)[A-Z0-9-]{4,20}"
_ANY_ORDER_CODE = r"[A-Z0-9-]{4,32}"
_START_ORDER_RE = re.compile(rf"(?:^|\s)/start(?:@\w+)?\s+order_({_ANY_ORDER_CODE})\b", re.IGNORECASE)
_TRACK_LINK_RE = re.compile(rf"/track/({_ANY_ORDER_CODE})(?=$|[/?#\s])", re.IGNORECASE)
_DIRECT_ORDER_RE = re.compile(rf"#?\b({_ORDER_CODE})\b", re.IGNORECASE)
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
            data = response.json() if response.status_code == 200 else {}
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
    target_chat = chat_id or default_chat_id
    if not bot_token or not target_chat:
        return False, "Thiếu TELEGRAM_BOT_TOKEN hoặc chat_id"

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": target_chat,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    if reply_markup:
        payload["reply_markup"] = json.dumps(reply_markup) if isinstance(reply_markup, dict) else reply_markup

    try:
        r = pooled_post(url, json=payload, requests_mod=requests, timeout=timeout)
        try:
            data = r.json()
        except ValueError:
            data = {}
        ok = r.status_code == 200 and bool(data.get("ok", False))
        if not ok:
            _logger.error(
                "[Telegram sendMessage failed] status=%s chat_id=%s body=%s",
                r.status_code,
                target_chat,
                (r.text or "")[:500],
            )
        return ok, str(data.get("description") or r.text)
    except Exception as e:
        _logger.exception("[Telegram sendMessage exception] chat_id=%s err=%s", target_chat, e)
        return False, str(e)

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
    oid = order.get("order_id")
    stype = order.get("service_type")
    amt_str = order.get("amount_formatted") or format_currency_vnd(order.get("amount", 0))

    if stype == "chungsuc":
        svc_name = f"Chung Sức Liên Quân ({order.get('package_name')})"
        target_info = f"Mã mời: <code>{order.get('code') or order.get('raw_code')}</code>"
    elif stype == "hotlike":
        svc_name = f"Tăng Hot Liên Quân ({order.get('package_name')})"
        qty_val = int(order.get("quantity") or 0)
        target_info = f"UID: <code>{order.get('uid') or order.get('code') or 'N/A'}</code> | SL: <b>{qty_val:,}</b>"
    elif stype == "locket":
        svc_name = f"Locket Gold ({order.get('package_name')})"
        target_info = f"Username: <b>@{order.get('username')}</b>"
    elif stype == "premium":
        svc_name = f"Chợ Premium ({order.get('package_name')})"
        target_info = f"Mục tiêu: <code>{order.get('target') or order.get('zalo')}</code>"
    else:
        svc_name = f"Dịch Vụ MXH ({order.get('package_name')})"
        target_info = f"Link/User: <code>{order.get('link')}</code> | SL: <b>{order.get('quantity'):,}</b>"

    msg = (
        f"🛒 <b>[ĐƠN HÀNG MỚI: #{oid}]</b>\n"
        f"• Dịch vụ: <b>{svc_name}</b>\n"
        f"• {target_info}\n"
        f"• Giá tiền: <b>{amt_str}</b>\n"
        f"• Zalo: <code>{order.get('zalo') or 'N/A'}</code>\n"
        f"⏳ <i>Đang chờ khách thanh toán VietQR...</i>"
    )
    kb = None
    try:
        from services.telegram_admin_bot import build_order_alert_keyboard
        kb = build_order_alert_keyboard(oid, stype, status=order.get("status") or "PENDING")
    except Exception:
        kb = None
    _send_msg_with_optional_markup(send_telegram_msg, msg, reply_markup=kb)

def notify_payment_success(order, trans_id=None):
    if not order:
        return
    s_tid = str(trans_id or "").strip()
    try:
        import models
        if s_tid and s_tid in models.KNOWN_PROCESSED_TRANSACTIONS:
            if order.get("status") in ("paid", "completed", "PAID", "COMPLETED") and (order.get("is_notified") is True or order.get("telegram_paid_notified") is True):
                return
    except Exception:
        pass

    if order.get("telegram_paid_notified") is True and order.get("status") in ("paid", "completed", "PAID", "COMPLETED"):
        return

    order["telegram_paid_notified"] = True
    order["is_notified"] = True
    oid = order.get("order_id")
    stype = order.get("service_type")
    amt_str = order.get("amount_formatted") or format_currency_vnd(order.get("amount", 0))

    if stype == "chungsuc":
        svc_name = f"Chung Sức - {order.get('package_name')}"
    elif stype == "hotlike":
        svc_name = f"Tăng Hot Liên Quân - {order.get('package_name')}"
    elif stype == "locket":
        svc_name = f"Locket Gold - {order.get('package_name')} (@{order.get('username')})"
    elif stype == "premium":
        svc_name = f"Chợ Premium - {order.get('package_name')}"
    else:
        svc_name = f"MXH - {order.get('package_name')}"

    msg = (
        f"💰 <b>[THANH TOÁN THÀNH CÔNG: #{oid}]</b> (+{amt_str})\n"
        f"• Dịch vụ: <b>{svc_name}</b>\n"
        f"• Zalo: <code>{order.get('zalo') or 'N/A'}</code> | GD: <code>{trans_id or 'Auto VietQR'}</code>\n"
        f"⚡ <i>Hệ thống đang tự động xử lý bàn giao...</i>"
    )
    kb = None
    try:
        from services.telegram_admin_bot import build_order_alert_keyboard
        kb = build_order_alert_keyboard(oid, stype, status=order.get("status") or "PAID")
    except Exception:
        kb = None
    _send_msg_with_optional_markup(send_telegram_msg, msg, reply_markup=kb)

def notify_locket_gold_activated(order_id, username, uid):
    msg = (
        f"🎉 <b>[KÍCH HOẠT LOCKET GOLD THÀNH CÔNG]</b>\n"
        f"• Đơn: <b>#{order_id}</b>\n"
        f"• Username: <b>@{username}</b>\n"
        f"• UID: <code>{uid or 'N/A'}</code>\n"
        f"• Trạng thái: ✅ Gold Active (Đã cấp cấu hình DNS VIP)"
    )
    send_telegram_msg(msg)

def notify_popup_updated(title, content, enabled):
    st_icon = "🟢 ĐANG BẬT" if enabled else "🔴 ĐÃ TẮT"
    msg = (
        f"📢 <b>[CẬP NHẬT POPUP THÔNG BÁO TỪ ADMIN WEB]</b>\n"
        f"• Trạng thái: <b>{st_icon}</b>\n"
        f"• Tiêu đề: <b>{title}</b>\n"
        f"• Nội dung: <i>{content}</i>"
    )
    send_telegram_msg(msg)


def extract_telegram_order_code(text: str) -> str:
    """Extract a supported order code from a bot deep link, tracking URL, or plain message."""
    raw_text = str(text or "").strip()
    if not raw_text:
        return ""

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
        any_match = re.match(rf"^#?({_ANY_ORDER_CODE})\b", cleaned, re.IGNORECASE)
        if any_match:
            return any_match.group(1).lstrip("#").upper()

    return ""


def handle_telegram_start(conn=None, chat_id: str = "", text: str = "") -> str:
    """Register Telegram tracking from a deep link or a directly sent order code."""
    order_code = extract_telegram_order_code(text)
    if not order_code:
        return _TELEGRAM_TRACKING_HELP

    import models
    try:
        tracked_orders = models.link_telegram_chat_to_order(order_code, chat_id, conn=conn)
    except Exception:
        _logger.exception("Could not link Telegram chat to order %s", order_code)
        return f"Không thể bật theo dõi mã đơn {order_code} lúc này. Vui lòng thử lại sau."

    if not tracked_orders:
        return (
            f"Không tìm thấy mã đơn {order_code}. Vui lòng kiểm tra lại mã đơn "
            "(VD: HL..., LK..., CS...) và gửi lại."
        )

    confirmations = []
    for order in tracked_orders:
        order_id = html.escape(str(order["order_id"]))
        service_name = _SERVICE_LABELS.get(order["service_type"], "Dịch vụ")
        raw_status = str(order["status"] or "").strip().upper()
        status_label = _STATUS_LABELS.get(raw_status)
        status = html.escape(f"{status_label} ({raw_status})" if status_label else (raw_status or "Không xác định"))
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
    db = models.SessionLocal() if own_session else conn
    try:
        order = db.query(models.Order).filter_by(order_id=oid).first()
        if not order or not getattr(order, "telegram_chat_id", None):
            return False

        ev = str(event_type or "").strip().upper()
        last_ev = order.get_extra("last_tg_customer_event") if hasattr(order, "get_extra") else None
        if last_ev == ev:
            return False

        if ev in ("DONE", "COMPLETED", "SUCCESS"):
            body = f"🎉 <b>[ĐƠN #{oid} ĐÃ HOÀN THÀNH]</b>\n{message or 'Hệ thống đã xử lý xong đơn hàng của bạn. Cảm ơn bạn đã sử dụng DTH Services!'}"
        elif ev == "FAILED":
            body = f"⚠️ <b>[ĐƠN #{oid} GẶP SỰ CỐ]</b>\n{message or 'Đơn hàng đang chờ Admin kiểm tra và hỗ trợ hoàn tiền. Vui lòng liên hệ hỗ trợ nếu cần.'}"
        elif ev == "HOT_TARGET_PAUSED":
            body = f"⏸️ <b>[ĐƠN #{oid} TẠM DỪNG]</b>\n{message or 'UID đang online, vui lòng thoát game để hệ thống chạy tiếp!'}"
        else:
            body = f"🔔 <b>[CẬP NHẬT ĐƠN #{oid}]</b>\n{message or ev}"

        ok, _ = send_telegram_msg(body, chat_id=order.telegram_chat_id)
        if ok and hasattr(order, "set_extra"):
            order.set_extra("last_tg_customer_event", ev)
            db.commit()
        return bool(ok)
    except Exception:
        return False
    finally:
        if own_session:
            db.close()


def send_admin_order_alert(order_code: str, title: str, detail: str, target: str = "", ip: str = ""):
    """Send high-priority admin Telegram alert with 4 inline action buttons."""
    _, cfg_chat_id = get_telegram_config()
    bot_token = str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    admin_id = str(os.getenv("TELEGRAM_ADMIN_CHAT_ID") or cfg_chat_id or "").strip()
    if not bot_token or not admin_id:
        return False

    oid = str(order_code or "").strip().upper()
    lines = [
        f"🚨 <b>[{title}]</b>",
        f"• Mã đơn: <b>#{oid}</b>",
    ]
    if target:
        lines.append(f"• Mục tiêu: <code>{target}</code>")
    if ip:
        lines.append(f"• IP: <code>{ip}</code>")
    if detail:
        lines.append(f"• Chi tiết: {detail}")

    reply_markup = {
        "inline_keyboard": [
            [
                {"text": "Duyệt chạy ngay", "callback_data": f"adm:approve:{oid}"},
                {"text": "Đặt lại web mẹ", "callback_data": f"adm:retry:{oid}"},
            ],
            [
                {"text": "Cấp mã hoàn tiền", "callback_data": f"adm:refund:{oid}"},
                {"text": "Chặn UID/IP", "callback_data": f"adm:ban:{oid}"},
            ],
        ]
    }
    payload = {
        "chat_id": admin_id,
        "text": "\n".join(lines),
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
        data = r.json() if r.status_code == 200 else {}
        return bool(data.get("ok", False))
    except Exception:
        return False


def get_allowed_telegram_admin_ids(cfg=None) -> set:
    """Return allowed admin Telegram chat/user IDs from env TELEGRAM_ADMIN_CHAT_ID, ADMIN_TELEGRAM_IDS and Admin config."""
    allowed = set()
    for env_key in ("TELEGRAM_ADMIN_CHAT_ID", "ADMIN_TELEGRAM_IDS"):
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


def handle_admin_callback(conn, callback_query: dict) -> dict:
    """Authenticate admin Telegram inline callback and execute adm:<action>:<order_code>."""
    sender_id = str((callback_query.get("from") or {}).get("id", "")).strip()
    if not is_telegram_admin_user(sender_id):
        return {"ok": False, "text": "Không có quyền thao tác."}

    data_str = str(callback_query.get("data") or "").strip()
    parts = data_str.split(":", 2)
    if len(parts) != 3 or parts[0] != "adm":
        return {"ok": False, "text": "Dữ liệu callback không hợp lệ."}

    action = parts[1].strip().lower()
    order_code = parts[2].strip().upper()
    if not order_code:
        return {"ok": False, "text": "Thiếu mã đơn hàng."}

    try:
        if action == "approve":
            from routes.admin import approve_admin_order_in_db
            res, status_code = approve_admin_order_in_db(order_code)
            ok = bool(res.get("ok")) and status_code < 400
            return {"ok": ok, "text": res.get("msg") or res.get("error") or f"Đã duyệt đơn #{order_code}."}

        if action == "retry":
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
    header = f"📊 <b>[BÁO CÁO TÓM TẮT NGÀY{(' ' + date_str) if date_str else ''}]</b>"
    return (
        f"{header}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"• Đơn thành công: <b>{success_cnt:,}</b>\n"
        f"• Đơn thất bại: <b>{failed_cnt:,}</b>\n"
        f"• Doanh thu: <b>{format_currency_vnd(revenue)}</b>\n"
        f"• Giá vốn: <b>{format_currency_vnd(cost)}</b>\n"
        f"• Lãi ròng: <b>{format_currency_vnd(profit)}</b>\n"
        f"• Top service: <b>{top_str}</b>\n"
        f"• Số dư web mẹ: <b>{bal_str}</b>\n"
        f"━━━━━━━━━━━━━━━━━━"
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
    admin_id = str(os.getenv("TELEGRAM_ADMIN_CHAT_ID") or "").strip()
    target_chat = chat_id or admin_id or default_chat_id
    if not bot_token or not target_chat:
        return False, "Thiếu TELEGRAM_BOT_TOKEN hoặc TELEGRAM_ADMIN_CHAT_ID"

    url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"
    payload = {
        "chat_id": target_chat,
        "photo": photo_url,
        "caption": caption,
        "parse_mode": "HTML",
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    try:
        r = pooled_post(url, json=payload, requests_mod=requests, timeout=timeout)
        data = r.json() if r.status_code == 200 else {}
        return bool(data.get("ok", False)), str(data.get("description") or r.text)
    except Exception as exc:
        return False, str(exc)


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

    caption = "\n".join(lines)
    qr_url = build_partner_topup_qr(partner_cfg, suggested_amount=amount_vnd, scraped_qr_url=scraped_qr_url)
    admin_chat = str(os.getenv("TELEGRAM_ADMIN_CHAT_ID") or "").strip() or None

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
