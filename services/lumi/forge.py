"""Making things stronger: +1 to +15, gems, stars, shards, the melting furnace and the rotating shard shop."""
from __future__ import annotations

import json
import random
import secrets

from services.lumi import arsenal, catalog, clock, counters, hero, pets
from services.lumi.skin_registry import SKIN_REGISTRY

SHOP_SLOTS = 8
SHOP_LIMIT = 2  # of one offer per day


def _weapon(code) -> arsenal.Weapon:
    weapon = arsenal.WEAPONS.get(code) if isinstance(code, str) else None
    if weapon is None:
        raise pets.ActionError("unknown_item", "Không có vũ khí này.", 404)
    return weapon


def _owned(db, user_id: str, code: str) -> None:
    if code != catalog.FIRST_FORM.code and not pets.inventory_of(db, user_id).get(code):
        raise pets.ActionError("not_owned", "Bạn chưa sở hữu món này.")


def enhance(user_id: str, op_key: str, code, level) -> dict:
    """One strike on the anvil. The level the player saw goes along, so a second tap cannot pay twice."""
    weapon = _weapon(code)

    def change(db, pet, conf, now):
        _owned(db, user_id, code)
        growth = hero.gear(db, user_id, code, now)
        if growth.level >= arsenal.MAX_FORGE:
            raise pets.ActionError("max_level", f"{weapon.name} đã đạt +15.")
        if isinstance(level, bool) or level != growth.level:
            raise pets.ActionError("changed", "Cấp vũ khí vừa thay đổi. Xem lại rồi rèn tiếp nhé.", 409, level=growth.level)
        stones, coins = arsenal.forge_cost(growth.level)
        hero.spend(db, user_id, {catalog.STONE: stones, catalog.COIN: coins})
        chance = min(100, arsenal.FORGE_CHANCE[growth.level] + growth.luck)
        success = secrets.randbelow(100) < chance
        if success:
            growth.level, growth.luck = growth.level + 1, 0
        else:
            growth.luck = min(100, growth.luck + arsenal.FORGE_LUCK)
        growth.updated_at = now
        counters.bump(db, user_id, "forge", now)
        row = hero.ensure(db, user_id, now)
        return {"item": code, "success": success, "level": growth.level, "luck": growth.luck, "chance": chance,
                "milestone": success and growth.level in arsenal.MILESTONES,
                "power": hero.refresh_power(db, pet, row, conf, now)}

    return pets.act(user_id, "forge", op_key, {"item": code, "level": level}, change)


def socket(user_id: str, op_key: str, code, slot, gem) -> dict:
    """Put a gem in, or take one out with an empty code. Whatever was there comes back whole."""
    _weapon(code)
    if isinstance(slot, bool) or slot not in (0, 1, 2) or not isinstance(gem, str) or (gem and not arsenal.gem_of(gem)):
        raise pets.ActionError("bad_action", "Ngọc hoặc ô khảm không hợp lệ.", 400)

    def change(db, pet, conf, now):
        _owned(db, user_id, code)
        growth = hero.gear(db, user_id, code, now)
        if slot >= arsenal.sockets_of(growth.level):
            raise pets.ActionError("locked", "Ô khảm này chưa mở. Rèn tới +7 và +12 để mở thêm.")
        gems = (hero.read_list(growth.gems) + ["", "", ""])[:3]
        if gems[slot] == gem:
            raise pets.ActionError("nothing", "Ô này đang như vậy rồi.")
        if gem and any(other and arsenal.gem_of(other)[0] == arsenal.gem_of(gem)[0]
                       for index, other in enumerate(gems) if index != slot):
            raise pets.ActionError("same_gem", "Mỗi loại ngọc chỉ khảm một viên trên một vũ khí.")
        if gem and not pets.take(db, user_id, gem):
            raise pets.ActionError("out_of_stock", "Bạn không có viên ngọc này.")
        if gems[slot]:
            pets.give(db, user_id, catalog.ITEMS[gems[slot]], 1)
        gems[slot] = gem
        growth.gems, growth.updated_at = json.dumps(gems), now
        row = hero.ensure(db, user_id, now)
        return {"item": code, "gems": gems, "power": hero.refresh_power(db, pet, row, conf, now)}

    return pets.act(user_id, "socket", op_key, {"item": code, "slot": slot, "gem": gem}, change)


def merge_gems(user_id: str, op_key: str, gem) -> dict:
    found = arsenal.gem_of(gem) if isinstance(gem, str) else None
    if not found or found[1] >= arsenal.GEM_LEVELS:
        raise pets.ActionError("bad_action", "Viên ngọc này không ghép được nữa.", 400)
    better = f"{found[0]}_{found[1] + 1}"

    def change(db, pet, conf, now):
        hero.spend(db, user_id, {gem: arsenal.GEM_MERGE})
        pets.give(db, user_id, catalog.ITEMS[better], 1)
        return {"item": better, "name": catalog.ITEMS[better].name}

    return pets.act(user_id, "gem_merge", op_key, {"gem": gem}, change)


def _growable(code) -> str:
    """The rarity of a form, weapon or mount."""
    item = catalog.ITEMS.get(code) if isinstance(code, str) else None
    if code == catalog.FIRST_FORM.code:
        return "common"
    if item is None or not (item.form or item.kind in ("weapon", "mount")):
        raise pets.ActionError("unknown_item", "Món này không nâng sao được.", 404)
    return item.rarity


def star_up(user_id: str, op_key: str, code, star) -> dict:
    _growable(code)

    def change(db, pet, conf, now):
        _owned(db, user_id, code)
        growth = hero.gear(db, user_id, code, now)
        cost = arsenal.STAR_COST.get(growth.star + 1)
        if cost is None:
            raise pets.ActionError("max_star", "Đã đạt 5 sao.")
        if isinstance(star, bool) or star != growth.star:
            raise pets.ActionError("changed", "Số sao vừa thay đổi. Xem lại nhé.", 409, star=growth.star)
        if growth.shards < cost[0]:
            raise pets.ActionError("not_enough_shards", f"Cần {cost[0]} Mảnh Sao, bạn có {growth.shards}.", 409,
                                   missing=cost[0] - growth.shards)
        hero.spend(db, user_id, {catalog.COIN: cost[1]})
        growth.shards, growth.star, growth.updated_at = growth.shards - cost[0], growth.star + 1, now
        counters.bump(db, user_id, "star", now)
        row = hero.ensure(db, user_id, now)
        return {"item": code, "star": growth.star, "power": hero.refresh_power(db, pet, row, conf, now)}

    return pets.act(user_id, "star", op_key, {"item": code, "star": star}, change)


def unlock(user_id: str, op_key: str, code) -> dict:
    """Obtain something outright with enough of its own shards."""
    rarity = _growable(code)
    price = arsenal.UNLOCK[rarity]

    def change(db, pet, conf, now):
        if code == catalog.FIRST_FORM.code or pets.inventory_of(db, user_id).get(code):
            raise pets.ActionError("already_owned", "Bạn đã sở hữu món này rồi.")
        growth = hero.gear(db, user_id, code, now)
        if growth.shards < price:
            raise pets.ActionError("not_enough_shards", f"Cần {price} Mảnh Sao, bạn có {growth.shards}.", 409,
                                   missing=price - growth.shards)
        growth.shards, growth.updated_at = growth.shards - price, now
        pets.give(db, user_id, catalog.ITEMS[code], 1)
        row = hero.ensure(db, user_id, now)
        return {"item": code, "name": catalog.ITEMS[code].name, "power": hero.refresh_power(db, pet, row, conf, now)}

    return pets.act(user_id, "unlock", op_key, {"item": code}, change)


# --- The furnace ------------------------------------------------------------------------------------------------

def melt(user_id: str, op_key: str, kind, code, quantity) -> dict:
    """Turn shards, gems, costume shards or a whole form, weapon or mount into 4D essence."""
    if kind not in ("shards", "item", "gem") or not isinstance(code, str) or isinstance(quantity, bool) \
            or not isinstance(quantity, int) or not 1 <= quantity <= 9999:
        raise pets.ActionError("bad_action", "Vật phẩm phân rã không hợp lệ.", 400)

    def change(db, pet, conf, now):
        row = hero.ensure(db, user_id, now)
        if kind == "gem":
            found = arsenal.gem_of(code)
            if code != catalog.SHARD and not found:
                raise pets.ActionError("bad_action", "Vật phẩm này không phân rã được.", 400)
            hero.spend(db, user_id, {code: quantity})
            essence = quantity * (arsenal.MELT_GEM[found[1] - 1] if found else 1)
        elif kind == "shards":
            rarity = _growable(code)
            growth = hero.gear(db, user_id, code, now)
            if growth.shards < quantity:
                raise pets.ActionError("not_enough_shards", f"Bạn chỉ có {growth.shards} mảnh.", 409)
            growth.shards, growth.updated_at = growth.shards - quantity, now
            essence = quantity * arsenal.MELT_SHARD[rarity]
        else:
            rarity = _growable(code)
            if code in (catalog.FIRST_FORM.code, arsenal.STARTER):
                raise pets.ActionError("keep", "Món khởi đầu không phân rã được.")
            _owned(db, user_id, code)
            if code in (pet.skin, row.weapon, row.mount):
                raise pets.ActionError("in_use", "Món này đang được dùng. Đổi sang món khác trước nhé.")
            growth = hero.gear(db, user_id, code, now)
            for gem in hero.read_list(growth.gems):
                if gem:
                    pets.give(db, user_id, catalog.ITEMS[gem], 1)
            essence = arsenal.MELT[rarity] * growth.star
            growth.star, growth.level, growth.luck, growth.gems, growth.updated_at = 1, 0, 0, "[]", now
            pets.take(db, user_id, code)
        pets.give(db, user_id, catalog.ITEMS[catalog.ESSENCE], essence)
        counters.bump(db, user_id, "melt", now)
        return {"essence": essence, "power": hero.refresh_power(db, pet, row, conf, now)}

    return pets.act(user_id, "melt", op_key, {"kind": kind, "item": code, "quantity": quantity}, change)


# --- The rotating shop --------------------------------------------------------------------------------------------

def offers(day: str) -> list[dict]:
    """The same eight offers for everybody, new every day."""
    draw = random.Random(f"lumi-rotating:{day}")
    price = {"common": 3, "rare": 6, "epic": 12, "mythic": 26}
    found = []

    def shards(thing, code, kind):
        pack = {"common": 10, "rare": 10, "epic": 8, "mythic": 8}[thing.rarity]
        found.append({"kind": kind, "code": code, "name": thing.name, "rarity": thing.rarity, "quantity": pack,
                      "cost": pack * price[thing.rarity], "what": "shards"})

    for rarity in ("rare", "epic", "mythic"):
        skin = draw.choice([skin for skin in SKIN_REGISTRY if skin.rarity == rarity])
        shards(skin, skin.code, "skin")
    for rarity in ("epic", "mythic"):
        weapon = draw.choice([weapon for weapon in arsenal.WEAPONS.values() if weapon.rarity == rarity])
        shards(weapon, weapon.code, "weapon")
    mount = draw.choice(list(arsenal.MOUNTS.values()))
    shards(mount, mount.code, "mount")
    gem = catalog.ITEMS[f"{draw.choice(list(arsenal.GEMS))}_{draw.choice((2, 3))}"]
    found.append({"kind": "gem", "code": gem.code, "name": gem.name, "rarity": "", "quantity": 1,
                  "cost": 14 if gem.code.endswith("2") else 40, "what": "item"})
    stone = catalog.ITEMS[catalog.STONE]
    found.append({"kind": "material", "code": stone.code, "name": stone.name, "rarity": "", "quantity": 30, "cost": 20,
                  "what": "item"})
    return found


def shard_shop(db, user_id: str, now: int) -> dict:
    day = clock.vn_day(now)
    bought = counters.read(db, user_id, [counters.day_key(now)])
    rows = [{**offer, "slot": slot, "left": SHOP_LIMIT - bought.get((counters.day_key(now), f"rot{slot}"), 0)}
            for slot, offer in enumerate(offers(day))]
    return {"offers": rows, "day": day, "resets_at": clock.vn_midnight_after(now),
            "essence": pets.inventory_of(db, user_id).get(catalog.ESSENCE, 0)}


def exchange(user_id: str, op_key: str, slot, code) -> dict:
    """``code`` is what the player saw in that slot: after midnight the slot holds something else."""
    if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot < SHOP_SLOTS:
        raise pets.ActionError("bad_action", "Món đổi không hợp lệ.", 400)

    def change(db, pet, conf, now):
        offer = offers(clock.vn_day(now))[slot]
        if offer["code"] != code:
            raise pets.ActionError("changed", "Tiệm vừa đổi hàng mới. Xem lại nhé.", 409)
        used = counters.read(db, user_id, [counters.day_key(now)]).get((counters.day_key(now), f"rot{slot}"), 0)
        if used >= SHOP_LIMIT:
            raise pets.ActionError("sold_out", "Hôm nay bạn đã đổi hết lượt món này.", 409)
        hero.spend(db, user_id, {catalog.ESSENCE: offer["cost"]})
        if offer["what"] == "shards":
            hero.gear(db, user_id, code, now).shards += offer["quantity"]
        else:
            pets.give(db, user_id, catalog.ITEMS[code], offer["quantity"])
        counters.bump(db, user_id, f"rot{slot}", now)
        return {"item": code, "name": offer["name"], "quantity": offer["quantity"], "what": offer["what"]}

    return pets.act(user_id, "exchange", op_key, {"slot": slot, "item": code}, change)
