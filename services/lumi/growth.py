"""Growing up: evolution, the pet's room, inborn skills and crafting skins from shards."""
from __future__ import annotations

import json

from services.lumi import care, catalog, clock, counters, perks, pets, points, quests, rules


def _spend(db, pet, amount: int, op_key: str, note: str, ref: str) -> None:
    if amount <= 0:
        return
    try:
        points.post(db, pet.user_id, -amount, kind="upgrade", source="growth", spend=True, ref=ref,
                    biz_key=f"grow:{pet.user_id}:{op_key}", note=note)
    except points.NotEnoughPoints:
        available = pet.points_balance - pet.points_held
        raise pets.ActionError("not_enough_points", "Bạn chưa đủ điểm để nâng cấp.", 409,
                               price=amount, missing=max(1, amount - available)) from None


def _check_price(expected, price: int) -> None:
    if isinstance(expected, bool) or not isinstance(expected, int) or expected != price:
        raise pets.ActionError("price_changed", "Giá nâng cấp vừa đổi. Xem lại rồi bấm lần nữa nhé.", 409, price=price)


def status(db, pet) -> dict:
    """Where the pet stands and what the next steps need."""
    extra = care.extra_of(db, pet.user_id)
    stage = extra.stage if extra else 1
    room = extra.room if extra else 1
    bond = extra.bond if extra else 0
    upgrades = perks.read_json(extra.upgrades) if extra else {}
    level, skins = rules.level_of(pet.exp), quests.collected_skins(db, pet.user_id)
    evolution = {"stage": stage, "name": rules.STAGES[stage - 1][1], "max": stage >= len(rules.STAGES), "next": None,
                 "stages": [{"stage": number, "name": name,
                             "perks": [perks.label(kind, value) for kind, value in perks.STAGE_PERKS[number]]}
                            for number, name, *_ in rules.STAGES]}
    if not evolution["max"]:
        number, name, need_level, need_bond, need_skins, cost = rules.STAGES[stage]
        requirements = [("Cấp", level, need_level), ("Thân mật", bond, need_bond), ("Skin sưu tầm", skins, need_skins)]
        evolution["next"] = {
            "stage": number, "name": name, "cost": cost,
            "requirements": [{"label": label, "have": have, "need": need} for label, have, need in requirements if need],
            "ready": level >= need_level and bond >= need_bond and skins >= need_skins,
        }
    next_room = rules.ROOMS[room] if room < len(rules.ROOMS) else None
    return {
        "evolution": evolution,
        "room": {"level": room, "name": rules.ROOMS[room - 1][1], "slots": rules.ROOMS[room - 1][3],
                 "next": {"level": next_room[0], "name": next_room[1], "cost": next_room[2], "slots": next_room[3]}
                 if next_room else None},
        "upgrades": [{"code": code, "name": name, "text": text, "level": int(upgrades.get(code) or 0),
                      "max": len(rules.UPGRADE_COSTS), "step": step,
                      "cost": rules.UPGRADE_COSTS[int(upgrades.get(code) or 0)]
                      if int(upgrades.get(code) or 0) < len(rules.UPGRADE_COSTS) else None}
                     for code, (name, text, _kind, step) in rules.UPGRADES.items()],
        "bond": bond,
    }


def evolve(user_id: str, op_key: str, expected_cost) -> dict:
    def change(db, pet, conf, now):
        extra = care.ensure_extra(db, user_id, now)
        if extra.stage >= len(rules.STAGES):
            raise pets.ActionError("max_stage", "LUMI đã ở hình thái cao nhất.")
        number, name, need_level, need_bond, need_skins, cost = rules.STAGES[extra.stage]
        if (rules.level_of(pet.exp) < need_level or extra.bond < need_bond
                or quests.collected_skins(db, user_id) < need_skins):
            raise pets.ActionError("not_ready", "LUMI chưa đủ điều kiện tiến hóa.")
        _check_price(expected_cost, cost)
        _spend(db, pet, cost, op_key, f"Tiến hóa: {name}", f"stage{number}")
        extra.stage = number
        counters.bump(db, user_id, "evolve", now)
        return {"stage": number, "stage_name": name}

    return pets.act(user_id, "evolve", op_key, {"cost": expected_cost}, change)


def upgrade_room(user_id: str, op_key: str, expected_cost) -> dict:
    def change(db, pet, conf, now):
        extra = care.ensure_extra(db, user_id, now)
        if extra.room >= len(rules.ROOMS):
            raise pets.ActionError("max_room", "Phòng của LUMI đã tuyệt nhất rồi.")
        number, name, cost, _slots = rules.ROOMS[extra.room]
        _check_price(expected_cost, cost)
        _spend(db, pet, cost, op_key, f"Nâng phòng: {name}", f"room{number}")
        extra.room = number
        return {"room": number, "room_name": name}

    return pets.act(user_id, "room", op_key, {"cost": expected_cost}, change)


def upgrade_skill(user_id: str, op_key: str, code, expected_cost) -> dict:
    if not isinstance(code, str) or code not in rules.UPGRADES:
        raise pets.ActionError("unknown_upgrade", "Không có nâng cấp này.", 404)

    def change(db, pet, conf, now):
        extra = care.ensure_extra(db, user_id, now)
        levels = perks.read_json(extra.upgrades)
        level = int(levels.get(code) or 0)
        if level >= len(rules.UPGRADE_COSTS):
            raise pets.ActionError("max_upgrade", "Kỹ năng này đã đạt tối đa.")
        cost = rules.UPGRADE_COSTS[level]
        _check_price(expected_cost, cost)
        name = rules.UPGRADES[code][0]
        _spend(db, pet, cost, op_key, f"Nâng {name} cấp {level + 1}", code)
        levels[code] = level + 1
        extra.upgrades = json.dumps(levels, sort_keys=True)
        return {"upgrade": code, "level": level + 1}

    return pets.act(user_id, "upgrade", op_key, {"code": code, "cost": expected_cost}, change)


def craft(user_id: str, op_key: str, code) -> dict:
    item = catalog.ITEMS.get(code) if isinstance(code, str) else None
    if item is None or item.kind != "skin" or not item.craft:
        raise pets.ActionError("not_craftable", "Skin này không chế tạo được.", 400)

    def change(db, pet, conf, now):
        owned = pets.inventory_of(db, user_id)
        if owned.get(item.code):
            raise pets.ActionError("already_owned", "Bạn đã sở hữu skin này rồi.")
        have = owned.get(catalog.SHARD, 0)
        if have < item.craft or not pets.take(db, user_id, catalog.SHARD, item.craft):
            raise pets.ActionError("not_enough_shards", f"Cần {item.craft} mảnh trang phục, bạn có {have}.",
                                   409, missing=item.craft - have)
        pets.give(db, user_id, item, 1)
        counters.bump(db, user_id, "craft", now)
        return {"item": item.code, "shards": item.craft}

    return pets.act(user_id, "craft", op_key, {"item": code}, change)
