"""Bosses that many players bring down together: the World Boss at fixed hours, the Clan Boss once a week.

A boss is one row. Everybody fights a copy that is as dangerous as they are strong, and what they deal is taken
from the shared health with one UPDATE. Its health follows the strength of the players who were active lately, so a
small server can win too. Rewards are claimed after the end, by rank.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

from sqlalchemy import case, func, update
from sqlalchemy.exc import IntegrityError

from models_lumi import LumiBoss, LumiBossDamage, LumiClan, LumiClanMember, LumiHero, LumiPet
from services.lumi import arsenal, catalog, clock, combat, counters, hero, pets, points, settings as lumi_settings
from services.lumi.skin_registry import ELEMENTS

GRACE = 90              # a fight that began in time may end this much later; then rewards open
CLAIM_DAYS = 8
DAMAGE_PER_POWER = 4    # what one fight deals for each point of strength, from simulations
WORLD_NAME = "Đại Ma Thần Hư Không"
WORLD_SKIN, CLAN_SKIN = "lumi_059", "lumi_098"
CLAN_NAME = "Boss Bang: Hỗn Độn Thái Cực"
CLAN_EXP = 400
WORLD_LOOT = (  # up to rank, reward, points
    (1, {catalog.EGG: 4, catalog.STONE: 150, catalog.COIN: 4000, catalog.ESSENCE: 100}, 15),
    (3, {catalog.EGG: 3, catalog.STONE: 100, catalog.COIN: 2500, catalog.ESSENCE: 60}, 10),
    (10, {catalog.EGG: 2, catalog.STONE: 70, catalog.COIN: 1600, catalog.ESSENCE: 35}, 5),
    (50, {catalog.EGG: 1, catalog.STONE: 45, catalog.COIN: 1000, catalog.ESSENCE: 20}, 0),
    (10**9, {catalog.STONE: 25, catalog.COIN: 600, catalog.ESSENCE: 10}, 0),
)
CLAN_LOOT = {catalog.EGG: 2, catalog.STONE: 60, catalog.COIN: 1500, catalog.ESSENCE: 40}


# --- When -----------------------------------------------------------------------------------------------------

def world_window(conf: dict, now: int) -> tuple[int, int]:
    """(start, end) of the window that is open now, or of the next one."""
    windows = lumi_settings.parse_windows(conf["boss"]["windows"])
    midnight = clock.vn_midnight_after(now) - 86400
    for day in (0, 1):
        for start, end in windows:
            if now < midnight + day * 86400 + end * 60:
                return midnight + day * 86400 + start * 60, midnight + day * 86400 + end * 60
    raise AssertionError("tomorrow always has a window")


def _week(now: int) -> tuple[int, int, str]:
    moment = datetime.fromtimestamp(now, clock.VN).replace(hour=0, minute=0, second=0, microsecond=0)
    monday = moment - timedelta(days=moment.weekday())
    return int(monday.timestamp()), int((monday + timedelta(days=7)).timestamp()), counters.week_key(now)[2:]


def world_key(start: int) -> str:
    return f"world:{datetime.fromtimestamp(start, clock.VN):%Y-%m-%d:%H%M}"


def element_of(start: int) -> str:
    """Another element every window, so another weapon is best."""
    return list(ELEMENTS)[start // 1800 % len(ELEMENTS)]


# --- How strong -------------------------------------------------------------------------------------------------

def _health(powers: list[int], fights: int, share: float, percent: int) -> int:
    """Enough for ``share`` of everybody's fights, but never out of reach of the few who come."""
    if not powers:
        powers = [600]
    total = sum(powers) * fights * share
    return max(2000, int(max(total, max(powers) * min(fights, 3) * 0.7) * DAMAGE_PER_POWER * percent / 100))


def _world_health(db, conf: dict, now: int) -> int:
    powers = [int(value) for (value,) in hero.active_since(db, now - 7 * 86400).with_entities(LumiHero.power)
              .order_by(LumiHero.power.desc()).limit(5000)]
    return _health(powers, conf["boss"]["attempts"], 0.3, conf["boss"]["health_pct"])


def _clan_health(db, clan_id: int, conf: dict) -> int:
    powers = [int(value) for (value,) in db.query(LumiHero.power).join(
        LumiClanMember, LumiClanMember.user_id == LumiHero.user_id).filter(LumiClanMember.clan_id == clan_id)]
    return _health(powers, 7, 0.4, conf["boss"]["health_pct"])


def _ensure(db, key: str, kind: str, start: int, end: int, health, now: int, clan_id: int | None = None) -> LumiBoss:
    row = db.get(LumiBoss, key)
    if row is not None:
        return row
    size = health()
    row = LumiBoss(key=key, kind=kind, clan_id=clan_id, starts_at=start, ends_at=end, max_hp=size, hp=size, created_at=now)
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
        return row
    except IntegrityError:
        return db.get(LumiBoss, key, populate_existing=True)


def _boss_fighter(mine: dict, name: str, skin: str, element: str, boss: LumiBoss, mount: str) -> dict:
    """As dangerous as the player is tough: it needs about half a minute to win."""
    blow = mine["hp"] / 24
    guard = mine["def"]
    attack = (blow + math.sqrt(blow * blow + 4 * blow * guard)) / 2
    system = "staff" if boss.kind == "world" else "reaper"
    weapon = next(code for code, weapon in arsenal.WEAPONS.items() if weapon.system == system and weapon.rarity == "mythic")
    foe = combat.fighter(name=name, skin=skin, weapon=weapon, system=system, element=element, hp=boss.max_hp, atk=attack,
                         defence=mine["atk"] * 0.3, speed=arsenal.SYSTEMS[system].speed, crit=5, crit_damage=140,
                         skills=["comet"], boss=True, mount=mount, stage=5, level=99)
    return {**foe, "left": int(boss.hp)}


def enter(db, pet, row: LumiHero, conf: dict, now: int, mode: str) -> tuple[dict, int, dict]:
    """Called by ``battles`` inside its transaction."""
    from services.lumi.battles import BOSS_LIMIT

    mine = hero.sheet(db, pet, row, conf, now)["fighter"]
    if mode == "world":
        start, end = world_window(conf, now)
        if not conf["boss"]["enabled"] or now < start:
            raise pets.ActionError("boss_closed", "Đại Ma Thần chưa xuất hiện. Xem giờ mở cửa nhé.", 409, opens_at=start)
        boss = _ensure(db, world_key(start), "world", start, end, lambda: _world_health(db, conf, now), now)
        limit, name, skin, element, mount = (conf["boss"]["attempts"], WORLD_NAME, WORLD_SKIN, element_of(start),
                                             "mount_throne")
    else:
        member = db.get(LumiClanMember, pet.user_id)
        if member is None:
            raise pets.ActionError("no_clan", "Gia nhập một bang hội để đánh Boss Bang nhé.")
        start, end, week = _week(now)
        boss = _ensure(db, f"clan:{member.clan_id}:{week}", "clan", start, end,
                       lambda: _clan_health(db, member.clan_id, conf), now, member.clan_id)
        limit, name, skin, element, mount = 1, CLAN_NAME, CLAN_SKIN, element_of(start), "mount_dragon"
        day = counters.day_key(now)
        if counters.read(db, pet.user_id, [day]).get((day, "clan_boss"), 0) >= 1:
            raise pets.ActionError("no_turns", "Mỗi ngày đánh Boss Bang một lượt. Mai quay lại nhé.")
        counters.bump(db, pet.user_id, "clan_boss", now)
    if boss.hp <= 0:
        raise pets.ActionError("boss_dead", "Boss đã bị hạ gục. Chờ nhận thưởng nhé.")
    damage = db.get(LumiBossDamage, (boss.key, pet.user_id))
    if damage is None:
        damage = LumiBossDamage(boss_key=boss.key, user_id=pet.user_id, damage=0, attempts=0, updated_at=now)
        db.add(damage)
    if mode == "world" and damage.attempts >= limit:
        raise pets.ActionError("no_turns", f"Mỗi khung giờ có {limit} lượt săn Boss. Bạn đã dùng hết.")
    damage.attempts, damage.updated_at = damage.attempts + 1, now
    db.flush()
    return _boss_fighter(mine, name, skin, element, boss, mount), BOSS_LIMIT, {"key": boss.key}


def finish(db, pet, conf: dict, now: int, mode: str, meta: dict, dealt: int) -> dict:
    """Take the damage from the shared health. A fight that ended too late counts for nothing."""
    boss = db.get(LumiBoss, meta["key"], populate_existing=True)
    counters.bump(db, pet.user_id, "boss", now)
    loot = {catalog.COIN: 120, "exp": 10, catalog.STONE: 5}
    late = now > boss.ends_at + GRACE
    if not late and dealt > 0:
        row = LumiBoss
        db.execute(update(row).where(row.key == boss.key).values(
            hp=case((row.hp > dealt, row.hp - dealt), else_=0)).execution_options(synchronize_session=False))
        mine = LumiBossDamage
        db.execute(update(mine).where(mine.boss_key == boss.key, mine.user_id == pet.user_id).values(
            damage=mine.damage + dealt, updated_at=now).execution_options(synchronize_session=False))
        fell = db.execute(update(row).where(row.key == boss.key, row.hp <= 0, row.killed_at.is_(None)).values(
            killed_at=now).execution_options(synchronize_session=False)).rowcount
        if fell and boss.kind == "clan":
            db.execute(update(LumiClan).where(LumiClan.id == boss.clan_id).values(exp=LumiClan.exp + CLAN_EXP)
                       .execution_options(synchronize_session=False))
        db.refresh(boss)
    return {"given": hero.pay_out(db, pet, loot, now), "shards": [], "late": late,
            "boss": {"hp": int(boss.hp), "max": int(boss.max_hp), "killed": boss.killed_at is not None},
            "total": int(db.query(LumiBossDamage.damage).filter(
                LumiBossDamage.boss_key == boss.key, LumiBossDamage.user_id == pet.user_id).scalar() or 0)}


# --- Ranking and rewards ----------------------------------------------------------------------------------------------

def ranking(db, key: str, limit: int = 20, me: str = "") -> list[dict]:
    banned = hero.banned_ids(db)
    rows = db.query(LumiBossDamage, LumiHero, LumiPet).join(LumiHero, LumiHero.user_id == LumiBossDamage.user_id).join(
        LumiPet, LumiPet.user_id == LumiBossDamage.user_id).filter(
        LumiBossDamage.boss_key == key, LumiBossDamage.damage > 0).order_by(
        LumiBossDamage.damage.desc(), LumiBossDamage.user_id).limit(limit + len(banned)).all()
    return [{**hero.public_card(db, pet, row), "damage": int(damage.damage), "me": damage.user_id == me}
            for damage, row, pet in rows if damage.user_id not in banned][:limit]


def rank_of(db, damage: LumiBossDamage) -> int:
    row = LumiBossDamage
    return 1 + int(db.query(func.count(row.user_id)).filter(row.boss_key == damage.boss_key, (
        (row.damage > damage.damage) | ((row.damage == damage.damage) & (row.user_id < damage.user_id)))).scalar())


def _ended(boss: LumiBoss, now: int) -> bool:
    return now > (boss.killed_at or boss.ends_at) + GRACE


def reward_of(db, boss: LumiBoss, damage: LumiBossDamage) -> dict:
    """What this player earned. A boss that got away still pays two thirds."""
    rank = rank_of(db, damage)
    if boss.kind == "world":
        _, loot, bonus = next(entry for entry in WORLD_LOOT if rank <= entry[0])
    else:
        loot, bonus = dict(CLAN_LOOT), 0
    if boss.killed_at is None:
        loot, bonus = {code: max(1, amount * 2 // 3) for code, amount in loot.items()}, 0
    return {"rank": rank, "loot": dict(loot), "points": bonus if lumi_settings.points_enabled() else 0,
            "killed": boss.killed_at is not None}


def rewards(db, user_id: str, now: int) -> list[dict]:
    """Bosses that are over and whose reward is still waiting."""
    rows = db.query(LumiBossDamage, LumiBoss).join(LumiBoss, LumiBoss.key == LumiBossDamage.boss_key).filter(
        LumiBossDamage.user_id == user_id, LumiBossDamage.damage > 0, LumiBossDamage.claimed_at.is_(None),
        LumiBoss.created_at > now - CLAIM_DAYS * 86400 - 7 * 86400).order_by(LumiBoss.created_at).all()
    return [{"key": boss.key, "kind": boss.kind, "damage": int(damage.damage), **reward_of(db, boss, damage)}
            for damage, boss in rows if _ended(boss, now) and now < boss.ends_at + CLAIM_DAYS * 86400]


def claim(user_id: str, op_key: str, key) -> dict:
    if not isinstance(key, str) or not 5 < len(key) <= 48:
        raise pets.ActionError("bad_action", "Không có Boss này.", 404)

    def change(db, pet, conf, now):
        boss, damage = db.get(LumiBoss, key), db.get(LumiBossDamage, (key, user_id))
        if boss is None or damage is None or not damage.damage:
            raise pets.ActionError("no_reward", "Bạn chưa gây sát thương lên Boss này.", 404)
        if damage.claimed_at:
            raise pets.ActionError("already_claimed", "Bạn đã nhận thưởng Boss này rồi.")
        if not _ended(boss, now):
            raise pets.ActionError("too_early", "Bảng xếp hạng đang chốt. Chờ một lát nhé.")
        if now >= boss.ends_at + CLAIM_DAYS * 86400:
            raise pets.ActionError("expired", "Phần thưởng này đã hết hạn.")
        prize = reward_of(db, boss, damage)
        damage.claimed_at = now
        db.flush()
        if prize["points"]:
            points.post(db, user_id, prize["points"], kind="adventure", source="boss", biz_key=f"boss:{key}:{user_id}",
                        ref=key[:64], note=f"Hạng {prize['rank']} săn Boss Thế Giới")
        return {"given": hero.pay_out(db, pet, prize["loot"], now), "points": prize["points"], "rank": prize["rank"]}

    return pets.act(user_id, "boss_reward", op_key, {"key": key}, change)


# --- What the screens show -------------------------------------------------------------------------------------------------

def world(db, user_id: str, conf: dict, now: int | None = None) -> dict:
    now = clock.now() if now is None else now
    start, end = world_window(conf, now)
    boss = db.get(LumiBoss, world_key(start))
    mine = db.get(LumiBossDamage, (boss.key, user_id)) if boss else None
    size = int(boss.max_hp) if boss else _world_health(db, conf, now)
    return {"enabled": conf["boss"]["enabled"], "name": WORLD_NAME, "skin": WORLD_SKIN, "element": element_of(start),
            "open": conf["boss"]["enabled"] and start <= now < end and not (boss and boss.killed_at), "starts_at": start,
            "ends_at": end, "windows": conf["boss"]["windows"], "hp": int(boss.hp) if boss else size, "max": size,
            "killed": bool(boss and boss.killed_at), "attempts": conf["boss"]["attempts"],
            "left": max(0, conf["boss"]["attempts"] - (mine.attempts if mine else 0)),
            "damage": int(mine.damage) if mine else 0, "rank": rank_of(db, mine) if mine and mine.damage else None,
            "top": ranking(db, boss.key, me=user_id) if boss else [], "rewards": rewards(db, user_id, now),
            "table": [{"to": to if to < 10**6 else None, "loot": loot,
                       "points": bonus if lumi_settings.points_enabled() else 0} for to, loot, bonus in WORLD_LOOT]}


def clan(db, user_id: str, clan_id: int, conf: dict, now: int) -> dict:
    start, end, week = _week(now)
    boss = db.get(LumiBoss, f"clan:{clan_id}:{week}")
    mine = db.get(LumiBossDamage, (boss.key, user_id)) if boss else None
    day = counters.day_key(now)
    size = int(boss.max_hp) if boss else _clan_health(db, clan_id, conf)
    return {"name": CLAN_NAME, "skin": CLAN_SKIN, "element": element_of(start), "ends_at": end,
            "hp": int(boss.hp) if boss else size, "max": size, "killed": bool(boss and boss.killed_at),
            "left": 0 if counters.read(db, user_id, [day]).get((day, "clan_boss"), 0) else 1,
            "damage": int(mine.damage) if mine else 0, "top": ranking(db, boss.key, 10, user_id) if boss else [],
            "loot": CLAN_LOOT}
