"""The game as staff watch it: today in one look, and the adventure of one player. Reading here never writes."""
from __future__ import annotations

from sqlalchemy import distinct, func

import models
from models_lumi import (LumiBattle, LumiBoss, LumiBossDamage, LumiClan, LumiClanMember, LumiHero, LumiLedger, LumiPet)
from services.lumi import (ai_pool, arsenal, bosses, catalog, clock, hero, idle, pets, settings as lumi_settings,
                           vouchers)
from services.lumi.skin_registry import SKIN_REGISTRY

ADVENTURE = ("stage", "tower")
DONE = ("COMPLETED", "DONE", "SUCCESS")


def today(db, now: int | None = None) -> dict:
    """What staff ask first: who plays, what the AI used, how much voucher money is left."""
    now = clock.now() if now is None else now
    conf, start = lumi_settings.load(db), clock.vn_midnight_after(now) - 86400
    fights = dict(db.query(LumiBattle.mode, func.count(LumiBattle.id)).filter(
        LumiBattle.created_at >= start).group_by(LumiBattle.mode).all())
    climbers = db.query(func.count(distinct(LumiBattle.user_id))).filter(
        LumiBattle.created_at >= start, LumiBattle.mode.in_(ADVENTURE)).scalar() or 0
    opens, closes = bosses.world_window(conf, now)
    boss = db.get(LumiBoss, bosses.world_key(opens))
    fighters = db.query(func.count(LumiBossDamage.user_id)).filter(
        LumiBossDamage.boss_key == boss.key, LumiBossDamage.damage > 0).scalar() if boss else 0
    # Two sums and no grouping by an expression: PostgreSQL refuses "points > ?" as a group when it is sent as a parameter.
    earned, spent = (db.query(func.coalesce(func.sum(LumiLedger.points), 0)).filter(
        LumiLedger.created_at >= start, side).scalar() for side in (LumiLedger.points > 0, LumiLedger.points < 0))
    return {
        "pets": db.query(func.count(LumiPet.user_id)).scalar() or 0,
        "cared_today": db.query(func.count(LumiPet.user_id)).filter(LumiPet.last_interacted_at >= start).scalar() or 0,
        "climbers": climbers, "fights": {mode: int(count) for mode, count in fights.items()},
        "fights_total": int(sum(fights.values())),
        "ai": ai_pool.usage(db, 1)["total_today"],
        "points_in": int(earned), "points_out": -int(spent),
        "clans": db.query(func.count(LumiClan.id)).scalar() or 0,
        "boss": {"enabled": conf["boss"]["enabled"], "open": conf["boss"]["enabled"] and opens <= now < closes,
                 "starts_at": opens, "ends_at": closes, "fighters": fighters or 0,
                 "left_pct": round(int(boss.hp) * 100 / int(boss.max_hp)) if boss and boss.max_hp else 100},
        "voucher": vouchers.budget(db, conf, now),
    }


def shop_today(db) -> dict:
    """Orders and money of today, from the same report as the dashboard."""
    start = models.now_gmt7().replace(hour=0, minute=0, second=0, microsecond=0)
    order = models.Order
    profit = models.get_profit_summary(db).get("today") or {}
    return {"revenue": int(profit.get("cash_revenue", profit.get("revenue", 0)) or 0),
            "orders": db.query(func.count(order.order_id)).filter(order.created_at >= start).scalar() or 0,
            "done": db.query(func.count(order.order_id)).filter(
                order.created_at >= start, order.status.in_(DONE)).scalar() or 0,
            "waiting": db.query(func.count(order.order_id)).filter(
                order.status.in_(("FAILED", "MANUAL_REVIEW"))).scalar() or 0}


def player(db, user_id: str) -> dict | None:
    """Fighting strength, collection and progress of one customer, or None before the first visit."""
    pet, row = db.get(LumiPet, user_id), db.get(LumiHero, user_id)
    if pet is None or row is None:
        return None
    now, conf = clock.now(), lumi_settings.load(db)
    owned, grown = pets.inventory_of(db, user_id), hero.gear_of(db, user_id)
    forms = hero.owned_forms(db, user_id)
    facts = hero.sheet(db, pet, row, conf, now)
    member = db.get(LumiClanMember, user_id)
    clan = db.get(LumiClan, member.clan_id) if member else None

    def thing(code: str, source: dict) -> dict:
        growth = hero.gear_view(grown.get(code))
        return {"code": code, "name": source[code].name, "rarity": source[code].rarity, "worn": code in (row.weapon, row.mount),
                "star": growth["star"], "level": growth["level"]}

    return {
        "code": row.code, "power": int(row.power), "power_now": facts["power"], "element": facts["fighter"]["element"],
        "weapon": thing(row.weapon, arsenal.WEAPONS) if row.weapon in arsenal.WEAPONS else None,
        "mount": thing(row.mount, arsenal.MOUNTS) if row.mount in arsenal.MOUNTS else None,
        "weapons": [thing(code, arsenal.WEAPONS) for code in arsenal.WEAPONS if owned.get(code)],
        "mounts": [thing(code, arsenal.MOUNTS) for code in arsenal.MOUNTS if owned.get(code)],
        "forms": [{"no": skin.no, "code": skin.code, "name": skin.name, "rarity": skin.rarity,
                   "star": hero.gear_view(grown.get(skin.code))["star"]} for skin in SKIN_REGISTRY if skin.code in forms],
        "forms_count": len(forms), "forms_total": len(SKIN_REGISTRY),
        "stage_best": row.stage_best, "tower_best": row.tower_best, "elo": row.elo, "tier": hero.tier_of(row.elo)["name"],
        "wins": row.wins, "losses": row.losses, "eggs_opened": row.eggs_opened, "pity_epic": row.pity_epic,
        "pity_mythic": row.pity_mythic, "wallet": {code: owned.get(code, 0) for code in (
            catalog.COIN, catalog.STONE, catalog.ESSENCE, catalog.EGG, catalog.TICKET)},
        "afk": idle.status(row, conf, now), "clan": clan.name if clan else "", "soul": bool(row.soul_id),
        "reminder": row.reminder_on, "vouchers": vouchers.mine(db, user_id),
    }
