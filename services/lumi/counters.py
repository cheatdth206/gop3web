"""How often something happened: today, this week and ever. Quests and achievements read these.

A counter only moves while its owner's pet row is locked, so two requests cannot lose an increment.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import update

from models_lumi import LumiCounter
from services.lumi import clock

ALL = "all"


def day_key(now: int | None = None) -> str:
    return f"d:{clock.vn_day(now)}"


def week_key(now: int | None = None) -> str:
    year, week, _ = datetime.fromtimestamp(clock.now() if now is None else now, clock.VN).isocalendar()
    return f"w:{year}-{week:02d}"


def bump(db, user_id: str, metric: str, now: int, amount: int = 1) -> None:
    if amount <= 0:
        return
    row = LumiCounter
    for period in (day_key(now), week_key(now), ALL):
        changed = db.execute(
            update(row).where(row.user_id == user_id, row.period == period, row.metric == metric)
            .values(value=row.value + amount).execution_options(synchronize_session=False)
        ).rowcount
        if not changed:
            db.add(row(user_id=user_id, period=period, metric=metric, value=amount))
            db.flush()


def read(db, user_id: str, periods) -> dict[tuple[str, str], int]:
    """(period, metric) -> value, read from the database and not from the session cache."""
    found = db.query(LumiCounter.period, LumiCounter.metric, LumiCounter.value).filter(
        LumiCounter.user_id == user_id, LumiCounter.period.in_(list(periods)))
    return {(period, metric): value for period, metric, value in found}
