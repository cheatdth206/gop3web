"""The only door between the shop and LUMI.

``models.py`` calls the three session functions. They note which orders and accounts a transaction touched and
act after its commit, in a separate transaction. Whatever goes wrong here is logged and dropped: an order, a
payment or a login never waits for LUMI and never fails because of it.
"""
from __future__ import annotations

import logging

from sqlalchemy import inspect as sa_inspect

import models
import models_lumi
from config.features import is_feature_enabled

logger = logging.getLogger("dth.lumi.hooks")

_QUEUE = "_dth_lumi_after_commit"
MAX_PER_COMMIT = 10
_ORDER_FIELDS = ("status", "amount", "paid_at", "bank_trans_id", "user_id", "telegram_chat_id", "extra_data")
_VOUCHER_FIELDS = ("status", "amount", "initial_amount", "order_id", "order_code")


def _changed(obj, fields) -> bool:
    state = sa_inspect(obj)
    return any(state.attrs[name].history.has_changes() for name in fields if name in state.attrs)


def collect(session) -> None:
    if not is_feature_enabled("lumi_pet"):
        return
    queue = session.info.get(_QUEUE)

    def note(kind: str, value) -> None:
        nonlocal queue
        if queue is None:
            queue = session.info.setdefault(_QUEUE, {})
        queue.setdefault(kind, {})[value] = True

    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, models.Order):
            if obj in session.new or _changed(obj, _ORDER_FIELDS):
                note("orders", str(obj.order_id))
        elif isinstance(obj, models.RefundVoucher):
            order_id = obj.order_id or obj.order_code
            if order_id and (obj in session.new or _changed(obj, _VOUCHER_FIELDS)):
                note("orders", str(order_id))
        elif isinstance(obj, models.AuthUser):
            history = sa_inspect(obj).attrs.telegram_id.history
            if history.has_changes() or (obj in session.new and obj.telegram_id):
                for old in history.deleted or ():
                    if old and old != obj.telegram_id:
                        note("revoked", str(old))
                if obj.telegram_id:
                    note("verified", str(obj.id))
        elif isinstance(obj, models.TelegramWalletUser):
            history = sa_inspect(obj).attrs.is_banned.history
            if obj not in session.new and history.has_changes():
                note("revoked" if obj.is_banned else "restored", str(obj.chat_id))
    for obj in session.deleted:
        if isinstance(obj, models.AuthUser) and obj.telegram_id:
            note("revoked", str(obj.telegram_id))


def forget(session) -> None:
    if not session.in_nested_transaction():  # A failed savepoint does not undo the outer work.
        session.info.pop(_QUEUE, None)


def act(session) -> None:
    if session.in_nested_transaction():
        return  # Only a savepoint was released; nothing is committed yet.
    queue = session.info.pop(_QUEUE, None)
    if queue:
        with models_lumi.shared_session_set_aside():
            run(queue)


def _safely(what: str, work, *args) -> None:
    try:
        work(*args)
    except Exception:
        logger.exception("lumi_hook_failed what=%s", what)


def run(queue: dict) -> None:
    from services.lumi import auth, links, points, settings as lumi_settings

    verified = list(queue.get("verified", ()))
    for telegram_id in list(queue.get("revoked", ()))[:MAX_PER_COMMIT]:
        def reset(value=telegram_id):
            with lumi_settings.new_session() as db:
                still_owner = auth.find_owner(db, value) is not None and not auth.is_banned(db, value)
            if not still_owner:  # A merged account keeps the same Telegram identity.
                links.revoked(value)
        _safely("revoked", reset)
    for user_id in verified[:MAX_PER_COMMIT]:
        _safely("verified", links.verified, user_id)
    for telegram_id in list(queue.get("restored", ()))[:MAX_PER_COMMIT]:
        _safely("restored", links.restored, telegram_id)
    if lumi_settings.points_enabled():
        # Larger batches are left to the owner's next visit and the daily job.
        for order_id in list(queue.get("orders", ()))[:MAX_PER_COMMIT]:
            _safely("order", points.reconcile_order_id, order_id)
