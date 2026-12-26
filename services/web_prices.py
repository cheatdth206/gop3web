"""What is on sale now and for how much, as short facts for the bots and LUMI.

Read from the same catalog the checkout uses. A closed service or package is left out, so nobody is
told a price they cannot pay. Costs, suppliers and supplier ids are never read into a fact.
"""
from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

PLATFORMS = {"tiktok": "TikTok", "facebook": "Facebook", "instagram": "Instagram", "youtube": "YouTube",
             "telegram": "Telegram", "threads": "Threads", "twitter": "X (Twitter)", "shopee": "Shopee"}
ACTIONS = {"like": "tim/like", "view": "lượt xem", "follow": "follow", "comment": "bình luận", "share": "chia sẻ",
           "live": "mắt livestream"}
WORDS = {"like": "like tim cam xuc", "view": "view luot xem", "follow": "follow theo doi sub", "comment": "comment binh luan",
         "share": "share chia se", "live": "mat livestream"}


SOCIAL_PAGES = {"tang-view-tiktok": "view TikTok", "tang-follow-tiktok": "1.000 follow TikTok",
                "tang-like-facebook": "like Facebook"}


def _vnd(amount: int) -> str:
    return f"{int(amount):,}".replace(",", ".") + "đ"


def _open(cfg: dict, key: str) -> bool:
    from routes.orders import _get_resolved_services_enabled, check_service_active

    return _get_resolved_services_enabled(cfg).get(key, True) is not False and check_service_active(key)[0]


def _packages(raw) -> list[dict]:
    rows = raw.values() if isinstance(raw, dict) else raw if isinstance(raw, list) else []
    return [row for row in rows if isinstance(row, dict) and row.get("active", True) is not False
            and row.get("enabled", True) is not False]


def _price(row: dict) -> int:
    value = row.get("price")
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else 0


def premium(cfg: dict) -> list[tuple]:
    if not _open(cfg, "premium"):
        return []
    out = []
    for key, service in (cfg.get("premium_services") or {}).items():
        if not isinstance(service, dict) or service.get("active", True) is False:
            continue
        prices = sorted((_price(row), str(row.get("name") or "").strip()) for row in _packages(service.get("packages")) if _price(row))
        name = str(service.get("name") or key).strip()
        if prices:
            text = "; ".join(f"{label or name} {_vnd(price)}" for price, label in prices[:6])
            out.append((f"Tài khoản {name}", f"Shop có bán {name} bản quyền trong Chợ Premium. Giá: {text}.", "/?tab=premium",
                        f"{key} {name} tai khoan premium nang cap mua ban"))
    return out


def locket(cfg: dict) -> list[tuple]:
    from services.telegram_price_consult import consult_locket_price

    if not _open(cfg, "locket"):
        return []
    found = consult_locket_price(cfg=cfg, base_url="https://example.invalid")
    rows = re.findall(r"• ([^\n]+)\n\s*<b>([^<]+)</b>", found["reply"]) if found["status"] == "rate" else []
    if not rows:
        return []
    price = "; ".join(f"{name} {amount}" for name, amount in rows)
    return [("Bảng giá Locket Gold", f"Nâng cấp Locket Gold cho iPhone, không cần iCloud. Giá: {price}.", "/dat-hang/locket-gold",
             "locket gold nang cap vip ios iphone mua ban")]


def event(cfg: dict) -> list[tuple]:
    rows = cfg.get("chungsuc_packages")
    if not isinstance(rows, dict) or not rows or not _open(cfg, "chungsuc"):
        return []
    prices = sorted((_price(row), str(row.get("name") or "").strip()) for row in _packages(rows) if _price(row))
    if not prices:
        return []
    return [("Bảng giá Chung Sức Liên Quân", "Chạy sự kiện Chung Sức Liên Quân bằng mã mời. Giá: "
             + "; ".join(f"{name or 'Gói Chung Sức'} {_vnd(price)}" for price, name in prices[:6]) + ".",
             "/chung-suc-lien-quan-ss-sss", "chung suc lien quan ruong ss sss su kien mua ban")]


def social(cfg: dict) -> list[tuple]:
    from services.telegram_price_consult import lowest_rates

    if not _open(cfg, "mxh"):
        return []
    out = []
    for platform, rates in lowest_rates(cfg).items():
        name = PLATFORMS[platform]
        text = "; ".join(f"{ACTIONS[action]} từ {_vnd(price)}/1.000 lượt" for action, price in sorted(rates.items()))
        out.append((f"Bảng giá tăng tương tác {name}", f"Shop có dịch vụ tăng tương tác {name}. Giá: {text}. "
                    "Giá đổi theo máy chủ và số lượng bạn chọn trên trang đặt đơn.", "/?tab=mxh",
                    f"{platform} mxh mang xa hoi tang buff mua " + " ".join(WORDS[action] for action in rates)))
    return out


READERS = {"locket": locket, "premium": premium, "mxh": social, "chungsuc": event}


def _read(cfg: dict, key: str) -> list[tuple]:
    try:
        return READERS[key](cfg) if key in READERS else []
    except Exception as exc:  # One broken catalog must not hide the others.
        logger.warning("Price facts of %s unavailable (%s)", key, type(exc).__name__)
        return []


def rows() -> list[tuple]:
    """``(title, text, url, keywords)`` of everything that can be ordered now."""
    from routes.orders import _load_cart_pricing_config

    cfg = _load_cart_pricing_config()
    return [row for key in READERS for row in _read(cfg, key)]


def services() -> list[str]:
    """Every service of the shop in the order of the home page, with its price or that it is closed."""
    from routes.orders import _load_cart_pricing_config
    from services.catalog_registry import get_services_catalog
    from services.search_index import get_service_landing_configs

    cfg, out = _load_cart_pricing_config(), []
    pages = {slug: str(page.get("price_range_label") or "") for slug, page in get_service_landing_configs().items()}
    for service in get_services_catalog(include_maintenance=True):
        key, name = str(service.get("key")), str(service.get("label") or "").strip()
        if key == "top" or not name:
            continue
        if not _open(cfg, key):
            out.append(f"{name} (đang tạm đóng)")
            continue
        sold = _read(cfg, key)
        if key == "mxh":
            detail = "; ".join(part for part in (
                ", ".join(row[0].rsplit(" tác ", 1)[-1] for row in sold),
                ", ".join(f"{text} {pages[slug]}" for slug, text in SOCIAL_PAGES.items() if pages.get(slug))) if part)
        elif key == "hotlike":
            detail = pages.get("tang-hot-lien-quan", "")
        elif key == "premium":
            detail = ", ".join(row[0].removeprefix("Tài khoản ") + " từ " + re.search(r"[\d.]+đ", row[1]).group(0) for row in sold)
        else:
            detail = sold[0][1].split("Giá: ", 1)[-1].rstrip(".") if sold else ""
        out.append(f"{name} ({detail})" if detail else name)
    return out
