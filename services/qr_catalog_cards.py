"""Printable A6 QR catalog card generator for DTHub Admin (/admin/qr-cards).

Generates high-contrast black-on-white PNG data URLs with QR Error Correction Level H,
pointing to `{base_url}/dat-hang/{slug}?src=qr`.
"""

from __future__ import annotations

import base64
import io
import os
from typing import Any, Iterable

import qrcode

from services.catalog_registry import (
    DEFAULT_PUBLIC_BASE_URL,
    get_service_landing_configs,
    get_services_catalog,
)

# Short, clean print titles keyed by landing slug
_PRINT_TITLE_OVERRIDES: dict[str, str] = {
    "tang-hot-lien-quan": "Tăng Hot Liên Quân",
    "locket-gold": "Nâng Cấp Locket Gold",
    "tang-view-tiktok": "Tăng View TikTok",
    "tang-follow-tiktok": "Tăng Follow TikTok",
    "tang-like-facebook": "Tăng Like Facebook",
    "chung-suc-lien-quan": "Chung Sức Liên Quân",
    "cho-premium": "Chợ Tài Khoản Premium",
}

# Mapping from extra core catalog service keys -> /dat-hang/<slug>
_EXTRA_CORE_SLUGS: dict[str, tuple[str, str, str]] = {
    "chungsuc": ("chung-suc-lien-quan", "Liên Quân Mobile", "Giá ưu đãi theo gói"),
    "premium": ("cho-premium", "Tài Khoản Premium", "Giá cập nhật trực tiếp"),
}


def resolve_qr_public_base_url() -> str:
    raw = str(os.environ.get("APP_BASE_URL") or DEFAULT_PUBLIC_BASE_URL).strip().rstrip("/")
    if not raw.startswith(("http://", "https://")):
        return DEFAULT_PUBLIC_BASE_URL
    return raw


def generate_qr_png_data_url(target_url: str, *, box_size: int = 12, border: int = 4) -> str:
    """Generate a pure black-on-white QR PNG dataURL using Error Correction Level H."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=max(8, min(20, int(box_size))),
        border=max(4, min(8, int(border))),
    )
    qr.add_data(str(target_url).strip())
    qr.make(fit=True)
    img = qr.make_image(fill_color="#000000", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _format_landing_price(landing: dict[str, Any]) -> str:
    price_range = str(landing.get("price_range_label") or "").strip()
    if price_range:
        return price_range
    min_fmt = str(landing.get("min_price_formatted") or "").strip()
    unit = str(landing.get("pricing_unit_label") or "").strip()
    if min_fmt and unit:
        return f"Từ {min_fmt} {unit}".strip()
    if min_fmt:
        return f"Từ {min_fmt}"
    offer = landing.get("offer") if isinstance(landing.get("offer"), dict) else {}
    raw_price = offer.get("price") or offer.get("lowPrice")
    if raw_price:
        try:
            n = int(float(str(raw_price)))
            return f"Từ {n:,}đ".replace(",", ".")
        except Exception:
            pass
    return "Xem bảng giá trực tiếp"


def get_qr_catalog_services(*, base_url: str | None = None, include_qr: bool = True) -> list[dict[str, Any]]:
    """Return all printable catalog services with live prices and optional QR PNG data URLs."""
    origin = (base_url or resolve_qr_public_base_url()).rstrip("/")
    items: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()

    landings = get_service_landing_configs(base_url=origin)
    if isinstance(landings, dict):
        for slug, cfg in landings.items():
            clean_slug = str(slug or "").strip().lower()
            if not clean_slug or clean_slug in seen_slugs:
                continue
            seen_slugs.add(clean_slug)
            order_path = f"/dat-hang/{clean_slug}?src=qr"
            order_url = f"{origin}{order_path}"
            name = _PRINT_TITLE_OVERRIDES.get(clean_slug) or str(cfg.get("h1_title") or clean_slug).strip()
            price_label = _format_landing_price(cfg)
            category_label = str(cfg.get("category_label") or cfg.get("badge") or "Dịch vụ số").strip()
            entry: dict[str, Any] = {
                "slug": clean_slug,
                "name": name,
                "category_label": category_label,
                "price_label": price_label,
                "order_path": order_path,
                "order_url": order_url,
                "display_url": order_url.replace("https://", "").replace("http://", "").split("?")[0],
                "enabled": bool(cfg.get("enabled", True)),
                "is_maintenance": bool(cfg.get("is_maintenance", False)),
            }
            if include_qr:
                entry["qr_data_url"] = generate_qr_png_data_url(order_url)
            items.append(entry)

    # Include extra active core sales services not covered by the 5 SEO landings
    for svc in get_services_catalog(include_maintenance=True):
        key = str(svc.get("key") or "").strip().lower()
        if key not in _EXTRA_CORE_SLUGS:
            continue
        extra_slug, cat_label, default_price = _EXTRA_CORE_SLUGS[key]
        if extra_slug in seen_slugs:
            continue
        seen_slugs.add(extra_slug)
        order_path = f"/dat-hang/{extra_slug}?src=qr"
        order_url = f"{origin}{order_path}"
        name = _PRINT_TITLE_OVERRIDES.get(extra_slug) or str(svc.get("label") or extra_slug).strip()
        entry = {
            "slug": extra_slug,
            "name": name,
            "category_label": cat_label,
            "price_label": default_price,
            "order_path": order_path,
            "order_url": order_url,
            "display_url": order_url.replace("https://", "").replace("http://", "").split("?")[0],
            "enabled": bool(svc.get("enabled", True)),
            "is_maintenance": bool(svc.get("is_maintenance", False)),
        }
        if include_qr:
            entry["qr_data_url"] = generate_qr_png_data_url(order_url)
        items.append(entry)

    return items


def build_selected_qr_cards(
    selected_slugs: Iterable[str] | None = None,
    *,
    base_url: str | None = None,
) -> list[dict[str, Any]]:
    """Build QR card objects for selected slugs (or all services when None)."""
    all_items = get_qr_catalog_services(base_url=base_url, include_qr=False)
    if selected_slugs is not None:
        wanted = {str(s or "").strip().lower() for s in selected_slugs if str(s or "").strip()}
        chosen = [it for it in all_items if it["slug"] in wanted]
    else:
        chosen = all_items

    out: list[dict[str, Any]] = []
    for it in chosen:
        card = dict(it)
        card["qr_data_url"] = generate_qr_png_data_url(card["order_url"])
        out.append(card)
    return out
