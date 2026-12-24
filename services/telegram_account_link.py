"""One-time Telegram account binding. No phone or public order code proves ownership."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import re
import secrets

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
import models

TTL_SECONDS = 600


def _digest(token):
    return hashlib.sha256(("telegram-account:" + token).encode("ascii")).hexdigest()


def issue_account_link(db, user_id):
    now = datetime.now(timezone.utc)
    # Revoke previous outstanding links and prune expired tokens for this account.
    db.query(models.TelegramAccountLink).filter(
        models.TelegramAccountLink.user_id == user_id,
        models.TelegramAccountLink.consumed_at.is_(None),
    ).update({"consumed_at": now}, synchronize_session=False)
    token = secrets.token_urlsafe(32)
    db.add(models.TelegramAccountLink(token_hash=_digest(token), user_id=user_id, created_at=now, expires_at=now + timedelta(seconds=TTL_SECONDS)))
    db.flush()
    return token


def consume_account_link(db, token, chat_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", str(token or "")) or not re.fullmatch(r"[1-9][0-9]{0,18}", str(chat_id or "")):
        return False
    now = datetime.now(timezone.utc)
    key = _digest(token)
    try:
        row = db.get(models.TelegramAccountLink, key)
        if row is None:
            return False
        claimed = db.query(models.TelegramAccountLink).filter(
            models.TelegramAccountLink.token_hash == key,
            models.TelegramAccountLink.consumed_at.is_(None),
            models.TelegramAccountLink.expires_at > now,
        ).update({"consumed_at": now}, synchronize_session=False)
        if claimed != 1:
            db.rollback()
            return False
        changed = db.query(models.AuthUser).filter(
            models.AuthUser.id == row.user_id,
            or_(models.AuthUser.telegram_id.is_(None), models.AuthUser.telegram_id == "", models.AuthUser.telegram_id == str(chat_id)),
        ).update({"telegram_id": str(chat_id)}, synchronize_session=False)
        if changed != 1:
            db.rollback()
            return False
        db.commit()
        return True
    except IntegrityError:
        # Unique AuthUser.telegram_id prevents taking a different existing account.
        db.rollback()
        return False
