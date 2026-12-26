"""One friendly reminder a day at most, for players who left LUMI hungry or its chest full.

Queued by the evening job in the customer's outbox. Everybody can switch it off with the button below the message,
in the bot's menu or in the app; staff can switch it off for all.
"""
from __future__ import annotations

from sqlalchemy import update

import models
from models_lumi import LumiHero, LumiPet
from services.lumi import care, clock, hero, idle, outbox, perks, pets, points, rules, settings as lumi_settings

QUIET_HOURS = 8          # nobody who was here today is bothered
GONE_DAYS = 14           # and nobody who has left
PER_RUN = 60


def _need(db, pet, row: LumiHero, conf: dict, now: int) -> dict | None:
    """What would be worth coming back for, or None."""
    extra = care.extra_of(db, pet.user_id)
    shown = pets._shown_stats(pet, extra, now, perks.at_pace(perks.of_pet(pet, extra), conf))[1]
    chest = idle.status(row, conf, now)
    low = [name for name in ("fullness", "happiness", "cleanliness") if shown[name] < rules.LOW]
    return {"low": low, "full": chest["full"], "loot": chest["loot"]} if low or chest["full"] else None


def facts(db, user_id: str) -> dict | None:
    """Read again when the message is sent: it may have waited."""
    pet, row = db.get(LumiPet, user_id), db.get(LumiHero, user_id)
    if pet is None or row is None or not row.reminder_on:
        return None
    need = _need(db, pet, row, lumi_settings.load(db), clock.now())
    return {"nickname": pet.owner_nickname, **need} if need else None


def queue() -> int:
    """Mark the players of today and queue their messages. Running it twice a day sends nothing twice."""
    now, today = clock.now(), clock.vn_day()

    def work(db):
        conf = lumi_settings.load(db)
        if not conf["reminder"]["enabled"]:
            return 0
        banned, sent = hero.banned_ids(db), 0
        rows = db.query(LumiHero, LumiPet, models.AuthUser.telegram_id).join(
            LumiPet, LumiPet.user_id == LumiHero.user_id).join(models.AuthUser, models.AuthUser.id == LumiHero.user_id).filter(
            LumiHero.reminder_on.is_(True), LumiHero.reminded_day != today,
            LumiPet.last_interacted_at < now - QUIET_HOURS * 3600, LumiPet.last_interacted_at > now - GONE_DAYS * 86400,
        ).order_by(LumiHero.reminded_day, LumiHero.user_id).limit(PER_RUN).all()
        for row, pet, telegram_id in rows:
            if not telegram_id or row.user_id in banned or not lumi_settings.allowed(conf, telegram_id) \
                    or _need(db, pet, row, conf, now) is None:
                continue
            marked = db.execute(update(LumiHero).where(LumiHero.user_id == row.user_id, LumiHero.reminded_day != today)
                                .values(reminded_day=today).execution_options(synchronize_session=False)).rowcount
            if marked:
                outbox.put(db, "reminder", row.user_id, telegram_id)
                sent += 1
        return sent

    return points.run(work)
