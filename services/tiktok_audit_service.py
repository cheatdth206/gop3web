# -*- coding: utf-8 -*-
"""
Bác Sĩ Chấm Điểm Sức Khỏe Kênh TikTok 0–100 (Phase 17B — Track 2C).
- Chuẩn hóa @username (hỗ trợ cả @handle lẫn link tiktok.com/@user).
- Tận dụng services.http_pool.pooled_get với timeout ngắn <= 8s, bắt lỗi graceful.
- Thuật toán thuần score_tiktok_channel_metrics(profile, videos) -> dict chấm điểm 0–100,
  phát hiện điểm nghẽn (đặc biệt Tim/View < 3%) và đề xuất gói Tim/View còn thiếu.
- TUYỆT ĐỐI ẩn hoàn toàn tên đối tác / domain trung gian khỏi mọi đầu ra và lỗi.
"""

import math
import re
import urllib.parse

import requests

from services.http_pool import pooled_get

_USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{2,32}$")
_TIKTOK_PATH_USER_RE = re.compile(r"/@([A-Za-z0-9._]{2,32})(?:/|$|\?)")
_FORBIDDEN_INPUT_CHARS_RE = re.compile(r"[<>\"'`\r\n\x00-\x1f]")
_FORBIDDEN_SCHEMES_RE = re.compile(r"^(?:javascript|data|vbscript|file|blob):", re.IGNORECASE)
_INTERNAL_BRANDS_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:tikwm(?:\.com)?|autonhanh(?:\.com)?|tangtim(?:\.vn)?|hotlike\.vn)",
    re.IGNORECASE,
)

_UPSTREAM_TIMEOUT = (3, 7)  # <= 8s total per call
_UPSTREAM_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
_UPSTREAM_BASE = "https://www.tikwm.com/api"

TARGET_HEALTHY_LIKE_RATE_PCT = 5.0
LOW_LIKE_RATE_THRESHOLD_PCT = 3.0


class TikTokAuditError(Exception):
    """Base error with safe, user-facing Vietnamese message (zero internal leakage)."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = sanitize_public_text(message) or "Không thể phân tích kênh TikTok lúc này."
        self.status_code = int(status_code)


class TikTokAuditNotFoundError(TikTokAuditError):
    def __init__(self, message: str = "Không tìm thấy kênh TikTok này hoặc kênh đang đặt chế độ riêng tư."):
        super().__init__(message, status_code=404)


class TikTokAuditUpstreamError(TikTokAuditError):
    def __init__(
        self,
        message: str = "Máy chủ phân tích kênh TikTok đang bận hoặc kết nối tạm gián đoạn. Vui lòng thử lại sau ít phút.",
        status_code: int = 503,
    ):
        super().__init__(message, status_code=status_code)


def sanitize_public_text(raw_text: str, max_len: int = 240) -> str:
    """Strip any internal partner / upstream domain tokens from user-facing text."""
    text = str(raw_text or "")
    text = _INTERNAL_BRANDS_RE.sub("", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text[:max_len]


def _sanitize_media_url(raw_url: str) -> str:
    """Only allow valid http(s) URLs that do NOT reference internal partner/upstream domains."""
    u = str(raw_url or "").strip()
    if not u or len(u) > 1000:
        return ""
    if _FORBIDDEN_INPUT_CHARS_RE.search(u) or _FORBIDDEN_SCHEMES_RE.match(u):
        return ""
    if _INTERNAL_BRANDS_RE.search(u):
        return ""
    try:
        parsed = urllib.parse.urlparse(u)
    except Exception:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return u


def extract_tiktok_username(raw_input: str) -> str:
    """
    Extract and validate a TikTok @username from either:
      - '@username' / 'username'
      - 'https://www.tiktok.com/@username' or 'https://www.tiktok.com/@username/video/...'
    Raises ValueError on invalid, empty, or malicious input.
    """
    raw = str(raw_input or "").strip()
    if not raw:
        raise ValueError("Vui lòng nhập @username hoặc link kênh TikTok cần chấm điểm.")
    if len(raw) > 300:
        raise ValueError("Đường dẫn hoặc tên kênh quá dài.")
    if _FORBIDDEN_INPUT_CHARS_RE.search(raw) or _FORBIDDEN_SCHEMES_RE.match(raw):
        raise ValueError("Dữ liệu nhập không hợp lệ. Vui lòng chỉ nhập @username hoặc link tiktok.com/@tenkenh.")

    lower_raw = raw.lower()
    looks_like_url = (
        "://" in raw
        or lower_raw.startswith(("www.", "tiktok.com/", "m.tiktok.com/"))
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
        host = (parsed.hostname or "").strip().lower()
        if not host or not (host == "tiktok.com" or host.endswith(".tiktok.com")):
            raise ValueError("Vui lòng dán link kênh thuộc tên miền tiktok.com (VD: https://www.tiktok.com/@tenkenh).")
        match = _TIKTOK_PATH_USER_RE.search(parsed.path or "")
        if not match:
            raise ValueError(
                "Không tìm thấy @username trong link TikTok. Hãy dán link trang cá nhân dạng https://www.tiktok.com/@tenkenh."
            )
        username = match.group(1)
    else:
        username = raw.lstrip("@").rstrip("/").strip()

    if ".." in username or username.strip(".") == "" or not _USERNAME_RE.fullmatch(username):
        raise ValueError(
            "Tên kênh TikTok chỉ gồm chữ cái, số, dấu chấm hoặc gạch dưới (2–32 ký tự, VD: @tenkenh)."
        )

    return username.lower()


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
    Pure deterministic scoring engine (0–100) for a TikTok channel.
    Evaluates:
      1. Like/View ratio (35 pts) — flags critical bottleneck when < 3%
      2. Comment/View ratio (20 pts)
      3. Share/View ratio (15 pts)
      4. Posting frequency (posts/week, 15 pts)
      5. View consistency (15 pts)
    Returns full structured report with bottlenecks and recommended_boost to reach >= 5% Tim/View.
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

    raw_list = videos if isinstance(videos, list) else []
    norm_videos = [_normalize_video_item(v, username) for v in raw_list[:15]]
    norm_videos = [v for v in norm_videos if v]
    analyzed_count = len(norm_videos)

    total_views = sum(v["play_count"] for v in norm_videos)
    total_likes = sum(v["digg_count"] for v in norm_videos)
    total_comments = sum(v["comment_count"] for v in norm_videos)
    total_shares = sum(v["share_count"] for v in norm_videos)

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
    # 1. Like/View (max 35)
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

    # 2. Comment/View (max 20; >= 0.5% is full marks)
    comment_score = int(round(min(20.0, (comment_rate_pct / 0.50) * 20.0))) if comment_rate_pct > 0 else 0

    # 3. Share/View (max 15; >= 0.4% is full marks)
    share_score = int(round(min(15.0, (share_rate_pct / 0.40) * 15.0))) if share_rate_pct > 0 else 0

    # 4. Posting frequency (max 15; >= 5 posts/week is full marks)
    if posts_per_week >= 5.0:
        frequency_score = 15
    elif posts_per_week >= 3.0:
        frequency_score = int(round(12 + ((posts_per_week - 3.0) / 2.0) * 3))
    elif posts_per_week >= 1.0:
        frequency_score = int(round(7 + ((posts_per_week - 1.0) / 2.0) * 5))
    else:
        frequency_score = int(round(max(0.0, posts_per_week * 7.0)))

    # 5. View consistency (max 15; scale down if avg_views < 200 to prevent false high score)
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
    if analyzed_count == 0:
        bottlenecks.append({
            "code": "no_public_videos",
            "severity": "high",
            "title": "Chưa có video công khai để đánh giá tương tác",
            "detail": "Kênh chưa đăng video công khai gần đây hoặc video đang bị ẩn. Hãy đăng tối thiểu 3 video công khai để thuật toán phân phối.",
        })
    else:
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

    # --- Recommended Boost Calculation (target >= 5% Tim/View) ---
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
            "follower_count": follower_count,
            "following_count": following_count,
            "heart_count": heart_count,
            "video_count": video_count,
            "profile_url": profile_url,
        },
        "health_score": health_score,
        "grade_label": grade_label,
        "grade_code": grade_code,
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
            "target_like_rate_pct": TARGET_HEALTHY_LIKE_RATE_PCT,
            "missing_likes_exact": missing_likes_total,
            "missing_likes_priority_video": missing_likes_priority_video,
            "recommended_likes": recommended_likes,
            "recommended_video_likes": recommended_video_likes,
            "recommended_views": recommended_views,
            "target_link": target_link,
            "cta_url": cta_url,
            "cta_views_url": cta_views_url,
            "summary": boost_summary,
        },
        "videos": norm_videos,
    }


def _upstream_get_json(endpoint_path: str, params: dict) -> dict:
    """Perform a short-timeout pooled GET to upstream TikTok metadata API with safe errors."""
    query = urllib.parse.urlencode(params)
    url = f"{_UPSTREAM_BASE}/{endpoint_path.lstrip('/')}?{query}"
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
        raise TikTokAuditUpstreamError(
            "Hệ thống phân tích đang có lưu lượng cao. Vui lòng chờ 10 giây rồi bấm thử lại.",
            status_code=503,
        )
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
    return payload


def fetch_tiktok_channel_data(username: str) -> tuple[dict, list[dict]]:
    """Fetch public profile metadata and up to 12 recent videos for a normalized TikTok username."""
    clean_u = extract_tiktok_username(username)

    info_payload = _upstream_get_json("user/info", {"unique_id": clean_u})
    info_code = info_payload.get("code")
    info_data = info_payload.get("data") if isinstance(info_payload.get("data"), dict) else {}

    if info_code != 0 or not info_data:
        raw_msg = str(info_payload.get("msg") or "").lower()
        if any(tok in raw_msg for tok in ("not found", "empty", "doesn't exist", "private", "unique_id", "invalid")):
            raise TikTokAuditNotFoundError()
        raise TikTokAuditNotFoundError(
            "Không tìm thấy kênh TikTok này hoặc kênh đang để riêng tư. Hãy kiểm tra lại @username."
        )

    user_obj = info_data.get("user") if isinstance(info_data.get("user"), dict) else info_data
    stats_obj = info_data.get("stats") if isinstance(info_data.get("stats"), dict) else info_data

    profile = {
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
        "follower_count": _safe_nonneg_int(stats_obj.get("followerCount") or stats_obj.get("follower_count"), 0),
        "following_count": _safe_nonneg_int(stats_obj.get("followingCount") or stats_obj.get("following_count"), 0),
        "heart_count": _safe_nonneg_int(
            stats_obj.get("heartCount") or stats_obj.get("heart") or stats_obj.get("heart_count"), 0
        ),
        "video_count": _safe_nonneg_int(stats_obj.get("videoCount") or stats_obj.get("video_count"), 0),
    }

    videos: list[dict] = []
    try:
        posts_payload = _upstream_get_json("user/posts", {"unique_id": clean_u, "count": 12})
        if posts_payload.get("code") == 0 and isinstance(posts_payload.get("data"), dict):
            raw_vids = posts_payload["data"].get("videos")
            if isinstance(raw_vids, list):
                videos = [v for v in raw_vids if isinstance(v, dict)]
    except TikTokAuditUpstreamError:
        # If profile succeeded but recent videos timed out, return graceful empty videos rather than failing hard
        videos = []

    return profile, videos


def audit_tiktok_channel(raw_input: str) -> dict:
    """Full pipeline: validate username/URL -> fetch channel & recent videos -> score 0–100."""
    clean_username = extract_tiktok_username(raw_input)
    profile, videos = fetch_tiktok_channel_data(clean_username)
    report = score_tiktok_channel_metrics(profile, videos)
    return {
        "ok": True,
        "success": True,
        **report,
    }
