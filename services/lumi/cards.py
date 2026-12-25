"""Telegram cards about LUMI for customers. Formatting comes from ``services.telegram_cards``."""
from __future__ import annotations

from services.telegram_cards import button, esc, keyboard, points

LUMI_BUTTON = "🌟 Nuôi Thú Cưng LUMI-DTH 4D"
LOCKED_BUTTON = "🔒 Xác minh để mở LUMI"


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
    # A new menu below: this card is edited again while the order history is being read.
    return "\n".join(lines), keyboard(open_row(), [button("🏠 Menu", "menu:new")])
