"""AFK trips: LUMI sends a little ship away for a while and it comes back with points, food and skin shards.

The loot is drawn on the server when the trip starts and stored, so it can neither be seen early nor drawn
again. The room decides how many trips can run at once.
"""
from __future__ import annotations

import json
import secrets

from sqlalchemy import update

from models_lumi import LumiExpedition
from services.lumi import care, catalog, clock, counters, perks, pets, points, rules, settings as lumi_settings

ZONES = {
    "meadow": {"name": "Đồng Cỏ Tinh Tú", "minutes": 30, "energy": 10, "level": 1, "points": (2, 5), "shards": (0, 2),
               "items": ("star_onigiri", "star_mochi", "scent_soap"), "chance": 45},
    "nebula": {"name": "Tinh Vân Tím", "minutes": 120, "energy": 20, "level": 4, "points": (6, 12), "shards": (2, 6),
               "items": ("locket_candy", "moon_ramen", "herbal_gel"), "chance": 65},
    "blackhole": {"name": "Rìa Hố Đen", "minutes": 480, "energy": 35, "level": 10, "points": (18, 35),
                  "shards": (8, 20), "items": ("royal_cake", "star_spa", "phoenix_feast"), "chance": 55},
}


def _between(low: int, high: int) -> int:
    return low + secrets.randbelow(high - low + 1)


def _boosted(amount: int, percent: int) -> int:
    return (amount * (100 + percent) + 50) // 100


def draw(zone: str, bonus: int) -> dict:
    """What a trip brings home. ``bonus`` is the loot perk in percent."""
    spec = ZONES[zone]
    items = {secrets.choice(spec["items"]): 1} if secrets.randbelow(100) < spec["chance"] else {}
    return {"points": _boosted(_between(*spec["points"]), bonus), "shards": _boosted(_between(*spec["shards"]), bonus),
            "items": items, "exp": spec["minutes"] // 6}


def slots_of(extra) -> int:
    return rules.ROOMS[(extra.room if extra else 1) - 1][3]


def status(db, pet) -> dict:
    now = clock.now()
    extra = care.extra_of(db, pet.user_id)
    level = rules.level_of(pet.exp)
    rows = db.query(LumiExpedition).filter(LumiExpedition.user_id == pet.user_id, LumiExpedition.status == "running")\
        .order_by(LumiExpedition.started_at).all()
    return {
        "slots": slots_of(extra),
        "running": [{"id": row.id, "zone": row.zone, "name": ZONES[row.zone]["name"], "started_at": row.started_at,
                     "ends_at": row.ends_at, "ready": row.ends_at <= now} for row in rows if row.zone in ZONES],
        "zones": [{"code": code, "name": zone["name"], "minutes": zone["minutes"], "energy": zone["energy"],
                   "level": zone["level"], "locked": level < zone["level"],
                   "points": list(zone["points"]) if lumi_settings.points_enabled() else [0, 0],
                   "shards": list(zone["shards"]), "items": [catalog.ITEMS[item].name for item in zone["items"]]}
                  for code, zone in ZONES.items()],
    }


def start(user_id: str, op_key: str, zone) -> dict:
    if not isinstance(zone, str) or zone not in ZONES:
        raise pets.ActionError("unknown_zone", "Không có điểm đến này.", 404)
    spec = ZONES[zone]

    def change(db, pet, conf, now):
        pets._need_awake(pet, "cử đi thám hiểm")
        extra = care.ensure_extra(db, user_id, now)
        if rules.level_of(pet.exp) < spec["level"]:
            raise pets.ActionError("level_too_low", f"Cần LUMI cấp {spec['level']} để tới {spec['name']}.")
        running = db.query(LumiExpedition).filter(LumiExpedition.user_id == user_id,
                                                  LumiExpedition.status == "running").count()
        if running >= slots_of(extra):
            raise pets.ActionError("no_slot", "Tàu thám hiểm đang bận. Nâng phòng để có thêm tàu nhé.")
        cost = spec["energy"] * rules.TICKS
        if pet.energy < cost:
            raise pets.ActionError("too_tired", "LUMI chưa đủ năng lượng cho chuyến này.")
        pet.energy -= cost
        row = LumiExpedition(id=secrets.token_hex(16), user_id=user_id, zone=zone, started_at=now,
                             ends_at=now + spec["minutes"] * 60,
                             loot=json.dumps(draw(zone, perks.of_pet(pet, extra)["loot"]), sort_keys=True))
        db.add(row)
        db.flush()
        return {"expedition": row.id, "zone": zone, "ends_at": row.ends_at}

    return pets.act(user_id, "exp_start", op_key, {"zone": zone}, change)


def claim(user_id: str, op_key: str, expedition_id) -> dict:
    if not isinstance(expedition_id, str) or len(expedition_id) > 32:
        raise pets.ActionError("bad_action", "Chuyến đi không hợp lệ.", 400)

    def change(db, pet, conf, now):
        row = db.query(LumiExpedition).filter(LumiExpedition.id == expedition_id,
                                              LumiExpedition.user_id == user_id).first()
        if row is None:
            raise pets.ActionError("unknown_expedition", "Không tìm thấy chuyến đi này.", 404)
        if row.status != "running":
            raise pets.ActionError("already_claimed", "Quà của chuyến này đã nhận rồi.")
        if row.ends_at > now:
            raise pets.ActionError("not_back", "Tàu chưa về tới. Chờ thêm chút nhé.", 409, wait=row.ends_at - now)
        claimed = db.execute(
            update(LumiExpedition).where(LumiExpedition.id == row.id, LumiExpedition.status == "running")
            .values(status="claimed", claimed_at=now).execution_options(synchronize_session=False)
        ).rowcount
        if claimed != 1:
            raise pets.ActionError("already_claimed", "Quà của chuyến này đã nhận rồi.")
        loot = json.loads(row.loot)
        earned = loot["points"] if lumi_settings.points_enabled() else 0
        if earned:
            points.post(db, user_id, earned, kind="expedition", source="expedition", biz_key=f"exp:{row.id}",
                        ref=row.id, note=ZONES.get(row.zone, {}).get("name", ""))
        if loot["shards"]:
            pets.give(db, user_id, catalog.ITEMS[catalog.SHARD], loot["shards"])
        for code, quantity in loot["items"].items():
            if code in catalog.ITEMS:
                pets.give(db, user_id, catalog.ITEMS[code], quantity)
        pets._reward(db, pet, {"exp": loot["exp"]}, now)
        counters.bump(db, user_id, "expedition", now)
        return {"loot": {**loot, "points": earned},
                "names": [catalog.ITEMS[code].name for code in loot["items"] if code in catalog.ITEMS]}

    return pets.act(user_id, "exp_claim", op_key, {"expedition": expedition_id}, change)
