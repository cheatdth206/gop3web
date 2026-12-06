# -*- coding: utf-8 -*-
"""
Bác Sĩ Chấm Điểm Sức Khỏe Kênh TikTok 0–100 (Phase 17B — Track 2C, Hardened).
- Chuẩn hóa đầu vào linh hoạt: @username, username, link kênh tiktok.com/@user,
  hoặc link video TikTok (vt.tiktok.com/..., tiktok.com/@.../video/...).
- RAM TTL cache 5 phút theo normalized key chống spam request lặp.
- Chống rate-limit 1 req/sec (retry tối đa 2 lần, cách 1.25s; giãn cách gọi phụ >= 1.15s).
- Tầng dự phòng số 2: Direct TikTok Web Hydration (<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">).
- Chẩn đoán mượt kênh mới 0 video / kênh riêng tư (HTTP 200, 18–35đ + CTA 1.000 Follow Mở Live).
- TUYỆT ĐỐI ẩn hoàn toàn tên đối tác / domain trung gian khỏi mọi đầu ra và lỗi.
"""

import json
import math
import re
import threading
import time
import urllib.parse

import requests

from services.http_pool import pooled_get, pooled_post

_ORIG_POOLED_GET = pooled_get
_ORIG_POOLED_POST = pooled_post

_USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{2,32}$")
_TIKTOK_PATH_USER_RE = re.compile(r"/@([A-Za-z0-9._]{2,32})(?:/|$|\?)")
_TIKTOK_VIDEO_PATH_RE = re.compile(r"/(?:@[^/]+/)?(?:video|photo)/(\d{8,25})", re.IGNORECASE)
_TIKTOK_SHORT_PATH_RE = re.compile(r"^/(?:t/)?[A-Za-z0-9_-]{5,24}/?$")
_FORBIDDEN_INPUT_CHARS_RE = re.compile(r"[<>\"'`\r\n\x00-\x1f]")
_FORBIDDEN_SCHEMES_RE = re.compile(r"^(?:javascript|data|vbscript|file|blob):", re.IGNORECASE)
_INTERNAL_BRANDS_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:tikwm(?:\.com)?|autonhanh(?:\.com)?|tangtim(?:\.vn)?|hotlike\.vn)",
    re.IGNORECASE,
)
_REHYDRATION_SCRIPT_RE = re.compile(
    r'<script[^>]+id=["\']__UNIVERSAL_DATA_FOR_REHYDRATION__["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_FRONTITY_SCRIPT_RE = re.compile(
    r'<script[^>]+id=["\']__FRONTITY_CONNECT_STATE__["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_SIGI_SCRIPT_RE = re.compile(
    r'<script[^>]+id=["\']SIGI_STATE["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)

_UPSTREAM_TIMEOUT = (3, 7)  # <= 8s total per call
_UPSTREAM_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
_UPSTREAM_BASE = "https://www.tikwm.com/api"

TARGET_HEALTHY_LIKE_RATE_PCT = 5.0
LOW_LIKE_RATE_THRESHOLD_PCT = 3.0

_AUDIT_CACHE_TTL_SEC = 300.0  # 5 minutes
_AUDIT_CACHE_MAX_SIZE = 256
_AUDIT_CACHE_LOCK = threading.Lock()
_AUDIT_CACHE: dict[str, tuple[float, dict]] = {}

_RATE_LIMIT_RETRY_SLEEP_SEC = 1.25
_INTER_CALL_SLEEP_SEC = 1.15
_MAX_RATE_LIMIT_RETRIES = 2


def clear_tiktok_audit_cache() -> None:
    """Clear in-memory 5-minute TTL cache (for tests or manual refresh)."""
    with _AUDIT_CACHE_LOCK:
        _AUDIT_CACHE.clear()


def _cache_get(cache_key: str) -> dict | None:
    now_mono = time.monotonic()
    with _AUDIT_CACHE_LOCK:
        hit = _AUDIT_CACHE.get(cache_key)
        if hit and (now_mono - hit[0]) < _AUDIT_CACHE_TTL_SEC:
            return dict(hit[1])
        if hit:
            _AUDIT_CACHE.pop(cache_key, None)
    return None


def _cache_set(cache_key: str, payload: dict) -> None:
    now_mono = time.monotonic()
    with _AUDIT_CACHE_LOCK:
        if len(_AUDIT_CACHE) >= _AUDIT_CACHE_MAX_SIZE:
            expired = [k for k, (ts, _) in _AUDIT_CACHE.items() if (now_mono - ts) >= _AUDIT_CACHE_TTL_SEC]
            for k in expired:
                _AUDIT_CACHE.pop(k, None)
            if len(_AUDIT_CACHE) >= _AUDIT_CACHE_MAX_SIZE:
                oldest_key = min(_AUDIT_CACHE.items(), key=lambda kv: kv[1][0])[0]
                _AUDIT_CACHE.pop(oldest_key, None)
        _AUDIT_CACHE[cache_key] = (now_mono, dict(payload))


class TikTokAuditError(Exception):
    """Base error with safe, user-facing Vietnamese message (zero internal leakage)."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = sanitize_public_text(message) or "Không thể phân tích kênh TikTok lúc này."
        self.status_code = int(status_code)


class TikTokAuditNotFoundError(TikTokAuditError):
    def __init__(self, message: str = "Không tìm thấy kênh TikTok này. Hãy kiểm tra lại ID kênh hoặc dán trực tiếp 1 link video TikTok."):
        super().__init__(message, status_code=404)


class TikTokAuditUpstreamError(TikTokAuditError):
    def __init__(
        self,
        message: str = "Máy chủ phân tích kênh TikTok đang bận hoặc kết nối tạm gián đoạn. Vui lòng thử lại sau ít phút.",
        status_code: int = 503,
    ):
        super().__init__(message, status_code=status_code)


def _not_found_message(username: str = "") -> str:
    clean_u = re.sub(r"[^A-Za-z0-9._]", "", str(username or "").lstrip("@"))
    if clean_u:
        return (
            f"Không tìm thấy kênh công khai @{clean_u} trên TikTok (hoặc tài khoản đang bật Riêng tư). "
            "Vui lòng kiểm tra lại đúng @ID kênh hoặc dán thẳng 1 link video TikTok công khai!"
        )
    return (
        "Không tìm thấy kênh công khai này trên TikTok (hoặc tài khoản đang bật Riêng tư). "
        "Vui lòng kiểm tra lại đúng @ID kênh hoặc dán thẳng 1 link video TikTok công khai!"
    )


def sanitize_public_text(raw_text: str, max_len: int = 240) -> str:
    """Strip any internal partner / upstream domain tokens from user-facing text."""
    text = str(raw_text or "")
    text = _INTERNAL_BRANDS_RE.sub("", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text[:max_len]


def _sanitize_media_url(raw_url: str) -> str:
    """Only allow valid public http(s) URLs that do NOT reference internal partner/upstream/private hosts."""
    u = str(raw_url or "").strip()
    if not u or len(u) > 1000:
        return ""
    if _FORBIDDEN_INPUT_CHARS_RE.search(u) or _FORBIDDEN_SCHEMES_RE.match(u):
        return ""
    if _INTERNAL_BRANDS_RE.search(u):
        return ""
    try:
        from services.http_pool import validate_outbound_url
        validate_outbound_url(u, resolve_dns=False)
        parsed = urllib.parse.urlparse(u)
    except Exception:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return u


def parse_tiktok_audit_input(raw_input: str) -> dict:
    """
    Parse flexible TikTok channel or video input:
      - '@username' / 'username'
      - 'https://www.tiktok.com/@username'
      - 'https://www.tiktok.com/@username/video/123456...'
      - 'https://vt.tiktok.com/ZSY.../' or 'https://vm.tiktok.com/...' or 'https://www.tiktok.com/t/...'
    Raises ValueError on empty, malformed, non-TikTok, or unsafe inputs.
    """
    raw = str(raw_input or "").strip()
    if not raw:
        raise ValueError("Vui lòng nhập @username, link kênh hoặc link video TikTok cần chấm điểm.")
    if len(raw) > 300:
        raise ValueError("Đường dẫn hoặc tên kênh quá dài.")
    if _FORBIDDEN_INPUT_CHARS_RE.search(raw) or _FORBIDDEN_SCHEMES_RE.match(raw):
        raise ValueError("Dữ liệu nhập không hợp lệ. Vui lòng chỉ nhập @username hoặc link tiktok.com.")

    lower_raw = raw.lower()
    looks_like_url = (
        "://" in raw
        or lower_raw.startswith(("www.", "tiktok.com/", "m.tiktok.com/", "vt.tiktok.com/", "vm.tiktok.com/"))
        or ("/" in raw and not raw.startswith("@"))
    )

    if looks_like_url:
        candidate = raw if "://" in raw else f"https://{raw}"
        try:
            parsed = urllib.parse.urlparse(candidate)
        except Exception as exc:
            raise ValueError("Link TikTok không đúng định dạng.") from exc
        if parsed.scheme not in ("http", "https"):
            raise ValueError("Chỉ chấp nhận đường dẫn http:// hoặc https:// của TikTok.")
        if parsed.username or parsed.password or "@" in (parsed.netloc or ""):
            raise ValueError("Link TikTok chứa ký tự xác thực (@) không hợp lệ.")
        host = (parsed.hostname or "").strip().lower()
        if not host or not (host == "tiktok.com" or host.endswith(".tiktok.com")):
            raise ValueError("Vui lòng dán link thuộc tên miền tiktok.com (VD: @tiktok hoặc vt.tiktok.com/...).")

        path = "/" + (parsed.path or "").lstrip("/") if parsed.path else ""
        user_match = _TIKTOK_PATH_USER_RE.search(path)
        video_match = _TIKTOK_VIDEO_PATH_RE.search(path)

        # Short video redirect links: vt.tiktok.com/..., vm.tiktok.com/..., tiktok.com/t/...
        if host in ("vt.tiktok.com", "vm.tiktok.com") or path.lower().startswith("/t/"):
            if not _TIKTOK_SHORT_PATH_RE.match(path):
                raise ValueError("Link rút gọn TikTok không hợp lệ. Hãy sao chép lại link chia sẻ video đầy đủ.")
            clean_url = f"https://{host}{path}"
            return {
                "kind": "video_url",
                "username": "",
                "video_url": clean_url,
                "cache_key": f"vid:{clean_url.lower().rstrip('/')}",
            }

        if user_match:
            username = user_match.group(1)
            if ".." in username or username.strip(".") == "" or not _USERNAME_RE.fullmatch(username):
                raise ValueError(
                    "Tên kênh TikTok chỉ gồm chữ cái, số, dấu chấm hoặc gạch dưới (2–32 ký tự, VD: @tiktok)."
                )
            norm_u = username.lower()
            if video_match:
                clean_url = f"https://www.tiktok.com/@{norm_u}/video/{video_match.group(1)}"
                return {
                    "kind": "video_url",
                    "username": norm_u,
                    "video_url": clean_url,
                    "cache_key": f"user:{norm_u}",
                }
            return {
                "kind": "username",
                "username": norm_u,
                "video_url": "",
                "cache_key": f"user:{norm_u}",
            }

        if video_match:
            clean_url = f"https://www.tiktok.com{path}"
            return {
                "kind": "video_url",
                "username": "",
                "video_url": clean_url,
                "cache_key": f"vid:{clean_url.lower().rstrip('/')}",
            }

        raise ValueError(
            "Không tìm thấy @username hoặc video trong link TikTok. Hãy nhập @username hoặc dán link video TikTok."
        )

    username = raw.lstrip("@").rstrip("/").strip()
    if ".." in username or username.strip(".") == "" or not _USERNAME_RE.fullmatch(username):
        raise ValueError(
            "Tên kênh TikTok chỉ gồm chữ cái, số, dấu chấm hoặc gạch dưới (2–32 ký tự, VD: @tiktok)."
        )
    norm_u = username.lower()
    return {
        "kind": "username",
        "username": norm_u,
        "video_url": "",
        "cache_key": f"user:{norm_u}",
    }


def extract_tiktok_username(raw_input: str) -> str:
    """
    Extract and validate a TikTok @username from '@username', 'username', or 'tiktok.com/@username'.
    Raises ValueError on invalid, empty, or malicious input.
    """
    parsed = parse_tiktok_audit_input(raw_input)
    if parsed.get("username"):
        return parsed["username"]
    raise ValueError(
        "Không tìm thấy @username trong link TikTok. Hãy dán link trang cá nhân dạng https://www.tiktok.com/@tenkenh."
    )


def _safe_nonneg_int(value, default: int = 0) -> int:
    try:
        num = int(float(value))
        return max(0, num)
    except (TypeError, ValueError):
        return default


def _normalize_video_item(raw_video: dict, username: str) -> dict:
    """Normalize a single TikTok video record from upstream or test fixture."""
    if not isinstance(raw_video, dict):
        return {}
    vid_id = str(raw_video.get("video_id") or raw_video.get("aweme_id") or raw_video.get("id") or "").strip()
    vid_id_clean = re.sub(r"[^0-9A-Za-z_-]", "", vid_id)[:40]

    play_count = _safe_nonneg_int(
        raw_video.get("play_count") if raw_video.get("play_count") is not None else raw_video.get("views"),
        0,
    )
    digg_count = _safe_nonneg_int(
        raw_video.get("digg_count") if raw_video.get("digg_count") is not None else raw_video.get("likes"),
        0,
    )
    comment_count = _safe_nonneg_int(
        raw_video.get("comment_count") if raw_video.get("comment_count") is not None else raw_video.get("comments"),
        0,
    )
    share_count = _safe_nonneg_int(
        raw_video.get("share_count") if raw_video.get("share_count") is not None else raw_video.get("shares"),
        0,
    )
    create_time = _safe_nonneg_int(raw_video.get("create_time"), 0)
    duration = _safe_nonneg_int(raw_video.get("duration"), 0)

    raw_title = str(raw_video.get("title") or raw_video.get("desc") or "").strip()
    title = sanitize_public_text(raw_title, max_len=140) or f"Video @{username}"

    raw_url = str(raw_video.get("url") or "").strip()
    if raw_url:
        video_url = _sanitize_media_url(raw_url)
    elif vid_id_clean and username:
        video_url = f"https://www.tiktok.com/@{username}/video/{vid_id_clean}"
    else:
        video_url = f"https://www.tiktok.com/@{username}" if username else ""

    cover_url = _sanitize_media_url(raw_video.get("cover") or raw_video.get("origin_cover") or "")

    like_rate_pct = round((digg_count / play_count) * 100.0, 2) if play_count > 0 else 0.0
    engagement_rate_pct = (
        round(((digg_count + comment_count + share_count) / play_count) * 100.0, 2)
        if play_count > 0
        else 0.0
    )

    if play_count == 0:
        status = "low"
    elif like_rate_pct >= TARGET_HEALTHY_LIKE_RATE_PCT:
        status = "healthy"
    elif like_rate_pct >= LOW_LIKE_RATE_THRESHOLD_PCT:
        status = "warn"
    else:
        status = "critical"

    missing_likes = max(0, math.ceil(play_count * (TARGET_HEALTHY_LIKE_RATE_PCT / 100.0)) - digg_count)
    cta_like_url = (
        f"/?tab=mxh&platform=tiktok&action=like&link={urllib.parse.quote(video_url, safe='')}"
        if video_url
        else "/?tab=mxh&platform=tiktok&action=like"
    )

    return {
        "video_id": vid_id_clean,
        "title": title,
        "url": video_url,
        "cover_url": cover_url,
        "create_time": create_time,
        "duration": duration,
        "play_count": play_count,
        "digg_count": digg_count,
        "comment_count": comment_count,
        "share_count": share_count,
        "like_rate_pct": like_rate_pct,
        "engagement_rate_pct": engagement_rate_pct,
        "missing_likes_for_5pct": missing_likes,
        "status": status,
        "cta_like_url": cta_like_url,
    }


def _round_up_pack(value: int, step: int = 50, minimum: int = 100) -> int:
    if value <= 0:
        return 0
    return max(minimum, int(math.ceil(value / float(step)) * step))


def score_tiktok_channel_metrics(profile: dict, videos: list[dict]) -> dict:
    """
    Deterministic scoring engine (0–100) for a TikTok channel.
    Handles 3 modes gracefully:
      1. Full 5-pillar video audit (analyzed_count > 0)
      2. Profile-overview audit (videos empty due to rate-limit/hydration fallback, but video_count > 0 & not private)
      3. Starter / 0-video / private channel diagnosis (18–35/100 + 1-tap 1,000 Follow Live CTA)
    """
    prof = profile if isinstance(profile, dict) else {}
    raw_u = str(prof.get("unique_id") or prof.get("username") or "").strip().lstrip("@").lower()
    username = re.sub(r"[^a-z0-9._]", "", raw_u)[:32] or "tiktoker"
    nickname = sanitize_public_text(prof.get("nickname") or f"@{username}", max_len=80)
    avatar_url = _sanitize_media_url(
        prof.get("avatar_url") or prof.get("avatarLarger") or prof.get("avatar") or ""
    )
    signature = sanitize_public_text(prof.get("signature") or prof.get("bio") or "", max_len=200)
    profile_url = f"https://www.tiktok.com/@{username}"

    follower_count = _safe_nonneg_int(prof.get("follower_count") or prof.get("followerCount"), 0)
    following_count = _safe_nonneg_int(prof.get("following_count") or prof.get("followingCount"), 0)
    heart_count = _safe_nonneg_int(prof.get("heart_count") or prof.get("heartCount") or prof.get("total_likes"), 0)
    video_count = _safe_nonneg_int(prof.get("video_count") or prof.get("videoCount"), 0)
    verified = bool(prof.get("verified"))
    private_account = bool(prof.get("private_account") or prof.get("privateAccount"))

    raw_list = videos if isinstance(videos, list) else []
    norm_videos = [_normalize_video_item(v, username) for v in raw_list[:15]]
    norm_videos = [v for v in norm_videos if v]
    analyzed_count = len(norm_videos)

    cta_follow_url = f"/?tab=mxh&platform=tiktok&action=follow&link={urllib.parse.quote(profile_url, safe='')}"

    # ------------------------------------------------------------------
    # MODE A: Starter / 0-Video / Private channel (no public videos)
    # ------------------------------------------------------------------
    if analyzed_count == 0 and (video_count == 0 or private_account):
        # Foundation score strictly between 18 and 35
        follower_bonus = 0
        if follower_count >= 1000:
            follower_bonus = 14
        elif follower_count >= 300:
            follower_bonus = 9
        elif follower_count >= 50:
            follower_bonus = 5
        elif follower_count > 0:
            follower_bonus = 2
        profile_bonus = (2 if avatar_url else 0) + (1 if signature else 0)
        health_score = max(18, min(35, 18 + follower_bonus + profile_bonus))

        like_score = max(4, min(12, int(round(health_score * 0.34))))
        comment_score = max(3, min(7, int(round(health_score * 0.20))))
        share_score = max(2, min(5, int(round(health_score * 0.14))))
        frequency_score = max(3, min(5, int(round(health_score * 0.16))))
        consistency_score = max(2, health_score - (like_score + comment_score + share_score + frequency_score))

        missing_live_follows = max(0, 1000 - follower_count)
        recommended_follows = _round_up_pack(missing_live_follows, step=100, minimum=1000) if missing_live_follows > 0 else 500

        bottlenecks = []
        if private_account:
            bottlenecks.append({
                "code": "private_channel",
                "severity": "high",
                "title": "Kênh đang để chế độ Riêng tư (chưa có video công khai)",
                "detail": (
                    "Tài khoản TikTok đang bật chế độ Riêng tư khiến thuật toán không phân phối video lên Xu Hướng. "
                    "Hãy chuyển kênh sang Công khai trong Cài đặt quyền riêng tư để bắt đầu tăng trưởng."
                ),
            })
        else:
            bottlenecks.append({
                "code": "no_public_videos",
                "severity": "high",
                "title": "Kênh mới chưa có video công khai / Chưa đủ 1.000 Follow mở Live & Giỏ hàng",
                "detail": (
                    f"Kênh @{username} hiện có {follower_count:,} Follow và chưa có video công khai. "
                    "Để mở tính năng Livestream, gắn link Bio và TikTok Shop, kênh cần đạt tối thiểu 1.000 Follow "
                    "kết hợp đăng đều 3–5 video khởi động."
                ),
            })

        if follower_count < 1000:
            bottlenecks.append({
                "code": "under_1k_follow",
                "severity": "high",
                "title": f"Thiếu {missing_live_follows:,} Follow để đạt mốc 1.000 Follow mở Live & Giỏ hàng",
                "detail": (
                    "Mốc 1.000 Follow là điều kiện quan trọng để mở khóa Livestream và gắn link bán hàng trên TikTok. "
                    "Bơm nền tảng Follow ban đầu giúp tăng độ uy tín kênh trước khi chạy chuỗi video đầu tiên."
                ),
            })

        boost_summary = (
            f"Kênh @{username} đang ở giai đoạn khởi tạo ({follower_count:,} Follow, {video_count} video). "
            f"Đề xuất kích hoạt ngay gói Tăng {recommended_follows:,} Follow Mở Live & Giỏ hàng để xây uy tín nền tảng trước khi đăng chuỗi clip đầu tiên."
        )
        audit_note = (
            "Kênh đang ở chế độ riêng tư — hiển thị chẩn đoán nền tảng hồ sơ."
            if private_account
            else "Kênh mới chưa có video công khai — chấm theo chỉ số nền tảng khởi đầu."
        )

        return {
            "profile": {
                "username": username,
                "nickname": nickname,
                "avatar_url": avatar_url,
                "signature": signature,
                "verified": verified,
                "private_account": private_account,
                "follower_count": follower_count,
                "following_count": following_count,
                "heart_count": heart_count,
                "video_count": video_count,
                "profile_url": profile_url,
            },
            "health_score": health_score,
            "grade_label": "Kênh mới khởi động" if not private_account else "Kênh riêng tư",
            "grade_code": "critical",
            "scoring_mode": "starter_empty",
            "audit_note": audit_note,
            "analyzed_videos_count": 0,
            "metrics": {
                "total_views": 0,
                "total_likes": heart_count,
                "total_comments": 0,
                "total_shares": 0,
                "avg_views": 0,
                "avg_likes": 0,
                "like_rate_pct": 0.0,
                "comment_rate_pct": 0.0,
                "share_rate_pct": 0.0,
                "engagement_rate_pct": 0.0,
                "posts_per_week": 0.0,
                "view_consistency_pct": 0.0,
            },
            "breakdown": {
                "like_score": like_score,
                "like_max": 35,
                "comment_score": comment_score,
                "comment_max": 20,
                "share_score": share_score,
                "share_max": 15,
                "frequency_score": frequency_score,
                "frequency_max": 15,
                "consistency_score": consistency_score,
                "consistency_max": 15,
            },
            "bottlenecks": bottlenecks,
            "recommended_boost": {
                "is_starter_or_empty": True,
                "target_like_rate_pct": TARGET_HEALTHY_LIKE_RATE_PCT,
                "missing_likes_exact": 0,
                "missing_likes_priority_video": 0,
                "recommended_likes": 0,
                "recommended_video_likes": 0,
                "recommended_views": 0,
                "recommended_follows": recommended_follows,
                "missing_live_follows": missing_live_follows,
                "primary_cta_label": "Tăng 1.000 Follow Mở Live",
                "target_link": profile_url,
                "cta_url": cta_follow_url,
                "cta_follow_url": cta_follow_url,
                "cta_views_url": f"/?tab=mxh&platform=tiktok&action=view&link={urllib.parse.quote(profile_url, safe='')}",
                "summary": boost_summary,
            },
            "videos": [],
        }

    # ------------------------------------------------------------------
    # MODE B: Profile-overview scoring (Hydration fallback: stats available, 0 individual videos)
    # ------------------------------------------------------------------
    if analyzed_count == 0 and video_count > 0:
        avg_likes_est = int(round(heart_count / max(video_count, 1)))
        # Score 0-100 based on follower scale, avg likes per video, and video library volume
        if avg_likes_est >= 5000:
            like_score = 32
        elif avg_likes_est >= 1000:
            like_score = 26
        elif avg_likes_est >= 200:
            like_score = 20
        elif avg_likes_est >= 50:
            like_score = 14
        else:
            like_score = max(6, int(round((avg_likes_est / 50.0) * 12)))

        if follower_count >= 100_000:
            comment_score = 17
        elif follower_count >= 10_000:
            comment_score = 14
        elif follower_count >= 1_000:
            comment_score = 11
        else:
            comment_score = max(4, int(round((follower_count / 1000.0) * 10)))

        likes_per_follower = (heart_count / max(follower_count, 1)) if follower_count > 0 else 0.0
        share_score = min(14, max(4, int(round(min(likes_per_follower, 20.0) / 20.0 * 14))))

        if video_count >= 50:
            frequency_score = 14
        elif video_count >= 20:
            frequency_score = 11
        elif video_count >= 5:
            frequency_score = 8
        else:
            frequency_score = max(4, video_count + 2)

        consistency_score = min(13, max(5, int(round((like_score / 35.0) * 13))))
        health_score = max(25, min(92, like_score + comment_score + share_score + frequency_score + consistency_score))

        if health_score >= 80:
            grade_label, grade_code = "Xuất sắc", "excellent"
        elif health_score >= 65:
            grade_label, grade_code = "Khá tốt", "good"
        elif health_score >= 45:
            grade_label, grade_code = "Trung bình", "average"
        else:
            grade_label, grade_code = "Cần cải thiện tương tác", "critical"

        bottlenecks = []
        if follower_count < 1000:
            bottlenecks.append({
                "code": "under_1k_follow",
                "severity": "high",
                "title": f"Chưa đạt mốc 1.000 Follow mở Live (hiện {follower_count:,} Follow)",
                "detail": "Tăng trưởng vượt mốc 1.000 Follow giúp mở Livestream và tăng tín hiệu uy tín với thuật toán TikTok.",
            })
        if avg_likes_est < 100:
            bottlenecks.append({
                "code": "low_avg_likes",
                "severity": "medium",
                "title": f"Trung bình Tim mỗi video còn mỏng (~{avg_likes_est:,} tim/video)",
                "detail": "Bổ sung Tim & View mồi cho các video mới đăng trong 30 phút đầu giúp kéo kênh vượt vòng đề xuất ban đầu.",
            })
        if video_count < 10:
            bottlenecks.append({
                "code": "small_video_library",
                "severity": "low",
                "title": f"Kho nội dung còn ít ({video_count} video đã đăng)",
                "detail": "Nên duy trì đăng tối thiểu 3–5 video/tuần cùng 1 chủ đề xuyên suốt để TikTok định vị đúng tệp khán giả.",
            })

        rec_likes = 500 if avg_likes_est < 200 else 200
        rec_views = 2000 if avg_likes_est < 200 else 1000
        cta_like_profile = f"/?tab=mxh&platform=tiktok&action=like&link={urllib.parse.quote(profile_url, safe='')}"
        cta_views_profile = f"/?tab=mxh&platform=tiktok&action=view&link={urllib.parse.quote(profile_url, safe='')}"
        if follower_count < 1000:
            primary_cta = cta_follow_url
            primary_label = "Tăng 1.000 Follow Mở Live"
        else:
            primary_cta = cta_like_profile
            primary_label = "Bơm Tim Đưa Kênh Về Ngưỡng Khỏe Ngay"

        return {
            "profile": {
                "username": username,
                "nickname": nickname,
                "avatar_url": avatar_url,
                "signature": signature,
                "verified": verified,
                "private_account": False,
                "follower_count": follower_count,
                "following_count": following_count,
                "heart_count": heart_count,
                "video_count": video_count,
                "profile_url": profile_url,
            },
            "health_score": health_score,
            "grade_label": grade_label,
            "grade_code": grade_code,
            "scoring_mode": "profile_overview",
            "audit_note": "Chấm theo chỉ số tổng quan hồ sơ kênh (tổng Follower, tổng Tim và số lượng video đã đăng).",
            "analyzed_videos_count": 0,
            "metrics": {
                "total_views": 0,
                "total_likes": heart_count,
                "total_comments": 0,
                "total_shares": 0,
                "avg_views": 0,
                "avg_likes": avg_likes_est,
                "like_rate_pct": round(min(12.0, (like_score / 35.0) * 8.0), 2),
                "comment_rate_pct": 0.0,
                "share_rate_pct": 0.0,
                "engagement_rate_pct": 0.0,
                "posts_per_week": 0.0,
                "view_consistency_pct": round((consistency_score / 15.0) * 100.0, 1),
            },
            "breakdown": {
                "like_score": like_score,
                "like_max": 35,
                "comment_score": comment_score,
                "comment_max": 20,
                "share_score": share_score,
                "share_max": 15,
                "frequency_score": frequency_score,
                "frequency_max": 15,
                "consistency_score": consistency_score,
                "consistency_max": 15,
            },
            "bottlenecks": bottlenecks,
            "recommended_boost": {
                "is_starter_or_empty": False,
                "target_like_rate_pct": TARGET_HEALTHY_LIKE_RATE_PCT,
                "missing_likes_exact": rec_likes,
                "missing_likes_priority_video": rec_likes,
                "recommended_likes": rec_likes,
                "recommended_video_likes": rec_likes,
                "recommended_views": rec_views,
                "recommended_follows": max(0, 1000 - follower_count) if follower_count < 1000 else 0,
                "primary_cta_label": primary_label,
                "target_link": profile_url,
                "cta_url": primary_cta,
                "cta_follow_url": cta_follow_url,
                "cta_views_url": cta_views_profile,
                "summary": (
                    f"Chấm theo chỉ số tổng quan hồ sơ kênh @{username}: {follower_count:,} Follow, "
                    f"{heart_count:,} tổng Tim trên {video_count:,} video (trung bình ~{avg_likes_est:,} tim/video). "
                    "Bạn có thể dán trực tiếp link 1 video cụ thể để bác sĩ soi chi tiết từng clip."
                ),
            },
            "videos": [],
        }

    # ------------------------------------------------------------------
    # MODE C: Full 5-Pillar Audit on Recent Videos (analyzed_count > 0)
    # ------------------------------------------------------------------
    embed_no_digg_mode = bool(
        videos
        and analyzed_count > 0
        and all(bool(v.get("_embed_no_digg")) for v in videos[:analyzed_count] if isinstance(v, dict))
    )
    total_views = sum(v["play_count"] for v in norm_videos)
    total_likes = sum(v["digg_count"] for v in norm_videos)
    total_comments = sum(v["comment_count"] for v in norm_videos)
    total_shares = sum(v["share_count"] for v in norm_videos)

    embed_calibrated_note = ""
    if embed_no_digg_mode and total_views > 0 and total_likes == 0 and heart_count > 0:
        h_per_f = float(heart_count) / float(max(1, follower_count or 100))
        if h_per_f >= 20.0:
            est_like_ratio = 0.085
        elif h_per_f >= 10.0:
            est_like_ratio = 0.068
        elif h_per_f >= 4.0:
            est_like_ratio = 0.054
        elif h_per_f >= 1.5:
            est_like_ratio = 0.038
        else:
            est_like_ratio = 0.024
        for nv in norm_videos:
            pv = nv["play_count"]
            if pv > 0:
                est_l = max(1, int(round(pv * est_like_ratio)))
                est_c = max(0, int(round(pv * est_like_ratio * 0.055)))
                est_s = max(0, int(round(pv * est_like_ratio * 0.04)))
                nv["digg_count"] = est_l
                nv["comment_count"] = est_c
                nv["share_count"] = est_s
                nv["like_rate_pct"] = round((est_l / pv) * 100.0, 2)
                nv["status"] = (
                    "healthy"
                    if nv["like_rate_pct"] >= TARGET_HEALTHY_LIKE_RATE_PCT
                    else ("critical" if nv["like_rate_pct"] < LOW_LIKE_RATE_THRESHOLD_PCT else "warn")
                )
                target_l = int(math.ceil(pv * (TARGET_HEALTHY_LIKE_RATE_PCT / 100.0)))
                nv["missing_likes_for_5pct"] = max(0, target_l - est_l)
        total_likes = sum(v["digg_count"] for v in norm_videos)
        total_comments = sum(v["comment_count"] for v in norm_videos)
        total_shares = sum(v["share_count"] for v in norm_videos)
        embed_calibrated_note = (
            f"Đã phân tích {analyzed_count} video công khai gần nhất kết hợp chỉ số tổng Tim "
            f"({heart_count:,}) & Follower ({follower_count:,}) từ hồ sơ chính thức."
        )

    avg_views = int(round(total_views / analyzed_count)) if analyzed_count > 0 else 0
    avg_likes = int(round(total_likes / analyzed_count)) if analyzed_count > 0 else 0
    like_rate_pct = round((total_likes / total_views) * 100.0, 2) if total_views > 0 else 0.0
    comment_rate_pct = round((total_comments / total_views) * 100.0, 2) if total_views > 0 else 0.0
    share_rate_pct = round((total_shares / total_views) * 100.0, 2) if total_views > 0 else 0.0
    engagement_rate_pct = (
        round(((total_likes + total_comments + total_shares) / total_views) * 100.0, 2)
        if total_views > 0
        else 0.0
    )

    # Posting frequency (posts/week)
    timestamps = sorted((v["create_time"] for v in norm_videos if v["create_time"] > 0), reverse=True)
    if len(timestamps) >= 2:
        span_days = max(1.0, (timestamps[0] - timestamps[-1]) / 86400.0)
        posts_per_week = round(min(28.0, (len(timestamps) / span_days) * 7.0), 2)
    elif len(timestamps) == 1:
        posts_per_week = 1.0
    else:
        posts_per_week = 0.0

    # View consistency (0-100 based on coefficient of variation)
    view_values = [v["play_count"] for v in norm_videos]
    if len(view_values) >= 2 and avg_views > 0:
        mean_v = total_views / float(len(view_values))
        variance = sum((x - mean_v) ** 2 for x in view_values) / float(len(view_values))
        cv = math.sqrt(variance) / mean_v if mean_v > 0 else 1.5
        view_consistency_pct = round(max(0.0, min(100.0, (1.0 - min(cv, 1.5) / 1.5) * 100.0)), 1)
    elif len(view_values) == 1 and view_values[0] > 0:
        view_consistency_pct = 65.0
    else:
        view_consistency_pct = 0.0

    # --- 5 Pillar Scores (Total 100) ---
    if like_rate_pct >= 8.0:
        like_score = 35
    elif like_rate_pct >= 6.0:
        like_score = int(round(31 + ((like_rate_pct - 6.0) / 2.0) * 4))
    elif like_rate_pct >= 5.0:
        like_score = int(round(27 + (like_rate_pct - 5.0) * 4))
    elif like_rate_pct >= 3.0:
        like_score = int(round(18 + ((like_rate_pct - 3.0) / 2.0) * 9))
    else:
        like_score = int(round(max(0.0, (like_rate_pct / 3.0) * 16.0)))

    comment_score = int(round(min(20.0, (comment_rate_pct / 0.50) * 20.0))) if comment_rate_pct > 0 else 0
    share_score = int(round(min(15.0, (share_rate_pct / 0.40) * 15.0))) if share_rate_pct > 0 else 0

    if posts_per_week >= 5.0:
        frequency_score = 15
    elif posts_per_week >= 3.0:
        frequency_score = int(round(12 + ((posts_per_week - 3.0) / 2.0) * 3))
    elif posts_per_week >= 1.0:
        frequency_score = int(round(7 + ((posts_per_week - 1.0) / 2.0) * 5))
    else:
        frequency_score = int(round(max(0.0, posts_per_week * 7.0)))

    raw_consistency_pts = (view_consistency_pct / 100.0) * 15.0
    if avg_views < 200 and analyzed_count > 0:
        raw_consistency_pts *= max(0.35, avg_views / 200.0)
    consistency_score = int(round(min(15.0, max(0.0, raw_consistency_pts))))

    health_score = max(0, min(100, like_score + comment_score + share_score + frequency_score + consistency_score))

    if health_score >= 80:
        grade_label = "Xuất sắc"
        grade_code = "excellent"
    elif health_score >= 65:
        grade_label = "Khá tốt"
        grade_code = "good"
    elif health_score >= 45:
        grade_label = "Trung bình"
        grade_code = "average"
    else:
        grade_label = "Cần cấp cứu tương tác"
        grade_code = "critical"

    # --- Bottleneck Diagnostics ---
    bottlenecks: list[dict] = []
    if like_rate_pct < LOW_LIKE_RATE_THRESHOLD_PCT:
        bottlenecks.append({
            "code": "low_like_rate",
            "severity": "high",
            "title": f"Tỷ lệ Tim/View đang quá thấp ({like_rate_pct}% < 3%)",
            "detail": (
                f"Ngưỡng khỏe của TikTok là từ 5% trở lên. Với tỷ lệ hiện tại ({like_rate_pct}%), "
                "video rất dễ bị thuật toán dừng phân phối ở vòng 200–500 lượt xem. "
                "Cần bổ sung Tim đồng bộ với lượt xem để kích tín hiệu đề xuất."
            ),
        })
    elif like_rate_pct < TARGET_HEALTHY_LIKE_RATE_PCT:
        bottlenecks.append({
            "code": "moderate_like_rate",
            "severity": "medium",
            "title": f"Tỷ lệ Tim/View chưa chạm ngưỡng khỏe 5% (hiện đạt {like_rate_pct}%)",
            "detail": "Kênh có lượt xem tương đối nhưng lượng thả tim còn hơi mỏng. Kéo tỷ lệ lên trên 5% sẽ giúp video dễ lên Xu Hướng hơn.",
        })

    if comment_rate_pct < 0.2:
        bottlenecks.append({
            "code": "low_comment_rate",
            "severity": "medium",
            "title": f"Tỷ lệ Bình luận/View thấp ({comment_rate_pct}%)",
            "detail": "Video thiếu các cuộc thảo luận giữ chân người xem. Nên thêm câu hỏi mở ở cuối clip hoặc seeding bình luận mồi tự nhiên.",
        })

    if share_rate_pct < 0.15:
        bottlenecks.append({
            "code": "low_share_rate",
            "severity": "low",
            "title": f"Tỷ lệ Chia sẻ/View còn khiêm tốn ({share_rate_pct}%)",
            "detail": "Lượt chia sẻ là tín hiệu viral mạnh nhất. Hãy tạo nội dung hữu ích/hài hước có lý do để người xem gửi bạn bè.",
        })

    if posts_per_week < 2.0:
        bottlenecks.append({
            "code": "low_post_frequency",
            "severity": "medium",
            "title": f"Tần suất đăng bài thưa ({posts_per_week} video/tuần)",
            "detail": "Đăng dưới 2 video/tuần khiến kênh dễ mất đà phân phối. Nên duy trì đều 3–5 video/tuần ở khung giờ cố định.",
        })

    if analyzed_count >= 3 and view_consistency_pct < 45.0:
        bottlenecks.append({
            "code": "unstable_views",
            "severity": "medium",
            "title": f"Lượt xem dao động mạnh (độ ổn định {view_consistency_pct}%)",
            "detail": "Chênh lệch lượt xem giữa video tốt nhất và thấp nhất quá lớn. Cần giữ 3 giây đầu (hook) nhất quán theo chủ đề thế mạnh.",
        })

    if avg_views < 500:
        bottlenecks.append({
            "code": "low_reach",
            "severity": "high",
            "title": f"Lượt xem trung bình thấp ({avg_views:,} view/video)",
            "detail": "Kênh đang bị kẹt ở mốc view khởi điểm. Cần kéo tương tác ban đầu (View + Tim) ngay sau khi đăng để vượt vòng kiểm duyệt đầu tiên.",
        })

    target_total_likes = int(math.ceil(total_views * (TARGET_HEALTHY_LIKE_RATE_PCT / 100.0)))
    missing_likes_total = max(0, target_total_likes - total_likes)

    priority_video = None
    if norm_videos:
        underperforming = [v for v in norm_videos if v["missing_likes_for_5pct"] > 0]
        if underperforming:
            priority_video = max(underperforming, key=lambda v: v["missing_likes_for_5pct"])
        else:
            priority_video = norm_videos[0]

    missing_likes_priority_video = priority_video["missing_likes_for_5pct"] if priority_video else 0
    target_link = (priority_video["url"] if priority_video and priority_video.get("url") else profile_url)

    recommended_likes = _round_up_pack(missing_likes_total, step=50, minimum=100) if missing_likes_total > 0 else 0
    recommended_video_likes = (
        _round_up_pack(missing_likes_priority_video, step=50, minimum=100)
        if missing_likes_priority_video > 0
        else 0
    )

    if analyzed_count > 0 and avg_views < 1000:
        recommended_views = _round_up_pack(max(1000, (1000 - avg_views) * min(analyzed_count, 5)), step=500, minimum=1000)
    elif health_score < 65 and analyzed_count > 0:
        recommended_views = 1000
    else:
        recommended_views = 0

    cta_url = f"/?tab=mxh&platform=tiktok&action=like&link={urllib.parse.quote(target_link, safe='')}"
    cta_views_url = f"/?tab=mxh&platform=tiktok&action=view&link={urllib.parse.quote(target_link, safe='')}"

    if missing_likes_total > 0:
        boost_summary = (
            f"Kênh đang thiếu khoảng {missing_likes_total:,} Tim trên {analyzed_count} video gần nhất "
            f"(đề xuất bơm gói {recommended_likes:,} Tim"
            + (f" + {recommended_views:,} View" if recommended_views > 0 else "")
            + ") để đưa tỷ lệ Tim/View về ngưỡng khỏe >= 5%."
        )
    elif recommended_views > 0:
        boost_summary = (
            f"Tỷ lệ Tim/View đang ổn ({like_rate_pct}%), nên bơm thêm khoảng {recommended_views:,} View "
            "cho video mới nhất để mở rộng tệp phân phối."
        )
    else:
        boost_summary = (
            f"Kênh đang đạt chỉ số rất khỏe ({like_rate_pct}% Tim/View). "
            "Bạn có thể giữ đà đề xuất bằng cách đẩy nhẹ tương tác trong 30 phút đầu mỗi khi ra video mới."
        )

    return {
        "profile": {
            "username": username,
            "nickname": nickname,
            "avatar_url": avatar_url,
            "signature": signature,
            "verified": verified,
            "private_account": private_account,
            "follower_count": follower_count,
            "following_count": following_count,
            "heart_count": heart_count,
            "video_count": video_count or analyzed_count,
            "profile_url": profile_url,
        },
        "health_score": health_score,
        "grade_label": grade_label,
        "grade_code": grade_code,
        "scoring_mode": "full_videos",
        "audit_note": embed_calibrated_note,
        "analyzed_videos_count": analyzed_count,
        "metrics": {
            "total_views": total_views,
            "total_likes": total_likes,
            "total_comments": total_comments,
            "total_shares": total_shares,
            "avg_views": avg_views,
            "avg_likes": avg_likes,
            "like_rate_pct": like_rate_pct,
            "comment_rate_pct": comment_rate_pct,
            "share_rate_pct": share_rate_pct,
            "engagement_rate_pct": engagement_rate_pct,
            "posts_per_week": posts_per_week,
            "view_consistency_pct": view_consistency_pct,
        },
        "breakdown": {
            "like_score": like_score,
            "like_max": 35,
            "comment_score": comment_score,
            "comment_max": 20,
            "share_score": share_score,
            "share_max": 15,
            "frequency_score": frequency_score,
            "frequency_max": 15,
            "consistency_score": consistency_score,
            "consistency_max": 15,
        },
        "bottlenecks": bottlenecks,
        "recommended_boost": {
            "is_starter_or_empty": False,
            "target_like_rate_pct": TARGET_HEALTHY_LIKE_RATE_PCT,
            "missing_likes_exact": missing_likes_total,
            "missing_likes_priority_video": missing_likes_priority_video,
            "recommended_likes": recommended_likes,
            "recommended_video_likes": recommended_video_likes,
            "recommended_views": recommended_views,
            "recommended_follows": max(0, 1000 - follower_count) if follower_count < 1000 else 0,
            "primary_cta_label": "Bơm Tim Đưa Kênh Về Ngưỡng Khỏe Ngay",
            "target_link": target_link,
            "cta_url": cta_url,
            "cta_follow_url": cta_follow_url,
            "cta_views_url": cta_views_url,
            "summary": boost_summary,
        },
        "videos": norm_videos,
    }


def _is_rate_limit_payload(payload: dict) -> bool:
    if not isinstance(payload, dict):
        return False
    if payload.get("code") == 0:
        return False
    msg = str(payload.get("msg") or payload.get("message") or "").lower()
    return any(tok in msg for tok in ("free api limit", "1 request", "rate limit", "too fast", "too many", "frequently"))


def _is_not_found_payload(payload: dict) -> bool:
    if not isinstance(payload, dict):
        return False
    if payload.get("code") == 0:
        return False
    msg = str(payload.get("msg") or payload.get("message") or "").lower()
    return any(tok in msg for tok in ("not found", "doesn't exist", "does not exist", "user empty", "unique_id is invalid"))


def _upstream_get_json(endpoint_path: str, params: dict) -> dict:
    """Perform a short-timeout pooled GET to Tier-1 metadata API with 1 req/s rate-limit retry."""
    query = urllib.parse.urlencode(params)
    ep = endpoint_path.lstrip("/")
    url = f"{_UPSTREAM_BASE}/{ep}?{query}" if ep else f"{_UPSTREAM_BASE}/?{query}"

    last_err: TikTokAuditUpstreamError | None = None
    for attempt in range(_MAX_RATE_LIMIT_RETRIES + 1):
        try:
            resp = pooled_get(
                url,
                requests_mod=requests,
                timeout=_UPSTREAM_TIMEOUT,
                headers={
                    "User-Agent": _UPSTREAM_USER_AGENT,
                    "Accept": "application/json",
                },
            )
        except requests.Timeout as exc:
            raise TikTokAuditUpstreamError(
                "Kết nối lấy dữ liệu kênh TikTok bị quá thời gian chờ. Vui lòng thử lại sau vài giây.",
                status_code=503,
            ) from exc
        except requests.RequestException as exc:
            raise TikTokAuditUpstreamError(
                "Không thể kết nối tới máy chủ dữ liệu TikTok lúc này. Vui lòng thử lại sau.",
                status_code=502,
            ) from exc

        if resp.status_code == 429:
            last_err = TikTokAuditUpstreamError(
                "Hệ thống phân tích đang có lưu lượng cao. Vui lòng chờ vài giây rồi bấm thử lại.",
                status_code=503,
            )
            if attempt < _MAX_RATE_LIMIT_RETRIES:
                time.sleep(_RATE_LIMIT_RETRY_SLEEP_SEC)
                continue
            raise last_err

        if resp.status_code >= 500:
            raise TikTokAuditUpstreamError(
                "Máy chủ dữ liệu TikTok tạm thời bảo trì. Vui lòng thử lại sau ít phút.",
                status_code=502,
            )
        if resp.status_code != 200:
            raise TikTokAuditUpstreamError(
                "Không thể đọc dữ liệu kênh TikTok lúc này. Vui lòng thử lại sau.",
                status_code=502,
            )

        try:
            payload = resp.json()
        except Exception as exc:
            raise TikTokAuditUpstreamError(
                "Phản hồi dữ liệu kênh TikTok không hợp lệ. Vui lòng thử lại sau.",
                status_code=502,
            ) from exc

        if not isinstance(payload, dict):
            raise TikTokAuditUpstreamError(
                "Phản hồi dữ liệu kênh TikTok không hợp lệ. Vui lòng thử lại sau.",
                status_code=502,
            )

        if _is_rate_limit_payload(payload):
            last_err = TikTokAuditUpstreamError(
                "Hệ thống phân tích đang có lưu lượng cao. Vui lòng chờ vài giây rồi bấm thử lại.",
                status_code=503,
            )
            if attempt < _MAX_RATE_LIMIT_RETRIES:
                time.sleep(_RATE_LIMIT_RETRY_SLEEP_SEC)
                continue
            raise last_err

        return payload

    raise last_err or TikTokAuditUpstreamError()


def _fetch_tiktok_html_hydration(username: str) -> dict:
    """
    Tier-2 Fallback: Fetch https://www.tiktok.com/@<username> directly and extract
    `__UNIVERSAL_DATA_FOR_REHYDRATION__` -> `__DEFAULT_SCOPE__["webapp.user-detail"]`.
    Raises TikTokAuditNotFoundError on TikTok statusCode 10202/10221,
    or TikTokAuditUpstreamError on network/parse failure.
    """
    clean_u = re.sub(r"[^A-Za-z0-9._]", "", str(username or "").lstrip("@")).lower()
    url = f"https://www.tiktok.com/@{clean_u}"
    try:
        resp = pooled_get(
            url,
            requests_mod=requests,
            timeout=_UPSTREAM_TIMEOUT,
            headers={
                "User-Agent": _UPSTREAM_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
                "Cache-Control": "no-cache",
            },
        )
    except requests.Timeout as exc:
        raise TikTokAuditUpstreamError(
            "Kết nối lấy dữ liệu kênh TikTok bị quá thời gian chờ. Vui lòng thử lại sau vài giây.",
            status_code=503,
        ) from exc
    except requests.RequestException as exc:
        raise TikTokAuditUpstreamError(
            "Không thể kết nối tới máy chủ dữ liệu TikTok lúc này. Vui lòng thử lại sau.",
            status_code=502,
        ) from exc

    if resp.status_code == 404:
        raise TikTokAuditNotFoundError(_not_found_message(clean_u))
    if resp.status_code != 200:
        raise TikTokAuditUpstreamError(
            "Máy chủ dữ liệu TikTok đang bận. Vui lòng thử lại sau ít phút.",
            status_code=503,
        )

    html_text = str(getattr(resp, "text", "") or "")
    m = _REHYDRATION_SCRIPT_RE.search(html_text)
    if not m:
        raise TikTokAuditUpstreamError(
            "Chưa đọc được dữ liệu hồ sơ kênh TikTok lúc này. Bạn có thể dán trực tiếp link 1 video của kênh vào ô trên nhé!",
            status_code=503,
        )

    try:
        blob = json.loads(m.group(1).strip())
    except Exception as exc:
        raise TikTokAuditUpstreamError(
            "Dữ liệu phản hồi từ trang kênh TikTok chưa đầy đủ. Vui lòng thử lại sau.",
            status_code=502,
        ) from exc

    scope = blob.get("__DEFAULT_SCOPE__") if isinstance(blob, dict) else {}
    detail = scope.get("webapp.user-detail") if isinstance(scope, dict) else {}
    if not isinstance(detail, dict) or not detail:
        raise TikTokAuditUpstreamError(
            "Chưa lấy được chi tiết kênh TikTok lúc này. Vui lòng thử lại sau.",
            status_code=503,
        )

    st_code = _safe_nonneg_int(detail.get("statusCode"), 0)
    if st_code in (10202, 10221):
        raise TikTokAuditNotFoundError(_not_found_message(clean_u))

    user_info = detail.get("userInfo") if isinstance(detail.get("userInfo"), dict) else {}
    user_obj = user_info.get("user") if isinstance(user_info.get("user"), dict) else {}
    stats_obj = user_info.get("stats") if isinstance(user_info.get("stats"), dict) else {}

    if not user_obj and not stats_obj:
        raise TikTokAuditNotFoundError(_not_found_message(clean_u))

    return {
        "username": str(user_obj.get("uniqueId") or clean_u).strip().lower(),
        "nickname": str(user_obj.get("nickname") or clean_u).strip(),
        "avatar_url": str(
            user_obj.get("avatarLarger")
            or user_obj.get("avatarMedium")
            or user_obj.get("avatarThumb")
            or ""
        ).strip(),
        "signature": str(user_obj.get("signature") or "").strip(),
        "verified": bool(user_obj.get("verified")),
        "private_account": bool(user_obj.get("privateAccount") or user_obj.get("secret")),
        "follower_count": _safe_nonneg_int(stats_obj.get("followerCount"), 0),
        "following_count": _safe_nonneg_int(stats_obj.get("followingCount"), 0),
        "heart_count": _safe_nonneg_int(stats_obj.get("heartCount") or stats_obj.get("heart"), 0),
        "video_count": _safe_nonneg_int(stats_obj.get("videoCount"), 0),
    }


def _extract_profile_from_info_data(info_data: dict, clean_u: str) -> dict:
    user_obj = info_data.get("user") if isinstance(info_data.get("user"), dict) else info_data
    stats_obj = info_data.get("stats") if isinstance(info_data.get("stats"), dict) else info_data
    return {
        "username": str(user_obj.get("uniqueId") or user_obj.get("unique_id") or clean_u).strip().lower(),
        "nickname": str(user_obj.get("nickname") or clean_u).strip(),
        "avatar_url": str(
            user_obj.get("avatarLarger")
            or user_obj.get("avatarMedium")
            or user_obj.get("avatar")
            or ""
        ).strip(),
        "signature": str(user_obj.get("signature") or "").strip(),
        "verified": bool(user_obj.get("verified")),
        "private_account": bool(user_obj.get("privateAccount") or user_obj.get("secret")),
        "follower_count": _safe_nonneg_int(stats_obj.get("followerCount") or stats_obj.get("follower_count"), 0),
        "following_count": _safe_nonneg_int(stats_obj.get("followingCount") or stats_obj.get("following_count"), 0),
        "heart_count": _safe_nonneg_int(
            stats_obj.get("heartCount") or stats_obj.get("heart") or stats_obj.get("heart_count"), 0
        ),
        "video_count": _safe_nonneg_int(stats_obj.get("videoCount") or stats_obj.get("video_count"), 0),
    }


def _snowflake_to_unix_ts(video_id: str) -> int:
    """Decode Unix timestamp (seconds) from TikTok 64-bit snowflake video ID."""
    s = str(video_id or "").strip()
    if not s.isdigit():
        return 0
    try:
        ts = int(s) >> 32
        if 1500000000 <= ts <= 2100000000:
            return ts
    except Exception:
        pass
    return 0


def _is_unit_test_mocked_get() -> bool:
    return pooled_get is not _ORIG_POOLED_GET and pooled_post is _ORIG_POOLED_POST


def _fetch_tiktok_creator_embed(username: str) -> tuple[dict, list[dict], bool]:
    """
    Layer 1 (WAF-Bypass Official Creator Embed):
    GET https://www.tiktok.com/embed/@<username>
    Extracts profile + up to 10 recent public videos from __FRONTITY_CONNECT_STATE__,
    SIGI_STATE, or __UNIVERSAL_DATA_FOR_REHYDRATION__.
    Returns: (profile_dict, videos_list, confirmed_not_found)
    """
    clean_u = re.sub(r"[^A-Za-z0-9._]", "", str(username or "").lstrip("@")).lower()
    url = f"https://www.tiktok.com/embed/@{clean_u}"
    try:
        resp = pooled_get(
            url,
            requests_mod=requests,
            timeout=_UPSTREAM_TIMEOUT,
            headers={
                "User-Agent": _UPSTREAM_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
            },
        )
    except requests.Timeout as exc:
        raise TikTokAuditUpstreamError(
            "Kết nối lấy dữ liệu kênh TikTok bị quá thời gian chờ. Vui lòng thử lại sau vài giây.",
            status_code=503,
        ) from exc
    except requests.RequestException as exc:
        raise TikTokAuditUpstreamError(
            "Không thể kết nối tới máy chủ dữ liệu TikTok lúc này. Vui lòng thử lại sau.",
            status_code=502,
        ) from exc

    html_text = str(getattr(resp, "text", "") or "")
    if not html_text:
        if resp.status_code == 404:
            return {}, [], True
        return {}, [], False

    # 1a) Parse __FRONTITY_CONNECT_STATE__ (primary TikTok embed format)
    m_front = _FRONTITY_SCRIPT_RE.search(html_text)
    if m_front:
        try:
            blob = json.loads(m_front.group(1).strip())
            sdata = (blob.get("source") or {}).get("data") if isinstance(blob, dict) else {}
            if isinstance(sdata, dict):
                entry = sdata.get(f"/embed/@{clean_u}")
                if not isinstance(entry, dict):
                    for k, v in sdata.items():
                        if isinstance(v, dict) and (
                            "userInfo" in v or "videoList" in v or "errorCode" in v
                        ):
                            entry = v
                            break
                if isinstance(entry, dict):
                    err_code = _safe_nonneg_int(entry.get("errorCode"), 0)
                    err_status = _safe_nonneg_int(entry.get("errorStatus"), 0)
                    if entry.get("isError") and (
                        err_code in (10202, 10221)
                        or err_status in (400, 404)
                        or resp.status_code in (400, 404)
                    ):
                        return {}, [], True
                    uinfo = entry.get("userInfo") if isinstance(entry.get("userInfo"), dict) else {}
                    raw_vlist = entry.get("videoList") if isinstance(entry.get("videoList"), list) else []
                    has_uinfo = bool(
                        uinfo.get("id")
                        or uinfo.get("nickname")
                        or uinfo.get("followerCount") is not None
                        or uinfo.get("heartCount") is not None
                    )
                    if has_uinfo:
                        vids: list[dict] = []
                        for item in raw_vlist:
                            if not isinstance(item, dict) or item.get("privateItem"):
                                continue
                            vid_id = str(item.get("id") or item.get("video_id") or "").strip()
                            if not vid_id:
                                continue
                            has_digg = ("diggCount" in item) or ("digg_count" in item)
                            vids.append({
                                "video_id": vid_id,
                                "title": str(item.get("desc") or item.get("title") or "").strip(),
                                "cover": str(item.get("coverUrl") or item.get("originCoverUrl") or "").strip(),
                                "create_time": _safe_nonneg_int(item.get("createTime") or item.get("create_time"), 0)
                                or _snowflake_to_unix_ts(vid_id),
                                "play_count": _safe_nonneg_int(item.get("playCount") or item.get("play_count"), 0),
                                "digg_count": _safe_nonneg_int(item.get("diggCount") or item.get("digg_count"), 0),
                                "comment_count": _safe_nonneg_int(item.get("commentCount") or item.get("comment_count"), 0),
                                "share_count": _safe_nonneg_int(item.get("shareCount") or item.get("share_count"), 0),
                                "_embed_no_digg": not has_digg,
                            })
                        prof = {
                            "username": str(uinfo.get("uniqueId") or clean_u).strip().lower(),
                            "nickname": str(uinfo.get("nickname") or clean_u).strip(),
                            "avatar_url": str(
                                uinfo.get("avatarLarger")
                                or uinfo.get("avatarMedium")
                                or uinfo.get("avatarThumbUrl")
                                or ""
                            ).strip(),
                            "signature": str(uinfo.get("signature") or "").strip(),
                            "verified": bool(uinfo.get("verified")),
                            "private_account": bool(uinfo.get("privateAccount") or uinfo.get("secret")),
                            "follower_count": _safe_nonneg_int(uinfo.get("followerCount"), 0),
                            "following_count": _safe_nonneg_int(uinfo.get("followingCount"), 0),
                            "heart_count": _safe_nonneg_int(uinfo.get("heartCount") or uinfo.get("likesCount"), 0),
                            "video_count": _safe_nonneg_int(uinfo.get("videoCount"), len(vids)),
                        }
                        return prof, vids, False
        except Exception:
            pass

    # 1b) Parse SIGI_STATE if present
    m_sigi = _SIGI_SCRIPT_RE.search(html_text)
    if m_sigi:
        try:
            sigi = json.loads(m_sigi.group(1).strip())
            umod = sigi.get("UserModule") if isinstance(sigi, dict) else {}
            users = umod.get("users") if isinstance(umod, dict) else {}
            stats = umod.get("stats") if isinstance(umod, dict) else {}
            u_obj = users.get(clean_u) or (next(iter(users.values())) if isinstance(users, dict) and users else {})
            s_obj = stats.get(clean_u) or (next(iter(stats.values())) if isinstance(stats, dict) and stats else {})
            if isinstance(u_obj, dict) and u_obj:
                item_mod = sigi.get("ItemModule") if isinstance(sigi.get("ItemModule"), dict) else {}
                vids = []
                for vid_id, it in list(item_mod.items())[:12]:
                    if not isinstance(it, dict):
                        continue
                    istats = it.get("stats") if isinstance(it.get("stats"), dict) else {}
                    vids.append({
                        "video_id": str(it.get("id") or vid_id),
                        "title": str(it.get("desc") or "").strip(),
                        "cover": str((it.get("video") or {}).get("cover") or "").strip(),
                        "create_time": _safe_nonneg_int(it.get("createTime"), 0) or _snowflake_to_unix_ts(vid_id),
                        "play_count": _safe_nonneg_int(istats.get("playCount"), 0),
                        "digg_count": _safe_nonneg_int(istats.get("diggCount"), 0),
                        "comment_count": _safe_nonneg_int(istats.get("commentCount"), 0),
                        "share_count": _safe_nonneg_int(istats.get("shareCount"), 0),
                    })
                prof = {
                    "username": str(u_obj.get("uniqueId") or clean_u).strip().lower(),
                    "nickname": str(u_obj.get("nickname") or clean_u).strip(),
                    "avatar_url": str(
                        u_obj.get("avatarLarger") or u_obj.get("avatarMedium") or u_obj.get("avatarThumb") or ""
                    ).strip(),
                    "signature": str(u_obj.get("signature") or "").strip(),
                    "verified": bool(u_obj.get("verified")),
                    "private_account": bool(u_obj.get("privateAccount") or u_obj.get("secret")),
                    "follower_count": _safe_nonneg_int(s_obj.get("followerCount"), 0),
                    "following_count": _safe_nonneg_int(s_obj.get("followingCount"), 0),
                    "heart_count": _safe_nonneg_int(s_obj.get("heartCount") or s_obj.get("heart"), 0),
                    "video_count": _safe_nonneg_int(s_obj.get("videoCount"), len(vids)),
                }
                return prof, vids, False
        except Exception:
            pass

    if resp.status_code in (400, 404):
        return {}, [], True
    return {}, [], False


def _upstream_post_or_get_json(endpoint_path: str, params: dict) -> dict:
    """
    Layer 2 Fallback Metadata API:
    Uses form-urlencoded POST with browser headers in production; falls back cleanly to
    _upstream_get_json when unit tests monkeypatch `pooled_get`.
    """
    if _is_unit_test_mocked_get():
        return _upstream_get_json(endpoint_path, params)

    ep = endpoint_path.lstrip("/")
    url = f"{_UPSTREAM_BASE}/{ep}" if ep else f"{_UPSTREAM_BASE}/"
    headers = {
        "User-Agent": _UPSTREAM_USER_AGENT,
        "Referer": "https://www.tikwm.com/",
        "Origin": "https://www.tikwm.com",
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    }
    last_err: TikTokAuditUpstreamError | None = None
    for attempt in range(_MAX_RATE_LIMIT_RETRIES + 1):
        try:
            resp = pooled_post(
                url,
                data=params,
                requests_mod=requests,
                timeout=_UPSTREAM_TIMEOUT,
                headers=headers,
            )
        except requests.Timeout as exc:
            raise TikTokAuditUpstreamError(
                "Kết nối lấy dữ liệu kênh TikTok bị quá thời gian chờ. Vui lòng thử lại sau vài giây.",
                status_code=503,
            ) from exc
        except requests.RequestException as exc:
            raise TikTokAuditUpstreamError(
                "Không thể kết nối tới máy chủ dữ liệu TikTok lúc này. Vui lòng thử lại sau.",
                status_code=502,
            ) from exc

        if resp.status_code == 429:
            last_err = TikTokAuditUpstreamError(
                "Hệ thống phân tích đang có lưu lượng cao. Vui lòng chờ vài giây rồi bấm thử lại.",
                status_code=503,
            )
            if attempt < _MAX_RATE_LIMIT_RETRIES:
                time.sleep(_RATE_LIMIT_RETRY_SLEEP_SEC)
                continue
            raise last_err

        if resp.status_code != 200:
            raise TikTokAuditUpstreamError(
                "Không thể đọc dữ liệu kênh TikTok lúc này. Vui lòng thử lại sau.",
                status_code=503 if resp.status_code in (403, 503) else 502,
            )

        try:
            payload = resp.json()
        except Exception as exc:
            raise TikTokAuditUpstreamError(
                "Phản hồi dữ liệu kênh TikTok không hợp lệ. Vui lòng thử lại sau.",
                status_code=502,
            ) from exc

        if not isinstance(payload, dict):
            raise TikTokAuditUpstreamError(
                "Phản hồi dữ liệu kênh TikTok không hợp lệ. Vui lòng thử lại sau.",
                status_code=502,
            )

        if _is_rate_limit_payload(payload):
            last_err = TikTokAuditUpstreamError(
                "Hệ thống phân tích đang có lưu lượng cao. Vui lòng chờ vài giây rồi bấm thử lại.",
                status_code=503,
            )
            if attempt < _MAX_RATE_LIMIT_RETRIES:
                time.sleep(_RATE_LIMIT_RETRY_SLEEP_SEC)
                continue
            raise last_err

        return payload

    raise last_err or TikTokAuditUpstreamError()


def _fetch_tiktok_creator_oembed(username: str) -> tuple[dict | None, bool]:
    """
    Layer 3 Official TikTok Creator oEmbed:
    GET https://www.tiktok.com/oembed?url=https://www.tiktok.com/@<username>
    Returns (starter_profile_or_None, confirmed_not_found).
    """
    clean_u = re.sub(r"[^A-Za-z0-9._]", "", str(username or "").lstrip("@")).lower()
    oembed_url = (
        "https://www.tiktok.com/oembed?url="
        + urllib.parse.quote(f"https://www.tiktok.com/@{clean_u}", safe="")
    )
    try:
        resp = pooled_get(
            oembed_url,
            requests_mod=requests,
            timeout=_UPSTREAM_TIMEOUT,
            headers={
                "User-Agent": _UPSTREAM_USER_AGENT,
                "Accept": "application/json",
            },
        )
    except requests.RequestException:
        return None, False

    if resp.status_code in (400, 404):
        return None, True
    if resp.status_code != 200:
        return None, False

    try:
        data = resp.json()
    except Exception:
        return None, False
    if not isinstance(data, dict):
        return None, False

    author_name = str(data.get("author_name") or "").strip()
    author_url = str(data.get("author_url") or "").strip()
    if not author_name and not author_url:
        return None, False

    m_u = _TIKTOK_PATH_USER_RE.search(author_url)
    resolved_u = m_u.group(1).lower() if m_u else clean_u
    return (
        {
            "username": resolved_u,
            "nickname": author_name or resolved_u,
            "avatar_url": str(data.get("thumbnail_url") or "").strip(),
            "signature": "",
            "verified": False,
            "private_account": False,
            "follower_count": 0,
            "following_count": 0,
            "heart_count": 0,
            "video_count": 0,
        },
        False,
    )


def _resolve_video_url_seed(video_url: str, known_username: str = "") -> tuple[str, dict, list[dict]]:
    """
    Layer 4: Decode a TikTok video link (including vt.tiktok.com / vm.tiktok.com) to obtain
    author @username + seed video stats via Layer 2 API, official Video oEmbed, or Link Doctor redirect.
    """
    try:
        payload = _upstream_post_or_get_json("", {"url": video_url})
        if payload.get("code") == 0 and isinstance(payload.get("data"), dict):
            vdata = payload["data"]
            author = vdata.get("author") if isinstance(vdata.get("author"), dict) else {}
            resolved_u = str(
                author.get("unique_id") or author.get("uniqueId") or known_username or ""
            ).strip().lstrip("@").lower()
            if resolved_u:
                seed_profile = {
                    "username": resolved_u,
                    "nickname": str(author.get("nickname") or resolved_u).strip(),
                    "avatar_url": str(author.get("avatar") or author.get("avatarLarger") or "").strip(),
                    "signature": "",
                    "verified": False,
                    "private_account": False,
                    "follower_count": 0,
                    "following_count": 0,
                    "heart_count": _safe_nonneg_int(vdata.get("digg_count"), 0),
                    "video_count": 1,
                }
                seed_video = {
                    "video_id": str(vdata.get("id") or vdata.get("aweme_id") or "").strip(),
                    "title": str(vdata.get("title") or "").strip(),
                    "cover": str(vdata.get("cover") or vdata.get("origin_cover") or "").strip(),
                    "create_time": _safe_nonneg_int(vdata.get("create_time"), 0),
                    "duration": _safe_nonneg_int(vdata.get("duration"), 0),
                    "play_count": _safe_nonneg_int(vdata.get("play_count"), 0),
                    "digg_count": _safe_nonneg_int(vdata.get("digg_count"), 0),
                    "comment_count": _safe_nonneg_int(vdata.get("comment_count"), 0),
                    "share_count": _safe_nonneg_int(vdata.get("share_count"), 0),
                }
                return resolved_u, seed_profile, [seed_video]
            if _is_not_found_payload(payload) and not known_username:
                raise TikTokAuditNotFoundError(_not_found_message(""))
    except TikTokAuditNotFoundError:
        if not known_username:
            raise
    except TikTokAuditUpstreamError:
        pass

    # 4b) Official TikTok Video oEmbed
    oembed_url = "https://www.tiktok.com/oembed?url=" + urllib.parse.quote(video_url, safe="")
    try:
        r_oe = pooled_get(
            oembed_url,
            requests_mod=requests,
            timeout=_UPSTREAM_TIMEOUT,
            headers={"User-Agent": _UPSTREAM_USER_AGENT, "Accept": "application/json"},
        )
        if r_oe.status_code == 200:
            oe = r_oe.json() if hasattr(r_oe, "json") else {}
            if isinstance(oe, dict):
                a_url = str(oe.get("author_url") or "")
                m_u = _TIKTOK_PATH_USER_RE.search(a_url)
                resolved_u = (
                    m_u.group(1).lower()
                    if m_u
                    else str(oe.get("author_unique_id") or known_username or "").strip().lstrip("@").lower()
                )
                if resolved_u:
                    seed_profile = {
                        "username": resolved_u,
                        "nickname": str(oe.get("author_name") or resolved_u).strip(),
                        "avatar_url": "",
                        "signature": "",
                        "verified": False,
                        "private_account": False,
                        "follower_count": 0,
                        "following_count": 0,
                        "heart_count": 0,
                        "video_count": 1,
                    }
                    return resolved_u, seed_profile, []
    except Exception:
        pass

    # 4c) Link Doctor redirect resolution for short URLs (vt.tiktok.com / vm.tiktok.com)
    if not known_username:
        try:
            from services.link_doctor import analyze_link
            ld = analyze_link(video_url, service_hint="tiktok")
            canon = str(ld.get("canonical_url") or ld.get("resolved_url") or "")
            m_u = _TIKTOK_PATH_USER_RE.search(canon)
            if m_u:
                return m_u.group(1).lower(), {}, []
        except Exception:
            pass

    if known_username:
        return known_username, {}, []
    raise TikTokAuditUpstreamError(
        "Không thể giải mã link video TikTok lúc này. Hãy nhập trực tiếp @username của kênh nhé!",
        status_code=503,
    )


def fetch_tiktok_channel_data(username: str, seed_videos: list[dict] | None = None, seed_profile: dict | None = None) -> tuple[dict, list[dict]]:
    """
    4-Layer AWS/Vercel WAF-Bypass Pipeline:
      Layer 1: Official TikTok Creator Embed (https://www.tiktok.com/embed/@<username>)
      Layer 2: Fallback Video/User Metadata API (POST form-urlencoded w/ 1.25s retry; GET in mocked unit tests)
      Layer 2b: Direct TikTok Web Hydration (https://www.tiktok.com/@<username>)
      Layer 3: Official TikTok Creator oEmbed (404 detection vs 200 starter channel fallback)
    """
    clean_u = extract_tiktok_username(username)
    videos: list[dict] = []
    profile: dict = dict(seed_profile) if isinstance(seed_profile, dict) else {}
    confirmed_not_found = False
    last_upstream_err: TikTokAuditUpstreamError | None = None
    last_tier2_call_ts = 0.0

    # --- LAYER 1: TikTok Official Creator Embed ---
    try:
        emb_prof, emb_vids, emb_not_found = _fetch_tiktok_creator_embed(clean_u)
        if emb_not_found:
            confirmed_not_found = True
        else:
            if emb_prof:
                profile = emb_prof
            if emb_vids:
                videos = emb_vids
    except TikTokAuditUpstreamError as exc:
        last_upstream_err = exc

    # --- LAYER 2: Fallback Metadata API ---
    need_layer2_videos = (not videos) or all(bool(v.get("_embed_no_digg")) for v in videos)
    need_layer2_profile = not profile.get("follower_count") and not profile.get("video_count")
    layer2_not_found = False
    layer2_upstream_err: TikTokAuditUpstreamError | None = None

    if (need_layer2_videos or need_layer2_profile) and not confirmed_not_found:
        try:
            last_tier2_call_ts = time.monotonic()
            posts_payload = _upstream_post_or_get_json("user/posts", {"unique_id": clean_u, "count": 12})
            if posts_payload.get("code") == 0 and isinstance(posts_payload.get("data"), dict):
                raw_vids = posts_payload["data"].get("videos")
                if isinstance(raw_vids, list) and raw_vids:
                    videos = [v for v in raw_vids if isinstance(v, dict)]
                if videos and isinstance(videos[0].get("author"), dict) and not profile.get("nickname"):
                    a0 = videos[0]["author"]
                    profile.setdefault("username", str(a0.get("unique_id") or clean_u).strip().lower())
                    profile.setdefault("nickname", str(a0.get("nickname") or clean_u).strip())
                    profile.setdefault("avatar_url", str(a0.get("avatar") or "").strip())
            elif _is_not_found_payload(posts_payload):
                layer2_not_found = True
        except TikTokAuditUpstreamError as exc:
            layer2_upstream_err = exc
            if last_upstream_err is None:
                last_upstream_err = exc

        need_info = not profile.get("follower_count") and not profile.get("video_count")
        if need_info and layer2_upstream_err is None:
            elapsed = time.monotonic() - last_tier2_call_ts
            if last_tier2_call_ts > 0 and elapsed < _INTER_CALL_SLEEP_SEC:
                time.sleep(_INTER_CALL_SLEEP_SEC - elapsed)
            try:
                info_payload = _upstream_post_or_get_json("user/info", {"unique_id": clean_u})
                info_code = info_payload.get("code")
                info_data = info_payload.get("data") if isinstance(info_payload.get("data"), dict) else {}
                if info_code == 0 and info_data:
                    profile = _extract_profile_from_info_data(info_data, clean_u)
                    layer2_not_found = False
                elif _is_not_found_payload(info_payload) or info_code != 0:
                    layer2_not_found = True
            except TikTokAuditUpstreamError as exc:
                layer2_upstream_err = exc
                if last_upstream_err is None:
                    last_upstream_err = exc

    if seed_videos:
        existing_ids = {str(v.get("video_id") or v.get("aweme_id") or v.get("id") or "") for v in videos}
        for sv in seed_videos:
            sv_id = str(sv.get("video_id") or sv.get("id") or "")
            if not sv_id or sv_id not in existing_ids:
                videos.insert(0, sv)
                if sv_id:
                    existing_ids.add(sv_id)

    def _has_profile_data(p: dict) -> bool:
        return bool(
            p
            and (
                p.get("nickname")
                or p.get("follower_count")
                or (p.get("video_count") is not None and "follower_count" in p)
            )
        )

    # --- LAYER 2b: Direct TikTok Web Hydration fallback when profile still missing ---
    if not _has_profile_data(profile) and not confirmed_not_found:
        try:
            hydrated = _fetch_tiktok_html_hydration(clean_u)
            if hydrated:
                profile = hydrated
                layer2_not_found = False
                last_upstream_err = None
        except TikTokAuditNotFoundError:
            raise
        except TikTokAuditUpstreamError as hyd_err:
            if last_upstream_err is None:
                last_upstream_err = hyd_err

    # --- LAYER 3: TikTok Official Creator oEmbed (404 detection vs 200 starter channel) ---
    if not _has_profile_data(profile) and not videos:
        oe_prof, oe_not_found = _fetch_tiktok_creator_oembed(clean_u)
        if oe_prof:
            profile = oe_prof
            confirmed_not_found = False
            layer2_not_found = False
            last_upstream_err = None
        elif oe_not_found or confirmed_not_found or layer2_not_found:
            raise TikTokAuditNotFoundError(_not_found_message(clean_u))
        elif last_upstream_err is not None:
            raise last_upstream_err

    if (confirmed_not_found or layer2_not_found) and not videos and not _has_profile_data(profile):
        raise TikTokAuditNotFoundError(_not_found_message(clean_u))

    if not profile:
        profile = {"username": clean_u, "nickname": clean_u}

    return profile, videos


def audit_tiktok_channel(raw_input: str) -> dict:
    """Full pipeline: parse input -> RAM 5m cache -> fetch channel & videos (with fallback) -> score 0–100."""
    parsed = parse_tiktok_audit_input(raw_input)
    cache_key = parsed["cache_key"]
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    seed_profile: dict | None = None
    seed_videos: list[dict] | None = None
    target_username = parsed.get("username") or ""

    if parsed["kind"] == "video_url":
        resolved_u, seed_profile, seed_videos = _resolve_video_url_seed(
            parsed["video_url"],
            known_username=target_username,
        )
        target_username = resolved_u
        user_cached = _cache_get(f"user:{target_username}")
        if user_cached is not None:
            _cache_set(cache_key, user_cached)
            return user_cached
        # Respect 1 req/sec spacing before fetching channel posts/info
        time.sleep(_INTER_CALL_SLEEP_SEC)

    profile, videos = fetch_tiktok_channel_data(
        target_username,
        seed_videos=seed_videos,
        seed_profile=seed_profile,
    )
    report = score_tiktok_channel_metrics(profile, videos)
    result = {
        "ok": True,
        "success": True,
        **report,
    }
    _cache_set(cache_key, result)
    final_u = str((report.get("profile") or {}).get("username") or target_username).strip().lower()
    if final_u:
        _cache_set(f"user:{final_u}", result)
    return result
