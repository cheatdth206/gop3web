"""Formatting rules shared by the staff bot, the customer bot and LUMI cards.

A card reads top down: state, the facts needed to decide, then the main action on a row of its own.
Everything dynamic goes through ``esc`` or ``code``.
"""
from __future__ import annotations

import html
import threading
import time
from datetime import datetime, timedelta, timezone

VN = timezone(timedelta(hours=7))
MAX_PER_ROW = 2


def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def code(value) -> str:
    return f"<code>{esc(value)}</code>"


def vnd(amount) -> str:
    return f"{int(round(float(amount or 0))):,}".replace(",", ".") + "đ"


def points(amount, signed: bool = False) -> str:
    number = f"{abs(int(amount)):,}".replace(",", ".")
    sign = "-" if amount < 0 else "+" if signed else ""
    return f"{sign}{number} điểm"


def when(at) -> str:
    """14:32 • 25/12/2026, Vietnam time. Takes epoch seconds, a datetime or the text of ``format_datetime_vn``."""
    if not at:
        return "Chưa có"
    if isinstance(at, str):
        try:
            at = datetime.fromisoformat(at.strip())
        except ValueError:
            return at
    if isinstance(at, datetime):
        moment = at.replace(tzinfo=VN) if at.tzinfo is None else at.astimezone(VN)
    else:
        moment = datetime.fromtimestamp(at, VN)
    return moment.strftime("%H:%M • %d/%m/%Y")


def bar(value: int, total: int = 100, width: int = 10) -> str:
    share = 0 if total <= 0 else max(0, min(1, value / total))
    filled = round(share * width)
    if value > 0:
        filled = max(1, filled)
    return "█" * filled + "░" * (width - filled) + f" {value}/{total}"


def is_group(chat_id) -> bool:
    """Telegram gives groups and channels negative ids. Personal data never goes there."""
    return str(chat_id or "").strip().startswith("-")


def button(text: str, data: str) -> dict:
    # Telegram refuses a whole message over one button above 64 bytes.
    return {"text": text, "callback_data": data.encode()[:64].decode("utf-8", "ignore")}


def keyboard(*rows) -> dict:
    """At most two buttons on a row, so labels stay readable on a narrow phone. Empty rows disappear."""
    out = []
    for row in rows:
        for start in range(0, len(row or ()), MAX_PER_ROW):
            out.append(list(row[start:start + MAX_PER_ROW]))
    return {"inline_keyboard": out}


STATUS_VI = {
    "PENDING": "Chờ thanh toán", "WAITING_PAYMENT": "Chờ thanh toán", "PARTIAL_PAID": "Thanh toán thiếu",
    "PAID": "Đã thanh toán", "DISPATCHING": "Đang gửi đối tác", "PROCESSING": "Đang xử lý",
    "COMPLETED": "Hoàn tất", "DONE": "Hoàn tất", "SUCCESS": "Hoàn tất", "FAILED": "Lỗi xử lý",
    "MANUAL_REVIEW": "Chờ kiểm tra tay", "CANCELLED": "Đã hủy", "CANCELED": "Đã hủy", "EXPIRED": "Hết hạn",
    "REFUNDED": "Đã hoàn tiền",
}


def status(value) -> str:
    """Staff see the word and the stored value, so a card can be compared with the web page."""
    raw = str(value or "PENDING").upper()
    return f"{STATUS_VI[raw]} ({raw})" if raw in STATUS_VI else raw


class TapLock:
    """Swallows the second tap of an impatient finger on one button. Kept per process, next to the locks in the database."""

    def __init__(self, seconds: float = 0.7):
        self.seconds, self._seen, self._lock = seconds, {}, threading.Lock()

    def again(self, *key) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._seen) > 500:
                self._seen = {old: at for old, at in self._seen.items() if now - at < self.seconds}
            last, self._seen[key] = self._seen.get(key), now
            return last is not None and now - last < self.seconds
