"""Telegram cards about LUMI, and the small formatting rules both bots share.

A card reads top down: state, the facts needed to decide, then the main action on its own row.
Everything dynamic goes through ``esc`` or ``code``.
"""
from __future__ import annotations

import html
from datetime import datetime

from services.lumi import clock

LUMI_BUTTON = "🌟 Nuôi Thú Cưng LUMI-DTH 4D"
LOCKED_BUTTON = "🔒 Xác minh để mở LUMI"


def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def code(value) -> str:
    return f"<code>{esc(value)}</code>"


def vnd(amount) -> str:
    return f"{int(amount or 0):,}".replace(",", ".") + "đ"


def points(amount, signed: bool = False) -> str:
    number = f"{abs(int(amount)):,}".replace(",", ".")
    sign = "-" if amount < 0 else "+" if signed else ""
    return f"{sign}{number} điểm"


def when(at: int) -> str:
    """14:32 • 25/12/2026, Vietnam time."""
    return datetime.fromtimestamp(at, clock.VN).strftime("%H:%M • %d/%m/%Y")


def bar(value: int, total: int = 100, width: int = 10) -> str:
    share = 0 if total <= 0 else max(0, min(1, value / total))
    filled = round(share * width)
    if value > 0:
        filled = max(1, filled)
    return "█" * filled + "░" * (width - filled) + f" {value}/{total}"


def app_url() -> str:
    """The HTTPS address of the Mini App, or "" when the server has none to give to Telegram."""
    from services.telegram_customer_service import _resolve_public_base_url

    base = _resolve_public_base_url().rstrip("/")
    return f"{base}/lumi" if base.startswith("https://") else ""


def open_row() -> list[dict]:
    url = app_url()
    return [{"text": LUMI_BUTTON, "web_app": {"url": url}}] if url else []


def welcome(facts: dict) -> tuple[str, dict]:
    """The card after verification. It is edited in place while the order history is still being read."""
    lines = [
        "🎉 <b>Chào mừng trở lại!</b>" if facts["returning"] else "🎉 <b>Xác minh thành công!</b>",
        f"LUMI đang chờ <b>{esc(facts['nickname'])}</b> dắt đi dạo dải ngân hà.",
        "",
        f"🛍 Điểm từ đơn hàng: <b>{points(facts['order_points'])}</b>",
        f"🎁 Quà chào mừng: <b>{points(facts['bonus_points'])}</b>",
        f"💰 Dùng được ngay: <b>{points(facts['available'])}</b>",
    ]
    if facts["syncing"]:
        lines += ["", "⏳ Đang cộng tiếp các đơn cũ. Thẻ này sẽ tự cập nhật."]
    elif not facts["available"]:
        lines += ["", "Chưa có điểm vẫn chơi được: xoa đầu, tắm và một ly sữa sao miễn phí mỗi ngày."]
    rows = [row for row in (open_row(), [{"text": "« Về menu", "callback_data": "sh:start"}]) if row]
    return "\n".join(lines), {"inline_keyboard": rows}
