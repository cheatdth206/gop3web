"""
Stateless Reply & Inline Keyboards for DTHub Telegram Auto Digital Shop (@huonglyai_bot).

Design rules:
- Every callback_data strictly <= 64 UTF-8 bytes.
- All texts localized via `services.tg_shop_i18n.t(key, lang)`.
- Vietnamese Main Inline Menu preserves 100% backward compatibility with legacy DTHub
  quick-shortcut assertions in `tests/test_phase17b_telegram_bot.py` while showcasing
  the complete 5-row Phase 3.2 Shop Menu at the top.
"""

from __future__ import annotations

import os
from typing import Any

from services.tg_shop_i18n import (
    BOT_COMMANDS_LIST,
    LANG_LABELS,
    SUPPORTED_LANGS,
    fmt_usdt,
    fmt_vnd,
    get_public_shop_url,
    normalize_lang,
    t,
)

STOCK_QTY_PRESETS: tuple[int, ...] = (1, 2, 3, 5, 10, 20, 50)
PREORDER_QTY_PRESETS: tuple[int, ...] = (1, 2, 3, 5, 10)
VIETQR_DEPOSIT_PRESETS: tuple[int, ...] = (20000, 50000, 100000, 200000, 500000)


def _cap_cb(prefix: str, value: str = "", max_bytes: int = 64) -> str:
    """Build callback_data guaranteed <= max_bytes UTF-8 bytes."""
    p_bytes = str(prefix).encode("utf-8")
    avail = max(0, int(max_bytes) - len(p_bytes))
    v_bytes = str(value or "").encode("utf-8")[:avail]
    return prefix + v_bytes.decode("utf-8", errors="ignore")


def get_bot_commands_payload() -> list[dict[str, str]]:
    """Return Telegram `setMyCommands` command list for @huonglyai_bot."""
    from services import telegram_customer_account

    return [dict(item) for item in BOT_COMMANDS_LIST] + telegram_customer_account.bot_commands()


def build_reply_keyboard(lang: str = "vi") -> dict:
    """Persistent 2x2 translated Reply Keyboard: (Menu | Deposit) / (Balance | History)."""
    code = normalize_lang(lang)
    return {
        "keyboard": [
            [{"text": t("rk_menu", code)}, {"text": t("rk_deposit", code)}],
            [{"text": t("rk_balance", code)}, {"text": t("rk_history", code)}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def build_main_inline_menu(lang: str = "vi") -> dict:
    """
    Main Inline Menu:
    Rows 1–5: Phase 3.2 dual-column Auto Digital Shop & Wallet menu:
      1. 🛒 Kho Tài Khoản Giao Ngay | 🔥 Dịch Vụ LQ • Locket • MXH
      2. 🏦 Nạp tiền                | 💲 Số dư
      3. 📝 Lịch sử                 | ⏳ Đặt trước
      4. 🆘 Trợ giúp • Hỗ trợ       | 🌐 Đổi ngôn ngữ
      5. 🤝 Đối tác API             | 🎁 Mời bạn bè
    For Vietnamese (`vi`), appends compact DTHub legacy quick-shortcut rows so existing
    shortcuts (Đặt Đơn Nhanh, UID Liên Quân, GiftCode, Tắt Thông Báo KM) stay 1-tap accessible.
    """
    code = normalize_lang(lang)
    rows: list[list[dict[str, Any]]] = [
        [
            {"text": t("btn_stock_shop", code), "callback_data": "shop:cats:1"},
            {"text": t("btn_services_hub", code), "callback_data": "menu:order_hub"},
        ],
        [
            {"text": t("btn_deposit", code), "callback_data": "wallet:dep"},
            {"text": t("btn_balance", code), "callback_data": "wallet:bal"},
        ],
        [
            {"text": t("btn_history", code), "callback_data": "wallet:hist:1"},
            {"text": t("btn_preorders", code), "callback_data": "shop:pre:1"},
        ],
        [
            {"text": t("btn_help", code), "callback_data": "shop:help"},
            {"text": t("btn_language", code), "callback_data": "shop:lang"},
        ],
        [
            {"text": t("btn_partner", code), "callback_data": "shop:partner"},
            {"text": t("btn_referral", code), "callback_data": "shop:ref"},
        ],
    ]

    if code == "vi":
        public_base = get_public_shop_url()
        rows.extend(
            [
                [{"text": "🛒 Đặt Đơn Nhanh (Đủ Dịch Vụ)", "callback_data": "menu:order_hub"}],
                [{"text": "🔍 Kiểm Tra UID Liên Quân", "callback_data": "menu:lq_uid"}],
                [{"text": "🎁 Nhận GiftCode Trên Web", "url": f"{public_base}/?tab=giftcode"}],
                [{"text": "🔕 Tắt Thông Báo KM", "callback_data": "sub:mute"}],
            ]
        )

    return {"inline_keyboard": rows}


def build_language_picker_keyboard(current_lang: str = "vi", include_back: bool = True) -> dict:
    """Inline keyboard to pick language (`vi` / `en` / `zh`)."""
    cur = normalize_lang(current_lang)
    lang_row = []
    for code in SUPPORTED_LANGS:
        prefix = "✅ " if code == cur else ""
        lang_row.append({"text": f"{prefix}{LANG_LABELS[code]}", "callback_data": f"shop:setlang:{code}"})
    rows: list[list[dict[str, Any]]] = [lang_row]
    if include_back:
        rows.append([{"text": t("btn_back_main", cur), "callback_data": "shop:home"}])
    return {"inline_keyboard": rows}


def build_categories_keyboard(
    categories: list[dict[str, Any]],
    page: int = 1,
    per_page: int = 8,
    lang: str = "vi",
) -> tuple[dict, int, int]:
    """Level 1: 2-column paginated category grid with 🟢 (stock > 0) / 🔴 (stock == 0) indicator."""
    code = normalize_lang(lang)
    total = len(categories)
    total_pages = max(1, (total + per_page - 1) // per_page)
    cur_page = max(1, min(int(page or 1), total_pages))
    start = (cur_page - 1) * per_page
    slice_items = categories[start : start + per_page]

    rows: list[list[dict[str, Any]]] = []
    row_buf: list[dict[str, Any]] = []
    for cat in slice_items:
        cid = int(cat.get("id") or 0)
        name = str(cat.get("name") or f"#{cid}").strip()[:28]
        prod_count = int(cat.get("product_count") or 0)
        total_stock = int(cat.get("total_stock") or 0)
        is_unlim = bool(cat.get("has_unlimited"))
        icon = "🟢" if (total_stock > 0 or is_unlim) else "🔴"
        btn = {
            "text": f"{icon} {name} ({prod_count})",
            "callback_data": f"shop:cat:{cid}:1",
        }
        row_buf.append(btn)
        if len(row_buf) == 2:
            rows.append(row_buf)
            row_buf = []
    if row_buf:
        rows.append(row_buf)

    if total_pages > 1:
        nav: list[dict[str, Any]] = []
        if cur_page > 1:
            nav.append({"text": t("btn_prev_page", code), "callback_data": f"shop:cats:{cur_page - 1}"})
        nav.append({"text": f"{cur_page}/{total_pages}", "callback_data": "noop"})
        if cur_page < total_pages:
            nav.append({"text": t("btn_next_page", code), "callback_data": f"shop:cats:{cur_page + 1}"})
        rows.append(nav)

    rows.append([
        {"text": t("btn_refresh", code), "callback_data": f"shop:cats:{cur_page}"},
        {"text": t("btn_back_main", code), "callback_data": "shop:home"},
    ])
    return {"inline_keyboard": rows}, cur_page, total_pages


def build_products_keyboard(
    category_id: int,
    products: list[dict[str, Any]],
    page: int = 1,
    per_page: int = 6,
    lang: str = "vi",
    exchange_rate_usdt: float = 25500.0,
) -> tuple[dict, int, int]:
    """Level 2: Paginated product list showing 🟢/🔴, name, VNĐ + USDT price, 📦 stock count."""
    code = normalize_lang(lang)
    total = len(products)
    total_pages = max(1, (total + per_page - 1) // per_page)
    cur_page = max(1, min(int(page or 1), total_pages))
    start = (cur_page - 1) * per_page
    slice_items = products[start : start + per_page]

    rows: list[list[dict[str, Any]]] = []
    for prod in slice_items:
        pid = int(prod.get("id") or 0)
        name = str(prod.get("name") or f"#{pid}").strip()[:28]
        price_vnd = int(prod.get("price_vnd") or 0)
        stock = int(prod.get("stock") or 0)
        is_unlim = bool(prod.get("unlimited_stock"))
        icon = "🟢" if (stock > 0 or is_unlim) else "🔴"
        stock_lbl = "∞" if is_unlim else f"📦 {stock}"
        price_str = fmt_vnd(price_vnd)
        usdt_str = fmt_usdt(price_vnd, exchange_rate_usdt)
        rows.append([
            {
                "text": f"{icon} {name} | {price_str} (${usdt_str}) | {stock_lbl}",
                "callback_data": f"shop:prod:{pid}",
            }
        ])

    if total_pages > 1:
        nav: list[dict[str, Any]] = []
        if cur_page > 1:
            nav.append({"text": t("btn_prev_page", code), "callback_data": f"shop:cat:{category_id}:{cur_page - 1}"})
        nav.append({"text": f"{cur_page}/{total_pages}", "callback_data": "noop"})
        if cur_page < total_pages:
            nav.append({"text": t("btn_next_page", code), "callback_data": f"shop:cat:{category_id}:{cur_page + 1}"})
        rows.append(nav)

    rows.append([
        {"text": t("btn_back", code), "callback_data": "shop:cats:1"},
        {"text": t("btn_back_main", code), "callback_data": "shop:home"},
    ])
    return {"inline_keyboard": rows}, cur_page, total_pages


def build_product_detail_keyboard(
    product_id: int,
    category_id: int,
    stock: int,
    lang: str = "vi",
    has_coupon: bool = False,
    unlimited_stock: bool = False,
) -> dict:
    """
    Level 3: Product detail & buy keyboard.
    - If `stock > 0` or `unlimited_stock`: qty presets (filtered <= stock when finite),
      `🔢 Nhập SL khác`, `🎫 Dùng mã giảm giá` (or remove coupon).
    - If `stock == 0` and finite: `⏳ Đặt trước ngay (FIFO)` button.
    """
    code = normalize_lang(lang)
    rows: list[list[dict[str, Any]]] = []

    if stock > 0 or unlimited_stock:
        valid_qtys = list(STOCK_QTY_PRESETS[:5]) if (unlimited_stock and stock <= 0) else [q for q in STOCK_QTY_PRESETS if (unlimited_stock or q <= stock)]
        if not valid_qtys:
            valid_qtys = [1]
        row_buf: list[dict[str, Any]] = []
        for q in valid_qtys:
            row_buf.append({"text": f"🛒 {q}x", "callback_data": f"shop:buy:{product_id}:{q}"})
            if len(row_buf) == 4:
                rows.append(row_buf)
                row_buf = []
        if row_buf:
            rows.append(row_buf)

        action_row = [{"text": t("btn_custom_qty", code), "callback_data": f"shop:cqty:{product_id}"}]
        if has_coupon:
            action_row.append({"text": t("btn_remove_coupon", code), "callback_data": f"shop:clrcpn:{product_id}"})
        else:
            action_row.append({"text": t("btn_use_coupon", code), "callback_data": f"shop:cpn:{product_id}"})
        rows.append(action_row)
    else:
        rows.append([
            {"text": t("btn_preorder_now", code), "callback_data": f"shop:preask:{product_id}"},
        ])

    rows.append([
        {"text": t("btn_back", code), "callback_data": f"shop:cat:{category_id}:1"},
        {"text": t("btn_back_main", code), "callback_data": "shop:home"},
    ])
    return {"inline_keyboard": rows}


def build_preorder_qty_keyboard(product_id: int, category_id: int, lang: str = "vi") -> dict:
    """Quantity presets for placing a FIFO pre-order when stock == 0."""
    code = normalize_lang(lang)
    preset_row = [
        {"text": f"⏳ {q}x", "callback_data": f"shop:premk:{product_id}:{q}"}
        for q in PREORDER_QTY_PRESETS
    ]
    return {
        "inline_keyboard": [
            preset_row,
            [
                {"text": t("btn_back", code), "callback_data": f"shop:prod:{product_id}"},
                {"text": t("btn_back_main", code), "callback_data": "shop:home"},
            ],
        ]
    }


def build_preorders_keyboard(
    preorders: list[dict[str, Any]],
    lang: str = "vi",
) -> dict:
    """Pre-order list keyboard with 1-tap cancel & 100% refund button for pending pre-orders."""
    code = normalize_lang(lang)
    rows: list[list[dict[str, Any]]] = []
    for po in preorders:
        if str(po.get("status") or "").lower() == "preorder_pending":
            pcode = str(po.get("preorder_code") or "").strip()[:32]
            if pcode:
                rows.append([
                    {
                        "text": f"{t('btn_cancel_preorder', code)} ({pcode})",
                        "callback_data": _cap_cb("shop:precan:", pcode),
                    }
                ])
    rows.append([
        {"text": t("btn_refresh", code), "callback_data": "shop:pre:1"},
        {"text": t("btn_back_main", code), "callback_data": "shop:home"},
    ])
    return {"inline_keyboard": rows}


def build_deposit_channel_keyboard(lang: str = "vi") -> dict:
    """Deposit channel picker: VietQR BVBank vs Binance Pay USDT."""
    code = normalize_lang(lang)
    return {
        "inline_keyboard": [
            [{"text": t("btn_deposit_vietqr", code), "callback_data": "wallet:vqr"}],
            [{"text": t("btn_deposit_usdt", code), "callback_data": "wallet:usdt"}],
            [{"text": t("btn_back_main", code), "callback_data": "shop:home"}],
        ]
    }


def build_vietqr_amount_keyboard(lang: str = "vi") -> dict:
    """VietQR deposit amount presets (20k..500k) + custom amount."""
    code = normalize_lang(lang)
    rows: list[list[dict[str, Any]]] = []
    buf: list[dict[str, Any]] = []
    for amt in VIETQR_DEPOSIT_PRESETS:
        label = f"{amt // 1000}k"
        buf.append({"text": f"💵 {label}", "callback_data": f"wallet:vqramt:{amt}"})
        if len(buf) == 3:
            rows.append(buf)
            buf = []
    if buf:
        rows.append(buf)
    rows.append([{"text": t("btn_custom_amount", code), "callback_data": "wallet:vqrcustom"}])
    rows.append([
        {"text": t("btn_back", code), "callback_data": "wallet:dep"},
        {"text": t("btn_back_main", code), "callback_data": "shop:home"},
    ])
    return {"inline_keyboard": rows}


def build_balance_keyboard(lang: str = "vi") -> dict:
    code = normalize_lang(lang)
    return {
        "inline_keyboard": [
            [
                {"text": t("btn_deposit_now", code), "callback_data": "wallet:dep"},
                {"text": t("btn_history", code), "callback_data": "wallet:hist:1"},
            ],
            [
                {"text": t("btn_refresh", code), "callback_data": "wallet:bal"},
                {"text": t("btn_back_main", code), "callback_data": "shop:home"},
            ],
        ]
    }


def build_history_keyboard(page: int, total_pages: int, lang: str = "vi") -> dict:
    code = normalize_lang(lang)
    rows: list[list[dict[str, Any]]] = []
    if total_pages > 1:
        nav: list[dict[str, Any]] = []
        if page > 1:
            nav.append({"text": t("btn_prev_page", code), "callback_data": f"wallet:hist:{page - 1}"})
        nav.append({"text": f"{page}/{total_pages}", "callback_data": "noop"})
        if page < total_pages:
            nav.append({"text": t("btn_next_page", code), "callback_data": f"wallet:hist:{page + 1}"})
        rows.append(nav)
    rows.append([
        {"text": t("btn_balance", code), "callback_data": "wallet:bal"},
        {"text": t("btn_back_main", code), "callback_data": "shop:home"},
    ])
    return {"inline_keyboard": rows}


def build_partner_keyboard(has_key: bool, lang: str = "vi") -> dict:
    code = normalize_lang(lang)
    btn_lbl = t("btn_rotate_api_key", code) if has_key else t("btn_gen_api_key", code)
    return {
        "inline_keyboard": [
            [{"text": btn_lbl, "callback_data": "shop:genkey"}],
            [{"text": t("btn_back_main", code), "callback_data": "shop:home"}],
        ]
    }


def build_insufficient_balance_keyboard(lang: str = "vi", back_cb: str = "shop:cats:1") -> dict:
    code = normalize_lang(lang)
    return {
        "inline_keyboard": [
            [{"text": t("btn_deposit_now", code), "callback_data": "wallet:dep"}],
            [
                {"text": t("btn_back", code), "callback_data": back_cb},
                {"text": t("btn_back_main", code), "callback_data": "shop:home"},
            ],
        ]
    }


def build_help_keyboard(lang: str = "vi") -> dict:
    code = normalize_lang(lang)
    return {
        "inline_keyboard": [
            [{"text": t("btn_send_support_ticket", code), "callback_data": "support:new_ticket"}],
            [{"text": t("btn_back_main", code), "callback_data": "shop:home"}],
        ]
    }


def build_back_home_keyboard(lang: str = "vi", back_cb: str | None = None) -> dict:
    code = normalize_lang(lang)
    row = []
    if back_cb:
        row.append({"text": t("btn_back", code), "callback_data": back_cb})
    row.append({"text": t("btn_back_main", code), "callback_data": "shop:home"})
    return {"inline_keyboard": [row]}


def build_cancel_shop_keyboard(lang: str = "vi", back_cb: str = "shop:home") -> dict:
    code = normalize_lang(lang)
    return {
        "inline_keyboard": [
            [{"text": t("btn_cancel", code), "callback_data": back_cb}],
        ]
    }


def build_usdt_admin_approval_keyboard(tx_code: str) -> dict:
    """Admin Bot 1-tap approval/rejection inline keyboard for Binance Pay USDT deposits."""
    code = str(tx_code or "").strip().upper()[:40]
    return {
        "inline_keyboard": [
            [
                {"text": "✅ Duyệt cộng ví", "callback_data": _cap_cb("sh:uap:", code)},
                {"text": "❌ Từ chối", "callback_data": _cap_cb("sh:urj:", code)},
            ],
            [{"text": "🏪 Quản lý Shop Bot", "callback_data": "sh:home"}],
        ]
    }
