"""Both Telegram bots through their real webhooks: cards, confirmations, verification (T01, T02, T09, T10)."""
import re
import threading

import pytest

import models
from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import BOT_TOKEN, add_order, add_user, again
from models_lumi import LumiLedger, LumiPet
from services import telegram_admin_confirm as confirm
from telegram_helpers import next_update_id

ADMIN, ADMIN_2, STRANGER = 900111222, 900111333, 900111444
ADMIN_TOKEN = "111222333:QA-not-a-real-admin-bot-token"
ADMIN_SECRET = "qa_admin_webhook_secret_0123456789"
CUSTOMER_SECRET = "qa_customer_webhook_secret_0123456789"
CUSTOMER = 555000111


class Bots:
    """Presses buttons and types messages; ``calls`` is what Telegram would have received."""

    def __init__(self, client):
        self.client, self.calls = client, []

    def update(self, bot, body, update_id=None):
        path, secret = (("/api/telegram/webhook", ADMIN_SECRET) if bot == "admin" else
                        ("/api/telegram/customer-webhook", CUSTOMER_SECRET))
        self.calls.clear()
        response = self.client.post(path, json={"update_id": update_id or next_update_id(), **body},
                                    headers={"X-Telegram-Bot-Api-Secret-Token": secret})
        assert response.status_code == 200, response.get_data(as_text=True)
        return response.get_json()

    def press(self, bot, who, data, chat=None, kind="private", update_id=None, message_id=70):
        return self.update(bot, {"callback_query": {
            "id": f"cb{next_update_id()}", "from": {"id": who, "first_name": "Minh An"}, "data": data,
            "message": {"message_id": message_id, "chat": {"id": chat or who, "type": kind}}}}, update_id)

    def say(self, bot, who, text, chat=None, kind="private", reply=None):
        message = {"message_id": 5, "from": {"id": who, "first_name": "Minh An"},
                   "chat": {"id": chat or who, "type": kind}, "text": text}
        if reply:
            message["reply_to_message"] = {"message_id": 4, "from": {"is_bot": True}, "text": reply}
        return self.update(bot, {"message": message})

    def of(self, *methods):
        return [payload for name, payload in self.calls if name in methods]

    @property
    def card(self):
        return self.of("sendMessage", "editMessageText")[-1]

    @property
    def text(self):
        return self.card["text"]

    def buttons(self, card=None):
        return [button for row in (card or self.card).get("reply_markup", {}).get("inline_keyboard", []) for button in row]

    def data(self, prefix, card=None):
        found = [b["callback_data"] for b in self.buttons(card) if b.get("callback_data", "").startswith(prefix)]
        assert found, (prefix, self.buttons(card))
        return found[0]

    def ask(self, who, data):
        """Press an action that needs a yes; returns the data of its yes and no buttons."""
        self.press("admin", who, data)
        return self.data("cf:y:"), self.data("cf:n:")


@pytest.fixture
def bots(lumi_db, now, staff_messages, monkeypatch):
    import app as app_mod
    import services.http_pool as pool
    import services.telegram_admin_bot as admin_bot
    import services.telegram_customer_service as customer_bot

    models.Base.metadata.create_all(models.engine)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", ADMIN_TOKEN)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", ADMIN_SECRET)
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", f"{ADMIN},{ADMIN_2}")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", CUSTOMER_SECRET)
    monkeypatch.setattr(app_mod, "load_config", lambda: {"telegram": {"chat_id": str(ADMIN)}})
    bots = Bots(app_mod.app.test_client())

    class Answer:
        status_code, content, text = 200, b"{}", "{}"

        def json(self):
            return {"ok": True, "result": {"message_id": 9000 + len(bots.calls)}}

    def post(url, json=None, **_):
        bots.calls.append((url.rsplit("/", 1)[1], dict(json or {})))
        return Answer()

    def admin_call(method, payload=None, files=None, timeout=8):
        bots.calls.append((method, dict(payload or {})))
        return Answer().json()

    def customer_call(token, method, payload=None, **_):
        assert token == BOT_TOKEN
        bots.calls.append((method, dict(payload or {})))
        return True, 200, Answer().json(), ""

    monkeypatch.setattr(pool, "pooled_post", post)
    monkeypatch.setattr(customer_bot, "pooled_post", post)
    monkeypatch.setattr(customer_bot._taps, "seconds", 0)  # Tests press faster than fingers; the lock has its own test.
    monkeypatch.setattr(admin_bot, "tg_api_call", admin_call)
    monkeypatch.setattr(customer_bot, "_call_telegram_bot_method_with_retry", customer_call)
    return bots


def status_of(order_id):
    models.SessionLocal.remove()
    return models.SessionLocal().get(models.Order, order_id).status


# --- Staff: one confirmation, one result ---------------------------------------------------------------------

def test_confirmation_shows_the_facts_and_runs_once(bots, lumi_db):
    add_order(lumi_db(), "MXQA0001", status="PENDING", paid=False)
    yes, no = bots.ask(ADMIN, "adm:cancel:MXQA0001")
    card = bots.of("editMessageText")[-1]
    assert card["message_id"] == 70  # On the card itself, not in a new message.
    assert "<code>MXQA0001</code>" in card["text"] and "25.000đ" in card["text"] and "Chờ thanh toán" in card["text"]
    assert status_of("MXQA0001") == "PENDING"

    bots.press("admin", ADMIN, yes)
    assert status_of("MXQA0001") == "CANCELLED"
    assert "Minh An" in bots.text and re.search(r"\d\d:\d\d • \d\d/\d\d/\d{4}", bots.text)

    bots.press("admin", ADMIN, yes)
    assert "đã dùng hoặc hết hạn" in bots.text and "<code>MXQA0001</code>" in bots.text


def test_cancel_changes_nothing_and_shows_the_order_again(bots, lumi_db):
    add_order(lumi_db(), "MXQA0002", status="PENDING", paid=False)
    yes, no = bots.ask(ADMIN, "adm:cancel:MXQA0002")
    bots.press("admin", ADMIN, no)
    assert "Đã hủy" in bots.text and "Chưa có gì thay đổi" in bots.text and "<code>MXQA0002</code>" in bots.text
    bots.press("admin", ADMIN, yes)
    assert status_of("MXQA0002") == "PENDING"


def test_confirmation_expires_and_belongs_to_one_admin(bots, lumi_db, monkeypatch):
    import services.telegram_admin_intents as intents

    add_order(lumi_db(), "MXQA0003", status="PENDING", paid=False)
    yes, _ = bots.ask(ADMIN, "adm:cancel:MXQA0003")
    bots.press("admin", ADMIN_2, yes)
    assert status_of("MXQA0003") == "PENDING"
    monkeypatch.setattr(intents, "INTENT_SECONDS", -1)
    late, _ = bots.ask(ADMIN, "adm:cancel:MXQA0003")
    bots.press("admin", ADMIN, late)
    assert status_of("MXQA0003") == "PENDING" and "hết hạn" in bots.text


def test_order_changed_meanwhile_needs_a_new_look(bots, lumi_db):
    add_order(lumi_db(), "MXQA0004", status="PENDING", paid=False)
    yes, _ = bots.ask(ADMIN, "adm:cancel:MXQA0004")
    db = models.SessionLocal()
    db.get(models.Order, "MXQA0004").amount = 99_000
    db.commit()
    bots.press("admin", ADMIN, yes)
    assert status_of("MXQA0004") == "PENDING"
    assert "Dữ liệu đã đổi" in bots.text and "99.000đ" in bots.text


def test_second_admin_sees_the_result_of_the_first(bots, lumi_db):
    add_order(lumi_db(), "MXQA0005", status="PENDING", paid=False)
    first, _ = bots.ask(ADMIN, "adm:cancel:MXQA0005")
    second, _ = bots.ask(ADMIN_2, "adm:cancel:MXQA0005")
    bots.press("admin", ADMIN, first)
    assert status_of("MXQA0005") == "CANCELLED"
    bots.press("admin", ADMIN_2, second)
    assert "Chưa thực hiện" in bots.text and "<code>MXQA0005</code>" in bots.text
    row = confirm.read("order:MXQA0005")
    assert row.revision == 1 and row.last_ok is True


def test_lease_lets_one_of_many_through(lumi_db):
    models.Base.metadata.create_all(models.engine)
    start, tokens = threading.Barrier(6), []

    def press():
        start.wait()
        tokens.append(confirm.begin("order:RACE", 0, "QA", "hủy"))
        models.SessionLocal.remove()

    threads = [threading.Thread(target=press) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    won = [token for token in tokens if token]
    assert len(tokens) == 6 and len(won) == 1
    confirm.release("order:RACE", won[0])  # Nothing happened: the same view stays valid.
    again_token = confirm.begin("order:RACE", 0, "QA", "hủy")
    assert again_token
    confirm.finish("order:RACE", again_token, True)
    assert confirm.begin("order:RACE", 0, "QA", "hủy") == ""
    assert confirm.begin("order:RACE", 1, "QA", "hủy")


def test_dead_action_gives_its_place_up(lumi_db, monkeypatch):
    models.Base.metadata.create_all(models.engine)
    assert confirm.begin("order:DEAD", 0, "QA", "hủy")
    assert not confirm.begin("order:DEAD", 0, "QA", "hủy")
    real = confirm.time.time
    monkeypatch.setattr(confirm.time, "time", lambda: real() + confirm.LEASE_SECONDS + 1)
    assert confirm.begin("order:DEAD", 0, "QA", "hủy")


def test_first_admin_keeps_the_ticket(bots, lumi_db):
    db = lumi_db()
    db.add(models.SupportTicket(ticket_code="QATK01", telegram_chat_id=str(CUSTOMER), subject="Đơn chậm", status="OPEN"))
    db.commit()
    bots.press("admin", ADMIN, "adm:tkt:QATK01")
    assert "QATK01" in bots.text and "Minh An" in bots.text
    bots.press("admin", ADMIN_2, "adm:tkt:QATK01")
    assert confirm.read("ticket:QATK01").holder_id == str(ADMIN)


@pytest.mark.parametrize("who, chat, kind", [(STRANGER, None, "private"), (ADMIN, -100555, "supergroup")])
def test_presses_without_the_right_are_answered_and_refused(bots, lumi_db, who, chat, kind):
    add_order(lumi_db(), "MXQA0006", status="PENDING", paid=False)
    bots.press("admin", who, "adm:cancel:MXQA0006", chat=chat, kind=kind)
    assert "Không có quyền" in bots.of("answerCallbackQuery")[0]["text"]
    assert not bots.of("sendMessage", "editMessageText") and status_of("MXQA0006") == "PENDING"


def test_group_alerts_carry_no_personal_data():
    from services.telegram_admin_cards import for_group

    text, markup = for_group(
        "Đơn <code>MXQA0007</code>\nKhách: <code>0912345678</code> an.nguyen@example.com @minhan\nIP 203.0.113.9",
        {"inline_keyboard": [[{"text": "Hủy", "callback_data": "adm:cancel:MXQA0007"}],
                             [{"text": "Chi tiết", "callback_data": "o:v:MXQA0007"}]]}, "qa_admin_bot")
    for secret in ("0912345678", "an.nguyen@example.com", "@minhan", "203.0.113.9"):
        assert secret not in text
    assert "MXQA0007" in text
    assert all("callback_data" not in b and b["url"] == "https://t.me/qa_admin_bot?start=o_MXQA0007"
               for row in markup["inline_keyboard"] for b in row)


# --- Staff: LUMI ----------------------------------------------------------------------------------------------

def test_staff_looks_up_where_points_come_from(bots, lumi_db):
    user = add_user(lumi_db())
    add_order(lumi_db(), "MXQA0010", user=user)
    bots.say("admin", ADMIN, "/lumi 555000111")
    assert "Nguyễn An" in bots.text or "555000111" in bots.text
    bots.press("admin", ADMIN, f"lm:led:{user.id}")
    assert "MXQA0010" in bots.text and "+" in bots.text
    bots.press("admin", ADMIN, "lm:o:MXQA0010")
    assert "MXQA0010" in bots.text and "điểm" in bots.text


def test_points_adjustment_asks_and_counts_once(bots, lumi_db):
    user = add_user(lumi_db())
    before = lumi_db().get(LumiPet, user.id).points_balance
    bots.press("admin", ADMIN, f"lm:adj:{user.id}")
    form = bots.of("sendMessage")[-1]["text"]
    bots.say("admin", ADMIN, "không phải số", reply=form)
    assert not any(b.get("callback_data", "").startswith("cf:y:") for b in bots.buttons())
    bots.say("admin", ADMIN, "+7 Bù đơn chậm", reply=form)
    yes = bots.data("cf:y:")
    assert "Cộng 7 điểm" in bots.text and f"{before + 7} điểm" in bots.text and "Bù đơn chậm" in bots.text
    for _ in range(2):
        bots.press("admin", ADMIN, yes)
    db, _ = again(user)
    assert db.get(LumiPet, user.id).points_balance == before + 7
    assert db.query(LumiLedger).filter_by(user_id=user.id, kind="staff_adjust").count() == 1


def test_quick_check_names_every_part_and_admits_what_was_not_measured(bots):
    bots.press("admin", ADMIN, "y:hlth")
    for part in ("Bot Admin", "Bot Khách", "Cơ sở dữ liệu", "Đồng bộ điểm", "AI LUMI"):
        assert part in bots.text, part
    assert re.search(r"Cơ sở dữ liệu</b>: hoạt động, \d+ ms", bots.text)
    assert re.search(r"AI LUMI</b>: Chưa kiểm tra", bots.text)
    assert "Webhook chưa trỏ về web" in bots.text  # What this fake Telegram answers.
    assert ADMIN_TOKEN not in bots.text and BOT_TOKEN not in bots.text


def test_order_card_leads_to_the_customer_and_the_pet(bots, lumi_db):
    user = add_user(lumi_db())
    add_order(lumi_db(), "MXQA0011", user=user)
    bots.press("customer", CUSTOMER, "lumi:open")
    bots.press("admin", ADMIN, "o:v:MXQA0011")
    assert "👤 Hồ sơ & Pet khách" in [b["text"] for b in bots.buttons()]
    bots.press("admin", ADMIN, bots.data("lm:own:"))
    assert "Nguyễn An" in bots.text and "Lực chiến" in bots.text and hero_code(user) in bots.text
    add_order(lumi_db(), "MXQA0012")
    bots.press("admin", ADMIN, "lm:own:MXQA0012")
    assert "chưa gắn với tài khoản" in bots.text


def test_button_under_a_group_alert_opens_the_order(bots, lumi_db):
    add_order(lumi_db(), "MXQA0013", user=add_user(lumi_db()))
    bots.say("admin", ADMIN, "/start o_MXQA0013")
    assert "MXQA0013" in bots.text and bots.data("o:rt:MXQA0013")


def test_operations_of_today(bots, lumi_db):
    add_user(lumi_db())
    bots.press("customer", CUSTOMER, "lumi:open")
    bots.say("admin", ADMIN, "/ops")
    for part in ("Doanh thu", "Đang nuôi: <b>1</b>", "Vượt ải hôm nay", "AI hôm nay", "Boss thế giới", "Voucher từ rương"):
        assert part in bots.text, part
    bots.press("admin", ADMIN, "m:home")
    assert "<b>1</b> khách nuôi" in bots.text
    bots.press("admin", ADMIN, "m:dash")
    assert "Token AI hôm nay" in bots.text and bots.data("lm:ops")


@pytest.mark.parametrize("everybody", [False, True])
def test_a_present_asks_first_and_is_sent_once(bots, lumi_db, everybody):
    from models_lumi import LumiGift
    from services.lumi import gifts

    user = add_user(lumi_db())
    bots.press("customer", CUSTOMER, "lumi:open")
    bots.say("admin", ADMIN, "/qua" if everybody else f"/qua {CUSTOMER}")
    yes, no = bots.ask(ADMIN, bots.data("lm:gv:egg:"))
    assert "Trứng Sao 4D" in bots.text and ("toàn bộ khách" in bots.text) is everybody
    bots.press("admin", ADMIN, no)
    assert "Đã hủy" in bots.text and lumi_db().query(LumiGift).count() == 0
    yes, _ = bots.ask(ADMIN, bots.data("lm:gv:egg:") if everybody else f"lm:gv:egg:{user.id}")
    bots.press("admin", ADMIN, yes)
    assert "Đã gửi" in bots.text and str(ADMIN) in bots.text, "who did it and when stays on the card"
    bots.press("admin", ADMIN, yes)
    db = lumi_db()
    assert db.query(LumiGift).count() == 1
    assert [gift["everybody"] for gift in gifts.mailbox(db, user.id)] == [everybody]
    bots.press("customer", CUSTOMER, "lumi:open")
    assert "<b>1</b> hộp quà" in bots.text


# --- Every press is answered first -----------------------------------------------------------------------------

@pytest.mark.parametrize("bot, who, data", [
    ("admin", ADMIN, "m:home"), ("admin", STRANGER, "m:home"), ("admin", ADMIN, "cf:y:khong-co"),
    ("customer", CUSTOMER, "shop:home"), ("customer", CUSTOMER, "acc:me"), ("customer", CUSTOMER, "nut:cu:roi")])
def test_answer_comes_before_everything_else(bots, bot, who, data):
    bots.press(bot, who, data)
    assert bots.calls[0][0] == "answerCallbackQuery"
    assert len(bots.of("answerCallbackQuery")) == 1


@pytest.mark.parametrize("bot, who", [("admin", ADMIN), ("customer", CUSTOMER)])
def test_repeated_update_is_answered_and_not_run_again(bots, bot, who):
    same = next_update_id()
    bots.press(bot, who, "m:home" if bot == "admin" else "shop:home", update_id=same)
    assert bots.of("editMessageText")
    result = bots.press(bot, who, "m:home" if bot == "admin" else "shop:home", update_id=same)
    assert result["duplicate"] is True
    assert [name for name, _ in bots.calls] == ["answerCallbackQuery"]


def test_failing_action_says_so_on_the_card(bots, monkeypatch):
    import services.telegram_admin_bot as admin_bot
    from services import telegram_customer_account as account

    def broken(*_a, **_k):
        raise RuntimeError("QA")

    monkeypatch.setattr(admin_bot, "_render_home_screen", broken)
    bots.press("admin", ADMIN, "m:home")
    assert bots.calls[0][0] == "answerCallbackQuery" and bots.of("sendMessage", "editMessageText")
    monkeypatch.setattr(account, "handle", broken)
    bots.press("customer", CUSTOMER, "acc:me")
    assert "trục trặc" in bots.text and bots.data("menu:new")


# --- Customers ------------------------------------------------------------------------------------------------

def menu_button(bots):
    return [payload for payload in bots.of("setChatMenuButton")]


def test_customer_verifies_in_the_bot(bots, lumi_db):
    bots.say("customer", CUSTOMER, "/start")
    first = bots.buttons()[0]
    assert first["text"] == "🐉 Vũ Trụ Pet 4D"
    bots.press("customer", CUSTOMER, first["callback_data"])
    assert "đã xác minh" in bots.text and "100 hóa hình" in bots.text and bots.data("acc:web")
    assert "voucher" not in bots.text, "no voucher is promised while the shop gives none"
    bots.press("customer", CUSTOMER, bots.data("acc:new"))

    welcome = [p for p in bots.of("sendMessage") if "Xác minh thành công" in p["text"]]
    assert len(welcome) == 1
    opening = [b for b in bots.buttons(welcome[0]) if "web_app" in b]
    assert opening[0]["web_app"]["url"] == "https://dth206.vercel.app/lumi" and "LUMI-DTH 4D" in opening[0]["text"]
    assert [p["chat_id"] for p in menu_button(bots)] == [CUSTOMER]
    assert menu_button(bots)[0]["menu_button"]["type"] == "web_app"

    db = lumi_db()
    user = db.query(models.AuthUser).filter_by(telegram_id=str(CUSTOMER)).one()
    assert db.query(LumiLedger).filter_by(user_id=user.id, kind="welcome_bonus").count() == 1

    bots.press("customer", CUSTOMER, "acc:new")  # An old card pressed again.
    assert not [p for p in bots.of("sendMessage") if "Xác minh thành công" in p["text"]]
    bots.press("customer", CUSTOMER, "shop:home")
    assert "web_app" in bots.buttons()[0]


def test_menu_has_the_required_rows(bots, lumi_db):
    add_user(lumi_db())
    bots.say("customer", CUSTOMER, "/start")
    rows = bots.card["reply_markup"]["inline_keyboard"]
    assert [[b["text"] for b in row] for row in rows[:3]] == [
        ["🐉 Vũ Trụ Pet 4D"], ["📦 Tra cứu đơn hàng", "💎 Điểm & Hạng VIP"],
        ["🔐 Xác minh tài khoản", "💬 Hỗ trợ 24/7"]]
    for data in ("ord:find", "acc:me", "acc:link", "menu:support"):
        bots.press("customer", CUSTOMER, data)
        card = bots.of("editMessageText")[-1]
        assert any(b.get("callback_data") in ("shop:home", "menu:cancel") for b in bots.buttons(card)), data


def test_account_and_history_cards(bots, lumi_db):
    user = add_user(lumi_db())
    for number in range(9):
        add_order(lumi_db(), f"MXQA01{number:02}", user=user)
    bots.press("customer", CUSTOMER, "acc:me")
    assert "dùng được" in bots.text and "Điểm từ đơn hàng" in bots.text
    bots.press("customer", CUSTOMER, "acc:pts")
    assert "MXQA0108" in bots.text and "MXQA0100" not in bots.text
    bots.press("customer", CUSTOMER, bots.data("acc:pts:"))
    assert "MXQA0100" in bots.text


def test_typed_identity_proves_nothing(bots, lumi_db):
    add_user(lumi_db(), telegram_id="555000999", name="Người khác")
    for text in ("555000999", "@nguoikhac", "/lumi 555000999", "/diem 555000999"):
        bots.say("customer", CUSTOMER, text)
        assert "Người khác" not in bots.text and not any("web_app" in b for b in bots.buttons())
    assert lumi_db().query(models.AuthUser).filter_by(telegram_id=str(CUSTOMER)).count() == 0


def test_group_leads_to_the_private_chat(bots, lumi_db):
    add_user(lumi_db())
    bots.say("customer", CUSTOMER, "/lumi", chat=-100777, kind="supergroup")
    assert bots.card["chat_id"] == "-100777" and "Nguyễn" not in bots.text
    assert bots.buttons()[0]["url"].endswith("?start=lumi")
    bots.press("customer", CUSTOMER, "acc:me", chat=-100777, kind="supergroup")
    assert bots.of("answerCallbackQuery")[0]["url"].endswith("?start=lumi")
    assert not bots.of("sendMessage", "editMessageText")
    bots.say("customer", CUSTOMER, "xin chào cả nhóm", chat=-100777, kind="supergroup")
    assert not bots.calls
    bots.say("customer", CUSTOMER, "/start lumi")
    assert any("web_app" in b for b in bots.buttons())


def test_lock_and_unlock(bots, lumi_db):
    user = add_user(lumi_db())
    bots.say("customer", CUSTOMER, "/start")
    db = lumi_db()
    bots.calls.clear()
    db.query(models.TelegramWalletUser).filter_by(chat_id=str(CUSTOMER)).one().is_banned = True
    db.commit()
    assert menu_button(bots)[-1] == {"chat_id": CUSTOMER, "menu_button": {"type": "default"}}
    bots.press("customer", CUSTOMER, "acc:me")
    assert not any("web_app" in b for b in bots.buttons())
    db = lumi_db()
    bots.calls.clear()
    db.query(models.TelegramWalletUser).filter_by(chat_id=str(CUSTOMER)).one().is_banned = False
    db.commit()
    assert menu_button(bots)[-1]["menu_button"]["type"] == "web_app"
    assert lumi_db().get(LumiPet, user.id) is not None


def test_customer_can_sync_the_menu_again(bots, lumi_db, monkeypatch):
    import services.telegram_customer_service as customer_bot

    add_user(lumi_db())
    works = customer_bot._call_telegram_bot_method_with_retry
    monkeypatch.setattr(customer_bot, "_call_telegram_bot_method_with_retry", lambda token, method, payload=None, **k: (
        (False, 502, {}, "down") if method == "setChatMenuButton" else works(token, method, payload, **k)))
    bots.press("customer", CUSTOMER, "acc:menu")
    assert "tự thử lại" in bots.text
    monkeypatch.setattr(customer_bot, "_call_telegram_bot_method_with_retry", works)
    bots.press("customer", CUSTOMER, "acc:menu")
    assert "Đã đồng bộ" in bots.text and menu_button(bots)


def test_old_button_leads_back(bots):
    bots.press("customer", CUSTOMER, "nut:cu:roi")
    assert "đã cũ" in bots.text and bots.data("shop:cats")


def test_delivered_goods_stay_readable(bots):
    from services.tg_shop_stock_service import deliver_items_to_customer

    bots.calls.clear()
    deliver_items_to_customer(CUSTOMER, "DSQA01", "Gói thử", ["QA-ACCOUNT|QA-VALUE"], 10_000)
    assert "QA-ACCOUNT" in bots.text
    bots.press("customer", CUSTOMER, bots.data("menu:"))
    assert not bots.of("editMessageText") and bots.of("sendMessage")


def test_order_message_tells_the_points_once(bots, lumi_db):
    from services.telegram_customer_service import notify_customer_order_status

    user = add_user(lumi_db())
    order = add_order(lumi_db(), "MXQA0200", user=user)
    texts = []
    for event in ("PAID", "COMPLETED"):
        bots.calls.clear()
        notify_customer_order_status(order, event, db=lumi_db())
        texts.append(bots.text)
        assert any("web_app" in b for b in bots.buttons())
    assert "Tinh Thạch" not in texts[0] and "vừa hấp thụ +" in texts[1]


def test_intro_promises_vouchers_only_when_the_shop_gives_them(bots, lumi_db):
    from services.lumi import settings as lumi_settings

    with lumi_settings.new_session() as db:
        lumi_settings.save(db, "voucher", {"enabled": True}, lumi_settings.load(db)["version"])
        db.commit()
    bots.press("customer", CUSTOMER, "lumi:open")
    assert "voucher DTHub thật" in bots.text


def test_a_second_tap_on_the_same_button_is_swallowed(bots, lumi_db, monkeypatch):
    import services.telegram_customer_service as customer_bot

    add_user(lumi_db())
    monkeypatch.setattr(customer_bot._taps, "seconds", 30)
    bots.press("customer", CUSTOMER, "acc:me", message_id=901)
    assert bots.of("editMessageText")
    bots.press("customer", CUSTOMER, "acc:me", message_id=901)
    assert [name for name, _ in bots.calls] == ["answerCallbackQuery"]


def test_vip_rank_only_for_a_verified_phone(bots, lumi_db, monkeypatch):
    user = add_user(lumi_db())
    db = lumi_db()
    db.get(models.AuthUser, user.id).phone = "0900000001"
    db.commit()
    monkeypatch.setattr(models, "get_vip_discount", lambda *a, **k: {
        "discount_pct": 5, "current_tier_name": "Vàng", "next_tier_name": "Kim Cương", "amount_to_next_tier": 120_000,
        "progress_pct": 40})
    bots.press("customer", CUSTOMER, "acc:me")
    assert "Vàng" not in bots.text and "xác minh số điện thoại" in bots.text
    db = lumi_db()
    db.get(models.AuthUser, user.id).phone_verified_at = models.now_gmt7()
    db.commit()
    bots.press("customer", CUSTOMER, "acc:me")
    assert "Vàng" in bots.text and "120.000đ" in bots.text


def hero_code(user) -> str:
    from models_lumi import LumiHero

    models.SessionLocal.remove()
    return models.SessionLocal().get(LumiHero, user.id).code


def test_a_visit_link_leads_to_the_friend(bots, lumi_db):
    host = add_user(lumi_db(), telegram_id="555000999", name="Hà")
    bots.press("customer", 555000999, "lumi:open")
    code = hero_code(host)
    bots.say("customer", CUSTOMER, f"/start visit_{code}")
    assert "đã xác minh" in bots.text and not any("web_app" in b for b in bots.buttons())
    add_user(lumi_db())
    bots.say("customer", CUSTOMER, f"/start visit_{code}")
    opening = next(b for b in bots.buttons() if "web_app" in b)
    assert opening["web_app"]["url"].endswith(f"/lumi?visit={code}") and "Nhà của" in bots.text
    bots.say("customer", CUSTOMER, "/start visit_ZZZZZZZZ")
    assert "Không tìm thấy" in bots.text


def test_reminder_once_a_day_and_off_with_one_tap(bots, lumi_db, now):
    from models_lumi import LumiHero
    from services.lumi import links

    user = add_user(lumi_db())
    bots.press("customer", CUSTOMER, "lumi:open")
    db = lumi_db()
    db.get(LumiPet, user.id).last_interacted_at = now.value
    db.commit()
    now.forward(hours=13)
    bots.calls.clear()
    assert links.daily_job()["reminders"] == 1
    sent = [p for p in bots.of("sendMessage") if "LUMI nhắn" in p["text"]]
    assert len(sent) == 1 and "Rương treo máy đã đầy" in sent[0]["text"]
    links.daily_job()
    assert len([p for p in bots.of("sendMessage") if "LUMI nhắn" in p["text"]]) == 1
    bots.press("customer", CUSTOMER, bots.data("lumi:quiet", sent[0]))
    assert "Đã tắt nhắc" in bots.text and bots.data("lumi:remind")
    now.forward(days=1)
    bots.calls.clear()
    assert links.daily_job()["reminders"] == 0
    models.SessionLocal.remove()
    assert models.SessionLocal().get(LumiHero, user.id).reminder_on is False


def test_switch_off_keeps_the_menu_of_today(bots, lumi_db, monkeypatch):
    monkeypatch.setenv("FEATURE_LUMI_BOTS", "0")
    add_user(lumi_db())
    bots.say("customer", CUSTOMER, "/start")
    assert "LUMI" not in str(bots.card)
    bots.say("customer", CUSTOMER, "/lumi", chat=-100777, kind="supergroup")
    assert not bots.calls


def test_pilot_customer_list(bots, lumi_db, monkeypatch):
    from services.lumi import settings as lumi_settings

    monkeypatch.setattr(lumi_settings, "allowed", lambda conf, telegram_id: False)
    bots.press("customer", CUSTOMER, "acc:new")
    assert "Đã xác minh" in bots.text and not any("web_app" in b for b in bots.buttons())
    bots.press("customer", CUSTOMER, "acc:me")
    assert "mở thử" in bots.text


# --- The rules of the layout ---------------------------------------------------------------------------------

def test_layout_of_the_staff_console(bots, lumi_db):
    """Walks the buttons that change nothing: at most two per row and short data everywhere."""
    from services.telegram_admin_intents import callback_requires_confirmation

    user = add_user(lumi_db())
    add_order(lumi_db(), "MXQA0300", user=user)
    crowded, seen, waiting, looked = {}, set(), ["m:home", "lm:home", f"lm:c:{user.id}", "o:v:MXQA0300"], 0
    while waiting and looked < 150:
        data = waiting.pop()
        if data in seen:
            continue
        seen.add(data)
        looked += 1
        bots.press("admin", ADMIN, data)
        for card in bots.of("sendMessage", "editMessageText"):
            assert len(card["text"]) <= 4096
            for row in card.get("reply_markup", {}).get("inline_keyboard", []):
                if len(row) > 2:
                    crowded[data] = [b["text"] for b in row]
                for button in row:
                    raw = button.get("callback_data", "")
                    assert len(raw.encode()) <= 64
                    if raw and not callback_requires_confirmation(raw) and raw.split(":")[0] not in ("cf", "bc"):
                        waiting.append(raw)
    assert not crowded, "\n".join(f"{k} {v}" for k, v in crowded.items())
    assert looked > 60
