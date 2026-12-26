"""Order and support cards of the staff bot: the same layout for alerts and for the detail screen."""
from __future__ import annotations

import logging
import re

import models
from services.telegram_admin_confirm import SERVICES, last_line, read
from services.telegram_cards import STATUS_VI, button, code, esc, is_group, keyboard, status, vnd, when

logger = logging.getLogger("services.telegram_admin_cards")

UNPAID = ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID", "EXPIRED")
RETRYABLE = ("PAID", "FAILED", "MANUAL_REVIEW")
DONE = ("COMPLETED", "DONE", "SUCCESS")
CLOSED = ("CANCELLED", "CANCELED", "REFUNDED")


def alerts_go_to_group(chat_id=None) -> bool:
    """Whether staff alerts land in a group, where names and what the customer typed stay out."""
    from services.telegram_bot import _resolve_target_chat_id, get_telegram_config

    return is_group(_resolve_target_chat_id(chat_id, get_telegram_config()[1]))


def target_of(order: dict) -> tuple[str, str]:
    """What the customer typed, with the word staff use for it."""
    kind = str(order.get("service_type") or "").lower()
    label, names = {
        "chungsuc": ("Mã mời", ("code", "raw_code", "target")),
        "hotlike": ("UID", ("uid", "code", "target")),
        "locket": ("Locket", ("username", "uid", "target")),
        "premium": ("Giao cho", ("target", "username")),
    }.get(kind, ("Link", ("link", "target", "uid")))
    return label, str(next((order[name] for name in names if order.get(name)), ""))


def points_line(order_id: str) -> str:
    from services.telegram_admin_lumi import points_line as line
    return line(order_id)


def order_lines(order: dict, private: bool = True, with_points: bool = True) -> list[str]:
    """Service, money, identity, customer and points, in the order staff read them."""
    kind = str(order.get("service_type") or "").lower()
    lines = [f"Đơn {code(order.get('order_id'))}: {esc(SERVICES.get(kind, kind or 'Khác'))}, "
             f"{esc(order.get('package_name') or 'chưa rõ gói')}",
             f"💵 Số tiền: <b>{vnd(order.get('amount'))}</b>"
             + (f", voucher {code(order['voucher_code'])} giảm {vnd(order.get('voucher_discount'))}"
                if order.get("voucher_code") else "")]
    label, target = target_of(order)
    quantity = int(order.get("quantity") or 0)
    if private and (target or quantity):
        lines.append(f"🎯 {label}: {code(target or 'chưa có')}"
                     + (f", số lượng {quantity:,}".replace(",", ".") if quantity else ""))
    if private:
        lines.append(f"👤 Khách: {code(order.get('zalo') or 'chưa để số điện thoại')}")
    points = points_line(str(order.get("order_id") or "")) if with_points else ""
    return lines + ([points] if points else [])


def load_order(order_id: str) -> dict:
    """The stored order for an alert that only knows the code. A failed read still leaves a usable card."""
    order_id = str(order_id or "").strip().upper()
    factory = getattr(models.SessionLocal, "session_factory", models.SessionLocal)
    try:
        with factory() as db:
            row = db.get(models.Order, order_id)
            return row.to_dict() if row is not None else {"order_id": order_id}
    except Exception:
        logger.exception("staff_alert_order_read_failed")
        return {"order_id": order_id}


def order_alert(icon: str, title: str, order, need: str, extra=(), with_points: bool = True) -> tuple[str, dict]:
    """The card for everything the system tells staff about one order: what happened, facts, what to do.

    ``title`` and ``need`` are plain text; ``extra`` holds ready HTML lines.
    """
    if not isinstance(order, dict):
        order = order.to_dict() if hasattr(order, "to_dict") else load_order(order)
    known = bool(order.get("service_type") or order.get("status"))
    lines = [f"{icon} <b>{esc(title)}</b>", ""]
    if known:
        lines += [f"Trạng thái: <b>{esc(status(order.get('status')))}</b>",
                  *order_lines(order, private=not alerts_go_to_group(), with_points=with_points)]
    else:
        lines.append(f"Đơn {code(order.get('order_id'))}")
    text = "\n".join([*lines, *extra, f"🕒 {when(models.now_gmt7())}", "", f"➡️ {esc(need)}"])
    return text, order_keyboard(str(order.get("order_id") or "").upper()[:32],
                                str(order.get("service_type") or "").lower(), str(order.get("status") or ""))


def order_keyboard(order_id: str, service_type: str = "", state: str = "") -> dict:
    """Only what the order's state allows; an unknown state shows everything and the services decide."""
    state = str(state or "").upper()
    premium = service_type == "premium" or order_id.startswith("PR")
    known = state in STATUS_VI

    def when_in(*states) -> bool:
        return not known or state in states

    main = []
    if when_in(*RETRYABLE):
        main.append(button("✅ Duyệt đơn", f"o:ap:{order_id}"))
    elif state in UNPAID:
        main.append(button("🏦 Quét ngân hàng", "d:bank"))
    elif state == "PROCESSING" and premium:
        main.append(button("🔑 Bàn giao tài khoản", f"o:dl:{order_id}"))
    actions = []
    if when_in(*RETRYABLE):
        actions.append(button("🔁 Chạy lại", f"o:rt:{order_id}"))
    if premium and when_in("PAID", "MANUAL_REVIEW"):
        actions.append(button("🔑 Bàn giao", f"o:dl:{order_id}"))
    if when_in("PROCESSING", *RETRYABLE):
        actions.append(button("✔️ Hoàn tất", f"o:dn:{order_id}"))
    if when_in("PENDING", "WAITING_PAYMENT", *RETRYABLE):
        actions.append(button("✏️ Sửa đích", f"o:ed:{order_id}"))
    if when_in("PROCESSING", *RETRYABLE, *DONE):
        actions.append(button("🎟 Hoàn voucher", f"o:rf:{order_id}"))
    if known and state in ("PENDING", "WAITING_PAYMENT"):
        actions.append(button("❌ Hủy đơn", f"adm:cancel:{order_id}"))
    if when_in(*UNPAID, "FAILED", *CLOSED):
        actions.append(button("🗑 Xóa đơn", f"o:rmc:{order_id}"))
    from services.lumi.settings import pet_enabled

    return keyboard(main, actions, [button("👤 Hồ sơ & Pet khách", f"lm:own:{order_id}")] if pet_enabled() else None,
                    [button("📋 Chi tiết", f"o:v:{order_id}"), button("🏠 Menu", "m:home")])


def order_detail(order: dict, gift: bool, delivery: str, bar: str) -> str:
    lines = [f"📋 <b>{esc(status(order.get('status')))}</b>" + (", đơn quà tặng 🎁" if gift else ""), "",
             *order_lines(order), f"🤝 Đối tác: {esc(order.get('partner_status') or 'chưa gửi')}"]
    if order.get("partner_order_id"):
        lines.append(f"🔗 Mã đối tác: {code(order['partner_order_id'])}")
    if bar:
        lines.append(f"📈 Tiến độ: {bar}")
    lines.append(f"🕒 Tạo: {esc(when(order.get('created_at')))}")
    if order.get("paid_at"):
        lines.append(f"💰 Trả tiền: {esc(when(order['paid_at']))}" + (
            f", giao dịch {code(order['bank_trans_id'])}" if order.get("bank_trans_id") else ""))
    if delivery:
        lines += ["", f"🔑 Đã bàn giao:\n<blockquote>{esc(delivery)}</blockquote>"]
    last = last_line(f"order:{order.get('order_id')}")
    if last:
        lines += ["", last]
    return "\n".join(lines)


# --- Support tickets ------------------------------------------------------------------------------------------------

TICKET_STATUS = {"OPEN": "⏳ Chờ trả lời", "ANSWERED": "💬 Đã trả lời", "CLOSED": "✅ Đã đóng"}


def ticket_card(db, ticket_code: str) -> tuple[str, dict]:
    from sqlalchemy import func

    ticket = db.query(models.SupportTicket).filter(
        func.upper(models.SupportTicket.ticket_code) == ticket_code.strip().lstrip("#").upper()).first()
    home = [button("🏠 Menu", "m:home")]
    if ticket is None:
        return f"Không tìm thấy phiếu {code(ticket_code)}.", keyboard(home)
    asked = db.query(models.SupportMessage).filter(
        models.SupportMessage.ticket_id == ticket.id, models.SupportMessage.sender == "customer",
    ).order_by(models.SupportMessage.id.desc()).first()
    name = ticket.ticket_code
    lines = [f"📩 <b>Phiếu {code(name)}</b>: {TICKET_STATUS.get(ticket.status, esc(ticket.status))}", "",
             f"Nguồn: {'Telegram' if ticket.source == 'telegram' else 'Web'}"
             + (f", ID {code(ticket.telegram_chat_id)}" if ticket.telegram_chat_id else ""),
             f"👤 Khách: {code(ticket.zalo_phone or 'chưa để số điện thoại')}"]
    if ticket.order_code:
        lines.append(f"📦 Đơn: {code(ticket.order_code)}")
    if asked is not None:
        lines += [f"🕒 Tin gần nhất: {when(asked.created_at)}", f"<blockquote>{esc(asked.body[:800])}</blockquote>"]
    held = read(f"ticket:{name.upper()}")
    if held is not None and held.holder_id:
        lines.append(f"🙋 Đang nhận: {esc(held.holder_name)}, {when(held.held_at)}")
    last = last_line(f"ticket:{name.upper()}")
    if last:
        lines.append(last)
    return "\n".join(lines), keyboard(
        [button("💬 Trả lời khách ngay", f"adm:tkr:{name}")],
        ([button("🙋 Nhận phiếu", f"adm:tkt:{name}")] if not (held and held.holder_id) and ticket.status != "CLOSED" else [])
        + ([button("✅ Đóng phiếu", f"adm:tkd:{name}")] if ticket.status != "CLOSED" else []),
        [button("📦 Mở đơn", f"o:v:{ticket.order_code}")] if ticket.order_code else None, home)


# --- Alerts to a group ------------------------------------------------------------------------------------------------

_PRIVATE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|(?<!\w)@\w{3,}|(?<![\w.])\+?\d{9,}(?!\w)|"
                      r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w.])")


def for_group(text: str, markup: dict | None, bot_username: str) -> tuple[str, dict | None]:
    """A group may hold people who must not see customers. Mask who they are and move the work to private chat."""
    masked = _PRIVATE.sub(lambda found: "•••" + found[0][-3:] if found[0].lstrip("+").isdigit() else "•••", str(text or ""))
    masked = re.sub(r"<blockquote>.*?</blockquote>", "<i>Nội dung chỉ hiện trong chat riêng với bot.</i>", masked, flags=re.S)
    rows, start = [], ""
    for row in (markup or {}).get("inline_keyboard") or []:
        links = [item for item in row if item.get("url")]
        if links:
            rows.append(links)
        for item in row:
            found = re.match(r"(o:v|adm:tkv|adm:tkr):([\w-]{1,50})$", str(item.get("callback_data") or ""))
            if found and not start:
                start = f"?start={'o' if found[1] == 'o:v' else 't'}_{found[2]}"
    if bot_username:
        rows.insert(0, [{"text": "🔐 Xử lý trong chat riêng", "url": f"https://t.me/{bot_username}{start}"}])
    return masked, {"inline_keyboard": rows} if rows else None


def notice(icon: str, title: str, lines, need: str = "", *rows) -> tuple[str, dict]:
    """An alert that is not about one order: what happened, the facts, what staff should do and where."""
    text = [f"{icon} <b>{esc(title)}</b>", "", *(line for line in lines if line)]
    if need:
        text += ["", f"➡️ {esc(need)}"]
    return "\n".join(text), keyboard(*rows, [button("🏠 Menu", "m:home")])


def send_notice(icon: str, title: str, lines, need: str = "", *rows) -> bool:
    """Best effort: a failing alert never disturbs the order or payment it tells about."""
    try:
        from services.telegram_bot import send_telegram_msg

        text, markup = notice(icon, title, lines, need, *rows)
        return bool(send_telegram_msg(text, reply_markup=markup)[0])
    except Exception:
        logger.exception("staff_notice_failed")
        return False
