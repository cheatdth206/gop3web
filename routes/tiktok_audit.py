# -*- coding: utf-8 -*-
"""
Routes cho Bác Sĩ Chấm Điểm Sức Khỏe Kênh TikTok 0–100:
  - GET  /cham-diem-kenh-tiktok
  - POST /api/tools/tiktok-channel-audit
"""

import json
import re
import threading
import time

from flask import Blueprint, current_app, g, jsonify, make_response, render_template, request

from services.tiktok_audit_service import (
    TikTokAuditError,
    TikTokAuditNotFoundError,
    TikTokAuditUpstreamError,
    audit_tiktok_channel,
    clear_tiktok_audit_cache,
)
from validation import resolve_trusted_public_base_url, safe_json_dict, safe_str

tiktok_audit_bp = Blueprint("tiktok_audit", __name__)

_RATE_LIMIT_LOCK = threading.Lock()
_RATE_LIMIT_BUCKETS: dict[str, list[float]] = {}
_RATE_LIMIT_WINDOW_SEC = 60.0
_RATE_LIMIT_MAX_REQ = 12
_PARTNER_BRAND_RE = re.compile(
    r"\b(?:autonhanh|auto\s*nhanh|tangtim|tang\s*tim|tikwm|thueapibank)(?:\.[a-z0-9-]+)?\b",
    re.IGNORECASE,
)


def _scrub_public_err(raw_msg: str, fallback: str = "Không thể phân tích kênh TikTok lúc này.") -> str:
    txt = str(raw_msg or "").strip()
    if not txt:
        return fallback
    cleaned = _PARTNER_BRAND_RE.sub("hệ thống", txt).strip()
    return cleaned or fallback


def reset_tiktok_audit_rate_limit() -> None:
    """Clear per-IP rate-limit buckets & 5-minute RAM cache (for isolated unit tests)."""
    with _RATE_LIMIT_LOCK:
        _RATE_LIMIT_BUCKETS.clear()
    clear_tiktok_audit_cache()


def _resolve_client_ip() -> str:
    try:
        from routes.orders import get_client_ip
        ip_val = str(get_client_ip() or "").strip()
        if ip_val:
            return ip_val[:64]
    except Exception:
        pass
    return str(request.remote_addr or "127.0.0.1").strip()[:64]


def _consume_rate_limit(client_ip: str) -> bool:
    now_mono = time.monotonic()
    with _RATE_LIMIT_LOCK:
        if len(_RATE_LIMIT_BUCKETS) > 2048:
            stale = [
                k for k, vals in _RATE_LIMIT_BUCKETS.items()
                if not vals or (now_mono - vals[-1]) >= _RATE_LIMIT_WINDOW_SEC
            ]
            for k in stale:
                _RATE_LIMIT_BUCKETS.pop(k, None)
        hits = [
            ts for ts in _RATE_LIMIT_BUCKETS.get(client_ip, [])
            if (now_mono - ts) < _RATE_LIMIT_WINDOW_SEC
        ]
        if len(hits) >= _RATE_LIMIT_MAX_REQ:
            _RATE_LIMIT_BUCKETS[client_ip] = hits
            return False
        hits.append(now_mono)
        _RATE_LIMIT_BUCKETS[client_ip] = hits
        return True


def _no_store_json(payload: dict, status_code: int = 200):
    resp = make_response(jsonify(payload), status_code)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp


def _safe_json_ld_str(obj: dict) -> str:
    """Serialize JSON-LD safely preventing any </script> breakout."""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


@tiktok_audit_bp.route("/cham-diem-kenh-tiktok", methods=["GET"])
def tool_tiktok_audit_page():
    g._seo_edge_cacheable = True
    base_url = (resolve_trusted_public_base_url() or request.host_url or "https://dth206.vercel.app").rstrip("/")
    canonical_url = f"{base_url}/cham-diem-kenh-tiktok"
    page_title = "Bác Sĩ Chấm Điểm Sức Khỏe Kênh TikTok 0–100 Miễn Phí — DTHub"
    page_description = (
        "Chấm điểm sức khỏe kênh TikTok miễn phí theo thang 0–100: phân tích tỷ lệ Tim/View, "
        "Bình luận, Chia sẻ, tần suất đăng, bắt bệnh bóp tương tác và tính chính xác lượng Tim/View cần bù."
    )

    schema_blocks = [
        _safe_json_ld_str({
            "@context": "https://schema.org",
            "@type": "WebApplication",
            "name": "Bác Sĩ Chấm Điểm Sức Khỏe Kênh TikTok 0–100",
            "url": canonical_url,
            "applicationCategory": "UtilitiesApplication",
            "operatingSystem": "Web",
            "inLanguage": "vi",
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "VND"},
            "description": page_description,
        }),
        _safe_json_ld_str({
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Trang chủ", "item": f"{base_url}/"},
                {"@type": "ListItem", "position": 2, "name": "Công cụ miễn phí", "item": f"{base_url}/blog"},
                {"@type": "ListItem", "position": 3, "name": "Chấm điểm kênh TikTok", "item": canonical_url},
            ],
        }),
        _safe_json_ld_str({
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": "Tỷ lệ Tim/View trên TikTok bao nhiêu là khỏe?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "Kênh TikTok khỏe thường đạt tỷ lệ Tim/View từ 5% trở lên. Khi tỷ lệ xuống dưới 3%, video rất dễ bị thuật toán dừng phân phối sớm.",
                    },
                },
                {
                    "@type": "Question",
                    "name": "Công cụ chấm điểm kênh TikTok có cần đăng nhập mật khẩu không?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "Hoàn toàn không. Bạn chỉ cần nhập @username hoặc dán link kênh TikTok công khai để nhận báo cáo sức khỏe 0–100 miễn phí trong vài giây.",
                    },
                },
            ],
        }),
    ]

    return render_template(
        "tool_tiktok_audit.html",
        page_title=page_title,
        page_description=page_description,
        canonical_url=canonical_url,
        site_base_url=base_url,
        schema_blocks=schema_blocks,
    )


@tiktok_audit_bp.route("/api/tools/tiktok-channel-audit", methods=["POST"])
def api_tiktok_channel_audit():
    client_ip = _resolve_client_ip()
    if not _consume_rate_limit(client_ip):
        return _no_store_json(
            {
                "ok": False,
                "success": False,
                "code": "RATE_LIMITED",
                "error": "Bạn thao tác quá nhanh. Vui lòng chờ 1 phút rồi chấm điểm kênh tiếp nhé.",
                "msg": "Bạn thao tác quá nhanh. Vui lòng chờ 1 phút rồi chấm điểm kênh tiếp nhé.",
            },
            429,
        )

    data = safe_json_dict(request)
    raw_input = safe_str(
        data.get("username")
        or data.get("url")
        or data.get("channel")
        or data.get("input"),
        max_len=320,
    )

    try:
        result = audit_tiktok_channel(raw_input)
        return _no_store_json(result, 200)
    except ValueError as exc:
        msg = _scrub_public_err(str(exc), "Dữ liệu kênh TikTok không hợp lệ.")
        return _no_store_json(
            {"ok": False, "success": False, "code": "BAD_INPUT", "error": msg, "msg": msg},
            400,
        )
    except TikTokAuditNotFoundError as exc:
        msg = _scrub_public_err(exc.message, "Không tìm thấy kênh TikTok này.")
        return _no_store_json(
            {"ok": False, "success": False, "code": "NOT_FOUND", "error": msg, "msg": msg},
            404,
        )
    except (TikTokAuditUpstreamError, TikTokAuditError) as exc:
        err_code = "UPSTREAM_TIMEOUT" if exc.status_code == 503 else "UPSTREAM_UNAVAILABLE"
        msg = _scrub_public_err(exc.message, "Không thể phân tích kênh TikTok lúc này. Vui lòng thử lại sau.")
        return _no_store_json(
            {"ok": False, "success": False, "code": err_code, "error": msg, "msg": msg},
            exc.status_code,
        )
    except Exception as exc:
        current_app.logger.warning("tiktok_channel_audit unexpected error: %s", type(exc).__name__)
        generic = "Không thể phân tích kênh TikTok lúc này. Vui lòng thử lại sau ít phút."
        return _no_store_json(
            {"ok": False, "success": False, "code": "UPSTREAM_UNAVAILABLE", "error": generic, "msg": generic},
            502,
        )
