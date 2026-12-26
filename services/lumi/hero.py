"""The fighter behind a pet: what it carries, how strong it is, what it has learned.

``sheet`` is the only place that turns level, evolution, skin, weapon, gems, mount, talents, collection, clan, soul
link and the state of the pet into numbers. Battles, the profile and the ranking all read it.
"""
from __future__ import annotations

import json
import secrets

from sqlalchemy import case, or_, update
from sqlalchemy.exc import IntegrityError

import models
from models_lumi import (LumiBattle, LumiBossDamage, LumiClan, LumiClanMember, LumiGear, LumiGift, LumiGiftClaim,
                         LumiHero, LumiInventory, LumiPet, LumiSoul, LumiStage, LumiVisit, LumiVoucherGrant)
from services.lumi import arsenal, care, catalog, clock, combat, perks, pets, profile, rules
from services.lumi.skin_registry import BY_CODE, SETS, SKIN_REGISTRY

TIER_POWER = (0, 8, 18, 30, 45)              # percent for evolution 1-5
SET_STATS = {1: ("atk",), 2: ("hp",), 3: ("def",), 4: ("atk",), 5: ("hp",), 6: ("def",), 7: ("atk",), 8: ("hp",),
             9: ("def",), 10: ("atk", "hp", "def")}
SET_FULL, SET_HALF = 6, 2                    # percent for ten and for five skins of a set
SOUL_POWER = 5
RESONANCE = 8                                # weapon and skin of one element
CLASSIC_ELEMENT = {"classic": "light", "cyber": "thunder", "myth": "fire", "royal": "light", "cosmos": "dark",
                   "element": "ice", "festival": "fire"}
RESET_COST = 500
NEWBIE = {arsenal.STARTER: 1, catalog.EGG: 2, catalog.TICKET: 2, catalog.COIN: 500, catalog.STONE: 20}  # once
STAT_NAMES = {"atk": "Công", "hp": "Máu", "def": "Thủ"}
_CODE = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


# --- Rows ---------------------------------------------------------------------------------------------------

def ensure(db, user_id: str, now: int) -> LumiHero:
    """The hero of a pet, created with a starter sword. Safe when two requests create it at once."""
    row = db.get(LumiHero, user_id)
    if row is not None:
        return row
    for _ in range(5):
        row = LumiHero(user_id=user_id, code="".join(secrets.choice(_CODE) for _ in range(8)),
                       weapon=arsenal.STARTER, mount="", skills=json.dumps(["comet"]), talents="{}", afk_since=now,
                       pity_epic=0, pity_mythic=0, eggs_opened=0, power=0, elo=1000, wins=0, losses=0, stage_best=0,
                       tower_best=0, reminder_on=True, reminded_day="", created_at=now, updated_at=now)
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            break
        except IntegrityError:
            found = db.get(LumiHero, user_id, populate_existing=True)
            if found is not None:
                return found
    else:
        raise pets.ActionError("busy", "Hệ thống đang bận. Thử lại nhé.", 503)
    if not pets.inventory_of(db, user_id).get(arsenal.STARTER):
        for code, quantity in NEWBIE.items():
            pets.give(db, user_id, catalog.ITEMS[code], quantity)
    return row


def of(db, user_id: str) -> LumiHero:
    row = db.get(LumiHero, user_id)
    if row is None:
        raise pets.ActionError("no_hero", "Mở lại LUMI từ bot để bắt đầu phiêu lưu nhé.", 404)
    return row


def gear_of(db, user_id: str) -> dict[str, LumiGear]:
    return {row.code: row for row in db.query(LumiGear).filter(LumiGear.user_id == user_id)}


def gear(db, user_id: str, code: str, now: int) -> LumiGear:
    """The growth row of one thing, created when it is first needed. The caller holds the pet's lock."""
    row = db.get(LumiGear, (user_id, code))
    if row is None:
        row = LumiGear(user_id=user_id, code=code, star=1, level=0, luck=0, shards=0, gems="[]", updated_at=now)
        db.add(row)
        db.flush()
    return row


def read_list(text) -> list:
    try:
        data = json.loads(text or "[]")
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def element_of(skin: str) -> str:
    if skin in BY_CODE:
        return BY_CODE[skin].element
    return CLASSIC_ELEMENT.get(catalog.skin_meta(skin)[0], "light")


def spend(db, user_id: str, costs: dict) -> None:
    """Take materials or refuse with what is missing. Nothing is taken unless everything is there."""
    have = pets.inventory_of(db, user_id)
    for code, amount in costs.items():
        if amount and have.get(code, 0) < amount:
            raise pets.ActionError("not_enough", f"Cần {amount:,} {catalog.ITEMS[code].name}, bạn có {have.get(code, 0):,}."
                                   .replace(",", "."), 409, item=code, need=amount, have=have.get(code, 0))
    for code, amount in costs.items():
        if amount and not pets.take(db, user_id, code, amount):
            raise pets.ActionError("not_enough", f"Không đủ {catalog.ITEMS[code].name}.", 409, item=code)


def pay_out(db, pet, loot: dict, now: int) -> dict:
    """Give a bundle: item codes, ``exp``. Returns what really arrived, for the screen."""
    given = {}
    for code, amount in loot.items():
        if amount <= 0:
            continue
        if code == "exp":
            before = pet.exp
            pets._reward(db, pet, {"exp": amount}, now)
            given["exp"] = pet.exp - before
        else:
            pets.give(db, pet.user_id, catalog.ITEMS[code], amount)
            given[code] = amount
    return given


# --- Strength -------------------------------------------------------------------------------------------------

def owned_forms(db, user_id: str) -> set[str]:
    codes = {code for (code,) in db.query(LumiInventory.item_code).filter(
        LumiInventory.user_id == user_id, LumiInventory.quantity > 0, LumiInventory.item_code.in_(list(BY_CODE)))}
    return codes | {catalog.FIRST_FORM.code}


def set_bonus(forms: set[str]) -> dict:
    """Percent for attack, health and defence from full and half full pages of the codex."""
    total = {"atk": 0, "hp": 0, "def": 0}
    for number, *_ in SETS:
        have = sum(1 for skin in SKIN_REGISTRY if skin.set_no == number and skin.code in forms)
        share = SET_FULL if have == 10 else SET_HALF if have >= 5 else 0
        for stat in SET_STATS[number]:
            total[stat] += share
    return total


def weapon_strength(weapon: arsenal.Weapon, star: int, level: int) -> float:
    base = arsenal.WEAPON_POWER[weapon.rarity] * (100 + arsenal.STAR_BONUS * (star - 1)) / 100
    reached = sum(1 for mark in arsenal.MILESTONES if level >= mark)
    return (base * (1 + 0.12 * level) + 4 * level) * (1 + 0.05 * reached)


def talents_of(row: LumiHero) -> dict[str, int]:
    return {code: max(0, min(arsenal.TALENTS[code][3], int(value))) for code, value in perks.read_json(row.talents).items()
            if code in arsenal.TALENTS}


def slots_of(stage: int) -> int:
    return sum(1 for need in arsenal.SLOT_STAGES if stage >= need)


def clan_level_of(db, user_id: str) -> int:
    from services.lumi import clans

    row = db.query(LumiClan.exp).join(LumiClanMember, LumiClanMember.clan_id == LumiClan.id).filter(
        LumiClanMember.user_id == user_id).first()
    return clans.level_of(row[0]) if row else 0


def sheet(db, pet, row: LumiHero, conf: dict, now: int, *, rested: bool = False, name: str = "") -> dict:
    """``{"fighter", "power", "stats", "sources"}``. ``rested`` leaves the mood out: nobody is attacked while weak."""
    extra = care.extra_of(db, pet.user_id)
    level, stage = rules.level_of(pet.exp), extra.stage if extra else 1
    grown = gear_of(db, pet.user_id)
    weapon = arsenal.WEAPONS.get(row.weapon) or arsenal.WEAPONS[arsenal.STARTER]
    system = arsenal.SYSTEMS[weapon.system]
    mount = arsenal.MOUNTS.get(row.mount)
    talents = talents_of(row)
    rarity = catalog.skin_meta(pet.skin)[1]
    element = element_of(pet.skin)

    def star(code):
        return grown[code].star if code in grown else 1

    def starred(value, code):
        return value * (100 + arsenal.STAR_BONUS * (star(code) - 1)) / 100

    everywhere = {
        "Hình thái": TIER_POWER[stage - 1], "Hóa hình": starred(arsenal.SKIN_POWER[rarity], pet.skin),
        "Thú cưỡi": starred(mount.power, mount.code) if mount else 0, "Bang hội": clan_level_of(db, pet.user_id),
        "Song Tinh": SOUL_POWER if row.soul_id else 0,
    }
    codex = set_bonus(owned_forms(db, pet.user_id))
    percent = {stat: sum(everywhere.values()) + codex[stat] for stat in ("atk", "hp", "def")}
    percent["atk"] += 2 * talents.get("power", 0)
    percent["hp"] += 2 * talents.get("vigor", 0)
    percent["def"] += 2 * talents.get("guard", 0)
    crit, speed = 10 + talents.get("crit", 0), system.speed + (mount.speed if mount else 0)
    weapon_level = grown[weapon.code].level if weapon.code in grown else 0
    for code in read_list(grown[weapon.code].gems) if weapon.code in grown else ():
        found = arsenal.gem_of(code)
        if not found:
            continue
        _name, stat, values, _color = arsenal.GEMS[found[0]]
        if stat == "crit":
            crit += values[found[1] - 1]
        elif stat == "spd":
            speed += values[found[1] - 1]
        else:
            percent[stat] += values[found[1] - 1]
    if weapon.element == element:
        percent["atk"] += RESONANCE
    buffs = perks.active_buffs(extra, now)
    for stat in ("atk", "hp"):
        percent[stat] += int(buffs.get(f"battle_{stat}", {}).get("pct") or 0)

    condition = 100
    if not rested:
        shown = pets._shown_stats(pet, extra, now, perks.at_pace(perks.of_pet(pet, extra), conf))[1]
        condition = 80 + sum(rules.shown(value) for value in shown.values()) * 26 // 400  # 80 empty, 106 full

    arm = weapon_strength(weapon, star(weapon.code), weapon_level)
    attack = (52 + 8 * level + arm) * (100 + percent["atk"]) / 100 * system.atk / 100 * condition / 100
    health = (650 + 190 * level + arm * 14) * (100 + percent["hp"]) / 100 * system.hp / 100 * condition / 100
    guard = (18 + 4 * level + arm * 0.6) * (100 + percent["def"]) / 100 * system.guard / 100
    crit_damage = 150 + 5 * stage
    known = [code for code in read_list(row.skills) if code in arsenal.SKILLS and arsenal.SKILLS[code].level <= level]
    fighter = combat.fighter(
        name=name or f"{profile.name_of(profile.of(db, pet.user_id))} của {pet.owner_nickname}", skin=pet.skin, weapon=weapon.code, system=weapon.system,
        element=element, hp=health, atk=attack, defence=guard, speed=speed, crit=crit, crit_damage=crit_damage,
        life=talents.get("life", 0), reflect=system.reflect + 2 * talents.get("reflect", 0),
        rage=5 * talents.get("rage", 0), immortal=bool(talents.get("immortal")), skills=known[:slots_of(stage)],
        mount=mount.code if mount else "", stage=stage, level=level)
    return {"fighter": fighter, "power": power_of(fighter), "condition": condition,
            "stats": {"atk": fighter["atk"], "hp": fighter["hp"], "def": fighter["def"], "speed": fighter["spd"],
                      "crit": fighter["crit"] + system.crit, "crit_damage": crit_damage},
            "sources": [{"name": label, "value": round(value, 1)} for label, value in
                        (*everywhere.items(), ("Sổ tay sưu tập", max(codex.values()))) if value]}


def power_of(fighter: dict) -> int:
    strike = fighter["atk"] * (1 + fighter["crit"] * (fighter["cdmg"] - 100) / 10_000) * fighter["spd"] / 100
    return int(fighter["hp"] * 0.09 + strike * 3.4 + fighter["def"] * 2.2)


def refresh_power(db, pet, row: LumiHero, conf: dict, now: int) -> int:
    """Keep the ranking's number true. Mood and soup are left out, so it does not flicker."""
    db.flush()
    value = sheet(db, pet, row, conf, now, rested=True)["power"]
    if row.power != value:
        row.power, row.updated_at = value, now
        db.flush()
    return value


# --- What the screens show ----------------------------------------------------------------------------------------

TIERS = ((0, "Đồng"), (1100, "Bạc"), (1250, "Vàng"), (1450, "Tinh Anh"), (1700, "Cao Thủ"), (2000, "Thách Đấu DTH"))


def tier_of(elo: int) -> dict:
    index = max(number for number, (start, _) in enumerate(TIERS) if elo >= start)
    return {"rank": index, "name": TIERS[index][1], "next": TIERS[index + 1][0] if index + 1 < len(TIERS) else None}


def gear_view(row: LumiGear | None) -> dict:
    return {"star": row.star if row else 1, "level": row.level if row else 0, "luck": row.luck if row else 0,
            "shards": row.shards if row else 0, "gems": read_list(row.gems) if row else []}


def view(db, pet, conf: dict, now: int | None = None) -> dict:
    """The hero of the customer, complete."""
    from services.lumi import idle

    now = clock.now() if now is None else now
    row = of(db, pet.user_id)
    owned, grown = pets.inventory_of(db, pet.user_id), gear_of(db, pet.user_id)
    extra = care.extra_of(db, pet.user_id)
    level, stage = rules.level_of(pet.exp), extra.stage if extra else 1
    facts = sheet(db, pet, row, conf, now)
    talents = talents_of(row)
    spent = sum(talents.values())
    wallet = {code: owned.get(code, 0) for code in (catalog.COIN, catalog.STONE, catalog.ESSENCE, catalog.EGG,
                                                    catalog.TICKET)}
    return {
        "code": row.code, "power": facts["power"], "stats": facts["stats"], "condition": facts["condition"],
        "sources": facts["sources"], "level": level, "stage": stage, "element": facts["fighter"]["element"],
        "skin": pet.skin, "skin_star": gear_view(grown.get(pet.skin))["star"],
        "weapon": row.weapon, "weapon_gear": gear_view(grown.get(row.weapon)), "mount": row.mount,
        "skills": facts["fighter"]["skills"], "slots": slots_of(stage),
        "skill_book": [{"code": skill.code, "name": skill.name, "text": skill.text, "level": skill.level,
                        "cooldown": skill.cooldown, "open": level >= skill.level} for skill in arsenal.SKILLS.values()],
        "talents": [{"code": code, "name": name, "text": text.format(step * max(1, talents.get(code, 0))),
                     "level": talents.get(code, 0), "max": top, "need": need, "open": spent >= need}
                    for code, (name, text, step, top, need) in arsenal.TALENTS.items()],
        "talent_points": max(0, level - 1 - spent), "reset_cost": RESET_COST if spent else 0,
        "elo": row.elo, "tier": tier_of(row.elo), "wins": row.wins, "losses": row.losses,
        "stage_best": row.stage_best, "tower_best": row.tower_best, "wallet": wallet,
        "afk": idle.status(row, conf, now), "soul": bool(row.soul_id), "reminder": row.reminder_on,
        "battle": db.query(LumiBattle.id).filter(LumiBattle.user_id == pet.user_id, LumiBattle.status == "open")
        .order_by(LumiBattle.created_at.desc()).limit(1).scalar(),
    }


def armory(db, user_id: str) -> dict:
    """Weapons, mounts and gems with their growth, owned or not."""
    owned, grown = pets.inventory_of(db, user_id), gear_of(db, user_id)

    def entry(code, thing, **more):
        have = bool(owned.get(code))
        growth = gear_view(grown.get(code))
        cost = arsenal.STAR_COST.get(growth["star"] + 1)
        forge = arsenal.forge_cost(growth["level"]) if growth["level"] < arsenal.MAX_FORGE else None
        return {"code": code, "name": thing.name, "rarity": thing.rarity, "text": thing.text, "owned": have, **growth,
                "star_cost": {"shards": cost[0], "coins": cost[1]} if cost else None,
                "unlock": arsenal.UNLOCK[thing.rarity], "melt": arsenal.MELT[thing.rarity],
                "forge": {"stones": forge[0], "coins": forge[1],
                          "chance": min(100, arsenal.FORGE_CHANCE[growth["level"]] + growth["luck"])}
                if forge and "system" in more else None, **more}

    return {
        "systems": [{"code": system.code, "name": system.name, "text": system.text, "ultimate": system.ultimate,
                     "ult_text": system.ult_text} for system in arsenal.SYSTEMS.values()],
        "weapons": [entry(code, weapon, system=weapon.system, element=weapon.element, colors=list(weapon.colors),
                          sockets=arsenal.sockets_of(grown[code].level if code in grown else 0))
                    for code, weapon in arsenal.WEAPONS.items()],
        "mounts": [entry(code, mount, speed=mount.speed, power=mount.power, colors=list(mount.colors))
                   for code, mount in arsenal.MOUNTS.items()],
        "gems": [{"code": f"{code}_{level}", "name": catalog.ITEMS[f"{code}_{level}"].name, "stat": stat, "level": level,
                  "value": values[level - 1], "color": color, "quantity": owned.get(f"{code}_{level}", 0)}
                 for code, (_name, stat, values, color) in arsenal.GEMS.items()
                 for level in range(1, arsenal.GEM_LEVELS + 1)],
        "merge": arsenal.GEM_MERGE,
    }


def forms(db, user_id: str) -> dict:
    """The 100 forms by set, with stars, shards and the bonus of each page."""
    have, grown = owned_forms(db, user_id), gear_of(db, user_id)
    pages = []
    for number, name, short, _chapter in SETS:
        skins = []
        for skin in SKIN_REGISTRY:
            if skin.set_no != number:
                continue
            growth = gear_view(grown.get(skin.code))
            cost = arsenal.STAR_COST.get(growth["star"] + 1)
            skins.append({"code": skin.code, "no": skin.no, "name": skin.name, "rarity": skin.rarity,
                          "element": skin.element, "text": skin.text, "owned": skin.code in have,
                          "star": growth["star"], "shards": growth["shards"], "unlock": arsenal.UNLOCK[skin.rarity],
                          "star_cost": {"shards": cost[0], "coins": cost[1]} if cost else None,
                          "melt": arsenal.MELT[skin.rarity]})
        count = sum(1 for skin in skins if skin["owned"])
        stats = " và ".join(STAT_NAMES[stat] for stat in SET_STATS[number])
        pages.append({"set": number, "name": name, "short": short, "count": count, "skins": skins,
                      "bonus": {"stats": stats, "half": SET_HALF, "full": SET_FULL,
                                "active": SET_FULL if count == 10 else SET_HALF if count >= 5 else 0}})
    return {"pages": pages, "count": len(have), "total": len(SKIN_REGISTRY), "bonus": set_bonus(have)}


def public_card(db, pet, row: LumiHero, *, friend: bool = False) -> dict:
    """What another player may see. Only somebody who was given the link reads the nickname."""
    from services.lumi.referral import mask

    extra = care.extra_of(db, pet.user_id)
    stage = extra.stage if extra else 1
    name = pet.owner_nickname if friend else mask(pet.owner_nickname if pet.owner_nickname != "bạn" else "")
    level_row = db.get(LumiGear, (pet.user_id, row.weapon))
    return {"code": row.code, "name": name, "pet_name": profile.name_of(profile.of(db, pet.user_id) if friend else None),
            "level": rules.level_of(pet.exp), "stage": stage,
            "stage_name": rules.STAGES[stage - 1][1], "skin": pet.skin, "skin_name": catalog.skin_name(pet.skin)
            if pet.skin in catalog.ALL_SKINS else "", "rarity": catalog.skin_meta(pet.skin)[1], "aura": pet.aura,
            "accessory": pet.accessory, "weapon": row.weapon, "weapon_level": level_row.level if level_row else 0,
            "mount": row.mount, "power": int(row.power), "elo": row.elo, "tier": tier_of(row.elo),
            "tower": row.tower_best, "soul": bool(row.soul_id)}


# --- Changes ----------------------------------------------------------------------------------------------------

def wear(user_id: str, op_key: str, slot, code) -> dict:
    """Take a weapon in hand or climb on a mount. An empty mount means walking."""
    kinds = {"weapon": arsenal.WEAPONS, "mount": arsenal.MOUNTS}
    if slot not in kinds or not isinstance(code, str) or (code not in kinds[slot] and not (slot == "mount" and code == "")):
        raise pets.ActionError("bad_action", "Trang bị không hợp lệ.", 400)

    def change(db, pet, conf, now):
        row = ensure(db, user_id, now)
        if code and not pets.inventory_of(db, user_id).get(code):
            raise pets.ActionError("not_owned", "Bạn chưa sở hữu trang bị này.")
        if slot == "mount" and code:
            extra = care.ensure_extra(db, user_id, now)
            if extra.stage < 2:
                raise pets.ActionError("stage_too_low", "Tiến hóa thành Chiến Binh Bento để cưỡi thú nhé.")
        setattr(row, slot, code)
        return {"slot": slot, "item": code, "power": refresh_power(db, pet, row, conf, now)}

    return pets.act(user_id, "wear", op_key, {"slot": slot, "item": code}, change)


def set_skills(user_id: str, op_key: str, codes) -> dict:
    if not isinstance(codes, list) or len(codes) > 3 or len(set(map(str, codes))) != len(codes) or any(
            code not in arsenal.SKILLS for code in codes):
        raise pets.ActionError("bad_action", "Bộ kỹ năng không hợp lệ.", 400)

    def change(db, pet, conf, now):
        row = ensure(db, user_id, now)
        extra, level = care.ensure_extra(db, user_id, now), rules.level_of(pet.exp)
        if len(codes) > slots_of(extra.stage):
            raise pets.ActionError("no_slot", "Tiến hóa để mở thêm ô kỹ năng nhé.")
        locked = next((arsenal.SKILLS[code] for code in codes if arsenal.SKILLS[code].level > level), None)
        if locked:
            raise pets.ActionError("level_too_low", f"{locked.name} mở ở cấp {locked.level}.")
        row.skills = json.dumps(codes)
        return {"skills": codes}

    return pets.act(user_id, "skills", op_key, {"skills": codes}, change)


def learn(user_id: str, op_key: str, code) -> dict:
    if code not in arsenal.TALENTS:
        raise pets.ActionError("bad_action", "Không có thiên phú này.", 404)
    name, _text, _step, top, need = arsenal.TALENTS[code]

    def change(db, pet, conf, now):
        row = ensure(db, user_id, now)
        talents = talents_of(row)
        spent = sum(talents.values())
        if talents.get(code, 0) >= top:
            raise pets.ActionError("max_talent", f"{name} đã tối đa.")
        if spent < need:
            raise pets.ActionError("locked", f"Cộng {need} điểm thiên phú trước để mở {name}.")
        if spent >= rules.level_of(pet.exp) - 1:
            raise pets.ActionError("no_points", "Hết điểm thiên phú. Mỗi cấp LUMI được thêm 1 điểm.")
        talents[code] = talents.get(code, 0) + 1
        row.talents = json.dumps(talents, sort_keys=True)
        return {"talent": code, "level": talents[code], "power": refresh_power(db, pet, row, conf, now)}

    return pets.act(user_id, "talent", op_key, {"talent": code}, change)


def unlearn(user_id: str, op_key: str) -> dict:
    def change(db, pet, conf, now):
        row = ensure(db, user_id, now)
        if not talents_of(row):
            raise pets.ActionError("nothing", "Chưa cộng thiên phú nào.")
        spend(db, user_id, {catalog.COIN: RESET_COST})
        row.talents = "{}"
        return {"power": refresh_power(db, pet, row, conf, now)}

    return pets.act(user_id, "talent_reset", op_key, {}, change)


def set_reminder(user_id: str, on: bool) -> bool:
    from services.lumi import points

    def work(db):
        pets._locked(db, user_id)
        ensure(db, user_id, clock.now()).reminder_on = bool(on)
        return bool(on)

    return points.run(work)


# --- Two accounts of one person --------------------------------------------------------------------------------------

def merge(db, old_id: str, new_id: str) -> None:
    """Move the adventure of the account that disappears. Both pet rows are locked; items were moved before."""
    from services.lumi import clans

    now = clock.now()
    old = db.get(LumiHero, old_id)
    kept = ensure(db, new_id, now)
    mine = gear_of(db, new_id)
    for row in gear_of(db, old_id).values():
        same = mine.get(row.code)
        if same is None:
            db.add(LumiGear(user_id=new_id, code=row.code, star=row.star, level=row.level, luck=row.luck,
                            shards=row.shards, gems=row.gems, updated_at=now))
        else:
            weaker = row if (row.star, row.level) <= (same.star, same.level) else same
            for code in read_list(weaker.gems):  # Two weapons become one; its gems go back to the bag.
                if arsenal.gem_of(code):
                    pets.give(db, new_id, catalog.ITEMS[code], 1)
            if weaker is same:
                same.gems = row.gems
            same.star, same.level = max(same.star, row.star), max(same.level, row.level)
            same.luck, same.shards = max(same.luck, row.luck), same.shards + row.shards
        db.delete(row)
    stages = {row.stage: row for row in db.query(LumiStage).filter(LumiStage.user_id == new_id)}
    for row in db.query(LumiStage).filter(LumiStage.user_id == old_id).all():
        same = stages.get(row.stage)
        if same is None:
            db.add(LumiStage(user_id=new_id, stage=row.stage, stars=row.stars, clears=row.clears, first_at=row.first_at))
        else:
            same.stars, same.clears = max(same.stars, row.stars), same.clears + row.clears
        db.delete(row)
    damages = {row.boss_key: row for row in db.query(LumiBossDamage).filter(LumiBossDamage.user_id == new_id)}
    for row in db.query(LumiBossDamage).filter(LumiBossDamage.user_id == old_id).all():
        same = damages.get(row.boss_key)
        if same is None:
            db.add(LumiBossDamage(boss_key=row.boss_key, user_id=new_id, damage=row.damage, attempts=row.attempts,
                                  claimed_at=row.claimed_at, updated_at=now))
        else:
            same.damage, same.attempts = same.damage + row.damage, same.attempts + row.attempts
            same.claimed_at = same.claimed_at or row.claimed_at
        db.delete(row)
    clans.merge(db, old_id, new_id)
    db.query(LumiBattle).filter(LumiBattle.user_id == old_id, LumiBattle.status == "open").update(
        {"status": "void", "finished_at": now}, synchronize_session=False)
    db.query(LumiBattle).filter(LumiBattle.user_id == old_id).update({"user_id": new_id}, synchronize_session=False)
    db.query(LumiVisit).filter(or_(LumiVisit.visitor_id == old_id, LumiVisit.host_id == old_id)).delete(
        synchronize_session=False)
    taken = {source for (source,) in db.query(LumiVoucherGrant.source).filter(LumiVoucherGrant.user_id == new_id)}
    for row in db.query(LumiVoucherGrant).filter(LumiVoucherGrant.user_id == old_id).all():
        row.source = row.source if row.source not in taken else f"{row.source[:30]}#{row.id}"
        row.user_id = new_id
    claimed = {gift for (gift,) in db.query(LumiGiftClaim.gift_id).filter(LumiGiftClaim.user_id == new_id)}
    for row in db.query(LumiGiftClaim).filter(LumiGiftClaim.user_id == old_id).all():
        if row.gift_id not in claimed:
            db.add(LumiGiftClaim(gift_id=row.gift_id, user_id=new_id, claimed_at=row.claimed_at))
        db.delete(row)
    db.query(LumiGift).filter(LumiGift.user_id == old_id).update({"user_id": new_id}, synchronize_session=False)
    if old is not None:
        if old.soul_id:
            db.query(LumiHero).filter(LumiHero.soul_id == old.soul_id).update({"soul_id": None}, synchronize_session=False)
        kept.stage_best, kept.eggs_opened = max(kept.stage_best, old.stage_best), kept.eggs_opened + old.eggs_opened
        if old.tower_best > kept.tower_best:
            kept.tower_best, kept.tower_at = old.tower_best, old.tower_at
        kept.elo, kept.wins, kept.losses = max(kept.elo, old.elo), kept.wins + old.wins, kept.losses + old.losses
        kept.pity_epic, kept.pity_mythic = max(kept.pity_epic, old.pity_epic), max(kept.pity_mythic, old.pity_mythic)
        kept.afk_since = min(kept.afk_since, old.afk_since)
        kept.updated_at = now
        db.delete(old)
    db.query(LumiSoul).filter(or_(LumiSoul.from_id == old_id, LumiSoul.to_id == old_id)).delete(synchronize_session=False)
    db.flush()
    if kept.soul_id and db.get(LumiSoul, kept.soul_id, populate_existing=True) is None:
        kept.soul_id = None
    db.flush()


def active_since(db, since: int):
    """Heroes whose pet was cared for since then."""
    return db.query(LumiHero).join(LumiPet, LumiPet.user_id == LumiHero.user_id).filter(
        LumiPet.last_interacted_at >= since)


def banned_ids(db) -> set[str]:
    """Accounts whose Telegram the shop has locked: they are not shown to anyone."""
    chats = [chat for (chat,) in db.query(models.TelegramWalletUser.chat_id).filter(
        models.TelegramWalletUser.is_banned.is_(True))]
    if not chats:
        return set()
    return {user_id for (user_id,) in db.query(models.AuthUser.id).filter(models.AuthUser.telegram_id.in_(chats))}


def change_elo(db, user_id: str, amount: int, *, wins: int = 0, losses: int = 0) -> None:
    """Move a rating in one statement, never below zero. Other players' rows are touched this way only."""
    row = LumiHero
    db.execute(update(row).where(row.user_id == user_id).values(
        elo=case((row.elo + amount < 0, 0), else_=row.elo + amount),
        wins=case((row.wins + wins < 0, 0), else_=row.wins + wins),
        losses=case((row.losses + losses < 0, 0), else_=row.losses + losses),
    ).execution_options(synchronize_session=False))


# --- Links -----------------------------------------------------------------------------------------------------

def visit_link(bot_username: str, code: str, conf: dict) -> str:
    """Opens this player's home. ``main`` needs a Main Mini App in BotFather; ``bot`` always works, by one message."""
    if conf["game"]["link_mode"] == "main":
        return f"https://t.me/{bot_username}?startapp=visit_{code}"
    return f"https://t.me/{bot_username}?start=visit_{code}"


def qr_matrix(text: str) -> list[str]:
    """Rows of 0 and 1. The browser draws them, so no outside service learns the link."""
    import qrcode

    code = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
    code.add_data(text)
    code.make(fit=True)
    return ["".join("1" if cell else "0" for cell in row) for row in code.get_matrix()]
