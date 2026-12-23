# -*- coding: utf-8 -*-
"""
SEO Service Landing Pages & Viral Creator Tools Blueprint (`seo_bp`):
  - GET  /dich-vu/<slug>               (5 clean service landing pages w/ real pricing & Product+FAQPage+Breadcrumb JSON-LD)
  - GET  /kiem-tra-shadowban-tiktok    (TikTok Shadowban & Monetization Readiness Checker)
  - POST /api/tools/shadowban-check    (Shadowban diagnosis + 1K TikTok Shop / 10K Monetization gap estimator)
  - GET  /tinh-thu-nhap-kenh           (TikTok & YouTube RPM + Booking Income & Engagement Calculator)
  - POST /api/tools/channel-income     (RPM + Booking + Engagement Rate JSON API)

Guardrails:
  - pg8000 safe: zero literal bind params in `.group_by()`, explicit rollback & session close.
  - Zero XSS: JSON-LD escaped via `_safe_json_ld`, strict URL & input validation.
  - Zero internal partner leakage: all text scrubbed via `_sanitize_public_copy` / `_sanitize_public_obj`.
"""

from __future__ import annotations

import math
import threading
import time
import urllib.parse
from typing import Any

from flask import Blueprint, abort, current_app, g, jsonify, make_response, render_template, request

from services.catalog_registry import (
    DEFAULT_PUBLIC_BASE_URL,
    _safe_json_ld,
    _sanitize_public_copy,
    _sanitize_public_obj,
    get_free_tools_catalog,
    get_service_landing_config,
    get_service_landing_list,
    get_services_catalog,
)
from services.tiktok_audit_service import (
    TikTokAuditError,
    TikTokAuditNotFoundError,
    TikTokAuditUpstreamError,
    audit_tiktok_channel,
    parse_tiktok_audit_input,
)
from utils import format_currency_vnd
from validation import (
    parse_strict_int_bounded,
    resolve_trusted_public_base_url,
    safe_int,
    safe_json_dict,
    safe_str,
)

seo_bp = Blueprint("seo_bp", __name__)

_NO_STORE_HEADER = "no-store, no-cache, must-revalidate, max-age=0"

_RATE_LIMIT_LOCK = threading.Lock()
_SHADOWBAN_RATE_BUCKETS: dict[str, list[float]] = {}
_INCOME_RATE_BUCKETS: dict[str, list[float]] = {}
_RATE_WINDOW_SEC = 60.0
_SHADOWBAN_MAX_REQ = 15
_INCOME_MAX_REQ = 30

# Realistic VN & Global RPM benchmarks (VND per 1,000 views) + Booking niche multipliers
NICHE_BENCHMARKS: dict[str, dict[str, Any]] = {
    "general": {
        "label": "Tổng hợp / Đời sống (Vlog)",
        "tiktok_rpm_vn": (4000, 7500, 12000),
        "youtube_rpm_vn": (12000, 20000, 32000),
        "booking_mult": 1.0,
    },
    "entertainment": {
        "label": "Giải trí / Trend / Biến hình",
        "tiktok_rpm_vn": (3500, 6500, 10000),
        "youtube_rpm_vn": (10000, 16000, 25000),
        "booking_mult": 1.0,
    },
    "gaming": {
        "label": "Gaming / Liên Quân / Esports",
        "tiktok_rpm_vn": (3500, 6000, 9500),
        "youtube_rpm_vn": (9000, 15000, 24000),
        "booking_mult": 1.05,
    },
    "food": {
        "label": "Ẩm thực / Review Đồ Ăn",
        "tiktok_rpm_vn": (4500, 8500, 14000),
        "youtube_rpm_vn": (14000, 23000, 36000),
        "booking_mult": 1.25,
    },
    "beauty": {
        "label": "Làm đẹp / Thời trang / Mỹ phẩm",
        "tiktok_rpm_vn": (5500, 10000, 16000),
        "youtube_rpm_vn": (16000, 26000, 42000),
        "booking_mult": 1.40,
    },
    "education": {
        "label": "Kiến thức / Giáo dục / Kỹ năng",
        "tiktok_rpm_vn": (6000, 11000, 18000),
        "youtube_rpm_vn": (18000, 30000, 48000),
        "booking_mult": 1.25,
    },
    "tech": {
        "label": "Công nghệ / Phần mềm / AI",
        "tiktok_rpm_vn": (7000, 13000, 22000),
        "youtube_rpm_vn": (22000, 36000, 58000),
        "booking_mult": 1.45,
    },
    "finance": {
        "label": "Tài chính / Kinh doanh / Bất động sản",
        "tiktok_rpm_vn": (9000, 16000, 28000),
        "youtube_rpm_vn": (30000, 48000, 75000),
        "booking_mult": 1.65,
    },
}


def reset_seo_tools_rate_limits() -> None:
    """Clear per-IP rate-limit buckets (useful for isolated unit tests)."""
    with _RATE_LIMIT_LOCK:
        _SHADOWBAN_RATE_BUCKETS.clear()
        _INCOME_RATE_BUCKETS.clear()


def _resolve_base_url() -> str:
    trusted = resolve_trusted_public_base_url()
    if trusted:
        return trusted.rstrip("/")
    try:
        root = str(request.url_root or "").strip().rstrip("/")
        if root.startswith(("http://", "https://")):
            return root
    except RuntimeError:
        pass
    return DEFAULT_PUBLIC_BASE_URL


def _resolve_client_ip() -> str:
    try:
        from routes.orders import get_client_ip
        ip_val = str(get_client_ip() or "").strip()
        if ip_val:
            return ip_val[:64]
    except Exception:
        pass
    xff = str(request.headers.get("X-Forwarded-For") or "").strip()
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first[:64]
    return str(request.remote_addr or "127.0.0.1").strip()[:64]


def _consume_bucket(buckets: dict[str, list[float]], client_ip: str, max_req: int) -> bool:
    now_mono = time.monotonic()
    with _RATE_LIMIT_LOCK:
        if len(buckets) > 2048:
            stale = [
                k for k, vals in buckets.items()
                if not vals or (now_mono - vals[-1]) >= _RATE_WINDOW_SEC
            ]
            for k in stale:
                buckets.pop(k, None)
        hits = [ts for ts in buckets.get(client_ip, []) if (now_mono - ts) < _RATE_WINDOW_SEC]
        if len(hits) >= max_req:
            buckets[client_ip] = hits
            return False
        hits.append(now_mono)
        buckets[client_ip] = hits
        return True


def _no_store_json(payload: dict[str, Any], status_code: int = 200):
    safe_payload = _sanitize_public_obj(payload)
    resp = make_response(jsonify(safe_payload), status_code)
    resp.headers["Cache-Control"] = _NO_STORE_HEADER
    return resp


def _build_faq_schema(faqs: list[dict[str, str]]) -> dict[str, Any] | None:
    entities = []
    for item in faqs or []:
        if not isinstance(item, dict):
            continue
        q = _sanitize_public_copy(item.get("q"), fallback="")
        a = _sanitize_public_copy(item.get("a"), fallback="")
        if q and a:
            entities.append({
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            })
    if not entities:
        return None
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": entities,
    }


def _build_tool_schemas(
    *,
    name: str,
    description: str,
    canonical_url: str,
    base_url: str,
    breadcrumb_label: str,
    faqs: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], list[str], str]:
    app_schema = {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": name,
        "url": canonical_url,
        "applicationCategory": "UtilitiesApplication",
        "operatingSystem": "Web, iOS, Android",
        "inLanguage": "vi-VN",
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "VND"},
        "description": description,
        "publisher": {"@type": "Organization", "name": "DTHub", "url": base_url},
    }
    breadcrumb_schema = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Trang chủ DTHub", "item": f"{base_url}/"},
            {"@type": "ListItem", "position": 2, "name": "Công cụ miễn phí", "item": f"{base_url}/blog"},
            {"@type": "ListItem", "position": 3, "name": breadcrumb_label, "item": canonical_url},
        ],
    }
    blocks: list[dict[str, Any]] = [app_schema, breadcrumb_schema]
    faq_schema = _build_faq_schema(faqs)
    if faq_schema:
        blocks.append(faq_schema)

    schema_blocks = [_safe_json_ld(b) for b in blocks]
    schema_json = _safe_json_ld({"@context": "https://schema.org", "@graph": blocks})
    return blocks, schema_blocks, schema_json


# ---------------------------------------------------------------------------
# 1. SERVICE LANDING PAGES: GET /dich-vu/<slug>
# ---------------------------------------------------------------------------

_QR_SLUG_TAB_REDIRECTS: dict[str, str] = {
    "chung-suc-lien-quan": "chungsuc",
    "chungsuc": "chungsuc",
    "cho-premium": "premium",
    "premium": "premium",
    "hotlike": "hotlike",
    "locket": "locket",
    "mxh": "mxh",
}


@seo_bp.route("/dat-hang/<string:slug>", methods=["GET"])
def order_by_slug_redirect_or_landing(slug: str):
    """QR catalog & direct order landing route (/dat-hang/<slug>?src=qr)."""
    from flask import redirect

    clean_slug = str(slug or "").strip().lower()
    if not clean_slug or len(clean_slug) > 100 or not clean_slug.replace("-", "").isalnum():
        abort(404)

    base_url = _resolve_base_url()
    if get_service_landing_config(clean_slug, base_url=base_url):
        return service_landing_page(clean_slug)

    if clean_slug in _QR_SLUG_TAB_REDIRECTS:
        tab = _QR_SLUG_TAB_REDIRECTS[clean_slug]
        src = str(request.args.get("src") or "").strip()
        qs = f"?tab={tab}" + (f"&src={src}" if src else "")
        return redirect(f"/{qs}", code=302)

    abort(404)


@seo_bp.route("/dich-vu/<string:slug>", methods=["GET"])
def service_landing_page(slug: str):
    """Render one of the 5 clean SEO service landing pages with real pricing & JSON-LD."""
    clean_slug = str(slug or "").strip().lower()
    if not clean_slug or len(clean_slug) > 100 or not clean_slug.replace("-", "").isalnum():
        abort(404)

    base_url = _resolve_base_url()
    landing = get_service_landing_config(clean_slug, base_url=base_url)
    if not landing:
        abort(404)

    g._seo_edge_cacheable = True
    canonical_url = landing["canonical_url"]

    product_schema: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": landing["h1_title"],
        "description": landing["meta_description"],
        "image": f"{base_url}/static/favicon.png",
        "url": canonical_url,
        "brand": {"@type": "Brand", "name": "DTHub"},
        "offers": landing["offer"],
    }
    breadcrumb_schema: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Trang chủ DTHub", "item": f"{base_url}/"},
            {
                "@type": "ListItem",
                "position": 2,
                "name": landing["category_label"],
                "item": f"{base_url}{landing['cta_url']}",
            },
            {"@type": "ListItem", "position": 3, "name": landing["h1_title"], "item": canonical_url},
        ],
    }

    blocks: list[dict[str, Any]] = [product_schema, breadcrumb_schema]
    faq_schema = _build_faq_schema(landing.get("faqs") or [])
    if faq_schema:
        blocks.append(faq_schema)

    # #133, #141, #142, #144 Growth enrichments (zero outbound HTTP, independently fail-safe)
    related_blog_posts: list[dict[str, Any]] = []
    bestseller_rank: int | None = None
    service_stock: dict[str, Any] | None = None
    service_reviews: dict[str, Any] = {"count": 0, "avg_rating": 0.0, "reviews": [], "aggregate_rating_schema": None}
    try:
        from services.marketing_blog import list_published_blog_posts
        related_blog_posts = list_published_blog_posts(service_slug=clean_slug, limit=4)
    except Exception:
        pass
    try:
        from services.marketing_growth import get_service_bestseller_rank
        bestseller_rank = get_service_bestseller_rank(clean_slug)
    except Exception:
        pass
    try:
        from services.marketing_growth import get_service_stock_status
        service_stock = get_service_stock_status(clean_slug)
    except Exception:
        pass
    try:
        from services.marketing_growth import get_approved_service_reviews
        service_reviews = get_approved_service_reviews(clean_slug, limit=10)
        if service_reviews.get("aggregate_rating_schema"):
            product_schema["aggregateRating"] = service_reviews["aggregate_rating_schema"]
    except Exception:
        pass

    schema_blocks = [_safe_json_ld(b) for b in blocks]
    schema_json = _safe_json_ld({"@context": "https://schema.org", "@graph": blocks})

    all_landings = get_service_landing_list(base_url=base_url)
    related_landings = [item for item in all_landings if item["slug"] != clean_slug]
    services_catalog = get_services_catalog(include_maintenance=True)
    free_tools = get_free_tools_catalog(active_only=True, studio_only=True)

    return render_template(
        "service_landing.html",
        landing=landing,
        service=landing,
        page=landing,
        all_landings=all_landings,
        related_landings=related_landings,
        related_blog_posts=related_blog_posts,
        bestseller_rank=bestseller_rank,
        service_stock=service_stock,
        service_reviews=service_reviews,
        services_catalog=services_catalog,
        free_tools=free_tools,
        json_ld_blocks=blocks,
        schema_blocks=schema_blocks,
        schema_json=schema_json,
        canonical_url=canonical_url,
        canonical_path=f"/dich-vu/{clean_slug}",
        site_base_url=base_url,
        page_title=landing["meta_title"],
        page_description=landing["meta_description"],
    )


# ---------------------------------------------------------------------------
# 2. VIRAL TOOL 1: TIKTOK SHADOWBAN & MONETIZATION CHECKER
# ---------------------------------------------------------------------------

_SHADOWBAN_FAQS: list[dict[str, str]] = [
    {
        "q": "Dấu hiệu nào cho thấy kênh TikTok đang bị bóp tương tác (Shadowban)?",
        "a": "Dấu hiệu phổ biến là nhiều video liên tiếp kẹt dưới 200–300 view dù kênh đã có lượng Follow nhất định, tỷ lệ Tim/View xuống dưới 3%, hoặc video đăng nhiều giờ vẫn giữ 0–50 view.",
    },
    {
        "q": "Cần bao nhiêu Follow để mở TikTok Shop và Bật Kiếm Tiền?",
        "a": "TikTok yêu cầu tối thiểu 1.000 Follow để mở LIVE & Giỏ Hàng TikTok Shop (Affiliate), và từ 10.000 Follow kèm 100.000 lượt xem trong 30 ngày để đủ điều kiện Bật Kiếm Tiền Creator Rewards.",
    },
    {
        "q": "Kiểm tra Shadowban TikTok trên DTHub có cần đăng nhập mật khẩu không?",
        "a": "Hoàn toàn không. Công cụ chỉ đọc chỉ số công khai từ @username hoặc link video bạn nhập, bảo mật tuyệt đối cho tài khoản TikTok của bạn.",
    },
]


@seo_bp.route("/kiem-tra-shadowban-tiktok", methods=["GET"])
def tool_shadowban_page():
    """Render TikTok Shadowban & Monetization Gap Checker."""
    g._seo_edge_cacheable = True
    base_url = _resolve_base_url()
    canonical_url = f"{base_url}/kiem-tra-shadowban-tiktok"
    page_title = "Kiểm Tra Shadowban TikTok & Tính Follow Mở Shop 1K / Kiếm Tiền 10K | DTHub"
    page_description = (
        "Kiểm tra miễn phí dấu hiệu bóp tương tác (Shadowban, kẹt 200 view) trên kênh TikTok và "
        "ước tính chính xác Follow, View còn thiếu để mở TikTok Shop (1.000 Follow) & Bật Kiếm Tiền (10.000 Follow)."
    )

    blocks, schema_blocks, schema_json = _build_tool_schemas(
        name="Kiểm Tra Shadowban TikTok & Mốc Mở Kiếm Tiền",
        description=page_description,
        canonical_url=canonical_url,
        base_url=base_url,
        breadcrumb_label="Kiểm tra Shadowban TikTok",
        faqs=_SHADOWBAN_FAQS,
    )

    return render_template(
        "tool_shadowban.html",
        page_title=page_title,
        page_description=page_description,
        canonical_url=canonical_url,
        canonical_path="/kiem-tra-shadowban-tiktok",
        site_base_url=base_url,
        faqs=_SHADOWBAN_FAQS,
        json_ld_blocks=blocks,
        schema_blocks=schema_blocks,
        schema_json=schema_json,
        free_tools=get_free_tools_catalog(active_only=True, studio_only=True),
    )


def _evaluate_shadowban_metrics(
    *,
    profile: dict[str, Any],
    metrics: dict[str, Any],
    videos: list[dict[str, Any]],
    health_score: int,
    recommended_boost: dict[str, Any],
    manual_mode: bool = False,
) -> dict[str, Any]:
    """Compute shadowban suppression risk, 1K/10K milestones & 1-tap recovery CTAs."""
    username = _sanitize_public_copy(profile.get("username"), fallback="")
    nickname = _sanitize_public_copy(profile.get("nickname"), fallback=username or "Kênh TikTok")
    follower_count = max(0, safe_int(profile.get("follower_count"), default=0, max_v=10_000_000_000))
    video_count = max(0, safe_int(profile.get("video_count"), default=len(videos), max_v=10_000_000_000))
    heart_count = max(0, safe_int(profile.get("heart_count"), default=0, max_v=10_000_000_000))
    private_account = bool(profile.get("private_account", False))
    profile_url = str(profile.get("profile_url") or (f"https://www.tiktok.com/@{username}" if username else "https://www.tiktok.com")).strip()

    avg_views = max(0, safe_int(metrics.get("avg_views"), default=0, max_v=10_000_000_000))
    avg_likes = max(0, safe_int(metrics.get("avg_likes"), default=0, max_v=10_000_000_000))
    total_views = max(0, safe_int(metrics.get("total_views"), default=0, max_v=10_000_000_000))
    like_rate_pct = float(metrics.get("like_rate_pct") or 0.0)
    engagement_rate_pct = float(metrics.get("engagement_rate_pct") or 0.0)
    posts_per_week = float(metrics.get("posts_per_week") or 0.0)
    view_consistency_pct = float(metrics.get("view_consistency_pct") or 0.0)

    analyzed_count = len(videos)
    low_view_videos = sum(1 for v in videos if safe_int(v.get("play_count"), default=0, max_v=10_000_000_000) < 250)
    zero_view_videos = sum(1 for v in videos if safe_int(v.get("play_count"), default=0, max_v=10_000_000_000) < 50)
    view_to_follower_pct = round((avg_views / float(follower_count)) * 100.0, 2) if follower_count > 0 else 0.0

    # --- Shadowban / Suppression Risk Scoring (0..100, higher = more suppressed) ---
    risk_score = 0
    signals: list[dict[str, str]] = []

    if private_account:
        risk_score += 45
        signals.append({
            "code": "private_account",
            "severity": "high",
            "status": "fail",
            "title": "Tài khoản đang bật Chế độ Riêng tư",
            "detail": "Video không thể phân phối lên tab Dành cho bạn (For You). Hãy tắt Tài khoản riêng tư ngay trong cài đặt.",
        })

    if analyzed_count > 0 and zero_view_videos >= max(2, math.ceil(analyzed_count * 0.4)):
        risk_score += 38
        signals.append({
            "code": "zero_view_freeze",
            "severity": "high",
            "status": "fail",
            "title": f"Phát hiện {zero_view_videos}/{analyzed_count} video bị đóng băng (< 50 view)",
            "detail": "Dấu hiệu rất mạnh của Shadowban hoặc nội dung bị lọc kiểm duyệt (re-up, watermark, từ khóa nhạy cảm).",
        })
    elif (analyzed_count > 0 and low_view_videos >= max(2, math.ceil(analyzed_count * 0.5))) or (
        avg_views > 0 and avg_views < 250
    ):
        risk_score += 30
        signals.append({
            "code": "200_view_jail",
            "severity": "high",
            "status": "warn",
            "title": f"Kẹt vòng kiểm duyệt 200–250 view (TB {avg_views:,} view/clip)",
            "detail": "Thuật toán dừng đẩy phân phối sau nhóm người xem thử đầu tiên do thiếu lực đẩy Tim/View giữ chân.",
        })
    elif avg_views == 0 and video_count == 0:
        risk_score += 20
        signals.append({
            "code": "empty_channel",
            "severity": "medium",
            "status": "warn",
            "title": "Kênh chưa có video công khai để đánh giá đề xuất",
            "detail": "Hãy đăng đều 3–5 clip đầu tiên kèm mồi tương tác nhẹ trong 15 phút đầu sau khi lên sóng.",
        })

    if follower_count >= 500 and avg_views > 0 and view_to_follower_pct < 8.0:
        risk_score += 25
        signals.append({
            "code": "low_follower_reach",
            "severity": "high",
            "status": "fail",
            "title": f"Tỷ lệ View / Follower thấp ({view_to_follower_pct}%)",
            "detail": f"Kênh có {follower_count:,} Follow nhưng mỗi clip chỉ đạt TB {avg_views:,} view — dấu hiệu bị bóp hiển thị ngay cả với tệp follower sẵn có.",
        })
    elif follower_count > 0 and avg_views > 0:
        signals.append({
            "code": "healthy_follower_reach",
            "severity": "low",
            "status": "pass",
            "title": f"Tỷ lệ phân phối View / Follower ổn ({view_to_follower_pct}%)",
            "detail": "Lượt xem trung bình tương xứng với quy mô người theo dõi hiện tại.",
        })

    if avg_views >= 50:
        if like_rate_pct < 3.0:
            risk_score += 20
            signals.append({
                "code": "low_like_ratio",
                "severity": "high",
                "status": "fail",
                "title": f"Tỷ lệ Tim / View dưới ngưỡng khỏe ({like_rate_pct}% < 3%)",
                "detail": "TikTok cần tỷ lệ Tim/View từ 5% trở lên để mở khóa vòng phân phối 1.000–10.000 view tiếp theo.",
            })
        elif like_rate_pct < 5.0:
            risk_score += 10
            signals.append({
                "code": "moderate_like_ratio",
                "severity": "medium",
                "status": "warn",
                "title": f"Tỷ lệ Tim / View mức trung bình ({like_rate_pct}% / mục tiêu 5%)",
                "detail": "Nên bổ sung thêm Tim ở 15–30 phút đầu sau khi đăng để vượt ngưỡng thuật toán.",
            })
        else:
            signals.append({
                "code": "healthy_like_ratio",
                "severity": "low",
                "status": "pass",
                "title": f"Tỷ lệ Tim / View đạt chuẩn khỏe ({like_rate_pct}%)",
                "detail": "Tín hiệu tương tác tích cực giúp thuật toán tiếp tục thử nghiệm mở rộng tệp.",
            })

    if not manual_mode and posts_per_week < 2.0 and video_count > 0:
        risk_score += 10
        signals.append({
            "code": "low_frequency",
            "severity": "medium",
            "status": "warn",
            "title": f"Tần suất đăng thấp ({posts_per_week} video/tuần)",
            "detail": "Kênh đăng thưa dễ bị nguội điểm uy tín. Nên duy trì đều 3–5 video/tuần ở khung giờ cố định.",
        })

    if analyzed_count >= 3 and view_consistency_pct < 40.0:
        risk_score += 8
        signals.append({
            "code": "view_volatility",
            "severity": "low",
            "status": "warn",
            "title": f"Biên độ view giữa các clip chênh lệch lớn ({view_consistency_pct}% ổn định)",
            "detail": "Thuật toán ưu tiên kênh giữ chủ đề xuyên suốt và hook 3 giây đầu ổn định.",
        })

    risk_score = max(0, min(100, int(risk_score)))
    if risk_score >= 50:
        risk_level = "high"
        risk_label = "Nguy cơ Shadowban / Bóp tương tác cao"
        is_suspected = True
        verdict_summary = (
            "Kênh đang xuất hiện nhiều tín hiệu bị giới hạn phân phối (kẹt mốc 200 view hoặc tỷ lệ tương tác thấp). "
            "Cần rà soát lại nội dung bản quyền/chữ mờ và tạo lực đẩy View + Tim đều ở các clip mới."
        )
    elif risk_score >= 25:
        risk_level = "medium"
        risk_label = "Cảnh báo bóp tương tác nhẹ"
        is_suspected = True
        verdict_summary = (
            "Kênh chưa bị khóa phân phối hoàn toàn nhưng đang mất đà đề xuất. "
            "Bổ sung View nền và kéo tỷ lệ Tim/View về >= 5% sẽ giúp mở khóa lại tệp For You."
        )
    else:
        risk_level = "low"
        risk_label = "An toàn — Không có dấu hiệu Shadowban"
        is_suspected = False
        verdict_summary = (
            "Kênh đang phân phối ổn định và chưa ghi nhận dấu hiệu bóp tương tác bất thường. "
            "Bạn có thể tập trung chạm mốc 1.000 Follow (TikTok Shop) và 10.000 Follow (Bật Kiếm Tiền)."
        )

    # --- Exact Milestones: TikTok Shop (1,000 Follow) & Monetization (10,000 Follow + 100k Views/30d) ---
    missing_1k = max(0, 1000 - follower_count)
    missing_10k = max(0, 10000 - follower_count)
    est_recent_views = total_views if total_views > 0 else (avg_views * min(max(video_count, 1), 12))
    missing_views_100k = max(0, 100000 - est_recent_views)

    rec_follow_1k = 0 if missing_1k == 0 else max(100, int(math.ceil(missing_1k / 50.0) * 50))
    rec_follow_10k = 0 if missing_10k == 0 else max(500, int(math.ceil(missing_10k / 100.0) * 100))

    # View boost recommendation to escape 200-view jail or reach 100k 30d momentum
    base_rec_views = safe_int(recommended_boost.get("recommended_views"), default=0, max_v=10_000_000_000)
    if base_rec_views <= 0:
        if avg_views < 500 or is_suspected:
            base_rec_views = 2000
        elif missing_views_100k > 0:
            base_rec_views = min(50000, max(1000, int(math.ceil(missing_views_100k / 1000.0) * 1000)))
        else:
            base_rec_views = 0

    base_rec_likes = safe_int(recommended_boost.get("recommended_likes"), default=0, max_v=10_000_000_000)
    if base_rec_likes <= 0 and avg_views > 0 and like_rate_pct < 5.0:
        gap_likes = max(0, int(math.ceil(max(avg_views, 1000) * 0.05)) - avg_likes)
        base_rec_likes = max(100, int(math.ceil(gap_likes / 50.0) * 50)) if gap_likes > 0 else 0

    target_link = str(recommended_boost.get("target_link") or profile_url).strip()
    quoted_profile = urllib.parse.quote(profile_url, safe="")
    quoted_target = urllib.parse.quote(target_link, safe="")

    shop_milestone = {
        "name": "Mở TikTok Shop & Livestream",
        "target_followers": 1000,
        "current_followers": follower_count,
        "missing_followers": missing_1k,
        "progress_pct": min(100.0, round((follower_count / 1000.0) * 100.0, 1)),
        "unlocked": follower_count >= 1000,
        "recommended_follow_pack": rec_follow_1k,
        "estimated_organic_views_needed": missing_1k * 65,
    }

    monetization_milestone = {
        "name": "Bật Kiếm Tiền (Creator Rewards)",
        "target_followers": 10000,
        "current_followers": follower_count,
        "missing_followers": missing_10k,
        "progress_pct": min(100.0, round((follower_count / 10000.0) * 100.0, 1)),
        "unlocked_followers": follower_count >= 10000,
        "target_views_30d": 100000,
        "estimated_recent_views": est_recent_views,
        "missing_views_30d": missing_views_100k,
        "views_progress_pct": min(100.0, round((est_recent_views / 100000.0) * 100.0, 1)),
        "unlocked": (follower_count >= 10000) and (est_recent_views >= 100000),
        "recommended_follow_pack": rec_follow_10k,
    }

    recommendations = [
        "Gỡ hoặc ẩn các video chứa logo nền tảng khác / dính watermark trước khi đăng mới.",
        "Giữ 3 giây đầu (hook) rõ chủ đề trong 5–7 video liên tiếp để thuật toán định vị lại tệp người xem.",
        (
            f"Cần thêm {missing_1k:,} Follow để mở TikTok Shop & LIVE ngay."
            if missing_1k > 0
            else "Đã đủ điều kiện 1.000 Follow mở TikTok Shop & Livestream!"
        ),
        (
            f"Cần thêm {missing_10k:,} Follow và {missing_views_100k:,} View để chạm mốc Bật Kiếm Tiền 10K."
            if (missing_10k > 0 or missing_views_100k > 0)
            else "Đã vượt mốc 10.000 Follow & 100.000 View bật kiếm tiền!"
        ),
    ]

    ctas = {
        "follow": {
            "label": (
                f"Đẩy {rec_follow_1k:,} Follow Mở TikTok Shop"
                if missing_1k > 0
                else (f"Đẩy Follow Hướng Tới Mốc 10K" if missing_10k > 0 else "Tăng Follow TikTok Duy Trì Đà")
            ),
            "url": f"/?tab=mxh&platform=tiktok&action=follow&link={quoted_profile}",
            "landing_url": "/dich-vu/tang-follow-tiktok",
        },
        "view": {
            "label": f"Đẩy {max(1000, base_rec_views):,} View Thoát Bóp Tương Tác",
            "url": f"/?tab=mxh&platform=tiktok&action=view&link={quoted_target}",
            "landing_url": "/dich-vu/tang-view-tiktok",
        },
        "like": {
            "label": "Bơm Tim Cân Tỷ Lệ Khỏe >= 5%",
            "url": f"/?tab=mxh&platform=tiktok&action=like&link={quoted_target}",
        },
    }

    return {
        "profile": {
            "username": username,
            "nickname": nickname,
            "avatar_url": str(profile.get("avatar_url") or ""),
            "follower_count": follower_count,
            "heart_count": heart_count,
            "video_count": video_count,
            "private_account": private_account,
            "profile_url": profile_url,
        },
        "manual_mode": manual_mode,
        "health_score": health_score,
        "shadowban_risk_score": risk_score,
        "risk_level": risk_level,
        "risk_label": risk_label,
        "is_shadowban_suspected": is_suspected,
        "verdict_summary": verdict_summary,
        "metrics": {
            "avg_views": avg_views,
            "avg_likes": avg_likes,
            "total_views": est_recent_views,
            "like_rate_pct": round(like_rate_pct, 2),
            "engagement_rate_pct": round(engagement_rate_pct, 2),
            "view_to_follower_pct": view_to_follower_pct,
            "posts_per_week": round(posts_per_week, 2),
            "view_consistency_pct": round(view_consistency_pct, 1),
            "low_view_videos_count": low_view_videos,
            "zero_view_videos_count": zero_view_videos,
            "analyzed_videos_count": analyzed_count,
        },
        "signals": signals,
        "tiktok_shop_milestone": shop_milestone,
        "monetization_milestone": monetization_milestone,
        "milestones": {
            "tiktok_shop_1k": shop_milestone,
            "monetization_10k": monetization_milestone,
        },
        "recommended_boost": {
            "missing_followers_for_1k": missing_1k,
            "missing_followers_for_10k": missing_10k,
            "missing_views_for_100k": missing_views_100k,
            "recommended_follow_1k": rec_follow_1k,
            "recommended_follow_10k": rec_follow_10k,
            "recommended_views": base_rec_views,
            "recommended_likes": base_rec_likes,
        },
        "recommendations": recommendations,
        "ctas": ctas,
    }


@seo_bp.route("/api/tools/shadowban-check", methods=["POST"])
def api_shadowban_check():
    """Evaluate TikTok shadowban/suppression risk + estimate Follow/View needed for 1K Shop & 10K Monetization."""
    client_ip = _resolve_client_ip()
    if not _consume_bucket(_SHADOWBAN_RATE_BUCKETS, client_ip, _SHADOWBAN_MAX_REQ):
        return _no_store_json(
            {
                "ok": False,
                "success": False,
                "code": "RATE_LIMITED",
                "error": "Bạn kiểm tra quá nhanh. Vui lòng chờ 1 phút rồi thử lại.",
                "msg": "Bạn kiểm tra quá nhanh. Vui lòng chờ 1 phút rồi thử lại.",
            },
            429,
        )

    data = safe_json_dict(request)
    raw_input = safe_str(
        data.get("username") or data.get("url") or data.get("channel") or data.get("input"),
        max_len=320,
    )
    has_manual_metrics = any(
        data.get(k) not in (None, "")
        for k in ("followers", "follower_count", "avg_views", "avg_likes")
    )
    force_manual = bool(data.get("manual_mode"))

    if raw_input and not force_manual:
        try:
            parse_tiktok_audit_input(raw_input)
        except ValueError as exc:
            msg = _sanitize_public_copy(str(exc), fallback="Tên kênh hoặc link TikTok không hợp lệ.")
            return _no_store_json(
                {"ok": False, "success": False, "code": "BAD_INPUT", "error": msg, "msg": msg},
                400,
            )

        try:
            audit_res = audit_tiktok_channel(raw_input)
            report = _evaluate_shadowban_metrics(
                profile=audit_res.get("profile") or {},
                metrics=audit_res.get("metrics") or {},
                videos=audit_res.get("videos") or [],
                health_score=safe_int(audit_res.get("health_score"), default=50),
                recommended_boost=audit_res.get("recommended_boost") or {},
                manual_mode=False,
            )
            return _no_store_json({"ok": True, "success": True, **report}, 200)
        except ValueError as exc:
            msg = _sanitize_public_copy(str(exc), fallback="Tên kênh TikTok không hợp lệ.")
            return _no_store_json(
                {"ok": False, "success": False, "code": "BAD_INPUT", "error": msg, "msg": msg},
                400,
            )
        except TikTokAuditNotFoundError as exc:
            msg = _sanitize_public_copy(exc.message, fallback="Không tìm thấy kênh TikTok công khai này.")
            return _no_store_json(
                {"ok": False, "success": False, "code": "NOT_FOUND", "error": msg, "msg": msg},
                404,
            )
        except (TikTokAuditUpstreamError, TikTokAuditError) as exc:
            if not has_manual_metrics:
                err_code = "UPSTREAM_TIMEOUT" if exc.status_code == 503 else "UPSTREAM_UNAVAILABLE"
                msg = _sanitize_public_copy(
                    exc.message,
                    fallback="Không thể đọc dữ liệu TikTok trực tuyến lúc này. Bạn có thể nhập thủ công Follow & View trung bình để kiểm tra ngay!",
                )
                return _no_store_json(
                    {"ok": False, "success": False, "code": err_code, "error": msg, "msg": msg},
                    exc.status_code,
                )
        except Exception as exc:
            current_app.logger.warning("shadowban_check unexpected error: %s", type(exc).__name__)
            if not has_manual_metrics:
                msg = "Không thể phân tích kênh TikTok lúc này. Vui lòng thử lại hoặc nhập số liệu thủ công."
                return _no_store_json(
                    {"ok": False, "success": False, "code": "UPSTREAM_UNAVAILABLE", "error": msg, "msg": msg},
                    502,
                )

    if not has_manual_metrics:
        msg = "Vui lòng nhập @username / link kênh TikTok hoặc điền số Follow & View trung bình."
        return _no_store_json(
            {"ok": False, "success": False, "code": "BAD_INPUT", "error": msg, "msg": msg},
            400,
        )

    raw_f = data.get("followers") if data.get("followers") is not None else data.get("follower_count", 0)
    ok_f, follower_cnt, err_f = parse_strict_int_bounded(raw_f or 0, min_v=0, max_v=10_000_000_000, label="Số Follow")
    if not ok_f:
        return _no_store_json({"ok": False, "success": False, "code": "BAD_INPUT", "error": err_f, "msg": err_f}, 400)

    ok_v, avg_views, err_v = parse_strict_int_bounded(
        data.get("avg_views") or 0, min_v=0, max_v=10_000_000_000, label="View trung bình"
    )
    if not ok_v:
        return _no_store_json({"ok": False, "success": False, "code": "BAD_INPUT", "error": err_v, "msg": err_v}, 400)

    ok_l, avg_likes, err_l = parse_strict_int_bounded(
        data.get("avg_likes") or 0, min_v=0, max_v=10_000_000_000, label="Tim trung bình"
    )
    if not ok_l:
        return _no_store_json({"ok": False, "success": False, "code": "BAD_INPUT", "error": err_l, "msg": err_l}, 400)

    ok_c, avg_comments, err_c = parse_strict_int_bounded(
        data.get("avg_comments") or 0, min_v=0, max_v=10_000_000_000, label="Bình luận trung bình"
    )
    if not ok_c:
        return _no_store_json({"ok": False, "success": False, "code": "BAD_INPUT", "error": err_c, "msg": err_c}, 400)

    ok_s, avg_shares, err_s = parse_strict_int_bounded(
        data.get("avg_shares") or 0, min_v=0, max_v=10_000_000_000, label="Chia sẻ trung bình"
    )
    if not ok_s:
        return _no_store_json({"ok": False, "success": False, "code": "BAD_INPUT", "error": err_s, "msg": err_s}, 400)

    clean_u = ""
    if raw_input:
        try:
            clean_u = parse_tiktok_audit_input(raw_input).get("username") or ""
        except ValueError:
            clean_u = ""

    like_rate = round((avg_likes / float(avg_views)) * 100.0, 2) if avg_views > 0 else 0.0
    eng_rate = (
        round(((avg_likes + avg_comments + avg_shares) / float(avg_views)) * 100.0, 2)
        if avg_views > 0
        else 0.0
    )
    manual_health = max(
        10,
        min(
            100,
            int(round(min(50.0, like_rate * 8.0) + min(30.0, (avg_views / 2000.0) * 30.0) + min(20.0, (follower_cnt / 1000.0) * 20.0))),
        ),
    )
    report = _evaluate_shadowban_metrics(
        profile={
            "username": clean_u,
            "nickname": f"@{clean_u}" if clean_u else "Ước tính thủ công",
            "follower_count": follower_cnt,
            "video_count": 10,
            "profile_url": f"https://www.tiktok.com/@{clean_u}" if clean_u else "https://www.tiktok.com",
        },
        metrics={
            "avg_views": avg_views,
            "avg_likes": avg_likes,
            "total_views": avg_views * 10,
            "like_rate_pct": like_rate,
            "engagement_rate_pct": eng_rate,
            "posts_per_week": 3.0,
            "view_consistency_pct": 65.0,
        },
        videos=[],
        health_score=manual_health,
        recommended_boost={},
        manual_mode=True,
    )
    return _no_store_json({"ok": True, "success": True, **report}, 200)


# ---------------------------------------------------------------------------
# 3. VIRAL TOOL 2: TIKTOK & YOUTUBE INCOME CALCULATOR (RPM & BOOKING)
# ---------------------------------------------------------------------------

_INCOME_FAQS: list[dict[str, str]] = [
    {
        "q": "RPM TikTok và YouTube tại Việt Nam trung bình bao nhiêu tiền cho 1.000 view?",
        "a": "Tại Việt Nam, RPM YouTube video dài thường dao động 12.000đ – 45.000đ/1.000 view tùy chủ đề (tài chính/công nghệ cao hơn giải trí). Trên TikTok Creator Rewards, RPM ước tính khoảng 4.000đ – 16.000đ/1.000 view hợp lệ khi kênh đạt từ 10.000 Follow.",
    },
    {
        "q": "Thu nhập từ Booking nhãn hàng được tính dựa trên yếu tố nào?",
        "a": "Nhãn hàng đánh giá đồng thời số Follow, lượt xem trung bình mỗi video, tỷ lệ tương tác (Engagement Rate %) và độ phù hợp của ngách nội dung (Mỹ phẩm, Công nghệ, Ẩm thực, Tài chính thường có mức booking cao).",
    },
    {
        "q": "Tại sao Engagement Rate lại ảnh hưởng lớn đến thu nhập kênh?",
        "a": "Kênh có Engagement Rate từ 5% trở lên thường được nhãn hàng trả giá booking cao hơn 15%–35% và dễ được thuật toán giữ nhịp đề xuất tự nhiên hơn.",
    },
]


@seo_bp.route("/tinh-thu-nhap-kenh", methods=["GET"])
def tool_income_calc_page():
    """Render TikTok & YouTube Channel Income Calculator (RPM + Booking + Engagement)."""
    g._seo_edge_cacheable = True
    base_url = _resolve_base_url()
    canonical_url = f"{base_url}/tinh-thu-nhap-kenh"
    page_title = "Tính Thu Nhập Kênh TikTok & YouTube (RPM, Booking & Engagement) | DTHub"
    page_description = (
        "Công cụ ước tính thu nhập kênh TikTok và YouTube miễn phí: tính doanh thu quảng cáo RPM, "
        "báo giá Booking nhãn hàng và tỷ lệ tương tác Engagement Rate chuẩn thị trường Việt Nam."
    )

    blocks, schema_blocks, schema_json = _build_tool_schemas(
        name="Tính Thu Nhập Kênh TikTok & YouTube (RPM & Booking)",
        description=page_description,
        canonical_url=canonical_url,
        base_url=base_url,
        breadcrumb_label="Tính thu nhập kênh",
        faqs=_INCOME_FAQS,
    )

    niches = [
        {"key": k, "label": v["label"]}
        for k, v in NICHE_BENCHMARKS.items()
    ]

    return render_template(
        "tool_income_calc.html",
        page_title=page_title,
        page_description=page_description,
        canonical_url=canonical_url,
        canonical_path="/tinh-thu-nhap-kenh",
        site_base_url=base_url,
        niches=niches,
        faqs=_INCOME_FAQS,
        json_ld_blocks=blocks,
        schema_blocks=schema_blocks,
        schema_json=schema_json,
        free_tools=get_free_tools_catalog(active_only=True, studio_only=True),
    )


def _round_vnd_nice(amount: float, step: int = 50000) -> int:
    if amount <= 0:
        return 0
    if amount < 50000:
        return int(round(amount / 5000.0) * 5000)
    return int(round(amount / float(step)) * step)


def calculate_channel_income_estimate(payload: dict[str, Any]) -> dict[str, Any]:
    """Pure calculation engine for TikTok / YouTube RPM, Booking & Engagement Rate."""
    platform = str(payload.get("platform") or "tiktok").strip().lower()
    if platform not in ("tiktok", "youtube"):
        raise ValueError("Nền tảng chỉ hỗ trợ 'tiktok' hoặc 'youtube'.")

    niche_key = str(payload.get("niche") or "general").strip().lower()
    if niche_key not in NICHE_BENCHMARKS:
        niche_key = "general"
    niche_meta = NICHE_BENCHMARKS[niche_key]

    region = str(payload.get("region") or "vn").strip().lower()
    if region not in ("vn", "global"):
        region = "vn"
    region_mult = 4.2 if region == "global" else 1.0

    raw_f = payload.get("followers") if payload.get("followers") is not None else payload.get("subscribers", 0)
    ok_f, followers, err_f = parse_strict_int_bounded(raw_f or 0, min_v=0, max_v=500_000_000, label="Số Follow / Sub")
    if not ok_f:
        raise ValueError(err_f)

    ok_vpm, videos_per_month, err_vpm = parse_strict_int_bounded(
        payload.get("videos_per_month") if payload.get("videos_per_month") not in (None, "") else 12,
        min_v=1,
        max_v=300,
        label="Số video / tháng",
    )
    if not ok_vpm:
        raise ValueError(err_vpm)

    ok_av, avg_views, err_av = parse_strict_int_bounded(
        payload.get("avg_views") or 0, min_v=0, max_v=500_000_000, label="View trung bình mỗi video"
    )
    if not ok_av:
        raise ValueError(err_av)

    raw_monthly_views = payload.get("monthly_views")
    has_monthly_views = raw_monthly_views not in (None, "")
    ok_mv, monthly_views, err_mv = parse_strict_int_bounded(
        raw_monthly_views if has_monthly_views else 0,
        min_v=0, max_v=5_000_000_000, label="Tổng view / tháng"
    )
    if not ok_mv:
        raise ValueError(err_mv)

    # Only an omitted monthly count triggers automatic multiplication.
    # Explicit zero means zero revenue-eligible views for the month.
    if not has_monthly_views and avg_views > 0:
        monthly_views = avg_views * videos_per_month
        if monthly_views > 5_000_000_000:
            raise ValueError("Tổng view / tháng không được vượt quá 5.000.000.000.")
    elif avg_views <= 0 and monthly_views > 0:
        avg_views = max(1, monthly_views // videos_per_month)

    if followers <= 0 and monthly_views <= 0 and avg_views <= 0:
        raise ValueError("Vui lòng nhập ít nhất Số Follow/Sub hoặc Lượt xem (View) để tính thu nhập kênh.")

    ok_al, avg_likes, err_al = parse_strict_int_bounded(
        payload.get("avg_likes") or 0, min_v=0, max_v=100_000_000, label="Lượt thích / Tim trung bình"
    )
    if not ok_al:
        raise ValueError(err_al)

    ok_ac, avg_comments, err_ac = parse_strict_int_bounded(
        payload.get("avg_comments") or 0, min_v=0, max_v=10_000_000, label="Bình luận trung bình"
    )
    if not ok_ac:
        raise ValueError(err_ac)

    ok_as, avg_shares, err_as = parse_strict_int_bounded(
        payload.get("avg_shares") or 0, min_v=0, max_v=10_000_000, label="Chia sẻ trung bình"
    )
    if not ok_as:
        raise ValueError(err_as)

    # Engagement Rate calculation
    interactions = avg_likes + avg_comments + avg_shares
    if avg_views > 0 and interactions > 0:
        engagement_rate_pct = round((interactions / float(avg_views)) * 100.0, 2)
        like_rate_pct = round((avg_likes / float(avg_views)) * 100.0, 2)
    elif followers > 0 and interactions > 0:
        engagement_rate_pct = round((interactions / float(followers)) * 100.0, 2)
        like_rate_pct = 0.0
    else:
        engagement_rate_pct = 0.0
        like_rate_pct = 0.0

    if interactions == 0:
        eng_tier = "neutral"
        eng_label = "Chưa nhập Tim/Comment (mặc định chuẩn 1.0x)"
        eng_mult = 1.0
    elif engagement_rate_pct >= 8.0:
        eng_tier = "excellent"
        eng_label = "Xuất sắc (Viral rất cao)"
        eng_mult = 1.35
    elif engagement_rate_pct >= 5.0:
        eng_tier = "good"
        eng_label = "Khỏe & Ổn định"
        eng_mult = 1.15
    elif engagement_rate_pct >= 2.5:
        eng_tier = "average"
        eng_label = "Trung bình"
        eng_mult = 1.0
    else:
        eng_tier = "low"
        eng_label = "Thấp (Cần cải thiện tương tác)"
        eng_mult = 0.75

    # RPM Estimation
    rpm_tuple = niche_meta["youtube_rpm_vn"] if platform == "youtube" else niche_meta["tiktok_rpm_vn"]
    rpm_min_vnd = int(round(rpm_tuple[0] * region_mult))
    rpm_avg_vnd = int(round(rpm_tuple[1] * region_mult))
    rpm_max_vnd = int(round(rpm_tuple[2] * region_mult))

    rpm_monthly_min = int(round((monthly_views / 1000.0) * rpm_min_vnd))
    rpm_monthly_avg = int(round((monthly_views / 1000.0) * rpm_avg_vnd))
    rpm_monthly_max = int(round((monthly_views / 1000.0) * rpm_max_vnd))

    if platform == "tiktok":
        ad_eligible = followers >= 10000
        rpm_note = (
            "Đủ điều kiện Follow (>= 10.000) cho chương trình Creator Rewards."
            if ad_eligible
            else f"Kênh cần thêm {10000 - followers:,} Follow để mở Creator Rewards (đây là mức thu nhập tiềm năng khi đạt 10K Follow)."
        )
    else:
        ad_eligible = followers >= 1000
        rpm_note = (
            "Đủ mốc 1.000 Subscriber (cần kèm >= 4.000 giờ xem hoặc 10M Shorts view để bật YPP)."
            if ad_eligible
            else f"Kênh cần thêm {1000 - followers:,} Subscriber để chạm mốc bật kiếm tiền YouTube Partner."
        )

    # Booking / Sponsorship Estimation
    niche_mult = float(niche_meta["booking_mult"])
    booking_eligible = followers >= 1000 or avg_views >= 2500
    if not booking_eligible:
        per_post_min = 0
        per_post_max = 0
        deals_per_month = 0
        booking_monthly_min = 0
        booking_monthly_max = 0
        booking_note = "Chưa đạt ngưỡng phổ biến nhận Booking (nên cán mốc tối thiểu 1.000 Follow hoặc TB 2.500 View/clip)."
    else:
        plat_factor = 1.75 if platform == "youtube" else 1.0
        # Diminishing log/linear blend reflects real creator rate cards in VN
        follow_component = (followers ** 0.82) * 180.0
        view_component = (avg_views ** 0.85) * 260.0
        base_post_val = (follow_component + view_component) * plat_factor * niche_mult * eng_mult
        if region == "global":
            base_post_val *= 2.8

        per_post_min = max(150_000, _round_vnd_nice(base_post_val * 0.72))
        per_post_max = max(per_post_min + 100_000, _round_vnd_nice(base_post_val * 1.28))

        if followers >= 100_000:
            deals_per_month = 4
        elif followers >= 20_000:
            deals_per_month = 3
        elif followers >= 5_000:
            deals_per_month = 2
        else:
            deals_per_month = 1

        booking_monthly_min = per_post_min * deals_per_month
        booking_monthly_max = per_post_max * deals_per_month
        booking_note = (
            f"Ước tính {deals_per_month} job Booking/tháng dựa trên quy mô kênh, ngách {niche_meta['label']} "
            f"và hệ số tương tác {eng_mult:.2f}x."
        )

    total_monthly_min = rpm_monthly_min + booking_monthly_min
    total_monthly_max = rpm_monthly_max + booking_monthly_max
    total_monthly_avg = int(round((total_monthly_min + total_monthly_max) / 2.0))
    yearly_avg = total_monthly_avg * 12

    usd_rate = 25500
    total_min_usd = round(total_monthly_min / float(usd_rate), 1)
    total_max_usd = round(total_monthly_max / float(usd_rate), 1)

    return {
        "input": {
            "platform": platform,
            "platform_label": "YouTube" if platform == "youtube" else "TikTok",
            "niche": niche_key,
            "niche_label": niche_meta["label"],
            "region": region,
            "followers": followers,
            "avg_views": avg_views,
            "videos_per_month": videos_per_month,
            "monthly_views": monthly_views,
            "avg_likes": avg_likes,
            "avg_comments": avg_comments,
            "avg_shares": avg_shares,
        },
        "engagement": {
            "engagement_rate_pct": engagement_rate_pct,
            "like_rate_pct": like_rate_pct,
            "tier": eng_tier,
            "label": eng_label,
            "multiplier": eng_mult,
        },
        "rpm": {
            "rpm_min_vnd": rpm_min_vnd,
            "rpm_avg_vnd": rpm_avg_vnd,
            "rpm_max_vnd": rpm_max_vnd,
            "rpm_range_formatted": f"{format_currency_vnd(rpm_min_vnd)} – {format_currency_vnd(rpm_max_vnd)} / 1K view",
            "monthly_min_vnd": rpm_monthly_min,
            "monthly_avg_vnd": rpm_monthly_avg,
            "monthly_max_vnd": rpm_monthly_max,
            "monthly_min_formatted": format_currency_vnd(rpm_monthly_min),
            "monthly_avg_formatted": format_currency_vnd(rpm_monthly_avg),
            "monthly_max_formatted": format_currency_vnd(rpm_monthly_max),
            "eligible_for_ad_revenue": ad_eligible,
            "note": rpm_note,
        },
        "booking": {
            "eligible": booking_eligible,
            "per_post_min_vnd": per_post_min,
            "per_post_max_vnd": per_post_max,
            "per_post_min_formatted": format_currency_vnd(per_post_min),
            "per_post_max_formatted": format_currency_vnd(per_post_max),
            "estimated_deals_per_month": deals_per_month,
            "monthly_min_vnd": booking_monthly_min,
            "monthly_max_vnd": booking_monthly_max,
            "monthly_min_formatted": format_currency_vnd(booking_monthly_min),
            "monthly_max_formatted": format_currency_vnd(booking_monthly_max),
            "note": booking_note,
        },
        "total": {
            "monthly_min_vnd": total_monthly_min,
            "monthly_avg_vnd": total_monthly_avg,
            "monthly_max_vnd": total_monthly_max,
            "yearly_avg_vnd": yearly_avg,
            "monthly_min_formatted": format_currency_vnd(total_monthly_min),
            "monthly_avg_formatted": format_currency_vnd(total_monthly_avg),
            "monthly_max_formatted": format_currency_vnd(total_monthly_max),
            "yearly_avg_formatted": format_currency_vnd(yearly_avg),
            "monthly_min_usd": total_min_usd,
            "monthly_max_usd": total_max_usd,
        },
        "ctas": {
            "follow": {
                "label": (
                    "Tăng Subscriber YouTube Cán Mốc 1K"
                    if platform == "youtube"
                    else "Tăng Follow TikTok Mở Shop 1K / Kiếm Tiền 10K"
                ),
                "url": f"/?tab=mxh&platform={platform}&action=follow",
            },
            "view": {
                "label": f"Đẩy View {'YouTube' if platform == 'youtube' else 'TikTok'} Tăng Doanh Thu RPM",
                "url": f"/?tab=mxh&platform={platform}&action=view",
            },
            "shadowban_url": "/kiem-tra-shadowban-tiktok",
        },
    }


@seo_bp.route("/api/tools/channel-income", methods=["POST"])
def api_channel_income():
    """Calculate estimated RPM, Booking & Engagement Rate for TikTok or YouTube channels."""
    client_ip = _resolve_client_ip()
    if not _consume_bucket(_INCOME_RATE_BUCKETS, client_ip, _INCOME_MAX_REQ):
        return _no_store_json(
            {
                "ok": False,
                "success": False,
                "code": "RATE_LIMITED",
                "error": "Bạn tính toán quá nhanh. Vui lòng chờ 1 phút rồi thử lại.",
                "msg": "Bạn tính toán quá nhanh. Vui lòng chờ 1 phút rồi thử lại.",
            },
            429,
        )

    data = safe_json_dict(request)
    try:
        result = calculate_channel_income_estimate(data)
        return _no_store_json({"ok": True, "success": True, **result}, 200)
    except ValueError as exc:
        msg = _sanitize_public_copy(str(exc), fallback="Thông số kênh không hợp lệ.")
        return _no_store_json(
            {"ok": False, "success": False, "code": "BAD_INPUT", "error": msg, "msg": msg},
            400,
        )
    except Exception as exc:
        current_app.logger.warning("channel_income unexpected error: %s", type(exc).__name__)
        msg = "Không thể tính thu nhập kênh lúc này. Vui lòng thử lại sau."
        return _no_store_json(
            {"ok": False, "success": False, "code": "INTERNAL_ERROR", "error": msg, "msg": msg},
            500,
        )
