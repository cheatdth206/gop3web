"""LUMI from end to end: the worked example with known answers, the whole loop of a customer, old databases,
and the shop itself with the feature on, off and broken (T02, T03, T05, T06, T10, T11, T12)."""
import json
import threading
import time

import pytest
from sqlalchemy import inspect, text

import models
import models_lumi
from browser_helpers import run_in_browser
from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import Api, add_order, add_user, init_data, op
from models_lumi import LumiChat, LumiInventory, LumiLedger, LumiPet
from services.lumi import clock, links, points, settings as lumi_settings, staff
from test_lumi_ai import configure, provider  # noqa: F401
from test_lumi_app import PRELUDE
from test_lumi_bots import CUSTOMER, bots  # noqa: F401


def pet_of(user_id):
    with lumi_settings.new_session() as db:
        return db.get(LumiPet, user_id)


def customer_of(telegram_id):
    db = models.SessionLocal()
    return db.query(models.AuthUser).filter_by(telegram_id=str(telegram_id)).one()


# --- The worked example ----------------------------------------------------------------------------------------------

def test_worked_example_ends_at_fifty(lumi_db, api, provider):  # noqa: F811
    """X = 2, bonus 10, one order of 25,000 VND, an item for 8, one free AI turn, then 2 points a turn."""
    with lumi_settings.new_session() as db:
        lumi_settings.save(db, "economy", {"rate": 2, "welcome_bonus": 10}, lumi_settings.load(db)["version"])
        db.commit()
    db = lumi_db()
    user = add_user(db, telegram_id=None, email="qa@example.com")
    add_order(db, "MXH2500", 25_000, user=user)
    assert pet_of(user.id) is None  # Nothing before the account is verified.
    configure()

    db, user = models.SessionLocal(), models.SessionLocal().get(models.AuthUser, user.id)
    user.telegram_id = "555000111"
    db.commit()
    links.open_pet(user.id, announce=True)
    points.sync_account(user.id)

    def balance():
        return api.get("/state").get_json()["state"]["points"]

    assert balance() == 60

    buy = {"op": op(), "item": "locket_candy", "quantity": 1, "price": 8}
    api.do("/buy", **buy)
    assert balance() == 52
    eat = {"op": op(), "item": "locket_candy"}
    api.do("/use", **eat)
    assert balance() == 52

    provider.say()
    free = {"op": op(), "message": "Hôm nay cậu thế nào?"}
    assert api.do("/chat", **free)["turn"]["charge"] == "free"
    provider.say("Có chứ!", "wink")
    paid = {"op": op(), "message": "Mai chơi tiếp nha", "fee": 2}
    assert api.do("/chat", **paid)["turn"]["fee"] == 2
    assert balance() == 50

    provider.answers.append((503, b"down"))
    assert api.do("/chat", message="Còn đó không?", fee=2)["turn"]["by"] == "fallback"
    for path, body in (("/buy", buy), ("/use", eat), ("/chat", free), ("/chat", paid)):
        assert api.do(path, **body).get("replayed", True)
    api.do("/open")
    api.do("/sync")
    points.sync_account(user.id)
    assert balance() == 50

    with lumi_settings.new_session() as db:
        assert db.get(LumiInventory, (user.id, "locket_candy")).quantity == 0
        ledger = [(row.kind, row.points) for row in db.query(LumiLedger).filter_by(user_id=user.id).order_by(LumiLedger.id)]
        assert points.audit_balances(db) == []
    assert ledger == [("welcome_bonus", 10), ("order_base", 50), ("purchase", -8), ("chat_fee", -2)]


def test_twenty_identical_requests_over_http(lumi_db, api):
    import app as app_mod

    user = add_user(lumi_db())
    api.do("/open")
    body = {"op": op(), "item": "star_mochi", "quantity": 1, "price": 4}
    barrier, answers = threading.Barrier(20), []

    def send():
        phone = Api(app_mod.app.test_client())
        barrier.wait()
        answers.append(phone.post("/buy", **body))

    threads = [threading.Thread(target=send) for _ in range(20)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    codes = sorted({answer.status_code for answer in answers})
    assert set(codes) <= {200, 429, 503} and 200 in codes  # The rest are told to wait, not to pay again.
    assert api.do("/buy", **body)["state"]["points"] == 6
    with lumi_settings.new_session() as db:
        assert db.query(LumiLedger).filter_by(user_id=user.id, kind="purchase").count() == 1
        assert db.get(LumiInventory, (user.id, "star_mochi")).quantity == 1


# --- Databases -------------------------------------------------------------------------------------------------------

def test_tables_are_added_to_a_shop_that_never_knew_lumi(lumi_db):
    """The structure of today's shop with data in it: nothing old changes, and running twice is harmless."""
    names = {table.name for table in models_lumi.ALL_TABLES}
    forget_lumi_tables()
    db = lumi_db()
    user = add_user(db)
    order = add_order(db, "MXH0001", 25_000, user=user)  # The hook finds no tables and must stay quiet.
    old = {table: sorted(column["name"] for column in inspect(models.engine).get_columns(table)) for table in ("orders", "auth_users")}
    assert order.status == "PAID"

    models_lumi._ready_engine_id = None
    for _ in range(2):
        models_lumi.ensure_lumi_tables(force=True)
    found = inspect(models.engine)
    assert names <= set(found.get_table_names())
    assert old == {table: sorted(column["name"] for column in found.get_columns(table)) for table in old}
    models.SessionLocal.remove()
    assert models.SessionLocal().get(models.Order, "MXH0001").amount == 25_000
    links.open_pet(user.id, announce=False)
    points.sync_account(user.id)
    assert pet_of(user.id).points_balance == 60


def forget_lumi_tables():
    with models.engine.begin() as conn:
        for table in reversed(models_lumi.Base.metadata.sorted_tables):
            if table.name in {t.name for t in models_lumi.ALL_TABLES}:
                conn.execute(text(f"DROP TABLE {table.name}"))
        conn.execute(text("DELETE FROM dth_schema_meta WHERE meta_key = :k"), {"k": models_lumi.SCHEMA_KEY})
    models_lumi._ready_engine_id = None


def test_first_order_after_switching_on_keeps_its_session(lumi_db, monkeypatch):
    """Creating the tables happens inside the commit of that order. The request goes on with its own session."""
    forget_lumi_tables()
    with models.engine.begin() as conn:  # The shop's own migration is due as well.
        conn.execute(text("DELETE FROM dth_schema_meta WHERE meta_key = 'schema_version'"))
    monkeypatch.setattr(models, "_DB_INITIALIZED", False)
    monkeypatch.setattr(models, "init_db", lambda *a, **k: pytest.fail("the shop's set-up ran inside an order"))
    db = lumi_db()
    order = add_order(db, "MXH0002", 25_000)
    db.refresh(order)
    assert order.status == "PAID" and models.SessionLocal() is db
    assert "lumi_pets" in inspect(models.engine).get_table_names()


def test_hook_may_use_and_close_the_shared_session(lumi_db, monkeypatch):
    def careless(order_id, *_a, **_k):
        session = models.SessionLocal()
        assert session.get(models.Order, order_id) is not None
        session.close()
        models.SessionLocal.remove()

    monkeypatch.setattr(points, "reconcile_order_id", careless)
    db = lumi_db()
    order = add_order(db, "MXH0003", 25_000)
    db.refresh(order)
    assert models.SessionLocal() is db


def test_interrupted_table_creation_is_finished_later(lumi_db):
    last = [table for table in models_lumi.Base.metadata.sorted_tables if table.name in {t.name for t in models_lumi.ALL_TABLES}][-1]
    with models.engine.begin() as conn:
        conn.execute(text(f"DROP TABLE {last.name}"))
        conn.execute(text("DELETE FROM dth_schema_meta WHERE meta_key = :k"), {"k": models_lumi.SCHEMA_KEY})
    models_lumi._ready_engine_id = None
    models_lumi.ensure_lumi_tables()
    assert last.name in inspect(models.engine).get_table_names()


# --- The shop with LUMI on, off and broken ---------------------------------------------------------------------------

def shape(value):
    """The names and types of an answer, without its values."""
    if isinstance(value, dict):
        return {key: shape(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    return type(value).__name__


def test_ordering_paying_and_looking_up_do_not_notice_lumi(lumi_db, monkeypatch, telegram, staff_messages):
    import routes.orders as orders_routes
    import services.bank as bank
    from app import app

    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: {
        "payment": {"bank_id": "970454", "bank_name": "BVBank", "account_number": "9999", "account_name": "QA TEST RECIPIENT"},
        "hotlike_services": {"fire": {"enabled": True, "min_quantity": 2000, "mother_price_per_thousand": 1000, "markup_percent": 100}},
        "services": [], "services_enabled": {"hotlike": True, "mxh": True}})
    monkeypatch.setattr(orders_routes, "verify_turnstile", lambda token, ip: True)
    monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)
    monkeypatch.setattr(orders_routes, "get_autonanh_service_status",
                        lambda code, force_refresh=False: {"service_code": code, "is_maintenance": False, "reason": ""})
    monkeypatch.setattr(models, "get_hotlike_maintenance_state",
                        lambda conn=None: {"fire_maintenance": False, "moment_maintenance": False, "chung_suc_maintenance": False})
    monkeypatch.setattr(orders_routes, "_create_payment_qr_details", lambda amount, oid, *a: {
        "qr_url": f"https://example.test/qr/{oid}", "bank_name": "BVBank", "bank_number": "9999", "bank_holder_name": "QA TEST RECIPIENT"})
    monkeypatch.setenv("BANK_WEBHOOK_SECRET", "webhook-test-secret")
    sent = []
    monkeypatch.setattr(bank, "autonhanh_process_order", lambda order: sent.append(order["order_id"]) or (True, {}))
    monkeypatch.setattr(bank, "notify_payment_success", lambda *args: None)
    user = add_user(lumi_db())
    links.open_pet(user.id, announce=False)

    def walk(mode, number):
        with app.test_client() as client:
            answers = {}
            made = client.post("/api/order/create", json={"privacy_consent": True, "service_type": "hotlike", "service_key": "fire",
                                                          "uid": f"445566778{number}", "quantity": 2000, "zalo": "0900000000"})
            answers["create"] = (made.status_code, shape(made.get_json()))
            order = made.get_json()["order"]
            db = models.SessionLocal()
            db.get(models.Order, order["order_id"]).user_id = user.id
            db.commit()
            for name, response in (
                ("waiting", client.get(f"/api/payment/check/{order['order_id']}")),
                ("paid", client.post("/api/webhook/zalopay", headers={"X-Bank-Webhook-Secret": "webhook-test-secret"}, json={
                    "transaction_id": f"tx-{mode}", "transferAmount": float(order["amount"]), "description": f"Thanh toan {order['order_id']}"})),
                ("again", client.post("/api/webhook/zalopay", headers={"X-Bank-Webhook-Secret": "webhook-test-secret"}, json={
                    "transaction_id": f"tx-{mode}", "transferAmount": float(order["amount"]), "description": f"Thanh toan {order['order_id']}"})),
                ("status", client.get(f"/api/orders/{order['order_id']}/status")),
                ("lookup", client.post("/api/orders/lookup", json={"query": order["order_id"], "order_id": order["order_id"]})),
                ("consult", client.post("/api/ai/consult?format=json", json={"message": "Mình muốn tăng tim bài viết"})),
                ("home", client.get("/")),
                ("track", client.get("/track")),
            ):
                body = response.get_json(silent=True)
                answers[name] = (response.status_code, shape(body) if body is not None else response.mimetype)
            models.SessionLocal.remove()
            assert models.SessionLocal().get(models.Order, order["order_id"]).status in ("PAID", "PROCESSING")
            assert sent[-1] == order["order_id"] and len(sent) == number
            return answers

    for name in ("FEATURE_LUMI_PET", "FEATURE_LUMI_POINTS", "FEATURE_LUMI_BOTS"):
        monkeypatch.setenv(name, "0")
    off = walk("off", 1)
    for name in ("FEATURE_LUMI_PET", "FEATURE_LUMI_POINTS", "FEATURE_LUMI_BOTS"):
        monkeypatch.setenv(name, "1")
    forget_lumi_tables()
    first = walk("first", 2)  # The first order after switching on also creates the tables.
    links.open_pet(user.id, announce=False)
    on = walk("on", 3)
    credited = pet_of(user.id).points_balance
    assert credited > 10

    def broken(*_args, **_kwargs):
        raise RuntimeError("QA: LUMI is broken")

    for module, name in ((points, "reconcile_order_id"), (points, "sync_account"), (links, "open_pet"), (models_lumi, "ensure_lumi_tables")):
        monkeypatch.setattr(module, name, broken)
    down = walk("broken", 4)
    assert off == first == on == down
    assert off["create"][0] == off["paid"][0] == off["status"][0] == off["home"][0] == 200


# --- The whole loop of one customer ----------------------------------------------------------------------------------

def test_the_whole_loop_agrees_everywhere(bots, provider, monkeypatch):  # noqa: F811
    """Verify in the bot, get points, buy, eat, play, bathe, sleep, come back, chat. Database, both bots, the
    screen, the storage and the staff page tell the same story."""
    monkeypatch.setattr(clock, "now", lambda: int(time.time()))  # The browser runs in real time.
    bots.say("customer", CUSTOMER, "/start")
    bots.press("customer", CUSTOMER, bots.buttons()[0]["callback_data"])
    bots.press("customer", CUSTOMER, bots.data("acc:new"))
    user = customer_of(CUSTOMER)
    configure()
    add_order(models.SessionLocal(), "MXH7777", 25_000, user=user)
    provider.say("Mình khỏe re, cảm ơn cậu nha!", "love")

    seen = run_in_browser("const S = %s;\n%s\n%s" % (json.dumps({"me": init_data(CUSTOMER)}), PRELUDE, r"""
      const page = await phone(S.me);
      const s = () => page.evaluate(() => LUMI.app.state);
      const until = (test, arg) => page.waitForFunction(test, arg, { timeout: 15000 });
      await sleep(4200);
      const out = { start: (await s()).points };
      await page.click('[data-action=shop]'); await page.click('[data-key=locket_candy]'); await page.click('[data-key=buy]');
      await until(() => LUMI.app.state.points === 52); await sleep(300);
      await page.locator('[data-key=use]').last().click();
      await until(() => LUMI.app.state.exp_in_level > 0); out.fed = (await s()).stats.fullness; await sleep(300);
      await page.click('[data-action=play]');
      for (let i = 0; i < 12; i++) { await page.locator('.game-target[data-lit=true]').click({ timeout: 6000 }); await sleep(320); }
      await page.waitForSelector('.result', { timeout: 9000 }); await page.locator('.result .button-main').click();
      const energy = (await s()).stats.energy;
      await page.click('[data-action=bath]'); await until(() => LUMI.app.cooldown('bathe') > 0); await sleep(400);
      await page.click('[data-action=sleep]'); await until(() => LUMI.app.state.sleeping);
      await page.reload(); await page.waitForSelector('#app:not([hidden])');
      out.slept = (await s()).sleeping;
      await page.click('[data-action=sleep]'); await until(() => !LUMI.app.state.sleeping);
      await page.click('[data-action=chat]'); await page.fill('.chat-input', 'Hôm nay cậu thế nào?'); await page.click('.chat-send');
      await until(() => /khỏe re/.test(document.querySelector('.sheet-chat').innerText));
      await page.keyboard.press('Escape'); await sleep(900);
      const end = await s();
      out.hud = { points: await page.locator('#points').innerText(), level: await page.locator('#level').innerText(), title: await page.locator('#title').innerText() };
      await page.click('[data-action=points]'); await sleep(700); out.history = await page.locator('.sheet').innerText(); await page.keyboard.press('Escape'); await sleep(350);
      await page.click('[data-action=storage]'); await sleep(500); out.storage = await page.locator('.sheet').innerText();
      return { ...out, energy, end };
    """))

    pet = pet_of(user.id)
    assert (seen["start"], seen["slept"], seen["end"]["points"], pet.points_balance) == (60, True, 52, 52)
    assert seen["hud"] == {"points": "52", "level": f"Cấp {seen['end']['level']}", "title": seen["end"]["title"]}
    assert pet.exp > 8  # The candy alone gives 8.
    assert "+50" in seen["history"] and "8" in seen["history"] and "Kẹo Locket Gold" not in seen["storage"]

    bots.press("customer", CUSTOMER, "acc:me")
    assert "52" in bots.text and seen["end"]["title"] in bots.text
    with lumi_settings.new_session() as db:
        card = staff.customer_card(db, db.get(models.AuthUser, user.id))
        overview = staff.overview(db)
        assert (card["balance"], card["ledger_sum"], card["books_agree"], card["spent"]) == (52, 52, True, 8)
        assert (overview["pets"], overview["points_spent"], overview["points_available"], overview["books_wrong"], overview["ai_today"]) == (1, 8, 52, 0, 1)
        assert db.query(LumiChat).filter_by(user_id=user.id).count() == 1


# --- Phones with a wrong clock, in the background, and Telegram Desktop ------------------------------------------------

@pytest.mark.parametrize("days", [-5, 5])
def test_a_wrong_clock_on_the_phone_changes_nothing(lumi_db, telegram, staff_messages, days):
    user = add_user(lumi_db())
    result = run_in_browser("const S = %s;\n%s\n%s" % (json.dumps({"me": init_data("555000111")}), PRELUDE, r"""
      const page = await phone(S.me, { before: (p) => p.addInitScript(`{ const D = Date, off = %d * 864e5; window.Date = class extends D { constructor(...a) { a.length ? super(...a) : super(D.now() + off); } static now() { return D.now() + off; } }; }`) });
      await sleep(2500);
      const first = await page.evaluate(() => LUMI.app.state.stats);
      await page.click('[data-action=bath]');
      await page.waitForFunction(() => LUMI.app.cooldown('bathe') > 0, null, { timeout: 9000 });
      const wait = await page.evaluate(() => LUMI.app.cooldown('bathe'));
      for (let i = 0; i < 3; i++) { await page.reload(); await page.waitForSelector('#app:not([hidden])'); }
      return { first, wait, last: await page.evaluate(() => LUMI.app.state.stats), exp: await page.evaluate(() => LUMI.app.state.exp_in_level) };
    """ % days))
    assert 0 < result["wait"] <= 4 * 3600
    assert result["last"]["fullness"] in (result["first"]["fullness"], result["first"]["fullness"] - 1)
    assert pet_of(user.id).exp == result["exp"] > 0


def test_going_away_and_coming_back(lumi_db, telegram, staff_messages):
    add_user(lumi_db())
    result = run_in_browser("const S = %s;\n%s\n%s" % (json.dumps({"me": init_data("555000111")}), PRELUDE, r"""
      const page = await phone(S.me);
      await sleep(2600);
      const f = await fingers(page), chest = await spot(page, 0, 0.25, 0.7);
      const hide = (hidden) => page.evaluate((hidden) => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
        Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => (hidden ? 'hidden' : 'visible') }); document.dispatchEvent(new Event('visibilitychange')); }, hidden);
      await f.send('touchStart', [chest]); await sleep(420);  // A finger on LUMI while a call comes in.
      await hide(true);
      const away = await page.evaluate(() => LUMI.app.show.stage.running);
      page.calls.length = 0;
      await sleep(5300);
      await hide(false); await f.send('touchEnd', []); await sleep(700);
      const back = await page.evaluate(() => LUMI.app.show.stage.running), asked = page.calls.includes('/state');
      const before = (await view(page)).pokes;
      const again = await spot(page, 0, 0.25, 0.7);
      await f.send('touchStart', [again]); await sleep(40); await f.send('touchEnd', []); await sleep(80);
      return { away, back, asked, pokes: (await view(page)).pokes - before };
    """))
    assert result == {"away": False, "back": True, "asked": True, "pokes": 1}


def test_the_satellite_that_visits_the_finger_does_not_take_the_next_tap(lumi_db, telegram, staff_messages):
    add_user(lumi_db())
    result = run_in_browser("const S = %s;\n%s\n%s" % (json.dumps({"me": init_data("555000111")}), PRELUDE, r"""
      const page = await phone(S.me);
      await sleep(2600);
      const [x, y] = await spot(page, 0, 0.25, 0.7);
      return page.evaluate(([x, y]) => {
        const { stage } = LUMI.app.show, { cosmos } = stage;
        const under = (x, y) => { const hit = stage.pick(x, y); return hit && (hit.zone ? 'lumi' : 'satellite ' + hit.satellite); };
        const run = (seconds) => { for (let t = 0; t < seconds; t += 0.05) stage.step(0.05); stage.render(); };
        const own = () => { const p = stage.toScreen(cosmos.satellites[0].holder.position); return under(p.x, p.y); };
        stage.stop();
        cosmos.attract(0, stage.pointAt(x, y, 2.1), 1);  // Right between the customer and LUMI.
        run(1.5);
        const visiting = under(x, y);
        LUMI.app.show.game.start();  // The game needs all three back in their places.
        run(1.5);
        return { visiting, playing: own() };
      }, [x, y]);
    """))
    assert result == {"visiting": "lumi", "playing": "satellite 0"}


def test_telegram_desktop_with_a_mouse(lumi_db, telegram, staff_messages):
    add_user(lumi_db())
    result = run_in_browser("const S = %s;\n%s\n%s" % (json.dumps({"me": init_data("555000111")}), PRELUDE, r"""
      const page = await phone(S.me, { width: 480, height: 720, hasTouch: false, isMobile: false });
      await sleep(2600);
      const start = await view(page), chest = await spot(page, 0, 0.25, 0.7);
      await page.mouse.click(...chest); await sleep(100); const click = await view(page);
      await page.mouse.move(20, chest[1] + 60); await page.mouse.down(); await page.mouse.move(180, chest[1] + 60, { steps: 8 }); await page.mouse.up(); await sleep(80);
      const turn = await view(page);
      await page.mouse.move(...chest); await page.mouse.wheel(0, 400); await sleep(120); const wheel = await view(page);
      await page.mouse.click(chest[0], chest[1], { button: 'right' }); await sleep(80);
      await page.keyboard.press('Tab'); const focus = await page.evaluate(() => document.activeElement.tagName);
      return { start, click, turn, wheel, last: await view(page), focus };
    """))
    assert result["click"]["pokes"] == 1 and result["last"]["pokes"] == 1
    assert abs(result["turn"]["azimuth"] - result["start"]["azimuth"]) > 0.8
    assert result["wheel"]["zoom"] > result["turn"]["zoom"]
    assert result["focus"] == "BUTTON"
