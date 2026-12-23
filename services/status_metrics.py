"""Pure duration calculations for the public status page.

Payment-to-completion measures execution, never time the customer spent waiting
before paying. Bank timing is a different create-to-paid metric and must not be
pooled with execution. Invalid or missing timestamps are excluded, not coerced
to a zero-duration success.
"""
import json
from statistics import median



def _extra(row):
    raw = getattr(row, "extra_data", None)
    try:
        value = raw if isinstance(raw, dict) else json.loads(raw or "{}")
    except (ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def dispatch_samples(rows, *, cutoff, now, normalize_datetime, service_key):
    """Measure paid-to-dispatch start only when the recorded timestamp exists.

    The timestamp is a dispatch attempt, not guarantee of upstream fulfillment.
    Never substitute a completion timestamp or filter real long-duration orders.
    """
    values = []
    for row in rows:
        if str(row.service_type or "").strip().lower() != service_key:
            continue
        extra = _extra(row)
        if extra.get("is_test_order") is True or extra.get("exclude_from_status_metrics") is True:
            continue
        if str(row.status or "").strip().upper() in {"CANCELLED", "CANCELED", "EXPIRED", "FAILED"}:
            continue
        created = normalize_datetime(row.created_at)
        paid = normalize_datetime(row.paid_at)
        try:
            dispatch = normalize_datetime(extra.get("dispatch_started_at"))
        except (TypeError, ValueError, AttributeError):
            continue
        if paid is None or dispatch is None or paid > dispatch or not cutoff <= dispatch <= now:
            continue
        if created is not None and created > paid:
            continue
        values.append((dispatch - paid).total_seconds())
    return values


def duration_samples(rows, *, cutoff, now, normalize_datetime, service_key=None):
    values = []
    for row in rows:
        extra = _extra(row)
        if extra.get("is_test_order") is True or extra.get("exclude_from_status_metrics") is True:
            continue
        created = normalize_datetime(row.created_at)
        paid = normalize_datetime(row.paid_at)
        completed = normalize_datetime(row.completed_at)
        if service_key == "autobank":
            if str(row.status or "").strip().upper() in {"CANCELLED", "CANCELED", "EXPIRED", "FAILED"}:
                continue
            start, end = created, paid
        else:
            if service_key and str(row.service_type or "").strip().lower() != service_key:
                continue
            if str(row.status or "").strip().upper() not in {"COMPLETED", "DONE"}:
                continue
            start, end = paid, completed
        if start is None or end is None or start > end or not (cutoff <= end <= now):
            continue
        # A paid_at value before the order was created is inconsistent.
        if created is not None and paid is not None and paid < created:
            continue
        values.append((end - start).total_seconds())
    return values


def duration_median(values):
    return round(float(median(values)), 1) if values else None
