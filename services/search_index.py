"""Build-time static search index generator for DTHub Command Palette (Feature 88).

Compiles services (title, slug, live price), ~17 free tools, FAQs, and static pages
into a static client-side JS index (`static/js/search_index.js`) with zero runtime network fetch.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from services.catalog_registry import (
    get_free_tools_catalog,
    get_service_landing_configs,
    get_services_catalog,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_INDEX_JS_PATH = PROJECT_ROOT / "static" / "js" / "search_index.js"

_SERVICE_EXTRA_KEYWORDS: dict[str, str] = {
    "tang-view-tiktok": "buff tiktok buff view tiktok tang luot xem video tiktok mxh",
    "tang-follow-tiktok": "buff tiktok buff follow tiktok tang nguoi theo doi mo shop live 1k mxh",
    "locket-gold": "locket gold ios vinh vien nang cap locket vip",
    "tang-hot-lien-quan": "buff hot lien quan tang do hot lq tim khoanh khac uid",
    "tang-like-facebook": "buff facebook buff like fb cam xuc reels mxh",
    "chungsuc": "chung suc lien quan ruong ss sss su kien lq",
    "premium": "cho premium tai khoan youtube netflix spotify canva capcut",
    "mxh": "buff mxh mang xa hoi tiktok facebook instagram youtube",
}

_STATIC_PAGES: tuple[dict[str, str], ...] = (
    {
        "id": "page-home",
        "title": "Trang chủ DTHub",
        "desc": "Đặt đơn dịch vụ tự động 24/7, nạp tiền VietQR và chọn gói dịch vụ.",
        "url": "/",
        "badge": "Trang chính",
        "keywords": "trang chu dat don nap tien vietqr dthub",
    },
    {
        "id": "page-lookup",
        "title": "Tra cứu đơn hàng",
        "desc": "Kiểm tra trạng thái và tiến độ đơn hàng bằng mã đơn + SĐT.",
        "url": "/tra-cuu",
        "badge": "Tra cứu",
        "keywords": "tra cuu don hang kiem tra trang thai don",
    },
    {
        "id": "page-vip",
        "title": "Đặc Quyền VIP & Bảng Hạng",
        "desc": "Xem các mốc chiết khấu VIP tự động và đặc quyền thành viên DTHub.",
        "url": "/dac-quyen-vip",
        "badge": "VIP",
        "keywords": "goi vip dac quyen chiet khau hang thanh vien",
    },
    {
        "id": "page-blog",
        "title": "Kho Công Cụ Miễn Phí & Cẩm Nang",
        "desc": "Tổng hợp 17 công cụ creator TikTok, Liên Quân, QR, Bio và bài hướng dẫn.",
        "url": "/blog",
        "badge": "17 Công cụ",
        "keywords": "blog cam nang kho cong cu mien phi creator",
    },
    {
        "id": "page-reviews",
        "title": "Đánh giá khách hàng thật",
        "desc": "Xem nhận xét đã xác thực từ các đơn hàng hoàn tất tại DTHub.",
        "url": "/danh-gia",
        "badge": "Uy tín",
        "keywords": "danh gia review uy tin khach hang",
    },
    {
        "id": "page-status",
        "title": "Trạng thái hệ thống 24/7",
        "desc": "Theo dõi tình trạng hoạt động và bảo trì trực tiếp của từng dịch vụ.",
        "url": "/status",
        "badge": "Hệ thống",
        "keywords": "trang thai he thong status bao tri hoat dong",
    },
    {
        "id": "page-account",
        "title": "Tài khoản của tôi",
        "desc": "Quản lý đơn hàng thuộc tài khoản, SĐT liên kết và thông báo.",
        "url": "/tai-khoan",
        "badge": "Tài khoản",
        "keywords": "tai khoan ca nhan lich su don dang nhap",
    },
    {
        "id": "page-mod-aov",
        "title": "Kho & Gộp Mod Liên Quân",
        "desc": "Tải và gộp file mod skin Liên Quân trực tiếp trên trình duyệt.",
        "url": "/mod-aov",
        "badge": "Liên Quân",
        "keywords": "mod aov lien quan gop mod skin",
    },
    {
        "id": "page-privacy",
        "title": "Chính sách Quyền riêng tư",
        "desc": "Cam kết bảo vệ dữ liệu cá nhân theo Nghị định 13/2023/NĐ-CP.",
        "url": "/privacy",
        "badge": "Pháp lý",
        "keywords": "chinh sach quyen rieng tu bao mat du lieu",
    },
    {
        "id": "page-terms",
        "title": "Điều khoản Dịch vụ",
        "desc": "Quy định sử dụng hệ thống và chính sách xử lý đơn hàng tại DTHub.",
        "url": "/terms",
        "badge": "Pháp lý",
        "keywords": "dieu khoan dich vu quy dinh",
    },
    {
        "id": "page-refund",
        "title": "Chính sách Bảo hành & Hoàn tiền",
        "desc": "Quy trình bảo hành, hoàn tiền và cấp mã voucher tự động.",
        "url": "/refund-policy",
        "badge": "Pháp lý",
        "keywords": "bao hanh hoan tien voucher chinh sach",
    },
)


def normalize_vi(text: str | None) -> str:
    """Normalize Vietnamese text by folding đ->d and stripping NFD diacritics."""
    raw = str(text or "").lower().replace("đ", "d").replace("ð", "d")
    stripped = "".join(
        ch for ch in unicodedata.normalize("NFD", raw) if unicodedata.category(ch) != "Mn"
    )
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", stripped)).strip()


def build_static_search_index() -> list[dict[str, Any]]:
    """Collect Services, Tools, Pages, and FAQs into a flat static index list."""
    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    # 1. Dịch vụ (from 5 SEO service landings + extra core services)
    landings = get_service_landing_configs()
    if isinstance(landings, dict):
        for slug, cfg in landings.items():
            url = f"/dich-vu/{slug}"
            seen_urls.add(url)
            price = str(cfg.get("price_range_label") or cfg.get("min_price_formatted") or "").strip()
            items.append({
                "id": f"svc-{slug}",
                "group": "Dịch vụ",
                "title": str(cfg.get("h1_title") or slug).strip(),
                "desc": str(cfg.get("excerpt") or cfg.get("meta_description") or "").strip()[:120],
                "url": url,
                "price": price,
                "badge": str(cfg.get("category_label") or cfg.get("badge") or "Dịch vụ").strip()[:28],
                "keywords": f"{slug.replace('-', ' ')} {_SERVICE_EXTRA_KEYWORDS.get(slug, '')}".strip(),
            })

    for svc in get_services_catalog(include_maintenance=True):
        key = str(svc.get("key") or "").strip().lower()
        if key in ("hotlike", "locket", "top"):
            continue
        url = str(svc.get("landing_url") or svc.get("tab_url") or svc.get("url") or "").strip()
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        items.append({
            "id": f"svc-core-{key}",
            "group": "Dịch vụ",
            "title": str(svc.get("label") or key).strip(),
            "desc": str(svc.get("description") or "").strip()[:120],
            "url": url,
            "price": "Bảng giá live",
            "badge": "Dịch vụ",
            "keywords": f"{key} {_SERVICE_EXTRA_KEYWORDS.get(key, '')}".strip(),
        })

    # Order shortcut: the /tai-khoan-premium... entry above is an article, this one opens the order tab.
    items.append({
        "id": "svc-order-premium",
        "group": "Dịch vụ",
        "title": "Chợ Premium: đặt ngay",
        "desc": "Mở thẳng tab đặt YouTube, Netflix, Spotify, Canva, CapCut Premium",
        "url": "/?tab=premium",
        "price": "Bảng giá live",
        "badge": "Đặt ngay",
        "keywords": f"premium dat hang mua {_SERVICE_EXTRA_KEYWORDS.get('premium', '')}".strip(),
    })

    # 2. Công cụ (~17 free tools)
    for idx, tool in enumerate(get_free_tools_catalog(active_only=True)):
        url = str(tool.get("url") or tool.get("tab_href") or "/blog").strip()
        items.append({
            "id": f"tool-{tool.get('key') or idx}",
            "group": "Công cụ",
            "title": str(tool.get("title") or tool.get("short_label") or "Công cụ").strip(),
            "desc": str(tool.get("description") or "").strip()[:120],
            "url": url,
            "price": "Miễn phí",
            "badge": str(tool.get("badge") or tool.get("category_label") or "Miễn phí").strip()[:28],
            "keywords": f"{tool.get('slug', '').replace('-', ' ')} {tool.get('short_label', '')} cong cu tool".strip(),
        })

    # 3. Trang tĩnh
    for pg in _STATIC_PAGES:
        items.append({
            "id": pg["id"],
            "group": "Trang",
            "title": pg["title"],
            "desc": pg["desc"],
            "url": pg["url"],
            "price": "",
            "badge": pg["badge"],
            "keywords": pg["keywords"],
        })

    # 4. Câu hỏi thường gặp (FAQ từ các trang dịch vụ)
    if isinstance(landings, dict):
        faq_idx = 0
        for slug, cfg in landings.items():
            for faq in (cfg.get("faqs") or [])[:4]:
                q = str(faq.get("q") or faq.get("question") or "").strip()
                a = str(faq.get("a") or faq.get("answer") or "").strip()
                if not q:
                    continue
                faq_idx += 1
                items.append({
                    "id": f"faq-{slug}-{faq_idx}",
                    "group": "Trang",
                    "title": q[:100],
                    "desc": a[:120],
                    "url": f"/dich-vu/{slug}#faq",
                    "price": "",
                    "badge": "FAQ",
                    "keywords": f"hoi dap faq cau hoi {slug.replace('-', ' ')}",
                })

    return items


def write_static_search_index_js(output_path: Path = STATIC_INDEX_JS_PATH) -> int:
    """Emit static JS index bundle loaded with zero API requests."""
    items = build_static_search_index()
    payload = json.dumps(items, ensure_ascii=False, separators=(",", ":"))
    content = (
        "/* Auto-generated by scripts/build_search_index.py — zero runtime network fetch */\n"
        f"window.__DTH_SEARCH_INDEX = {payload};\n"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")
    return len(items)
