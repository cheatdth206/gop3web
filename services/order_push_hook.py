"""Automatic SQLAlchemy Order COMPLETED -> Web Push delivery hook.

Captures Order.status transitions to COMPLETED during flush and dispatches Web Push
notifications strictly after DB commit succeeds (gated behind FEATURE_WEB_PUSH_ORDER_COMPLETED).
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import inspect as sa_inspect

from config.features import is_feature_enabled

logger = logging.getLogger("dth.order_push_hook")

_SESSION_QUEUE_KEY = "_dth_pending_completed_push_orders"
_COMPLETED_STATUSES = frozenset({"COMPLETED"})


def _extract_order_snapshot(obj: Any) -> dict[str, Any]:
    return {
        "order_id": str(getattr(obj, "order_id", "") or "").strip().upper(),
        "user_id": str(getattr(obj, "user_id", "") or "").strip() or None,
        "zalo": str(getattr(obj, "zalo", "") or "").strip() or None,
        "telegram_chat_id": str(getattr(obj, "telegram_chat_id", "") or "").strip() or None,
        "package_name": str(getattr(obj, "package_name", "") or "").strip(),
    }


def collect_completed_orders_on_flush(session, order_cls) -> None:
    """Record any Order transitioning into COMPLETED in session.info until commit."""
    if not is_feature_enabled("web_push_order_completed"):
        return

    queue: dict[str, dict[str, Any]] = session.info.setdefault(_SESSION_QUEUE_KEY, {})

    for obj in list(session.dirty):
        if not isinstance(obj, order_cls):
            continue
        cur_status = str(getattr(obj, "status", "") or "").strip().upper()
        if cur_status not in _COMPLETED_STATUSES:
            continue
        try:
            hist = sa_inspect(obj).attrs.status.history
        except Exception:
            continue
        if not hist.has_changes():
            continue
        prev_vals = [str(v or "").strip().upper() for v in (hist.deleted or ())]
        if any(p in _COMPLETED_STATUSES for p in prev_vals):
            continue
        snap = _extract_order_snapshot(obj)
        if snap["order_id"]:
            queue[snap["order_id"]] = snap


def clear_pending_completed_orders(session) -> None:
    session.info.pop(_SESSION_QUEUE_KEY, None)


def dispatch_completed_orders_on_commit(session, *, transport=None) -> list[dict[str, Any]]:
    """Dispatch Web Push notifications for all orders that just committed as COMPLETED."""
    pending: dict[str, dict[str, Any]] = session.info.pop(_SESSION_QUEUE_KEY, None) or {}
    if not pending:
        return []
    if not is_feature_enabled("web_push_order_completed"):
        return []

    from services.web_push import notify_order_completed

    results: list[dict[str, Any]] = []
    for snap in pending.values():
        try:
            extra_contacts = [snap.get("telegram_chat_id")] if snap.get("telegram_chat_id") else None
            res = notify_order_completed(
                snap["order_id"],
                user_id=snap.get("user_id"),
                order_contact=snap.get("zalo"),
                extra_contacts=extra_contacts,
                package_name=snap.get("package_name") or "",
                transport=transport,
            )
            results.append(res)
        except Exception as exc:
            logger.warning("order_completed_web_push_failed order=%s err=%s", snap.get("order_id"), exc)
    return results
