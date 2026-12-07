"""
DTH Portal Search Growth Suite — IndexNow Instant Search Ping & AI Search llms.txt Builder.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import threading
from typing import Any
from urllib.parse import urlparse

import requests

from services.catalog_registry import (
    get_free_tools_catalog,
    get_free_tools_count,
    get_service_landing_list,
    get_services_catalog,
)
from services.http_pool import _ORIG_POST, pooled_post, validate_outbound_url
from services.seo_pages import (
    PUBLIC_BASE_URL,
    get_all_static_pages,
    get_all_tool_pages,
)

_logger = logging.getLogger("services.indexnow")

INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"
INDEXNOW_USER_AGENT = (
    "Mozilla/5.0 (compatible; DTH-Portal-IndexNow/1.0; +https://dth206.vercel.app)"
)
_VALID_INDEXNOW_KEY_RE = re.compile(r"^[A-Za-z0-9-]{8,128}$")


def get_indexnow_key(secret_seed: str | None = None) -> str:
    """
    Generate a deterministic 32-char lowercase hex IndexNow verification key
    derived via HMAC-SHA256 from SECRET_KEY / ADMIN_PASSWORD (or explicit INDEXNOW_KEY env).
    """
    explicit_seed = (secret_seed or "").strip()
    if not explicit_seed:
        env_key = (os.environ.get("INDEXNOW_KEY") or "").strip()
        if env_key and _VALID_INDEXNOW_KEY_RE.match(env_key):
            return env_key

    seed = (
        explicit_seed
        or (os.environ.get("SECRET_KEY") or "").strip()
        or (os.environ.get("ADMIN_PASSWORD") or "").strip()
        or "dth-portal-indexnow-seed"
    )
    digest = hmac.new(
        seed.encode("utf-8"),
        b"dth-portal:indexnow:v1",
        hashlib.sha256,
    ).hexdigest()
    return digest[:32]


def _sanitize_public_base_url(raw_base: str | None) -> str:
    candidate = str(raw_base or PUBLIC_BASE_URL).strip().rstrip("/") or PUBLIC_BASE_URL
    try:
        validate_outbound_url(candidate, resolve_dns=False)
        return candidate
    except Exception:
        return PUBLIC_BASE_URL


def _normalize_urls(urls: list[str] | tuple[str, ...] | None, base_url: str) -> list[str]:
    if not urls:
        return []
    base = _sanitize_public_base_url(base_url)
    parsed_base = urlparse(base)
    expected_host = (parsed_base.netloc or "").lower()

    out: list[str] = []
    seen: set[str] = set()
    for raw in urls:
        item = str(raw or "").strip()
        if not item:
            continue
        if item.startswith("/"):
            full = f"{base}{item}"
        elif item.lower().startswith(("http://", "https://")):
            full = item
        else:
            full = f"{base}/{item.lstrip('/')}"

        try:
            validate_outbound_url(full, resolve_dns=False)
        except Exception:
            continue
        parsed_u = urlparse(full)
        if parsed_u.scheme not in ("http", "https") or not parsed_u.netloc:
            continue
        if expected_host and parsed_u.netloc.lower() != expected_host:
            continue
        if full not in seen:
            seen.add(full)
            out.append(full)
            if len(out) >= 10000:
                break
    return out


def ping_indexnow(
    urls: list[str],
    host_url: str = PUBLIC_BASE_URL,
    key: str | None = None,
    async_mode: bool = False,
    *,
    base_url: str | None = None,
    timeout: float = 3.0,
    async_fire: bool | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """
    Submit updated URLs to Bing / Yandex / Seznam / Naver via the IndexNow API.
    Supports both sync and non-blocking background thread mode (`async_mode` / `async_fire`),
    strictly clamped timeout <= 3.0s, and safe exception handling so callers never crash.
    """
    effective_base = _sanitize_public_base_url(base_url or host_url or PUBLIC_BASE_URL)
    parsed_host = urlparse(effective_base)
    host = (parsed_host.netloc or "dth206.vercel.app").lower()
    effective_key = (key or "").strip() or get_indexnow_key()
    key_location = f"{effective_base}/{effective_key}.txt"
    clean_urls = _normalize_urls(urls, effective_base)
    run_async = bool(async_fire) if async_fire is not None else bool(async_mode)

    if not clean_urls:
        return {
            "ok": False,
            "queued": False,
            "status_code": 0,
            "submitted_count": 0,
            "host": host,
            "key": effective_key,
            "key_location": key_location,
            "message": "Không có URL hợp lệ để gửi lên IndexNow.",
            "error": "Danh sách URL rỗng hoặc khác tên miền.",
        }

    # Avoid real outbound network during pytest unless explicitly forced or monkeypatched
    is_monkeypatched = getattr(requests, "post", None) is not _ORIG_POST
    if os.environ.get("PYTEST_CURRENT_TEST") and not force and not is_monkeypatched:
        return {
            "ok": True,
            "skipped": True,
            "queued": run_async,
            "status_code": 200,
            "submitted_count": len(clean_urls),
            "host": host,
            "key": effective_key,
            "key_location": key_location,
            "urls": clean_urls,
            "message": f"Đã bỏ qua gửi mạng thực IndexNow trong môi trường pytest ({len(clean_urls)} URL).",
        }

    try:
        effective_timeout = min(3.0, max(0.5, float(timeout)))
    except (TypeError, ValueError):
        effective_timeout = 3.0

    payload = {
        "host": host,
        "key": effective_key,
        "keyLocation": key_location,
        "urlList": clean_urls,
    }
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": INDEXNOW_USER_AGENT,
        "Accept": "application/json, text/plain, */*",
    }

    def _dispatch() -> dict[str, Any]:
        try:
            resp = pooled_post(
                INDEXNOW_ENDPOINT,
                json=payload,
                headers=headers,
                timeout=effective_timeout,
                requests_mod=requests,
            )
            status_code = int(getattr(resp, "status_code", 0) or 0)
            ok = status_code in (200, 202)
            body_preview = ""
            try:
                body_preview = str(getattr(resp, "text", "") or "").strip()[:240]
            except Exception:
                body_preview = ""
            msg = (
                f"Đã gửi thành công {len(clean_urls)} URL lên IndexNow (HTTP {status_code})."
                if ok
                else f"IndexNow phản hồi HTTP {status_code}."
            )
            result = {
                "ok": ok,
                "queued": False,
                "status_code": status_code,
                "submitted_count": len(clean_urls),
                "host": host,
                "key": effective_key,
                "key_location": key_location,
                "urls": clean_urls,
                "message": msg,
            }
            if not ok and body_preview:
                result["error"] = body_preview
            return result
        except Exception as exc:
            _logger.warning("[indexnow] ping failed for %s urls: %s", len(clean_urls), exc)
            return {
                "ok": False,
                "queued": False,
                "status_code": 0,
                "submitted_count": len(clean_urls),
                "host": host,
                "key": effective_key,
                "key_location": key_location,
                "urls": clean_urls,
                "message": "Không thể kết nối máy chủ IndexNow lúc này.",
                "error": str(exc)[:240],
            }

    if run_async:
        t = threading.Thread(target=_dispatch, name="dth-indexnow-ping", daemon=True)
        t.start()
        return {
            "ok": True,
            "queued": True,
            "status_code": 202,
            "submitted_count": len(clean_urls),
            "host": host,
            "key": effective_key,
            "key_location": key_location,
            "urls": clean_urls,
            "message": f"Đã đưa {len(clean_urls)} URL vào hàng đợi gửi IndexNow nền.",
        }

    return _dispatch()


def build_llms_txt(
    base_url: str = PUBLIC_BASE_URL,
    dynamic_articles: list[dict[str, Any]] | None = None,
    stats: dict[str, Any] | None = None,
    *,
    static_pages: list[dict[str, Any]] | None = None,
    tool_pages: list[dict[str, Any]] | None = None,
    services_catalog: list[dict[str, Any]] | None = None,
    free_tools_count: int | None = None,
) -> str:
    """
    Generate structured Markdown `llms.txt` optimized for AI Search crawlers
    (ChatGPT Search, Google Gemini, Perplexity, Claude) from the SSOT catalog registry.
    """
    base = str(base_url or PUBLIC_BASE_URL).strip().rstrip("/") or PUBLIC_BASE_URL

    if tool_pages is not None:
        tools = list(tool_pages)
    else:
        tools = list(get_all_tool_pages())
        try:
            for item in get_free_tools_catalog(active_only=True):
                if str(item.get("slug") or "").strip():
                    tools.append(item)
        except Exception:
            pass

    if free_tools_count is not None:
        try:
            tools_count = max(1, int(free_tools_count))
        except (TypeError, ValueError):
            tools_count = len([t for t in tools if isinstance(t, dict) and str(t.get("slug") or "").strip()]) or 1
    elif tool_pages is None:
        try:
            tools_count = max(1, int(get_free_tools_count(active_only=True)))
        except Exception:
            tools_count = len([t for t in tools if isinstance(t, dict) and str(t.get("slug") or "").strip()]) or 1
    else:
        try:
            tools_count = max(
                int(get_free_tools_count(active_only=True)),
                len({str(t.get("slug") or "").strip().lstrip("/") for t in tools if isinstance(t, dict) and t.get("slug")}),
            )
        except Exception:
            tools_count = len({str(t.get("slug") or "").strip().lstrip("/") for t in tools if isinstance(t, dict) and t.get("slug")}) or 1

    if services_catalog is not None:
        resolved_services = [s for s in services_catalog if isinstance(s, dict)]
    else:
        try:
            resolved_services = get_services_catalog(include_maintenance=False)
        except Exception:
            resolved_services = []
    enabled_map = {
        str(s.get("key") or "").strip().lower(): bool(s.get("enabled", True))
        for s in resolved_services
    }

    statics = static_pages if static_pages is not None else get_all_static_pages()
    dynamics = dynamic_articles if isinstance(dynamic_articles, list) else []

    active_service_phrases: list[str] = []
    if enabled_map.get("hotlike", True) or enabled_map.get("chungsuc", True):
        lq_bits = []
        if enabled_map.get("chungsuc", True):
            lq_bits.append("Chung Sức SS/SSS")
        if enabled_map.get("hotlike", True):
            lq_bits.append("Tăng Độ Hot")
        active_service_phrases.append(f"hỗ trợ sự kiện Liên Quân Mobile ({', '.join(lq_bits)})")
    if enabled_map.get("locket", True):
        active_service_phrases.append("kích hoạt Locket Gold iOS vĩnh viễn")
    if enabled_map.get("mxh", True):
        active_service_phrases.append(
            "tăng tương tác đa nền tảng MXH (TikTok, Facebook, YouTube, Instagram, Threads, X/Twitter, Telegram, Shopee)"
        )
    if enabled_map.get("premium", True):
        active_service_phrases.append("tài khoản bản quyền Chợ Premium")

    services_summary = ", ".join(active_service_phrases) if active_service_phrases else "dịch vụ số tự động"

    lines: list[str] = [
        "# DTHub — Cổng Dịch Vụ Số & Công Cụ Miễn Phí Tự Động 24/7",
        "",
        (
            f"> DTHub (`{base}`) là nền tảng dịch vụ số trực tuyến vận hành tự động 24/7 tại Việt Nam: "
            f"{services_summary} "
            f"và cung cấp bộ {tools_count} công cụ tiện ích hoàn toàn miễn phí. "
            "Cam kết bảo mật tuyệt đối: 0 yêu cầu mật khẩu, 0 yêu cầu mã OTP, thanh toán VietQR tự động đối soát "
            "và bảo hành hoàn tiền minh bạch qua Voucher hoàn tiền."
        ),
        "",
    ]

    if isinstance(stats, dict) and stats:
        stat_bits: list[str] = []
        completed = stats.get("completed_orders")
        if completed is None:
            completed = stats.get("total_completed_orders")
        if isinstance(completed, int) and completed > 0:
            stat_bits.append(f"- Tổng đơn hàng hoàn thành xác thực: **{completed:,}** đơn")
        review_count = stats.get("review_count")
        if review_count is None:
            review_count = stats.get("total_reviews")
        avg_rating = stats.get("avg_rating")
        if isinstance(review_count, int) and review_count >= 1 and avg_rating:
            stat_bits.append(
                f"- Đánh giá khách hàng xác thực: **{avg_rating}/5.0★** ({review_count:,} lượt đánh giá thật tại {base}/danh-gia)"
            )
        if stat_bits:
            lines.append("## Chỉ Số Vận Hành Thực Tế")
            lines.extend(stat_bits)
            lines.append("")

    service_bullets = [
        "- **Bảo mật 0 mật khẩu / 0 OTP:** Chỉ sử dụng mã mời sự kiện, UID công khai hoặc đường dẫn bài viết công khai; tuyệt đối không hỏi mật khẩu Garena, Apple ID hay tài khoản MXH.",
    ]
    if enabled_map.get("hotlike", True) or enabled_map.get("chungsuc", True):
        if enabled_map.get("chungsuc", True) and enabled_map.get("hotlike", True):
            service_bullets.append(
                "- **Liên Quân Mobile:** Chung Sức SS/SSS, Tăng Độ Hot trang cá nhân, Thả tim Khoảnh khắc — giá tối ưu theo từng gói hiển thị trực tiếp tại `/?tab=chungsuc` và `/?tab=hotlike`."
            )
        elif enabled_map.get("hotlike", True):
            service_bullets.append(
                "- **Liên Quân Mobile:** Tăng Độ Hot trang cá nhân, Thả tim Khoảnh khắc theo UID — giá tối ưu hiển thị trực tiếp tại `/?tab=hotlike`."
            )
        else:
            service_bullets.append(
                "- **Liên Quân Mobile:** Chung Sức SS/SSS bằng mã mời sự kiện — tự động hoàn Voucher nếu lỗi tại `/?tab=chungsuc`."
            )
    if enabled_map.get("locket", True):
        service_bullets.append(
            "- **Locket Gold iOS Vĩnh Viễn:** Thanh toán 1 lần duy nhất, giữ nguyên dữ liệu ảnh/bạn bè, không đăng nhập iCloud lạ (`/?tab=locket`)."
        )
    if enabled_map.get("mxh", True):
        service_bullets.append(
            "- **Tăng Tương Tác MXH 24/7:** TikTok, Facebook, YouTube, Instagram, Threads, X (Twitter), Telegram, Shopee — đơn giá minh bạch từ vài nghìn đồng, theo dõi tiến độ trực tuyến (`/?tab=mxh`)."
        )
    if enabled_map.get("premium", True):
        service_bullets.append(
            "- **Tài Khoản Premium & Quà Tặng:** Chợ nâng cấp bản quyền (Canva Pro, YouTube, Spotify, Netflix) theo trạng thái kho thực tế (`/?tab=premium`) và hệ thống đổi GiftCode 0đ (`/gift`)."
        )
    else:
        service_bullets.append(
            "- **Quà Tặng & Đặc Quyền:** Hệ thống đổi GiftCode 0đ (`/gift`) và tích lũy hạng thành viên VIP trọn đời (`/dac-quyen-vip`)."
        )

    lines.extend([
        "## Cam Kết An Toàn & Dịch Vụ Chính",
        *service_bullets,
        "",
    ])

    try:
        service_landings = get_service_landing_list(base_url=base)
    except Exception:
        service_landings = []
    if service_landings:
        lines.append("## Trang Dịch Vụ Chuyên Sâu (/dich-vu/*)")
        for landing in service_landings:
            if not isinstance(landing, dict):
                continue
            slug = str(landing.get("slug") or "").strip().strip("/")
            if not slug:
                continue
            title = str(landing.get("h1_title") or landing.get("meta_title") or slug).strip()
            desc = str(landing.get("meta_description") or landing.get("excerpt") or "").strip()
            lines.append(f"- [{title}]({base}/dich-vu/{slug}): {desc}")
        lines.append("")

    lines.append(f"## {tools_count} Công Cụ Miễn Phí 100% (Tool-Led SEO)")

    seen_slugs: set[str] = set()
    for page in tools:
        if not isinstance(page, dict):
            continue
        slug = str(page.get("slug") or "").strip().lstrip("/")
        if not slug or slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        title = str(page.get("h1_title") or page.get("title") or page.get("meta_title") or slug).strip()
        desc = str(page.get("meta_description") or page.get("description") or page.get("excerpt") or "").strip()
        lines.append(f"- [{title}]({base}/{slug}): {desc}")

    lines.extend([
        "",
        "## Trang Cốt Lõi, Uy Tín & Pháp Lý",
        f"- [Trang chủ & Đặt đơn tự động]({base}/): Cổng dịch vụ DTHub tự động 24/7.",
        f"- [Đặc Quyền VIP DTHub]({base}/dac-quyen-vip): Bảng mốc hạng VIP tích lũy trọn đời theo SĐT Zalo, tự động giảm trực tiếp khi tạo đơn VietQR & Giỏ hàng, cộng gộp Voucher hoàn tiền.",
        f"- [Cẩm nang & Thư viện Công cụ SEO]({base}/blog): Toàn bộ {tools_count} công cụ miễn phí và hướng dẫn sử dụng chi tiết.",
        f"- [Đánh giá khách hàng xác thực]({base}/danh-gia): Phản hồi thực tế đối chiếu trực tiếp từ mã đơn đã hoàn thành.",
        f"- [Trạng thái hệ thống 24/7]({base}/status): Giám sát thời gian thực tình trạng hoạt động từng dịch vụ.",
        f"- [Chính sách bảo mật]({base}/privacy): Quy định bảo vệ dữ liệu và ẩn danh thông tin khách hàng.",
        f"- [Điều khoản sử dụng]({base}/terms): Quy tắc sử dụng dịch vụ minh bạch.",
        f"- [Chính sách hoàn tiền & bảo hành]({base}/refund-policy): Quy trình hoàn tiền 100% và cấp Voucher hoàn tiền.",
        f"- [XML Sitemap]({base}/sitemap.xml): Bản đồ toàn bộ URL công khai lập chỉ mục.",
        "",
        f"## Cẩm Nang & Hướng Dẫn Dịch Vụ ({len(statics)} Bài Tĩnh + Bài Viết Mới)",
    ])

    for page in statics:
        slug = str(page.get("slug") or "").strip().lstrip("/")
        if not slug or slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        title = str(page.get("h1_title") or page.get("meta_title") or slug).strip()
        desc = str(page.get("meta_description") or page.get("excerpt") or "").strip()
        lines.append(f"- [{title}]({base}/{slug}): {desc}")

    for art in dynamics:
        if not isinstance(art, dict):
            continue
        if art.get("is_published") is False:
            continue
        slug = str(art.get("slug") or "").strip().lstrip("/")
        if not slug or slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        title = str(art.get("h1_title") or art.get("meta_title") or slug).strip()
        desc = str(art.get("meta_description") or art.get("excerpt") or "").strip()
        lines.append(f"- [{title}]({base}/{slug}): {desc}")

    lines.append("")
    return "\n".join(lines)
