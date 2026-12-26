"""Fights: the campaign, the tower, the arena, friendly duels and the shared bosses.

The server plays the whole fight (``combat``). A fight is stored as the state before its latest part, so the same
request always shows the same part again, and rewards are paid in the transaction that ends the fight.
One player has at most one open fight; beginning another one gives the old one up.
"""
from __future__ import annotations

import json
import random
import secrets

from sqlalchemy import func

from models_lumi import LumiBattle, LumiHero, LumiPet, LumiQuestClaim, LumiStage
from services.lumi import arsenal, catalog, clock, combat, counters, hero, pets, rules, settings as lumi_settings
from services.lumi.skin_registry import SETS, SKIN_REGISTRY

STAGES = 200
NORMAL = 100                     # after these the same hundred comes back as nightmares
PVE_LIMIT, PVP_LIMIT, BOSS_LIMIT = 60_000, 50_000, 30_000
QUICK_MS = 25_000                # a win this fast earns the third star too
FASTEST = 2.4                    # nobody can watch a part faster than this
KEEP = 2 * 86400
SYSTEM_ORDER = ("blade", "reaper", "bow", "cannon", "staff", "aegis")
REPLAY_PCT = 40
SWEEP_MAX = 10
ELO_K = 32
ARENA_REACH = 400                # nobody further away can be attacked
SAME_FOE = 2                     # fights against one opponent in a day
GUARDS = (("npc_1", "Lính Gác DTH", -60, 92), ("npc_2", "Vệ Binh Holo", 0, 100), ("npc_3", "Tinh Anh Tesseract", 70, 108))


# --- Enemies ------------------------------------------------------------------------------------------------

def _weapon_for(system: str, element: str) -> str:
    mine = [weapon for weapon in arsenal.WEAPONS.values() if weapon.system == system]
    return next((weapon.code for weapon in mine if weapon.element == element), mine[len(element) % 3].code)


def _foe(name: str, skin, strength: float, *, boss=False, mount="") -> dict:
    """``strength`` is how far along the player is expected to be: 1 is the first minute, 60 the very end."""
    system = SYSTEM_ORDER[(skin.no * 5 + skin.set_no) % 6]
    kind = arsenal.SYSTEMS[system]
    growth = 1 + strength * 0.012
    attack = (46 + 8.6 * strength) * growth * (1.12 if boss else 1) * kind.atk / 100
    health = (640 + 185 * strength) * growth * (1.3 if boss else 0.9) * kind.hp / 100
    guard = (16 + 5.2 * strength) * growth * kind.guard / 100
    pool = ("comet", "barrier", "shock", "freeze", "fury", "drain", "breaker")
    count = (2 if strength < 25 else 3) if boss else 0 if strength < 5 else 1
    skills = [pool[(skin.no + step * 3) % len(pool)] for step in range(count)]
    stage = 1 + min(4, int(strength // 12))
    return combat.fighter(name=name, skin=skin.code, weapon=_weapon_for(system, skin.element), system=system,
                          element=skin.element, hp=health, atk=attack, defence=guard, speed=kind.speed,
                          crit=8 + int(strength // 10), crit_damage=150, reflect=kind.reflect,
                          skills=list(dict.fromkeys(skills)), boss=boss, mount=mount, stage=stage,
                          level=max(1, int(strength)))


def stage_strength(stage: int) -> float:
    return stage * 0.4 + max(0, stage - 100) * 0.1


def stage_info(stage: int) -> dict:
    skin = SKIN_REGISTRY[(stage - 1) % NORMAL]
    place = (stage - 1) % 10 + 1
    return {"stage": stage, "chapter": (stage - 1) // 10 % 10 + 1, "place": place, "hard": stage > NORMAL,
            "boss": place in (5, 10), "skin": skin.code, "name": skin.name, "element": skin.element}


def stage_foe(stage: int, conf: dict) -> dict:
    info, skin = stage_info(stage), SKIN_REGISTRY[(stage - 1) % NORMAL]
    name = f"Trùm {skin.name}" if info["boss"] else skin.name
    mount = ("mount_board", "mount_cloud", "mount_saucer", "mount_dragon")[stage // 10 % 4] if info["place"] == 10 else ""
    return _tuned(_foe(name, skin, stage_strength(stage), boss=info["boss"], mount=mount), conf)


def _tuned(foe: dict, conf: dict) -> dict:
    percent = conf["game"]["difficulty_pct"]
    return {**foe, "hp": max(1, foe["hp"] * percent // 100), "atk": max(1, foe["atk"] * percent // 100)}


def floor_foe(floor: int, conf: dict) -> dict:
    """The tower has no top: every floor is a little stronger, with a boss on every fifth."""
    skin = random.Random(f"tower:{floor}").choice(SKIN_REGISTRY)
    boss = floor % 5 == 0
    return _tuned(_foe(f"{'Trùm' if boss else 'Lính'} tầng {floor}", skin, floor * 0.52 + floor * floor * 0.0012, boss=boss), conf)


# --- Rewards of the campaign and the tower ------------------------------------------------------------------------

def stage_loot(stage: int, first: bool, draw) -> tuple[dict, dict]:
    """(items, shards of forms). ``draw`` is a random source; the first clear pays in full."""
    boss = stage_info(stage)["boss"]
    share = 100 if first else REPLAY_PCT
    loot = {catalog.COIN: (70 + 11 * stage) * share // 100, catalog.STONE: max(1, (3 + stage // 7) * share // 100),
            "exp": max(1, (10 + stage * 2 // 3) * share // 100)}
    if boss:
        loot = {code: amount * 2 for code, amount in loot.items()}
    if first or draw.randrange(100) < (30 if boss else 12):
        level = 1 + min(2, stage // 70)
        if boss or draw.randrange(100) < 40:
            loot[f"{draw.choice(list(arsenal.GEMS))}_{level}"] = 1
    if draw.randrange(100) < 10:
        loot["star_mochi"] = 1
    shards = {}
    if stage > 1 and (first or draw.randrange(100) < (45 if boss else 25)):
        shards[SKIN_REGISTRY[(stage - 1) % NORMAL].code] = 4 if boss else 2
    return loot, shards


def tower_loot(floor: int) -> dict:
    loot = {catalog.STONE: 5 + floor // 3, catalog.COIN: 90 + 12 * floor, "exp": 12 + floor // 2}
    if floor % 5 == 0:
        loot[catalog.ESSENCE] = 5 + floor // 5
    if floor % 10 == 0:
        loot[catalog.EGG] = 1
    return loot


def _give(db, pet, loot: dict, shards: dict, now: int) -> dict:
    given = hero.pay_out(db, pet, loot, now)
    for code, amount in shards.items():
        hero.gear(db, pet.user_id, code, now).shards += amount
    return {"given": given, "shards": [{"code": code, "name": catalog.skin_name(code), "quantity": amount}
                                       for code, amount in shards.items()]}


# --- Reading ---------------------------------------------------------------------------------------------------

def campaign(db, user_id: str, conf: dict) -> dict:
    stars = {row.stage: row.stars for row in db.query(LumiStage).filter(LumiStage.user_id == user_id)}
    row = hero.of(db, user_id)
    return {"best": row.stage_best, "total": STAGES, "stars": stars, "energy": conf["game"]["energy_cost"],
            "chapters": [{"chapter": number, "name": chapter, "set": name, "short": short}
                         for number, name, short, chapter in SETS],
            "stages": [stage_info(stage) for stage in range(1, NORMAL + 1)],
            "tickets": pets.inventory_of(db, user_id).get(catalog.TICKET, 0)}


def stage_card(db, user_id: str, conf: dict, stage: int) -> dict:
    """An enemy before the fight: element, strength and what it leaves behind."""
    if not 1 <= stage <= STAGES:
        raise pets.ActionError("bad_stage", "Không có ải này.", 404)
    foe, row = stage_foe(stage, conf), db.get(LumiStage, (user_id, stage))
    best = hero.of(db, user_id).stage_best
    return {**stage_info(stage), "power": hero.power_of(foe), "weapon": foe["weapon"], "mount": foe["mount"],
            "system": foe["system"], "stars": row.stars if row else 0, "clears": row.clears if row else 0,
            "open": stage <= best + 1, "loot": stage_loot(stage, not row, _Median())[0]}


class _Median:
    """Shows the certain part of a reward."""

    def randrange(self, *_):
        return 99

    def choice(self, options):
        return options[0]


def tower(db, user_id: str, conf: dict) -> dict:
    row = hero.of(db, user_id)
    floor = row.tower_best + 1
    foe = floor_foe(floor, conf)
    banned = hero.banned_ids(db)
    top = [hero.public_card(db, pet, found) for found, pet in db.query(LumiHero, LumiPet).join(
        LumiPet, LumiPet.user_id == LumiHero.user_id).filter(LumiHero.tower_best > 0).order_by(
        LumiHero.tower_best.desc(), LumiHero.tower_at, LumiHero.user_id).limit(20 + len(banned)).all()
        if found.user_id not in banned][:20]
    ahead = db.query(func.count(LumiHero.user_id)).filter(
        (LumiHero.tower_best > row.tower_best)
        | ((LumiHero.tower_best == row.tower_best) & (LumiHero.tower_at < (row.tower_at or 0)))).scalar()
    return {"best": row.tower_best, "floor": floor, "energy": conf["game"]["energy_cost"],
            "foe": {"name": foe["name"], "skin": foe["skin"], "element": foe["element"], "weapon": foe["weapon"],
                    "system": foe["system"], "power": hero.power_of(foe), "boss": foe["boss"]},
            "loot": tower_loot(floor), "rank": int(ahead) + 1 if row.tower_best else None, "top": top}


# --- The arena ------------------------------------------------------------------------------------------------------

def _used(db, user_id: str, metric: str, now: int) -> int:
    day = counters.day_key(now)
    return counters.read(db, user_id, [day]).get((day, metric), 0)


def arena(db, user_id: str, conf: dict, now: int | None = None) -> dict:
    now = clock.now() if now is None else now
    row = hero.of(db, user_id)
    day, banned = clock.vn_day(now), hero.banned_ids(db)
    near = db.query(LumiHero, LumiPet).join(LumiPet, LumiPet.user_id == LumiHero.user_id).filter(
        LumiHero.user_id != user_id, LumiHero.power > 0, LumiHero.elo.between(row.elo - ARENA_REACH, row.elo + ARENA_REACH),
        LumiPet.last_interacted_at >= now - 30 * 86400).order_by(
        func.abs(LumiHero.elo - row.elo), LumiHero.user_id).limit(12).all()
    near = [(found, pet) for found, pet in near if found.user_id not in banned]
    random.Random(f"{user_id}:{day}:{row.wins + row.losses}").shuffle(near)
    foes = []
    for found, pet in near[:4]:
        win, lose = _elo_change(row.elo, found.elo)
        foes.append({**hero.public_card(db, pet, found), "win": win, "lose": lose, "guard": False})
    for code, name, shift, percent in GUARDS[:max(0, 3 - len(foes))]:
        guard = _guard(db, user_id, row, code, conf)
        win, lose = _elo_change(row.elo, row.elo + shift)
        foes.append({"code": code, "name": name, "skin": guard["skin"], "weapon": guard["weapon"], "mount": "",
                     "level": guard["level"], "stage": guard["stage"], "power": hero.power_of(guard),
                     "elo": max(0, row.elo + shift), "tier": hero.tier_of(max(0, row.elo + shift)), "win": win // 2,
                     "lose": lose // 2, "guard": True})
    top = [{**hero.public_card(db, pet, found), "me": found.user_id == user_id} for found, pet in db.query(
        LumiHero, LumiPet).join(LumiPet, LumiPet.user_id == LumiHero.user_id).filter(
        LumiHero.wins + LumiHero.losses > 0).order_by(LumiHero.elo.desc(), LumiHero.user_id).limit(
        20 + len(banned)).all() if found.user_id not in banned][:20]
    week = counters.week_key(now)
    fought = counters.read(db, user_id, [week]).get((week, "arena"), 0)
    return {"elo": row.elo, "tier": hero.tier_of(row.elo), "wins": row.wins, "losses": row.losses,
            "left": max(0, conf["game"]["arena_per_day"] - _used(db, user_id, "arena", now)),
            "per_day": conf["game"]["arena_per_day"], "foes": foes, "top": top,
            "tiers": [{"from": start, "name": name} for start, name in hero.TIERS],
            "chest": {"fought": fought, "need": CHEST_FIGHTS, "claimed": _chest_claimed(db, user_id, week),
                      "loot": chest_loot(hero.tier_of(row.elo)["rank"])}}


CHEST_FIGHTS = 5


def chest_loot(rank: int) -> dict:
    return {catalog.COIN: 400 + 400 * rank, catalog.STONE: 20 + 15 * rank, catalog.EGG: 1 + rank // 2,
            catalog.ESSENCE: 10 + 15 * rank}


def _chest_claimed(db, user_id: str, week: str) -> bool:
    return db.get(LumiQuestClaim, (user_id, "arena_chest", week)) is not None


def open_arena_chest(user_id: str, op_key: str) -> dict:
    """Once a week, for five arena fights, by rank."""
    def change(db, pet, conf, now):
        week = counters.week_key(now)
        if _chest_claimed(db, user_id, week):
            raise pets.ActionError("already_claimed", "Rương hạng tuần này đã mở rồi.")
        if counters.read(db, user_id, [week]).get((week, "arena"), 0) < CHEST_FIGHTS:
            raise pets.ActionError("not_done", f"Đánh đủ {CHEST_FIGHTS} trận đấu trường trong tuần để mở rương.")
        db.add(LumiQuestClaim(user_id=user_id, quest="arena_chest", period=week, points=0, claimed_at=now))
        db.flush()
        rank = hero.tier_of(hero.ensure(db, user_id, now).elo)["rank"]
        return {"given": hero.pay_out(db, pet, chest_loot(rank), now)}

    return pets.act(user_id, "arena_chest", op_key, {}, change)


def _elo_change(mine: int, other: int) -> tuple[int, int]:
    expected = 1 / (1 + 10 ** ((other - mine) / 400))
    return max(1, round(ELO_K * (1 - expected))), max(1, round(ELO_K * expected))


def _guard(db, user_id: str, row: LumiHero, code: str, conf: dict) -> dict:
    """A training guard about as strong as the player. Only fills the list while few players are near."""
    _, name, _, percent = next(guard for guard in GUARDS if guard[0] == code)
    pet = db.get(LumiPet, user_id)
    mine = hero.sheet(db, pet, row, conf, clock.now(), rested=True)["fighter"]
    skin = random.Random(f"{code}:{user_id}:{row.wins + row.losses}").choice(SKIN_REGISTRY)
    system = SYSTEM_ORDER[skin.no % 6]
    kind, own = arsenal.SYSTEMS[system], arsenal.SYSTEMS[mine["system"]]
    return combat.fighter(name=name, skin=skin.code, weapon=_weapon_for(system, skin.element), system=system,
                          element=skin.element, hp=mine["hp"] * percent * kind.hp // (own.hp * 100),
                          atk=mine["atk"] * percent * kind.atk // (own.atk * 100),
                          defence=mine["def"] * kind.guard // own.guard, speed=kind.speed, crit=10,
                          crit_damage=mine["cdmg"], reflect=kind.reflect, skills=mine["skills"], stage=mine["stage"],
                          level=mine["level"])


def find_by_code(db, code) -> tuple[LumiHero, LumiPet]:
    text = str(code or "").strip().upper()
    found = db.query(LumiHero, LumiPet).join(LumiPet, LumiPet.user_id == LumiHero.user_id).filter(
        LumiHero.code == text).first() if 6 <= len(text) <= 12 else None
    if found is None or found[0].user_id in hero.banned_ids(db):
        raise pets.ActionError("no_player", "Không tìm thấy người chơi này.", 404)
    return found


# --- Starting ----------------------------------------------------------------------------------------------------------

def _need_energy(pet, conf: dict) -> None:
    pets._need_awake(pet, "xuất trận")
    cost = conf["game"]["energy_cost"] * rules.TICKS
    if pet.energy < cost:
        raise pets.ActionError("tired", "LUMI mệt rồi. Cho bé ngủ hoặc sạc Pin Siêu Tốc trước đã nhé.")
    pet.energy = rules.add(pet.energy, -cost)


def _prepare(db, pet, row: LumiHero, conf: dict, now: int, mode: str, ref: str) -> tuple[dict, int, dict]:
    """Check that this fight may begin and pay its price. Returns (enemy, time limit, what to remember)."""
    from services.lumi import bosses

    user_id = pet.user_id
    if mode == "stage":
        stage = int(ref) if ref.isdigit() else 0
        if not 1 <= stage <= STAGES:
            raise pets.ActionError("bad_stage", "Không có ải này.", 404)
        if stage > row.stage_best + 1:
            raise pets.ActionError("locked", "Vượt ải trước đó đã nhé.")
        _need_energy(pet, conf)
        return stage_foe(stage, conf), PVE_LIMIT, {}
    if mode == "tower":
        _need_energy(pet, conf)
        floor = row.tower_best + 1
        return floor_foe(floor, conf), PVE_LIMIT, {"floor": floor}
    if mode == "arena":
        pets._need_awake(pet, "xuất trận")
        if _used(db, user_id, "arena", now) >= conf["game"]["arena_per_day"]:
            raise pets.ActionError("no_turns", "Hôm nay bạn đã hết lượt đấu trường.", 409)
        if ref in {guard[0] for guard in GUARDS}:
            foe, shift = _guard(db, user_id, row, ref, conf), next(guard[2] for guard in GUARDS if guard[0] == ref)
            win, lose = (value // 2 for value in _elo_change(row.elo, row.elo + shift))
            meta = {"win": win, "lose": lose}
        else:
            other, their_pet = find_by_code(db, ref)
            if other.user_id == user_id:
                raise pets.ActionError("self", "Không thể đấu với chính mình.")
            if abs(other.elo - row.elo) > ARENA_REACH:
                raise pets.ActionError("too_far", "Đối thủ này lệch hạng quá xa.")
            if _used(db, user_id, f"foe_{other.code}", now) >= SAME_FOE:
                raise pets.ActionError("same_foe", f"Mỗi ngày chỉ đấu một đối thủ {SAME_FOE} trận.")
            foe = hero.sheet(db, their_pet, other, conf, now, rested=True,
                             name=hero.public_card(db, their_pet, other)["name"])["fighter"]
            win, lose = _elo_change(row.elo, other.elo)
            meta = {"win": win, "lose": lose, "foe": other.user_id}
            counters.bump(db, user_id, f"foe_{other.code}", now)
        counters.bump(db, user_id, "arena", now)
        hero.change_elo(db, user_id, -meta["lose"], losses=1)  # Leaving a fight is losing it; a win gives this back.
        return foe, PVP_LIMIT, meta
    if mode == "duel":
        pets._need_awake(pet, "giao hữu")
        other, their_pet = find_by_code(db, ref)
        if other.user_id == user_id:
            raise pets.ActionError("self", "Không thể đấu với chính mình.")
        foe = hero.sheet(db, their_pet, other, conf, now, rested=True,
                         name=hero.public_card(db, their_pet, other, friend=True)["name"])["fighter"]
        return foe, PVP_LIMIT, {"foe": other.user_id}
    if mode in ("world", "clan"):
        pets._need_awake(pet, "săn Boss")
        return bosses.enter(db, pet, row, conf, now, mode)
    raise pets.ActionError("bad_action", "Kiểu trận không hợp lệ.", 400)


def start(user_id: str, op_key: str, mode, ref="") -> dict:
    if not isinstance(mode, str) or not isinstance(ref, (str, int)) or isinstance(ref, bool) or len(str(ref)) > 16:
        raise pets.ActionError("bad_action", "Trận đấu không hợp lệ.", 400)
    ref = str(ref)

    def change(db, pet, conf, now):
        if not conf["game"]["enabled"]:
            raise pets.ActionError("game_off", "Khu chiến đấu đang bảo trì. Quay lại sau nhé.", 503)
        row = hero.ensure(db, user_id, now)
        mine = hero.sheet(db, pet, row, conf, now)["fighter"]
        hero.refresh_power(db, pet, row, conf, now)  # A level gained elsewhere; the boss's health follows this number.
        foe, limit, meta = _prepare(db, pet, row, conf, now, mode, ref)
        db.query(LumiBattle).filter(LumiBattle.user_id == user_id, LumiBattle.status == "open").update(
            {"status": "void", "finished_at": now}, synchronize_session=False)
        begun = combat.begin(mine, foe, secrets.randbelow(2 ** 31), limit)
        battle = LumiBattle(id=secrets.token_hex(12), user_id=user_id, mode=mode, ref=ref, status="open", result="{}",
                            state=json.dumps({"before": begun, "grade": None, "meta": meta}), step=0, part_at=now,
                            part_ms=0, created_at=now)
        db.add(battle)
        db.flush()
        return {"battle": battle.id, **_advance(db, pet, row, conf, now, battle)}

    return _with_view(user_id, pets.act(user_id, "battle", op_key, {"mode": mode, "ref": ref}, change))


def _advance(db, pet, row, conf, now: int, battle: LumiBattle) -> dict:
    """Play the stored part and settle the fight when it was the last one."""
    stored = json.loads(battle.state)
    after, events = combat.advance(stored["before"], stored["grade"])
    battle.part_at, battle.part_ms = now, combat.duration(stored["before"], after, events)
    if not after["over"]:
        db.flush()
        return {"over": ""}
    result = _settle(db, pet, row, conf, now, battle, stored["meta"], after)
    battle.status, battle.finished_at = "done", now
    battle.result = json.dumps(result, ensure_ascii=False)
    db.flush()
    return {"over": after["over"], "won": result["won"]}


def strike(user_id: str, battle_id, step, tap) -> dict:
    """The tap on the ring that ended part ``step``. Sent twice, it shows the same next part twice."""
    if not isinstance(battle_id, str) or len(battle_id) != 24 or not battle_id.isalnum() or isinstance(step, bool) \
            or not isinstance(step, int) or not 0 <= step < 100:
        raise pets.ActionError("bad_action", "Trận đấu không hợp lệ.", 400)

    def change(db, pet, conf, now):
        battle = db.get(LumiBattle, battle_id)
        if battle is None or battle.user_id != user_id:
            raise pets.ActionError("no_battle", "Không tìm thấy trận đấu này.", 404)
        if battle.status != "open" or battle.step != step:
            raise pets.ActionError("battle_over", "Trận đấu này đã kết thúc.")
        if now - battle.part_at < battle.part_ms / 1000 / FASTEST - 1:
            raise pets.ActionError("too_early", "Chờ thanh Nộ đầy đã nhé.", 409)
        stored = json.loads(battle.state)
        after, _ = combat.advance(stored["before"], stored["grade"])
        grade = combat.grade_of(after["ring"], tap)
        battle.state = json.dumps({"before": after, "grade": grade, "meta": stored["meta"]})
        battle.step = step + 1
        return {"battle": battle.id, "grade": grade,
                **_advance(db, pet, hero.ensure(db, user_id, now), conf, now, battle)}

    return _with_view(user_id, pets.act(user_id, "strike", f"strike-{battle_id}-{step}", {}, change))


def _with_view(user_id: str, answer: dict) -> dict:
    with lumi_settings.new_session() as db:
        return {**answer, "view": view(db, user_id, answer["battle"])}


def view(db, user_id: str, battle_id: str | None = None) -> dict | None:
    """The part of a fight that is on screen now, or the open fight when no id is given."""
    query = db.query(LumiBattle).filter(LumiBattle.user_id == user_id)
    battle = (query.filter(LumiBattle.id == battle_id) if battle_id else query.filter(LumiBattle.status == "open")
              .order_by(LumiBattle.created_at.desc())).first()
    if battle is None:
        return None
    stored = json.loads(battle.state)
    before = stored["before"]
    after, events = combat.advance(before, stored["grade"])
    return {"id": battle.id, "mode": battle.mode, "ref": battle.ref, "step": battle.step, "status": battle.status,
            "fighters": before["f"], "limit": before["limit"], "from": before["t"],
            "start": [{"hp": live["hp"], "sh": live["sh"], "rg": live["rg"]} for live in before["v"]],
            "events": events, "ring": after["ring"], "over": after["over"], "until": after["t"],
            "result": json.loads(battle.result) if battle.status == "done" else None}


# --- Ending ------------------------------------------------------------------------------------------------------------

def _settle(db, pet, row: LumiHero, conf: dict, now: int, battle: LumiBattle, meta: dict, after: dict) -> dict:
    from services.lumi import bosses

    mode, user_id = battle.mode, pet.user_id
    left = after["v"][0]["hp"] * 100 // after["f"][0]["hp"]
    won = after["over"] == "a"
    if after["over"] == "time" and mode in ("arena", "duel"):  # The healthier one wins on time.
        won = left > after["v"][1]["hp"] * 100 // after["f"][1]["hp"]
    base = {"won": won, "left": left, "ms": after["t"], "damage": after["dealt"][0], "grades": after["grades"]}
    counters.bump(db, user_id, "fight", now)
    if won:
        counters.bump(db, user_id, "win", now)
    draw = random.SystemRandom()
    if mode == "stage":
        return {**base, **_settle_stage(db, pet, row, now, int(battle.ref), won, left, after["t"], draw)}
    if mode == "tower":
        if not won:
            return {**base, **_give(db, pet, {catalog.COIN: 25, "exp": 2}, {}, now), "floor": meta["floor"]}
        fresh = meta["floor"] > row.tower_best
        if fresh:
            row.tower_best, row.tower_at = meta["floor"], now
            counters.bump(db, user_id, "tower", now)
        return {**base, **_give(db, pet, tower_loot(meta["floor"]) if fresh else {}, {}, now), "floor": meta["floor"]}
    if mode == "arena":
        if won:
            hero.change_elo(db, user_id, meta["win"] + meta["lose"], wins=1, losses=-1)
            if meta.get("foe"):
                hero.change_elo(db, meta["foe"], -(meta["lose"] // 2 + 1), losses=1)
        elif meta.get("foe"):
            hero.change_elo(db, meta["foe"], meta["lose"] // 2 + 1, wins=1)
        db.refresh(row)
        loot = {catalog.COIN: 160 if won else 60, "exp": 12 if won else 5, catalog.ESSENCE: 4 if won else 1}
        return {**base, **_give(db, pet, loot, {}, now), "elo": row.elo, "change": meta["win"] if won else -meta["lose"],
                "tier": hero.tier_of(row.elo)}
    if mode == "duel":
        rewarded = _used(db, user_id, "duel", now) < 3
        counters.bump(db, user_id, "duel", now)
        return {**base, **_give(db, pet, {catalog.COIN: 40, "exp": 3} if rewarded else {}, {}, now)}
    return {**base, **bosses.finish(db, pet, conf, now, mode, meta, after["dealt"][0])}


def _settle_stage(db, pet, row: LumiHero, now: int, stage: int, won: bool, left: int, ms: int, draw) -> dict:
    if not won:
        return {**_give(db, pet, {catalog.COIN: 20 + stage, "exp": 2}, {}, now), "stage": stage, "stars": 0}
    stars = 1 + (left >= 50) + (left >= 80 or ms <= QUICK_MS)
    record = db.get(LumiStage, (pet.user_id, stage))
    first = record is None
    if first:
        db.add(LumiStage(user_id=pet.user_id, stage=stage, stars=stars, clears=1, first_at=now))
    else:
        record.stars, record.clears = max(record.stars, stars), record.clears + 1
    row.stage_best = max(row.stage_best, stage)
    counters.bump(db, pet.user_id, "stage_win", now)
    if stage_info(stage)["boss"]:
        counters.bump(db, pet.user_id, "stage_boss", now)
    db.flush()
    loot, shards = stage_loot(stage, first, draw)
    return {**_give(db, pet, loot, shards, now), "stage": stage, "stars": stars, "first": first,
            "chest": first and stage % 10 == 0}


def sweep(user_id: str, op_key: str, stage, times) -> dict:
    """Collect again from stages that were won with three stars, one ticket each."""
    if any(isinstance(value, bool) or not isinstance(value, int) for value in (stage, times)) or not 1 <= times <= SWEEP_MAX:
        raise pets.ActionError("bad_quantity", f"Mỗi lần càn quét từ 1 đến {SWEEP_MAX} lượt.", 400)

    def change(db, pet, conf, now):
        hero.ensure(db, user_id, now)
        record = db.get(LumiStage, (user_id, stage))
        if record is None or record.stars < 3:
            raise pets.ActionError("locked", "Đạt 3 sao ở ải này trước khi càn quét nhé.")
        hero.spend(db, user_id, {catalog.TICKET: times})
        draw, total, shards = random.SystemRandom(), {}, {}
        for _ in range(times):
            loot, pieces = stage_loot(stage, False, draw)
            for code, amount in loot.items():
                total[code] = total.get(code, 0) + amount
            for code, amount in pieces.items():
                shards[code] = shards.get(code, 0) + amount
        record.clears += times
        counters.bump(db, user_id, "stage_win", now, times)
        return {**_give(db, pet, total, shards, now), "stage": stage, "times": times}

    return pets.act(user_id, "sweep", op_key, {"stage": stage, "times": times}, change)


def purge(db, now: int) -> int:
    return db.query(LumiBattle).filter(LumiBattle.created_at < now - KEEP).delete(synchronize_session=False)
