"""What a staff confirmation is about, and the rule that it runs once and only on what staff saw.

``subject_of`` turns a button into the thing it changes: facts, effect and the card to go back to. The facts
shown on the confirmation are also its version: when they differ at the moment of confirming, or another staff
action ended in between, nothing runs and the card shows the new state. ``begin`` and ``finish`` keep that
promise in the database, so two staff members, a double tap and two server instances behave the same.
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
import time
from dataclasses import dataclass

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError

import models
from models_growth_security import TelegramAdminResource, ensure_growth_security_tables
from services.telegram_cards import code, esc, status, vnd, when

logger = logging.getLogger("services.telegram_admin_confirm")

LEASE_SECONDS = 60  # longer than any request may live, so only a dead action gives its place up


@dataclass(frozen=True)
class Subject:
    resource: str            # key of the lock, "order:CS12AB34"
    title: str               # what will be done, plain text
    facts: tuple[str, ...]   # HTML lines about the thing as it is now
    effect: str              # HTML, what confirming changes
    back: str                # callback data that shows the thing again

    @property
    def version(self) -> str:
        return hashlib.sha256(json.dumps([self.title, self.facts]).encode()).hexdigest()[:24]


# --- One action at a time ------------------------------------------------------------------------------------

def _session():
    ensure_growth_security_tables()
    factory = getattr(models.SessionLocal, "session_factory", None)
    return factory() if callable(factory) else models.SessionLocal()


def read(resource: str) -> TelegramAdminResource | None:
    with _session() as db:
        row = db.get(TelegramAdminResource, resource[:96])
        if row is not None:
            db.expunge(row)
        return row


def _ensure(db, resource: str) -> None:
    if db.get(TelegramAdminResource, resource) is None:
        try:
            with db.begin_nested():
                db.add(TelegramAdminResource(resource=resource))
                db.flush()
        except IntegrityError:
            pass  # Another instance was first.


def _change(db, resource: str, *conditions, **values) -> bool:
    return db.execute(
        update(TelegramAdminResource).where(TelegramAdminResource.resource == resource, *conditions)
        .values(**values).execution_options(synchronize_session=False)).rowcount == 1


def begin(resource: str, revision: int, actor: str, action: str) -> str:
    """Take the thing for one action. Returns "" when somebody else has it or already changed it."""
    resource, token, now = resource[:96], secrets.token_hex(16), int(time.time())
    row = TelegramAdminResource
    with _session() as db:
        _ensure(db, resource)
        taken = _change(db, resource, row.revision == revision, row.busy_until < now,
                        busy_until=now + LEASE_SECONDS, busy_token=token, last_action=action[:120],
                        last_actor=actor[:120], last_ok=None, last_at=now)
        db.commit()
    return token if taken else ""


def finish(resource: str, token: str, ok: bool) -> None:
    row = TelegramAdminResource
    with _session() as db:
        _change(db, resource[:96], row.busy_token == token, busy_until=0, busy_token="", last_ok=ok,
                last_at=int(time.time()), revision=row.revision + 1)
        db.commit()


def release(resource: str, token: str) -> None:
    """Nothing was done after all; the confirmation cards of others stay valid."""
    with _session() as db:
        _change(db, resource[:96], TelegramAdminResource.busy_token == token, busy_until=0, busy_token="")
        db.commit()


def take(resource: str, actor_id: str, actor_name: str) -> TelegramAdminResource:
    """The first staff member to press keeps the ticket. Returns the row with whoever holds it now."""
    resource, row = resource[:96], TelegramAdminResource
    with _session() as db:
        _ensure(db, resource)
        _change(db, resource, row.holder_id == "", holder_id=actor_id[:64], holder_name=actor_name[:120],
                held_at=int(time.time()))
        db.commit()
        held = db.get(row, resource)
        db.refresh(held)
        db.expunge(held)
        return held


def give_back(resource: str) -> None:
    with _session() as db:
        _change(db, resource[:96], holder_id="", holder_name="", held_at=None)
        db.commit()


def last_line(resource: str) -> str:
    """Who touched this last, for the detail cards."""
    row = read(resource)
    if row is None or not row.last_at:
        return ""
    state = "đang chạy" if row.last_ok is None else "xong" if row.last_ok else "không thành công"
    return f"🧾 Xử lý gần nhất: {esc(row.last_action)} ({state})\n      {esc(row.last_actor)}, {when(row.last_at)}"


# --- Facts about the things staff change -----------------------------------------------------------------------

SERVICES = {"chungsuc": "Chung Sức", "hotlike": "Tăng Hot", "locket": "Locket Gold", "mxh": "Mạng xã hội",
            "premium": "Chợ Premium"}


def order_target(order) -> str:
    kind = str(order.service_type or "").lower()
    first = {"chungsuc": (order.code, order.raw_code), "locket": (order.username, order.uid),
             "mxh": (order.link,), "hotlike": (order.uid,)}.get(kind, ())
    return str(next((value for value in (*first, order.target, order.uid, order.username, order.code, order.link)
                     if value), ""))


def _order_facts(db, order_id: str) -> tuple[str, ...]:
    from routes.admin import admin_order_has_payment

    order = db.query(models.Order).filter(models.Order.order_id == order_id).first()
    if order is None:
        return (f"Đơn {code(order_id)} chưa có trong cơ sở dữ liệu.",)
    kind = str(order.service_type or "").lower()
    lines = [
        f"Đơn {code(order.order_id)}: {esc(SERVICES.get(kind, kind or 'Khác'))}, {esc(order.package_name or 'chưa rõ gói')}",
        f"Trạng thái: <b>{esc(status(order.status))}</b>, đối tác: {esc(order.partner_status or 'chưa gửi')}",
        f"Số tiền: <b>{vnd(order.amount)}</b>, "
        + ("đã đối soát" if admin_order_has_payment(order) else "⚠️ <b>chưa có bằng chứng thanh toán</b>"),
    ]
    target = order_target(order)
    if target:
        lines.append(f"Đích: {code(target[:120])}")
    if order.zalo:
        lines.append(f"Khách: {code(order.zalo)}")
    if order.partner_order_id:
        lines.append(f"Mã đối tác: {code(order.partner_order_id)}")
    refunds = db.query(func.count(models.RefundVoucher.id), func.coalesce(func.sum(models.RefundVoucher.amount), 0)).filter(
        (models.RefundVoucher.order_id == order.order_id) | (models.RefundVoucher.order_code == order.order_id)).one()
    if refunds[0]:
        lines.append(f"Đã cấp {refunds[0]} voucher hoàn, tổng {vnd(refunds[1])}")
    return tuple(lines)


def _basket_facts(db, batch_code: str) -> tuple[str, ...]:
    from services.telegram_admin_bot import _load_cart_batch_and_children

    batch, children, _bundle = _load_cart_batch_and_children(db, batch_code)
    if batch is None and not children:
        return (f"Giỏ {code(batch_code)} chưa có trong cơ sở dữ liệu.",)
    total = batch.total_amount if batch is not None else sum(int(child.amount or 0) for child in children)
    lines = [f"Giỏ {code(batch_code)}: {len(children)} đơn, tổng <b>{vnd(total)}</b>"]
    if batch is not None:
        lines.append(f"Trạng thái: <b>{esc(status(batch.status))}</b>, "
                     + ("đã nhận tiền" if batch.paid_at else "⚠️ <b>chưa nhận tiền</b>"))
        if batch.zalo:
            lines.append(f"Khách: {code(batch.zalo)}")
    for child in children[:8]:
        lines.append(f"• {code(child.order_id)} {vnd(child.amount)}, {esc(status(child.status))}")
    if len(children) > 8:
        lines.append(f"• và {len(children) - 8} đơn khác")
    return tuple(lines)


def _ticket_facts(db, ticket_code: str) -> tuple[str, ...]:
    ticket = db.query(models.SupportTicket).filter(
        func.upper(models.SupportTicket.ticket_code) == ticket_code).first()
    if ticket is None:
        return (f"Phiếu {code(ticket_code)} không còn tồn tại.",)
    count = db.query(func.count(models.SupportMessage.id)).filter(
        models.SupportMessage.ticket_id == ticket.id).scalar()
    label = {"OPEN": "Chờ trả lời", "ANSWERED": "Đã trả lời", "CLOSED": "Đã đóng"}.get(ticket.status, ticket.status)
    return (f"Phiếu {code(ticket.ticket_code)}, {count} tin nhắn", f"Trạng thái: <b>{esc(label)}</b>")


def _wallet_facts(db, chat_id: str) -> tuple[str, ...]:
    user = db.query(models.TelegramWalletUser).filter(models.TelegramWalletUser.chat_id == chat_id).first()
    if user is None:
        return (f"Khách {code(chat_id)} chưa có hồ sơ ví. Hồ sơ sẽ được tạo khi xác nhận.",)
    name = user.full_name or (f"@{user.username}" if user.username else "chưa có tên")
    return (f"Khách {code(chat_id)}: {esc(name)}",
            f"Trạng thái: <b>{'Đang bị khóa' if user.is_banned else 'Hoạt động'}</b>, "
            f"đại lý: {'có' if user.is_partner else 'không'}",
            f"Số dư ví: <b>{vnd(user.balance_vnd)}</b>")


def _voucher_facts(db, voucher_code: str) -> tuple[str, ...]:
    voucher = models.get_refund_voucher_by_code(None, voucher_code)
    if not voucher:
        return (f"Voucher {code(voucher_code)} không còn tồn tại.",)
    left = voucher.get("remaining_amount")
    left = voucher.get("amount") if left is None else left
    lines = [f"Voucher {code(voucher.get('code'))}, trạng thái <b>{esc(voucher.get('status'))}</b>",
             f"Còn lại: <b>{vnd(left)}</b>"]
    if voucher.get("order_id") or voucher.get("order_code"):
        lines.append(f"Đơn gốc: {code(voucher.get('order_id') or voucher.get('order_code'))}")
    return tuple(lines)


def _deposit_facts(db, tx_code: str) -> tuple[str, ...]:
    tx = db.query(models.TelegramWalletTx).filter(models.TelegramWalletTx.tx_code == tx_code).first()
    if tx is None:
        return (f"Lệnh nạp {code(tx_code)} không còn tồn tại.",)
    return (f"Lệnh nạp {code(tx.tx_code)}: <b>{vnd(tx.amount_vnd)}</b> ({tx.amount_usdt:g} USDT)",
            f"Khách: {code(tx.chat_id)}, trạng thái: <b>{esc(tx.status)}</b>",
            f"Mã giao dịch: {code(tx.gateway_tx_id or 'chưa có')}")


def _customer_facts(db, user_id: str) -> tuple[str, ...]:
    from services.lumi import staff

    user = db.get(models.AuthUser, user_id)
    if user is None:
        return ("Khách này không còn tồn tại.",)
    card = staff.customer_card(db, user)
    if not card["has_pet"]:
        return (f"Khách: <b>{esc(card['name'])}</b>", "Khách chưa mở LUMI nên chưa có ví điểm.")
    return (f"Khách: <b>{esc(card['name'])}</b>, Telegram {code(card['telegram_id'] or 'chưa liên kết')}",
            f"Điểm hiện có: <b>{card['balance'] - card['held']}</b>"
            + (f" (đang giữ {card['held']})" if card["held"] else ""))


# --- Buttons and commands to subjects ----------------------------------------------------------------------------

_ORDER_ACTIONS = {
    "o:ap:": ("Duyệt đơn", "Đơn được duyệt và gửi cho đối tác ngay. Đơn chưa có bằng chứng thanh toán sẽ bị từ chối."),
    "o:rt:": ("Gửi lại đơn cho đối tác", "Đối tác nhận đơn thêm một lần. Khách không phải trả thêm tiền."),
    "o:rf:": ("Hoàn tiền bằng voucher", "Khách nhận voucher bằng giá trị đơn. Điểm LUMI đã cộng từ đơn này sẽ được thu lại."),
    "o:dn:": ("Đánh dấu hoàn tất", "Đơn được ghi là hoàn tất."),
    "o:rmc:": ("Xóa vĩnh viễn đơn", "Đơn bị xóa khỏi cơ sở dữ liệu và <b>không khôi phục được</b>."),
    "adm:refund:": ("Cấp mã hoàn tiền", "Khách nhận voucher bằng giá trị đơn. Điểm LUMI đã cộng từ đơn này sẽ được thu lại."),
}
_BASKET_OR_ORDER = {
    "adm:approve:": ("Duyệt", "Các đơn được duyệt và gửi cho đối tác ngay."),
    "adm:retry:": ("Gửi lại cho đối tác", "Đối tác nhận lại những đơn chưa chạy. Khách không phải trả thêm tiền."),
    "adm:cancel:": ("Hủy", "Đơn chuyển sang đã hủy, voucher đã dùng được trả lại cho khách."),
    "adm:reject:": ("Từ chối", "Đơn chuyển sang đã hủy, voucher đã dùng được trả lại cho khách."),
    "adm:ban:": ("Chặn khách của đơn", "UID, số điện thoại và IP của đơn này không đặt được đơn mới."),
}
_NEW_STATUS = {"P": "PAID", "R": "PROCESSING", "C": "COMPLETED", "F": "FAILED", "X": "CANCELLED"}
_COMMANDS = {"/duyet": "o:ap:", "/accept": "o:ap:", "/day": "o:rt:", "/push": "o:rt:", "/hoanthanh": "o:dn:",
             "/done": "o:dn:", "/huy": "adm:cancel:", "/cancel": "adm:cancel:", "/xoa": "o:rmc:",
             "/delete": "o:rmc:", "/delvoucher": "v:dlc:", "/xoavoucher": "v:dlc:"}


def _switch(name: str, on: bool, resource: str, back: str) -> Subject:
    now, then = ("Đang bật", "tắt") if on else ("Đang tắt", "bật")
    return Subject(resource, f"{then.capitalize()} {name}", (f"Hiện tại: <b>{now}</b>",),
                   f"Sau khi xác nhận: {name} sẽ <b>{then}</b>.", back)


def subject_of(data: str) -> Subject:
    """Describe a button. Never refuses: the service behind the button decides what is allowed."""
    from services.telegram_admin_intents import describe_callback

    data = str(data or "")
    db = models.SessionLocal()
    try:
        found = _find_subject(db, data)
    except Exception:
        db.rollback()
        logger.exception("admin_subject_failed")
        found = None
    finally:
        db.close()
    # Bulk jobs and settings have no row of their own; the button itself is what must not run twice.
    return found or Subject(f"job:{data}", describe_callback(data), (), "", _home_of(data))


def _home_of(data: str) -> str:
    for prefix, home in (("s:tg:", "m:svc"), ("s:mxh", "s:mxh"), ("s:pr", "s:pr"), ("s:", "s:cs"), ("o:b_", "o:bulk"),
                         ("v:", "m:vch"), ("p:", "m:pop"), ("d:", "m:dash"), ("y:", "m:sys"), ("sh:o", "sh:ord:A:1"),
                         ("sh:", "sh:home"), ("lm:", "lm:home")):
        if data.startswith(prefix):
            return home
    return "m:home"


def _find_subject(db, data: str) -> Subject | None:
    from services.telegram_admin_bot import _get_cfg, is_cart_batch_code

    for prefix, (title, effect) in _ORDER_ACTIONS.items():
        if data.startswith(prefix):
            order_id = data[len(prefix):].strip().upper()
            return Subject(f"order:{order_id}", f"{title} {order_id}", _order_facts(db, order_id), effect,
                           f"o:v:{order_id}")
    for prefix, (title, effect) in _BASKET_OR_ORDER.items():
        if data.startswith(prefix):
            target = data[len(prefix):].strip().upper()
            if is_cart_batch_code(target, db=db):
                return Subject(f"basket:{target}", f"{title} giỏ {target}", _basket_facts(db, target), effect,
                               f"adm:cart:{target}")
            return Subject(f"order:{target}", f"{title} đơn {target}", _order_facts(db, target), effect,
                           f"o:v:{target}")
    if data.startswith("o:cartretry:"):
        target = data.split(":", 2)[2].strip().upper()
        return Subject(f"basket:{target}", f"Gửi lại đơn lỗi trong giỏ {target}", _basket_facts(db, target),
                       "Chỉ những đơn lỗi được gửi lại. Khách không phải trả thêm tiền.", f"adm:cart:{target}")
    if data.startswith(("o:ss:", "o:dt:")):
        _, action, order_id, choice = (data + ":").split(":")[:4]
        order_id = order_id.strip().upper()
        if action == "ss":
            title = f"Đổi trạng thái đơn {order_id}"
            effect = f"Trạng thái mới: <b>{esc(status(_NEW_STATUS.get(choice.upper(), choice)))}</b>."
        else:
            from services.telegram_admin_bot import _DELIVERY_TEMPLATES
            title = f"Bàn giao đơn {order_id}"
            effect = f"Khách nhận mẫu bàn giao <b>{esc(_DELIVERY_TEMPLATES.get(choice.lower(), (choice,))[0])}</b>."
        return Subject(f"order:{order_id}", title, _order_facts(db, order_id), effect, f"o:v:{order_id}")
    if data.startswith("adm:tkd:"):
        ticket = data.split(":", 2)[2].strip().lstrip("#").upper()
        return Subject(f"ticket:{ticket}", f"Đóng phiếu {ticket}", _ticket_facts(db, ticket),
                       "Phiếu được ghi là đã xử lý. Khách nhắn tiếp thì phiếu mở lại.", f"adm:tkv:{ticket}")
    if data.startswith(("sh:ban:", "sh:ptn:")):
        chat_id = data.split(":", 2)[2].strip()
        facts = _wallet_facts(db, chat_id)
        user = db.query(models.TelegramWalletUser).filter(models.TelegramWalletUser.chat_id == chat_id).first()
        if data.startswith("sh:ban:"):
            banned = bool(user and user.is_banned)
            title, effect = (f"Mở khóa khách {chat_id}", "Khách dùng lại được bot, ví và LUMI. Điểm, thú cưng và số dư giữ nguyên.") if banned else (
                f"Khóa khách {chat_id}", "Khách không dùng được bot, ví và LUMI cho tới khi được mở khóa. Số dư và điểm giữ nguyên.")
        else:
            on = bool(user and user.is_partner)
            title = f"{'Tắt' if on else 'Bật'} quyền đại lý của {chat_id}"
            effect = "Khách mất giá đại lý." if on else "Khách được mua theo giá đại lý."
        return Subject(f"wallet:{chat_id}", title, facts, effect, f"sh:usr:{chat_id}")
    if data.startswith(("v:rv:", "v:dlc:", "v:tpa:")):
        voucher, _, amount = data.split(":", 2)[2].strip().partition(":")
        voucher = voucher.upper()
        title, effect = {
            "v:rv:": (f"Thu hồi voucher {voucher}", "Khách không dùng được phần tiền còn lại của mã này."),
            "v:dlc:": (f"Xóa vĩnh viễn voucher {voucher}", "Mã bị xóa hẳn và <b>không khôi phục được</b>. Đơn cũ từng dùng mã vẫn giữ nguyên."),
            "v:tpa:": (f"Cộng {vnd(amount if amount.isdigit() else 0)} vào voucher {voucher}", "Khách dùng được thêm số tiền này ở đơn sau."),
        }[data[:data.index(":", 2) + 1]]
        return Subject(f"voucher:{voucher}", title, _voucher_facts(db, voucher), effect, f"v:dt:{voucher}")
    if data.startswith(("sh:odone:", "sh:oref:")):
        order_id = data.split(":", 2)[2].strip().upper()
        done = data.startswith("sh:odone:")
        return Subject(f"order:{order_id}", f"{'Đánh dấu đã giao' if done else 'Hoàn tiền về ví cho'} đơn {order_id}",
                       _order_facts(db, order_id),
                       "Khách nhận thông báo đơn đã hoàn tất." if done else
                       "Toàn bộ tiền đơn được trả về ví bot của khách.", "sh:ord:A:1")
    if data.startswith(("sh:uap:", "sh:urj:")):
        tx_code = data.split(":", 2)[2].strip()
        approve = data.startswith("sh:uap:")
        return Subject(f"deposit:{tx_code}", f"{'Duyệt' if approve else 'Từ chối'} lệnh nạp {tx_code}",
                       _deposit_facts(db, tx_code),
                       "Tiền được cộng vào ví của khách." if approve else "Ví của khách không thay đổi.", "sh:home")
    if data.startswith("lm:syn:"):
        from services.lumi import staff

        user_id = data.split(":", 2)[2]
        preview = staff.preview_sync(db, user_id)
        return Subject(f"customer:{user_id}", "Đồng bộ điểm từ đơn cũ",
                       (*_customer_facts(db, user_id), f"Đơn đủ điều kiện: {preview['eligible']}, đã ghi sổ: {preview['recorded']}"),
                       f"Sổ điểm được ghi thêm <b>{preview['points_to_add']}</b> điểm.", f"lm:c:{user_id}")
    if data.startswith("lm:gv:"):
        from services.telegram_admin_lumi import gift_summary

        preset, target = data.split(":", 3)[2:4]
        title, what, effect = gift_summary(db, preset, target)
        facts = ("Người nhận: <b>toàn bộ khách đang nuôi LUMI</b>",) if target == "all" else _customer_facts(db, target)
        return Subject("job:lm:gift" if target == "all" else f"customer:{target}", title, (*facts, what), effect,
                       "lm:gift:all" if target == "all" else f"lm:c:{target}")
    if data == "lm:retry":
        return Subject("job:lm:retry", "Gửi lại thẻ LUMI bị lỗi", (),
                       "Chỉ gửi hoặc sửa tin nhắn. Điểm và thú cưng không thay đổi.", "lm:home")
    if data.startswith("s:tg:"):
        key = data.split(":", 2)[2].strip().lower()
        flags = _get_cfg().get("services_enabled")
        on = bool(flags.get(key, True)) if isinstance(flags, dict) else True
        return _switch(f"dịch vụ {SERVICES.get(key, key)}", on, f"switch:{data}", "m:svc")
    if data == "p:tg":
        return _switch("popup trên web", bool((models.get_popup_announcement() or {}).get("enabled")),
                       "switch:popup", "m:pop")
    if data == "sh:unlim":
        from services.tg_shop_stock_service import is_stock_vault_unlimited
        return _switch("tồn kho không giới hạn", bool(is_stock_vault_unlimited()), "switch:sh:unlim", "sh:home")
    if data == "s:mgtg":
        guard = _get_cfg().get("margin_guard")
        return _switch("bảo vệ biên lợi nhuận", bool(guard.get("enabled", True)) if isinstance(guard, dict) else True,
                       "switch:s:mgtg", "s:cs")
    return None


def subject_of_message(message: dict, action_parts, preview: str) -> Subject:
    """Same for a typed command or an answered form. ``preview`` holds what may be repeated from the text."""
    words = str(message.get("text") or "").split()
    name = str(action_parts[0] if action_parts else (words[0] if words else "")).split("@", 1)[0]
    reference = str(action_parts[1] if action_parts and len(action_parts) > 1 else words[1] if len(words) > 1 else "")
    reference = reference.strip().lstrip("#")
    if not action_parts and name.lower() in _COMMANDS and reference:
        return subject_of(_COMMANDS[name.lower()] + reference.upper())
    if name.lower() in ("/shopadmin", "/khoso", "/shop") and len(words) >= 3 and words[1].lower() in ("ban", "unban", "partner", "wallet"):
        reference, name = words[2], "WALLET_COMMAND"
    if name.upper() == "LMADJ" and reference:
        from services.telegram_admin_lumi import adjust_summary

        db = models.SessionLocal()
        try:
            title, reason, effect = adjust_summary(reference, message.get("text"))
            return Subject(f"customer:{reference}", title, (*_customer_facts(db, reference), reason), effect,
                           f"lm:c:{reference}")
        finally:
            db.close()
    build = {"DELIV": ("order", _order_facts, "o:v:"), "EDIT": ("order", _order_facts, "o:v:"),
             "/SUA": ("order", _order_facts, "o:v:"), "/UPDATE": ("order", _order_facts, "o:v:"),
             "/DOIMA": ("order", _order_facts, "o:v:"), "/DOILINK": ("order", _order_facts, "o:v:"),
             "VOUCHER_TOPUP": ("voucher", _voucher_facts, "v:dt:"),
             "SH_WALU": ("wallet", _wallet_facts, "sh:usr:"), "SH_PDC": ("wallet", _wallet_facts, "sh:usr:"),
             "WALLET_COMMAND": ("wallet", _wallet_facts, "sh:usr:")}.get(name.upper())
    if build and reference:
        kind, facts, back = build
        reference = reference if kind == "wallet" else reference.upper()
        db = models.SessionLocal()
        try:
            return Subject(f"{kind}:{reference}", preview, facts(db, reference), "", f"{back}{reference}")
        except Exception:
            db.rollback()
            logger.exception("admin_subject_failed")
        finally:
            db.close()
    return Subject(f"command:{name}:{reference}"[:96], preview, (), "", "m:home")


def prompt(subject: Subject, expires_at: float) -> str:
    lines = [f"🔐 <b>Xác nhận: {esc(subject.title)}</b>"]
    if subject.facts:
        lines += ["", *subject.facts]
    if subject.effect:
        lines += ["", f"➡️ {subject.effect}"]
    lines += ["", f"<i>Dùng một lần, hết hạn lúc {when(expires_at)}.</i>"]
    return "\n".join(lines)
