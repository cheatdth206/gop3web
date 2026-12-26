"""LUMI and points inside the staff bot. Reads and writes go through the same services as /admin/lumi."""
from __future__ import annotations

import hashlib
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text as sql

import models
import models_lumi
from services.lumi import catalog, gifts, health, liveops, outbox, pets, points, settings as lumi_settings, staff
from services.telegram_cards import bar, button, code, esc, keyboard, points as fmt_points, vnd, when

logger = logging.getLogger("services.telegram_admin_lumi")

HOME_ROW = [button("« LUMI", "lm:home"), button("🏠 Menu", "m:home")]
LEDGER_PAGE = 8
FIND_FORM = "🔎 <b>Tìm khách</b>\nTrả lời tin này bằng mã đơn, số điện thoại, email hoặc ID Telegram:"
_ADJUST = re.compile(r"([+-]?\d{1,6})\s*\|?\s*(\S.*)", re.S)


def ready() -> bool:
    return lumi_settings.pet_enabled() or models_lumi.tables_exist()


def _off() -> tuple[str, dict]:
    return ("🌟 <b>LUMI-DTH đang tắt</b>\nBật <code>FEATURE_LUMI_PET</code> trên máy chủ rồi mở lại mục này.",
            keyboard([button("🏠 Menu", "m:home")]))


def render(data: str) -> tuple[str, dict]:
    """Every read-only card of this section by its button."""
    if not ready():
        return _off()
    _, kind, value = (data + "::").split(":")[:3]
    with lumi_settings.new_session() as db:
        if kind == "c":
            return customer(db, db.get(models.AuthUser, value))
        if kind == "t":
            return customer(db, db.query(models.AuthUser).filter(models.AuthUser.telegram_id == value).first())
        if kind == "led":
            return ledger(db, value, data.split(":")[3] if data.count(":") > 2 else "")
        if kind == "o":
            return order(db, value)
        if kind == "cases":
            return cases(db)
        if kind == "own":
            return owner_of_order(db, value)
        if kind == "ops":
            return operations(db)
        if kind == "gift":
            return gift_menu(db, value)
        return home(db)


def home(db) -> tuple[str, dict]:
    from services.telegram_bot import _resolve_public_base_url

    facts = staff.overview(db)
    switches = facts["switches"]
    names = {"pet": "thú cưng", "points": "điểm", "bots": "bot"}
    off = [names[key] for key, on in switches.items() if not on]
    lines = [
        "🌟 <b>LUMI-DTH: " + ("đang bật" if not off else f"đang tắt {', '.join(off)}") + "</b>",
        "",
        f"🐾 {facts['pets']} thú cưng, {facts['pets_active_7d']} được chăm trong 7 ngày",
        f"⭐ Khách đang giữ {fmt_points(facts['points_available'])}, đã tiêu {fmt_points(facts['points_spent'])}",
        f"💬 Hôm nay: {facts['ai_today']} câu do AI trả lời, {facts['fallback_today']} lời thoại có sẵn",
    ]
    todo = [text for count, text in (
        (facts["books_wrong"], f"{facts['books_wrong']} sổ điểm lệch số dư"),
        (facts["cases_open"], f"{facts['cases_open']} ca thiếu điểm"),
        (facts["messages_failed"], f"{facts['messages_failed']} thẻ chưa gửi được")) if count]
    lines += ["", "⚠️ Cần xem: " + "; ".join(todo) if todo else "✅ Không có việc tồn."]
    base = _resolve_public_base_url()
    return "\n".join(lines), keyboard(
        [button("🔎 Tìm khách & điểm", "lm:find")],
        [button("🐉 Vận hành hôm nay", "lm:ops"), button("🎁 Tặng quà", "lm:gift:all")],
        [button(f"Ca thiếu điểm ({facts['cases_open']})", "lm:cases")]
        + ([button(f"Gửi lại thẻ lỗi ({facts['messages_failed']})", "lm:retry")] if facts["messages_failed"] else []),
        [{"text": "🖥 Cấu hình trên web", "web_app": {"url": f"{base}/admin/lumi"}}] if base.startswith("https://") else None,
        [button("🩺 Kiểm tra nhanh", "y:hlth")],
        [button("🔄 Làm mới", "lm:home"), button("🏠 Menu", "m:home")])


def customer(db, user) -> tuple[str, dict]:
    from services.lumi import auth
    from services.telegram_admin_confirm import last_line

    if user is None:
        return "Không tìm thấy khách này.", keyboard([button("🔎 Tìm lại", "lm:find")], HOME_ROW)
    card = staff.customer_card(db, user)
    banned = bool(card["telegram_id"]) and auth.is_banned(db, card["telegram_id"])
    lines = [f"👤 <b>{esc(card['name'])}</b>: " + ("🔒 đang bị khóa" if banned else "🟢 hoạt động"), ""]
    lines.append(f"Telegram: {code(card['telegram_id'])} đã xác minh" if card["telegram_id"]
                 else "Telegram: chưa liên kết, nên chưa mở được LUMI")
    if user.phone:
        lines.append(f"Điện thoại: {code(user.phone)}")
    if user.email:
        lines.append(f"Email: {code(user.email)}")
    if card["has_pet"]:
        lines += [
            "",
            f"🌟 {esc(card['pet_name'])} cấp {card['level']} ({esc(card['title'])}), gọi khách là “{esc(card['nickname'])}”",
            f"⭐ Dùng được: <b>{fmt_points(card['balance'] - card['held'])}</b>"
            + (f", đang giữ {card['held']}" if card["held"] else "") + f", đã tiêu {card['spent']}",
            "📒 Sổ điểm khớp với số dư" if card["books_agree"]
            else f"⚠️ Sổ ghi {card['ledger_sum']}, số dư {card['balance']}. Cần kiểm tra trên web.",
            "🕒 Đơn cũ: " + (f"đồng bộ xong lúc {when(card['synced_at'])}" if card["synced_at"] else "đang đồng bộ dở"),
        ]
        lines += _adventure_lines(liveops.player(db, user.id))
    else:
        lines += ["", "🌟 Khách chưa mở LUMI. Điểm từ đơn cũ được cộng ở lần mở đầu tiên."]
    last = last_line(f"customer:{user.id}")
    if last:
        lines += ["", last]
    return "\n".join(lines), keyboard(
        [button("⭐ Cộng hoặc trừ điểm", f"lm:adj:{user.id}"), button("🎁 Tặng quà", f"lm:gift:{user.id}")]
        if card["has_pet"] else None,
        [button("📒 Sổ điểm", f"lm:led:{user.id}"), button("🔄 Đồng bộ đơn cũ", f"lm:syn:{user.id}")]
        if card["has_pet"] else None,
        [button("🔓 Mở khóa khách" if banned else "🔒 Khóa khách", f"sh:ban:{card['telegram_id']}"),
         button("👛 Ví bot", f"sh:usr:{card['telegram_id']}")] if card["telegram_id"] else None,
        HOME_ROW)


ELEMENTS = {"light": "Quang", "fire": "Hỏa", "thunder": "Lôi", "ice": "Băng", "dark": "Ám"}


def _adventure_lines(facts: dict | None) -> list[str]:
    if facts is None:
        return []
    weapon = facts["weapon"]
    power = f"{facts['power']:,}".replace(",", ".")
    return ["", f"⚔️ Lực chiến <b>{power}</b>, hệ {ELEMENTS[facts['element']]}",
            f"🗡 {esc(weapon['name'])} +{weapon['level']}, {weapon['star']}★" if weapon else "🗡 Chưa cầm vũ khí",
            f"✨ Hóa hình {facts['forms_count']}/{facts['forms_total']}, ải {facts['stage_best']}, tháp {facts['tower_best']}",
            f"🏆 {esc(facts['tier'])} ({facts['elo']}), thắng {facts['wins']}, thua {facts['losses']}",
            f"🆔 Mã LUMI: {code(facts['code'])}"]


def owner_of_order(db, order_id: str) -> tuple[str, dict]:
    """From an order card to the person behind it."""
    facts = staff.explain_order(db, order_id)
    if facts and facts["owner"]:
        return customer(db, db.get(models.AuthUser, facts["owner"]))
    return (f"👤 Đơn {code(order_id)} chưa gắn với tài khoản nào.\n\n"
            "Đơn của khách vãng lai chỉ có số điện thoại. Khi khách xác minh, đơn tự về đúng tài khoản.",
            keyboard([button("🔎 Tìm theo số khác", "lm:find")],
                     [button("« Chi tiết đơn", f"o:v:{order_id}"), button("🏠 Menu", "m:home")]))


# --- Live operations ------------------------------------------------------------------------------------------------

def _boss_line(boss: dict) -> str:
    if not boss["enabled"]:
        return "👹 Boss thế giới: đang tắt"
    if boss["open"]:
        return f"👹 Boss thế giới: <b>đang mở</b>, còn {boss['left_pct']}% máu, {boss['fighters']} khách tham chiến"
    return f"👹 Boss thế giới mở lúc {when(boss['starts_at'])}"


def operations(db) -> tuple[str, dict]:
    shop, game = liveops.shop_today(db), liveops.today(db)
    voucher, ai = game["voucher"], game["ai"]
    tokens = f"{ai['tokens']:,}".replace(",", ".")
    lines = [
        "🐉 <b>VẬN HÀNH HÔM NAY</b>", f"🕒 {when(models.now_gmt7())}", "━━━━━━━━━━━━",
        f"💰 Doanh thu: <b>{vnd(shop['revenue'])}</b>",
        f"📦 Đơn mới: <b>{shop['orders']}</b>, hoàn tất {shop['done']}, cần xử lý {shop['waiting']}", "━━━━━━━━━━━━",
        f"🐾 Đang nuôi: <b>{game['pets']}</b> khách, hôm nay chăm: {game['cared_today']}",
        f"⚔️ Vượt ải hôm nay: <b>{game['climbers']}</b> khách, {game['fights_total']} trận",
        _boss_line(game["boss"]),
        f"⭐ Điểm phát ra {game['points_in']}, khách tiêu {game['points_out']}", "━━━━━━━━━━━━",
        f"🤖 AI hôm nay: <b>{ai['calls']}</b> lượt, {tokens} token, {ai['failed']} lỗi",
        f"🎟 Voucher từ rương: {vnd(voucher['amount'])}/{vnd(voucher['daily_amount'])}" if voucher["enabled"]
        else "🎟 Voucher từ rương: đang tắt",
    ]
    if voucher["enabled"] and voucher["daily_amount"]:
        lines.append(f"      {bar(voucher['amount'] * 100 // voucher['daily_amount'])}")
    return "\n".join(lines), keyboard(
        [button("🎁 Tặng quà toàn server", "lm:gift:all")],
        [button("🔄 Làm mới", "lm:ops"), button("« LUMI", "lm:home")], [button("🏠 Menu", "m:home")])


def lumi_lines() -> list[str]:
    """Two short lines for the home and money screens. Never stands in their way."""
    if not lumi_settings.pet_enabled():
        return []
    try:
        with lumi_settings.new_session() as db:
            game = liveops.today(db)
    except Exception:
        logger.exception("staff_lumi_lines_failed")
        return []
    tokens = f"{game['ai']['tokens']:,}".replace(",", ".")
    return [f"🐾 LUMI: <b>{game['pets']}</b> khách nuôi, <b>{game['climbers']}</b> khách vượt ải hôm nay",
            f"🤖 Token AI hôm nay: <b>{tokens}</b> ({game['ai']['calls']} lượt)"]


# --- Presents ---------------------------------------------------------------------------------------------------------

GIFT_ICONS = {"egg": "🥚", "energy": "⚡", "forge": "⚒️", "event": "🎊"}
GIFT_DAYS = 7


def _preset_text(preset: str) -> str:
    _, items, amount = gifts.PRESETS[preset]
    parts = [f"{quantity:,} {catalog.ITEMS[item].name}".replace(",", ".") for item, quantity in items.items()]
    return ", ".join(parts + ([f"{amount} điểm"] if amount else []))


def gift_menu(db, target: str) -> tuple[str, dict]:
    everybody = target in ("", "all")
    user = None if everybody else db.get(models.AuthUser, target)
    if not everybody and (user is None or db.get(models_lumi.LumiPet, target) is None):
        return "Khách này chưa nuôi LUMI nên chưa nhận được quà.", keyboard(HOME_ROW)
    who = "all" if everybody else target
    lines = ["🎁 <b>Tặng quà LUMI</b>",
             "Người nhận: <b>" + ("toàn bộ khách đang nuôi LUMI" if everybody else esc(user.display_name or "Khách")) + "</b>", ""]
    lines += [f"{GIFT_ICONS[preset]} <b>{esc(gifts.PRESETS[preset][0])}</b>: {esc(_preset_text(preset))}"
              for preset in gifts.PRESETS]
    lines += ["", f"Quà vào hộp thư trong LUMI, mở được trong {GIFT_DAYS} ngày. Quà tùy chọn: tạo trên web /admin/lumi."]
    recent = [gift for gift in gifts.listing(db, 6) if gift["everybody"] is everybody]
    if everybody and recent:
        lines += ["", "🕒 Gần đây: " + "; ".join(f"{esc(gift['title'])} ({gift['opened']} khách đã mở)" for gift in recent[:3])]
    tiles = [button(f"{GIFT_ICONS[preset]} {gifts.PRESETS[preset][0]}", f"lm:gv:{preset}:{who}") for preset in gifts.PRESETS]
    return "\n".join(lines), keyboard(tiles, HOME_ROW if everybody else [button("« Hồ sơ khách", f"lm:c:{target}"),
                                                                        button("🏠 Menu", "m:home")])


def gift_summary(db, preset: str, target: str) -> tuple[str, str, str]:
    """Title, contents and effect for the confirmation."""
    if preset not in gifts.PRESETS:
        raise staff.StaffError("Không có gói quà này.")
    if target == "all":
        count = db.query(models_lumi.LumiPet).count()
        effect = f"<b>{count}</b> khách nhận quà trong hộp thư, khách mới trong {GIFT_DAYS} ngày tới cũng nhận được."
    else:
        effect = f"Khách mở quà trong hộp thư LUMI, trong {GIFT_DAYS} ngày."
    return f"Tặng {gifts.PRESETS[preset][0]}", f"Quà: <b>{esc(_preset_text(preset))}</b>", effect


def give(value: str, intent_token: str, actor: str) -> tuple[bool, str]:
    """The operation key comes from the one-time confirmation, so a repeated delivery sends one present."""
    preset, _, target = value.partition(":")
    if preset not in gifts.PRESETS or not intent_token:
        return False, "Chưa gửi được quà. Mở lại mục Tặng quà."
    title, items, amount = gifts.PRESETS[preset]
    key = "tg_" + hashlib.sha256(f"gift:{intent_token}".encode()).hexdigest()[:40]
    try:
        gifts.create(key, user_id=None if target == "all" else target, title=title, text="Quà từ đội ngũ DTHub",
                     items=[[code, quantity] for code, quantity in items.items()], amount=amount, days=GIFT_DAYS, actor=actor)
    except pets.ActionError as exc:
        return False, exc.message
    return True, f"Đã gửi {title} vào hộp thư " + ("của toàn bộ khách." if target == "all" else "của khách.")


def after_gift(value: str) -> str:
    target = value.partition(":")[2]
    return "lm:gift:all" if target == "all" else f"lm:c:{target}"


def ledger(db, user_id: str, before: str) -> tuple[str, dict]:
    rows = staff.ledger(db, user_id=user_id, before=int(before) if before.isdigit() else None, limit=LEDGER_PAGE + 1)
    lines = ["📒 <b>Sổ điểm</b>" + (", trang cũ hơn" if before else ", mới nhất trước"), ""]
    for row in rows[:LEDGER_PAGE]:
        about = f" {code(row['order_id'])}" if row["order_id"] else ""
        lines.append(f"<b>{fmt_points(row['points'], signed=True)}</b>: {esc(row['label'])}{about}")
        lines.append(f"      {when(row['at'])}, còn {row['balance_after']}"
                     + (f", {esc(row['note'][:80])}" if row["note"] else ""))
    if not rows:
        lines.append("Chưa có dòng nào.")
    older = [button("Cũ hơn »", f"lm:led:{user_id}:{rows[LEDGER_PAGE - 1]['id']}")] if len(rows) > LEDGER_PAGE else None
    return "\n".join(lines), keyboard(older, [button("« Hồ sơ khách", f"lm:c:{user_id}"), button("🏠 Menu", "m:home")])


def order(db, order_id: str) -> tuple[str, dict]:
    facts = staff.explain_order(db, order_id)
    if facts is None:
        return f"Không tìm thấy đơn {code(order_id)}.", keyboard(HOME_ROW)
    lines = [
        f"⭐ <b>Điểm của đơn</b> {code(facts['order_id'])}", "",
        f"Đúng ra: <b>{fmt_points(facts['expected'])}</b>, sổ đã ghi: <b>{fmt_points(facts['recorded'])}</b>",
        f"Giá trị tính điểm: {int(facts['eligible_vnd'] or 0):,}đ, {facts['rate']} điểm cho mỗi 1.000đ".replace(",", ".", 1),
        "", esc(facts["why"]),
    ]
    return "\n".join(lines), keyboard(
        [button("👤 Hồ sơ khách", f"lm:c:{facts['owner']}")] if facts["owner"] else None,
        [button("« Chi tiết đơn", f"o:v:{facts['order_id']}"), button("🏠 Menu", "m:home")])


def cases(db) -> tuple[str, dict]:
    found = staff.open_cases(db, limit=8)
    lines = ["⚠️ <b>Ca thiếu điểm</b>", "",
             "Đơn đã hoàn tiền nhưng khách tiêu điểm trước đó. Điểm mới của khách tự bù dần.", ""]
    lines += [f"• {code(case['order_id'])}: thiếu {fmt_points(case['missing'])}, {when(case['at'])}" for case in found]
    if not found:
        lines[-1:] = ["", "✅ Không có ca nào đang mở."]
    return "\n".join(lines), keyboard(*[[button(f"👤 Khách của {case['order_id']}"[:40], f"lm:c:{case['user_id']}")]
                                        for case in found], HOME_ROW)


def points_line(order_id: str) -> str:
    """One line for the order cards. Empty when points are off or the lookup fails: the card must still go out."""
    if not lumi_settings.points_enabled():
        return ""
    try:
        with lumi_settings.new_session() as db:
            facts = staff.explain_order(db, order_id)
    except Exception:
        logger.exception("staff_points_line_failed")
        return ""
    if facts is None:
        return ""
    if facts["recorded"] and facts["recorded"] == facts["expected"]:
        return f"⭐ Điểm LUMI: <b>{fmt_points(facts['recorded'], signed=True)}</b> đã ghi cho khách"
    return f"⭐ Điểm LUMI: {esc(facts['why'])}"


# --- Actions -------------------------------------------------------------------------------------------------------

def find(query: str, gift: bool = False) -> tuple[str, dict]:
    if not ready():
        return _off()
    with lumi_settings.new_session() as db:
        found = staff.find_customers(db, query)
        if len(found) == 1:
            return gift_menu(db, found[0].id) if gift else customer(db, found[0])
        rows = [[button(f"👤 {user.display_name or user.id}"[:40], f"lm:{'gift' if gift else 'c'}:{user.id}")] for user in found]
    if not found:
        return ("🔎 Không có khách nào khớp.\nKiểm tra lại mã đơn, số điện thoại, email hoặc ID Telegram.",
                keyboard([button("🔎 Tìm lại", "lm:find")], HOME_ROW))
    return f"🔎 Có {len(found)} khách khớp. Chọn một người:", keyboard(*rows, HOME_ROW)


def adjust_form(user_id: str, problem: str = "") -> str:
    return (f"⚠️ {esc(problem)}\n\n" if problem else "") + (
        "⭐ <b>Cộng hoặc trừ điểm</b>\nTrả lời tin này bằng số điểm rồi tới lý do. Lý do được ghi vào sổ.\n"
        "Ví dụ: <code>+50 Bù lỗi đơn CS12AB34</code> hoặc <code>-20 Cộng nhầm hôm qua</code>")


def parse_adjust(text: str) -> tuple[int, str]:
    match = _ADJUST.fullmatch(str(text or "").strip())
    if not match or not int(match[1]):
        raise staff.StaffError("Chưa đọc được số điểm và lý do.")
    reason = re.sub(r"\s+", " ", match[2]).strip()
    if not 5 <= len(reason) <= 200:
        raise staff.StaffError("Lý do cần từ 5 đến 200 ký tự.")
    return int(match[1]), reason


def adjust_summary(user_id: str, text: str) -> tuple[str, str, str]:
    """Title, reason line and effect of a typed adjustment, for its confirmation."""
    amount, reason = parse_adjust(text)
    with lumi_settings.new_session() as db:
        pet = db.get(models_lumi.LumiPet, user_id)
        left = (pet.points_balance - pet.points_held if pet else 0) + amount
    effect = (f"Khách dùng được <b>{fmt_points(left)}</b> sau khi xác nhận." if left >= 0
              else "⚠️ Khách không đủ điểm để trừ, thao tác này sẽ bị từ chối.")
    return f"{'Cộng' if amount > 0 else 'Trừ'} {abs(amount)} điểm", f"Lý do: {esc(reason)}", effect


def adjust(user_id: str, text: str, intent_token: str, actor: str) -> tuple[bool, str]:
    """The key comes from the one-time confirmation, so a repeated delivery books nothing twice."""
    key = "tg_" + hashlib.sha256(intent_token.encode()).hexdigest()[:40]
    try:
        amount, reason = parse_adjust(text)
        result = staff.adjust(user_id, amount, reason, key, actor)
    except staff.StaffError as exc:
        return False, str(exc)
    return True, f"Đã {'cộng' if amount > 0 else 'trừ'} {abs(amount)} điểm. Số dư mới: {result['balance']}."


def sync(user_id: str) -> tuple[bool, str]:
    try:
        with lumi_settings.new_session() as db:
            confirm = staff.preview_sync(db, user_id).get("confirm")
        result = staff.run_sync(user_id, confirm)
    except staff.StaffError as exc:
        return False, str(exc)
    more = "" if result["finished"] else " Còn đơn chưa xét, bấm đồng bộ lần nữa để tiếp tục."
    return True, f"Đã ghi thêm {result['points']} điểm.{more}"


def retry_messages() -> tuple[bool, str]:
    rows = points.run(lambda db: outbox.revive_failed(db))
    sent = outbox.deliver(rows)
    return sent == len(rows), f"Đã gửi {sent}/{len(rows)} thẻ."


# --- Quick system check ------------------------------------------------------------------------------------------------

ADVICE = {
    "no_bot_token": "Chưa có token. Thêm biến môi trường của bot rồi triển khai lại.",
    "bad_bot_token": "Token sai hoặc đã thu hồi. Lấy token mới ở BotFather.",
    "telegram_down": "Không kết nối được Telegram. Thử lại sau vài phút.",
    "webhook_missing": "Webhook chưa trỏ về web. Bấm đồng bộ webhook trong trang quản trị.",
    "webhook_error": "Telegram gọi web bị lỗi. Xem chi tiết lỗi bên trên.",
    "database": "Không truy vấn được cơ sở dữ liệu. Kiểm tra Neon.",
}


def _check_bot(which: str) -> dict:
    """Ask Telegram about one bot. Reads only; the webhook is never changed from here."""
    from services.telegram_admin_bot import _get_bot_token, tg_api_call
    from services.telegram_customer_service import _call_telegram_bot_method_with_retry, _get_customer_bot_token

    started = time.perf_counter()
    if which == "admin":
        token = _get_bot_token()
        body = tg_api_call("getWebhookInfo", timeout=3) if token else {}
        ok, status = bool(body.get("ok")), int(body.get("error_code") or 0)
    else:
        token = _get_customer_bot_token()
        ok, status, body, _ = (_call_telegram_bot_method_with_retry(
            token, "getWebhookInfo", use_get=True, timeout=3.0, retry_after_limit=0) if token else (False, 0, {}, ""))
    latency = int((time.perf_counter() - started) * 1000)
    info = body.get("result") if isinstance(body.get("result"), dict) else {}
    recent_error = int(info.get("last_error_date") or 0) > time.time() - 3600
    problem = ("no_bot_token" if not token else "bad_bot_token" if status == 401 else "telegram_down" if not ok
               else "webhook_missing" if not info.get("url") else "webhook_error" if recent_error else "")
    detail = [f"{int(info.get('pending_update_count') or 0)} tin đang chờ"] if ok else []
    if recent_error:
        detail.append(str(info.get("last_error_message") or "")[:120])
    return {"problem": problem, "latency": latency if token else None, "detail": ", ".join(detail)}


def _check_database() -> dict:
    started = time.perf_counter()
    try:
        with lumi_settings.new_session() as db:
            db.execute(sql("SELECT 1"))
        return {"problem": "", "latency": int((time.perf_counter() - started) * 1000), "detail": ""}
    except Exception:
        logger.exception("staff_check_database_failed")
        return {"problem": "database", "latency": None, "detail": ""}


def _history(name: str, checked: dict | None = None) -> dict:
    """Store the measurement when the table exists, then read the last good and bad moments."""
    if not ready():
        return {}
    if checked is not None:
        health.record(name, checked["problem"], checked["latency"])
    with lumi_settings.new_session() as db:
        return health.public(health.get(db, name))


def _part(name: str, state: str, first: str, facts: dict, advice: str = "", detail: str = "") -> list[str]:
    lines = [f"{ {'ok': '🟢', 'error': '🔴'}.get(state, '⚪') } <b>{name}</b>: {first}"]
    if detail:
        lines.append(f"      {esc(detail)}")
    if facts.get("last_ok_at"):
        lines.append(f"      Tốt gần nhất: {when(facts['last_ok_at'])}")
    if facts.get("last_error_at"):
        lines.append(f"      Lỗi gần nhất: {when(facts['last_error_at'])}")
    if state == "error" and advice:
        lines.append(f"      👉 {esc(advice)}")
    return lines


def system_check() -> str:
    """Measures both bots and the database now; points and AI show their last real run."""
    with ThreadPoolExecutor(2) as pool:
        bots = dict(zip(("admin", "customer"), pool.map(_check_bot, ("admin", "customer"))))
    database = _check_database()
    lines = ["🩺 <b>Kiểm tra nhanh hệ thống</b>", ""]
    for name, key, checked in (("Bot Admin", "bot_admin", bots["admin"]), ("Bot Khách", "bot_customer", bots["customer"]),
                               ("Cơ sở dữ liệu", "database", database)):
        good = not checked["problem"]
        facts = {} if database["problem"] else _history(key, checked)
        first = f"hoạt động, {checked['latency']} ms" if good else "đang lỗi"
        lines += _part(name, "ok" if good else "error", first, facts, ADVICE.get(checked["problem"], ""), checked["detail"])
    if not database["problem"]:
        for name, key in (("Đồng bộ điểm", "points_sync"), ("AI LUMI", health.AI)):
            facts = _history(key) or {"state": "unchecked"}
            first = {"ok": f"lần chạy gần nhất tốt, {facts.get('latency_ms')} ms", "error": "đang lỗi"}.get(
                facts["state"], "Chưa kiểm tra")
            advice = (facts.get("message", "") if key == health.AI
                      else "Mở LUMI → Tìm khách → Đồng bộ đơn cũ để chạy lại, rồi xem nhật ký máy chủ.")
            lines += _part(name, facts["state"], first, facts, advice)
    return "\n".join(lines)
