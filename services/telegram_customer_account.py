"""Account, points and LUMI inside the customer bot. Used only while ``FEATURE_LUMI_BOTS`` is on.

Only the ``from.id`` of an update that carried the webhook secret proves a Telegram identity. A typed name or
number never does. Verifying writes the account and commits; the commit hook then opens the pet, pays the bonus
and sends the welcome card, the same as for the web login and the web link.
"""
from __future__ import annotations

import logging
import threading

from sqlalchemy.exc import IntegrityError

import models
from models_lumi import LumiOutbox, LumiPet
from services.lumi import auth, cards, outbox, points as lumi_points, rules, settings as lumi_settings, staff
from services.telegram_cards import button, code, esc, keyboard, points, when

logger = logging.getLogger("services.telegram_customer_account")

HISTORY_PAGE = 8
GROUP_COMMANDS = ("/start", "/menu", "/lumi", "/diem", "/don")
LABELS = {
    "vi": ("🔎 Tra cứu đơn", "⭐ Tài khoản & Điểm", "🔗 Liên kết/Xác minh", "💬 Hỗ trợ trực tiếp"),
    "en": ("🔎 Track an order", "⭐ Account & Points", "🔗 Link/Verify", "💬 Live support"),
    "zh": ("🔎 查询订单", "⭐ 账户与积分", "🔗 绑定/验证", "💬 在线客服"),
}
BACK = button("« Quay lại", "shop:home")

_current = threading.local()  # The private chat whose update this thread handles.


def enabled() -> bool:
    return lumi_settings.bots_enabled()


def bot_commands() -> list[dict]:
    if not enabled():
        return []
    return [{"command": "lumi", "description": "Chơi với thú cưng LUMI-DTH 4D"},
            {"command": "diem", "description": "Tài khoản & Điểm LUMI"}]


def set_chat(chat_id: str) -> None:
    _current.chat_id = chat_id


def _access(db, chat_id: str) -> tuple[models.AuthUser | None, str]:
    """The verified owner of this chat, or the reason why LUMI is not open to it."""
    try:
        return auth.check_access(db, chat_id), ""
    except auth.Denied as exc:
        return None, exc.code


def menu_rows(lang: str = "vi") -> list[list[dict]]:
    """The first rows of the main menu. LUMI has a row of its own that fits this customer right now."""
    find, account, link, support = LABELS.get(lang, LABELS["vi"])
    rows = [[button(find, "ord:find"), button(account, "acc:me")], [button(link, "acc:link"), button(support, "menu:support")]]
    chat_id = getattr(_current, "chat_id", "")
    if not chat_id or not lumi_settings.pet_enabled():
        return rows
    try:
        with lumi_settings.new_session() as db:
            user, why = _access(db, chat_id)
    except Exception:
        logger.exception("lumi_menu_row_failed")  # The shop's menu must appear anyway.
        return rows
    if user is not None and cards.open_row():
        rows.insert(0, cards.open_row())
    elif why == "not_verified":
        rows.insert(0, [button(cards.LOCKED_BUTTON, "acc:link")])
    return rows


def verify_card() -> tuple[str, dict]:
    return "\n".join([
        "🔒 <b>Chưa xác minh Telegram</b>", "",
        "Xác minh một lần để mở LUMI, nhận quà chào mừng và cộng điểm từ đơn hàng.", "",
        "Bạn đã có tài khoản DTHub trên web chưa?",
    ]), keyboard([button("✅ Chưa có, xác minh Telegram này", "acc:new")],
                 [button("🌐 Đã có tài khoản web", "acc:web")], [BACK])


def web_card() -> tuple[str, dict]:
    from services.telegram_customer_service import _resolve_public_base_url

    return "\n".join([
        "🌐 <b>Liên kết với tài khoản web</b>", "",
        "Mở trang Tài khoản, đăng nhập rồi bấm <b>Liên kết Telegram</b>. Bot sẽ gửi mã cho bạn ngay trong chat này.", "",
        "<i>Mã hết hạn hoặc nhập sai? Bấm Liên kết Telegram lần nữa để lấy mã mới.</i>",
    ]), keyboard([{"text": "🌐 Mở trang Tài khoản", "url": f"{_resolve_public_base_url()}/tai-khoan"}],
                 [button("🔄 Tôi đã liên kết xong", "acc:link")], [button("« Quay lại", "acc:link"), button("🏠 Menu", "shop:home")])


def denied_card(why: str) -> tuple[str, dict]:
    if why == "not_verified":
        return verify_card()
    return f"🌙 {esc(auth.MESSAGES[why])}", keyboard([button("💬 Hỗ trợ trực tiếp", "menu:support")], [BACK])


def link_card(db, user, note: str = "", lumi_open: bool = True) -> tuple[str, dict]:
    menu = db.query(LumiOutbox).filter(LumiOutbox.chat_id == user.telegram_id,
                                       LumiOutbox.kind.in_(("menu_on", "menu_off"))).first()
    ready = menu is not None and menu.kind == "menu_on" and menu.status == "sent"
    lines = [
        "🔗 <b>Đã xác minh Telegram</b>", "",
        f"Tài khoản: <b>{esc(user.display_name or 'Khách hàng')}</b>",
        f"Telegram: {code(user.telegram_id)}",
        f"Email: {esc(_mask(user.email)) if user.email else 'chưa liên kết'}",
    ]
    if lumi_open:
        lines.append("Nút LUMI cạnh ô nhập tin: " + ("đã bật" if ready else "chưa đồng bộ, bấm nút bên dưới"))
    if note:
        lines.insert(0, f"{esc(note)}\n")
    return "\n".join(lines), keyboard(
        cards.open_row() if lumi_open else None,
        [button("🔄 Đồng bộ lại nút LUMI", "acc:menu")] if lumi_open else None,
        [button("🌐 Thêm hoặc hủy liên kết", "acc:web")] if not user.email else None, [BACK])


def _mask(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:2]}***@{domain}"


def account_card(db, user) -> tuple[str, dict]:
    pet = db.get(LumiPet, user.id)
    if pet is None:
        return ("⭐ <b>Tài khoản & Điểm</b>\n\nLUMI chưa thức dậy. Mở LUMI một lần để nhận quà chào mừng và điểm từ đơn cũ.",
                keyboard(cards.open_row(), [BACK]))
    facts = outbox.welcome_facts(db, user.id)
    level = rules.level_of(pet.exp)
    lines = [
        f"⭐ <b>{points(facts['available'])}</b> dùng được", "",
        f"👤 {esc(user.display_name or 'Khách hàng')}, LUMI gọi bạn là “{esc(pet.owner_nickname)}”",
        f"🌟 LUMI cấp {level}: {esc(rules.title_of(level))}",
        f"🛍 Điểm từ đơn hàng: {points(facts['order_points'])}",
        f"🎁 Quà chào mừng: {points(facts['bonus_points'])}",
        f"🧾 Đã tiêu: {points(pet.points_spent)}",
    ]
    if pet.points_held:
        lines.append(f"⏳ Đang giữ cho câu trò chuyện: {points(pet.points_held)}")
    lines.append("🕒 Đang cộng tiếp các đơn cũ" if facts["syncing"] else f"🕒 Đơn cũ đã cộng đủ lúc {when(pet.synced_at)}")
    return "\n".join(lines), keyboard(
        cards.open_row(), [button("📒 Lịch sử điểm", "acc:pts"), button("📦 Đơn của tôi", "ord:mine")],
        [button("🔄 Cộng tiếp đơn cũ", "acc:sync")] if facts["syncing"] else None, [BACK])


def history_card(db, user, before: str) -> tuple[str, dict]:
    rows = staff.ledger(db, user_id=user.id, before=int(before) if before.isdigit() else None, limit=HISTORY_PAGE + 1)
    lines = ["📒 <b>Lịch sử điểm</b>" + (", trang cũ hơn" if before else ""), ""]
    for row in rows[:HISTORY_PAGE]:
        about = f" {code(row['order_id'])}" if row["order_id"] else ""
        lines += [f"<b>{points(row['points'], signed=True)}</b>: {esc(row['label'])}{about}",
                  f"      {when(row['at'])}, còn {row['balance_after']}"]
    if not rows:
        lines.append("Chưa có dòng nào. Điểm xuất hiện khi đơn hoàn tất hoặc khi bạn mua đồ cho LUMI.")
    older = [button("Cũ hơn »", f"acc:pts:{rows[HISTORY_PAGE - 1]['id']}")] if len(rows) > HISTORY_PAGE else None
    return "\n".join(lines), keyboard(older, [button("« Tài khoản & Điểm", "acc:me"), button("🏠 Menu", "shop:home")])


def lumi_card(db, user) -> tuple[str, dict]:
    pet = db.get(LumiPet, user.id)
    name = pet.owner_nickname if pet else user.display_name or "bạn"
    return (f"🌟 <b>LUMI đang chờ {esc(name)}</b>\n\nBấm nút bên dưới để vào chơi với LUMI.",
            keyboard(cards.open_row(), [button("⭐ Tài khoản & Điểm", "acc:me"), BACK]))


def lookup_card() -> tuple[str, dict]:
    return ("🔎 <b>Tra cứu đơn</b>\n\nGửi mã đơn vào ô chat, ví dụ <code>TT123456</code>.\n"
            "Bot chỉ hiện đơn thuộc tài khoản Telegram này.",
            keyboard([button("📦 10 đơn gần nhất", "ord:mine")], [BACK]))


def verify_here(chat_id: str, username: str, first_name: str) -> None:
    """Create the account for the sender of this update, or do nothing when it exists already."""
    from services.auth_session import upsert_auth_user
    from services.telegram_auth import AuthIdentity

    with lumi_settings.new_session() as db:
        if auth.find_owner(db, chat_id) is not None:
            return
        upsert_auth_user(db, AuthIdentity(provider="telegram", external_id=chat_id,
                                          display_name=first_name or (f"@{username}" if username else "")))
        try:
            db.commit()  # The hook opens the pet and sends the welcome card.
        except IntegrityError:
            db.rollback()  # A second tap was faster.


def _sync_menu(chat_id: str, user_id: str) -> bool:
    row_id = lumi_points.run(lambda db: outbox.put(db, "menu_on", user_id, chat_id))
    return outbox.deliver([row_id]) == 1


def invite(chat_id: str, code: str) -> None:
    """``/start lumi_<code>`` from this verified sender. The gift comes when their pet is created."""
    from services.lumi import referral

    try:
        outcome = referral.invite(chat_id, code)
        if outcome != "recorded":
            logger.info("lumi_invite_refused reason=%s", outcome)
    except Exception:
        logger.exception("lumi_invite_failed")


def handle(data: str, chat_id: str, username: str = "", first_name: str = "") -> tuple[str, dict]:
    """The card for one button of this section."""
    action, _, value = data.partition(":")[2].partition(":")
    if data == "ord:find":
        return lookup_card()
    if action == "web":
        return web_card()
    note = ""
    if action == "new":
        verify_here(chat_id, username, first_name)
        note = "🎉 Xác minh thành công."
    with lumi_settings.new_session() as db:
        user, why = _access(db, chat_id)
        if user is None:
            owner = auth.find_owner(db, chat_id) if why != "locked" and action in ("new", "link") else None
            return link_card(db, owner, note, lumi_open=False) if owner else denied_card(why)
        user_id = user.id
        if action not in ("menu", "sync"):
            view = {"me": account_card, "open": lumi_card}.get(action)
            if view:
                return view(db, user)
            if action == "pts":
                return history_card(db, user, value)
            return link_card(db, user, note)
    if action == "menu":
        note = ("✅ Đã đồng bộ. Nút LUMI nằm cạnh ô nhập tin." if _sync_menu(chat_id, user_id)
                else "⚠️ Telegram chưa nhận. Bot sẽ tự thử lại, bạn vẫn mở LUMI được bằng nút trong thẻ này.")
    else:
        from services.lumi.links import continue_sync
        continue_sync(user_id, seconds=6)
    with lumi_settings.new_session() as db:
        user = db.get(models.AuthUser, user_id)
        return link_card(db, user, note) if action == "menu" else account_card(db, user)


def order_note(order_id: str, chat_id: str) -> tuple[str, list[dict]]:
    """Points line and LUMI row for an order message. Empty whenever anything is off or fails."""
    if not (enabled() and lumi_settings.points_enabled()):
        return "", []
    try:
        with lumi_settings.new_session() as db:
            user, _ = _access(db, chat_id)
            facts = staff.explain_order(db, order_id) if user is not None else None
        if not facts or facts["owner"] != user.id or facts["recorded"] <= 0:
            return "", []
        return f"\n⭐ LUMI nhận được <b>{points(facts['recorded'], signed=True)}</b> từ đơn này.", cards.open_row()
    except Exception:
        logger.exception("lumi_order_note_failed")
        return "", []


def group_link(bot_username: str) -> str:
    return f"https://t.me/{bot_username}?start=lumi"
