"""
Phase 17B — Track 2B: Viral Growth Tools Blueprint (viral_tools_bp)
- GET  /tao-ten-ki-tu-dac-biet-lien-quan  (LQ Special Name + Unicode Bio Fonts + YouTube HD Thumbnail)
- GET  /pk-do-hot-lien-quan               (LQ 1v1 Hot PK Comparator + 1080x1350 & 1080x1920 Canvas Card)
- POST /api/tools/youtube-thumbnail       (Strict YouTube video_id extractor & HD thumbnail URLs)
- POST /api/tools/lq-pk-compare           (Parallel 2-UID lookup via existing LQ profile infrastructure)

Strict Security & Privacy Invariants:
- Zero XSS: strict URL host/scheme validation, escaped JSON-LD, no unescaped user reflection.
- Zero SSRF: YouTube parser is pure allowlisted URL parsing (no outbound fetch to arbitrary URLs).
- Zero internal partner leaks: strips autonhanh / tangtim / tikwm / thueapibank from all public strings.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import json
import math
import re
import threading
import time
import urllib.parse

from flask import Blueprint, g, jsonify, make_response, render_template, request

import config_manager
import models

viral_tools_bp = Blueprint("viral_tools_bp", __name__)

_NO_STORE_HEADER = "no-store, no-cache, must-revalidate, max-age=0"

_PROVIDER_NOISE_RE = re.compile(
    r"\b(?:autonhanh|auto\s*nhanh|tangtim|tang\s*tim|tikwm|thueapibank|followhot|hotlike\.vn)(?:\.[a-z0-9-]+)?\b",
    re.IGNORECASE,
)

_UID_RE = re.compile(r"^[0-9]{9,20}$")
_YT_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_ALLOWED_HOSTS = frozenset({
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
})

_PK_RATE_LOCK = threading.Lock()
_PK_RATE_BUCKETS: dict[str, list[float]] = {}
_PK_RATE_LIMIT = 30
_PK_RATE_WINDOW_SEC = 60.0
_PK_LOOKUP_TIMEOUT_SEC = 10.0


def _no_store_json(payload: dict, status: int = 200):
    resp = make_response(jsonify(payload), status)
    resp.headers["Cache-Control"] = _NO_STORE_HEADER
    return resp


def _safe_json_body() -> dict:
    try:
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _sanitize_public_text(raw, max_len: int = 160) -> str:
    txt = str(raw or "").strip()
    if not txt:
        return ""
    txt = _PROVIDER_NOISE_RE.sub("DTHub", txt)
    txt = re.sub(r"[\x00-\x1f\x7f]+", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:max_len]


def _safe_json_ld(obj: dict) -> str:
    """Serialize JSON-LD with script-breakout characters safely escaped."""
    raw = json.dumps(obj, ensure_ascii=False)
    return raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _get_client_ip() -> str:
    xff = str(request.headers.get("X-Forwarded-For") or "").strip()
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first[:64]
    return str(request.remote_addr or "127.0.0.1")[:64]


def _check_pk_rate_limit(client_ip: str) -> bool:
    now = time.time()
    with _PK_RATE_LOCK:
        if len(_PK_RATE_BUCKETS) > 1000:
            stale = [k for k, vals in _PK_RATE_BUCKETS.items() if not vals or (now - vals[-1]) > _PK_RATE_WINDOW_SEC]
            for k in stale:
                _PK_RATE_BUCKETS.pop(k, None)
        hits = [t for t in _PK_RATE_BUCKETS.get(client_ip, []) if (now - t) < _PK_RATE_WINDOW_SEC]
        if len(hits) >= _PK_RATE_LIMIT:
            _PK_RATE_BUCKETS[client_ip] = hits
            return False
        hits.append(now)
        _PK_RATE_BUCKETS[client_ip] = hits
        return True


def _base_origin() -> str:
    try:
        root = str(request.url_root or "").rstrip("/")
        if root.startswith(("http://", "https://")):
            return root
    except RuntimeError:
        pass
    return "https://dth206.com"


# ==============================================================================
# 1. YOUTUBE THUMBNAIL PARSER (STRICT ALLOWLIST, ZERO SSRF / XSS)
# ==============================================================================
def extract_youtube_video_id(raw_input: str) -> str | None:
    """
    Extract a strict 11-char YouTube video_id ([A-Za-z0-9_-]{11}) from any standard
    YouTube URL (watch?v=, youtu.be/, shorts/, embed/, live/, v/) or raw 11-char ID.
    Rejects non-YouTube domains, non-http(s) schemes, credentials, and XSS payloads.
    """
    if not isinstance(raw_input, str):
        return None
    raw = raw_input.strip()
    if not raw or len(raw) > 512:
        return None
    if any(ch.isspace() or ord(ch) < 32 or ch in "<>\"'`\\" for ch in raw):
        return None

    # Allow raw 11-character video ID directly when unambiguous
    if _YT_VIDEO_ID_RE.fullmatch(raw):
        return raw

    # Reject dangerous schemes explicitly
    lower_raw = raw.lower()
    if lower_raw.startswith(("javascript:", "data:", "vbscript:", "file:", "ftp:", "//")):
        return None

    candidate = raw
    if not lower_raw.startswith(("http://", "https://")):
        # Allow schemeless youtube.com/... or youtu.be/... convenience input
        first_seg = raw.split("/", 1)[0].lower()
        if first_seg in _YT_ALLOWED_HOSTS:
            candidate = "https://" + raw
        else:
            return None

    try:
        parsed = urllib.parse.urlparse(candidate)
    except Exception:
        return None

    if parsed.scheme.lower() not in ("http", "https"):
        return None
    if "@" in (parsed.netloc or "") or parsed.username is not None or parsed.password is not None:
        return None

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if host not in _YT_ALLOWED_HOSTS:
        return None

    path_parts = [seg for seg in (parsed.path or "").split("/") if seg]
    vid = ""

    if host in ("youtu.be", "www.youtu.be"):
        if path_parts:
            vid = path_parts[0]
    else:
        if path_parts and path_parts[0].lower() == "watch":
            qs = urllib.parse.parse_qs(parsed.query or "")
            vals = qs.get("v") or []
            if vals:
                vid = vals[0]
        elif len(path_parts) >= 2 and path_parts[0].lower() in ("shorts", "embed", "live", "v"):
            vid = path_parts[1]
        elif not path_parts:
            qs = urllib.parse.parse_qs(parsed.query or "")
            vals = qs.get("v") or []
            if vals:
                vid = vals[0]

    vid = str(vid or "").strip()
    if _YT_VIDEO_ID_RE.fullmatch(vid):
        return vid
    return None


def build_youtube_thumbnails(video_id: str) -> dict:
    base = f"https://i.ytimg.com/vi/{video_id}"
    thumbs = {
        "maxresdefault": f"{base}/maxresdefault.jpg",
        "sddefault": f"{base}/sddefault.jpg",
        "hqdefault": f"{base}/hqdefault.jpg",
        "mqdefault": f"{base}/mqdefault.jpg",
    }
    items = [
        {
            "key": "maxresdefault",
            "label": "Full HD (1280×720)",
            "badge": "Cao nhất",
            "width": 1280,
            "height": 720,
            "url": thumbs["maxresdefault"],
        },
        {
            "key": "sddefault",
            "label": "Standard HD (640×480)",
            "badge": "Rất nét",
            "width": 640,
            "height": 480,
            "url": thumbs["sddefault"],
        },
        {
            "key": "hqdefault",
            "label": "High Quality (480×360)",
            "badge": "Luôn có",
            "width": 480,
            "height": 360,
            "url": thumbs["hqdefault"],
        },
        {
            "key": "mqdefault",
            "label": "Medium (320×180)",
            "badge": "Nhẹ nhất",
            "width": 320,
            "height": 180,
            "url": thumbs["mqdefault"],
        },
    ]
    return {
        "ok": True,
        "success": True,
        "video_id": video_id,
        "watch_url": f"https://www.youtube.com/watch?v={video_id}",
        "thumbnails": thumbs,
        "items": items,
    }


# ==============================================================================
# 2. LIÊN QUÂN 1v1 HOT PK COMPARATOR (PARALLEL LOOKUP + ZERO PROVIDER LEAK)
# ==============================================================================
def _to_int_or_none(val) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        if isinstance(val, (int, float)):
            return max(0, int(val))
        digits = re.sub(r"[^\d]", "", str(val))
        return max(0, int(digits)) if digits else None
    except (TypeError, ValueError):
        return None


def _safe_avatar_proxy_path(raw_url: str) -> str:
    """Build /api/tools/avatar-proxy?url=... only for clean HTTPS URLs (SSRF checked on proxy fetch)."""
    s = str(raw_url or "").strip()
    if not s or len(s) > 1024:
        return ""
    try:
        parsed = urllib.parse.urlparse(s)
    except Exception:
        return ""
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return ""
    if "@" in (parsed.netloc or "") or any(ch.isspace() or ch in "<>\"'`\\" for ch in s):
        return ""
    return f"/api/tools/avatar-proxy?url={urllib.parse.quote(s, safe='')}"


def lookup_lq_uid_profile(uid: str, mode: str = "fire") -> dict:
    """
    Wrapper around existing Liên Quân UID profile lookup (`services.partners.fetch_mother_uid_profile`).
    Isolated here so unit tests can mock cleanly without touching production partners.py.
    """
    from services.partners import fetch_mother_uid_profile

    raw = fetch_mother_uid_profile(uid=uid, mode=mode)
    return raw if isinstance(raw, dict) else {"ok": False}


def _normalize_pk_player(uid: str, raw: dict) -> dict:
    if not isinstance(raw, dict):
        raw = {}
    if raw.get("not_found"):
        return {
            "ok": False,
            "not_found": True,
            "uid": uid,
            "error": _sanitize_public_text(
                raw.get("error") or f"Không tìm thấy nhân vật Liên Quân với UID {uid}.",
                180,
            ),
        }

    player_name = _sanitize_public_text(
        raw.get("player_name") or raw.get("nickname") or raw.get("name") or "",
        64,
    )
    hot_val = None
    for key in ("current_hot", "hot", "hot_count", "like", "likes", "hotCount"):
        if raw.get(key) is not None:
            parsed = _to_int_or_none(raw.get(key))
            if parsed is not None:
                hot_val = parsed
                break

    raw_lookup_avail = raw.get("lookup_available")
    if raw_lookup_avail is None:
        lookup_available = bool(raw.get("ok") is not False and (player_name or hot_val is not None))
    else:
        lookup_available = bool(raw_lookup_avail)

    raw_hot_known = raw.get("hot_known")
    if not lookup_available or raw_hot_known is False or hot_val is None:
        hot_known = False
        safe_current_hot = None
    else:
        hot_known = True
        safe_current_hot = int(hot_val)

    rank_val = _sanitize_public_text(raw.get("rank") or raw.get("rank_name") or raw.get("tier") or "", 48)
    level_val = _to_int_or_none(raw.get("level") or raw.get("lv"))
    post_count = _to_int_or_none(raw.get("post_count"))
    raw_avatar = str(raw.get("avatar_url") or raw.get("avatar") or "").strip()
    avatar_proxy_url = _safe_avatar_proxy_path(raw_avatar) if raw_avatar.startswith("https://") else ""

    display_name = player_name or f"Kiện Tướng #{uid[-4:]}"
    return {
        "ok": True,
        "not_found": False,
        "uid": uid,
        "player_name": display_name,
        "verified": bool(raw.get("verified", bool(player_name and lookup_available))),
        "lookup_available": lookup_available,
        "current_hot": safe_current_hot,
        "hot_known": hot_known,
        "rank": rank_val,
        "level": level_val,
        "is_online": bool(raw.get("is_online")),
        "post_count": post_count,
        "avatar_proxy_url": avatar_proxy_url,
    }


def _estimate_hotlike_price(quantity: int) -> tuple[int, str]:
    sale_per_k = 2000
    try:
        cfg = config_manager.load_config() or {}
        hl_cfg = cfg.get("hotlike_services") if isinstance(cfg, dict) else {}
        fire_cfg = hl_cfg.get("fire") if isinstance(hl_cfg, dict) else {}
        if isinstance(fire_cfg, dict):
            explicit = _to_int_or_none(fire_cfg.get("sale_price_per_thousand")) or 0
            mother = _to_int_or_none(fire_cfg.get("mother_price_per_thousand")) or 1000
            markup = _to_int_or_none(fire_cfg.get("markup_percent")) or 200
            calc = explicit if explicit > 0 else ((mother * markup + 99) // 100)
            if calc >= 500:
                sale_per_k = calc
    except Exception:
        pass
    est = max(1000, int(math.ceil(max(2000, int(quantity)) * sale_per_k / 1000)))
    return est, models.format_currency_vnd(est)


def compute_lq_pk_verdict(player_a: dict, player_b: dict) -> dict:
    """Pure comparator computing Win/Loss/Draw (or LOOKUP_UNAVAILABLE when hot score is unknown), hot_diff, overtake recommendation, and CTA URL."""
    a_lookup_ok = bool(player_a.get("lookup_available"))
    b_lookup_ok = bool(player_b.get("lookup_available"))
    a_hot_known = bool(a_lookup_ok and player_a.get("hot_known") and player_a.get("current_hot") is not None)
    b_hot_known = bool(b_lookup_ok and player_b.get("hot_known") and player_b.get("current_hot") is not None)

    if not a_hot_known or not b_hot_known:
        missing_sides = []
        if not a_hot_known:
            missing_sides.append(f"Người chơi A (UID {player_a.get('uid', '')})")
        if not b_hot_known:
            missing_sides.append(f"Người chơi B (UID {player_b.get('uid', '')})")
        missing_text = " và ".join(missing_sides)
        recommended_hot = 2000
        est_price, est_price_fmt = _estimate_hotlike_price(recommended_hot)
        target_uid = str(player_a.get("uid") or player_b.get("uid") or "")
        cta_url = f"/?tab=lq&uid={urllib.parse.quote(target_uid, safe='')}"
        headline = "Hiện chưa thể tra cứu đầy đủ Độ Hot để phân định thắng – bại"
        subtext = (
            f"Hệ thống tạm thời chưa lấy được chỉ số Độ Hot của {missing_text}, "
            "nên không gán điểm 0 hay tuyên bố bên thắng. Vui lòng thử lại sau ít phút!"
        )
        return {
            "result": "LOOKUP_UNAVAILABLE",
            "result_status": "LOOKUP_UNAVAILABLE",
            "result_label": "CHƯA THỂ ĐỌC ĐỘ HOT",
            "winner": None,
            "winner_side": None,
            "loser_side": None,
            "winner_uid": "",
            "loser_uid": "",
            "hot_diff": None,
            "hot_known": False,
            "lookup_available": bool(a_lookup_ok and b_lookup_ok),
            "share_a_pct": 50.0,
            "share_b_pct": 50.0,
            "headline": _sanitize_public_text(headline, 200),
            "subtext": _sanitize_public_text(subtext, 240),
            "message": _sanitize_public_text(subtext, 240),
            "recommended_package": {
                "service_key": "fire",
                "quantity": recommended_hot,
                "label": f"Gói Bơm +{recommended_hot:,} Hot Lửa",
                "estimated_price": est_price,
                "estimated_price_formatted": est_price_fmt,
                "target_uid": target_uid,
            },
            "cta_label": "Bơm Lửa Tăng Độ Hot Ngay",
            "cta_url": cta_url,
        }

    hot_a = max(0, int(player_a["current_hot"]))
    hot_b = max(0, int(player_b["current_hot"]))
    hot_diff = abs(hot_a - hot_b)

    if hot_a > hot_b:
        winner_side = "A"
        loser_side = "B"
        result_code = "A_WIN"
        result_label = f"{player_a['player_name']} CHIẾN THẮNG"
        winner_uid = player_a["uid"]
        loser_uid = player_b["uid"]
    elif hot_b > hot_a:
        winner_side = "B"
        loser_side = "A"
        result_code = "B_WIN"
        result_label = f"{player_b['player_name']} CHIẾN THẮNG"
        winner_uid = player_b["uid"]
        loser_uid = player_a["uid"]
    else:
        winner_side = "DRAW"
        loser_side = "NONE"
        result_code = "DRAW"
        result_label = "HÒA NHAU CÂN TÀI"
        winner_uid = ""
        loser_uid = player_a["uid"]

    # Round overtake target up to next clean 1,000 Hot (min 2,000 Hot matching DTH Hotlike)
    if hot_diff == 0:
        recommended_hot = 2000
    else:
        recommended_hot = max(2000, int(math.ceil((hot_diff + 1000) / 1000.0) * 1000))

    est_price, est_price_fmt = _estimate_hotlike_price(recommended_hot)
    total_hot = hot_a + hot_b
    share_a_pct = 50.0 if total_hot <= 0 else round((hot_a / total_hot) * 100.0, 1)
    share_b_pct = round(100.0 - share_a_pct, 1)

    cta_url = f"/?tab=lq&uid={urllib.parse.quote(loser_uid, safe='')}"
    if winner_side == "DRAW":
        headline = "Hai kiện tướng đang ngang tài ngang sức!"
        subtext = f"Chỉ cần bơm thêm {recommended_hot:,} Hot là bứt phá vượt lên dẫn đầu ngay."
    else:
        winner_name = player_a["player_name"] if winner_side == "A" else player_b["player_name"]
        loser_name = player_b["player_name"] if winner_side == "A" else player_a["player_name"]
        headline = f"{winner_name} đang dẫn trước {hot_diff:,} Độ Hot!"
        subtext = (
            f"Gợi ý cho {loser_name}: Bơm ngay gói {recommended_hot:,} Hot Lửa "
            f"(ước tính ~{est_price_fmt}) để lật kèo vượt mặt đối thủ."
        )

    return {
        "result": result_code,
        "result_status": "OK",
        "result_label": result_label,
        "winner": winner_side,
        "winner_side": winner_side,
        "loser_side": loser_side,
        "winner_uid": winner_uid,
        "loser_uid": loser_uid,
        "hot_diff": hot_diff,
        "hot_known": True,
        "lookup_available": True,
        "share_a_pct": share_a_pct,
        "share_b_pct": share_b_pct,
        "headline": _sanitize_public_text(headline, 200),
        "subtext": _sanitize_public_text(subtext, 240),
        "recommended_package": {
            "service_key": "fire",
            "quantity": recommended_hot,
            "label": f"Gói Bơm +{recommended_hot:,} Hot Lửa",
            "estimated_price": est_price,
            "estimated_price_formatted": est_price_fmt,
            "target_uid": loser_uid,
        },
        "cta_label": "Bơm Lửa Vượt Mặt Đối Thủ Ngay",
        "cta_url": cta_url,
    }


# ==============================================================================
# 3. PUBLIC PAGES & API ROUTES
# ==============================================================================
@viral_tools_bp.route("/tao-ten-ki-tu-dac-biet-lien-quan", methods=["GET"])
def page_tool_lq_name():
    g._seo_edge_cacheable = True
    origin = _base_origin()
    canonical_url = f"{origin}/tao-ten-ki-tu-dac-biet-lien-quan"
    title = "Tạo Tên Kí Tự Đặc Biệt Liên Quân, Chữ Kiểu Bio & Tải Ảnh Bìa YouTube HD • DTHub"
    description = (
        "Công cụ miễn phí tạo tên kí tự đặc biệt Liên Quân Mobile chuẩn giới hạn 12 ký tự, "
        "tạo chữ kiểu Unicode cho Bio Locket/TikTok/IG và tải ảnh bìa HD YouTube siêu nhanh."
    )
    json_ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebApplication",
                "name": "Tạo Tên Kí Tự Đặc Biệt Liên Quân & Chữ Kiểu Bio DTHub",
                "url": canonical_url,
                "applicationCategory": "UtilitiesApplication",
                "operatingSystem": "All",
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "VND"},
                "description": description,
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Trang chủ", "item": origin},
                    {
                        "@type": "ListItem",
                        "position": 2,
                        "name": "Tạo Tên Kí Tự Đặc Biệt Liên Quân",
                        "item": canonical_url,
                    },
                ],
            },
        ],
    }
    return render_template(
        "tool_lq_name.html",
        page_title=title,
        meta_description=description,
        canonical_url=canonical_url,
        json_ld_str=_safe_json_ld(json_ld),
    )


@viral_tools_bp.route("/pk-do-hot-lien-quan", methods=["GET"])
def page_tool_lq_pk():
    origin = _base_origin()
    canonical_url = f"{origin}/pk-do-hot-lien-quan"
    title = "PK Độ Hot Liên Quân 1v1 — So Kè UID & Tải Thẻ Chiến Thắng HD • DTHub"
    description = (
        "Đấu trường PK Độ Hot Liên Quân 1v1 miễn phí: nhập 2 UID để so kè trực tiếp Độ Hot, "
        "tải ảnh Thẻ PK Thắng – Bại sắc nét chuẩn Feed 4:5 & Story 9:16 và bơm lửa vượt mặt đối thủ."
    )
    raw_a = str(request.args.get("uid_a") or "").strip()
    raw_b = str(request.args.get("uid_b") or "").strip()
    prefill_uid_a = raw_a if _UID_RE.fullmatch(raw_a) else ""
    prefill_uid_b = raw_b if _UID_RE.fullmatch(raw_b) else ""
    if not prefill_uid_a and not prefill_uid_b:
        g._seo_edge_cacheable = True

    json_ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebApplication",
                "name": "PK Độ Hot Liên Quân 1v1 DTHub",
                "url": canonical_url,
                "applicationCategory": "GameApplication",
                "operatingSystem": "All",
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "VND"},
                "description": description,
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Trang chủ", "item": origin},
                    {
                        "@type": "ListItem",
                        "position": 2,
                        "name": "PK Độ Hot Liên Quân 1v1",
                        "item": canonical_url,
                    },
                ],
            },
        ],
    }
    return render_template(
        "tool_lq_pk.html",
        page_title=title,
        meta_description=description,
        canonical_url=canonical_url,
        json_ld_str=_safe_json_ld(json_ld),
        prefill_uid_a=prefill_uid_a,
        prefill_uid_b=prefill_uid_b,
    )


@viral_tools_bp.route("/api/tools/youtube-thumbnail", methods=["POST"])
def api_youtube_thumbnail():
    data = _safe_json_body()
    raw_url = data.get("url") or data.get("video_url") or data.get("input") or ""
    if not isinstance(raw_url, str) or not raw_url.strip():
        return _no_store_json(
            {
                "ok": False,
                "success": False,
                "error": "Vui lòng dán liên kết video YouTube hoặc Shorts hợp lệ.",
            },
            400,
        )

    video_id = extract_youtube_video_id(raw_url)
    if not video_id:
        return _no_store_json(
            {
                "ok": False,
                "success": False,
                "error": "Liên kết YouTube không hợp lệ. Hỗ trợ watch?v=, youtu.be/, shorts/, embed/, live/.",
            },
            400,
        )

    return _no_store_json(build_youtube_thumbnails(video_id), 200)


@viral_tools_bp.route("/api/tools/lq-pk-compare", methods=["POST"])
def api_lq_pk_compare():
    client_ip = _get_client_ip()
    if not _check_pk_rate_limit(client_ip):
        return _no_store_json(
            {
                "ok": False,
                "success": False,
                "error": "Bạn đang so kè quá nhanh, vui lòng chờ vài giây rồi thử lại.",
            },
            429,
        )

    data = _safe_json_body()
    uid_a = str(data.get("uid_a") or data.get("uid1") or "").strip()
    uid_b = str(data.get("uid_b") or data.get("uid2") or "").strip()
    mode = str(data.get("mode") or "fire").strip().lower()
    if mode not in ("fire", "moment"):
        mode = "fire"

    if not _UID_RE.fullmatch(uid_a):
        return _no_store_json(
            {
                "ok": False,
                "success": False,
                "error": "UID Người chơi A không hợp lệ (bắt buộc từ 9 đến 20 chữ số).",
            },
            400,
        )
    if not _UID_RE.fullmatch(uid_b):
        return _no_store_json(
            {
                "ok": False,
                "success": False,
                "error": "UID Người chơi B không hợp lệ (bắt buộc từ 9 đến 20 chữ số).",
            },
            400,
        )
    if uid_a == uid_b:
        return _no_store_json(
            {
                "ok": False,
                "success": False,
                "error": "Hai UID không được trùng nhau — vui lòng nhập 2 UID khác nhau để PK!",
            },
            400,
        )

    def _safe_lookup(target_uid: str) -> dict:
        try:
            res = lookup_lq_uid_profile(target_uid, mode=mode)
            return res if isinstance(res, dict) else {"ok": False}
        except Exception:
            return {"ok": False}

    raw_a: dict = {"ok": False}
    raw_b: dict = {"ok": False}
    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_a = pool.submit(_safe_lookup, uid_a)
        fut_b = pool.submit(_safe_lookup, uid_b)
        try:
            raw_a = fut_a.result(timeout=_PK_LOOKUP_TIMEOUT_SEC)
        except (FuturesTimeoutError, Exception):
            raw_a = {"ok": False}
        try:
            raw_b = fut_b.result(timeout=_PK_LOOKUP_TIMEOUT_SEC)
        except (FuturesTimeoutError, Exception):
            raw_b = {"ok": False}

    player_a = _normalize_pk_player(uid_a, raw_a)
    player_b = _normalize_pk_player(uid_b, raw_b)

    if player_a.get("not_found") or player_b.get("not_found"):
        missing = []
        if player_a.get("not_found"):
            missing.append(f"UID A ({uid_a})")
        if player_b.get("not_found"):
            missing.append(f"UID B ({uid_b})")
        return _no_store_json(
            {
                "ok": False,
                "success": False,
                "not_found": True,
                "error": f"Không tìm thấy nhân vật Liên Quân cho {' và '.join(missing)}. Vui lòng kiểm tra lại UID!",
            },
            404,
        )

    verdict = compute_lq_pk_verdict(player_a, player_b)
    return _no_store_json(
        {
            "ok": True,
            "success": True,
            "mode": mode,
            "player_a": player_a,
            "player_b": player_b,
            "verdict": verdict,
            "lookup_available": verdict["lookup_available"],
            "hot_known": verdict["hot_known"],
            "result_status": verdict["result_status"],
            "winner": verdict["winner"],
            "winner_side": verdict["winner_side"],
            "loser_side": verdict["loser_side"],
            "hot_diff": verdict["hot_diff"],
            "message": verdict.get("message") or verdict.get("subtext", ""),
            "recommended_package": verdict["recommended_package"],
            "cta_url": verdict["cta_url"],
            "cta_label": verdict["cta_label"],
        },
        200,
    )
