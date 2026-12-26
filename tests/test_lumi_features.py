"""LUMI: the daily quiz limit, invitations, quests, growing up, expeditions and training."""
import threading

import pytest

import models
from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import Api, add_user, op
from models_lumi import (LumiExpedition, LumiInventory, LumiLedger, LumiPet, LumiPetExtra, LumiQuizAttempt,
                         LumiTraining)
from services.lumi import ai_client, ai_pool, catalog, clock, points, quiz, referral, rules, settings as lumi_settings


@pytest.fixture
def player(lumi_db, api):
    """A customer who has opened LUMI."""
    user = add_user(lumi_db())
    api.do("/open")
    return user


def fetch(model, *key):
    with lumi_settings.new_session() as db:
        return db.get(model, key if len(key) > 1 else key[0])


def change(model, key, **values):
    with lumi_settings.new_session() as db:
        row = db.get(model, key)
        for name, value in values.items():
            setattr(row, name, value)
        db.commit()


def balance(user) -> int:
    return fetch(LumiPet, user.id).points_balance


def owned(user, code) -> int:
    row = fetch(LumiInventory, user.id, code)
    return row.quantity if row else 0


def give_points(user, amount):
    points.run(lambda db: points.post(db, user.id, amount, kind="staff_adjust", source="qa", biz_key=f"qa:{op()}"))


def entries(user, kind) -> list[int]:
    with lumi_settings.new_session() as db:
        return [value for (value,) in db.query(LumiLedger.points).filter(
            LumiLedger.user_id == user.id, LumiLedger.kind == kind).order_by(LumiLedger.id)]


def attempts(user) -> int:
    with lumi_settings.new_session() as db:
        return db.query(LumiQuizAttempt).filter(LumiQuizAttempt.user_id == user.id).count()


def save_settings(section, patch):
    with lumi_settings.new_session() as db:
        lumi_settings.save(db, section, patch, lumi_settings.load(db)["version"])
        db.commit()


def refused(response, code, status=409):
    assert response.status_code == status and response.get_json()["code"] == code, response.get_json()


# --- The quiz: five a day, whatever the client does ---------------------------------------------------------

def ask_and_answer(api, right=True):
    shown = api.do("/quiz/next")["attempt"]
    assert "answer" not in shown and "explain" not in shown  # not before it is answered
    correct = fetch(LumiQuizAttempt, shown["id"]).answer
    return api.do("/quiz/answer", attempt=shown["id"], choice=correct if right else (correct + 1) % 4)


def test_five_questions_a_day_and_no_more(api, player, now):
    start = balance(player)
    for number in range(1, 6):
        first = api.do("/quiz/next")["attempt"]
        assert api.do("/quiz/next")["attempt"]["id"] == first["id"]  # reloading does not draw another
        result = ask_and_answer(api)
        assert result["attempt"]["correct"] and result["quiz"]["answered"] == number
    refused(api.post("/quiz/next", op=op()), "quiz_limit", 429)
    assert attempts(player) == 5
    assert entries(player, "quiz") == [3, 3, 3, 3, 3, 5]  # five right answers and the perfect day
    assert balance(player) == start + 20

    again_ = api.do("/quiz/answer", attempt=result["attempt"]["id"], choice=0)
    assert again_["replayed"] is True and balance(player) == start + 20

    now.forward(days=1)
    assert api.do("/quiz/next")["attempt"]["seq"] == 1


def test_a_wrong_answer_pays_nothing_and_cannot_be_changed(api, player):
    start = balance(player)
    result = ask_and_answer(api, right=False)
    attempt = result["attempt"]
    assert attempt["correct"] is False and attempt["points"] == 0 and attempt["explain"]
    second = api.do("/quiz/answer", attempt=attempt["id"], choice=attempt["answer"])
    assert second["attempt"]["correct"] is False and balance(player) == start


def test_questions_asked_at_once_share_one_row(api, player):
    failures = []

    def ask():
        try:
            quiz.next_question(player.id)
        except Exception as exc:  # A busy database is an acceptable answer; a second question is not.
            failures.append(exc)
        finally:
            models.SessionLocal.remove()

    threads = [threading.Thread(target=ask) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert attempts(player) == 1, failures


def test_the_shop_can_lower_the_limit_or_stop_the_quiz(api, player):
    save_settings("quiz", {"per_day": 2})
    ask_and_answer(api)
    ask_and_answer(api)
    refused(api.post("/quiz/next"), "quiz_limit", 429)
    with pytest.raises(lumi_settings.SettingsError):
        save_settings("quiz", {"per_day": 6})
    save_settings("quiz", {"enabled": False})
    refused(api.post("/quiz/next"), "quiz_off")


def test_nobody_answers_for_somebody_else(api, lumi_db, player):
    shown = api.do("/quiz/next")["attempt"]
    add_user(lumi_db(), telegram_id="555000222", name="Trần Bình")
    other = Api(api.client, "555000222")
    other.do("/open")
    assert other.post("/quiz/answer", attempt=shown["id"], choice=0).status_code == 404
    assert fetch(LumiQuizAttempt, shown["id"]).chosen is None


def test_ai_writes_the_question_and_bad_output_keeps_the_bank_one(api, player, monkeypatch):
    # Not a question of the bank, which may answer second.
    good = {"question": "Tổng của 19 và 23 là bao nhiêu?", "options": ["42", "41", "43", "52"], "answer": 0,
            "explain": "19 + 23 = 42.", "topic": "Toán"}
    replies = [good, {**good, "options": ["42", "42", "43", "52"]}]  # the second has no four different options
    monkeypatch.setattr(quiz, "_ai_tokens", lambda db, conf: [ai_pool.Candidate(0, "QA", {}, "sk-qa")])
    monkeypatch.setattr(ai_client, "ask_json", lambda *args, **kwargs: (replies.pop(0), 120, (10, 20)))

    first = ask_and_answer(api)["attempt"]
    assert first["source"] == "ai" and first["question"] == good["question"] and first["correct"]
    second = ask_and_answer(api)["attempt"]
    assert second["source"] == "bank" and second["question"] != good["question"]


# --- Invitations --------------------------------------------------------------------------------------------

@pytest.fixture
def inviter(api, player, now):
    code = api.get("/referral").get_json()["referral"]["code"]
    now.forward(minutes=5)
    return player, code


def join(lumi_db, api, telegram_id="555000222", name="Trần Bình"):
    user = add_user(lumi_db(), telegram_id=telegram_id, name=name)
    session = Api(api.client, telegram_id)
    session.do("/open")
    return user, session


def test_invitation_pays_the_friend_at_once_and_the_inviter_later(api, lumi_db, inviter, now):
    host, code = inviter
    start = balance(host)
    assert referral.invite("555000222", code) == "recorded"
    assert referral.invite("555000222", code) == "already_invited"
    friend, session = join(lumi_db, api)
    assert entries(friend, "referral") == [10] and owned(friend, "star_mochi") == 3
    assert balance(host) == start  # one visit is not enough

    session.do("/open")  # the same day again
    assert balance(host) == start
    now.forward(days=1)
    session.do("/open")
    session.do("/open")
    assert entries(host, "referral") == [20] and balance(host) == start + 20

    stats = api.get("/referral").get_json()["referral"]
    assert stats["stats"] == {"invited": 1, "joined": 1, "rewarded": 1, "points": 20}
    assert stats["history"][0]["name"] == "Bì***"  # never the friend's full name


def test_nobody_invites_themselves_or_an_old_player(api, lumi_db, inviter):
    host, code = inviter
    assert referral.invite(host.telegram_id, code) == "self"
    refused(api.post("/referral/redeem", op=op(), code=code), "referral_self")
    assert referral.invite("555000222", "XXXXXXXX") == "unknown_code"
    friend, session = join(lumi_db, api)
    assert referral.invite(friend.telegram_id, code) == "already_member"
    refused(session.post("/referral/redeem", op=op(), code="ZZZZ9999"), "referral_unknown_code")


def test_a_new_player_types_a_code_once(api, lumi_db, inviter):
    host, code = inviter
    friend, session = join(lumi_db, api)
    result = session.do("/referral/redeem", code=code.lower())
    assert result["earned"] == 10 and owned(friend, "scent_soap") == 2
    refused(session.post("/referral/redeem", op=op(), code=code), "referral_already_invited")
    assert entries(friend, "referral") == [10]
    # The inviter joined first, so the friend's own code cannot be used back.
    theirs = session.get("/referral").get_json()["referral"]["code"]
    refused(api.post("/referral/redeem", op=op(), code=theirs), "referral_not_newer")


def test_the_window_for_a_code_closes(api, lumi_db, inviter, now):
    _, code = inviter
    _, session = join(lumi_db, api)
    now.forward(days=4)
    refused(session.post("/referral/redeem", op=op(), code=code), "referral_too_late")


def test_inviter_is_paid_for_a_limited_number_of_friends_a_day(api, lumi_db, inviter, now):
    host, code = inviter
    save_settings("referral", {"daily_cap": 1})
    friends = []
    for number, telegram_id in enumerate(("555000222", "555000333")):
        referral.invite(telegram_id, code)
        friends.append(join(lumi_db, api, telegram_id, f"Bạn {number}")[1])
    now.forward(days=1)
    for session in friends:
        session.do("/open")
    assert entries(host, "referral") == [20]
    now.forward(days=1)
    friends[1].do("/open")
    assert entries(host, "referral") == [20, 20]


# --- Quests ------------------------------------------------------------------------------------------------

def test_a_quest_is_claimed_once(api, player):
    board = api.get("/quests").get_json()["board"]
    ready = next(row for row in board["daily"] if row["claimable"])
    waiting = next(row for row in board["daily"] if not row["claimable"])
    start = balance(player)
    result = api.do("/quests/claim", quest=ready["code"])
    assert result["earned"] == ready["points"] and balance(player) == start + ready["points"]
    refused(api.post("/quests/claim", op=op(), quest=ready["code"]), "already_claimed")
    refused(api.post("/quests/claim", op=op(), quest=waiting["code"]), "not_done")
    refused(api.post("/quests/claim", op=op(), quest="khong_co"), "unknown_quest", 404)
    assert balance(player) == start + ready["points"]


# --- Growing up --------------------------------------------------------------------------------------------

def test_evolution_needs_its_conditions_and_charges_once(api, player):
    cost = rules.STAGES[1][5]
    give_points(player, cost + 10)
    start = balance(player)
    refused(api.post("/growth/evolve", op=op(), cost=cost), "not_ready")
    change(LumiPet, player.id, exp=rules.exp_for_level(rules.STAGES[1][2]))
    change(LumiPetExtra, player.id, bond=rules.STAGES[1][3])
    refused(api.post("/growth/evolve", op=op(), cost=cost - 1), "price_changed")

    key = op()
    first = api.post("/growth/evolve", op=key, cost=cost).get_json()
    assert first["stage"] == 2, first
    assert api.post("/growth/evolve", op=key, cost=cost).get_json()["replayed"] is True
    assert balance(player) == start - cost and fetch(LumiPetExtra, player.id).stage == 2


def test_room_and_skill_upgrades_stop_at_their_top(api, player):
    give_points(player, 5000)
    for number, _name, cost, _slots in rules.ROOMS[1:]:
        assert api.do("/growth/room", cost=cost)["room"] == number
    refused(api.post("/growth/room", op=op(), cost=0), "max_room")
    for level, cost in enumerate(rules.UPGRADE_COSTS, 1):
        assert api.do("/growth/upgrade", code="appetite", cost=cost)["level"] == level
    refused(api.post("/growth/upgrade", op=op(), code="appetite", cost=0), "max_upgrade")


def test_upgrade_without_points_changes_nothing(api, player):
    start = balance(player)
    refused(api.post("/growth/room", op=op(), cost=rules.ROOMS[1][2]), "not_enough_points")
    assert balance(player) == start and fetch(LumiPetExtra, player.id).room == 1


def test_crafting_a_skin_uses_shards_once(api, player):
    code, item = next((code, item) for code, item in catalog.ITEMS.items() if item.kind == "skin" and item.craft)
    refused(api.post("/growth/craft", op=op(), item=code), "not_enough_shards")
    with lumi_settings.new_session() as db:
        db.add(LumiInventory(user_id=player.id, item_code=catalog.SHARD, quantity=item.craft + 1, permanent=False,
                             first_owned_at=clock.now(), updated_at=clock.now()))
        db.commit()
    api.do("/growth/craft", item=code)
    assert owned(player, code) == 1 and owned(player, catalog.SHARD) == 1
    refused(api.post("/growth/craft", op=op(), item=code), "already_owned")


# --- Expeditions and training ------------------------------------------------------------------------------

def test_expedition_pays_after_it_returns_and_only_once(api, player, now):
    trip = api.do("/expeditions/start", zone="meadow")
    refused(api.post("/expeditions/start", op=op(), zone="meadow"), "no_slot")
    refused(api.post("/expeditions/claim", op=op(), id=trip["expedition"]), "not_back")
    start = balance(player)
    now.forward(minutes=31)
    loot = api.do("/expeditions/claim", id=trip["expedition"])["loot"]
    assert 2 <= loot["points"] <= 8 and balance(player) == start + loot["points"]
    refused(api.post("/expeditions/claim", op=op(), id=trip["expedition"]), "already_claimed")
    assert fetch(LumiExpedition, trip["expedition"]).status == "claimed"


def test_locked_zone_cannot_be_reached(api, player):
    refused(api.post("/expeditions/start", op=op(), zone="blackhole"), "level_too_low")


def lesson(api, now):
    started = api.do("/train/start")["lesson"]
    now.forward(seconds=20)
    return started


def test_training_pays_perfect_lessons_three_times_a_day(api, player, now):
    for number in range(4):
        now.forward(minutes=5)
        change(LumiPet, player.id, energy=rules.FULL)
        started = lesson(api, now)
        result = api.do("/train/finish", lesson=started["id"], taps=started["sequence"])
        assert result["perfect"] and result["earned"] == (2 if number < 3 else 0), result
    refused(api.post("/train/finish", op=op(), lesson=started["id"], taps=started["sequence"]), "lesson_claimed")
    assert entries(player, "training") == [2, 2, 2]
    assert fetch(LumiTraining, started["id"]).status == "done"


def test_an_answer_too_fast_to_have_watched_is_refused(api, player):
    started = api.do("/train/start")["lesson"]
    refused(api.post("/train/finish", op=op(), lesson=started["id"], taps=started["sequence"]), "lesson_expired")
    assert entries(player, "training") == []


# --- The pages that only read ------------------------------------------------------------------------------

def test_codex_and_leaderboard_show_no_private_data(api, player):
    book = api.get("/codex")
    board = api.get("/leaderboard")
    assert book.status_code == 200 and board.status_code == 200
    assert player.display_name not in board.get_data(as_text=True)
    assert player.telegram_id not in board.get_data(as_text=True)
