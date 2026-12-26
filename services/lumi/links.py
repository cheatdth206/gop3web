"""What happens to LUMI when a Telegram identity is verified, moved, locked or removed."""
from __future__ import annotations

import logging
import time

from sqlalchemy import or_

from models_lumi import LumiOutbox, LumiPet
import models
from services.lumi import auth, care, clock, hero, outbox, pets, points, referral, settings as lumi_settings

logger = logging.getLogger("dth.lumi.links")


def open_pet(user_id: str, announce: bool = False) -> list[int]:
    """Create the pet and pay the welcome bonus, each at most once. Returns messages to deliver.

    Called for every way of verifying (login code, account link, bot, first opening of the Mini App). All of
    them may run at the same time.
    """
    def work(db):
        user = db.get(models.AuthUser, user_id)
        if user is None or not user.telegram_id:
            return []
        conf = lumi_settings.load(db)
        if auth.is_banned(db, user.telegram_id) or not lumi_settings.allowed(conf, user.telegram_id):
            return []
        pet, created = pets.ensure_pet(db, user)
        if lumi_settings.points_enabled() and pet.bonus_at is None:
            points.grant_welcome_bonus(db, user, conf["economy"]["welcome_bonus"])
        if created:
            referral.on_pet_created(db, user, pet, conf)
        now = clock.now()
        hero.refresh_power(db, pet, hero.ensure(db, user_id, now), conf, now)
        if not announce or not lumi_settings.bots_enabled():
            return []
        card = outbox.put(db, "welcome", user_id, user.telegram_id)
        db.query(LumiOutbox).filter(LumiOutbox.id == card).update({"message_id": None}, synchronize_session=False)
        return [card, outbox.put(db, "menu_on", user_id, user.telegram_id)]

    return points.run(work)


def visit(user_id: str) -> dict:
    """The first opening of a day: the streak grows and a "daily EXP" skin pays."""
    def work(db):
        pet = pets._locked(db, user_id)
        result = care.visit(db, pet, clock.now())
        if result["daily_exp"]:
            pet.version = LumiPet.version + 1
        return result

    return points.run(work)


def verified(user_id: str) -> None:
    """After the commit that linked a Telegram identity to an account."""
    messages = open_pet(user_id, announce=True)
    finished = not lumi_settings.points_enabled() or points.sync_account(user_id, source="verify")["finished"]
    outbox.deliver(messages)
    if not finished:
        continue_sync(user_id, seconds=3)


def continue_sync(user_id: str, seconds: float = 4) -> dict:
    """Go on with a long order history, then bring the welcome card up to date in place."""
    with lumi_settings.new_session() as db:
        pet = db.get(LumiPet, user_id)
        was_open = pet is not None and pet.synced_at is None
    result = points.sync_account(user_id, seconds=seconds)
    if was_open and result["finished"] and lumi_settings.bots_enabled():
        def work(db):
            user = db.get(models.AuthUser, user_id)
            row = db.query(LumiOutbox).filter(LumiOutbox.user_id == user_id, LumiOutbox.kind == "welcome",
                                              LumiOutbox.chat_id == (user.telegram_id or "")).first()
            return [outbox.put(db, "welcome", user_id, user.telegram_id)] if row and row.message_id else []

        outbox.deliver(points.run(work))
    return result


def revoked(telegram_id: str) -> None:
    """After unlinking, moving or locking. The API already refuses; this resets the menu of that chat."""
    if telegram_id and lumi_settings.bots_enabled():
        outbox.deliver([points.run(lambda db: outbox.put(db, "menu_off", "", telegram_id))])


def restored(telegram_id: str) -> None:
    """After unlocking: the menu comes back, the pet was never gone."""
    def work(db):
        user = auth.find_owner(db, telegram_id)
        if user is None or db.get(LumiPet, user.id) is None:
            return []
        return [outbox.put(db, "menu_on", user.id, telegram_id)]

    if lumi_settings.bots_enabled():
        outbox.deliver(points.run(work))


def run_daily_job() -> None:
    """Entry for the shop's evening job, which must finish whatever happens here."""
    try:
        logger.info("lumi_daily_job %s", daily_job())
    except Exception:
        logger.exception("lumi_daily_job_failed")


def daily_job() -> dict:
    """Recent orders again, unfinished chats, unsent messages, old answers. Every part may run twice."""
    from datetime import timedelta

    from services.lumi import battles, chat, reminders

    report = {"orders": 0, "chats": 0, "messages": 0, "operations": 0, "errors": 0, "battles": 0, "reminders": 0}
    if not lumi_settings.pet_enabled():
        return report
    report["chats"] = points.run(chat.release_stale)
    report["operations"] = points.run(pets.purge_operations)
    report["battles"] = points.run(lambda db: battles.purge(db, clock.now()))
    if lumi_settings.points_enabled():
        report.update(_recheck_recent(timedelta(days=7)))
        with lumi_settings.new_session() as db:
            unfinished = [row[0] for row in db.query(LumiPet.user_id).filter(LumiPet.sync_cursor != "").limit(5)]
        for user_id in unfinished:
            continue_sync(user_id, seconds=1)
    if lumi_settings.bots_enabled():
        report["reminders"] = reminders.queue()
    with lumi_settings.new_session() as db:
        waiting = outbox.due(db, limit=40)
    report["messages"] = outbox.deliver(waiting)
    return report


def _recheck_recent(span, limit: int = 300) -> dict:
    """Bulk updates and direct SQL do not reach the commit hook, so recent orders are compared once a day."""
    from services.lumi import health

    order, since = models.Order, models.now_gmt7() - span
    with lumi_settings.new_session() as db:
        # Not every path fills ``updated_at``.
        ids = [row[0] for row in db.query(order.order_id).filter(
            or_(order.created_at >= since, order.paid_at >= since, order.updated_at >= since),
        ).order_by(order.created_at.desc()).limit(limit)]
    started, errors = time.monotonic(), 0
    done = 0
    for order_id in ids:
        if time.monotonic() - started > 6:
            break  # The rest is picked up tomorrow or when its owner opens LUMI.
        try:
            points.reconcile_order_id(order_id, source="daily")
            done += 1
        except Exception:
            errors += 1
            logger.exception("lumi_daily_reconcile_failed")
    health.record("points_sync", "server" if errors else "",
                  int((time.monotonic() - started) * 1000))
    return {"orders": done, "errors": errors}
