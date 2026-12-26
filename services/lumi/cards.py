"""Telegram cards about LUMI for customers. Formatting comes from ``services.telegram_cards``."""
from __future__ import annotations

import re

from services.telegram_cards import button, esc, keyboard, points

LUMI_BUTTON = "🌟 Mở Vũ Trụ Pet LUMI-DTH 4D"
LOCKED_BUTTON = "🔒 Xác minh để mở LUMI"
RULE = "━━━━━━━━━━━━━━"


def app_url(visit: str = "") -> str:
    """The HTTPS address of the Mini App, or "" when the server has none to give to Telegram.

    ``visit`` opens the home of the player with that public code.
    """
    from services.telegram_customer_service import _resolve_public_base_url

    base = _resolve_public_base_url().rstrip("/")
    return f"{base}/lumi" + (f"?visit={visit}" if visit else "") if base.startswith("https://") else ""


def open_row(text: str = LUMI_BUTTON, visit: str = "") -> list[dict]:
    url = app_url(visit)
    return [{"text": text, "web_app": {"url": url}}] if url else []


def visit_code(text) -> str:
    """The public player code in ``visit_<code>``, or ""."""
    found = re.fullmatch(r"visit_([A-Za-z0-9]{6,12})", str(text or "").strip())
    return found.group(1).upper() if found else ""


def welcome(facts: dict) -> tuple[str, dict]:
    """The card after verification. It is edited in place while the order history is still being read."""
    lines = [
        "🎉 <b>Chào mừng trở lại!</b>" if facts["returning"] else "🎉 <b>Xác minh thành công!</b>",
        f"LUMI đang chờ <b>{esc(facts['nickname'])}</b> cùng bước vào Vũ Trụ Pet 4D.",
        RULE,
        f"🛍 Điểm Năng Lượng từ đơn hàng: <b>{points(facts['order_points'])}</b>",
        f"🎁 Quà tân thủ: <b>{points(facts['bonus_points'])}</b>",
        f"💰 Dùng được ngay: <b>{points(facts['available'])}</b>",
    ]
    if not facts["returning"]:
        lines += ["🥚 Kèm 2 Trứng Sao, Kiếm Quang Locket và 500 Xu Sao"]
    if facts["syncing"]:
        lines += ["", "⏳ Đang cộng tiếp các đơn cũ. Thẻ này sẽ tự cập nhật."]
    elif not facts["available"]:
        lines += ["", "Chưa có điểm vẫn chơi được: xoa đầu, tắm, đi ải và một ly sữa sao miễn phí mỗi ngày."]
    # A new menu below: this card is edited again while the order history is being read.
    return "\n".join(lines), keyboard(open_row(), [button("🏠 Menu", "menu:new")])


NEEDS = {"fullness": "🍼 Bé đói bụng rồi", "happiness": "💗 Bé đang nhớ bạn", "cleanliness": "🫧 Bé cần được tắm"}


def reminder(facts: dict) -> tuple[str, dict]:
    """At most once a day, with the switch right below it."""
    lines = [f"🐾 <b>LUMI nhắn {esc(facts['nickname'])}</b>", RULE]
    lines += [NEEDS[name] for name in facts["low"]]
    if facts["full"]:
        loot = facts["loot"]
        lines.append(f"🎒 Rương treo máy đã đầy: <b>{loot.get('star_coin', 0):,}</b> Xu Sao, ".replace(",", ".", 1)
                     + f"<b>{loot.get('forge_stone', 0)}</b> Đá Rèn")
    lines += ["", "Ghé thăm một phút là bé vui cả ngày."]
    return "\n".join(lines), keyboard(open_row(), [button("🔕 Tắt nhắc mỗi ngày", "lumi:quiet")])
