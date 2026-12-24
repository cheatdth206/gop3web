"""Telegram order authorization shared by customer entry points."""
from __future__ import annotations

import re
import models
from sqlalchemy import and_, or_


def _chat(value):
    value = str(value or "").strip()
    return value if re.fullmatch(r"[1-9][0-9]{0,18}", value) else ""


def _recipient_for_order(db, order):
    if order is None:
        return ""
    direct = _chat(getattr(order, "telegram_chat_id", None))
    uid = str(getattr(order, "user_id", None) or "").strip()
    if uid:
        user = db.get(models.AuthUser, uid)
        linked = _chat(getattr(user, "telegram_id", None))
        return linked if linked and (not direct or direct == linked) else ""
    return direct


def customer_owns_order(db, order, chat_id):
    cid = _chat(chat_id)
    return bool(cid and _recipient_for_order(db, order) == cid)


def customer_owns_batch(db, batch, chat_id):
    if batch is None:
        return False
    children = db.query(models.Order).filter(models.Order.batch_code == batch.batch_code).all()
    return bool(children) and all(customer_owns_order(db, child, chat_id) for child in children)


def order_recipient_chat(db, order_code):
    order = db.get(models.Order, order_code)
    if order is not None:
        return _recipient_for_order(db, order)
    batch = db.get(models.CartBatch, order_code)
    if batch is None:
        return ""
    children = db.query(models.Order).filter(models.Order.batch_code == batch.batch_code).all()
    recipients = {_recipient_for_order(db, child) for child in children}
    return next(iter(recipients)) if len(recipients) == 1 and "" not in recipients else ""


def owned_orders_query(db, chat_id):
    cid = _chat(chat_id)
    query = db.query(models.Order)
    if not cid:
        return query.filter(False)
    user = db.query(models.AuthUser).filter(models.AuthUser.telegram_id == cid).first()
    direct = and_(or_(models.Order.user_id.is_(None), models.Order.user_id == ""), models.Order.telegram_chat_id == cid)
    if user is None:
        return query.filter(direct)
    account = and_(models.Order.user_id == user.id, or_(models.Order.telegram_chat_id.is_(None), models.Order.telegram_chat_id == "", models.Order.telegram_chat_id == cid))
    return query.filter(or_(direct, account))
