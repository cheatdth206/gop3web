from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from services.status_metrics import duration_median, duration_samples


NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)


def row(*, seconds=5, status="COMPLETED", paid=True, service="mxh", created_hours=10, completed=NOW):
    paid_at = completed - timedelta(seconds=seconds) if paid else None
    return SimpleNamespace(service_type=service, status=status, created_at=NOW-timedelta(hours=created_hours),
                           paid_at=paid_at, completed_at=completed)


def samples(rows, service=None):
    return duration_samples(rows, cutoff=NOW-timedelta(hours=24), now=NOW, service_key=service,
                            normalize_datetime=lambda obj: obj)


def test_duration_median_uses_payment_time_and_ignores_outlier():
    rows = [row(seconds=5), row(seconds=8), row(seconds=30000)]
    assert duration_median(samples(rows, "mxh")) == 8


def test_duration_ignores_unpaid_invalid_and_pending():
    rows = [row(seconds=10), row(paid=False), row(status="FAILED"), row(status="CANCELLED"),
            row(status="PROCESSING"), row(seconds=-10), row(completed=NOW+timedelta(minutes=5))]
    assert samples(rows) == [10]


def test_bank_creation_to_paid_is_different():
    order = row(seconds=5, created_hours=1)
    assert samples([order], "autobank") == [3595]
    assert samples([order], "mxh") == [5]


def test_system_pool_is_not_mean_of_service_medians():
    rows = [row(seconds=10), row(seconds=10), row(seconds=10),
            row(seconds=100, service="locket")]
    assert duration_median(samples(rows)) == 10
    assert duration_median([]) is None
