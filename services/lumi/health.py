"""Measured state of every part, in the database so that all instances agree.

A part that was never measured has no row and is shown as "Chưa kiểm tra"; nothing here guesses.
For the pet AI the same row is the circuit breaker, the alert memory and the limit of the test button.
"""
from __future__ import annotations

import logging

from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError

from models_lumi import LumiHealth
from services.lumi import clock, points

logger = logging.getLogger("dth.lumi.health")

AI = "ai_live"
AI_DRAFT = "ai_test"
BREAK_AFTER = 3                       # failures in a row
BREAK_SECONDS = (30, 60, 120, 300)    # longer while the outage lasts
CONFIG_BREAK_SECONDS = 300            # a wrong key does not heal by calling again
CONFIG_ERRORS = ("auth", "quota", "no_token", "blocked_destination", "bad_request", "redirect")
ALERT_CODES = ("auth", "quota")
REPEAT_ALERT_AFTER = 12 * 3600
TEST_LIMIT, TEST_WINDOW = 5, 60


def get(db, component: str) -> LumiHealth | None:
    return db.get(LumiHealth, component)


def _ensure(db, component: str) -> None:
    if db.get(LumiHealth, component) is None:
        try:
            with db.begin_nested():
                db.add(LumiHealth(component=component, updated_at=clock.now()))
                db.flush()
        except IntegrityError:
            pass  # Another instance measured it first.


def _change(db, component: str, *conditions, **values) -> bool:
    return db.execute(
        update(LumiHealth).where(LumiHealth.component == component, *conditions)
        .values(updated_at=clock.now(), **values).execution_options(synchronize_session=False)
    ).rowcount == 1


def record(component: str, code: str = "", latency_ms: int | None = None) -> str:
    """Store one measurement. Returns "failed" or "recovered" when staff should hear about it, else "".

    Alerts are claimed with a conditional UPDATE, so one outage is one message whatever the number of
    instances that notice it.
    """
    def work(db):
        _ensure(db, component)
        now = clock.now()
        if not code:
            _change(db, component, last_ok_at=now, latency_ms=latency_ms, fail_streak=0, open_until=0, error_code="")
            return "recovered" if _change(db, component, LumiHealth.alerted_code != "",
                                          alerted_code="", alerted_at=None) else ""
        _change(db, component, last_error_at=now, error_code=code, latency_ms=latency_ms,
                fail_streak=LumiHealth.fail_streak + 1)
        streak = db.query(LumiHealth.fail_streak).filter(LumiHealth.component == component).scalar()
        if component == "ai_pool":  # No token is left: told once, and again after half a day.
            return "failed" if _change(
                db, component, or_(LumiHealth.alerted_code == "", LumiHealth.alerted_at.is_(None),
                                   LumiHealth.alerted_at < now - REPEAT_ALERT_AFTER),
                alerted_code=code, alerted_at=now) else ""
        if component != AI:
            return ""
        if code in CONFIG_ERRORS:
            _change(db, component, open_until=now + CONFIG_BREAK_SECONDS)
        elif streak >= BREAK_AFTER:
            step = min(streak - BREAK_AFTER, len(BREAK_SECONDS) - 1)
            _change(db, component, open_until=now + BREAK_SECONDS[step])
        if code in ALERT_CODES and _change(
                db, component, or_(LumiHealth.alerted_code != code, LumiHealth.alerted_at.is_(None),
                                   LumiHealth.alerted_at < now - REPEAT_ALERT_AFTER),
                alerted_code=code, alerted_at=now):
            return "failed"
        return ""

    return points.run(work)


def ai_may_call(db) -> bool:
    """False while the breaker is open. After the pause exactly one caller goes first to probe."""
    row = get(db, AI)
    if row is None or row.open_until == 0:
        return True
    now = clock.now()
    if row.open_until > now:
        return False
    return _change(db, AI, LumiHealth.open_until == row.open_until, open_until=now + 15)


def reset_breaker(db) -> None:
    """After staff change the connection the old failures say nothing about the new one."""
    if get(db, AI) is not None:
        _change(db, AI, fail_streak=0, open_until=0)


def claim_test(db) -> int:
    """Take one of the token tests of this minute. Returns the seconds to wait, 0 when allowed."""
    _ensure(db, AI_DRAFT)
    now = clock.now()
    if _change(db, AI_DRAFT, LumiHealth.window_at <= now - TEST_WINDOW, window_at=now, window_count=1):
        return 0
    if _change(db, AI_DRAFT, LumiHealth.window_count < TEST_LIMIT, window_count=LumiHealth.window_count + 1):
        return 0
    started = db.query(LumiHealth.window_at).filter(LumiHealth.component == AI_DRAFT).scalar()
    return max(1, started + TEST_WINDOW - now)


def public(row: LumiHealth | None) -> dict:
    from services.lumi.ai_client import MESSAGES

    if row is None or (row.last_ok_at is None and row.last_error_at is None):
        return {"state": "unchecked", "label": "Chưa kiểm tra"}
    failing = bool(row.error_code)
    return {
        "state": "error" if failing else "ok",
        "label": "Đang lỗi" if failing else "Lần đo gần nhất thành công",
        "error_code": row.error_code,
        "message": MESSAGES.get(row.error_code, row.error_code),
        "last_ok_at": row.last_ok_at,
        "last_error_at": row.last_error_at,
        "latency_ms": row.latency_ms,
        "fail_streak": row.fail_streak,
        "paused_until": row.open_until if row.open_until > clock.now() else None,
    }


def alert_staff(event: str, code: str = "", backup: bool = False) -> bool:
    """Tell the staff bot. Carries only a fixed sentence, so it cannot leak a key."""
    from services.lumi.ai_client import MESSAGES
    from services.telegram_bot import send_telegram_msg

    if event == "failed":
        text = ("🔴 <b>AI LUMI đang tạm nghỉ</b>\n" + MESSAGES[code] + "\n\n"
                "Khách vẫn trò chuyện được bằng lời thoại có sẵn và không bị trừ điểm.\n"
                "Mở <b>Quản trị → LUMI-DTH → Kết nối</b> để kiểm tra token.")
        if backup:
            text = ("🟠 <b>Token AI chính của LUMI gặp lỗi</b>\n" + MESSAGES[code] + "\n\n"
                    "🔁 Đã tự chuyển sang token dự phòng, khách không bị gián đoạn.\n"
                    "Mở <b>Quản trị → LUMI-DTH → Kết nối</b> để thay token chính.")
    elif event == "all_down":
        text = ("🔴 <b>Mọi token AI của LUMI đều lỗi</b>\n" + MESSAGES.get(code, "") + "\n\n"
                "Khách đang được trả lời bằng lời thoại có sẵn, không bị trừ điểm.\n"
                "Mở <b>Quản trị → LUMI-DTH → Kết nối</b> để nạp hoặc thay token.")
    elif event == "recovered":
        text = "🟢 <b>AI LUMI đã hoạt động trở lại</b>\nTin nhắn của khách đang được AI trả lời bình thường."
    else:
        return False
    try:
        return bool(send_telegram_msg(text)[0])
    except Exception:
        logger.exception("lumi_alert_failed event=%s", event)
        return False
