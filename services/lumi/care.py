"""The second half of a pet (``lumi_pet_extra``): cleanliness, bond, growth, buffs and the login streak."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError

from models_lumi import LumiPetExtra
from services.lumi import clock, counters, perks, rules


def extra_of(db, user_id: str) -> LumiPetExtra | None:
    return db.get(LumiPetExtra, user_id)


def ensure_extra(db, user_id: str, now: int) -> LumiPetExtra:
    """Pets from before this table start fresh and clean. Safe when two requests create the row at once."""
    row = db.get(LumiPetExtra, user_id)
    if row is not None:
        return row
    row = LumiPetExtra(user_id=user_id, cleanliness=rules.CLEAN_START, clean_at=now, bond=0, stage=1, room=1,
                       upgrades="{}", buffs="{}", streak=0, best_streak=0, streak_day="", created_at=now)
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        return db.get(LumiPetExtra, user_id, populate_existing=True)
    return row


def cleanliness_of(extra, now: int, slow: int = 0, pace: int = 100) -> int:
    """Ticks now. Reading never writes."""
    if extra is None:
        return rules.CLEAN_START
    return rules.decayed(extra.cleanliness, extra.clean_at, now, slow, pace)


def settle_clean(extra, now: int, slow: int = 0, pace: int = 100) -> None:
    extra.cleanliness = cleanliness_of(extra, now, slow, pace)
    extra.clean_at = max(extra.clean_at, now)


def set_buffs(extra, now: int, *, exp: tuple = (), mood: tuple = (), battle: tuple = ()) -> None:
    """A new buff replaces a weaker or shorter one; it never stacks."""
    buffs = perks.active_buffs(extra, now)
    if exp:
        percent, seconds = exp
        old = buffs.get("exp", {})
        if percent > int(old.get("pct") or 0) or (percent == old.get("pct") and now + seconds > old["until"]):
            buffs["exp"] = {"pct": percent, "until": now + seconds}
    if mood:
        emotion, seconds = mood
        buffs["mood"] = {"name": emotion, "until": now + seconds}
    if battle:
        stat, percent, seconds = battle
        buffs[f"battle_{stat}"] = {"pct": percent, "until": now + seconds}
    extra.buffs = json.dumps(buffs, sort_keys=True)


def add_bond(extra, amount: int) -> None:
    if amount > 0:
        extra.bond += amount


def yesterday_of(day: str) -> str:
    return (datetime.strptime(day, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")


def visit(db, pet, now: int) -> dict:
    """Count today's first visit: the streak grows, and a skin with "daily EXP" pays it. Caller holds the lock."""
    extra = ensure_extra(db, pet.user_id, now)
    today = clock.vn_day(now)
    if extra.streak_day >= today:  # A clock that went backwards pays nothing again.
        return {"new_day": False, "streak": extra.streak, "daily_exp": 0}
    extra.streak = extra.streak + 1 if extra.streak_day == yesterday_of(today) else 1
    extra.best_streak = max(extra.best_streak, extra.streak)
    extra.streak_day = today
    counters.bump(db, pet.user_id, "visit", now)
    gained = perks.of_pet(pet, extra)["daily_exp"]
    pet.exp += gained
    return {"new_day": True, "streak": extra.streak, "daily_exp": gained}


def streak_of(extra, now: int) -> int:
    """The streak that is still alive: a missed day ends it even before the next visit."""
    if extra is None or not extra.streak_day:
        return 0
    today = clock.vn_day(now)
    return extra.streak if extra.streak_day in (today, yesterday_of(today)) else 0


# --- Two accounts of one person ----------------------------------------------------------------------------

def merge_extras(db, old_id: str, new_id: str) -> None:
    """Move what the other tables hold about the account that disappears. Both pet rows are locked."""
    from models_lumi import (LumiCounter, LumiExpedition, LumiQuestClaim, LumiQuizAttempt, LumiReferral,
                             LumiReferralCode, LumiTraining)

    old, kept = db.get(LumiPetExtra, old_id), db.get(LumiPetExtra, new_id)
    if old is not None and kept is not None:
        kept.bond += old.bond
        kept.stage = max(kept.stage, old.stage)
        kept.room = max(kept.room, old.room)
        upgrades = perks.read_json(kept.upgrades)
        for code, level in perks.read_json(old.upgrades).items():
            upgrades[code] = max(int(upgrades.get(code) or 0), int(level))
        kept.upgrades = json.dumps(upgrades, sort_keys=True)
        kept.cleanliness = max(kept.cleanliness, old.cleanliness)
        kept.best_streak = max(kept.best_streak, old.best_streak)
        if old.streak_day > kept.streak_day:
            kept.streak, kept.streak_day = old.streak, old.streak_day
        db.delete(old)

    mine = {(row.period, row.metric): row for row in db.query(LumiCounter).filter(LumiCounter.user_id == new_id)}
    for row in db.query(LumiCounter).filter(LumiCounter.user_id == old_id).all():
        same = mine.get((row.period, row.metric))
        if same is None:
            db.add(LumiCounter(user_id=new_id, period=row.period, metric=row.metric, value=row.value))
        else:
            same.value += row.value
        db.delete(row)

    claimed = {(row.quest, row.period) for row in db.query(LumiQuestClaim).filter(LumiQuestClaim.user_id == new_id)}
    for row in db.query(LumiQuestClaim).filter(LumiQuestClaim.user_id == old_id).all():
        if (row.quest, row.period) not in claimed:  # A reward paid to either account stays paid.
            db.add(LumiQuestClaim(user_id=new_id, quest=row.quest, period=row.period, points=row.points,
                                  claimed_at=row.claimed_at))
        db.delete(row)

    asked = {(row.day, row.seq) for row in db.query(LumiQuizAttempt).filter(LumiQuizAttempt.user_id == new_id)}
    for row in db.query(LumiQuizAttempt).filter(LumiQuizAttempt.user_id == old_id).all():
        if (row.day, row.seq) in asked:
            db.delete(row)
        else:
            row.user_id = new_id

    for model in (LumiTraining, LumiExpedition):
        db.query(model).filter(model.user_id == old_id).update({"user_id": new_id}, synchronize_session=False)

    code = db.get(LumiReferralCode, old_id)
    if code is not None:
        if db.get(LumiReferralCode, new_id) is None:
            db.add(LumiReferralCode(user_id=new_id, code=code.code, created_at=code.created_at))
        db.delete(code)
        db.flush()
    db.query(LumiReferral).filter(LumiReferral.referrer_user_id == old_id).update(
        {"referrer_user_id": new_id}, synchronize_session=False)
    invited = db.query(LumiReferral).filter(LumiReferral.invitee_user_id == new_id).first()
    for row in db.query(LumiReferral).filter(LumiReferral.invitee_user_id == old_id).all():
        if invited is None and row.referrer_user_id != new_id:
            row.invitee_user_id = new_id
        else:
            row.invitee_user_id, row.status, row.reason = None, "rejected", "merged"
    db.query(LumiReferral).filter(
        LumiReferral.referrer_user_id == new_id, LumiReferral.invitee_user_id == new_id,
    ).update({"status": "rejected", "reason": "self"}, synchronize_session=False)
    db.flush()
