"""Telegram messages that follow a committed change.

The change and its message row are committed together; sending happens afterwards. When Telegram is down the
row waits and is retried by the next event of that customer, by the daily job or by staff. A retry sends or
edits a message and never touches points or pets.
"""
from __future__ import annotations

import logging

from sqlalchemy import func, or_, update
from sqlalchemy.exc import IntegrityError

from models_lumi import LumiLedger, LumiOutbox, LumiPet
from services.lumi import cards, clock, points, settings as lumi_settings

logger = logging.getLogger("dth.lumi.outbox")

MAX_ATTEMPTS = 6
BACKOFF = (30, 120, 600, 3600, 6 * 3600)
SENDING_LEASE = 60
MENU_TEXT = "🌟 LUMI"


def put(db, kind: str, user_id: str, chat_id: str) -> int:
    """Queue one message in the caller's transaction. The same message queued again starts over."""
    key = f"{'menu' if kind.startswith('menu') else kind}:{user_id if kind == 'welcome' else ''}:{chat_id}"
    now = clock.now()
    fresh = {"kind": kind, "status": "pending", "attempts": 0, "next_try_at": now, "last_error": "",
             "user_id": user_id, "updated_at": now}
    row = db.query(LumiOutbox).filter(LumiOutbox.biz_key == key).first()
    if row is None:
        row = LumiOutbox(biz_key=key, chat_id=chat_id, created_at=now, **fresh)
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            return row.id
        except IntegrityError:
            row = db.query(LumiOutbox).filter(LumiOutbox.biz_key == key).one()
    for name, value in fresh.items():
        setattr(row, name, value)
    db.flush()
    return row.id


def _claim(row_id: int) -> dict | None:
    def work(db):
        now = clock.now()
        claimed = db.execute(update(LumiOutbox).where(
            LumiOutbox.id == row_id, LumiOutbox.next_try_at <= now,
            or_(LumiOutbox.status == "pending",
                (LumiOutbox.status == "sending") & (LumiOutbox.updated_at < now - SENDING_LEASE)),
        ).values(status="sending", attempts=LumiOutbox.attempts + 1, updated_at=now)
            .execution_options(synchronize_session=False)).rowcount
        if claimed != 1:
            return None
        row = db.get(LumiOutbox, row_id)
        return {"id": row.id, "kind": row.kind, "user_id": row.user_id, "chat_id": row.chat_id,
                "message_id": row.message_id, "attempts": row.attempts, "claimed_at": now}

    return points.run(work)


def _finish(job: dict, ok: bool, error: str, message_id: int | None) -> None:
    def work(db):
        now = clock.now()
        if ok:
            values = {"status": "sent", "last_error": ""}
        elif job["attempts"] >= MAX_ATTEMPTS or error in ("blocked", "bad_request"):
            values = {"status": "failed", "last_error": error}
        else:
            values = {"status": "pending", "last_error": error,
                      "next_try_at": now + BACKOFF[min(job["attempts"], len(BACKOFF)) - 1]}
        if message_id:
            values["message_id"] = message_id
        # A newer request for the same message moved ``status`` on: leave that one alone.
        db.execute(update(LumiOutbox).where(LumiOutbox.id == job["id"], LumiOutbox.status == "sending")
                   .values(updated_at=now, **values).execution_options(synchronize_session=False))

    points.run(work)


def welcome_facts(db, user_id: str) -> dict | None:
    pet = db.get(LumiPet, user_id)
    if pet is None:
        return None
    sums = dict(db.query(LumiLedger.kind, func.sum(LumiLedger.points)).filter(
        LumiLedger.user_id == user_id).group_by(LumiLedger.kind).all())
    return {"nickname": pet.owner_nickname, "available": pet.points_balance - pet.points_held,
            "order_points": int((sums.get("order_base") or 0) + (sums.get("order_adjust") or 0)),
            "bonus_points": int(sums.get("welcome_bonus") or 0),
            "syncing": lumi_settings.points_enabled() and pet.synced_at is None,
            "returning": bool(pet.first_touch_at)}


def _call(method: str, payload: dict) -> tuple[bool, str, dict]:
    from services.telegram_customer_service import _call_telegram_bot_method_with_retry, _get_customer_bot_token

    token = _get_customer_bot_token()
    if not token:
        return False, "no_bot_token", {}
    ok, status, body, _reason = _call_telegram_bot_method_with_retry(token, method, payload, timeout=3.0,
                                                                     retry_after_limit=0)
    if ok:
        return True, "", body.get("result") if isinstance(body.get("result"), dict) else {}
    detail = str(body.get("description") or "").lower()
    if "not modified" in detail:
        return True, "", {}
    if "message to edit not found" in detail or "message can't be edited" in detail:
        return False, "message_gone", {}
    return False, {403: "blocked", 400: "bad_request", 401: "bad_bot_token", 429: "rate_limited"}.get(
        status, "telegram_down"), {}


def _facts(db, job: dict) -> dict | None:
    if job["kind"] == "welcome":
        return welcome_facts(db, job["user_id"])
    from services.lumi import reminders

    return reminders.facts(db, job["user_id"])


def _send(job: dict) -> tuple[bool, str, int | None]:
    if job["kind"] in ("menu_on", "menu_off"):
        url = cards.app_url()
        if job["kind"] == "menu_on" and not url:
            return False, "no_https_url", None
        button = ({"type": "web_app", "text": MENU_TEXT, "web_app": {"url": url}} if job["kind"] == "menu_on"
                  else {"type": "default"})
        # chat_id is always given: without it Telegram would change the menu of every customer.
        ok, error, _ = _call("setChatMenuButton", {"chat_id": int(job["chat_id"]), "menu_button": button})
        return ok, error, None
    with lumi_settings.new_session() as db:
        facts = _facts(db, job)
    if facts is None:
        # A reminder that is no longer needed, or was switched off while it waited, is simply done.
        return job["kind"] == "reminder", "" if job["kind"] == "reminder" else "bad_request", None
    text, keyboard = cards.welcome(facts) if job["kind"] == "welcome" else cards.reminder(facts)
    payload = {"chat_id": int(job["chat_id"]), "text": text, "parse_mode": "HTML", "reply_markup": keyboard,
               "link_preview_options": {"is_disabled": True}}
    if job["message_id"] and job["kind"] == "welcome":
        ok, error, _ = _call("editMessageText", {**payload, "message_id": job["message_id"]})
        if ok or error != "message_gone":
            return ok, error, None
    ok, error, result = _call("sendMessage", payload)
    return ok, error, result.get("message_id")


def deliver(row_ids) -> int:
    """Send the given rows now. Never raises; whatever fails stays queued."""
    sent = 0
    if not lumi_settings.bots_enabled():
        return 0
    for row_id in row_ids:
        try:
            job = _claim(row_id)
            if job is None:
                continue
            try:
                ok, error, message_id = _send(job)
            except Exception:
                logger.exception("lumi_outbox_send_failed kind=%s", job["kind"])
                ok, error, message_id = False, "unexpected", None
            _finish(job, ok, error, message_id)
            sent += ok
            if error in ("telegram_down", "no_bot_token"):
                break  # The rest would only wait for the same answer; the customer's request is waiting too.
        except Exception:
            logger.exception("lumi_outbox_failed")
    return sent


def due(db, limit: int = 20, chat_id: str = "") -> list[int]:
    now = clock.now()
    query = db.query(LumiOutbox.id).filter(
        LumiOutbox.next_try_at <= now,
        or_(LumiOutbox.status == "pending",
            (LumiOutbox.status == "sending") & (LumiOutbox.updated_at < now - SENDING_LEASE)))
    if chat_id:
        query = query.filter(LumiOutbox.chat_id == chat_id)
    return [row.id for row in query.order_by(LumiOutbox.next_try_at).limit(limit)]


def revive_failed(db, limit: int = 20) -> list[int]:
    """Staff asked to try again: failed messages get a new series of attempts."""
    rows = db.query(LumiOutbox).filter(LumiOutbox.status.in_(("failed", "pending"))).order_by(
        LumiOutbox.id.desc()).limit(limit).all()
    for row in rows:
        row.status, row.attempts, row.next_try_at, row.updated_at = "pending", 0, clock.now(), clock.now()
    db.flush()
    return [row.id for row in rows]
