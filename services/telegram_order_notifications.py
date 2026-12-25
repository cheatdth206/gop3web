"""Durable order notifications: deduplicate aliases and retry transient delivery errors."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import time

from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError

import models
from services.telegram_order_access import order_recipient_chat
from services.telegram_payload_crypto import telegram_cipher

MAX_ATTEMPTS = 5
_ALIASES = {
    "DONE": "COMPLETED", "SUCCESS": "COMPLETED", "PAYMENT_CONFIRMED": "PAID",
    "REFUND_VOUCHER": "VOUCHER_REFUND", "VOUCHER_ISSUED": "VOUCHER_REFUND",
    "CANCELED": "CANCELLED", "RUNNING": "PROCESSING", "IN_PROGRESS": "PROCESSING",
}


def _independent_session():
    """Receipts must not share the caller's thread-scoped session: commit()/close() here
    would detach the caller's order rows and silently drop their later updates."""
    factory = getattr(models.SessionLocal, "session_factory", None)
    return factory() if callable(factory) else models.SessionLocal()


def normalized_event(event):
    event = str(event).strip().upper()
    return _ALIASES.get(event, event)


def claim_notification(order_code, event, chat_id, extra_info=None):
    event = normalized_event(event)
    info = extra_info or {}
    voucher = str(info.get("code") or info.get("voucher_code") or "")
    # Multiple actual vouchers for one order are distinct; IDs never contain the raw voucher.
    key = hashlib.sha256(f"{order_code}|{event}|{chat_id}|{voucher}".encode()).hexdigest()
    payload = {}
    if voucher:
        payload["code"] = voucher
    if info.get("amount") is not None or info.get("refund_amount") is not None:
        payload["amount"] = int(info.get("amount") or info.get("refund_amount") or 0)
    cipher = telegram_cipher(b"dth-telegram-order-notification-v1").encrypt(json.dumps(payload).encode()).decode() if payload else ""
    now = datetime.now(timezone.utc)
    db = _independent_session()
    try:
        try:
            db.add(models.TelegramOrderNotification(event_id=key, order_code=order_code, event_type=event, chat_id=chat_id,
                payload_cipher=cipher, state="SENDING", attempts=1, last_attempt_at=now))
            db.commit()
            return key
        except IntegrityError:
            db.rollback()
        retriable = or_(
            and_(models.TelegramOrderNotification.state == "FAILED", models.TelegramOrderNotification.next_attempt_at <= now),
            and_(models.TelegramOrderNotification.state == "SENDING", models.TelegramOrderNotification.last_attempt_at <= now - timedelta(minutes=2)),
        )
        count = db.query(models.TelegramOrderNotification).filter(
            models.TelegramOrderNotification.event_id == key,
            models.TelegramOrderNotification.attempts < MAX_ATTEMPTS,
            retriable,
        ).update({"state": "SENDING", "attempts": models.TelegramOrderNotification.attempts + 1, "last_attempt_at": now, "next_attempt_at": None}, synchronize_session=False)
        db.commit()
        return key if count == 1 else None
    finally:
        db.close()


def finish_notification(key, succeeded, *, blocked=False):
    db = _independent_session()
    try:
        row = db.get(models.TelegramOrderNotification, key)
        if row is None:
            raise RuntimeError("Notification receipt missing")
        row.state = "SENT" if succeeded else ("BLOCKED" if blocked else "FAILED")
        if succeeded or blocked:
            row.payload_cipher = ""
            row.next_attempt_at = None
        elif row.attempts < MAX_ATTEMPTS:
            row.next_attempt_at = datetime.now(timezone.utc) + timedelta(seconds=60 * (2 ** (row.attempts - 1)))
        else:
            row.next_attempt_at = None
        db.commit()
    finally:
        db.close()


def retry_customer_notifications(limit=1, deadline_ts=None):
    """Bounded retry for existing authenticated cron; deadline_ts is time.monotonic()."""
    if deadline_ts is not None and deadline_ts - time.monotonic() < 4.5:
        return {"attempted": 0, "sent": 0, "skipped": "deadline"}
    from services.telegram_customer_service import notify_customer_order_status
    now = datetime.now(timezone.utc)
    db = _independent_session()
    retry = []
    try:
        rows = db.query(models.TelegramOrderNotification).filter(
            models.TelegramOrderNotification.attempts < MAX_ATTEMPTS,
            or_(
                and_(models.TelegramOrderNotification.state == "FAILED", models.TelegramOrderNotification.next_attempt_at <= now),
                and_(models.TelegramOrderNotification.state == "SENDING", models.TelegramOrderNotification.last_attempt_at <= now - timedelta(minutes=2)),
            )
        ).order_by(models.TelegramOrderNotification.last_attempt_at).limit(max(0, min(10, int(limit)))).all()
        for row in rows:
            if order_recipient_chat(db, row.order_code) != row.chat_id:
                row.state = "BLOCKED"
                row.payload_cipher = ""
                row.next_attempt_at = None
                continue
            order = db.get(models.Order, row.order_code) or db.get(models.CartBatch, row.order_code)
            if order is None:
                row.state = "BLOCKED"
                row.payload_cipher = ""
                continue
            # Do not send a stale payment/processing message after terminal status.
            current_status = str(order.status or "").upper()
            if row.event_type in ("PAID", "PROCESSING") and current_status in ("COMPLETED", "DONE", "SUCCESS", "FAILED", "REFUNDED", "CANCELLED", "EXPIRED"):
                row.state = "BLOCKED"
                row.payload_cipher = ""
                row.next_attempt_at = None
                continue
            try:
                info = json.loads(telegram_cipher(b"dth-telegram-order-notification-v1").decrypt(row.payload_cipher.encode()).decode()) if row.payload_cipher else {}
            except Exception:
                row.state = "BLOCKED"
                row.payload_cipher = ""
                row.next_attempt_at = None
                continue
            retry.append((row.order_code, row.event_type, info))
        db.commit()
    finally:
        db.close()
    sent = 0
    attempted = 0
    for order_code, event, info in retry:
        if deadline_ts is not None and deadline_ts - time.monotonic() < 4.5:
            break
        attempted += 1
        # Re-resolve authoritative recipient in the sender before transmitting.
        db = _independent_session()
        try:
            order = db.get(models.Order, order_code) or db.get(models.CartBatch, order_code)
            if order is not None:
                sent += int(notify_customer_order_status(order, event, info, db=db).get("sent") or 0)
        finally:
            db.close()
    return {"attempted": attempted, "sent": sent}
