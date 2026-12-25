"""The one clock of the package. Tests replace ``now`` to travel in time."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

VN = timezone(timedelta(hours=7))  # Vietnam has no daylight saving time.


def now() -> int:
    return int(time.time())


def vn_day(at: int | None = None) -> str:
    return datetime.fromtimestamp(now() if at is None else at, VN).strftime("%Y-%m-%d")


def vn_midnight_after(at: int | None = None) -> int:
    moment = datetime.fromtimestamp(now() if at is None else at, VN)
    start = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    return int((start + timedelta(days=1)).timestamp())
