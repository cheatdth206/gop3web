"""Star eggs. The draw happens here with the system's random source; the browser only shows what came out.

Two guarantees run side by side: an Epic or better within ``pity_epic`` eggs and a Mythic within ``pity_mythic``.
"""
from __future__ import annotations

import random

from services.lumi import arsenal, catalog, counters, hero, pets, settings as lumi_settings
from services.lumi.skin_registry import BY_RARITY

DRAW = random.SystemRandom()
SIZES = (1, 10)
KIND_WEIGHT = {"skin": 74, "weapon": 18, "mount": 8}  # inside a rarity, where that kind exists


def pool(rarity: str) -> dict[str, list[str]]:
    found = {"skin": [skin.code for skin in BY_RARITY[rarity] if skin.code != catalog.FIRST_FORM.code],
             "weapon": [code for code, weapon in arsenal.WEAPONS.items() if weapon.rarity == rarity],
             "mount": [code for code, mount in arsenal.MOUNTS.items() if mount.rarity == rarity]}
    return {kind: codes for kind, codes in found.items() if codes}


def roll_rarity(game: dict, pity_epic: int, pity_mythic: int) -> str:
    """``pity_*`` counts the eggs since the last one of that rank."""
    if pity_mythic + 1 >= game["pity_mythic"]:
        return "mythic"
    ticket, reached = DRAW.randrange(1000), 0
    rarity = "common"
    for name in arsenal.RANKS:
        reached += game[f"rate_{name}"]
        if ticket < reached:
            rarity = name
            break
    if pity_epic + 1 >= game["pity_epic"] and arsenal.RANKS.index(rarity) < arsenal.RANKS.index("epic"):
        return "epic"
    return rarity


def draw_one(rarity: str) -> str:
    kinds = pool(rarity)
    kind = DRAW.choices(list(kinds), weights=[KIND_WEIGHT[name] for name in kinds])[0]
    return DRAW.choice(kinds[kind])


def odds(conf: dict) -> dict:
    """Shown next to the egg: what is inside and how likely."""
    game = conf["game"]
    return {"rates": {name: game[f"rate_{name}"] / 10 for name in arsenal.RANKS}, "pity_epic": game["pity_epic"],
            "pity_mythic": game["pity_mythic"], "price": lumi_settings.price_of(conf, catalog.ITEMS[catalog.EGG])}


def status(db, user_id: str, conf: dict) -> dict:
    row = hero.of(db, user_id)
    return {**odds(conf), "eggs": pets.inventory_of(db, user_id).get(catalog.EGG, 0), "opened": row.eggs_opened,
            "epic_in": max(1, conf["game"]["pity_epic"] - row.pity_epic),
            "mythic_in": max(1, conf["game"]["pity_mythic"] - row.pity_mythic)}


def hatch(user_id: str, op_key: str, count, expected_price=None) -> dict:
    """Open one or ten eggs from the bag. Missing eggs are bought when the player confirmed their price."""
    if isinstance(count, bool) or count not in SIZES:
        raise pets.ActionError("bad_quantity", "Mỗi lần ấp 1 hoặc 10 trứng.", 400)
    egg = catalog.ITEMS[catalog.EGG]

    def change(db, pet, conf, now):
        row = hero.ensure(db, user_id, now)
        have = pets.inventory_of(db, user_id).get(egg.code, 0)
        paid, missing = 0, max(0, count - have)
        if missing:
            if expected_price is None:
                raise pets.ActionError("out_of_stock", f"Bạn còn thiếu {missing} trứng.", 409, missing=missing,
                                       price=lumi_settings.price_of(conf, egg))
            paid = pets._pay(db, pet, conf, egg, missing, expected_price, op_key)
        if count - missing and not pets.take(db, user_id, egg.code, count - missing):
            raise pets.ActionError("out_of_stock", "Trứng vừa được dùng ở nơi khác.")
        owned = pets.inventory_of(db, user_id)
        results = []
        for _ in range(count):
            rarity = roll_rarity(conf["game"], row.pity_epic, row.pity_mythic)
            row.pity_mythic = 0 if rarity == "mythic" else row.pity_mythic + 1
            row.pity_epic = 0 if rarity in ("epic", "mythic") else row.pity_epic + 1
            code = draw_one(rarity)
            item, fresh = catalog.ITEMS[code], not owned.get(code)
            shards = 0
            if fresh:
                pets.give(db, user_id, item, 1)
                owned[code] = 1
            else:
                shards = arsenal.DUPLICATE[rarity]
                hero.gear(db, user_id, code, now).shards += shards
            results.append({"code": code, "name": item.name, "kind": item.kind, "rarity": rarity, "new": fresh,
                            "shards": shards})
        row.eggs_opened += count
        counters.bump(db, user_id, "hatch", now, count)
        return {"results": results, "paid": paid, "power": hero.refresh_power(db, pet, row, conf, now)}

    return pets.act(user_id, "hatch", op_key, {"count": count, "price": expected_price}, change)
