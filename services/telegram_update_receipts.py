"""Durable webhook receipt prevents duplicate execution on retried Telegram updates."""
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
import models


def claim_update(bot, update_id):
    db = models.SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        db.add(models.TelegramUpdateReceipt(bot=bot, update_id=update_id, state="PROCESSING", created_at=now, updated_at=now))
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False
    finally:
        db.close()


def get_update_state(bot, update_id):
    db = models.SessionLocal()
    try:
        row = db.get(models.TelegramUpdateReceipt, (bot, update_id))
        return str(row.state) if row else "UNKNOWN"
    finally:
        db.close()


def finish_update(bot, update_id, *, failed=False):
    db = models.SessionLocal()
    try:
        row = db.get(models.TelegramUpdateReceipt, (bot, update_id))
        if row is None:
            raise RuntimeError("Telegram update receipt missing")
        row.state = "FAILED" if failed else "DONE"
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()
