# -*- coding: utf-8 -*-
"""
Single Source of Truth (SSOT) Catalog Registry for DTHub:
  - Free Creator & SEO Tools (`get_free_tools_catalog`, `get_free_tools_count`, `is_core_tool`)
  - Core & Retention Services (`get_services_catalog`, `get_services_catalog_map`)
  - 5 SEO Service Landing Pages (`get_service_landing_configs`, `get_service_landing_config`)
  - Shared Public Sanitizer & Safe JSON-LD Helpers (`_sanitize_public_copy`, `_safe_json_ld`)

Strict Invariants:
  - ZERO outbound HTTP calls in catalog/status assembly (< 5ms TTFB on GET /).
  - ZERO internal partner leaks (autonhanh, tangtim, tikwm, thueapibank, cost/provider keys).
  - Safe PostgreSQL (`pg8000`) & SQLite session lifecycle: rollback on error, close in finally,
    zero literal bind parameters in `.group_by()`.
"""

from __future__ import annotations

import copy
import json
import math
import re
import sys
import unicodedata
from typing import Any

import config_manager
import models
from utils import (
    check_upstream_balance_guard,
    extract_mxh_raw_unit_price,
    format_currency_vnd,
    is_sale_campaign_active,
    resolve_hotlike_package_spec,
    resolve_locket_package_pricing,
)
from validation import resolve_trusted_public_base_url, safe_float, safe_int

DEFAULT_PUBLIC_BASE_URL = "https://dth206.vercel.app"
_DEFAULT_UPDATED_AT = "2026-12-07"

_INTERNAL_PARTNER_RE = re.compile(
    r"\b(?:autonhanh|auto\s*nhanh|tangtim|tang\s*tim|tikwm|thueapibank|followhot|hotlike\.vn)"
    r"(?:\.[a-z0-9-]+)?\b",
    re.IGNORECASE,
)
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+")

_FORBIDDEN_PUBLIC_KEYS = frozenset({
    "provider",
    "provider_id",
    "provider_service_id",
    "partner",
    "partner_id",
    "partner_service_id",
    "cost",
    "cost_amount",
    "cost_price",
    "cost_per_pack",
    "provider_cost",
    "mother_price_per_thousand",
    "base_price",
    "rate_usd_per_1k",
    "rate",
    "api_key",
    "api_token",
    "token",
    "password",
    "secret",
    "supplier",
    "supplier_id",
    "upstream",
    "upstream_id",
    "internal_note",
    "markup_percent",
})
_FORBIDDEN_PUBLIC_PREFIXES = (
    "provider_",
    "partner_",
    "cost_",
    "internal_",
    "supplier_",
    "upstream_",
    "autonhanh",
    "tangtim",
    "tikwm",
    "thueapibank",
)

_MXH_PRICE_PREFIX_RE = re.compile(
    r"^\s*\[\s*\d+(?:[.,]\d+)?\s*(?:đ|d|vnd|xu)?\s*(?:/\s*(?:lượt|luot|1k|1000|unit|cái|cai|sp|view|like|follow|sub)?)?\s*\]\s*",
    flags=re.IGNORECASE,
)
_MXH_PRICE_INLINE_RE = re.compile(
    r"\s*\[\s*\d+(?:[.,]\d+)?\s*(?:đ|d|vnd|xu)\s*/\s*(?:lượt|luot|1k|1000|unit)\s*\]\s*",
    flags=re.IGNORECASE,
)


def _sanitize_public_copy(text: Any, fallback: str = "", max_len: int = 0) -> str:
    """Scrub internal partner/provider tokens and control characters from any public string."""
    raw = str(text or "").strip()
    if not raw:
        return fallback
    cleaned = _CTRL_CHARS_RE.sub(" ", raw)
    cleaned = _INTERNAL_PARTNER_RE.sub("DTHub", cleaned)
    # Collapse repeated adjacent "DTHub DTHub" left by multi-token matches
    cleaned = re.sub(r"\bDTHub(?:\s+DTHub)+\b", "DTHub", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    if not cleaned:
        return fallback
    if max_len and max_len > 0:
        cleaned = cleaned[:max_len].strip()
    return cleaned or fallback


def _sanitize_public_obj(obj: Any) -> Any:
    """Recursively strip forbidden internal keys and sanitize strings inside public payloads."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            k_low = str(k or "").strip().lower()
            if k_low in _FORBIDDEN_PUBLIC_KEYS or k_low.startswith(_FORBIDDEN_PUBLIC_PREFIXES):
                continue
            out[k] = _sanitize_public_obj(v)
        return out
    if isinstance(obj, list):
        return [_sanitize_public_obj(item) for item in obj]
    if isinstance(obj, tuple):
        return [_sanitize_public_obj(item) for item in obj]
    if isinstance(obj, str):
        return _sanitize_public_copy(obj, fallback="")
    return obj


def _safe_json_ld(obj: Any) -> str:
    """Serialize JSON-LD safely for <script type='application/ld+json'> blocking </script> breakout XSS."""
    raw = json.dumps(_sanitize_public_obj(obj), ensure_ascii=False)
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _resolve_public_base_url(base_url: str | None = None) -> str:
    if base_url:
        clean = str(base_url).strip().rstrip("/")
        if clean.startswith(("http://", "https://")):
            return clean
    app_mod = sys.modules.get("app")
    if app_mod is not None:
        fn = getattr(app_mod, "_get_seo_public_base_url", None)
        if callable(fn):
            try:
                resolved = str(fn() or "").strip().rstrip("/")
                if resolved.startswith(("http://", "https://")):
                    return resolved
            except Exception:
                pass
    trusted = resolve_trusted_public_base_url()
    if trusted:
        return trusted.rstrip("/")
    return DEFAULT_PUBLIC_BASE_URL


def _resolve_cfg(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    if isinstance(cfg, dict):
        return cfg
    app_mod = sys.modules.get("app")
    if app_mod is not None:
        load_fn = getattr(app_mod, "load_config", None)
        if callable(load_fn):
            try:
                loaded = load_fn()
                if isinstance(loaded, dict):
                    return loaded
            except Exception:
                pass
    try:
        loaded = config_manager.load_config()
        if isinstance(loaded, dict):
            return loaded
    except Exception:
        pass
    return {}


def _resolve_services_enabled(cfg: dict[str, Any]) -> dict[str, bool]:
    fallback = cfg.get("services_enabled") if isinstance(cfg.get("services_enabled"), dict) else {}
    app_mod = sys.modules.get("app")
    if app_mod is not None:
        fn = getattr(app_mod, "get_services_enabled", None)
        if callable(fn):
            try:
                res = fn(fallback)
                if isinstance(res, dict):
                    return {str(k): bool(v) for k, v in res.items()}
            except Exception:
                pass
    try:
        from routes.admin import get_services_enabled
        res = get_services_enabled(fallback)
        if isinstance(res, dict):
            return {str(k): bool(v) for k, v in res.items()}
    except Exception:
        pass
    keys = ("chungsuc", "hotlike", "locket", "mxh", "premium", "top")
    return {k: bool(fallback.get(k, True)) for k in keys}


# ---------------------------------------------------------------------------
# 1. FREE TOOLS CATALOG (Single Source of Truth)
# ---------------------------------------------------------------------------

_FREE_TOOLS_DEFINITIONS: tuple[dict[str, Any], ...] = (
    # --- 12 Core Tools on #toolsStudioTabs ---
    {
        "key": "story_card",
        "title": "Tạo Thẻ Khoe Story Locket & Liên Quân HD",
        "short_label": "Tạo Thẻ Khoe Story",
        "slug": "tao-anh-the-locket-lien-quan",
        "url": "/tao-anh-the-locket-lien-quan",
        "tab_href": "#tool-story-card",
        "icon": "fa-solid fa-wand-magic-sparkles",
        "category": "creator",
        "category_label": "Thiết Kế Story",
        "is_standalone": False,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "story-card",
        "tool_attr": "sharecard",
        "dom_id": "",
        "badge": "Phổ biến",
        "description": "Xuất ảnh thẻ dọc 1080×1920 chuẩn Story khoe huy hiệu Locket Gold hoặc Độ Hot Liên Quân với 14 theme sưu tầm.",
        "sitemap_priority": "0.95",
        "is_active": True,
    },
    {
        "key": "uid_extractor",
        "title": "Lấy UID Facebook, ID Bài Viết & TikTok 1 Chạm",
        "short_label": "Lấy UID / Object ID",
        "slug": "lay-uid-facebook-tiktok",
        "url": "/lay-uid-facebook-tiktok",
        "tab_href": "#tool-extract-uid",
        "icon": "fa-solid fa-fingerprint",
        "category": "mxh",
        "category_label": "Tiện Ích MXH",
        "is_standalone": False,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "extract-uid",
        "tool_attr": "uid",
        "dom_id": "",
        "badge": "1 Chạm",
        "description": "Giải mã link chia sẻ Facebook /share/p/, /share/r/, vt.tiktok.com, Instagram, Threads sang UID/Object ID chuẩn.",
        "sitemap_priority": "0.95",
        "is_active": True,
    },
    {
        "key": "tiktok_dl",
        "title": "Tải Video TikTok Không Logo & Nhạc MP3 HD",
        "short_label": "Tải Video TikTok & MP3",
        "slug": "tai-video-tiktok-khong-logo",
        "url": "/tai-video-tiktok-khong-logo",
        "tab_href": "#tool-tiktok-dl",
        "icon": "fa-brands fa-tiktok",
        "category": "tiktok",
        "category_label": "TikTok",
        "is_standalone": False,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "tiktok-dl",
        "tool_attr": "tiktok",
        "dom_id": "",
        "badge": "Full HD",
        "description": "Tải video TikTok sạch 100% không dính watermark ID và tách file nhạc nền MP3 gốc tốc độ cao miễn phí.",
        "sitemap_priority": "0.95",
        "is_active": True,
    },
    {
        "key": "qr_studio",
        "title": "Tạo Mã QR Cá Nhân Đổi Màu Vĩnh Viễn",
        "short_label": "Tạo Mã QR Cá Nhân",
        "slug": "tao-ma-qr-ca-nhan-doi-mau",
        "url": "/tao-ma-qr-ca-nhan-doi-mau",
        "tab_href": "#tool-qr-studio",
        "icon": "fa-solid fa-qrcode",
        "category": "utility",
        "category_label": "Tiện Ích",
        "is_standalone": False,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "qr-studio",
        "tool_attr": "qr",
        "dom_id": "",
        "badge": "Không hết hạn",
        "description": "Tạo mã QR tĩnh tùy biến màu sắc cho link Facebook, Zalo, TikTok, Wi-Fi hoặc danh thiếp và tải ảnh PNG nét cao.",
        "sitemap_priority": "0.95",
        "is_active": True,
    },
    {
        "key": "bio_builder",
        "title": "Tạo Trang Bio Cá Nhân Miễn Phí (/u/)",
        "short_label": "Tạo Bio Cá Nhân /u/",
        "slug": "tao-bio-mien-phi",
        "url": "/tao-bio-mien-phi",
        "tab_href": "/tao-bio-mien-phi",
        "icon": "fa-solid fa-id-card-clip",
        "category": "creator",
        "category_label": "Creator Bio",
        "is_standalone": True,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "bio-builder",
        "tool_attr": "",
        "dom_id": "",
        "badge": "Bio /u/",
        "description": "Tạo trang Bio cá nhân chuẩn iOS gom link Locket, TikTok, Facebook, UID Liên Quân và mã VietQR cá nhân miễn phí.",
        "sitemap_priority": "0.85",
        "is_active": True,
    },
    {
        "key": "lq_name",
        "title": "Tạo Tên Kí Tự Đặc Biệt Liên Quân & Font Bio",
        "short_label": "Tên Kí Tự LQ & Font Bio",
        "slug": "tao-ten-ki-tu-dac-biet-lien-quan",
        "url": "/tao-ten-ki-tu-dac-biet-lien-quan",
        "tab_href": "/tao-ten-ki-tu-dac-biet-lien-quan",
        "icon": "fa-solid fa-wand-magic-sparkles",
        "category": "lienquan",
        "category_label": "Liên Quân Mobile",
        "is_standalone": True,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "lq-name",
        "tool_attr": "",
        "dom_id": "",
        "badge": "12 Ký Tự",
        "description": "Tạo tên kí tự đặc biệt Liên Quân chuẩn giới hạn 12 ký tự, đổi 12 kiểu chữ Bio và tải ảnh bìa HD YouTube.",
        "sitemap_priority": "0.85",
        "is_active": True,
    },
    {
        "key": "lq_pk",
        "title": "Đấu Trường So Kè PK Độ Hot 1v1 Liên Quân",
        "short_label": "PK Độ Hot 1v1",
        "slug": "pk-do-hot-lien-quan",
        "url": "/pk-do-hot-lien-quan",
        "tab_href": "/pk-do-hot-lien-quan",
        "icon": "fa-solid fa-fire-flame-curved",
        "category": "lienquan",
        "category_label": "Liên Quân Mobile",
        "is_standalone": True,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "lq-pk",
        "tool_attr": "",
        "dom_id": "",
        "badge": "1v1 PK",
        "description": "So kè chỉ số Độ Hot 1v1 giữa hai UID Liên Quân Mobile theo thời gian thực và xuất thẻ ảnh PK HD khoe Story.",
        "sitemap_priority": "0.85",
        "is_active": True,
    },
    {
        "key": "tiktok_audit",
        "title": "Bác Sĩ Chấm Điểm Sức Khỏe Kênh TikTok 0–100",
        "short_label": "Bác Sĩ Kênh TikTok",
        "slug": "cham-diem-kenh-tiktok",
        "url": "/cham-diem-kenh-tiktok",
        "tab_href": "/cham-diem-kenh-tiktok",
        "icon": "fa-solid fa-stethoscope",
        "category": "tiktok",
        "category_label": "TikTok",
        "is_standalone": True,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "tiktok-audit",
        "tool_attr": "",
        "dom_id": "",
        "badge": "Audit 0–100",
        "description": "Chấm điểm sức khỏe kênh TikTok 0–100 theo tỷ lệ Tim/View, Bình luận, Chia sẻ, bắt bệnh điểm nghẽn và gợi ý tối ưu.",
        "sitemap_priority": "0.85",
        "is_active": True,
    },
    {
        "key": "hashtags",
        "title": "Kho Hashtag Gợi Ý TikTok & Reels Hằng Ngày",
        "short_label": "Hashtag Gợi Ý Hằng Ngày",
        "slug": "hashtag-xu-huong",
        "url": "/hashtag-xu-huong",
        "tab_href": "/hashtag-xu-huong",
        "icon": "fa-solid fa-hashtag",
        "category": "mxh",
        "category_label": "Tiện Ích MXH",
        "is_standalone": True,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "hashtags",
        "tool_attr": "",
        "dom_id": "",
        "badge": "Cập nhật 24h",
        "description": "Bộ Hashtag gợi ý theo chủ đề, luân phiên mỗi 24 giờ (không phải số liệu xu hướng trực tiếp) cho Liên Quân, Locket, Biến hình, Review, Thời trang & Affiliate.",
        "sitemap_priority": "0.85",
        "is_active": True,
    },
    {
        "key": "pool_pot",
        "title": "Góp Quỹ Chung VietQR Chốt Đơn Nhóm",
        "short_label": "Góp Quỹ Chung VietQR",
        "slug": "tao-gop-quy",
        "url": "/tao-gop-quy",
        "tab_href": "/tao-gop-quy",
        "icon": "fa-solid fa-piggy-bank",
        "category": "utility",
        "category_label": "Thanh Toán Nhóm",
        "is_standalone": True,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "pool-pot",
        "tool_attr": "",
        "dom_id": "",
        "badge": "Auto VietQR",
        "description": "Tạo quỹ góp chung mã GOP riêng để bạn bè cùng chuyển khoản cộng dồn tiến độ, xác minh gói và đối soát khi đạt 100%.",
        "sitemap_priority": "0.85",
        "is_active": True,
    },
    {
        "key": "avatar_frame",
        "title": "Xưởng Tạo Khung Avatar VIP 1080×1080",
        "short_label": "Khung Avatar VIP",
        "slug": "tao-khung-avatar",
        "url": "/tao-khung-avatar",
        "tab_href": "/tao-khung-avatar",
        "icon": "fa-solid fa-crown",
        "category": "creator",
        "category_label": "Thiết Kế Ảnh",
        "is_standalone": True,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "avatar-frame",
        "tool_attr": "",
        "dom_id": "",
        "badge": "HD 1080px",
        "description": "Ghép khung avatar phát sáng HD 1080×1080 ngay trên trình duyệt với 6 mẫu khung VIP Liên Quân & Locket Gold.",
        "sitemap_priority": "0.85",
        "is_active": True,
    },
    {
        "key": "affiliate",
        "title": "Kiếm Hoa Hồng Giới Thiệu Bạn Bè (Affiliate)",
        "short_label": "Kiếm Hoa Hồng",
        "slug": "",
        "url": "/?tab=tools&tool=affiliate",
        "tab_href": "#tool-affiliate",
        "icon": "fa-solid fa-link",
        "category": "growth",
        "category_label": "Cộng Tác Viên",
        "is_standalone": False,
        "is_core_tool": True,
        "in_studio_tabs": True,
        "subtool": "affiliate",
        "tool_attr": "affiliate",
        "dom_id": "btnQuickJumpAffiliate",
        "badge": "Hoa hồng",
        "description": "Tạo link giới thiệu theo SĐT Zalo nhận hoa hồng tự động quy đổi Voucher khi bạn bè đặt đơn thành công.",
        "sitemap_priority": "",
        "is_active": True,
    },
    # --- 2 New Viral Tools (Wave 2 Growth) ---
    {
        "key": "shadowban_check",
        "title": "Kiểm Tra Shadowban TikTok & Mốc Mở Kiếm Tiền",
        "short_label": "Check Shadowban TikTok",
        "slug": "kiem-tra-shadowban-tiktok",
        "url": "/kiem-tra-shadowban-tiktok",
        "tab_href": "/kiem-tra-shadowban-tiktok",
        "icon": "fa-solid fa-shield-halved",
        "category": "tiktok",
        "category_label": "TikTok",
        "is_standalone": True,
        "is_core_tool": False,
        "in_studio_tabs": True,
        "subtool": "shadowban-check",
        "tool_attr": "",
        "dom_id": "",
        "badge": "Mới",
        "description": "Phát hiện dấu hiệu bóp tương tác / shadowban (vòng 200 view), đo tỷ lệ Tim/View và ước tính Follow/View thiếu để mở TikTok Shop (1K) & Bật Kiếm Tiền (10K).",
        "sitemap_priority": "0.90",
        "is_active": True,
    },
    {
        "key": "channel_income",
        "title": "Tính Thu Nhập Kênh TikTok & YouTube (RPM & Booking)",
        "short_label": "Tính Thu Nhập Kênh",
        "slug": "tinh-thu-nhap-kenh",
        "url": "/tinh-thu-nhap-kenh",
        "tab_href": "/tinh-thu-nhap-kenh",
        "icon": "fa-solid fa-sack-dollar",
        "category": "creator",
        "category_label": "Thu Nhập Creator",
        "is_standalone": True,
        "is_core_tool": False,
        "in_studio_tabs": True,
        "subtool": "channel-income",
        "tool_attr": "",
        "dom_id": "",
        "badge": "Mới",
        "description": "Ước tính doanh thu hàng tháng từ RPM quảng cáo, Booking nhãn hàng và tỷ lệ tương tác Engagement Rate cho kênh TikTok & YouTube.",
        "sitemap_priority": "0.90",
        "is_active": True,
    },
    {
        "key": "mod_aov",
        "title": "Kho Mod & Gộp File Mod Liên Quân (.zip / .3105) Trên Trình Duyệt",
        "short_label": "Kho & Gộp Mod LQ",
        "slug": "mod-aov",
        "url": "/mod-aov",
        "tab_href": "/mod-aov",
        "icon": "fa-solid fa-box-archive",
        "category": "lienquan",
        "category_label": "Liên Quân Mobile",
        "is_standalone": True,
        "is_core_tool": False,
        "in_studio_tabs": True,
        "subtool": "mod-aov",
        "tool_attr": "",
        "dom_id": "",
        "badge": "Client 100%",
        "description": "Quản lý Kho Mod Liên Quân, chuẩn hoá cấu trúc Resources/, gộp cộng dồn nhiều gói mod không mất tiếng, xem cây thư mục và chuyển đổi .zip ⇄ .3105 100% trực tiếp trên trình duyệt.",
        "sitemap_priority": "0.90",
        "is_active": True,
    },
    # --- 2 Additional Standalone Tool-Led SEO Pages ---
    {
        "key": "hotlike_check",
        "title": "Check UID & Kiểm Tra Độ Hot Liên Quân Online",
        "short_label": "Check UID Liên Quân",
        "slug": "kiem-tra-do-hot-lien-quan",
        "url": "/kiem-tra-do-hot-lien-quan",
        "tab_href": "/kiem-tra-do-hot-lien-quan",
        "icon": "fa-solid fa-fire",
        "category": "lienquan",
        "category_label": "Liên Quân Mobile",
        "is_standalone": True,
        "is_core_tool": False,
        "in_studio_tabs": True,
        "subtool": "hotlike-check",
        "tool_attr": "",
        "dom_id": "",
        "badge": "Liên Quân",
        "description": "Tra cứu tên nhân vật In-game, ảnh đại diện và kiểm tra tài khoản Liên Quân chính xác bằng UID trước khi đặt tăng độ hot.",
        "sitemap_priority": "0.95",
        "is_active": True,
    },
    {
        "key": "link_doctor",
        "title": "Bác Sĩ Kiểm Tra Link Bài Viết Công Khai MXH",
        "short_label": "Bác Sĩ Kiểm Tra Link",
        "slug": "kiem-tra-link-cong-khai",
        "url": "/kiem-tra-link-cong-khai",
        "tab_href": "/kiem-tra-link-cong-khai",
        "icon": "fa-solid fa-user-check",
        "category": "mxh",
        "category_label": "Tiện Ích MXH",
        "is_standalone": True,
        "is_core_tool": False,
        "in_studio_tabs": True,
        "subtool": "link-doctor",
        "tool_attr": "",
        "dom_id": "",
        "badge": "Public Check",
        "description": "Chẩn đoán trạng thái PUBLIC hay PRIVATE_OR_LOCKED của link Facebook, TikTok, Instagram, YouTube trước khi tăng tương tác.",
        "sitemap_priority": "0.95",
        "is_active": True,
    },
)

_TOOL_BY_KEY: dict[str, dict[str, Any]] = {t["key"]: t for t in _FREE_TOOLS_DEFINITIONS}
_TOOL_BY_SLUG: dict[str, dict[str, Any]] = {t["slug"]: t for t in _FREE_TOOLS_DEFINITIONS if t.get("slug")}
_TOOL_BY_SUBTOOL: dict[str, dict[str, Any]] = {t["subtool"]: t for t in _FREE_TOOLS_DEFINITIONS if t.get("subtool")}


def get_free_tools_catalog(
    active_only: bool = True,
    core_only: bool = False,
    studio_only: bool = False,
) -> list[dict[str, Any]]:
    """Return normalized Single Source of Truth list of free DTHub creator & SEO tools."""
    out: list[dict[str, Any]] = []
    for item in _FREE_TOOLS_DEFINITIONS:
        if active_only and not item.get("is_active", True):
            continue
        if core_only and not item.get("is_core_tool", False):
            continue
        if studio_only and not item.get("in_studio_tabs", False):
            continue
        cloned = dict(item)
        cloned["include_in_sitemap"] = bool(cloned.get("slug") and cloned.get("sitemap_priority"))
        out.append(cloned)
    return out


get_free_tools = get_free_tools_catalog


def get_free_tools_count(
    active_only: bool = True,
    core_only: bool = False,
    studio_only: bool = False,
) -> int:
    """Return total count of free tools in the Single Source of Truth catalog."""
    return len(
        get_free_tools_catalog(
            active_only=active_only,
            core_only=core_only,
            studio_only=studio_only,
        )
    )


def is_core_tool(tool_or_key: Any) -> bool:
    """Return True when the given tool dict, key, slug, or subtool belongs to the 12 core studio tools."""
    if isinstance(tool_or_key, dict):
        if "is_core_tool" in tool_or_key:
            return bool(tool_or_key.get("is_core_tool"))
        lookup = str(
            tool_or_key.get("key")
            or tool_or_key.get("slug")
            or tool_or_key.get("subtool")
            or ""
        ).strip().lower()
    else:
        lookup = str(tool_or_key or "").strip().lstrip("/").lower()
    if not lookup:
        return False
    item = _TOOL_BY_KEY.get(lookup) or _TOOL_BY_SLUG.get(lookup) or _TOOL_BY_SUBTOOL.get(lookup)
    return bool(item and item.get("is_core_tool"))


def get_free_tool(identifier: str) -> dict[str, Any] | None:
    """Lookup a single free tool metadata dict by key, slug, or subtool."""
    clean = str(identifier or "").strip().lstrip("/").lower()
    if not clean:
        return None
    found = _TOOL_BY_KEY.get(clean) or _TOOL_BY_SLUG.get(clean) or _TOOL_BY_SUBTOOL.get(clean)
    if not found:
        return None
    out = dict(found)
    out["include_in_sitemap"] = bool(out.get("slug") and out.get("sitemap_priority"))
    return out


def get_sitemap_tool_entries(base_url: str | None = None, lastmod: str = _DEFAULT_UPDATED_AT) -> list[dict[str, str]]:
    """Build normalized sitemap entries for all free tools with standalone SEO URLs."""
    base = _resolve_public_base_url(base_url)
    entries: list[dict[str, str]] = []
    seen_locs: set[str] = set()
    for tool in get_free_tools_catalog(active_only=True):
        slug = str(tool.get("slug") or "").strip().lstrip("/")
        if not slug or not tool.get("include_in_sitemap"):
            continue
        loc = f"{base}/{slug}"
        if loc in seen_locs:
            continue
        seen_locs.add(loc)
        entries.append({
            "loc": loc,
            "lastmod": lastmod,
            "changefreq": "daily" if slug == "hashtag-xu-huong" else "weekly",
            "priority": str(tool.get("sitemap_priority") or "0.85"),
        })
    return entries


# ---------------------------------------------------------------------------
# 2. SERVICES CATALOG (Zero-HTTP DB/Config Sync across /, /status, /blog, Guide)
# ---------------------------------------------------------------------------

_SERVICE_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "key": "hotlike",
        "code": "HOTLIKE",
        "label": "Tăng Hot Liên Quân",
        "short_label": "Tăng Hot LQ",
        "tier": "core_sales",
        "tab": "hotlike",
        "tab_url": "/?tab=hotlike",
        "url": "/?tab=hotlike",
        "landing_url": "/dich-vu/tang-hot-lien-quan",
        "seo_url": "/tang-do-hot-lien-quan",
        "guide_topic": "lienquan",
        "icon": "fa-solid fa-fire-flame-curved",
        "description": "Tăng Độ Hot trang cá nhân và thả tim Khoảnh Khắc Liên Quân tự động 24/7 chỉ cần UID, kiểm tra đúng tên nhân vật trước khi đặt.",
    },
    {
        "key": "chungsuc",
        "code": "CHUNGSUC",
        "label": "Chung Sức Liên Quân",
        "short_label": "Chung Sức LQ",
        "tier": "core_sales",
        "tab": "chungsuc",
        "tab_url": "/?tab=chungsuc",
        "url": "/?tab=chungsuc",
        "landing_url": "/chung-suc-lien-quan-ss-sss",
        "seo_url": "/chung-suc-lien-quan-ss-sss",
        "guide_topic": "lienquan",
        "icon": "fa-solid fa-people-group",
        "description": "Chạy sự kiện Chung Sức Liên Quân mở rương skin S+/SS/SSS siêu tốc chỉ cần mã mời sự kiện, tự động hoàn Voucher nếu lỗi.",
    },
    {
        "key": "locket",
        "code": "LOCKET",
        "label": "Nâng Cấp Locket Gold",
        "short_label": "Locket Gold",
        "tier": "core_sales",
        "tab": "locket",
        "tab_url": "/?tab=locket",
        "url": "/?tab=locket",
        "landing_url": "/dich-vu/locket-gold",
        "seo_url": "/locket-gold-ios-vinh-vien",
        "guide_topic": "locket",
        "icon": "fa-solid fa-heart",
        "description": "Kích hoạt Locket Gold iOS vĩnh viễn không cần mật khẩu iCloud hay Apple ID, giữ nguyên ảnh và danh sách bạn bè.",
    },
    {
        "key": "mxh",
        "code": "MXH",
        "label": "Mạng Xã Hội (MXH)",
        "short_label": "Tăng Tương Tác MXH",
        "tier": "core_sales",
        "tab": "mxh",
        "tab_url": "/?tab=mxh",
        "url": "/?tab=mxh",
        "landing_url": "/dich-vu/tang-view-tiktok",
        "seo_url": "/tang-tim-view-follow-tiktok",
        "guide_topic": "mxh",
        "icon": "fa-solid fa-chart-line",
        "description": "Tăng View, Tim, Follow, Like, Sub cho TikTok, Facebook, YouTube, Instagram, Threads, Telegram và Shopee tự động 24/7.",
    },
    {
        "key": "premium",
        "code": "PREMIUM",
        "label": "Chợ Premium",
        "short_label": "Chợ Premium",
        "tier": "core_sales",
        "tab": "premium",
        "tab_url": "/?tab=premium",
        "url": "/?tab=premium",
        "landing_url": "/tai-khoan-premium-netflix-spotify-canva",
        "seo_url": "/tai-khoan-premium-netflix-spotify-canva",
        "guide_topic": "premium",
        "icon": "fa-solid fa-crown",
        "description": "Nâng cấp tài khoản bản quyền Canva Pro, YouTube Premium, Spotify, Netflix Ultra HD với chính sách bảo hành minh bạch.",
    },
    {
        "key": "top",
        "code": "TOP",
        "label": "Top Đại Gia",
        "short_label": "Top Đại Gia",
        "tier": "retention",
        "tab": "top",
        "tab_url": "/?tab=top",
        "url": "/?tab=top",
        "landing_url": "/dac-quyen-vip",
        "seo_url": "/dac-quyen-vip",
        "guide_topic": "voucher",
        "icon": "fa-solid fa-trophy",
        "description": "Bảng xếp hạng tri ân khách hàng thân thiết và đặc quyền giảm giá VIP trọn đời theo SĐT Zalo đặt đơn.",
    },
)


def _read_db_maintenance_snapshot() -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """
    Safely read ServiceConfig & HotlikeMaintenanceState from DB + RAM cache ONLY.
    Never performs outbound HTTP requests.
    """
    svc_map: dict[str, dict[str, Any]] = {}
    hl_state: dict[str, Any] = {}

    db = models.SessionLocal()
    try:
        for sc in db.query(models.ServiceConfig).all():
            s_key = str(getattr(sc, "service_key", "") or "").strip().lower()
            if not s_key:
                continue
            status_state = str(getattr(sc, "status_state", "") or "OPERATIONAL").strip().upper()
            is_active = bool(getattr(sc, "is_active", True))
            raw_msg = str(getattr(sc, "maintenance_msg", "") or "").strip()
            svc_map[s_key] = {
                "is_active": is_active,
                "status_state": status_state,
                "is_maintenance": (not is_active) or (status_state == "MAINTENANCE"),
                "is_degraded": status_state == "DEGRADED",
                "maintenance_msg": _sanitize_public_copy(raw_msg, fallback=""),
            }
        try:
            hl_fn = getattr(models, "get_hotlike_maintenance_state", None)
            if callable(hl_fn):
                res = hl_fn(conn=db)
                if isinstance(res, dict):
                    hl_state = res
        except Exception:
            pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        try:
            db.close()
        except Exception:
            pass

    # Merge zero-network in-memory cache if available
    try:
        from services.partners import get_cached_autonanh_service_status
        cached = get_cached_autonanh_service_status("FOLLOWHOT")
        if isinstance(cached, dict):
            if "fire_maintenance" in cached or "moment_maintenance" in cached:
                hl_state["fire_maintenance"] = bool(hl_state.get("fire_maintenance")) or bool(
                    cached.get("fire_maintenance")
                )
                hl_state["moment_maintenance"] = bool(hl_state.get("moment_maintenance")) or bool(
                    cached.get("moment_maintenance")
                )
            elif cached.get("is_maintenance") is True:
                hl_state["fire_maintenance"] = True
                hl_state["moment_maintenance"] = True
            if cached.get("chung_suc_maintenance") is True:
                hl_state["chung_suc_maintenance"] = True
    except Exception:
        pass

    return svc_map, hl_state


def get_services_catalog(
    cfg: dict[str, Any] | None = None,
    include_maintenance: bool = True,
) -> list[dict[str, Any]]:
    """
    Return normalized ordered catalog for the 6 portal tabs
    (`hotlike`, `chungsuc`, `locket`, `mxh`, `premium`, `top`).
    Reads `enabled` from `get_services_enabled` and `is_maintenance` safely from DB/config
    without any outbound HTTP calls.
    """
    resolved_cfg = _resolve_cfg(cfg)
    services_enabled = _resolve_services_enabled(resolved_cfg)
    hl_cfg = resolved_cfg.get("hotlike_services") if isinstance(resolved_cfg.get("hotlike_services"), dict) else {}

    svc_db_map: dict[str, dict[str, Any]] = {}
    hl_state: dict[str, Any] = {}
    if include_maintenance:
        svc_db_map, hl_state = _read_db_maintenance_snapshot()

    items: list[dict[str, Any]] = []
    for base_def in _SERVICE_DEFINITIONS:
        key = base_def["key"]
        enabled = bool(services_enabled.get(key, True))
        db_info = svc_db_map.get(key, {})

        is_maint = False
        partial_maint = False
        status_state = "OPERATIONAL"
        maint_reason = ""

        if include_maintenance:
            db_maint = bool(db_info.get("is_maintenance"))
            db_degraded = bool(db_info.get("is_degraded"))
            db_msg = str(db_info.get("maintenance_msg") or "").strip()

            if key == "hotlike":
                fire_cfg = hl_cfg.get("fire") if isinstance(hl_cfg.get("fire"), dict) else {}
                moment_cfg = hl_cfg.get("moment") if isinstance(hl_cfg.get("moment"), dict) else {}
                fire_en = fire_cfg.get("enabled", True) is not False
                moment_en = moment_cfg.get("enabled", True) is not False
                fire_m = bool(hl_state.get("fire_maintenance")) or (not fire_en)
                moment_m = bool(hl_state.get("moment_maintenance")) or (not moment_en)
                for pkg_k, pkg_c in (("fire", fire_cfg), ("moment", moment_cfg)):
                    _, _, _, min_cost = resolve_hotlike_package_spec(
                        pkg_c,
                        default_mother_price=(1000 if pkg_k == "fire" else 800),
                    )
                    bal_ok, _ = check_upstream_balance_guard(
                        resolved_cfg,
                        "autonhanh",
                        min_cost,
                        send_msg_fn=None,
                        context_label=f"Hotlike {pkg_k}",
                    )
                    if not bal_ok:
                        if pkg_k == "fire":
                            fire_m = True
                        else:
                            moment_m = True
                all_m = (not enabled) or db_maint or (fire_m and moment_m)
                any_m = fire_m or moment_m
                is_maint = all_m
                partial_maint = (not all_m) and any_m
                if is_maint:
                    status_state = "MAINTENANCE"
                    maint_reason = db_msg or "Dịch vụ Tăng Hot Liên Quân hiện đang tạm bảo trì."
                elif partial_maint:
                    status_state = "DEGRADED"
                    maint_reason = "Một gói Tăng Hot đang tạm bảo trì, các gói còn lại hoạt động bình thường."
                elif db_degraded:
                    status_state = "DEGRADED"
            elif key == "chungsuc":
                cs_up_m = bool(hl_state.get("chung_suc_maintenance"))
                is_maint = (not enabled) or db_maint or cs_up_m
                if is_maint:
                    status_state = "MAINTENANCE"
                    maint_reason = db_msg or "Dịch vụ Chung Sức Liên Quân hiện đang tạm bảo trì."
                elif db_degraded:
                    status_state = "DEGRADED"
            else:
                is_maint = (not enabled) or db_maint
                if is_maint:
                    status_state = "MAINTENANCE"
                    maint_reason = db_msg or f"Dịch vụ {base_def['label']} hiện đang tạm bảo trì."
                elif db_degraded:
                    status_state = "DEGRADED"
        elif not enabled:
            is_maint = True
            status_state = "MAINTENANCE"

        item = dict(base_def)
        item.update({
            "enabled": enabled,
            "is_maintenance": is_maint,
            "partial_maintenance": partial_maint,
            "status_state": status_state,
            "status_label": (
                "Bảo trì"
                if is_maint
                else ("Bảo trì 1 phần" if partial_maint else ("Chậm" if status_state == "DEGRADED" else "Hoạt động"))
            ),
            "maintenance_reason": _sanitize_public_copy(maint_reason, fallback=""),
        })
        items.append(item)

    return items


def get_services_catalog_map(
    cfg: dict[str, Any] | None = None,
    include_maintenance: bool = True,
    *,
    catalog: list[dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Return a key map from the same catalog snapshot if the caller has one."""
    rows = catalog if catalog is not None else get_services_catalog(cfg=cfg, include_maintenance=include_maintenance)
    return {item["key"]: item for item in rows}


# ---------------------------------------------------------------------------
# 3. 5 SEO SERVICE LANDING PAGES (/dich-vu/<slug>)
# ---------------------------------------------------------------------------

def _clean_mxh_name(raw_name: Any) -> str:
    txt = str(raw_name or "").strip()
    if not txt:
        return ""
    while True:
        updated = _MXH_PRICE_PREFIX_RE.sub("", txt).strip()
        if updated == txt:
            break
        txt = updated
    txt = _MXH_PRICE_INLINE_RE.sub(" ", txt)
    return _sanitize_public_copy(re.sub(r"\s{2,}", " ", txt).strip(), fallback="Gói Dịch Vụ DTHub")


def _classify_mxh_item(item: dict[str, Any]) -> tuple[str, str]:
    plat = str(item.get("platform") or "").strip().lower()
    act = str(item.get("action") or "").strip().lower()
    if plat and act:
        return plat, act
    cat = str(item.get("category") or "").lower()
    name = str(item.get("name") or "").lower()
    text = f"{cat} {name}"
    if not plat:
        if "tiktok" in text or "tik tok" in text:
            plat = "tiktok"
        elif "facebook" in text or re.search(r"\bfb\b", text):
            plat = "facebook"
        elif "instagram" in text or re.search(r"\b(ig|insta)\b", text):
            plat = "instagram"
        elif "youtube" in text or re.search(r"\byt\b", text):
            plat = "youtube"
        else:
            plat = "other"
    if not act:
        if any(k in text for k in ("bình luận", "comment", "cmt")):
            act = "comment"
        elif any(k in text for k in ("theo dõi", "follow", "sub", "đăng ký", "đăng kí")):
            act = "follow"
        elif any(k in text for k in ("view", "lượt xem", "mắt live", "xem")):
            act = "view"
        elif any(k in text for k in ("tim", "like", "cảm xúc", "reaction")):
            act = "like"
        elif any(k in text for k in ("share", "chia sẻ", "lưu")):
            act = "share"
        else:
            act = "other"
    return plat, act


def _is_mxh_item_active(item: dict[str, Any]) -> bool:
    from services.tangtim_client import is_mxh_test_service
    if not isinstance(item, dict) or is_mxh_test_service(item):
        return False
    if item.get("is_maintenance") is True:
        return False
    if (item.get("enabled") is False or item.get("active") is False or item.get("is_active") is False
            or item.get("admin_disabled", False) or item.get("upstream_available", True) is False):
        return False
    return True


def _fold_ascii_lower(text: Any) -> str:
    raw = str(text or "").replace("đ", "d").replace("Đ", "d")
    norm = unicodedata.normalize("NFD", raw)
    return "".join(ch for ch in norm if unicodedata.category(ch) != "Mn").lower()


def _extract_warranty_label(item: dict[str, Any]) -> str:
    folded = _fold_ascii_lower(f"{item.get('name', '')} {item.get('description', '')} {item.get('details', '')}")
    if any(tok in folded for tok in ("khong bao hanh", "ko bao hanh", "k bh", "kbh", "no refill", "0 ngay")):
        return "Không bảo hành"
    m_days = re.search(r"(?:bao hanh|bh|refill)\s*[:\-]?\s*(\d{1,3})\s*(?:ngay|days?)", folded)
    if m_days:
        return f"Bảo hành {m_days.group(1)} ngày"
    if "bao hanh" in folded or "refill" in folded:
        return "Có bảo hành"
    return "Theo mô tả máy chủ"


def _build_mxh_landing_rows(
    cfg: dict[str, Any],
    *,
    target_platform: str,
    target_action: str,
    sample_qty: int,
    cta_url: str,
    fallback_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], bool]:
    is_sale, sale_pct = is_sale_campaign_active(cfg)
    from services.tangtim_client import canonical_mxh_services_by_id
    matched: list[dict[str, Any]] = []
    for s in canonical_mxh_services_by_id(cfg).values():
        if not _is_mxh_item_active(s):
            continue
        plat, act = _classify_mxh_item(s)
        if plat != target_platform or act != target_action:
            continue
        raw_unit = extract_mxh_raw_unit_price(s, cfg=cfg)
        if raw_unit <= 0:
            continue
        eff_unit = raw_unit * (1.0 - float(sale_pct) / 100.0) if (is_sale and 0 < sale_pct < 100) else raw_unit
        unit = round(max(0.01, eff_unit), 2)
        per_1k = max(1, int(round(unit * 1000)))
        min_q = max(1, safe_int(s.get("min"), default=100, min_v=1, max_v=10_000_000))
        max_q = max(min_q, safe_int(s.get("max"), default=100_000, min_v=min_q, max_v=100_000_000))
        eff_sample = max(min_q, min(sample_qty, max_q))
        sample_total = max(1000, int(math.ceil(unit * eff_sample)))
        sid = str(s.get("service_id") or s.get("service") or s.get("id") or "")
        unit_fmt = f"{unit:.2f}".rstrip("0").rstrip(".")
        matched.append({
            "id": sid,
            "name": _clean_mxh_name(s.get("custom_name") or s.get("name")),
            "unit_price": unit,
            "price_per_1k": per_1k,
            "unit_price_text": f"{format_currency_vnd(per_1k)} / 1.000",
            "unit_single_text": f"{unit_fmt}đ / lượt",
            "sample_qty": eff_sample,
            "sample_total": sample_total,
            "sample_total_formatted": format_currency_vnd(sample_total),
            "min_qty": min_q,
            "max_qty": max_q,
            "warranty": _extract_warranty_label(s),
            "badge": "Đang giảm giá" if (is_sale and sale_pct > 0) else "Tự động 24/7",
            "note": _sanitize_public_copy(s.get("note") or "", fallback="Xử lý tự động ngay sau VietQR"),
            "cta_url": f"{cta_url}&service_id={sid}" if sid else cta_url,
            "is_fallback": False,
        })

    if matched:
        matched.sort(key=lambda r: (r["price_per_1k"], r["min_qty"]))
        return matched[:6], False

    clean_fallback = []
    for row in fallback_rows:
        r_copy = dict(row)
        r_copy["cta_url"] = cta_url
        r_copy["is_fallback"] = True
        clean_fallback.append(_sanitize_public_obj(r_copy))
    return clean_fallback, True


def _build_locket_landing_rows(cfg: dict[str, Any], cta_url: str) -> tuple[list[dict[str, Any]], bool]:
    pay_cfg = cfg.get("payment") if isinstance(cfg.get("payment"), dict) else {}
    raw_pkgs = (
        cfg.get("locket_packages")
        or cfg.get("locket_pricing")
        or pay_cfg.get("locket_packages")
        or pay_cfg.get("packages")
    )
    has_real = isinstance(raw_pkgs, dict) and len(raw_pkgs) > 0
    pkg_keys = list(raw_pkgs.keys()) if has_real else ["no_dns", "with_dns"]
    # Keep deterministic order: with_dns first or no_dns then with_dns
    ordered_keys = []
    for preferred in ("with_dns", "no_dns"):
        if preferred in pkg_keys:
            ordered_keys.append(preferred)
    for k in pkg_keys:
        if k not in ordered_keys:
            ordered_keys.append(k)

    rows: list[dict[str, Any]] = []
    for pkg_id in ordered_keys:
        resolved = resolve_locket_package_pricing(cfg, pkg_id, vip_pct=0)
        pkg_meta = resolved.get("pkg") if isinstance(resolved.get("pkg"), dict) else {}
        amt = int(resolved.get("amount") or (30000 if pkg_id == "with_dns" else 10000))
        pkg_name = _sanitize_public_copy(
            resolved.get("package_name"),
            fallback=("Giữ Gold (Vĩnh Viễn)" if pkg_id == "with_dns" else "Locket Gold Cơ Bản"),
        )
        badge_raw = str(pkg_meta.get("badge") or ("Khuyên Dùng" if pkg_id == "with_dns" else "Tiết Kiệm"))
        desc_raw = str(
            pkg_meta.get("desc")
            or (
                "Kèm cấu hình DNS giữ Gold trọn đời trên iOS, không cần mật khẩu iCloud."
                if pkg_id == "with_dns"
                else "Kích hoạt Locket Gold nhanh 1 chạm trên iOS, thanh toán 1 lần."
            )
        )
        rows.append({
            "id": str(pkg_id),
            "name": pkg_name,
            "unit_price": amt,
            "price_per_1k": amt,
            "unit_price_text": f"{format_currency_vnd(amt)} / trọn gói",
            "sample_qty": 1,
            "sample_total": amt,
            "sample_total_formatted": format_currency_vnd(amt),
            "min_qty": 1,
            "max_qty": 1,
            "warranty": "Bảo hành cài lại iOS" if pkg_id == "with_dns" else "Kích hoạt 1 lần",
            "badge": _sanitize_public_copy(badge_raw, fallback="iOS Ready"),
            "note": _sanitize_public_copy(desc_raw, fallback=""),
            "cta_url": f"{cta_url}&pkg={pkg_id}",
            "is_fallback": not has_real,
        })
    return rows, (not has_real)


def _build_hotlike_landing_rows(cfg: dict[str, Any], cta_url: str) -> tuple[list[dict[str, Any]], bool]:
    hl_cfg = cfg.get("hotlike_services") if isinstance(cfg.get("hotlike_services"), dict) else {}
    has_real = bool(hl_cfg.get("fire") or hl_cfg.get("moment"))
    defaults = {
        "fire": {
            "name": "Hot Lửa Liên Quân (Trang cá nhân)",
            "mother_price_per_thousand": 1000,
            "markup_percent": 200,
            "min_quantity": 2000,
            "warranty": "Không tụt chỉ số",
            "note": "Tăng Độ Hot lửa trang cá nhân chuẩn UID, giữ ổn định lâu dài.",
        },
        "moment": {
            "name": "Hot Like Khoảnh Khắc (Moment)",
            "mother_price_per_thousand": 800,
            "markup_percent": 200,
            "min_quantity": 2000,
            "warranty": "Hiển thị nhanh",
            "note": "Thả tim bài đăng Khoảnh Khắc Liên Quân công khai theo UID.",
        },
    }

    rows: list[dict[str, Any]] = []
    real_rows: list[dict[str, Any]] = []
    for svc_id, default_meta in defaults.items():
        svc_cfg = hl_cfg.get(svc_id) if isinstance(hl_cfg.get(svc_id), dict) else {}
        svc_enabled = svc_cfg.get("enabled", True) is not False
        min_qty = max(2000, safe_int(svc_cfg.get("min_quantity"), default=default_meta["min_quantity"], min_v=2000))
        markup = safe_int(svc_cfg.get("markup_percent"), default=default_meta["markup_percent"], min_v=0, max_v=1000)
        mother = safe_int(svc_cfg.get("mother_price_per_thousand"), default=0, min_v=0)
        if mother <= 0:
            tiers = svc_cfg.get("price_tiers")
            if isinstance(tiers, list):
                valid_pairs = []
                for t in tiers:
                    if isinstance(t, dict):
                        q = safe_int(t.get("quantity"), default=0)
                        c = safe_int(t.get("provider_cost"), default=0)
                        if q > 0 and c > 0:
                            valid_pairs.append((q, c))
                if valid_pairs:
                    q0, c0 = min(valid_pairs, key=lambda p: p[0])
                    mother = (c0 * 1000 + q0 - 1) // q0
        has_real_mother = mother > 0
        if mother <= 0:
            mother = default_meta["mother_price_per_thousand"]
        sale_per_1k = max(500, (mother * markup + 99) // 100)

        svc_rows: list[dict[str, Any]] = []
        for qty in (min_qty, 10000):
            total_amt = max(1000, (qty * sale_per_1k + 999) // 1000)
            svc_rows.append({
                "id": f"{svc_id}_{qty}",
                "name": f"{default_meta['name']} — {qty:,}".replace(",", ".") + " Like",
                "unit_price": round(sale_per_1k / 1000.0, 2),
                "price_per_1k": sale_per_1k,
                "unit_price_text": f"{format_currency_vnd(sale_per_1k)} / 1.000 like",
                "sample_qty": qty,
                "sample_total": total_amt,
                "sample_total_formatted": format_currency_vnd(total_amt),
                "min_qty": min_qty,
                "max_qty": 1_000_000,
                "warranty": default_meta["warranty"],
                "badge": "Phổ biến" if qty == 10000 else "Khởi điểm",
                "note": default_meta["note"],
                "cta_url": f"{cta_url}&service={svc_id}&qty={qty}",
                "is_fallback": not has_real_mother,
            })
        rows.extend(svc_rows)
        if has_real_mother and svc_enabled:
            real_rows.extend(svc_rows)

    if real_rows:
        return real_rows, False
    return rows, (not has_real)


_LANDING_STATIC_BLUEPRINTS: tuple[dict[str, Any], ...] = (
    {
        "slug": "tang-view-tiktok",
        "service_key": "mxh",
        "platform": "tiktok",
        "action": "view",
        "sample_qty": 1000,
        "category": "mxh",
        "category_label": "TikTok",
        "badge": "TikTok Viral • Tự Động 24/7",
        "h1_title": "Dịch Vụ Tăng View TikTok Nhanh Lên Đề Xuất 24/7",
        "meta_title": "Tăng View TikTok Giá Rẻ Tự Động 24/7 | DTHub",
        "meta_description": "Dịch vụ tăng view TikTok tự động 24/7 chỉ cần link video công khai, 0 mật khẩu, giúp video thoát mốc 200 view và bứt tốc lên xu hướng.",
        "excerpt": "Tạo lực đẩy lượt xem tức thì trong 1–3 giờ đầu đăng clip để kích hoạt thuật toán đề xuất For You, chỉ cần dán link video TikTok công khai.",
        "cta_label": "Đặt Tăng View TikTok Ngay",
        "cta_url": "/?tab=mxh&platform=tiktok&action=view",
        "secondary_cta_label": "Kiểm tra Shadowban TikTok miễn phí",
        "secondary_cta_url": "/kiem-tra-shadowban-tiktok",
        "pricing_unit_label": "Giá tham khảo / 1.000 lượt xem",
        "fallback_rows": [
            {
                "id": "tt_view_std",
                "name": "View TikTok Tiêu Chuẩn — Lên Nhanh",
                "unit_price": 3.0,
                "price_per_1k": 3000,
                "unit_price_text": "3.000đ / 1.000 view",
                "sample_qty": 1000,
                "sample_total": 3000,
                "sample_total_formatted": "3.000đ",
                "min_qty": 500,
                "max_qty": 1000000,
                "warranty": "Không tụt",
                "badge": "Tiết Kiệm",
                "note": "Thích hợp kéo mốc vượt 200–500 view đầu cho video mới đăng.",
            },
            {
                "id": "tt_view_pro",
                "name": "View TikTok Đề Xuất — Kèm Thời Gian Xem",
                "unit_price": 6.0,
                "price_per_1k": 6000,
                "unit_price_text": "6.000đ / 1.000 view",
                "sample_qty": 1000,
                "sample_total": 6000,
                "sample_total_formatted": "6.000đ",
                "min_qty": 1000,
                "max_qty": 5000000,
                "warranty": "Ổn định cao",
                "badge": "Khuyên Dùng",
                "note": "Hỗ trợ giữ nhịp phân phối đều cho video bán hàng & TikTok Shop.",
            },
        ],
        "steps": [
            {"step": 1, "title": "Mở công khai video TikTok", "detail": "Đảm bảo video đặt chế độ Ai có thể xem: Mọi người và kênh không bật Tài khoản riêng tư."},
            {"step": 2, "title": "Sao chép link video", "detail": "Nhấn Chia sẻ → Sao chép liên kết (hỗ trợ cả tiktok.com và link rút gọn vt.tiktok.com)."},
            {"step": 3, "title": "Chọn máy chủ & số lượng", "detail": "Bấm Đặt Tăng View TikTok Ngay, chọn gói View phù hợp ngân sách và nhập SĐT Zalo nhận bảo hành."},
            {"step": 4, "title": "Quét VietQR kích hoạt tự động", "detail": "Hệ thống tự động đối soát trong 5–15 giây và đẩy lượt xem ngay 24/7."},
        ],
        "highlights": [
            "100% không yêu cầu mật khẩu hay cấp quyền tài khoản TikTok",
            "Tự động chuẩn hóa link rút gọn vt.tiktok.com / vm.tiktok.com",
            "Hoàn tiền 100% qua Voucher nếu đơn không thể xử lý",
            "Tích lũy hạng VIP tự động theo SĐT Zalo giảm đến 10%",
        ],
        "faqs": [
            {
                "q": "Tăng view TikTok tại DTHub có cần cung cấp mật khẩu kênh không?",
                "a": "Tuyệt đối không. Bạn chỉ cần dán đường dẫn video TikTok đang mở công khai.",
            },
            {
                "q": "Sau khi thanh toán VietQR bao lâu thì view bắt đầu tăng?",
                "a": "Đơn hàng được đối soát tự động sau 5–15 giây và bắt đầu lên view trong vài phút.",
            },
            {
                "q": "Video mới bị kẹt 200 view có nên chạy kèm Tim không?",
                "a": "Nên giữ tỷ lệ Tim/View tối thiểu 5% (ví dụ 5.000 view kèm 250–300 tim) để chỉ số kênh trông tự nhiên và dễ cắn đề xuất.",
            },
            {
                "q": "Nếu link video bị đặt nhầm sang Riêng tư thì có mất tiền không?",
                "a": "Nếu hệ thống hủy đơn do link không truy cập được, giá trị đơn sẽ được hoàn về Voucher hoàn tiền để bạn đặt lại.",
            },
        ],
    },
    {
        "slug": "tang-follow-tiktok",
        "service_key": "mxh",
        "platform": "tiktok",
        "action": "follow",
        "sample_qty": 1000,
        "category": "mxh",
        "category_label": "TikTok",
        "badge": "Mở 1.000 Follow Shop & Live",
        "h1_title": "Tăng Follow TikTok Thật — Đạt 1.000 Follow Mở Shop & Live",
        "meta_title": "Tăng Follow TikTok Mở TikTok Shop & Live | DTHub",
        "meta_description": "Dịch vụ tăng follow kênh TikTok tự động 24/7 không mật khẩu, nhanh đạt mốc 1.000 follow mở TikTok Shop/Live hoặc 10.000 follow bật kiếm tiền.",
        "excerpt": "Rút ngắn thời gian đạt mốc 1.000 người theo dõi để mở giỏ hàng TikTok Shop, phát LIVE và gắn link Bio chuyên nghiệp chỉ bằng link kênh.",
        "cta_label": "Đặt Tăng Follow TikTok Ngay",
        "cta_url": "/?tab=mxh&platform=tiktok&action=follow",
        "secondary_cta_label": "Tính lượng Follow thiếu mở Shop 1K",
        "secondary_cta_url": "/kiem-tra-shadowban-tiktok",
        "pricing_unit_label": "Giá tham khảo / 1.000 Follow",
        "fallback_rows": [
            {
                "id": "tt_fl_std",
                "name": "Follow TikTok Phổ Thông — Mở Shop 1K",
                "unit_price": 45.0,
                "price_per_1k": 45000,
                "unit_price_text": "45.000đ / 1.000 follow",
                "sample_qty": 1000,
                "sample_total": 45000,
                "sample_total_formatted": "45.000đ",
                "min_qty": 100,
                "max_qty": 100000,
                "warranty": "Tỷ lệ tụt thấp",
                "badge": "Tiết Kiệm",
                "note": "Phù hợp kênh mới cần nhanh chóng đạt điều kiện 1.000 follow mở giỏ hàng.",
            },
            {
                "id": "tt_fl_bh",
                "name": "Follow TikTok Chất Lượng Cao — Có Bảo Hành",
                "unit_price": 75.0,
                "price_per_1k": 75000,
                "unit_price_text": "75.000đ / 1.000 follow",
                "sample_qty": 1000,
                "sample_total": 75000,
                "sample_total_formatted": "75.000đ",
                "min_qty": 100,
                "max_qty": 100000,
                "warranty": "Bảo hành 30 ngày",
                "badge": "Khuyên Dùng",
                "note": "Tăng đều tự nhiên, có chính sách bảo hành giúp giữ vững mốc 1K/10K follow.",
            },
        ],
        "steps": [
            {"step": 1, "title": "Kiểm tra cài đặt riêng tư kênh", "detail": "Vào Hồ sơ TikTok → Quyền riêng tư → Tắt Tài khoản riêng tư để mọi người theo dõi được."},
            {"step": 2, "title": "Lấy link hồ sơ @username", "detail": "Sao chép link dạng https://www.tiktok.com/@tenkenh của bạn."},
            {"step": 3, "title": "Chọn gói Follow phù hợp", "detail": "Ưu tiên gói có bảo hành nếu mục tiêu của bạn là mở TikTok Shop (1.000 Follow) hoặc bật kiếm tiền (10.000 Follow)."},
            {"step": 4, "title": "Thanh toán VietQR & theo dõi", "detail": "Quét mã VietQR, đơn tự động kích hoạt và cập nhật rõ số follow ban đầu/đã tăng."},
        ],
        "highlights": [
            "Đủ điều kiện mở TikTok Shop, Affiliate & Livestream từ mốc 1.000 Follow",
            "Không yêu cầu mật khẩu hay mã xác minh tài khoản TikTok",
            "Có sẵn các gói bảo hành bù tự động khi tụt",
            "Theo dõi tiến độ trực tuyến 24/7 theo mã đơn",
        ],
        "faqs": [
            {
                "q": "Tăng 1.000 follow TikTok có mở được TikTok Shop và Livestream không?",
                "a": "Có. Khi tài khoản đủ tuổi quy định và chạm mốc 1.000 follow công khai, bạn có thể đăng ký mở TikTok Shop / LIVE ngay trong Creator Center.",
            },
            {
                "q": "Nên chọn gói Follow nào để giữ ổn định lâu dài?",
                "a": "Bạn nên chọn các máy chủ ghi rõ Có Bảo Hành để được hỗ trợ bù nếu xảy ra hao hụt trong thời gian bảo hành.",
            },
            {
                "q": "Tôi chỉ nhập @username thay cho link đầy đủ được không?",
                "a": "Khuyến nghị dán link đầy đủ https://www.tiktok.com/@username để hệ thống đối chiếu chính xác 100%.",
            },
            {
                "q": "Tăng Follow có làm kênh bị bóp tương tác không?",
                "a": "Không, miễn là bạn duy trì đăng video đều đặn và tránh đặt chồng nhiều đơn cùng lúc từ nhiều nơi khác nhau.",
            },
        ],
    },
    {
        "slug": "locket-gold",
        "service_key": "locket",
        "platform": "locket",
        "action": "activate",
        "sample_qty": 1,
        "category": "gift_tips",
        "category_label": "Locket Gold iOS",
        "badge": "0 Mật Khẩu iCloud • Thanh Toán 1 Lần",
        "h1_title": "Nâng Cấp Locket Gold iOS Vĩnh Viễn — Không Cần iCloud",
        "meta_title": "Nâng Cấp Locket Gold iOS Vĩnh Viễn | DTHub",
        "meta_description": "Kích hoạt Locket Gold iOS vĩnh viễn chỉ cần Username/Link Locket, 0 mật khẩu iCloud, mở khóa huy hiệu Gold, quay video dài và đăng ảnh thư viện.",
        "excerpt": "Mở khóa trọn bộ đặc quyền Locket Gold trên iPhone/iPad: huy hiệu vàng sang trọng, quay video dài, tải ảnh từ Album và tắt hoàn toàn quảng cáo.",
        "cta_label": "Kích Hoạt Locket Gold Ngay",
        "cta_url": "/?tab=locket",
        "secondary_cta_label": "Tạo Ảnh Thẻ Khoe Locket Gold Story HD",
        "secondary_cta_url": "/tao-anh-the-locket-lien-quan",
        "pricing_unit_label": "Bảng giá nâng cấp trọn gói",
        "fallback_rows": [],
        "steps": [
            {"step": 1, "title": "Nhập Username hoặc link Locket", "detail": "Dán link locket.cam/username hoặc gõ username Locket của bạn (tuyệt đối không nhập mật khẩu)."},
            {"step": 2, "title": "Chọn gói Giữ Gold Vĩnh Viễn", "detail": "Khuyên dùng gói Kèm DNS bảo vệ trọn đời để dùng ổn định lâu dài trên iPhone."},
            {"step": 3, "title": "Thanh toán VietQR 1 lần duy nhất", "detail": "Quét mã QR ngân hàng; hệ thống xác nhận tức thì sau 5–15 giây."},
            {"step": 4, "title": "Cài cấu hình & nhận huy hiệu Gold", "detail": "Làm theo video/hướng dẫn 2 phút ngay trên trang đơn hàng để bật Gold vĩnh viễn."},
        ],
        "highlights": [
            "Tuyệt đối KHÔNG đăng nhập Apple ID / iCloud lạ vào máy",
            "Giữ nguyên 100% ảnh cũ và danh sách bạn bè trên Locket",
            "Thanh toán 1 lần duy nhất, không phát sinh cước hằng tháng",
            "Hỗ trợ cài lại miễn phí nếu đổi iPhone hoặc nâng cấp iOS",
        ],
        "faqs": [
            {
                "q": "Kích hoạt Locket Gold có cần thoát iCloud cá nhân của tôi không?",
                "a": "Không bao giờ. Bạn giữ nguyên iCloud chính chủ của mình, đảm bảo an toàn tuyệt đối cho thiết bị.",
            },
            {
                "q": "Sau khi lên Locket Gold có bị mất ảnh kỷ niệm hay bạn bè cũ không?",
                "a": "Hoàn toàn không. Mọi dữ liệu bạn bè và lịch sử ảnh/video trên tài khoản Locket được giữ nguyên 100%.",
            },
            {
                "q": "Gói Giữ Gold (Vĩnh Viễn) khác gì gói Cơ Bản?",
                "a": "Gói Giữ Gold đi kèm cấu hình DNS chống quét giúp duy trì trạng thái Locket Gold ổn định lâu dài và có bảo hành hỗ trợ cài lại.",
            },
            {
                "q": "Tôi có thể mua tặng Locket Gold cho bạn bè/người yêu không?",
                "a": "Có, bạn chỉ cần chọn chế độ Quà Tặng để tạo link thiệp cho người nhận tự kích hoạt.",
            },
        ],
    },
    {
        "slug": "tang-hot-lien-quan",
        "service_key": "hotlike",
        "platform": "lienquan",
        "action": "hotlike",
        "sample_qty": 2000,
        "category": "lienquan",
        "category_label": "Liên Quân Mobile",
        "badge": "Check Tên UID Trước Khi Đặt",
        "h1_title": "Tăng Độ Hot Liên Quân & Tim Khoảnh Khắc Theo UID 24/7",
        "meta_title": "Tăng Độ Hot Liên Quân Bằng UID Uy Tín | DTHub",
        "meta_description": "Dịch vụ tăng độ hot Liên Quân Mobile và thả tim khoảnh khắc tự động 24/7 chỉ cần UID, tích hợp check đúng tên nhân vật In-game trước khi thanh toán.",
        "excerpt": "Đẩy nhanh chỉ số Độ Hot trang cá nhân và tim bài Khoảnh Khắc Liên Quân chỉ bằng dãy số UID — kiểm tra đúng tên nhân vật thật trước khi đặt đơn.",
        "cta_label": "Đặt Tăng Độ Hot Liên Quân Ngay",
        "cta_url": "/?tab=hotlike",
        "secondary_cta_label": "Check UID & Độ Hot Liên Quân miễn phí",
        "secondary_cta_url": "/kiem-tra-do-hot-lien-quan",
        "pricing_unit_label": "Giá tham khảo theo 1.000 Like / Độ Hot",
        "fallback_rows": [],
        "steps": [
            {"step": 1, "title": "Sao chép UID trong Liên Quân", "detail": "Mở Hồ sơ → Cài đặt chung trong game và bấm Sao chép dãy số UID."},
            {"step": 2, "title": "Bấm Check UID xác nhận tên thật", "detail": "Hệ thống hiển thị ngay Tên nhân vật (IGN) và Avatar để tránh đặt nhầm nick."},
            {"step": 3, "title": "Chọn Hot Lửa hoặc Tim Khoảnh Khắc", "detail": "Chọn gói phù hợp và tự chọn số lượng từ tối thiểu 2.000 like trở lên."},
            {"step": 4, "title": "Quét VietQR tự động chạy 24/7", "detail": "Đơn tự động xử lý ngay sau khi chuyển khoản khớp lệnh trong 5–15 giây."},
        ],
        "highlights": [
            "Chỉ cần UID công khai — 0 mật khẩu Garena, 0 OTP",
            "Kiểm tra đúng tên nhân vật In-game ngay trước khi thanh toán",
            "Hỗ trợ cả Hot Lửa trang cá nhân (không tụt) & Tim Khoảnh Khắc",
            "Tặng kèm công cụ Xuất Ảnh Thẻ Story khoe Độ Hot miễn phí",
        ],
        "faqs": [
            {
                "q": "Tăng Độ Hot bằng UID có an toàn cho tài khoản Liên Quân không?",
                "a": "Hoàn toàn an toàn vì hệ thống chỉ tương tác thông qua UID hồ sơ công khai, không can thiệp ứng dụng game và không cần đăng nhập nick.",
            },
            {
                "q": "Sự khác nhau giữa Hot Lửa và Hot Like Khoảnh Khắc là gì?",
                "a": "Hot Lửa là lượt thích bền vững trên trang cá nhân không bị tụt; Hot Like Khoảnh Khắc tác động trực tiếp vào bài đăng Khoảnh khắc công khai.",
            },
            {
                "q": "Mỗi ngày tài khoản Liên Quân nhận được tối đa bao nhiêu Hot?",
                "a": "Hạn mức trong game được làm mới lúc 00:00 mỗi ngày; bạn nên theo dõi thanh tiến độ đơn và chia nhỏ nếu đặt số lượng cực lớn.",
            },
            {
                "q": "Nếu một gói Tăng Hot đang bảo trì thì sao?",
                "a": "Trạng thái bảo trì được cập nhật minh bạch ngay trên trang đặt đơn và /status; bạn có thể chuyển sang gói khả dụng hoặc nhận thông báo mở lại.",
            },
        ],
    },
    {
        "slug": "tang-like-facebook",
        "service_key": "mxh",
        "platform": "facebook",
        "action": "like",
        "sample_qty": 1000,
        "category": "mxh",
        "category_label": "Facebook",
        "badge": "Hỗ Trợ Link /share/p/ & Reels",
        "h1_title": "Tăng Like Bài Viết, Cảm Xúc & Reels Facebook Tự Động 24/7",
        "meta_title": "Tăng Like Bài Viết Facebook Tự Động 24/7 | DTHub",
        "meta_description": "Dịch vụ tăng like bài viết, cảm xúc Tim/Thương thương và tăng like Reels Facebook tự động 24/7, tự tách Post ID từ link /share/p/, không cần mật khẩu.",
        "excerpt": "Tạo hiệu ứng đám đông uy tín cho bài bán hàng, ảnh cá nhân, Fanpage và Facebook Reels với bộ tách Post ID tự động hỗ trợ cả link rút gọn mới nhất.",
        "cta_label": "Đặt Tăng Like Facebook Ngay",
        "cta_url": "/?tab=mxh&platform=facebook&action=like",
        "secondary_cta_label": "Lấy UID / Post ID Facebook 1 chạm",
        "secondary_cta_url": "/lay-uid-facebook-tiktok",
        "pricing_unit_label": "Giá tham khảo / 1.000 Like",
        "fallback_rows": [
            {
                "id": "fb_like_std",
                "name": "Like Bài Viết Facebook Tiết Kiệm",
                "unit_price": 12.0,
                "price_per_1k": 12000,
                "unit_price_text": "12.000đ / 1.000 like",
                "sample_qty": 1000,
                "sample_total": 12000,
                "sample_total_formatted": "12.000đ",
                "min_qty": 50,
                "max_qty": 100000,
                "warranty": "Nhanh ổn định",
                "badge": "Tiết Kiệm",
                "note": "Phù hợp bài viết trang cá nhân, ảnh đại diện, bài bán hàng.",
            },
            {
                "id": "fb_react_vip",
                "name": "Like & Cảm Xúc Facebook (Tim / Thương Thương)",
                "unit_price": 22.0,
                "price_per_1k": 22000,
                "unit_price_text": "22.000đ / 1.000 cảm xúc",
                "sample_qty": 1000,
                "sample_total": 22000,
                "sample_total_formatted": "22.000đ",
                "min_qty": 50,
                "max_qty": 50000,
                "warranty": "Tỷ lệ thật cao",
                "badge": "Khuyên Dùng",
                "note": "Hỗ trợ đa dạng cảm xúc giúp bài seeding tự nhiên hơn.",
            },
        ],
        "steps": [
            {"step": 1, "title": "Đặt bài viết ở chế độ Công khai", "detail": "Mở bài đăng Facebook → Chỉnh sửa đối tượng → chọn Công khai (biểu tượng quả địa cầu)."},
            {"step": 2, "title": "Kiểm tra nhanh qua Link Doctor", "detail": "Dán link vào Bác Sĩ Kiểm Tra Link Công Khai nếu không chắc bài có bị giới hạn Bạn bè hay không."},
            {"step": 3, "title": "Dán link bài viết hoặc /share/p/", "detail": "Hệ thống tự động giải mã link rút gọn sang Post ID chuẩn để không bị sai mục tiêu."},
            {"step": 4, "title": "Thanh toán VietQR tự động", "detail": "Quét QR ngân hàng và theo dõi tiến độ tăng Like trực tuyến 24/7."},
        ],
        "highlights": [
            "Tự động giải mã link facebook.com/share/p/, Reels & Watch",
            "Không cần token, không cần cookie hay mật khẩu Facebook",
            "Hỗ trợ tách lẻ 50–100 like hoặc chạy chiến dịch lớn",
            "Bảo vệ hoàn tiền bằng Voucher nếu bài bị lỗi không chạy",
        ],
        "faqs": [
            {
                "q": "Link bài viết dạng facebook.com/share/p/... có tăng like được không?",
                "a": "Có. Bộ giải mã của DTHub tự động trích xuất Post ID chuẩn từ các link chia sẻ rút gọn mới nhất của Facebook.",
            },
            {
                "q": "Tại sao đơn tăng like Facebook yêu cầu bài phải Công khai?",
                "a": "Nếu bài chỉ để chế độ Bạn bè hoặc trong Nhóm kín, hệ thống bên ngoài không thể nhìn thấy nút Like để tương tác.",
            },
            {
                "q": "Tôi có thể tăng like cho bài đang chạy quảng cáo Facebook Ads không?",
                "a": "Có, miễn là bạn dùng link bài viết gốc công khai trên Fanpage và Fanpage không bật giới hạn độ tuổi/quốc gia.",
            },
            {
                "q": "Có gói chọn riêng cảm xúc Tim hoặc Thương thương không?",
                "a": "Có. Tại tab MXH Facebook bạn có thể chọn máy chủ Like thường hoặc máy chủ Cảm xúc tùy chọn.",
            },
        ],
    },
)


def get_service_landing_configs(
    cfg: dict[str, Any] | None = None,
    base_url: str | None = None,
) -> dict[str, dict[str, Any]]:
    """
    Return normalized configuration map keyed by slug for the 5 SEO service landing pages:
      1. `tang-view-tiktok`
      2. `tang-follow-tiktok`
      3. `locket-gold`
      4. `tang-hot-lien-quan`
      5. `tang-like-facebook`
    Reads real prices from DB/config (with safe fallbacks) and strictly strips partner names.
    """
    resolved_cfg = _resolve_cfg(cfg)
    resolved_base = _resolve_public_base_url(base_url)
    svc_catalog_map = get_services_catalog_map(cfg=resolved_cfg, include_maintenance=True)

    configs: dict[str, dict[str, Any]] = {}
    for bp in _LANDING_STATIC_BLUEPRINTS:
        slug = bp["slug"]
        s_key = bp["service_key"]
        svc_status = svc_catalog_map.get(s_key, {})
        enabled = bool(svc_status.get("enabled", True))
        is_maintenance = bool(svc_status.get("is_maintenance", False)) or (not enabled)
        cta_url = bp["cta_url"]

        if slug in ("tang-view-tiktok", "tang-follow-tiktok", "tang-like-facebook"):
            pricing_rows, is_fallback = _build_mxh_landing_rows(
                resolved_cfg,
                target_platform=bp["platform"],
                target_action=bp["action"],
                sample_qty=int(bp["sample_qty"]),
                cta_url=cta_url,
                fallback_rows=bp["fallback_rows"],
            )
        elif slug == "locket-gold":
            pricing_rows, is_fallback = _build_locket_landing_rows(resolved_cfg, cta_url)
        else:
            pricing_rows, is_fallback = _build_hotlike_landing_rows(resolved_cfg, cta_url)

        sample_totals = [int(r.get("sample_total") or 0) for r in pricing_rows if int(r.get("sample_total") or 0) > 0]
        min_price = min(sample_totals) if sample_totals else 1000
        max_price = max(sample_totals) if sample_totals else min_price
        canonical_url = f"{resolved_base}/dich-vu/{slug}"
        min_fmt = format_currency_vnd(min_price)
        max_fmt = format_currency_vnd(max_price)
        price_range_label = (
            f"Từ {min_fmt}" if min_price == max_price else f"{min_fmt} – {max_fmt}"
        )

        availability = (
            "https://schema.org/OutOfStock"
            if is_maintenance
            else "https://schema.org/InStock"
        )
        offer = {
            "@type": "Offer",
            "price": str(min_price),
            "priceCurrency": "VND",
            "availability": availability,
            "url": canonical_url,
        }

        faqs_clean = [
            {
                "q": _sanitize_public_copy(f["q"]),
                "a": _sanitize_public_copy(f["a"]),
            }
            for f in bp["faqs"]
        ]

        entry = _sanitize_public_obj({
            "slug": slug,
            "url": f"/dich-vu/{slug}",
            "canonical_url": canonical_url,
            "service_key": s_key,
            "platform": bp["platform"],
            "action": bp["action"],
            "category": bp["category"],
            "category_label": bp["category_label"],
            "badge": bp["badge"],
            "h1_title": bp["h1_title"],
            "meta_title": bp["meta_title"],
            "meta_description": bp["meta_description"],
            "excerpt": bp["excerpt"],
            "subtitle": bp["excerpt"],
            "cta_label": bp["cta_label"],
            "cta_url": cta_url,
            "secondary_cta_label": bp["secondary_cta_label"],
            "secondary_cta_url": bp["secondary_cta_url"],
            "enabled": enabled,
            "is_maintenance": is_maintenance,
            "maintenance_reason": svc_status.get("maintenance_reason") or "",
            "pricing_unit_label": bp["pricing_unit_label"],
            "price_is_fallback": is_fallback,
            "min_price": min_price,
            "max_price": max_price,
            "min_price_formatted": min_fmt,
            "max_price_formatted": max_fmt,
            "price_range_label": price_range_label,
            "pricing_rows": pricing_rows,
            "steps": copy.deepcopy(bp["steps"]),
            "highlights": list(bp["highlights"]),
            "faqs": faqs_clean,
            "offer": offer,
            "price_range": {
                "low_price": min_price,
                "high_price": max_price,
                "currency": "VND",
            },
            "updated_at": _DEFAULT_UPDATED_AT,
        })
        configs[slug] = entry

    return configs


def get_service_landing_slugs() -> tuple[str, ...]:
    """Return ordered tuple of the 5 SEO service landing slugs."""
    return tuple(bp["slug"] for bp in _LANDING_STATIC_BLUEPRINTS)


def get_service_landing_list(
    cfg: dict[str, Any] | None = None,
    base_url: str | None = None,
) -> list[dict[str, Any]]:
    """Return ordered list of the 5 SEO service landing configs."""
    return list(get_service_landing_configs(cfg=cfg, base_url=base_url).values())


def get_service_landing_config(
    slug: str,
    cfg: dict[str, Any] | None = None,
    base_url: str | None = None,
) -> dict[str, Any] | None:
    """Return a single SEO service landing config by slug, or None if invalid/unknown."""
    clean = str(slug or "").strip().strip("/").lower()
    if not clean:
        return None
    if clean.startswith("dich-vu/"):
        clean = clean[len("dich-vu/"):]
    return get_service_landing_configs(cfg=cfg, base_url=base_url).get(clean)


def get_sitemap_service_landing_entries(
    base_url: str | None = None,
    lastmod: str = _DEFAULT_UPDATED_AT,
) -> list[dict[str, str]]:
    """Build normalized sitemap entries for the 5 `/dich-vu/<slug>` landing pages."""
    base = _resolve_public_base_url(base_url)
    return [
        {
            "loc": f"{base}/dich-vu/{slug}",
            "lastmod": lastmod,
            "changefreq": "weekly",
            "priority": "0.90",
        }
        for slug in get_service_landing_slugs()
    ]
