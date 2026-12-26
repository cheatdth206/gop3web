"""The adventure of LUMI: fights, weapons, eggs, bosses, clans, friends, chests and presents.

Everything is decided on the server, so most tests ask what a dishonest or impatient client can get. Nothing.
"""
import json
import threading

import pytest

import models
from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import Api, add_user, op
from models_lumi import (LumiBattle, LumiBoss, LumiBossDamage, LumiClan, LumiClanMember, LumiGear, LumiGiftClaim, LumiHero,
                         LumiInventory, LumiLedger, LumiPet, LumiPetExtra, LumiStage, LumiVoucherDay, LumiVoucherGrant)
from services.lumi import (arsenal, battles, catalog, clans, clock, combat, forge, gacha, gifts, hero, pets, points,
                           rules, settings as lumi_settings, skin_registry, vouchers)


# --- Set-up --------------------------------------------------------------------------------------------------------

@pytest.fixture
def player(lumi_db, api):
    user = add_user(lumi_db())
    api.do("/open")
    return user


def friend(api, lumi_db, telegram_id="555000222", name="Bình"):
    user = add_user(lumi_db(), telegram_id=telegram_id, name=name)
    other = Api(api.client, telegram_id)
    other.do("/open")
    other.do("/touch", kind="pet")
    return user, other


def in_db(work):
    with lumi_settings.new_session() as db:
        result = work(db)
        db.commit()
        return result


def change(model, key, **values):
    def work(db):
        row = db.get(model, key)
        for name, value in values.items():
            setattr(row, name, value)
    in_db(work)


def stock(user, **items):
    in_db(lambda db: [pets.give(db, user.id, catalog.ITEMS[code], amount) for code, amount in items.items()] and None)


def amounts(user) -> dict:
    return in_db(lambda db: pets.inventory_of(db, user.id))


def configure(section, **values):
    with lumi_settings.new_session() as db:
        lumi_settings.save(db, section, values, lumi_settings.load(db)["version"])
        db.commit()


def strong(user, level=40):
    """A player for whom an early stage is no challenge."""
    change(LumiPet, user.id, exp=rules.exp_for_level(level), fullness=rules.FULL, energy=rules.FULL, happiness=rules.FULL)


def hero_of(user) -> LumiHero:
    return in_db(lambda db: db.get(LumiHero, user.id))


def fight(api, now, mode, ref="", tap=None):
    """Play a fight to its end like the screen does and return the last answer."""
    answer = api.do("/battle", mode=mode, ref=ref)
    for _ in range(60):
        view = answer["view"]
        if view["over"]:
            return answer
        now.forward(seconds=40)
        answer = api.do("/battle/strike", battle=view["id"], step=view["step"], tap=view["ring"] if tap is None else tap)
    raise AssertionError("the fight never ended")


# --- The registry and the engine ------------------------------------------------------------------------------------

def test_a_hundred_different_forms():
    skins = skin_registry.SKIN_REGISTRY
    assert [skin.no for skin in skins] == list(range(1, 101))
    assert len({skin.code for skin in skins}) == len({skin.name for skin in skins}) == 100
    assert {len(skin_registry.of_set(number)) for number, *_ in skin_registry.SETS} == {10}
    looks = {json.dumps({key: value for key, value in skin.public().items() if key not in ("code", "no", "name", "text")},
                        sort_keys=True) for skin in skins}
    assert len(looks) == 100, "two forms look the same"
    assert {skin.shader for skin in skins} == set(skin_registry.SHADERS)
    assert {skin.element for skin in skins} == set(skin_registry.ELEMENTS)
    assert all(skin.code in catalog.ITEMS or skin.code == catalog.FIRST_FORM.code for skin in skins)


def a_fighter(system="blade", element="light", **more):
    kind = arsenal.SYSTEMS[system]
    weapon = next(code for code, item in arsenal.WEAPONS.items() if item.system == system)
    values = {"name": "QA", "skin": "lumi_001", "weapon": weapon, "system": system, "element": element,
              "hp": 5000 * kind.hp / 100, "atk": 300 * kind.atk / 100, "defence": 120 * kind.guard / 100,
              "speed": kind.speed, "crit": 10, "crit_damage": 150, "skills": ["comet"], **more}
    return combat.fighter(**values)


def test_the_same_seed_is_the_same_fight():
    state = combat.begin(a_fighter(), a_fighter("bow"), 77, 60_000)
    first = combat.advance(json.loads(json.dumps(state)), None)
    assert first == combat.advance(json.loads(json.dumps(state)), None)
    assert first != combat.advance(combat.begin(a_fighter(), a_fighter("bow"), 78, 60_000), None)


def test_elements_are_worth_a_quarter_and_taps_matter():
    def dealt(element, tap):
        total = 0
        for seed in range(30):
            state = combat.begin(a_fighter(element="fire"), a_fighter("aegis", element=element, hp=10**7), seed, 20_000)
            grade = None
            while not state["over"]:
                state, _ = combat.advance(state, grade)
                grade = tap
            total += state["dealt"][0]
        return total

    beaten = next(foe for foe in skin_registry.ELEMENTS if skin_registry.COUNTERS["fire"] == foe)
    neutral = next(foe for foe in skin_registry.ELEMENTS if foe not in ("fire", beaten)
                   and skin_registry.COUNTERS[foe] != "fire")
    assert 1.18 < dealt(beaten, "good") / dealt(neutral, "good") < 1.32
    assert dealt(neutral, "perfect") > dealt(neutral, "good") > dealt(neutral, "miss")


GROWTH = ((1, 30, 5, ["comet"]), (10, 160, 40, ["comet", "milk"]), (20, 350, 80, ["comet", "barrier", "fury"]),
          (35, 700, 140, ["shock", "milk", "drain"]))  # level, strength of the weapon, bonus in percent, skills


def grown_fighter(system, level, arm, percent, skills, edge=0):
    """The formula of ``hero.sheet`` for a player who took care of everything equally."""
    kind, share = arsenal.SYSTEMS[system], (100 + percent) / 100 * (100 + edge) / 100
    return a_fighter(system, hp=(650 + 190 * level + arm * 14) * share * kind.hp / 100,
                     atk=(52 + 8 * level + arm) * share * kind.atk / 100,
                     defence=(18 + 4 * level + arm * 0.6) * share * kind.guard / 100, crit_damage=160, skills=skills)


def share_of_wins(system, edge=0):
    wins = total = 0
    for other in arsenal.SYSTEMS:
        for growth in GROWTH:
            for seed in range(6):
                state = combat.play_out(combat.begin(grown_fighter(system, *growth, edge), grown_fighter(other, *growth),
                                                     seed * 7 + 1, battles.PVP_LIMIT))
                share = [state["v"][side]["hp"] / state["f"][side]["hp"] for side in (0, 1)]
                wins += state["over"] == "a" or (state["over"] == "time" and share[0] > share[1])
                total += 1
    return wins / total


@pytest.mark.parametrize("system", list(arsenal.SYSTEMS))
def test_strength_decides_more_than_the_kind_of_weapon(system):
    assert 0.3 < share_of_wins(system) < 0.7
    assert share_of_wins(system, edge=15) > 0.7


# --- The campaign ------------------------------------------------------------------------------------------------------

def test_a_new_player_has_a_hero_and_wins_the_first_stage(player, api, now):
    row = hero_of(player)
    assert row.weapon == arsenal.STARTER and len(row.code) == 8
    assert amounts(player) == hero.NEWBIE
    before = api.get("/campaign").get_json()["campaign"]
    assert before["best"] == 0 and len(before["stages"]) == 100 and len(before["chapters"]) == 10
    card = api.get("/campaign/1").get_json()["stage"]
    assert card["open"] and card["power"] > 0 and card["loot"][catalog.COIN] > 0
    ended = fight(api, now, "stage", 1)
    result = ended["view"]["result"]
    assert result["won"] and result["first"] and 1 <= result["stars"] <= 3
    assert amounts(player)[catalog.COIN] == hero.NEWBIE[catalog.COIN] + result["given"][catalog.COIN]
    assert api.get("/campaign").get_json()["campaign"]["best"] == 1


def test_stages_open_one_after_another(player, api):
    assert api.post("/battle", op=op(), mode="stage", ref=2).get_json()["code"] == "locked"
    assert api.post("/battle", op=op(), mode="stage", ref=201).get_json()["code"] == "bad_stage"
    assert api.post("/battle", op=op(), mode="stage", ref="1; drop").get_json()["code"] == "bad_stage"
    assert api.post("/battle", op=op(), mode="cheat", ref="").get_json()["code"] == "bad_action"
    assert api.get("/campaign/999").get_json()["code"] == "bad_stage"


@pytest.fixture
def long_fight(monkeypatch):
    """Both sides last until the first ultimate. At level 1 about one fight in eight is lost before it."""
    begin = combat.begin
    monkeypatch.setattr(combat, "begin", lambda a, b, seed, limit: begin(
        {**a, "hp": a["hp"] * 20}, {**b, "hp": b["hp"] * 20}, seed, limit))


def test_the_client_cannot_decide_a_fight(player, api, now, long_fight):
    view = api.do("/battle", mode="arena", ref="npc_2", won=True, damage=10**9)["view"]
    assert not view["over"]
    early = api.post("/battle/strike", op=op(), battle=view["id"], step=view["step"], tap=view["ring"])
    assert early.get_json()["code"] == "too_early"
    now.forward(seconds=40)
    assert api.post("/battle/strike", op=op(), battle=view["id"], step=5, tap=0).get_json()["code"] == "battle_over"
    first = api.do("/battle/strike", battle=view["id"], step=view["step"], tap=view["ring"], damage=10**9)
    again = api.do("/battle/strike", battle=view["id"], step=view["step"], tap=view["ring"])
    assert again["replayed"] and again["grade"] == first["grade"]
    stored = in_db(lambda db: db.get(LumiBattle, view["id"]))
    assert stored.step == view["step"] + 1
    assert api.post("/battle/strike", op=op(), battle="x" * 24, step=0, tap=0).get_json()["code"] == "no_battle"


def test_nobody_plays_the_fight_of_another(player, api, lumi_db, now):
    view = api.do("/battle", mode="arena", ref="npc_2")["view"]
    _, other = friend(api, lumi_db)
    now.forward(seconds=60)
    assert other.post("/battle/strike", op=op(), battle=view["id"], step=0, tap=0).get_json()["code"] == "no_battle"
    assert other.get("/battle").get_json()["view"] is None


def test_a_fight_survives_a_reload_and_a_new_one_gives_it_up(player, api, long_fight):
    view = api.do("/battle", mode="arena", ref="npc_2")["view"]
    assert not view["over"] and api.get("/battle").get_json()["view"] == view
    fresh = api.do("/battle", mode="stage", ref=1)["view"]
    assert fresh["id"] != view["id"]
    assert in_db(lambda db: db.get(LumiBattle, view["id"]).status) == "void"


def test_a_lost_answer_is_not_a_second_fight(player, api):
    key = op()
    first = api.do("/battle", op=key, mode="stage", ref=1)
    again = api.do("/battle", op=key, mode="stage", ref=1)
    assert again["replayed"] and again["view"]["id"] == first["view"]["id"]
    assert in_db(lambda db: db.query(LumiBattle).count()) == 1


def test_tired_lumi_does_not_fight_and_sleep_comes_first(player, api):
    change(LumiPet, player.id, energy=0)
    assert api.post("/battle", op=op(), mode="stage", ref=1).get_json()["code"] == "tired"
    api.do("/sleep")
    asleep = api.post("/battle", op=op(), mode="stage", ref=1)
    assert asleep.status_code == 409 and asleep.get_json()["code"] != "tired"


def test_neglect_makes_weak_and_care_makes_strong(player, api):
    change(LumiPet, player.id, fullness=0, energy=0, happiness=0)
    weak = api.get("/hero").get_json()["hero"]
    change(LumiPet, player.id, fullness=rules.FULL, energy=rules.FULL, happiness=rules.FULL)
    fresh = api.get("/hero").get_json()["hero"]
    assert weak["condition"] < 100 < fresh["condition"] and weak["power"] < fresh["power"]


def test_the_first_clear_pays_more_and_the_first_ten_open_a_chest(player, api, now):
    strong(player)
    change(LumiHero, player.id, stage_best=9)
    first = fight(api, now, "stage", 10)["view"]["result"]
    assert first["won"] and first["chest"] and first["stars"] == 3
    second = fight(api, now, "stage", 10)["view"]["result"]
    assert second["given"][catalog.COIN] < first["given"][catalog.COIN] and not second["first"]


def test_sweeping_needs_three_stars_and_tickets(player, api, now):
    assert api.post("/campaign/sweep", op=op(), stage=1, times=1).get_json()["code"] == "locked"
    strong(player)
    assert fight(api, now, "stage", 1)["view"]["result"]["stars"] == 3
    coins = amounts(player)[catalog.COIN]
    swept = api.do("/campaign/sweep", stage=1, times=2)
    assert amounts(player)[catalog.COIN] == coins + swept["given"][catalog.COIN]
    assert api.post("/campaign/sweep", op=op(), stage=1, times=1).get_json()["code"] == "not_enough"
    assert api.post("/campaign/sweep", op=op(), stage=1, times=-3).get_json()["code"] == "bad_quantity"


def test_the_tower_goes_up_one_floor_at_a_time(player, api, now):
    strong(player)
    assert fight(api, now, "tower")["view"]["result"]["floor"] == 1
    board = api.get("/tower").get_json()["tower"]
    assert board["best"] == 1 and board["floor"] == 2 and board["rank"] == 1 and len(board["top"]) == 1


def test_every_chapter_is_harder_than_the_one_before():
    conf = lumi_settings.DEFAULTS
    powers = [hero.power_of(battles.stage_foe(stage, conf)) for stage in range(1, battles.STAGES + 1)]
    chapters = [sum(powers[start:start + 10]) for start in range(0, battles.STAGES, 10)]
    assert chapters == sorted(chapters) and len(set(chapters)) == len(chapters)
    assert all(battles.stage_info(stage)["boss"] == (stage % 5 == 0) for stage in range(1, 201))


# --- Weapons --------------------------------------------------------------------------------------------------------------

def test_forging_costs_climbs_and_never_falls(player, api, monkeypatch):
    stock(player, forge_stone=5000, star_coin=500_000)
    monkeypatch.setattr(forge.secrets, "randbelow", lambda limit: 0)
    power = api.get("/hero").get_json()["hero"]["power"]
    done = api.do("/forge", item=arsenal.STARTER, level=0)
    assert done["success"] and done["level"] == 1 and done["power"] > power
    monkeypatch.setattr(forge.secrets, "randbelow", lambda limit: 99)
    change(LumiGear, (player.id, arsenal.STARTER), level=9)
    failed = api.do("/forge", item=arsenal.STARTER, level=9)
    assert not failed["success"] and failed["level"] == 9 and failed["luck"] == arsenal.FORGE_LUCK
    tries = 1
    while not failed["success"]:
        failed = api.do("/forge", item=arsenal.STARTER, level=9)
        tries += 1
    assert failed["level"] == 10 and failed["milestone"] and tries < 12, "luck must end a bad series"


def test_a_double_tap_on_the_anvil_pays_once(player, api):
    stock(player, forge_stone=500, star_coin=50_000)
    key, stones = op(), amounts(player)[catalog.STONE]
    api.do("/forge", op=key, item=arsenal.STARTER, level=0)
    after = amounts(player)[catalog.STONE]
    assert api.do("/forge", op=key, item=arsenal.STARTER, level=0)["replayed"]
    assert amounts(player)[catalog.STONE] == after == stones - arsenal.forge_cost(0)[0]
    assert api.post("/forge", op=op(), item=arsenal.STARTER, level=0).get_json()["code"] in ("changed",)


def test_twenty_fingers_on_one_anvil(player, api, lumi_db):
    """Different keys, one level: the stale ones are refused instead of paying again."""
    stock(player, forge_stone=5000, star_coin=500_000)
    before, answers = amounts(player)[catalog.STONE], []

    def tap():
        try:
            answers.append(forge.enhance(player.id, op(), arsenal.STARTER, 0))
        except pets.ActionError as exc:
            answers.append(exc.code)
        finally:
            models.SessionLocal.remove()

    threads = [threading.Thread(target=tap) for _ in range(20)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    paid = [answer for answer in answers if isinstance(answer, dict)]
    assert before - amounts(player)[catalog.STONE] == len(paid) * arsenal.forge_cost(0)[0]
    assert sum(1 for answer in paid if answer["success"]) == 1


def test_gems_go_in_and_come_out(player, api):
    stock(player, gem_atk_1=3, gem_hp_1=1)
    assert api.post("/forge/socket", op=op(), item=arsenal.STARTER, slot=1, gem="gem_atk_1").get_json()["code"] == "locked"
    base = api.get("/hero").get_json()["hero"]["stats"]["atk"]
    api.do("/forge/socket", item=arsenal.STARTER, slot=0, gem="gem_atk_1")
    assert api.get("/hero").get_json()["hero"]["stats"]["atk"] > base
    assert amounts(player)["gem_atk_1"] == 2
    api.do("/forge/socket", item=arsenal.STARTER, slot=0, gem="gem_hp_1")
    assert amounts(player)["gem_atk_1"] == 3 and "gem_hp_1" not in amounts(player)
    assert api.do("/forge/merge", gem="gem_atk_1")["item"] == "gem_atk_2"
    assert amounts(player)["gem_atk_2"] == 1 and "gem_atk_1" not in amounts(player)
    assert api.post("/forge/merge", op=op(), gem="gem_atk_9").get_json()["code"] == "bad_action"


def test_wearing_needs_owning(player, api):
    assert api.post("/hero/wear", op=op(), slot="weapon", item="bow_phoenix").get_json()["code"] == "not_owned"
    assert api.post("/hero/wear", op=op(), slot="hat", item="bow_phoenix").get_json()["code"] == "bad_action"
    stock(player, bow_phoenix=1, mount_cloud=1)
    power = hero_of(player).power
    assert api.do("/hero/wear", slot="weapon", item="bow_phoenix")["power"] > power
    assert api.post("/hero/wear", op=op(), slot="mount", item="mount_cloud").get_json()["code"] == "stage_too_low"
    change(LumiPetExtra, player.id, stage=2)
    assert api.do("/hero/wear", slot="mount", item="mount_cloud")["item"] == "mount_cloud"
    assert api.do("/hero/wear", slot="mount", item="")["item"] == ""


def test_skills_and_talents_follow_level_and_stage(player, api):
    assert api.post("/hero/skills", op=op(), skills=["comet", "milk"]).get_json()["code"] == "no_slot"
    assert api.post("/hero/skills", op=op(), skills=["breaker"]).get_json()["code"] == "level_too_low"
    assert api.post("/hero/skills", op=op(), skills=["comet", "comet"]).get_json()["code"] == "bad_action"
    assert api.do("/hero/skills", skills=["milk"])["skills"] == ["milk"]
    assert api.post("/hero/talent", op=op(), talent="power").get_json()["code"] == "no_points"
    change(LumiPet, player.id, exp=rules.exp_for_level(10))
    assert api.do("/hero/talent", talent="power")["level"] == 1
    assert api.post("/hero/talent", op=op(), talent="immortal").get_json()["code"] == "locked"
    stock(player, star_coin=1000)
    api.do("/hero/talent/reset")
    assert api.get("/hero").get_json()["hero"]["talent_points"] == 9


# --- Eggs, stars, shards ------------------------------------------------------------------------------------------------------

def test_eggs_follow_the_odds_and_both_guarantees(monkeypatch):
    game = lumi_settings.DEFAULTS["game"]
    draws = [gacha.roll_rarity(game, 0, 0) for _ in range(20_000)]
    for name in arsenal.RANKS:
        assert abs(draws.count(name) / 20_000 - game[f"rate_{name}"] / 1000) < 0.02
    monkeypatch.setattr(gacha.DRAW, "randrange", lambda *_: 0, raising=False)
    assert gacha.roll_rarity(game, game["pity_epic"] - 1, 0) == "epic"
    assert gacha.roll_rarity(game, 0, game["pity_mythic"] - 1) == "mythic"
    assert {code for rarity in arsenal.RANKS for codes in gacha.pool(rarity).values() for code in codes} \
        >= {skin.code for skin in skin_registry.SKIN_REGISTRY[1:]}


def test_hatching_uses_eggs_then_points_and_duplicates_become_shards(player, api, monkeypatch):
    monkeypatch.setattr(gacha, "draw_one", lambda rarity: "lumi_007")
    first = api.do("/gacha", count=1)
    assert first["results"][0]["new"] and amounts(player)["lumi_007"] == 1
    second = api.do("/gacha", count=1)["results"][0]
    assert not second["new"] and second["shards"] == arsenal.DUPLICATE[second["rarity"]]
    out = api.post("/gacha", op=op(), count=1).get_json()
    assert out["code"] == "out_of_stock" and out["price"] == 15
    assert api.post("/gacha", op=op(), count=1, price=15).get_json()["code"] == "not_enough_points"
    assert api.post("/gacha", op=op(), count=1, price=1).status_code == 409
    points.run(lambda db: points.post(db, player.id, 200, kind="staff_adjust", source="qa", biz_key="qa:egg"))
    key = op()
    ten = api.do("/gacha", op=key, count=10, price=15)
    assert len(ten["results"]) == 10 and ten["paid"] == 150
    assert api.do("/gacha", op=key, count=10, price=15)["replayed"]
    assert in_db(lambda db: db.get(LumiPet, player.id).points_balance) == 10 + 200 - 150
    assert hero_of(player).eggs_opened == 12
    assert api.post("/gacha", op=op(), count=10_000).get_json()["code"] == "bad_quantity"


def test_pity_counts_and_resets(player, api, monkeypatch):
    stock(player, gacha_egg=30)
    monkeypatch.setattr(gacha.DRAW, "randrange", lambda *_: 0, raising=False)  # always the most common
    results = [entry["rarity"] for _ in range(2) for entry in api.do("/gacha", count=10)["results"]]
    assert [index for index, rarity in enumerate(results, 1) if rarity == "epic"] == [10, 20]
    status = api.get("/gacha").get_json()["gacha"]
    assert status["epic_in"] == 10 and status["mythic_in"] == 60


def test_stars_shards_and_the_furnace(player, api):
    stock(player, lumi_007=1, star_coin=100_000, bow_frost=1)
    in_db(lambda db: hero.gear(db, player.id, "lumi_007", clock.now()).__setattr__("shards", 500))
    in_db(lambda db: hero.gear(db, player.id, "lumi_008", clock.now()).__setattr__("shards", 500))
    assert api.do("/forge/star", item="lumi_007", star=1)["star"] == 2
    assert api.post("/forge/star", op=op(), item="lumi_007", star=1).get_json()["code"] == "changed"
    assert api.post("/forge/star", op=op(), item="lumi_009", star=1).get_json()["code"] == "not_owned"
    assert api.do("/forge/unlock", item="lumi_008")["item"] == "lumi_008"
    assert api.post("/forge/unlock", op=op(), item="lumi_008").get_json()["code"] == "already_owned"
    assert api.do("/melt", kind="item", item="bow_frost")["essence"] == arsenal.MELT[catalog.ITEMS["bow_frost"].rarity]
    assert "bow_frost" not in amounts(player)
    assert api.post("/melt", op=op(), kind="item", item=arsenal.STARTER).get_json()["code"] == "keep"
    assert api.post("/melt", op=op(), kind="shards", item="lumi_008", quantity=9999).get_json()["code"] == "not_enough_shards"
    assert api.post("/melt", op=op(), kind="shards", item="lumi_008", quantity=-5).get_json()["code"] == "bad_action"


def test_the_shard_shop_turns_every_day(player, api, now):
    stock(player, essence_4d=5000)
    shop = api.get("/exchange").get_json()["shop"]
    assert len(shop["offers"]) == forge.SHOP_SLOTS
    offer = shop["offers"][7]
    for _ in range(forge.SHOP_LIMIT):
        api.do("/exchange", slot=7, item=offer["code"])
    assert api.post("/exchange", op=op(), slot=7, item=offer["code"]).get_json()["code"] == "sold_out"
    now.forward(days=1)
    assert api.get("/exchange").get_json()["shop"]["offers"][7]["left"] == forge.SHOP_LIMIT
    assert forge.offers("2026-12-26") != forge.offers("2026-12-27")
    assert api.post("/exchange", op=op(), slot=0, item="lumi_999").get_json()["code"] == "changed"


def test_a_full_page_of_the_codex_is_a_lasting_bonus(player, api):
    before = api.get("/hero").get_json()["hero"]["power"]
    stock(player, **{skin.code: 1 for skin in skin_registry.of_set(1) if skin.no != 1})
    forms = api.get("/forms").get_json()["forms"]
    assert forms["count"] == 10 and forms["total"] == 100 and forms["pages"][0]["bonus"]["active"] == hero.SET_FULL
    assert api.get("/hero").get_json()["hero"]["power"] > before


# --- AFK --------------------------------------------------------------------------------------------------------------------------

def test_the_bag_fills_for_twelve_hours_and_empties_once(player, api, now):
    assert api.post("/afk/claim", op=op()).get_json()["code"] == "too_early"
    now.forward(hours=12)
    full = api.get("/hero").get_json()["hero"]["afk"]
    now.forward(days=3)
    late = api.get("/hero").get_json()["hero"]["afk"]
    assert full["full"] and late["loot"] == full["loot"]
    key = op()
    claimed = api.do("/afk/claim", op=key)
    assert claimed["given"][catalog.COIN] == full["loot"][catalog.COIN]
    assert api.do("/afk/claim", op=key)["replayed"]
    assert api.post("/afk/claim", op=op()).get_json()["code"] == "too_early"


# --- The arena --------------------------------------------------------------------------------------------------------------------------

def test_arena_fights_move_both_ratings(player, api, lumi_db, now):
    rival, other = friend(api, lumi_db)
    strong(player)
    listed = api.get("/arena").get_json()["arena"]
    foe = next(entry for entry in listed["foes"] if not entry["guard"])
    assert foe["code"] == hero_of(rival).code and "Bình" not in foe["name"]
    result = fight(api, now, "arena", foe["code"])["view"]["result"]
    assert result["won"] and hero_of(player).elo == 1000 + result["change"] and hero_of(rival).elo < 1000
    assert (hero_of(player).wins, hero_of(player).losses) == (1, 0)
    fight(api, now, "arena", foe["code"])
    assert api.post("/battle", op=op(), mode="arena", ref=foe["code"]).get_json()["code"] == "same_foe"
    for _ in range(listed["per_day"] - 2):
        fight(api, now, "arena", "npc_2")
    assert api.post("/battle", op=op(), mode="arena", ref="npc_2").get_json()["code"] == "no_turns"
    chest = api.do("/arena/chest")
    assert chest["given"][catalog.EGG] >= 1
    assert api.post("/arena/chest", op=op()).get_json()["code"] == "already_claimed"


def test_running_away_from_the_arena_is_losing(player, api):
    api.do("/battle", mode="arena", ref="npc_3")
    api.do("/battle", mode="stage", ref=1)
    assert hero_of(player).elo < 1000 and hero_of(player).losses == 1


def test_a_banned_player_is_shown_to_nobody(player, api, lumi_db):
    rival, _ = friend(api, lumi_db)
    db = lumi_db()
    db.add(models.TelegramWalletUser(chat_id="555000222", is_banned=True))
    db.commit()
    code = hero_of(rival).code
    assert all(entry["guard"] for entry in api.get("/arena").get_json()["arena"]["foes"])
    assert api.get(f"/friends/{code}").get_json()["code"] == "no_player"


# --- Bosses -----------------------------------------------------------------------------------------------------------------------------

def to_window(now, hour=20):
    """The next opening of the world boss."""
    midnight = clock.vn_midnight_after(now.value)
    now.value = midnight + hour * 3600 + 60


def test_the_world_boss_opens_on_time_and_pays_by_rank(player, api, lumi_db, now):
    assert api.post("/battle", op=op(), mode="world").get_json()["code"] == "boss_closed"
    rival, other = friend(api, lumi_db)
    strong(player)
    to_window(now)
    change(LumiPet, player.id, last_interacted_at=now.value, settled_at=now.value, energy=rules.FULL)
    mine = fight(api, now, "world")["view"]["result"]
    theirs = fight(other, now, "world")["view"]["result"]
    assert mine["damage"] > theirs["damage"] > 0
    board = api.get("/boss").get_json()["boss"]
    assert board["damage"] == mine["total"] and board["rank"] == 1 and board["left"] == 2 and board["top"][0]["me"]
    boss = in_db(lambda db: db.query(LumiBoss).one())
    assert boss.max_hp - boss.hp == min(boss.max_hp, mine["damage"] + theirs["damage"])
    assert api.post("/boss/claim", op=op(), key=boss.key).get_json()["code"] == "too_early"
    now.forward(hours=2)
    prize = api.do("/boss/claim", key=boss.key)
    assert prize["rank"] == 1 and prize["given"][catalog.EGG] >= 2
    assert api.post("/boss/claim", op=op(), key=boss.key).get_json()["code"] == "already_claimed"
    assert api.get("/boss").get_json()["boss"]["rewards"] == []


def test_the_world_boss_has_three_tries_and_no_late_damage(player, api, now):
    to_window(now)
    change(LumiPet, player.id, last_interacted_at=now.value, settled_at=now.value, energy=rules.FULL)
    configure("boss", health_pct=1000)
    for _ in range(3):
        fight(api, now, "world")
    if in_db(lambda db: db.query(LumiBoss).one().killed_at) is None:
        assert api.post("/battle", op=op(), mode="world").get_json()["code"] == "no_turns"
    key = in_db(lambda db: db.query(LumiBoss).one().key)
    before = in_db(lambda db: db.get(LumiBossDamage, (key, player.id)).damage)
    change(LumiBossDamage, (key, player.id), attempts=2)
    change(LumiBoss, key, hp=10**9, killed_at=None)
    view = api.do("/battle", mode="world")["view"]
    now.forward(hours=5)
    while not view["over"]:
        view = api.do("/battle/strike", battle=view["id"], step=view["step"], tap=0)["view"]
        now.forward(seconds=40)
    if view["step"]:
        assert view["result"]["late"] and in_db(lambda db: db.get(LumiBossDamage, (key, player.id)).damage) == before


# --- Clans -------------------------------------------------------------------------------------------------------------------------------

def found_clan(user, api, name="Thiên Hà Kiếm"):
    change(LumiPet, user.id, exp=rules.exp_for_level(6))
    stock(user, star_coin=clans.CREATE_COST + 6000)
    return api.do("/clan/create", name=name, emblem="dragon", color="F0315F")["clan"]


def test_a_clan_from_founding_to_boss(player, api, lumi_db, now):
    assert api.post("/clan/create", op=op(), name="Thiên Hà Kiếm", emblem="dragon", color="F0315F").get_json()["code"] \
        == "level_too_low"
    clan = found_clan(player, api)
    rival, other = friend(api, lumi_db)
    assert other.get("/clan/list?q=thien ha").get_json()["list"][0]["id"] == clan
    power = hero_of(rival).power
    assert other.do("/clan/join", clan=clan)["power"] > power
    assert other.post("/clan/join", op=op(), clan=clan).get_json()["code"] == "in_clan"
    api.do("/clan/checkin")
    assert api.post("/clan/checkin", op=op()).get_json()["code"] == "already_claimed"
    api.do("/clan/donate", coins=5000)
    assert api.post("/clan/donate", op=op(), coins=100).get_json()["code"] == "limit"
    board = api.get("/clan").get_json()["board"]
    assert board["clan"]["exp"] == 60 and board["clan"]["members"] == 2 and board["role"] == "leader"
    fight(api, now, "clan")
    assert api.post("/battle", op=op(), mode="clan").get_json()["code"] == "no_turns"
    assert api.post("/clan/leave", op=op()).get_json()["code"] == "is_leader"
    assert other.post("/clan/manage", op=op(), action="kick", code=hero_of(player).code).get_json()["code"] == "not_leader"
    api.do("/clan/manage", action="edit", notice="Tối nay săn Boss", emblem="star", color="4F46E5")
    api.do("/clan/manage", action="transfer", code=hero_of(rival).code)
    api.do("/clan/leave")
    other.do("/clan/leave")
    assert in_db(lambda db: (db.query(LumiClan).count(), db.query(LumiClanMember).count())) == (0, 0)


def test_clan_names_are_clean_and_unique(player, api, lumi_db):
    clan = found_clan(player, api)
    rival, other = friend(api, lumi_db)
    change(LumiPet, rival.id, exp=rules.exp_for_level(6))
    stock(rival, star_coin=9000)
    for bad in ("THIÊN  HÀ KIẾM", "thien ha kiem"):
        assert other.post("/clan/create", op=op(), name=bad, emblem="star", color="F0315F").get_json()["code"] == "name_taken"
    for bad in ("ad", "Admin DTH", "t.me/abc", "0987654321", "x" * 21, None):
        assert other.post("/clan/create", op=op(), name=bad, emblem="star", color="F0315F").get_json()["code"] == "bad_text"
    assert amounts(rival)[catalog.COIN] == 9000 + hero.NEWBIE[catalog.COIN], "a refused name costs nothing"
    in_db(lambda db: clans.disband(db, clan) and None)
    assert api.get("/clan").get_json()["board"]["clan"] is None


def test_a_clan_never_grows_over_its_size(player, api, lumi_db):
    clan = found_clan(player, api)
    change(LumiClan, clan, members=clans.capacity(1))
    _, other = friend(api, lumi_db)
    assert other.post("/clan/join", op=op(), clan=clan).get_json()["code"] == "clan_full"


# --- Friends ----------------------------------------------------------------------------------------------------------------------------------

def test_visiting_blessing_and_a_friendly_duel(player, api, lumi_db, now):
    host, other = friend(api, lumi_db)
    code = hero_of(host).code
    home = api.get(f"/friends/{code}").get_json()["home"]
    assert home["name"] and not home["me"] and home["can_link"]
    assert not {"telegram_id", "user_id", "email", "points"} & set(home)
    coins = amounts(host)[catalog.COIN]
    api.do("/friends/bless", code=code)
    assert amounts(host)[catalog.COIN] > coins
    assert api.post("/friends/bless", op=op(), code=code).get_json()["code"] == "already_claimed"
    assert api.post("/friends/bless", op=op(), code=hero_of(player).code).get_json()["code"] == "self"
    elo = hero_of(host).elo
    assert "won" in fight(api, now, "duel", code)["view"]["result"]
    assert hero_of(host).elo == elo
    shown = other.get("/friends").get_json()
    assert len(shown["visitors"]) == 1 and shown["link"].endswith("?start=visit_" + code)
    configure("game", link_mode="main")
    assert "?startapp=visit_" in other.get("/friends").get_json()["link"]


def test_two_souls_and_their_weekly_chain(player, api, lumi_db):
    mate, other = friend(api, lumi_db)
    api.do("/soul/ask", code=hero_of(mate).code)
    ask = other.get("/friends").get_json()["soul"]["asks"][0]
    assert api.post("/soul/answer", op=op(), id=ask["id"], accept=True).get_json()["code"] == "no_ask"
    power = hero_of(mate).power
    assert other.do("/soul/answer", id=ask["id"], accept=True)["power"] > power
    both = api.get("/friends").get_json()["soul"]
    assert both["partner"]["code"] == hero_of(mate).code and len(both["quests"]) == 4
    assert api.post("/soul/quest", op=op(), quest="duo_1").get_json()["code"] == "not_done"
    from services.lumi import counters
    in_db(lambda db: [counters.bump(db, who.id, "visit", clock.now(), 3) for who in (player, mate)] and None)
    assert api.do("/soul/quest", quest="duo_1")["given"][catalog.COIN] == 500
    assert api.post("/soul/quest", op=op(), quest="duo_1").get_json()["code"] == "already_claimed"
    assert other.do("/soul/quest", quest="duo_1")["given"]
    api.do("/soul/part")
    assert other.get("/friends").get_json()["soul"]["partner"] is None


# --- Chests and vouchers -----------------------------------------------------------------------------------------------------------------------------

def test_a_chest_opens_once_and_without_budget_it_is_points(player, api):
    assert api.post("/chests", op=op(), kind="stage", at=10).get_json()["code"] == "locked"
    change(LumiHero, player.id, stage_best=30)
    key = op()
    opened = api.do("/chests", op=key, kind="stage", at=10)
    assert opened["voucher"] is None and opened["points"] > 0 and opened["given"][catalog.STONE] > 0
    assert api.do("/chests", op=key, kind="stage", at=10)["replayed"]
    assert api.post("/chests", op=op(), kind="stage", at=10).get_json()["code"] == "already_claimed"
    assert api.post("/chests", op=op(), kind="stage", at=11).get_json()["code"] == "bad_action"
    with lumi_settings.new_session() as db:
        assert points.audit_balances(db) == [] and db.query(LumiVoucherGrant).count() == 0


def test_vouchers_stay_inside_the_daily_cap(player, api, now):
    configure("voucher", enabled=True, chance_pct=100, daily_amount=30_000, daily_count=50, min_amount=10_000,
              max_amount=10_000, per_user_30d=20)
    change(LumiHero, player.id, stage_best=100)
    wins = [api.do("/chests", kind="stage", at=at)["voucher"] for at in range(10, 60, 10)]
    assert [bool(win) for win in wins] == [True, True, True, False, False]
    shown = api.get("/chests").get_json()["vouchers"]
    assert [entry["left"] for entry in shown] == [10_000] * 3
    with lumi_settings.new_session() as db:
        rows = db.query(models.RefundVoucher).all()
        assert sum(row.amount for row in rows) == 30_000 and all(row.status == "ACTIVE" for row in rows)
        assert db.query(LumiVoucherDay).one().amount == 30_000
    now.forward(days=1)
    assert api.do("/chests", kind="stage", at=60)["voucher"]


def test_the_cap_holds_when_everybody_opens_at_once(lumi_db, api, now):
    configure("voucher", enabled=True, chance_pct=100, daily_amount=25_000, daily_count=3, min_amount=5_000, max_amount=9_000,
              per_user_30d=5)
    users = []
    for index in range(8):
        user = add_user(lumi_db(), telegram_id=f"5550003{index:02d}", name=f"Khách {index}")
        Api(api.client, user.telegram_id).do("/open")
        change(LumiHero, user.id, stage_best=10)
        users.append(user)
    failures = []

    def open_it(user):
        try:
            vouchers.open_chest(user.id, op(), "stage", 10)
        except Exception as exc:  # noqa: BLE001 - reported below
            failures.append(repr(exc))
        finally:
            models.SessionLocal.remove()

    threads = [threading.Thread(target=open_it, args=(user,)) for user in users]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert failures == []
    with lumi_settings.new_session() as db:
        day, grants = db.query(LumiVoucherDay).one(), db.query(LumiVoucherGrant).all()
        assert day.count == len(grants) <= 3 and day.amount == sum(row.amount for row in grants) <= 25_000


# --- Presents ------------------------------------------------------------------------------------------------------------------------------------------------

def test_presents_for_one_and_for_all(player, api, lumi_db, now):
    rival, other = friend(api, lumi_db)
    key = op()
    one = gifts.create(key, user_id=player.id, title="Trứng Sao", items=[["gacha_egg", 3]], amount=20, actor="qa")
    assert gifts.create(key, user_id=player.id, title="Trứng Sao", items=[["gacha_egg", 3]], amount=20, actor="qa")["replayed"]
    everybody = gifts.create(op(), user_id=None, title="Quà Giáng Sinh", items=[["lumi_050", 1]], actor="qa", days=1)
    assert len(api.get("/gifts").get_json()["gifts"]) == 2 and len(other.get("/gifts").get_json()["gifts"]) == 1
    eggs = amounts(player)[catalog.EGG]
    opened = api.do("/gifts", gift=one["id"])
    assert opened["points"] == 20 and amounts(player)[catalog.EGG] == eggs + 3
    assert api.post("/gifts", op=op(), gift=one["id"]).get_json()["code"] == "already_claimed"
    assert other.post("/gifts", op=op(), gift=one["id"]).get_json()["code"] == "no_gift"
    assert api.do("/gifts", gift=everybody["id"])["given"] == {"lumi_050": 1}
    now.forward(days=2)
    assert other.post("/gifts", op=op(), gift=everybody["id"]).get_json()["code"] == "no_gift"
    with lumi_settings.new_session() as db:
        assert db.query(LumiGiftClaim).count() == 2 and points.audit_balances(db) == []


def test_bad_presents_are_refused(player):
    for bad in ({"items": [["nothing", 1]]}, {"items": [["gacha_egg", -1]]}, {"amount": 10**9}, {"title": ""}, {"days": 0},
                {"items": [], "amount": 0}):
        with pytest.raises(pets.ActionError):
            gifts.create(op(), **{"user_id": player.id, "title": "Quà", "items": [["gacha_egg", 1]], "actor": "qa", **bad})


# --- Together --------------------------------------------------------------------------------------------------------------------------------------------------

def test_two_accounts_become_one_adventure(lumi_db, api, player):
    from models_growth_security import ensure_growth_security_tables
    from services.account_linking import link_identity

    ensure_growth_security_tables()
    stock(player, bow_phoenix=1, gem_atk_1=1)
    in_db(lambda db: hero.gear(db, player.id, "bow_phoenix", clock.now()).__setattr__("level", 8))
    change(LumiHero, player.id, stage_best=12, elo=1300)
    in_db(lambda db: db.add(LumiStage(user_id=player.id, stage=1, stars=3, clears=2, first_at=clock.now())))
    clan = found_clan(player, api)
    db = lumi_db()
    target = add_user(db, telegram_id="", email="chi@example.com")
    assert link_identity(db, target, telegram_id="555000111") == "merged"
    db.commit()
    with lumi_settings.new_session() as fresh:
        kept = fresh.query(LumiHero).one()
        assert (kept.user_id, kept.stage_best, kept.elo) == (target.id, 12, 1300)
        assert fresh.query(LumiGear).filter_by(code="bow_phoenix").one().level == 8
        assert fresh.get(LumiClan, clan).owner_id == target.id and fresh.query(LumiClanMember).one().role == "leader"
        assert fresh.query(LumiInventory).filter_by(item_code=arsenal.STARTER).one().quantity == 1
    assert api.do("/open")["hub"]["adventure"]["stage_best"] == 12


def test_the_share_card_carries_the_own_invitation(player, api):
    card = api.get("/card").get_json()["card"]
    assert card["link"].startswith("https://t.me/") and card["invite"] in card["link"]
    size = len(card["qr"])
    assert size >= 21 and all(len(row) == size and set(row) <= {"0", "1"} for row in card["qr"])


def test_switched_off_adventure_leaves_the_pet_alone(player, api):
    configure("game", enabled=False)
    assert api.post("/battle", op=op(), mode="stage", ref=1).get_json()["code"] == "game_off"
    assert api.do("/touch", kind="pet")["rewarded"]
    assert api.get("/state").get_json()["hub"]["adventure"]["on"] is False


def test_every_point_of_the_adventure_is_in_the_ledger(player, api, now):
    strong(player)
    change(LumiHero, player.id, stage_best=100)
    for at in (10, 20, 30):
        api.do("/chests", kind="stage", at=at)
    with lumi_settings.new_session() as db:
        kinds = {row.kind for row in db.query(LumiLedger).filter_by(user_id=player.id)}
        assert "adventure" in kinds and points.audit_balances(db) == []
