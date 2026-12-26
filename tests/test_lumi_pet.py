"""LUMI: sessions, access, time, actions, shop, game (T01, T04, T05, T06)."""
import re
import threading

import pytest

import models
from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import BOT_TOKEN, Api, add_order, add_user, again, init_data, op
from models_lumi import LumiInventory, LumiLedger, LumiPet
from services.lumi import auth, catalog, hero, points, rules, settings as lumi_settings


@pytest.fixture
def customer(lumi_db, api):
    return add_user(lumi_db())


def edit_pet(user, **values):
    with lumi_settings.new_session() as db:
        pet = db.get(LumiPet, user.id)
        for name, value in values.items():
            setattr(pet, name, value)
        db.commit()


def give(user, amount):
    points.run(lambda db: points.post(db, user.id, amount, kind="staff_adjust", source="qa", biz_key=f"qa:{op()}"))


# --- T01: session and access -------------------------------------------------------------------------------

def test_every_data_route_requires_the_signed_session(api):
    import app as app_mod

    rules_ = [rule for rule in app_mod.app.url_map.iter_rules() if rule.rule.startswith("/api/lumi/")]
    assert len(rules_) >= 18
    for rule in rules_:
        assert getattr(app_mod.app.view_functions[rule.endpoint], "lumi_owner_required", False), rule.rule
        path = re.sub(r"<[^>]+>", "1", rule.rule)
        response = api.client.open(path, method="POST" if "POST" in rule.methods else "GET", json={})
        assert (response.status_code, response.get_json()["code"]) == (401, "session_missing"), rule.rule
        assert "no-store" in response.headers["Cache-Control"]


@pytest.mark.parametrize("raw, code", [
    (lambda: init_data().replace("555000111", "555000112"), "session_invalid"),
    (lambda: init_data(token="999:other-bot"), "session_invalid"),
    (lambda: init_data(drop=("user",)), "session_invalid"),
    (lambda: init_data(drop=("auth_date",)), "session_invalid"),
    (lambda: init_data() + "&user=%7B%22id%22%3A1%7D", "session_invalid"),
    (lambda: init_data() + "&auth_date=1", "session_invalid"),
    (lambda: init_data().split("&hash=")[0], "session_invalid"),
    (lambda: "%%%", "session_invalid"),
    (lambda: "x" * 9000, "session_invalid"),
])
def test_forged_or_broken_sessions_are_refused(customer, api, raw, code):
    response = Api(api.client, raw=raw()).get("/state")
    assert (response.status_code, response.get_json()["code"]) == (401, code)


def test_session_age_and_clock_skew(customer, api, now):
    session = Api(api.client, raw=init_data())
    session.do("/open")
    now.forward(hours=11, minutes=59)
    assert session.get("/state").status_code == 200
    now.forward(minutes=2)
    assert session.get("/state").get_json()["code"] == "session_expired"
    assert Api(api.client, raw=init_data(at=now() + 30)).get("/state").status_code == 200
    assert Api(api.client, raw=init_data(at=now() + 120)).get("/state").get_json()["code"] == "session_expired"


def test_unlinked_locked_and_pilot_are_told_apart(lumi_db, api, telegram):
    assert api.post("/open").get_json()["code"] == "not_verified"
    db = lumi_db()
    user = add_user(db, email="an@example.com")
    api.do("/open")
    wallet = models.TelegramWalletUser(chat_id="555000111", is_banned=True)
    db.add(wallet)
    db.commit()
    assert api.get("/state").get_json()["code"] == "locked"
    wallet.is_banned = False
    db.commit()
    assert api.get("/state").status_code == 200
    with lumi_settings.new_session() as fresh:
        lumi_settings.save(fresh, "access", {"mode": "pilot", "pilot_ids": "42"}, 0)
        fresh.commit()
    assert api.get("/state").get_json()["code"] == "not_open"
    assert user is not None


def test_access_ends_with_the_link_and_returns_with_the_same_pet(lumi_db, api, telegram):
    from services.account_linking import link_identity, unlink_telegram

    db = lumi_db()
    user = add_user(db, email="an@example.com")
    first = api.do("/open")["state"]
    api.do("/rename", nickname="Thỏ")
    telegram.calls.clear()
    db, user = again(user)
    assert unlink_telegram(db, user)
    db.commit()
    assert api.get("/state").get_json()["code"] == "not_verified"
    assert telegram.of("setChatMenuButton") == [{"chat_id": 555000111, "menu_button": {"type": "default"}}]
    db, user = again(user)
    assert link_identity(db, user, telegram_id="555000111") == "linked"
    db.commit()
    state = api.do("/open")["state"]
    assert (state["nickname"], state["points"]) == ("Thỏ", first["points"])
    with lumi_settings.new_session() as fresh:
        assert fresh.query(LumiLedger).filter_by(kind="welcome_bonus").count() == 1


def test_moving_telegram_to_another_account_pays_no_second_bonus(lumi_db, api):
    from services.account_linking import link_identity, unlink_telegram

    db = lumi_db()
    first = add_user(db, email="an@example.com")
    api.do("/open")
    db, first = again(first)
    unlink_telegram(db, first)
    db.commit()
    second = add_user(db, telegram_id="", email="binh@example.com")
    assert link_identity(db, second, telegram_id="555000111") == "linked"
    db.commit()
    assert api.do("/open")["state"]["points"] == 0
    with lumi_settings.new_session() as fresh:
        assert fresh.get(LumiPet, first.id).points_balance == 10


def test_last_login_cannot_be_unlinked(lumi_db, api):
    from services.account_linking import unlink_telegram

    db = lumi_db()
    assert not unlink_telegram(db, add_user(db))


def test_merging_two_accounts_keeps_everything_once(lumi_db, api, now):
    from models_growth_security import ensure_growth_security_tables
    from services.account_linking import link_identity

    ensure_growth_security_tables()
    db = lumi_db()
    old = add_user(db)
    give(old, 90)
    api.do("/buy", item="locket_candy", quantity=2, price=8)
    api.do("/buy", item="scarf_gold", price=50)
    add_order(db, "MXH7001", 5_000, user=old)
    target = add_user(db, telegram_id="", email="chi@example.com")
    assert link_identity(db, target, telegram_id="555000111") == "merged"
    db.commit()
    state = api.do("/open")["state"]
    assert state["points"] == 10 + 90 - 66 + 10
    assert state["inventory"] == {**hero.NEWBIE, "locket_candy": 2, "scarf_gold": 1}
    with lumi_settings.new_session() as fresh:
        assert points.audit_balances(fresh) == []
        assert fresh.query(LumiPet).count() == 1
        assert fresh.query(LumiLedger).filter_by(kind="order_base").count() == 1


def test_one_customer_never_sees_or_touches_another(lumi_db, api, customer):
    other_user = add_user(lumi_db(), telegram_id="555000222", name="Bình")
    other = Api(api.client, "555000222")
    api.do("/open")
    give(customer, 100)
    key = op()
    bought = api.do("/buy", op=key, item="star_mochi", price=4, user_id=other_user.id, user="555000222")
    assert bought["state"]["inventory"] == {**hero.NEWBIE, "star_mochi": 1}
    assert other.do("/open")["state"]["inventory"] == hero.NEWBIE
    assert other.get(f"/operation/{key}").get_json()["found"] is False
    assert all(entry["points"] == 10 for entry in other.get("/history").get_json()["entries"])
    game = api.do("/play/start")["game"]["id"]
    assert other.post("/play/finish", op=op(), game=game, taps=[0]).get_json()["code"] == "unknown_game"


def test_switched_off_says_so(api, customer, monkeypatch):
    monkeypatch.setenv("FEATURE_LUMI_PET", "0")
    response = api.get("/state")
    assert (response.status_code, response.get_json()["code"]) == (503, "feature_off")


def test_session_string_is_not_logged_or_returned(customer, api, caplog):
    raw = init_data()
    response = Api(api.client, raw=raw).get("/state")
    assert raw not in response.get_data(as_text=True)
    assert raw[:40] not in caplog.text and BOT_TOKEN not in caplog.text


# --- T04: time --------------------------------------------------------------------------------------------------

def test_absence_follows_the_table(customer, api, now):
    api.do("/open")
    now.forward(hours=2)
    stats = api.get("/state").get_json()["state"]["stats"]
    assert stats == {"fullness": 62, "energy": 74, "happiness": 65, "cleanliness": 76}
    now.forward(days=30)
    state = Api(api.client).get("/state").get_json()["state"]
    assert state["stats"] == {"fullness": 0, "energy": 0, "happiness": 0, "cleanliness": 0}
    assert (state["mood"], state["exp"]) == ("hungry", 0)


def test_opening_often_changes_nothing(customer, api, now):
    from routes import lumi

    api.do("/open")
    stats = dict(rules.START)
    for _ in range(50):
        now.forward(seconds=37)
        lumi._recent.clear()
        api.do("/open")
    now.forward(seconds=10 * 3600 - 50 * 37)
    expected = rules.advance(stats, False, 0, 10 * 3600)
    assert Api(api.client).get("/state").get_json()["state"]["stats"] == {
        **{name: rules.shown(getattr(expected, name)) for name in rules.STATS},
        "cleanliness": rules.shown(rules.decayed(rules.CLEAN_START, 0, 10 * 3600))}


def test_time_split_into_steps_equals_one_step():
    for sleeping in (True, False):
        stats, asleep = dict(rules.START), sleeping
        for second in range(0, 40_000, 7):
            step = rules.advance(stats, asleep, second, min(second + 7, 40_000))
            stats, asleep = {name: getattr(step, name) for name in rules.STATS}, step.is_sleeping
        whole = rules.advance(rules.START, sleeping, 0, 40_000)
        assert stats == {name: getattr(whole, name) for name in rules.STATS} and asleep == whole.is_sleeping


def test_clock_going_backwards_changes_nothing():
    progress = rules.advance(rules.START, False, 1_000, 10)
    assert {name: getattr(progress, name) for name in rules.STATS} == rules.START


def test_sleep_recovers_then_wakes_by_itself(customer, api, now):
    api.do("/open")
    edit_pet(customer, energy=20 * rules.TICKS)
    asleep = api.do("/sleep")["state"]
    assert asleep["sleeping"] and asleep["mood"] == "asleep"
    assert asleep["energy_full_at"] == now() + 80 * 36000 // 125
    now.forward(hours=4)
    assert api.get("/state").get_json()["state"]["stats"]["energy"] == 70
    now.forward(hours=4)  # Full after 6 h 24 min, then awake for 1 h 36 min.
    state = api.get("/state").get_json()["state"]
    assert not state["sleeping"] and state["stats"]["energy"] == 95
    assert api.post("/wake", op=op()).get_json()["code"] == "already_awake"


def test_mood_priorities():
    full = {name: rules.FULL for name in rules.STATS}
    assert rules.mood_of(full, False) == "energetic"
    assert rules.mood_of({**full, "happiness": 0}, False) == "lonely"
    assert rules.mood_of({**full, "happiness": 0, "energy": 0}, False) == "sleepy"
    assert rules.mood_of(dict.fromkeys(rules.STATS, 0), False) == "hungry"
    assert rules.mood_of(full, True) == "asleep"


# --- T05, T06: actions, shop, stock ----------------------------------------------------------------------------------

def test_customer_without_points_has_free_things_to_do(customer, api, now):
    api.do("/open")
    edit_pet(customer, points_balance=0)
    with lumi_settings.new_session() as db:
        db.query(LumiLedger).delete()
        db.commit()
    assert api.do("/touch", kind="pet", zone="head")["rewarded"] is True
    assert api.do("/bathe")["delta"]["happiness"] == 12
    milk = api.do("/use", item="star_milk")
    assert milk["delta"] == {"fullness": 20, "exp": 3}
    assert api.post("/use", op=op(), item="star_milk").get_json()["code"] == "daily_used"
    now.forward(hours=10)  # Past midnight in Vietnam.
    assert Api(api.client).do("/use", item="star_milk")["ok"]


def test_touch_always_answers_but_pays_once_per_minute(customer, api, now):
    api.do("/open")
    assert api.do("/touch", kind="pet")["delta"] == {"happiness": 3, "exp": 1}
    again = api.do("/touch", kind="pet")
    assert again["rewarded"] is False and again["delta"] == {}
    now.forward(minutes=1)
    assert api.do("/touch", kind="pet")["rewarded"] is True


def test_buy_then_feed_and_the_books(customer, api):
    api.do("/open")
    bought = api.do("/buy", item="locket_candy", price=8)
    assert (bought["paid"], bought["state"]["points"], bought["state"]["inventory"]) == (8, 2, {**hero.NEWBIE, "locket_candy": 1})
    eaten = api.do("/use", item="locket_candy")
    assert eaten["delta"] == {"fullness": 25, "happiness": 10, "exp": 8}
    assert eaten["state"]["inventory"] == hero.NEWBIE
    assert api.post("/use", op=op(), item="locket_candy").get_json()["code"] == "out_of_stock"
    refused = api.post("/buy", op=op(), item="locket_candy", price=8)
    assert refused.get_json()["code"] == "not_enough_points" and refused.get_json()["missing"] == 6
    with lumi_settings.new_session() as db:
        assert points.audit_balances(db) == []
        assert db.get(LumiPet, customer.id).points_spent == 8


def test_buy_and_eat_in_one_confirmed_step(customer, api):
    api.do("/open")
    key = op()
    answer = api.do("/use", op=key, item="locket_candy", price=8)
    assert (answer["paid"], answer["state"]["points"], answer["state"]["inventory"]) == (8, 2, hero.NEWBIE)
    replay = api.do("/use", op=key, item="locket_candy", price=8)
    assert replay["replayed"] and replay["state"]["points"] == 2


def test_client_numbers_do_not_count(customer, api):
    api.do("/open")
    for price in (0, 1, -8, "8", 8.0, None, True):
        assert api.post("/buy", op=op(), item="locket_candy", price=price).get_json()["code"] == "price_changed"
    for quantity in (0, -1, 21, "1", 1.5, True):
        assert api.post("/buy", op=op(), item="locket_candy", price=8, quantity=quantity).get_json()["code"] == "bad_quantity"
    for item in ("nope", None, 3, "star_milk"):
        assert api.post("/buy", op=op(), item=item, price=0).status_code in (400, 404)
    assert api.get("/state").get_json()["state"]["points"] == 10


def test_changed_price_is_shown_before_paying(customer, api):
    api.do("/open")
    with lumi_settings.new_session() as db:
        lumi_settings.save(db, "prices", {"locket_candy": 9}, 0)
        db.commit()
    refused = api.post("/buy", op=op(), item="locket_candy", price=8).get_json()
    assert (refused["code"], refused["price"]) == ("price_changed", 9)
    assert api.do("/buy", item="locket_candy", price=9)["state"]["points"] == 1


def test_operation_key_answers_twice_and_refuses_other_content(customer, api):
    api.do("/open")
    key = op()
    first = api.do("/buy", op=key, item="star_mochi", price=4)
    again = api.do("/buy", op=key, item="star_mochi", price=4)
    assert again["replayed"] and again["state"]["points"] == first["state"]["points"] == 6
    assert api.post("/buy", op=key, item="star_mochi", price=4, quantity=2).get_json()["code"] == "operation_reused"
    assert api.post("/bathe", op=key).get_json()["code"] == "operation_reused"
    assert api.post("/bathe", op="short").get_json()["code"] == "bad_operation"
    found = api.get(f"/operation/{key}").get_json()
    assert found["found"] and found["result"]["paid"] == 4


def test_full_pet_keeps_the_food(customer, api):
    api.do("/open")
    api.do("/buy", item="star_mochi", price=4)
    edit_pet(customer, fullness=rules.FULL)
    assert api.post("/use", op=op(), item="star_mochi").get_json()["code"] == "full"
    assert api.get("/inventory").get_json()["inventory"] == {**hero.NEWBIE, "star_mochi": 1}


def test_asleep_pet_is_not_fed_or_bathed(customer, api):
    api.do("/open")
    api.do("/sleep")
    for path, body in (("/use", {"item": "star_milk"}), ("/bathe", {}), ("/play/start", {})):
        assert api.post(path, op=op(), **body).get_json()["code"] == "asleep"
    assert api.do("/touch", kind="poke")["rewarded"] is False


def test_accessories_are_bought_once_and_worn_when_owned(customer, api):
    api.do("/open")
    give(customer, 200)
    assert api.post("/equip", op=op(), slot="accessory", item="scarf_gold").get_json()["code"] == "not_owned"
    api.do("/buy", item="scarf_gold", price=50)
    assert api.post("/buy", op=op(), item="scarf_gold", price=50).get_json()["code"] == "already_owned"
    assert api.do("/equip", slot="accessory", item="scarf_gold")["state"]["accessory"] == "scarf_gold"
    assert api.post("/equip", op=op(), slot="aura", item="scarf_gold").status_code == 400
    assert api.do("/equip", slot="accessory", item="")["state"]["accessory"] == ""
    for skin in catalog.FREE_SKINS:
        assert api.do("/equip", slot="skin", item=skin)["state"]["skin"] == skin
    assert api.post("/equip", op=op(), slot="skin", item="skin_mint").get_json()["code"] == "not_owned"


def race(work, count=6):
    barrier, answers = threading.Barrier(count), []

    def run(index):
        barrier.wait()
        answers.append(work(index))

    threads = [threading.Thread(target=run, args=(index,)) for index in range(count)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    return answers


def outcomes(answers):
    codes = [answer.get("code", "ok") if not answer["ok"] else "ok" for answer in answers]
    return {code: codes.count(code) for code in codes}


def test_two_devices_cannot_spend_the_same_points(customer, api):
    from services.lumi import pets

    api.do("/open")

    def buy(_):
        try:
            return pets.buy(customer.id, op(), "locket_candy", 1, 8)
        except pets.ActionError as exc:
            return {"ok": False, "code": exc.code}

    assert outcomes(race(buy)) == {"ok": 1, "not_enough_points": 5}
    with lumi_settings.new_session() as db:
        assert db.get(LumiPet, customer.id).points_balance == 2
        assert points.audit_balances(db) == []


def test_two_devices_cannot_eat_the_last_candy(customer, api):
    from services.lumi import pets

    api.do("/open")
    api.do("/buy", item="locket_candy", price=8)

    def eat(_):
        try:
            return pets.feed(customer.id, op(), "locket_candy")
        except pets.ActionError as exc:
            return {"ok": False, "code": exc.code}

    assert outcomes(race(eat)) == {"ok": 1, "out_of_stock": 5}
    with lumi_settings.new_session() as db:
        assert db.query(LumiInventory.quantity).filter_by(item_code="locket_candy").scalar() == 0


def test_same_tap_sent_many_times_counts_once(customer, api):
    from services.lumi import pets

    api.do("/open")
    key = op()
    answers = race(lambda _: pets.buy(customer.id, key, "star_mochi", 1, 4))
    assert sum(1 for answer in answers if answer.get("replayed")) == 5
    assert api.get("/state").get_json()["state"]["points"] == 6


def test_a_failure_half_way_changes_nothing(customer, api, monkeypatch):
    from services.lumi import pets

    api.do("/open")
    monkeypatch.setattr(pets, "give", lambda *a: 1 / 0)
    assert api.post("/buy", op=op(), item="locket_candy", price=8).status_code == 500
    state = api.get("/state").get_json()["state"]
    assert (state["points"], state["inventory"]) == (10, hero.NEWBIE)


# --- Game, levels, moments --------------------------------------------------------------------------------------------

def test_game_is_scored_by_the_server_and_paid_once(customer, api, now):
    api.do("/open")
    game = api.do("/play/start")["game"]
    assert len(game["targets"]) == 12
    taps = game["targets"][:9] + [None, (game["targets"][10] + 1) % 3, None]
    assert api.post("/play/finish", op=op(), game=game["id"], taps=taps).get_json()["code"] == "game_expired"  # Too fast.
    now.forward(seconds=20)
    done = api.do("/play/finish", game=game["id"], taps=taps)
    assert (done["hits"], done["delta"]["exp"]) == (9, 11)
    assert api.post("/play/finish", op=op(), game=game["id"], taps=taps).get_json()["code"] == "game_claimed"
    assert api.post("/play/start", op=op()).get_json()["code"] == "cooldown"


def test_late_game_pays_nothing(customer, api, now):
    api.do("/open")
    game = api.do("/play/start")["game"]
    now.forward(minutes=5)
    assert api.post("/play/finish", op=op(), game=game["id"], taps=game["targets"]).get_json()["code"] == "game_expired"


def test_level_up_and_order_star_are_shown_once(lumi_db, customer, api):
    api.do("/open")
    edit_pet(customer, exp=49)
    assert api.do("/touch", kind="pet")["level_up"] == 2
    add_order(lumi_db(), "MXH8001", 10_000, user=customer)
    moments = api.get("/state").get_json()["moments"]
    assert moments["level_up"] == 2 and moments["orders"]["points"] == 20 and moments["first_touch"] is False
    assert api.post("/seen", ledger=moments["orders"]["until"] + 1000, level=99).status_code == 200
    moments = api.get("/state").get_json()["moments"]
    assert moments["level_up"] is None and moments["orders"] is None
    edit_pet(customer, exp=160)  # A later level is still announced: 99 was not believed.
    assert api.get("/state").get_json()["moments"]["level_up"] == 3


def test_refunded_order_is_not_celebrated(lumi_db, customer, api):
    """Also when its points were already spent, so the ledger alone cannot take them all back."""
    api.do("/open")
    db = lumi_db()
    kept = add_order(db, "MXH8001", 10_000, user=customer)
    add_order(db, "MXH8002", 30_000, user=customer)
    assert api.get("/state").get_json()["moments"]["orders"]["count"] == 2
    balance = api.get("/state").get_json()["state"]["points"]
    points.run(lambda s: points.post(s, customer.id, -balance, kind="purchase", source="shop", biz_key="t", spend=True))
    db.get(models.Order, "MXH8002").status = "REFUNDED"
    db.commit()
    orders = api.get("/state").get_json()["moments"]["orders"]
    assert (orders["count"], orders["points"]) == (1, 20), kept.order_id


def test_nickname_rules(customer, api):
    assert api.do("/open")["state"]["nickname"] == "An"
    assert api.do("/rename", nickname="  Mèo   Mun ")["state"]["nickname"] == "Mèo Mun"
    for bad in ("", "x" * 25, "0901234567", None, 5):
        assert api.post("/rename", op=op(), nickname=bad).status_code == 400
    assert api.do("/rename", nickname="<b>An</b>")["state"]["nickname"] == "bAn/b"


def test_check_access_is_shared_with_the_bot(lumi_db, customer):
    with lumi_settings.new_session() as db:
        assert auth.check_access(db, "555000111").id == customer.id
        with pytest.raises(auth.Denied):
            auth.check_access(db, "1")


def test_flood_of_writes_is_slowed_down(customer, api):
    codes = [api.post("/touch", op=op(), kind="pet").status_code for _ in range(42)]
    assert codes[:39] == [200] * 39 and codes[-1] == 429
