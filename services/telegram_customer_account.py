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
from models_lumi import LumiHero, LumiOutbox, LumiPet
from services.lumi import (auth, cards, care, clock, gifts, hero, idle, outbox, points as lumi_points, profile,
                           rules, settings as lumi_settings, staff)
from services.telegram_cards import bar, button, code, esc, keyboard, points, vnd, when

logger = logging.getLogger("services.telegram_customer_account")

HISTORY_PAGE = 8
GROUP_COMMANDS = ("/start", "/menu", "/lumi", "/diem", "/don")
LABELS = {
    "vi": ("📦 Tra cứu đơn hàng", "💎 Điểm & Hạng VIP", "🔐 Xác minh tài khoản", "💬 Hỗ trợ 24/7", "🐉 Vũ Trụ Pet 4D"),
    "en": ("📦 Track orders", "💎 Points & VIP", "🔐 Verify account", "💬 Support 24/7", "🐉 Pet Universe 4D"),
    "zh": ("📦 查询订单", "💎 积分与VIP", "🔐 验证账户", "💬 24/7 客服", "🐉 4D 宠物宇宙"),
}
RULE = cards.RULE
BACK = button("« Quay lại", "shop:home")

_current = threading.local()  # The private chat whose update this thread handles.


def enabled() -> bool:
    return lumi_settings.bots_enabled()


def bot_commands() -> list[dict]:
    if not enabled():
        return []
    return [{"command": "lumi", "description": "Mở Vũ Trụ Pet LUMI-DTH 4D"},
            {"command": "diem", "description": "Điểm năng lượng & hạng VIP"}]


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
    find, account, link, support, universe = LABELS.get(lang, LABELS["vi"])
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
        rows.insert(0, cards.open_row(universe))
    elif why == "not_verified":
        rows.insert(0, [button(universe, "lumi:open")])
    return rows


def _vouchers_on(db) -> bool:
    return lumi_settings.load(db)["voucher"]["enabled"]


def verify_card(vouchers: bool = False) -> tuple[str, dict]:
    """What waits behind the door, and the two steps to open it."""
    prize = "săn rương có voucher DTHub thật" if vouchers else "săn rương báu và đá rèn"
    return "\n".join([
        "🐉 <b>VŨ TRỤ PET LUMI-DTH 4D</b>", RULE,
        "🥚 Nuôi thú cưng 3D biết đói, biết buồn ngủ, biết trò chuyện",
        "✨ Sưu tầm <b>100 hóa hình</b> và 6 hệ vũ khí",
        f"⚔️ Vượt ải, đánh Boss, {prize}",
        "🛍 Mỗi đơn hàng hoàn tất tự thành Điểm Năng Lượng", RULE,
        "🔐 <b>Chỉ dành cho khách đã xác minh</b>",
        "<b>Bước 1.</b> Bạn đã có tài khoản DTHub trên web chưa? Chọn bên dưới.",
        "<b>Bước 2.</b> Nhận quà tân thủ và điểm từ các đơn cũ.",
    ]), keyboard([button("✅ Chưa có, xác minh Telegram này", "acc:new")],
                 [button("🌐 Đã có tài khoản web", "acc:web")], [BACK])


def web_card() -> tuple[str, dict]:
    from services.telegram_customer_service import _resolve_public_base_url

    return "\n".join([
        "🌐 <b>Liên kết với tài khoản web</b>", RULE,
        "<b>Bước 1.</b> Mở trang Tài khoản và đăng nhập.",
        "<b>Bước 2.</b> Bấm <b>Liên kết Telegram</b>, bot gửi mã ngay trong chat này.",
        "<b>Bước 3.</b> Nhập mã trên web rồi quay lại bấm <b>Tôi đã liên kết xong</b>.", "",
        "<i>Mã hết hạn hoặc nhập sai? Bấm Liên kết Telegram lần nữa để lấy mã mới.</i>",
    ]), keyboard([{"text": "🌐 Mở trang Tài khoản", "url": f"{_resolve_public_base_url()}/tai-khoan"}],
                 [button("🔄 Tôi đã liên kết xong", "acc:link")], [button("« Quay lại", "acc:link"), button("🏠 Menu", "shop:home")])


def denied_card(why: str, vouchers: bool = False) -> tuple[str, dict]:
    if why == "not_verified":
        return verify_card(vouchers)
    return f"🌙 {esc(auth.MESSAGES[why])}", keyboard([button("💬 Hỗ trợ 24/7", "menu:support")], [BACK])


def link_card(db, user, note: str = "", lumi_open: bool = True) -> tuple[str, dict]:
    menu = db.query(LumiOutbox).filter(LumiOutbox.chat_id == user.telegram_id,
                                       LumiOutbox.kind.in_(("menu_on", "menu_off"))).first()
    ready = menu is not None and menu.kind == "menu_on" and menu.status == "sent"
    lines = [
        "🔐 <b>Đã xác minh Telegram</b>", RULE,
        f"👤 Tài khoản: <b>{esc(user.display_name or 'Khách hàng')}</b>",
        f"🆔 Telegram: {code(user.telegram_id)}",
        f"✉️ Email: {esc(_mask(user.email)) if user.email else 'chưa liên kết'}",
    ]
    if lumi_open:
        lines.append("🌟 Nút LUMI cạnh ô nhập tin: " + ("đã bật" if ready else "chưa đồng bộ, bấm nút bên dưới"))
    if note:
        lines.insert(0, f"{esc(note)}\n")
    return "\n".join(lines), keyboard(
        cards.open_row() if lumi_open else None,
        [button("🔄 Đồng bộ lại nút LUMI", "acc:menu")] if lumi_open else None,
        [button("🌐 Thêm hoặc hủy liên kết", "acc:web")] if not user.email else None, [BACK])


def _mask(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:2]}***@{domain}"


def _vip_lines(user) -> list[str]:
    """The rank belongs to a phone number, so only a verified one shows it."""
    if not user.phone or not user.phone_verified_at:
        return ["💎 Hạng VIP: xác minh số điện thoại trên trang Tài khoản để hiện hạng"]
    try:
        info = models.get_vip_discount(phone=user.phone)
    except Exception:
        logger.exception("lumi_vip_card_failed")
        return []
    percent = int(info.get("discount_pct") or 0)
    lines = [f"💎 Hạng <b>{esc(info.get('current_tier_name') or 'Thành viên')}</b>" + (f", giảm {percent}%" if percent else "")]
    if info.get("next_tier_name") and int(info.get("amount_to_next_tier") or 0) > 0:
        lines.append(f"      {bar(int(info.get('progress_pct') or 0))}")
        lines.append(f"      Còn {vnd(info['amount_to_next_tier'])} để lên {esc(info['next_tier_name'])}")
    return lines


def account_card(db, user) -> tuple[str, dict]:
    pet = db.get(LumiPet, user.id)
    if pet is None:
        return ("\n".join(["💎 <b>Điểm & Hạng VIP</b>", RULE, *_vip_lines(user), "",
                           "LUMI chưa thức dậy. Mở LUMI một lần để nhận quà chào mừng và điểm từ đơn cũ."]),
                keyboard(cards.open_row(), [BACK]))
    facts = outbox.welcome_facts(db, user.id)
    level = rules.level_of(pet.exp)
    lines = [
        f"💎 <b>{points(facts['available'])}</b> dùng được", RULE, *_vip_lines(user), RULE,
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
    return "\n".join(lines), keyboard(older, [button("« Điểm & Hạng VIP", "acc:me"), button("🏠 Menu", "shop:home")])


def lumi_card(db, user, note: str = "") -> tuple[str, dict]:
    pet, row = db.get(LumiPet, user.id), db.get(LumiHero, user.id)
    if pet is None or row is None:
        return ("🐉 <b>VŨ TRỤ PET LUMI-DTH 4D</b>\n\nBấm nút bên dưới để gặp LUMI lần đầu.",
                keyboard(cards.open_row(), [button("💎 Điểm & Hạng VIP", "acc:me"), BACK]))
    now = clock.now()
    chest = idle.status(row, lumi_settings.load(db), now)
    presents = len(gifts.mailbox(db, user.id, now))
    extra = care.extra_of(db, user.id)
    stage = rules.STAGES[(extra.stage if extra else 1) - 1][1]
    lines = [f"🐉 <b>{esc(profile.name_of(profile.of(db, user.id)))} của {esc(pet.owner_nickname)}</b>", RULE,
             f"🧬 {esc(stage)}, cấp {rules.level_of(pet.exp)}",
             f"⚔️ Lực chiến: <b>{int(row.power):,}</b>".replace(",", "."),
             f"🗺 Ải cao nhất: <b>{row.stage_best}</b>, tháp tầng <b>{row.tower_best}</b>",
             f"🏆 Đấu trường: <b>{esc(hero.tier_of(row.elo)['name'])}</b> ({row.elo})",
             "🎒 Rương treo máy: " + ("<b>đã đầy, vào thu nhé</b>" if chest["full"] else f"{chest['minutes'] * 100 // chest['cap']}%")]
    if presents:
        lines.append(f"🎁 <b>{presents}</b> hộp quà đang chờ mở")
    lines.append(f"🆔 Mã LUMI: {code(row.code)}")
    if note:
        lines += ["", esc(note)]
    remind = button("🔕 Tắt nhắc mỗi ngày", "lumi:quiet") if row.reminder_on else button("🔔 Bật nhắc mỗi ngày", "lumi:remind")
    return "\n".join(lines), keyboard(cards.open_row(), [button("💎 Điểm & Hạng VIP", "acc:me"), remind], [BACK])


def visit_card(db, chat_id: str, visit: str) -> tuple[str, dict]:
    """``/start visit_<code>``: the way to a friend's home. Somebody unverified sees how to get in first."""
    user, why = _access(db, chat_id)
    if user is None:
        return denied_card(why, _vouchers_on(db))
    found = db.query(LumiHero, LumiPet).join(LumiPet, LumiPet.user_id == LumiHero.user_id).filter(
        LumiHero.code == visit).first()
    if found is None or found[0].user_id in hero.banned_ids(db):
        text, markup = lumi_card(db, user)
        return "Không tìm thấy LUMI này, có thể link đã cũ.\n\n" + text, markup
    row, pet = found
    return "\n".join([
        f"🏡 <b>Nhà của {esc(pet.owner_nickname)}</b>", RULE,
        f"🧬 {esc(profile.name_of(profile.of(db, pet.user_id)))} cấp {rules.level_of(pet.exp)}, lực chiến <b>{int(row.power):,}</b>".replace(",", "."),
        "Vào xoa đầu chúc phúc để cả hai cùng nhận quà, hoặc giao hữu một hiệp.",
    ]), keyboard(cards.open_row("🏡 Ghé thăm ngay", visit), [button("🐉 LUMI của tôi", "lumi:open"), BACK])


def lookup_card() -> tuple[str, dict]:
    return (f"📦 <b>Tra cứu đơn hàng</b>\n{RULE}\nGửi mã đơn vào ô chat, ví dụ <code>TT123456</code>.\n"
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
    if data in ("lumi:quiet", "lumi:remind"):
        return _set_reminder(chat_id, data == "lumi:remind")
    note = ""
    if action == "new":
        verify_here(chat_id, username, first_name)
        note = "🎉 Xác minh thành công."
    with lumi_settings.new_session() as db:
        user, why = _access(db, chat_id)
        if user is None:
            owner = auth.find_owner(db, chat_id) if why != "locked" and action in ("new", "link") else None
            return link_card(db, owner, note, lumi_open=False) if owner else denied_card(why, _vouchers_on(db))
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


def _set_reminder(chat_id: str, on: bool) -> tuple[str, dict]:
    with lumi_settings.new_session() as db:
        user, why = _access(db, chat_id)
        if user is None:
            return denied_card(why, _vouchers_on(db))
        user_id = user.id
        if db.get(LumiPet, user_id) is None:
            return lumi_card(db, user)
    hero.set_reminder(user_id, on)
    with lumi_settings.new_session() as db:
        return lumi_card(db, db.get(models.AuthUser, user_id),
                         "🔔 LUMI sẽ nhắc bạn tối đa một lần mỗi ngày." if on else "🔕 Đã tắt nhắc mỗi ngày.")


def visit(chat_id: str, visit_code: str) -> tuple[str, dict]:
    with lumi_settings.new_session() as db:
        return visit_card(db, chat_id, visit_code)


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
        gained = f"{facts['recorded']:,}".replace(",", ".")
        return (f"\n⚡ <b>Chiến thần LUMI của bạn vừa hấp thụ +{gained} Tinh Thạch Năng Lượng</b> từ đơn hàng mới và đang sẵn sàng "
                "càn quét ải tiếp theo!", cards.open_row())
    except Exception:
        logger.exception("lumi_order_note_failed")
        return "", []


def group_link(bot_username: str) -> str:
    return f"https://t.me/{bot_username}?start=lumi"
