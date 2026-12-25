"""Attach a proven email or Telegram identity to the signed-in customer account."""
from __future__ import annotations

from datetime import datetime, timezone

import models


def link_identity(db, user, *, email: str = "", telegram_id: str = "") -> str:
    """Return "linked", "merged" or "conflict". The caller commits, and creates the growth tables first.

    The browser holds a session for `user` and has just proven the other identity with a one-time
    code, so a separate account that holds nothing but that identity belongs to the same person and
    is folded into `user`. An account that carries a further login of its own is never touched.
    """
    field, value = ("email", email) if email else ("telegram_id", telegram_id)
    current = getattr(user, field) or ""
    if not value or (current and current != value):
        return "conflict"
    other = db.query(models.AuthUser).filter(
        getattr(models.AuthUser, field) == value, models.AuthUser.id != user.id).first()
    if other is None:
        setattr(user, field, value)
        db.flush()
        return "linked"
    other_field = "telegram_id" if field == "email" else "email"
    if getattr(other, other_field) or other.zalo_id:
        return "conflict"
    _move_owned_rows(db, other.id, user.id)
    if not user.phone and other.phone:
        user.phone = other.phone
    db.delete(other)
    db.flush()  # Release the unique value before it moves.
    setattr(user, field, value)
    db.flush()
    return "merged"


def _move_owned_rows(db, old_id: str, new_id: str) -> None:
    from models_growth_security import OnboardingQueue, RewardCoupon

    for column in (models.Order.user_id, models.OrderPhotoReview.user_id,
                   models.PushSubscription.user_id, RewardCoupon.owner_user_id):
        db.query(column.class_).filter(column == old_id).update({column: new_id}, synchronize_session=False)
    db.query(OnboardingQueue).filter(
        OnboardingQueue.user_id == old_id, OnboardingQueue.status == "pending",
    ).update({"status": "skipped"}, synchronize_session=False)
    db.query(models.AuthSession).filter(
        models.AuthSession.user_id == old_id, models.AuthSession.revoked_at.is_(None),
    ).update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
