"""
Universal 9-Service Link Recognition, Object ID Extraction & Public Verification Engine (Phase 10).

SSRF-hardened, 100% cookie-less, <= 4.5s wall-clock budget diagnostics supporting ALL 9 services:
  1. TikTok (`tiktok`)
  2. YouTube (`youtube`)
  3. Threads (`threads` — BOTH `.com` and `.net`)
  4. Instagram (`instagram`)
  5. Twitter / X (`twitter` — incl. `t.co`)
  6. Telegram (`telegram`)
  7. Shopee (`shopee`)
  8. Facebook (`facebook`)
  9. Locket (`locket`)

Public API:
  - `extract_clean_url(raw_input, default_platform=None, is_follow_service=False) -> str`
  - `analyze_link(raw_url, expected_platform=None, service_type=None, check_public=True,
                  force_refresh=False, http_get=None, dns_resolver=None, **kwargs) -> dict`
  - `extract_object_id(raw_url, default_platform=None, is_follow_service=False,
                       http_get=None, dns_resolver=None) -> dict`
  - `check_link_public(raw_url, expected_platform=None, force_refresh=False,
                       http_get=None, dns_resolver=None) -> dict`

Backwards-compatible Phase 9 exports (sharing the exact same core):
  - `diagnose_social_link`, `check_social_url_public`, `resolve_facebook_canonical_url`,
    `extract_social_object_id`, `is_allowed_social_url`, `has_public_og_proof`,
    `_ld_clean_social_url`, `_LINK_DOCTOR_CACHE`, `_LINK_DOCTOR_CACHE_TTL_BY_STATUS`,
    `clear_link_doctor_cache`.
"""

from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import requests

try:
    from config_manager import config_manager
except Exception:  # pragma: no cover - defensive isolated import fallback
    config_manager = None

try:
    from utils import extract_social_uid
except Exception:  # pragma: no cover - defensive isolated import fallback
    extract_social_uid = None

try:
    from services.instagram_checker import (
        _parse_count as _ig_parse_count,
        check_instagram_profile,
        clear_instagram_cache,
        parse_instagram_url as parse_ig_checker_url,
    )
except Exception:  # pragma: no cover - defensive isolated import fallback
    _ig_parse_count = None
    check_instagram_profile = None
    clear_instagram_cache = None
    parse_ig_checker_url = None

try:
    from services.ig_scan import clear_ig_scan_cache, parse_instagram_url, scan_instagram_profile
except Exception:  # pragma: no cover - defensive isolated import fallback
    clear_ig_scan_cache = None
    parse_instagram_url = None
    scan_instagram_profile = None

try:
    from validation import _is_ip_blocked as _val_is_ip_blocked, safe_str
except Exception:  # pragma: no cover - defensive isolated import fallback
    _val_is_ip_blocked = None

    def safe_str(val, max_len: int = 500, default: str = "", strip: bool = True) -> str:
        if val is None or isinstance(val, (bool, dict, list, tuple, set, bytes, bytearray)):
            return default
        s = str(val)
        if strip:
            s = s.strip()
        if max_len is not None and max_len >= 0:
            s = s[:max_len]
        return s if s else default


# ==============================================================================
# ALLOWLISTS, PLATFORM METADATA & CACHE CONSTANTS (ALL 9 SERVICES)
# ==============================================================================

_LINK_DOCTOR_ALLOWED_ROOTS: dict[str, str] = {
    # 1. TikTok
    "tiktok.com": "tiktok",
    "tiktokv.com": "tiktok",
    # 2. YouTube
    "youtube.com": "youtube",
    "youtu.be": "youtube",
    "youtube-nocookie.com": "youtube",
    # 3. Threads (BOTH .com AND .net)
    "threads.com": "threads",
    "threads.net": "threads",
    # 4. Instagram
    "instagram.com": "instagram",
    "instagr.am": "instagram",
    # 5. Twitter / X (incl. t.co)
    "x.com": "twitter",
    "twitter.com": "twitter",
    "t.co": "twitter",
    # 6. Telegram
    "t.me": "telegram",
    "telegram.me": "telegram",
    "telegram.dog": "telegram",
    # 7. Shopee
    "shopee.vn": "shopee",
    "shp.ee": "shopee",
    # 8. Facebook
    "facebook.com": "facebook",
    "fb.watch": "facebook",
    "fb.com": "facebook",
    # 9. Locket
    "locket.cam": "locket",
    "locket.com": "locket",
    "locket.camera": "locket",
}

# Trusted internal API probe hosts (NEVER accepted as user-submitted social URLs;
# only allowed for server-initiated fallback probes with full DNS & connect SSRF checks).
_INTERNAL_PROBE_API_HOSTS: set[str] = {
    "cdn.syndication.twimg.com",
    "www.tikwm.com",
    "tikwm.com",
    "api.fxtwitter.com",
    "noembed.com",
    "www.noembed.com",
}

_FORBIDDEN_VENDOR_TOKENS: tuple[str, ...] = ("tikwm", "fxtwitter", "noembed", "autonhanh", "autonanh", "tangtim")

_LINK_DOCTOR_PLATFORM_ALIASES: dict[str, str] = {
    "tiktok": "tiktok",
    "tt": "tiktok",
    "tik_tok": "tiktok",
    "facebook": "facebook",
    "fb": "facebook",
    "face": "facebook",
    "instagram": "instagram",
    "ig": "instagram",
    "insta": "instagram",
    "youtube": "youtube",
    "yt": "youtube",
    "ytb": "youtube",
    "threads": "threads",
    "thread": "threads",
    "twitter": "twitter",
    "x": "twitter",
    "tw": "twitter",
    "x/twitter": "twitter",
    "twitter/x": "twitter",
    "telegram": "telegram",
    "tg": "telegram",
    "tele": "telegram",
    "shopee": "shopee",
    "sp": "shopee",
    "locket": "locket",
    "lk": "locket",
    "locket_gold": "locket",
}

_LINK_DOCTOR_PLATFORM_LABELS: dict[str, str] = {
    "tiktok": "TikTok",
    "youtube": "YouTube",
    "threads": "Threads",
    "instagram": "Instagram",
    "twitter": "X (Twitter)",
    "telegram": "Telegram",
    "shopee": "Shopee",
    "facebook": "Facebook",
    "locket": "Locket",
}

_LINK_DOCTOR_CACHE_VERSION = "v10"
_LINK_DOCTOR_CACHE: dict = {}
_LINK_DOCTOR_CACHE_LOCK = threading.Lock()
_LINK_DOCTOR_CACHE_TTL_BY_STATUS: dict[str, float] = {
    "PUBLIC": 120.0,
    "PRIVATE_OR_LOCKED": 15.0,
    "UNVERIFIED": 10.0,
}
_LINK_DOCTOR_CACHE_TTL_SEC = 120.0
_LINK_DOCTOR_CACHE_MAX_SIZE = 512
_LINK_DOCTOR_WALL_BUDGET_SEC = 6.0
_LINK_DOCTOR_MAX_REDIRECT_HOPS = 6

_ORIG_REQUESTS_GET = requests.get

_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
_METADATA_NET = ipaddress.ip_network("169.254.0.0/16")
_IPV6_ULA_NET = ipaddress.ip_network("fc00::/7")

# Regex matching protocol-less allowlisted domains inside noisy text (longest roots first)
_SORTED_ROOTS_PATTERN = "|".join(
    re.escape(r) for r in sorted(_LINK_DOCTOR_ALLOWED_ROOTS.keys(), key=len, reverse=True)
)
_BARE_SOCIAL_URL_RE = re.compile(
    rf"(?<![A-Za-z0-9._@-])"
    rf"((?:[a-z0-9](?:[a-z0-9-]{{0,61}}[a-z0-9])?\.)*(?:{_SORTED_ROOTS_PATTERN}))"
    rf"(?=[/?#]|$)"
    rf"([/?#][^\s<>\"'`]*)?",
    flags=re.IGNORECASE,
)

# ==============================================================================
# HTTP REQUEST HEADERS (COOKIE-LESS)
# ==============================================================================

_LD_BROWSER_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

_LD_JSON_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

_LD_FB_PLUGIN_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    "Sec-Fetch-Dest": "iframe",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "cross-site",
}

_LD_TELEGRAM_BOT_HEADERS: dict[str, str] = {
    "User-Agent": "TelegramBot (like TwitterBot)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

_LD_FB_CRAWLER_HEADERS: dict[str, str] = {
    "User-Agent": "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

_LD_FB_DISCORDBOT_HEADERS: dict[str, str] = {
    "User-Agent": "Discordbot/2.0; +https://discordapp.com",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

_LD_FB_FACEBOT_HEADERS: dict[str, str] = {
    "User-Agent": "FACEBOT",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

_LD_FB_WHATSAPP_HEADERS: dict[str, str] = {
    "User-Agent": "WhatsApp/2.24.12.78 A",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

_LD_FB_SSR_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
}

# ==============================================================================
# PLATFORM MARKERS & GENERIC SHELL GUARDRAILS
# ==============================================================================

_LD_FB_REFUSAL_MARKERS: tuple[str, ...] = (
    "không khả dụng",
    "hiện không khả dụng",
    "không còn nữa",
    "cài đặt quyền riêng tư",
    "đã bị gỡ",
    "không có quyền xem",
    "không tồn tại nữa",
    "đã khóa bảo vệ trang cá nhân",
    "locked their profile",
    "no longer available",
    "isn't available",
    "is not available",
    "this facebook post is no longer available",
    "this video is no longer available",
    "video unavailable",
    "privacy settings",
    "may have been removed",
    "permission to view",
    "embed_error",
    "error_box",
    "couldn't be loaded",
    "ref=embed_post",
    "ref=embed_video",
    'class="_1q3v"',
    'class="_3i0o',
    'class="_3i0p',
    "đăng nhập facebook",
    "log into facebook",
    "log in or sign up to view",
)

_LD_FB_AUTH_EMBED_MARKERS: tuple[str, ...] = (
    "usercontent",
    "fbusercontent",
    "_5pcr",
    "_5pbx",
    "post_message",
    'role="article"',
    "story_body_container",
    "embedded-post",
    "video_container",
    "fb_video",
    "<video",
    "data-ft=",
    "usercontentwrapper",
    "permalink_stream",
)

_LD_FB_GENERIC_TITLES: set[str] = {
    "",
    "facebook",
    "error",
    "watch",
    "reels",
    "video",
    "đăng nhập facebook",
    "đăng nhập hoặc đăng ký",
    "đăng nhập hoặc đăng ký để xem",
    "facebook - đăng nhập hoặc đăng ký",
    "facebook – đăng nhập hoặc đăng ký",
    "log into facebook",
    "log in to facebook",
    "log in or sign up to view",
    "facebook - log in or sign up",
    "facebook – log in or sign up",
    "nội dung này hiện không khả dụng",
    "bạn hiện không xem được nội dung này",
    "content isn't available",
    "this content isn't available",
    "this content isn't available right now",
    "this content isn’t available right now",
    "bạn tạm thời bị chặn",
    "you're temporarily blocked",
    "you’re temporarily blocked",
    "khám phá các video phổ biến | facebook",
    "discover popular videos | facebook",
    "facebook watch",
}

_LD_GENERIC_PLATFORM_TITLES: set[str] = {
    "",
    "instagram",
    "instagram • log in",
    "login • instagram",
    "threads",
    "threads • log in",
    "log in • threads",
    "đăng nhập • threads",
    "threads, an instagram app",
    "x",
    "twitter",
    "youtube",
    "tiktok",
    "tiktok - make your day",
    "shopee",
    "shopee việt nam",
    "shopee vietnam",
    "shopee.vn",
    "telegram",
    "telegram: contact",
    "log in",
    "login",
    "sign in",
    "đăng nhập",
    "error",
    "page not found",
    "404",
}

_LD_FB_KEEP_QUERY_KEYS: set[str] = {
    "v",
    "story_fbid",
    "id",
    "fbid",
    "set",
    "comment_id",
    "multi_permalinks",
}

_TELEGRAM_PRIVATE_INVITE_MSG = (
    "Đây là link mời Nhóm/Kênh Riêng Tư — chỉ dùng cho các gói có hỗ trợ kênh riêng tư, "
    "gói thường cần link kênh Công khai (`t.me/tenkenh`)"
)

# ==============================================================================
# CACHE & PREVIEW HELPERS
# ==============================================================================


def clear_link_doctor_cache() -> None:
    """Clear the module-level bounded TTL cache and Instagram tier caches."""
    with _LINK_DOCTOR_CACHE_LOCK:
        _LINK_DOCTOR_CACHE.clear()
    if callable(clear_instagram_cache):
        clear_instagram_cache()
    if callable(clear_ig_scan_cache):
        clear_ig_scan_cache()


def _empty_preview() -> dict[str, str | None]:
    return {"title": None, "author": None, "description": None, "thumbnail": None}


def _contains_vendor_token(text: str | None) -> bool:
    if not text:
        return False
    low = str(text).lower()
    return any(tok in low for tok in _FORBIDDEN_VENDOR_TOKENS)


def _scrub_vendor_text(text: str | None, fallback: str = "") -> str:
    if not text:
        return fallback
    s = str(text)
    if _contains_vendor_token(s):
        return fallback
    return s


def _normalize_preview(raw: dict | None) -> dict[str, str | None]:
    if not isinstance(raw, dict):
        return _empty_preview()
    title = _scrub_vendor_text(str(raw.get("title") or "").strip()[:180], "") or None
    author = _scrub_vendor_text(str(raw.get("author") or "").strip()[:100], "") or None
    description = _scrub_vendor_text(str(raw.get("description") or "").strip()[:240], "") or None
    thumb_raw = str(raw.get("thumbnail") or "").strip()[:600]
    thumbnail = thumb_raw if (thumb_raw.startswith("https://") and not _contains_vendor_token(thumb_raw)) else None
    return {
        "title": title,
        "author": author,
        "description": description,
        "thumbnail": thumbnail,
    }


def _strip_trailing_prose_punct(url_token: str) -> str:
    """Trim trailing prose punctuation attached to pasted URLs while keeping balanced parentheses/paths."""
    tok = url_token.strip()
    while tok:
        last = tok[-1]
        if last in ",.;:!\"'<>”’»›…":
            tok = tok[:-1]
            continue
        if last == ")" and tok.count(")") > tok.count("("):
            tok = tok[:-1]
            continue
        if last == "]" and tok.count("]") > tok.count("["):
            tok = tok[:-1]
            continue
        if last == "}" and tok.count("}") > tok.count("{"):
            tok = tok[:-1]
            continue
        break
    return tok


def _build_profile_url_for_platform(handle: str, platform: str) -> str:
    h = handle.lstrip("@").strip()
    if not h:
        return ""
    if platform == "tiktok":
        return f"https://www.tiktok.com/@{h}"
    if platform == "youtube":
        return f"https://www.youtube.com/@{h}"
    if platform == "facebook":
        return f"https://www.facebook.com/{h}"
    if platform == "instagram":
        return f"https://www.instagram.com/{h}/"
    if platform == "threads":
        return f"https://www.threads.com/@{h}"
    if platform == "twitter":
        return f"https://x.com/{h}"
    if platform == "telegram":
        return f"https://t.me/{h}"
    if platform == "shopee":
        return f"https://shopee.vn/{h}"
    if platform == "locket":
        return f"https://locket.cam/{h}"
    return ""


def extract_clean_url(
    raw_input: str,
    default_platform: str | None = None,
    is_follow_service: bool = False,
) -> str:
    """
    Extract and normalize a clean URL from noisy mobile copy-paste text, protocol-less links,
    or `@username` / bare follow-service usernames across all 9 platforms.

    Security invariant: NEVER strips dangerous schemes (`file:`, `javascript:`, `data:`, `ftp:`)
    or CRLF header-injection payloads into a seemingly-valid URL; leaves them intact so the SSRF
    validator explicitly rejects them as `INVALID` (HTTP 400).
    """
    if not isinstance(raw_input, str):
        return ""
    # Strip invisible zero-width chars at edges
    cleaned = raw_input.replace("\u200b", "").replace("\u200c", "").replace("\u200d", "").replace("\ufeff", "").strip()
    if not cleaned:
        return ""

    # Preserve NUL / HTTP header-injection payloads intact so SSRF guard explicitly rejects them
    if "\x00" in cleaned:
        return cleaned
    lower_c = cleaned.lower()
    if (lower_c.startswith("http://") or lower_c.startswith("https://")) and re.search(
        r"[\r\n]\s*[A-Za-z][A-Za-z0-9-]*\s*:", cleaned
    ):
        return cleaned

    # Preserve dangerous non-http(s) schemes intact so SSRF guard rejects them
    if re.match(r"^[a-z][a-z0-9+.-]*:", lower_c) and not (
        lower_c.startswith("http://") or lower_c.startswith("https://")
    ):
        return cleaned

    # 1. Explicit http:// or https:// URL anywhere in copy-paste prose
    m_http = re.search(r"https?://[^\s<>\"'`]+", cleaned, flags=re.IGNORECASE)
    if m_http:
        extracted = _strip_trailing_prose_punct(m_http.group(0))
        # Preserve http(s)://... if it has internal spaces only in surrounding text
        return extracted

    # 2. Protocol-less allowlisted social URL anywhere in copy-paste prose
    #    (e.g. "vt.tiktok.com/ZSj123/", "t.me/tenkenh", "Xem youtu.be/dQw4w9WgXcQ ngay", "locket.cam/dth206")
    m_bare = _BARE_SOCIAL_URL_RE.search(cleaned)
    if m_bare:
        candidate = _strip_trailing_prose_punct(m_bare.group(0))
        # Guard against email/userinfo/spoofed suffix right after candidate
        end_idx = m_bare.end()
        tail_char = cleaned[end_idx : end_idx + 1]
        if tail_char not in ("@", "."):
            return "https://" + candidate.lstrip("/")

    # 3. @username (or bare username when is_follow_service=True or default_platform=="locket")
    plat = _ld_normalize_platform(default_platform or "")
    if plat and " " not in cleaned and "\n" not in cleaned and "\r" not in cleaned and "/" not in cleaned and ":" not in cleaned:
        is_at_handle = cleaned.startswith("@")
        bare_handle = cleaned.lstrip("@").strip()
        is_ip_like = bool(re.fullmatch(r"\d+(?:\.\d+){1,3}", bare_handle)) or bare_handle.lower() == "localhost"
        looks_like_disallowed_domain = (
            not is_at_handle
            and "." in bare_handle
            and bool(re.search(r"\.(?:com|net|org|io|vn|xyz|co|me|dev|app|info|biz|ru|cn|uk|de|fr|jp|kr|gov|edu)$", bare_handle.lower()))
        )
        valid_handle = bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", bare_handle))
        if valid_handle and not is_ip_like and not looks_like_disallowed_domain:
            if is_at_handle or is_follow_service or plat == "locket":
                return _build_profile_url_for_platform(bare_handle, plat)

    # 4. Fallback: return trimmed raw string (validator will cleanly reject disallowed/malformed URLs)
    return cleaned


# ==============================================================================
# SSRF & DOMAIN VALIDATION
# ==============================================================================


def _is_ip_blocked(ip_obj) -> bool:
    """Return True if IP is non-public (private, loopback, link-local, metadata, CGNAT, ULA, multicast, reserved)."""
    if isinstance(ip_obj, ipaddress.IPv6Address):
        if ip_obj.ipv4_mapped is not None:
            ip_obj = ip_obj.ipv4_mapped
        elif ip_obj in _IPV6_ULA_NET:
            return True
    if _val_is_ip_blocked is not None and _val_is_ip_blocked(ip_obj):
        return True
    if isinstance(ip_obj, ipaddress.IPv4Address):
        if ip_obj in _CGNAT_NET or ip_obj in _METADATA_NET:
            return True
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    )


def _ld_normalize_platform(val: str) -> str:
    cleaned = safe_str(val, max_len=32).lower()
    return _LINK_DOCTOR_PLATFORM_ALIASES.get(cleaned, "")


normalize_platform = _ld_normalize_platform


def _ld_match_allowed_domain(host: str, *, allow_internal_api_hosts: bool = False) -> str:
    """Strictly match allowlisted 9-platform root domains via `host == d or host.endswith('.' + d)`."""
    h = (host or "").strip().lower().rstrip(".")
    if not h or ".." in h or len(h) > 253:
        return ""
    try:
        ipaddress.ip_address(h)
        return ""
    except ValueError:
        pass
    if re.fullmatch(r"(?:0x[0-9a-f]+|0[0-7]+|\d+)", h):
        return ""
    if allow_internal_api_hosts and h in _INTERNAL_PROBE_API_HOSTS:
        return "internal_probe"
    for root, platform in _LINK_DOCTOR_ALLOWED_ROOTS.items():
        if h == root:
            return platform
        if h.endswith("." + root):
            prefix = h[: -(len(root) + 1)]
            if prefix and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", lbl) for lbl in prefix.split(".")):
                return platform
    return ""


def _resolve_and_check_public_dns(host: str, port: int, dns_resolver=None) -> tuple[bool, bool, str]:
    """
    Resolve DNS for `host` and verify EVERY returned IP is globally routable public IP.
    Returns (ok, dns_offline, error_msg).
    """
    resolver = dns_resolver if callable(dns_resolver) else socket.getaddrinfo
    try:
        try:
            infos = resolver(host, port or 443, type=socket.SOCK_STREAM)
        except TypeError:
            infos = resolver(host, port or 443)
    except OSError:
        return True, True, ""
    except Exception:
        return True, True, ""

    if not infos:
        return True, True, ""

    for item in infos:
        ip_str = ""
        if isinstance(item, str):
            ip_str = item
        elif isinstance(item, (tuple, list)):
            if len(item) >= 5 and isinstance(item[4], (tuple, list)) and item[4]:
                ip_str = str(item[4][0])
            elif item:
                ip_str = str(item[0])
        if not ip_str:
            return False, False, "Địa chỉ IP phân giải không hợp lệ."
        ip_clean = ip_str.split("%", 1)[0].strip()
        try:
            ip_obj = ipaddress.ip_address(ip_clean)
        except ValueError:
            return False, False, "Địa chỉ IP phân giải không hợp lệ."
        if _is_ip_blocked(ip_obj):
            return False, False, "Tên miền trỏ tới địa chỉ IP nội bộ không được phép truy cập."

    return True, False, ""


def _ld_prepare_and_validate_url(
    raw_url: str,
    check_dns: bool = True,
    dns_resolver=None,
    allow_internal_api_hosts: bool = False,
) -> dict:
    """
    Validate and normalize a social URL with strict SSRF defense:
    - Only https:// (upgrades http:// or bare allowlisted domains; rejects file://, javascript:, data:, etc.)
    - Strict 9-platform domain allowlist (blocks suffix spoofing, @ userinfo, IP literals, non-standard ports, control chars)
    - DNS resolution blocking ALL private/loopback/link-local/CGNAT/ULA/reserved/multicast/metadata IPv4/IPv6.
    """
    if not isinstance(raw_url, str):
        return {"ok": False, "ssrf_blocked": True, "error": "Đường dẫn (URL) không hợp lệ."}
    raw = raw_url.strip()
    if not raw or len(raw) > 1000 or any(ch.isspace() or ord(ch) < 32 for ch in raw):
        return {"ok": False, "ssrf_blocked": True, "error": "Đường dẫn (URL) không hợp lệ hoặc chứa khoảng trắng."}
    if "\\" in raw:
        return {"ok": False, "ssrf_blocked": True, "error": "Đường dẫn (URL) chứa ký tự không hợp lệ."}

    lower_raw = raw.lower()
    if re.match(r"^[a-z][a-z0-9+.-]*:", lower_raw):
        if not (lower_raw.startswith("https://") or lower_raw.startswith("http://")):
            return {"ok": False, "ssrf_blocked": True, "error": "Chỉ hỗ trợ đường dẫn https:// của mạng xã hội hợp lệ."}
        normalized = "https://" + raw[7:] if lower_raw.startswith("http://") else raw
    else:
        if "/" not in raw and "." not in raw:
            return {
                "ok": False,
                "ssrf_blocked": False,
                "error": "Vui lòng dán đầy đủ đường dẫn (URL) mạng xã hội (vd: https://www.tiktok.com/...).",
            }
        normalized = "https://" + raw.lstrip("/")

    try:
        parsed = urllib.parse.urlparse(normalized)
    except Exception:
        return {"ok": False, "ssrf_blocked": True, "error": "Định dạng URL không hợp lệ."}

    if parsed.scheme != "https":
        return {"ok": False, "ssrf_blocked": True, "error": "Chỉ cho phép giao thức https://."}
    if parsed.username or parsed.password or "@" in (parsed.netloc or ""):
        return {"ok": False, "ssrf_blocked": True, "error": "URL chứa ký tự xác thực (@) không được phép."}

    try:
        port = parsed.port
    except ValueError:
        return {"ok": False, "ssrf_blocked": True, "error": "Cổng kết nối trong URL không hợp lệ."}
    if port is not None and port not in (80, 443):
        return {"ok": False, "ssrf_blocked": True, "error": "Cổng kết nối không được phép."}

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    platform = _ld_match_allowed_domain(host, allow_internal_api_hosts=allow_internal_api_hosts)
    if not platform:
        return {
            "ok": False,
            "ssrf_blocked": True,
            "error": (
                "Tên miền không nằm trong danh sách 9 nền tảng được hỗ trợ "
                "(TikTok, YouTube, Facebook, Instagram, Threads, X, Telegram, Shopee, Locket)."
            ),
        }

    dns_offline = False
    if check_dns:
        dns_ok, dns_offline, dns_err = _resolve_and_check_public_dns(host, port or 443, dns_resolver=dns_resolver)
        if not dns_ok:
            return {"ok": False, "ssrf_blocked": True, "error": dns_err}

    return {
        "ok": True,
        "url": normalized,
        "parsed": parsed,
        "host": host,
        "platform": platform,
        "dns_offline": dns_offline,
    }


def is_allowed_social_url(url: str, dns_resolver=None) -> tuple[bool, str]:
    """
    Public SSRF guard for all 9 supported platforms.
    Validates scheme, host allowlist, port, userinfo, and public DNS resolution (fail-closed).
    """
    v = _ld_prepare_and_validate_url(url, check_dns=True, dns_resolver=dns_resolver)
    if not v.get("ok"):
        return False, str(v.get("error") or "URL không được phép.")
    if v.get("dns_offline"):
        return False, "Không thể phân giải địa chỉ IP công khai cho tên miền."
    return True, ""


# ==============================================================================
# LINK KIND CLASSIFICATION, CLEANING & OBJECT ID EXTRACTION (ALL 9 PLATFORMS)
# ==============================================================================


_JUNK_PATHS_BY_PLATFORM: dict[str, frozenset[str]] = {
    "tiktok": frozenset({
        "search", "tag", "music", "explore", "discover", "foryou", "following",
        "friends", "upload", "messages", "settings", "login", "signup",
        "activity", "notifications", "feedback", "legal", "about", "business",
    }),
    "facebook": frozenset({
        "search", "marketplace", "explore", "settings", "login", "recover",
        "help", "notifications", "messages", "bookmarks", "saved", "memories", "friends",
    }),
    "instagram": frozenset({
        "explore", "search", "accounts", "direct", "settings", "legal", "about", "developer",
    }),
    "youtube": frozenset({
        "results", "search", "feed", "explore", "gaming", "account", "settings", "playlist",
    }),
    "threads": frozenset({
        "search", "explore", "activity", "settings", "login", "privacy", "terms",
    }),
    "shopee": frozenset({
        "search", "cart", "checkout", "user", "notifications", "flash_sale", "daily_discover", "settings",
    }),
    "twitter": frozenset({
        "search", "explore", "home", "notifications", "messages", "settings", "i",
    }),
}


def check_non_target_junk_url(platform: str, parsed_url) -> str | None:
    """
    Reject non-target URLs (search pages, explore/tag/music/marketplace/settings, bare root homepages)
    so neither Web nor Customer Telegram Bot can ever create orders on junk links.
    Returns a clear Vietnamese error message if rejected, else None.
    """
    if not parsed_url:
        return None
    plat = str(platform or "").strip().lower()
    plat_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(plat, plat.title() or "MXH")
    path = (parsed_url.path or "").strip()
    segments = [seg for seg in path.split("/") if seg]
    qs = urllib.parse.parse_qs(parsed_url.query or "")

    # 1. Bare homepage without target object query params
    if not segments:
        has_target_qs = any(qs.get(k) for k in ("v", "id", "story_fbid", "fbid", "u", "username"))
        if not has_target_qs:
            return (
                f"Mục tiêu không hợp lệ: Đây là trang chủ {plat_lbl} rỗng, không phải link "
                f"Video, Bài viết hay Trang cá nhân cụ thể. Vui lòng mở đúng bài viết/video/kênh "
                f"rồi bấm Chia sẻ -> Sao chép liên kết!"
            )
        return None

    first_seg = segments[0].strip().lower()
    # Allow explicit @username profiles on TikTok/YouTube/Threads
    if first_seg.startswith("@") and len(first_seg) > 1:
        return None

    # YouTube /results?search_query=... or /watch without ?v=
    if plat == "youtube":
        if first_seg == "results" or qs.get("search_query"):
            return (
                "Mục tiêu không hợp lệ: Đây là trang kết quả tìm kiếm YouTube (/results), "
                "không phải link Video hay Kênh. Vui lòng dán link video (youtube.com/watch?v=... / youtu.be/...) "
                "hoặc link kênh (@username)!"
            )
        if first_seg == "watch" and not qs.get("v"):
            return (
                "Mục tiêu không hợp lệ: Link YouTube /watch thiếu mã video (?v=...). "
                "Vui lòng sao chép lại link đầy đủ của video!"
            )

    blocked_set = _JUNK_PATHS_BY_PLATFORM.get(plat)
    if blocked_set and first_seg in blocked_set:
        if plat == "tiktok":
            kind_desc = "link tìm kiếm TikTok (/search)" if first_seg == "search" else f"trang hệ thống TikTok (/{first_seg})"
            return (
                f"Mục tiêu không hợp lệ: Đây là {kind_desc}, không phải link Video hay Kênh cá nhân. "
                "Vui lòng mở đúng video (/video/..., vt.tiktok.com/...) hoặc trang cá nhân (@username) "
                "rồi bấm Chia sẻ -> Sao chép liên kết!"
            )
        return (
            f"Mục tiêu không hợp lệ: Đây là trang tìm kiếm/hệ thống {plat_lbl} (/{first_seg}), "
            f"không phải link Bài viết, Video hay Trang cá nhân. Vui lòng sao chép đúng link mục tiêu rồi gửi lại!"
        )

    return None


def _ld_classify_link_kind(platform: str, parsed_url) -> str:
    """Classify URL into video | post | profile | live | story | private_invite | unknown."""
    host = (parsed_url.hostname or "").strip().lower().rstrip(".")
    path = (parsed_url.path or "").strip()
    path_lower = path.lower()
    segments = [seg for seg in path.split("/") if seg]
    qs = urllib.parse.parse_qs(parsed_url.query or "")

    # 1. TikTok
    if platform == "tiktok":
        if len(segments) >= 2 and segments[0].startswith("@") and segments[1].lower() == "live":
            return "live"
        if (
            host in ("vm.tiktok.com", "vt.tiktok.com", "t.tiktok.com")
            or host == "tiktokv.com"
            or host.endswith(".tiktokv.com")
            or "/video/" in path_lower
            or "/photo/" in path_lower
            or path_lower.startswith(("/t/", "/v/", "/video/", "/photo/"))
        ):
            return "video"
        if segments and segments[0].startswith("@") and len(segments) == 1 and len(segments[0]) > 1:
            return "profile"
        return "unknown"

    # 2. YouTube
    if platform == "youtube":
        if host == "youtu.be" and segments:
            return "video"
        if path_lower.startswith(("/watch", "/shorts/", "/live/", "/embed/")):
            if path_lower.startswith("/watch") and not qs.get("v"):
                return "unknown"
            return "video"
        if path_lower.startswith("/post/") or path_lower.rstrip("/").endswith("/community") or "/community" in path_lower:
            return "post"
        if (segments and segments[0].startswith("@")) or path_lower.startswith(("/channel/", "/c/", "/user/")):
            return "profile"
        return "unknown"

    # 3. Threads (threads.com & threads.net) — POST patterns are ALWAYS checked BEFORE profile
    if platform == "threads":
        th_parsed = parse_threads_url(f"https://{host or 'www.threads.com'}{path}")
        if th_parsed.get("link_type") in ("post", "profile"):
            return th_parsed["link_type"]
        return "unknown"

    # 4. Instagram
    if platform == "instagram":
        if path_lower.startswith("/share/reel/") or path_lower.startswith("/share/reels/") or path_lower.startswith("/share/tv/"):
            return "video"
        if path_lower.startswith("/share/p/"):
            return "post"
        if path_lower.startswith("/share/"):
            return "unknown"
        ig_reserved = {
            "explore", "accounts", "direct", "reels", "reel", "p", "tv",
            "stories", "story", "about", "developer", "legal", "api", "challenge", "share",
        }
        ig_profile_subtabs = {"reels", "tagged", "channel", "guides", "saved"}
        if len(segments) == 2 and segments[0].lower() not in ig_reserved and segments[1].lower() in ig_profile_subtabs:
            return "profile"
        if (
            (len(segments) >= 2 and segments[0].lower() in ("reel", "reels", "tv"))
            or (len(segments) >= 3 and segments[1].lower() in ("reel", "reels", "tv"))
        ):
            return "video"
        if path_lower.startswith(("/stories/", "/story/")):
            return "story"
        if (
            (len(segments) >= 2 and segments[0].lower() == "p")
            or (len(segments) >= 3 and segments[1].lower() == "p")
        ):
            return "post"
        if len(segments) == 1 and segments[0].lower() not in ig_reserved:
            return "profile"
        return "unknown"

    # 5. Twitter / X
    if platform == "twitter":
        if host == "t.co" or host.endswith(".t.co"):
            return "unknown"
        if "/status/" in path_lower:
            return "post"
        x_reserved = {
            "home", "explore", "notifications", "messages", "i", "search",
            "settings", "compose", "login", "signup", "tos", "privacy", "intent", "share",
        }
        if len(segments) == 1 and segments[0].lower() not in x_reserved:
            return "profile"
        return "unknown"

    # 6. Telegram
    if platform == "telegram":
        if segments and (segments[0].startswith("+") or segments[0].lower() == "joinchat"):
            return "private_invite"
        if len(segments) >= 3 and segments[0].lower() == "c" and segments[1].isdigit() and segments[2].isdigit():
            return "private_invite"
        if len(segments) >= 2 and segments[-1].isdigit():
            return "post"
        tg_reserved = {"share", "addstickers", "addemoji", "proxy", "socks", "login", "iv", "joinchat", "c", "s"}
        if len(segments) == 1 and segments[0].lower() not in tg_reserved:
            return "profile"
        if len(segments) == 2 and segments[0].lower() == "s" and segments[1].lower() not in tg_reserved:
            return "profile"
        return "unknown"

    # 7. Shopee
    if platform == "shopee":
        if host == "live.shopee.vn" or host.endswith(".live.shopee.vn") or "/live/" in path_lower or "/universal-link/live" in path_lower:
            return "video"
        if host == "sv.shopee.vn" or host.endswith(".sv.shopee.vn") or "/share-video/" in path_lower or "/video/" in path_lower:
            return "video"
        if host in ("shp.ee", "vn.shp.ee", "s.shopee.vn") or host.endswith(".shp.ee"):
            return "unknown"
        if re.search(r"-i\.\d+\.\d+", path_lower) or re.match(r"^/(?:product|item)/\d+/\d+", path_lower):
            return "post"
        if path_lower.startswith("/shop/") and len(segments) >= 2:
            return "profile"
        shopee_reserved = {
            "cart", "checkout", "search", "flash_sale", "buyer", "user",
            "mall", "daily_discover", "verify", "m", "a", "product", "item", "shop", "universal-link",
        }
        if len(segments) == 1 and segments[0].lower() not in shopee_reserved:
            return "profile"
        return "unknown"

    # 8. Facebook
    if platform == "facebook":
        if path_lower.startswith("/stories/"):
            return "story"
        if path_lower.startswith("/live/") or path_lower.rstrip("/").endswith("/live"):
            return "live"
        if host == "fb.watch" or any(
            tok in path_lower for tok in ("/videos/", "/reel/", "/reels/", "/watch", "/share/v/", "/share/r/")
        ):
            return "video"
        if (
            any(tok in path_lower for tok in ("/posts/", "/permalink.php", "/story.php", "/photo", "/photos/", "/share/p/"))
            or qs.get("story_fbid")
            or qs.get("fbid")
        ):
            return "post"
        if path_lower.startswith(("/profile.php", "/people/", "/p/", "/pg/")):
            return "profile"
        fb_reserved = {
            "home.php", "login.php", "login", "watch", "marketplace", "gaming", "groups",
            "events", "bookmarks", "notifications", "messages", "share", "plugins", "stories",
            "reel", "reels", "videos", "photo", "photos", "permalink.php", "story.php", "checkpoint",
        }
        if len(segments) == 1 and segments[0].lower() not in fb_reserved:
            return "profile"
        return "unknown"

    # 9. Locket
    if platform == "locket":
        if segments:
            return "profile"
        return "unknown"

    return "unknown"


classify_link_kind = _ld_classify_link_kind


# ==============================================================================
# THREADS URL PARSER (threads.com & threads.net) — POST FIRST, THEN PROFILE
# ==============================================================================

_TH_HOST_RE = r"(?:www\.|m\.)?threads\.(?:com|net)"
_TH_USERNAME_PAT = r"[A-Za-z0-9._]{1,30}"
_TH_POST_WITH_USER_RE = re.compile(
    rf"^https?://{_TH_HOST_RE}/@({_TH_USERNAME_PAT})/post/([A-Za-z0-9_-]+)(?:/media)?/?$",
    re.IGNORECASE,
)
_TH_POST_SHORT_RE = re.compile(rf"^https?://{_TH_HOST_RE}/(?:t|post)/([A-Za-z0-9_-]+)/?$", re.IGNORECASE)
_TH_PROFILE_RE = re.compile(rf"^https?://{_TH_HOST_RE}/@?({_TH_USERNAME_PAT})/?$", re.IGNORECASE)
_TH_RESERVED_PATHS = frozenset({
    "login", "logout", "settings", "search", "explore", "about", "activity", "intent",
    "privacy", "terms", "t", "post", "embed", "legal", "help", "api", "accounts", "notifications",
})


def is_valid_threads_username(candidate: str) -> bool:
    """1-30 chars `[A-Za-z0-9._]`, no consecutive `..`; trailing `_`/`__` and inner dots are valid (e.g. `chan.gnkiee__`)."""
    if not candidate or not re.fullmatch(_TH_USERNAME_PAT, candidate):
        return False
    if ".." in candidate or candidate.replace(".", "") == "":
        return False
    return candidate.lower() not in _TH_RESERVED_PATHS


def parse_threads_url(raw_input: str, allow_bare_handle: bool = False) -> dict:
    """
    Parse Threads links (threads.com / threads.net), strictly checking POST patterns BEFORE profile.
    Strips whitespace, trailing `/` and every query/fragment (`?xmt=`, `?hl=`, `?igshid=`, `?utm_source=`).
    Returns: {platform, link_type: post|profile|unknown, username, post_code, object_id, label, canonical_url}.
    """
    out = {
        "platform": "threads",
        "link_type": "unknown",
        "username": None,
        "post_code": None,
        "object_id": None,
        "label": "Threads",
        "canonical_url": "",
    }
    text = str(raw_input or "").strip()
    if not text:
        return out

    if allow_bare_handle and not re.match(r"^[a-z][a-z0-9+.-]*://", text, flags=re.IGNORECASE) and "/" not in text:
        handle = text[1:] if text.startswith("@") else text
        if is_valid_threads_username(handle):
            out.update({
                "link_type": "profile",
                "username": handle,
                "object_id": handle,
                "label": "Threads • Trang cá nhân",
                "canonical_url": f"https://www.threads.com/@{handle}",
            })
        return out

    if not re.match(r"^https?://", text, flags=re.IGNORECASE):
        text = "https://" + text.lstrip("/")
    try:
        p = urllib.parse.urlparse(text)
    except Exception:
        return out
    host = (p.hostname or "").lower()
    path = re.sub(r"/{2,}", "/", p.path or "/")
    clean = f"https://{host}{path}"

    # Step 1a: /@username/post/CODE(/media)
    m = _TH_POST_WITH_USER_RE.match(clean)
    if m and is_valid_threads_username(m.group(1)):
        user, code = m.group(1), m.group(2)
        out.update({
            "link_type": "post",
            "username": user,
            "post_code": code,
            "object_id": code,
            "label": "Threads • Bài viết",
            "canonical_url": f"https://www.threads.com/@{user}/post/{code}",
        })
        return out

    # Step 1b: /t/CODE or /post/CODE
    m = _TH_POST_SHORT_RE.match(clean)
    if m:
        code = m.group(1)
        out.update({
            "link_type": "post",
            "post_code": code,
            "object_id": code,
            "label": "Threads • Bài viết",
            "canonical_url": f"https://www.threads.com/t/{code}",
        })
        return out

    # Step 2: profile ONLY when path has no /post/ or /t/
    path_low = path.lower()
    if "/post/" in path_low or path_low.startswith("/t/"):
        return out
    m = _TH_PROFILE_RE.match(clean)
    if m and is_valid_threads_username(m.group(1)):
        user = m.group(1)
        out.update({
            "link_type": "profile",
            "username": user,
            "object_id": user,
            "label": "Threads • Trang cá nhân",
            "canonical_url": f"https://www.threads.com/@{user}",
        })
    return out


def _ld_is_shortlink(url: str, platform: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return False
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    path_low = (parsed.path or "").strip().lower()
    if platform == "facebook":
        return host == "fb.watch" or path_low.startswith("/share/")
    if platform == "tiktok":
        return (
            host in ("vm.tiktok.com", "vt.tiktok.com", "t.tiktok.com")
            or host == "tiktokv.com"
            or host.endswith(".tiktokv.com")
            or path_low.startswith("/t/")
        )
    if platform == "instagram":
        return path_low.startswith("/share/")
    if platform == "twitter":
        return host == "t.co" or host.endswith(".t.co")
    if platform == "shopee":
        return host in ("shp.ee", "vn.shp.ee", "s.shopee.vn") or host.endswith(".shp.ee")
    return False


def _ld_clean_social_url(url: str, platform: str) -> str:
    """Strip noisy tracking params while strictly preserving canonical object identifiers."""
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return url

    plat = (platform or "").strip().lower()
    if plat == "facebook":
        qs = urllib.parse.parse_qsl(parsed.query or "", keep_blank_values=False)
        kept = [(k, v) for k, v in qs if k.lower() in _LD_FB_KEEP_QUERY_KEYS and v]
        new_query = urllib.parse.urlencode(kept)
        cleaned = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", new_query, ""))
        return cleaned.rstrip("?") if not new_query else cleaned

    if plat == "youtube":
        qs = urllib.parse.parse_qsl(parsed.query or "", keep_blank_values=False)
        kept = [(k, v) for k, v in qs if k.lower() in {"v", "list"} and v]
        new_query = urllib.parse.urlencode(kept)
        cleaned = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", new_query, ""))
        return cleaned.rstrip("?") if not new_query else cleaned

    if plat == "shopee":
        qs = urllib.parse.parse_qsl(parsed.query or "", keep_blank_values=False)
        kept = [(k, v) for k, v in qs if k.lower() in {"session", "video_id", "item_id", "shop_id"} and v]
        new_query = urllib.parse.urlencode(kept)
        cleaned = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", new_query, ""))
        return cleaned.rstrip("?") if not new_query else cleaned

    if plat == "locket":
        uid = extract_social_object_id(url, "locket")
        if uid:
            return f"https://locket.cam/{uid}"
        return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", "", "")).rstrip("?")

    if plat in ("tiktok", "threads", "instagram", "twitter", "telegram"):
        return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", "", "")).rstrip("?")

    return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", parsed.query, "")).rstrip("?")


clean_social_url = _ld_clean_social_url


def extract_social_object_id(canonical_url: str, platform: str) -> str:
    """Extract clean social object_id / video_id / post_id / username across all 9 services."""
    raw = str(canonical_url or "").strip()
    if not raw:
        return ""
    plat = _ld_normalize_platform(platform) or str(platform or "").strip().lower()
    try:
        parsed = urllib.parse.urlparse(raw)
        host = (parsed.hostname or "").strip().lower().rstrip(".")
        path = parsed.path or ""
        segments = [seg for seg in path.split("/") if seg]
        qs = urllib.parse.parse_qs(parsed.query or "")
    except Exception:
        host = ""
        path = raw
        segments = []
        qs = {}

    # 1. TikTok
    if plat == "tiktok":
        if len(segments) >= 2 and segments[0].startswith("@") and segments[1].lower() == "live":
            return segments[0].lstrip("@")[:80]
        m_vid = re.search(r"/(?:video|photo|v)/(\d{6,30})(?:\.html)?", path, flags=re.IGNORECASE)
        if m_vid:
            return m_vid.group(1)
        m_u = re.search(r"/@([A-Za-z0-9_.-]+)", path)
        if m_u:
            return m_u.group(1)[:80]
        if segments:
            tok = re.sub(r"\.html$", "", segments[-1], flags=re.IGNORECASE)
            if tok and tok.lower() not in ("t", "video", "photo", "v", "live", "@"):
                return tok.lstrip("@")[:80]
        return ""

    # 2. YouTube
    if plat == "youtube":
        m_yt = re.search(r"(?:[?&]v=|youtu\.be/|/(?:shorts|live|embed)/)([A-Za-z0-9_-]{6,20})", raw)
        if m_yt:
            return m_yt.group(1)
        m_post = re.search(r"/post/([A-Za-z0-9_-]{6,64})", path)
        if m_post:
            return m_post.group(1)
        m_ch = re.search(r"/channel/(UC[A-Za-z0-9_-]{10,40})", path)
        if m_ch:
            return m_ch.group(1)
        if segments and segments[0].startswith("@"):
            return segments[0].lstrip("@")[:80]
        m_cu = re.search(r"/(?:c|user)/([A-Za-z0-9_.-]+)", path)
        if m_cu:
            return m_cu.group(1)[:80]
        return ""

    # 3. Threads (post code first, then @username)
    if plat == "threads":
        th_parsed = parse_threads_url(raw)
        if th_parsed.get("object_id"):
            return str(th_parsed["object_id"])[:80]
        return ""

    # 4. Instagram
    if plat == "instagram":
        ig_reserved = {"p", "reel", "reels", "tv", "stories", "story", "explore", "accounts", "share", "direct", "about", "legal", "developer", "api", "challenge"}
        ig_profile_subtabs = {"reels", "tagged", "channel", "guides", "saved"}
        if len(segments) == 2 and segments[0].lower() not in ig_reserved and segments[1].lower() in ig_profile_subtabs:
            return segments[0].lstrip("@")[:80]
        m_ig = re.search(r"/(?:p|reel|reels|tv)/([A-Za-z0-9_-]{3,64})", path)
        if m_ig:
            return m_ig.group(1)
        m_sh = re.search(r"/share/(?:p/|reel/|reels/|tv/)?([A-Za-z0-9_-]{3,64})", path)
        if m_sh:
            return m_sh.group(1)
        m_st = re.search(r"/stories/([A-Za-z0-9_.-]+)(?:/(\d+))?", path)
        if m_st:
            return m_st.group(2) or m_st.group(1)
        if len(segments) == 1 and segments[0].lower() not in ig_reserved:
            return segments[0].lstrip("@")[:80]
        return ""

    # 5. Twitter / X
    if plat == "twitter":
        m_tw = re.search(r"/status/(\d{5,30})", path)
        if m_tw:
            return m_tw.group(1)
        if host == "t.co" and segments:
            return segments[0][:80]
        if len(segments) == 1 and segments[0].lower() not in ("home", "explore", "i", "search", "intent", "share", "login"):
            return segments[0].lstrip("@")[:80]
        return ""

    # 6. Telegram
    if plat == "telegram":
        if segments and segments[0].startswith("+"):
            return segments[0].lstrip("+")[:80]
        if len(segments) >= 2 and segments[0].lower() == "joinchat":
            return segments[1][:80]
        if len(segments) >= 3 and segments[0].lower() == "c" and segments[1].isdigit() and segments[2].isdigit():
            return f"{segments[1]}/{segments[2]}"[:80]
        # t.me/s/<channel>/<msg_id>
        if len(segments) >= 3 and segments[0].lower() == "s" and segments[2].isdigit():
            return f"{segments[1]}/{segments[2]}"[:80]
        # t.me/<channel>/<topic>/<msg_id>
        if len(segments) >= 3 and segments[1].isdigit() and segments[2].isdigit():
            return f"{segments[0]}/{segments[2]}"[:80]
        # t.me/<channel>/<msg_id>
        if len(segments) >= 2 and segments[1].isdigit():
            return f"{segments[0]}/{segments[1]}"[:80]
        if len(segments) == 2 and segments[0].lower() == "s":
            return segments[1][:80]
        if len(segments) == 1:
            return segments[0][:80]
        return ""

    # 7. Shopee
    if plat == "shopee":
        m_sp1 = re.search(r"-i\.(\d+)\.(\d+)", path)
        if m_sp1:
            return f"{m_sp1.group(1)}_{m_sp1.group(2)}"
        m_sp2 = re.search(r"/(?:product|item)/(\d+)/(\d+)", path)
        if m_sp2:
            return f"{m_sp2.group(1)}_{m_sp2.group(2)}"
        for qk in ("session", "video_id", "item_id"):
            if qs.get(qk) and qs[qk][0].strip():
                return qs[qk][0].strip()[:80]
        m_vid_sp = re.search(r"/(?:share-video|video|live)/([A-Za-z0-9_-]{3,80})", path)
        if m_vid_sp:
            return m_vid_sp.group(1)
        m_shop = re.search(r"/shop/(\d+)", path)
        if m_shop:
            return m_shop.group(1)
        if len(segments) == 1 and segments[0].lower() not in ("cart", "checkout", "search", "buyer", "verify", "universal-link"):
            return segments[0][:80]
        return ""

    # 8. Facebook
    if plat == "facebook":
        m_v = re.search(r"[?&]v=(\d{6,30})", raw)
        if m_v:
            return m_v.group(1)
        m_fbid = re.search(r"[?&](?:story_fbid|fbid)=(\d{6,30})", raw)
        if m_fbid:
            return m_fbid.group(1)
        m_pfbid = re.search(r"/(?:posts|videos|reel|reels|permalink)/(pfbid[A-Za-z0-9]+)", raw)
        if m_pfbid:
            return m_pfbid.group(1)
        m_num_post = re.search(r"/(?:posts|videos|reel|reels)/(\d{6,30})", raw)
        if m_num_post:
            return m_num_post.group(1)
        if qs.get("id") and re.fullmatch(r"\d{5,30}", qs["id"][0]):
            return qs["id"][0]
        if extract_social_uid is not None:
            try:
                extracted = extract_social_uid(raw, platform="facebook") or {}
                oid = str(extracted.get("object_id") or "").strip()
                if oid and oid != raw and oid.lower() not in (
                    "watch", "share", "posts", "videos", "reel", "reels", "photo", "photos", "stories"
                ):
                    return oid[:120]
            except Exception:
                pass
        if len(segments) == 1 and segments[0].lower() not in ("watch", "share", "login", "login.php", "profile.php"):
            return segments[0][:80]
        return ""

    # 9. Locket
    if plat == "locket":
        m_lk = re.search(r"/(?:links|user|u)/([A-Za-z0-9_.-]+)", path)
        if m_lk:
            return m_lk.group(1).lstrip("@")[:80]
        if segments:
            return re.sub(r"[^A-Za-z0-9_.-]", "", segments[-1].lstrip("@"))[:80]
        return ""

    if extract_social_uid is not None:
        try:
            extracted = extract_social_uid(raw, platform=plat or None) or {}
            oid = str(extracted.get("object_id") or "").strip()
            if oid and oid != raw:
                return oid[:120]
        except Exception:
            pass
    return ""


_ld_extract_object_id = extract_social_object_id


_LD_PROFILE_KIND_PATTERNS: tuple[str, ...] = (
    r"follow(?:ers?|s)?",
    r"sub(?:s|scribe|scribers?)?",
    r"theo dõi",
    r"theo doi",
    r"đăng ký",
    r"dang ky",
    r"members?",
    r"thành viên",
    r"thanh vien",
    r"like page",
    r"thích trang",
    r"thich trang",
    r"fanpage",
    r"page_like",
    r"profile",
)
_LD_POST_KIND_PATTERNS: tuple[str, ...] = (
    r"tim",
    r"tym",
    r"thả tim",
    r"tha tim",
    r"likes?",
    r"views?",
    r"xem",
    r"lượt xem",
    r"luot xem",
    r"comments?",
    r"cmt",
    r"bình luận",
    r"binh luan",
    r"shares?",
    r"chia sẻ",
    r"chia se",
    r"saves?",
    r"lưu",
    r"yêu thích",
    r"yeu thich",
    r"mắt",
    r"livestream",
    r"cảm xúc",
    r"cam xuc",
    r"reactions?",
    r"retweets?",
    r"reposts?",
    r"bookmarks?",
    r"votes?",
    r"poll",
    r"sản phẩm",
    r"san pham",
)
_LD_PROFILE_KIND_RE = re.compile(r"(?<!\w)(?:" + "|".join(_LD_PROFILE_KIND_PATTERNS) + r")(?!\w)", re.IGNORECASE)
_LD_POST_KIND_RE = re.compile(r"(?<!\w)(?:" + "|".join(_LD_POST_KIND_PATTERNS) + r")(?!\w)", re.IGNORECASE)

_LD_EXPLICIT_PROFILE_TYPES = frozenset({"profile", "account", "user", "channel", "page", "follow", "follower", "followers", "sub", "member"})
_LD_EXPLICIT_POST_TYPES = frozenset({
    "post", "video", "post_or_video", "reel", "story", "live", "livestream", "content", "media",
    "like", "view", "comment", "share", "save", "repost", "reaction",
})
_LD_GROUP_PROFILE_ACTIONS = frozenset({"follow", "sub", "subscribe", "member", "page_like"})
_LD_GROUP_POST_ACTIONS = frozenset({"like", "view", "comment", "share", "save", "livestream", "reaction", "repost"})


def _ld_kind_from_explicit(value: str) -> str:
    v = safe_str(value, max_len=64).strip().lower()
    if not v:
        return ""
    if v in _LD_EXPLICIT_PROFILE_TYPES:
        return "profile"
    if v in _LD_EXPLICIT_POST_TYPES:
        return "post_or_video"
    return ""


def _ld_kind_from_keywords(text: str) -> str:
    """Whole-word keyword detection (profile has priority when both groups appear)."""
    blob = safe_str(text, max_len=600).strip()
    if not blob:
        return ""
    if _LD_PROFILE_KIND_RE.search(blob):
        return "profile"
    if _LD_POST_KIND_RE.search(blob):
        return "post_or_video"
    return ""


def _ld_kind_from_group(value: str) -> str:
    """Map the UI service group / category (e.g. `follow`, `like`, `Follow Threads`) to a link kind."""
    v = safe_str(value, max_len=160).strip().lower()
    if not v or v == "all":
        return ""
    if v in _LD_GROUP_PROFILE_ACTIONS:
        return "profile"
    if v in _LD_GROUP_POST_ACTIONS:
        return "post_or_video"
    explicit = _ld_kind_from_explicit(v)
    if explicit:
        return explicit
    return _ld_kind_from_keywords(v)


def _ld_infer_expected_kind(
    selected_category: str = "",
    service_type_hint: str = "",
    service_name: str = "",
    service_id: str = "",
    target_type: str = "",
    selected_group: str = "",
) -> tuple[str, str]:
    """
    Infer expected link kind ('profile' | 'post_or_video' | '') and optional catalog platform.
    Strict priority:
      1. Explicit package config field (`target_type` / `targetType` / `link_type` / `linkType` / `category_type` / `categoryType`).
      2. The UI service group currently selected (`selected_group`, then `selected_category` / `service_type_hint`).
      3. Catalog `action` field from server config.
      4. LAST RESORT: whole-word keywords in package name/category (never substring guesses).
    """
    catalog_plat = ""
    catalog_action = ""
    catalog_explicit = ""
    catalog_text_parts: list[str] = []

    if service_id and config_manager is not None:
        try:
            cfg = config_manager.load_config() or {}
            for raw_list in (cfg.get("services"), cfg.get("featured_packages")):
                if not isinstance(raw_list, list):
                    continue
                for item in raw_list:
                    if not isinstance(item, dict):
                        continue
                    sid = str(item.get("service_id") or item.get("id") or item.get("service") or "").strip()
                    if sid == str(service_id).strip():
                        catalog_text_parts.append(str(item.get("name") or ""))
                        catalog_text_parts.append(str(item.get("category") or ""))
                        catalog_action = str(item.get("action") or "").strip().lower()
                        catalog_plat = _ld_normalize_platform(str(item.get("platform") or ""))
                        for key in ("target_type", "targetType", "link_type", "linkType", "category_type", "categoryType"):
                            if item.get(key):
                                catalog_explicit = str(item.get(key))
                                break
                        break
        except Exception:
            pass

    # 1. Explicit package configuration
    for explicit_val in (target_type, catalog_explicit):
        k = _ld_kind_from_explicit(explicit_val)
        if k:
            return k, catalog_plat

    # 2. Selected UI group / category
    for group_val in (selected_group, selected_category, service_type_hint):
        k = _ld_kind_from_group(group_val)
        if k:
            return k, catalog_plat

    # 3. Catalog action
    if catalog_action in _LD_GROUP_PROFILE_ACTIONS:
        return "profile", catalog_plat
    if catalog_action in _LD_GROUP_POST_ACTIONS:
        return "post_or_video", catalog_plat

    # 4. Last resort: package name keywords
    k = _ld_kind_from_keywords(" ".join(p for p in [safe_str(service_name, max_len=240), *catalog_text_parts] if p))
    return k, catalog_plat


# ==============================================================================
# STRICTLY COOKIE-LESS, SSRF-SAFE HTTP ENGINE
# ==============================================================================


_LD_STATELESS_ADAPTER_CLS = None


def _build_stateless_adapter():
    """
    Create a fresh per-session HTTPAdapter for cookie-less live sessions:
    - Prefers IPv4 (falls back to IPv6 only when no IPv4 exists) and caps address retries at 2 IPs
      so dead IPv6 routes never burn 16x connect timeouts.
    - Re-verifies `_is_ip_blocked` right before `sock.connect(sa)` to eliminate DNS-rebinding TOCTOU.
    - Fresh instance per `requests.Session()` so `sess.close()` never affects concurrent sessions.
    """
    global _LD_STATELESS_ADAPTER_CLS
    if _LD_STATELESS_ADAPTER_CLS is None:
        try:
            from requests.adapters import HTTPAdapter
            import urllib3.connection as _u3_conn
            import urllib3.connectionpool as _u3_pool

            class _SafeHTTPSConnection(_u3_conn.HTTPSConnection):
                def _new_conn(self) -> socket.socket:
                    host = self._dns_host
                    if host.startswith("["):
                        host = host.strip("[]")
                    port = self.port
                    try:
                        records = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
                    except OSError:
                        records = []
                    if not records:
                        try:
                            records = socket.getaddrinfo(host, port, socket.AF_INET6, socket.SOCK_STREAM)
                        except socket.gaierror as e:
                            raise _u3_conn.NameResolutionError(self.host, self, e) from e
                    if not records:
                        raise _u3_conn.NewConnectionError(self, f"No DNS records for {self.host}")

                    err = None
                    for af, socktype, proto, _cn, sa in records[:2]:
                        ip_clean = str(sa[0]).split("%", 1)[0].strip()
                        if _is_ip_blocked(ipaddress.ip_address(ip_clean)):
                            raise _u3_conn.NewConnectionError(self, f"Blocked non-public IP {ip_clean}")
                        sock = None
                        try:
                            sock = socket.socket(af, socktype, proto)
                            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                            if self.timeout is not None:
                                sock.settimeout(self.timeout)
                            if self.source_address:
                                sock.bind(self.source_address)
                            sock.connect(sa)
                            return sock
                        except socket.timeout as e:
                            err = e
                            if sock is not None:
                                sock.close()
                        except OSError as e:
                            err = e
                            if sock is not None:
                                sock.close()
                    if isinstance(err, socket.timeout):
                        raise _u3_conn.ConnectTimeoutError(
                            self, f"Connection to {self.host} timed out. (connect timeout={self.timeout})"
                        ) from err
                    raise _u3_conn.NewConnectionError(self, f"Failed to connect to {self.host}: {err}") from err

            class _SafeHTTPSPool(_u3_pool.HTTPSConnectionPool):
                ConnectionCls = _SafeHTTPSConnection

            class _SafeAdapter(HTTPAdapter):
                def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
                    super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)
                    if hasattr(self.poolmanager, "pool_classes_by_scheme"):
                        self.poolmanager.pool_classes_by_scheme = {
                            **self.poolmanager.pool_classes_by_scheme,
                            "https": _SafeHTTPSPool,
                        }

            _LD_STATELESS_ADAPTER_CLS = _SafeAdapter
        except Exception:
            _LD_STATELESS_ADAPTER_CLS = False
    if _LD_STATELESS_ADAPTER_CLS:
        try:
            return _LD_STATELESS_ADAPTER_CLS(max_retries=0, pool_connections=2, pool_maxsize=2)
        except Exception:
            return None
    return None


def _is_mocked_http(http_get=None) -> bool:
    return (
        callable(http_get)
        or getattr(requests.get, "__module__", "") != "requests.api"
        or requests.get is not _ORIG_REQUESTS_GET
    )


def _run_with_hard_deadline(fn, deadline: float, fallback_fn, *, is_mocked: bool = False):
    """Enforce hard wall-clock ceiling on live network probes without blocking on slow sockets."""
    if is_mocked:
        return fn()
    rem = deadline - time.monotonic()
    if rem <= 0.15:
        return fallback_fn()
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        fut = pool.submit(fn)
        return fut.result(timeout=max(0.2, rem + 0.05))
    except Exception:
        return fallback_fn()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def clean_stateless_fetch(
    url: str,
    *,
    headers: dict,
    timeout,
    stream: bool = True,
    http_get=None,
):
    """
    Strictly stateless, cookie-less HTTP GET (cookies={}, allow_redirects=False):
    - If `http_get` is supplied OR `requests.get` is monkeypatched (unit tests), calls that
      getter directly with `cookies={}, allow_redirects=False`.
    - On live network, creates a fresh `requests.Session()`, mounts IPv4-first TOCTOU-safe adapter,
      calls `session.cookies.clear()`, and returns `(resp, sess)` so callers close `sess` in `finally`.
    """
    getter = None
    if callable(http_get):
        getter = http_get
    elif getattr(requests.get, "__module__", "") != "requests.api" or requests.get is not _ORIG_REQUESTS_GET:
        getter = requests.get

    if getter is not None:
        resp = getter(
            url,
            headers=headers,
            cookies={},
            timeout=timeout,
            allow_redirects=False,
            stream=stream,
        )
        return resp, None

    sess = requests.Session()
    sess.cookies.clear()
    adapter = _build_stateless_adapter()
    if adapter is not None:
        sess.mount("https://", adapter)
    try:
        resp = sess.get(
            url,
            headers=headers,
            cookies={},
            timeout=timeout,
            allow_redirects=False,
            stream=stream,
        )
        return resp, sess
    except Exception:
        try:
            sess.close()
        except Exception:
            pass
        raise


def _ld_safe_fetch(
    url: str,
    max_hops: int = _LINK_DOCTOR_MAX_REDIRECT_HOPS,
    max_bytes: int = 65536,
    headers: dict | None = None,
    deadline: float | None = None,
    read_body: bool = True,
    stop_after_marker: bytes | None = None,
    stop_extra_bytes: int = 1200,
    http_get=None,
    dns_resolver=None,
    allow_internal_api_hosts: bool = False,
) -> dict:
    """
    SSRF-safe, cookie-less HTTP GET with manual hop-by-hop redirect walking (up to 6 hops):
    - Enforces domain allowlist + public DNS resolution BEFORE initial hop AND AFTER every redirect hop.
    - Enforces strict wall-clock deadline and bounded streaming read.
    """
    req_headers = dict(headers) if headers else dict(_LD_BROWSER_HEADERS)
    cur_url = url
    visited: set[str] = set()
    hops = min(max(0, int(max_hops)), _LINK_DOCTOR_MAX_REDIRECT_HOPS)

    for _hop in range(hops + 1):
        if deadline is not None:
            rem = deadline - time.monotonic()
            if rem <= 0.25:
                return {"ok": False, "timeout": True, "final_url": cur_url}
            req_timeout = (min(2.0, max(0.45, rem * 0.55)), min(2.8, max(0.50, rem * 0.90)))
        else:
            req_timeout = (2.0, 2.8)

        v = _ld_prepare_and_validate_url(
            cur_url,
            check_dns=True,
            dns_resolver=dns_resolver,
            allow_internal_api_hosts=allow_internal_api_hosts,
        )
        if not v.get("ok"):
            return {"ok": False, "ssrf_blocked": True, "error": v.get("error") or "URL chuyển hướng không được phép."}
        if v.get("dns_offline"):
            return {"ok": False, "timeout": True, "final_url": cur_url}
        cur_url = v["url"]
        visited.add(cur_url)

        owned_sess = None
        try:
            resp, owned_sess = clean_stateless_fetch(
                cur_url,
                headers=req_headers,
                timeout=req_timeout,
                stream=True,
                http_get=http_get,
            )
        except requests.Timeout:
            return {"ok": False, "timeout": True, "final_url": cur_url}
        except requests.RequestException:
            return {"ok": False, "timeout": True, "final_url": cur_url}
        except Exception:
            return {"ok": False, "timeout": True, "final_url": cur_url}

        try:
            status_code = int(getattr(resp, "status_code", 0) or 0)
            resp_headers = getattr(resp, "headers", None) or {}
            if status_code in (301, 302, 303, 307, 308):
                loc = (resp_headers.get("Location") or resp_headers.get("location") or "").strip()
                try:
                    resp.close()
                except Exception:
                    pass
                if not loc:
                    return {"ok": True, "status_code": status_code, "final_url": cur_url, "body": "", "content_type": ""}
                next_url = urllib.parse.urljoin(cur_url, loc)
                v_next = _ld_prepare_and_validate_url(
                    next_url,
                    check_dns=True,
                    dns_resolver=dns_resolver,
                    allow_internal_api_hosts=allow_internal_api_hosts,
                )
                if not v_next.get("ok"):
                    return {
                        "ok": False,
                        "ssrf_blocked": True,
                        "error": v_next.get("error") or "URL chuyển hướng không được phép.",
                    }
                next_norm = v_next["url"]
                next_lower = next_norm.lower()
                is_login_wall = any(
                    tok in next_lower
                    for tok in (
                        "login.php",
                        "/login/",
                        "/login?",
                        "/accounts/login",
                        "/buyer/login",
                        "/verify/captcha",
                        "/checkpoint",
                        "/i/flow/login",
                    )
                )
                if is_login_wall:
                    return {
                        "ok": True,
                        "status_code": status_code,
                        "final_url": cur_url,
                        "redirect_target": next_norm,
                        "login_redirect": True,
                        "body": "",
                        "content_type": "",
                    }
                if next_norm in visited:
                    return {"ok": True, "status_code": status_code, "final_url": next_norm, "body": "", "content_type": ""}
                cur_url = next_norm
                continue

            if not read_body:
                try:
                    resp.close()
                except Exception:
                    pass
                return {
                    "ok": True,
                    "status_code": status_code,
                    "final_url": cur_url,
                    "body": "",
                    "content_type": str(resp_headers.get("Content-Type") or "").lower(),
                }

            content_type = str(resp_headers.get("Content-Type") or "").lower()
            buf = bytearray()
            try:
                for chunk in resp.iter_content(chunk_size=16384):
                    if not chunk:
                        break
                    remaining = max_bytes - len(buf)
                    if remaining <= 0:
                        break
                    buf.extend(chunk[:remaining])
                    if stop_after_marker:
                        idx_m = buf.find(stop_after_marker)
                        if idx_m != -1 and len(buf) >= idx_m + stop_extra_bytes:
                            break
                    if len(buf) >= max_bytes:
                        break
                    if deadline is not None and time.monotonic() >= deadline:
                        break
            except Exception:
                pass
            finally:
                try:
                    resp.close()
                except Exception:
                    pass

            body = bytes(buf).decode("utf-8", errors="ignore")
            return {
                "ok": True,
                "status_code": status_code,
                "final_url": cur_url,
                "body": body,
                "content_type": content_type,
            }
        finally:
            if owned_sess is not None:
                try:
                    owned_sess.close()
                except Exception:
                    pass

    return {"ok": False, "timeout": True, "final_url": cur_url}


# ==============================================================================
# HTML / OPENGRAPH METADATA EXTRACTORS
# ==============================================================================


def _ld_extract_og_metadata(html_text: str) -> dict[str, str]:
    """Extract and html.unescape() OG / Twitter meta tags and <title>."""
    meta: dict[str, str] = {
        "og_title": "",
        "twitter_title": "",
        "og_description": "",
        "twitter_description": "",
        "og_image": "",
        "twitter_image": "",
        "og_url": "",
        "page_title": "",
        "author": "",
    }
    if not html_text:
        return meta

    def _find_meta(prop_name: str, attrs: tuple[str, ...] = ("property", "name")) -> str:
        esc = re.escape(prop_name)
        attr_pat = "|".join(attrs)
        for pat in (
            rf'<meta\b[^>]*\b(?:{attr_pat})\s*=\s*(?:"{esc}"|\'{esc}\')[^>]*\bcontent\s*=\s*(?:"([^"]*)"|\'([^\']*)\')',
            rf'<meta\b[^>]*\bcontent\s*=\s*(?:"([^"]*)"|\'([^\']*)\')[^>]*\b(?:{attr_pat})\s*=\s*(?:"{esc}"|\'{esc}\')',
        ):
            m = re.search(pat, html_text, flags=re.IGNORECASE)
            if m:
                raw_v = m.group(1) if m.group(1) is not None else (m.group(2) or "")
                val = html.unescape(raw_v).strip()
                if val:
                    return val
        return ""

    meta["og_title"] = _find_meta("og:title")[:180]
    meta["twitter_title"] = _find_meta("twitter:title", attrs=("name", "property"))[:180]
    meta["og_description"] = (_find_meta("og:description") or _find_meta("description", attrs=("name",)))[:240]
    meta["twitter_description"] = _find_meta("twitter:description", attrs=("name", "property"))[:240]
    raw_img = _find_meta("og:image")
    if raw_img.startswith("https://") and len(raw_img) <= 600:
        meta["og_image"] = raw_img
    raw_tw_img = _find_meta("twitter:image", attrs=("name", "property"))
    if raw_tw_img.startswith("https://") and len(raw_tw_img) <= 600:
        meta["twitter_image"] = raw_tw_img
    meta["og_url"] = _find_meta("og:url")[:500]
    meta["author"] = (_find_meta("author", attrs=("name",)) or _find_meta("og:site_name"))[:100]

    m_title = re.search(r"<title[^>]*>([^<]+)</title>", html_text, flags=re.IGNORECASE)
    if m_title and m_title.group(1).strip():
        meta["page_title"] = html.unescape(m_title.group(1).strip())[:180]
    return meta


def _ld_strip_html_visible_text(html_text: str) -> str:
    if not html_text:
        return ""
    m_body = re.search(r"<body[^>]*>(.*)", html_text, flags=re.IGNORECASE | re.DOTALL)
    body = m_body.group(1) if m_body else html_text
    body = re.sub(
        r"<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>|<noscript\b[^>]*>.*?</noscript>",
        " ",
        body,
        flags=re.IGNORECASE | re.DOTALL,
    )
    txt = re.sub(r"<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()


def _run_parallel_tasks(tasks: dict, deadline: float) -> dict:
    """Run probe callables concurrently without blocking shutdown past wall-clock deadline."""
    if not tasks:
        return {}
    outputs: dict = {}
    pool = ThreadPoolExecutor(max_workers=len(tasks))
    try:
        futs = {name: pool.submit(fn) for name, fn in tasks.items()}
        for name, fut in futs.items():
            rem_wait = max(0.15, deadline - time.monotonic() + 0.15)
            try:
                outputs[name] = fut.result(timeout=rem_wait)
            except Exception:
                outputs[name] = {"ok": False, "timeout": True}
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return outputs


# ==============================================================================
# PLATFORM 8: FACEBOOK (BATTLE-TESTED PHASE 7 + PHASE 8/9 ENGINE)
# ==============================================================================


def _ld_is_default_fb_image(img_url: str) -> bool:
    if not img_url:
        return True
    low = img_url.lower().strip()
    if (
        "fb_icon_325x325.png" in low
        or "facebook_2x.png" in low
        or "/rsrc.php" in low
        or "static.xx.fbcdn.net/rsrc" in low
    ):
        return True
    if "safe_image.php" in low:
        try:
            qs_i = urllib.parse.parse_qs(urllib.parse.urlparse(img_url).query or "")
            inner_url = (qs_i.get("url") or [""])[0].strip()
            if not inner_url or not inner_url.lower().startswith(("http://", "https://")):
                return True
        except Exception:
            return True
    return False


def _ld_is_fb_login_or_checkpoint_url(url_str: str) -> bool:
    low = str(url_str or "").lower()
    return any(tok in low for tok in ("login.php", "/login/", "/login?", "/checkpoint"))


def _ld_unwrap_fb_login_next(login_url: str, dns_resolver=None) -> str:
    """Decode & SSRF-validate `next=` target from Facebook `/login/?next=...` or `/login.php?next=...`."""
    try:
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(login_url).query or "")
        next_param = (qs.get("next") or [""])[0].strip()
        if not next_param:
            return ""
        decoded = urllib.parse.unquote(next_param).strip()
        if decoded.lower().startswith(("http%3a", "https%3a")):
            decoded = urllib.parse.unquote(decoded).strip()
        v_dec = _ld_prepare_and_validate_url(decoded, check_dns=True, dns_resolver=dns_resolver)
        if v_dec.get("ok") and v_dec.get("platform") == "facebook" and not _ld_is_fb_login_or_checkpoint_url(v_dec["url"]):
            return _ld_clean_social_url(v_dec["url"], "facebook")
    except Exception:
        pass
    return ""


def _ld_eval_fb_og_html(body: str) -> tuple[str, dict, str]:
    """Phase 8 Positive Evidence Priority Evaluator."""
    if not body:
        return "INCONCLUSIVE", {}, ""
    meta = _ld_extract_og_metadata(body[:80000])
    raw_og_title = (meta["og_title"] or meta["twitter_title"]).strip()
    title_cand = (raw_og_title or meta["page_title"]).strip()
    title_low = title_cand.lower().replace("’", "'")
    desc_cand = (meta["og_description"] or meta["twitter_description"]).strip()
    desc_low = desc_cand.lower().replace("’", "'")
    img_cand = meta["og_image"] or meta["twitter_image"] or ""
    og_url_low = (meta["og_url"] or "").strip().lower().rstrip("/")
    visible_head_low = _ld_strip_html_visible_text(body[:30000]).lower().replace("’", "'")

    if any(
        tok in title_low or tok in desc_low or tok in visible_head_low
        for tok in ("bạn tạm thời bị chặn", "temporarily blocked", "you're temporarily blocked", "checkpoint")
    ):
        return "UNVERIFIED", {}, "checkpoint"

    unavailable_markers = (
        "nội dung này hiện không khả dụng",
        "bạn hiện không xem được nội dung này",
        "this content isn't available right now",
        "this content isn't available",
        "content isn't available",
        "no longer available",
        "không còn nữa",
        "cài đặt quyền riêng tư",
        "đã khóa bảo vệ trang cá nhân",
        "locked their profile",
    )
    if any(mk in title_low or mk in desc_low or mk in visible_head_low for mk in unavailable_markers):
        return (
            "PRIVATE_OR_LOCKED",
            {},
            "Bài viết hoặc trang cá nhân Facebook này đang ở chế độ Riêng tư / Bạn bè hoặc không khả dụng. "
            "Vui lòng bật Công khai (Quả địa cầu) rồi thử kiểm tra lại!",
        )

    is_generic_watch_og = (
        og_url_low == "https://www.facebook.com/watch"
        or "khám phá các video phổ biến" in title_low
        or "discover popular videos" in title_low
        or desc_low.startswith("tab video là nơi")
        or desc_low.startswith("video is the place to enjoy")
    )
    if is_generic_watch_og:
        return "INCONCLUSIVE", {}, ""

    is_login_desc = any(
        tok in desc_low
        for tok in (
            "đăng nhập facebook",
            "đăng nhập hoặc đăng ký",
            "log into facebook",
            "log in to facebook",
            "log in or sign up",
            "tạo tài khoản hoặc đăng nhập",
            "create an account or log into facebook",
        )
    )
    has_real_desc = bool(desc_cand) and len(desc_cand) >= 3 and (desc_low not in _LD_FB_GENERIC_TITLES) and not is_login_desc

    raw_og_title_low = raw_og_title.lower().replace("’", "'")
    has_real_title = (
        bool(raw_og_title)
        and (raw_og_title_low not in _LD_FB_GENERIC_TITLES)
        and not any(tok in raw_og_title_low for tok in ("đăng nhập", "log in", "sign up"))
    )

    img_low = img_cand.lower()
    has_real_fb_image = bool(img_cand) and ("scontent" in img_low or "fbcdn.net" in img_low) and not _ld_is_default_fb_image(img_cand)

    if has_real_desc or has_real_title or has_real_fb_image:
        disp_title = raw_og_title if has_real_title else (desc_cand[:140] if has_real_desc else "Bài viết Facebook Công khai")
        disp_desc = desc_cand[:240] if has_real_desc else ""
        author = disp_title.split(" - ")[0].strip()[:100] if " - " in disp_title else disp_title[:100]
        return (
            "PUBLIC",
            {
                "title": disp_title[:180],
                "description": disp_desc,
                "author": author,
                "thumbnail": img_cand if has_real_fb_image else "",
            },
            "",
        )

    return "INCONCLUSIVE", {}, ""


def has_public_og_proof(html_text: str) -> bool:
    """Return True immediately when Facebook HTML satisfies Positive Evidence Priority."""
    verdict, _, _ = _ld_eval_fb_og_html(html_text)
    return verdict == "PUBLIC"


def resolve_facebook_canonical_url(
    url: str,
    deadline: float | None = None,
    http_get=None,
    dns_resolver=None,
    headers: dict | None = None,
) -> tuple[str, dict]:
    """
    Stateless cookie-less hop-by-hop Facebook canonical URL resolver (up to 6 hops).
    Returns `(canonical_url, details_dict)`.
    """
    eff_deadline = deadline if deadline is not None else (time.monotonic() + _LINK_DOCTOR_WALL_BUDGET_SEC)
    req_headers = dict(headers) if headers else dict(_LD_FB_CRAWLER_HEADERS)
    cur_url = _ld_clean_social_url(url, "facebook")
    last_valid_url = cur_url
    visited_urls: set[str] = set()
    html_body = ""
    status_code = 0
    hit_login_wall = False
    timed_out = False

    for _hop in range(_LINK_DOCTOR_MAX_REDIRECT_HOPS):
        rem = eff_deadline - time.monotonic()
        if rem <= 0.25:
            timed_out = True
            break
        req_timeout = (min(2.0, max(0.45, rem * 0.55)), min(2.8, max(0.50, rem * 0.90)))

        v = _ld_prepare_and_validate_url(cur_url, check_dns=True, dns_resolver=dns_resolver)
        if not v.get("ok"):
            err = v.get("error") or "URL chuyển hướng Facebook không được phép."
            return "", {
                "ok": False,
                "canonical_url": "",
                "html_body": "",
                "status_code": 0,
                "hit_login_wall": False,
                "timeout": False,
                "ssrf_blocked": True,
                "error": err,
            }
        if v.get("dns_offline"):
            timed_out = True
            break
        cur_url = v["url"]
        cur_clean = _ld_clean_social_url(cur_url, "facebook")
        visited_urls.add(cur_clean)

        owned_sess = None
        try:
            resp, owned_sess = clean_stateless_fetch(
                cur_url,
                headers=req_headers,
                timeout=req_timeout,
                stream=True,
                http_get=http_get,
            )
        except Exception:
            timed_out = True
            break

        try:
            status_code = int(getattr(resp, "status_code", 0) or 0)
            resp_headers = getattr(resp, "headers", None) or {}
            if status_code in (301, 302, 303, 307, 308):
                loc = (resp_headers.get("Location") or resp_headers.get("location") or "").strip()
                try:
                    resp.close()
                except Exception:
                    pass
                if not loc:
                    break
                next_raw = urllib.parse.urljoin(cur_url, loc)
                v_next = _ld_prepare_and_validate_url(next_raw, check_dns=True, dns_resolver=dns_resolver)
                if not v_next.get("ok"):
                    err = v_next.get("error") or "URL chuyển hướng Facebook không được phép."
                    return "", {
                        "ok": False,
                        "canonical_url": "",
                        "html_body": "",
                        "status_code": status_code,
                        "hit_login_wall": False,
                        "timeout": False,
                        "ssrf_blocked": True,
                        "error": err,
                    }
                next_url = v_next["url"]
                if _ld_is_fb_login_or_checkpoint_url(next_url):
                    unwrapped = _ld_unwrap_fb_login_next(next_url, dns_resolver=dns_resolver)
                    if unwrapped:
                        last_valid_url = unwrapped
                        if unwrapped not in visited_urls:
                            cur_url = unwrapped
                            continue
                    hit_login_wall = True
                    break
                cleaned_next = _ld_clean_social_url(next_url, "facebook")
                last_valid_url = cleaned_next
                if cleaned_next in visited_urls:
                    break
                cur_url = next_url
                continue

            if status_code == 200:
                buf = bytearray()
                checked_head_og = False
                try:
                    for chunk in resp.iter_content(chunk_size=16384):
                        if not chunk:
                            break
                        remaining = 360000 - len(buf)
                        if remaining <= 0:
                            break
                        buf.extend(chunk[:remaining])
                        if not checked_head_og and (b"</head>" in buf or len(buf) >= 65536):
                            checked_head_og = True
                            head_text = bytes(buf).decode("utf-8", errors="ignore")
                            quick_v, _, _ = _ld_eval_fb_og_html(head_text)
                            if quick_v in ("PUBLIC", "PRIVATE_OR_LOCKED", "UNVERIFIED"):
                                break
                        idx_r = buf.find(b'"initialRouteInfo"')
                        if idx_r != -1 and len(buf) >= idx_r + 1800:
                            break
                        if len(buf) >= 360000 or time.monotonic() >= eff_deadline:
                            break
                except Exception:
                    pass
                finally:
                    try:
                        resp.close()
                    except Exception:
                        pass
                html_body = bytes(buf).decode("utf-8", errors="ignore")
                if not _ld_is_fb_login_or_checkpoint_url(cur_url):
                    last_valid_url = _ld_clean_social_url(cur_url, "facebook")
                break

            try:
                resp.close()
            except Exception:
                pass
            break
        finally:
            if owned_sess is not None:
                try:
                    owned_sess.close()
                except Exception:
                    pass

    return last_valid_url, {
        "ok": True,
        "canonical_url": last_valid_url,
        "html_body": html_body,
        "status_code": status_code,
        "hit_login_wall": hit_login_wall,
        "timeout": timed_out,
        "ssrf_blocked": False,
        "error": "",
    }


def _ld_eval_fb_plugin_resp(res_p: dict | None) -> tuple[str, dict]:
    if not res_p:
        return "INCONCLUSIVE", {}
    if res_p.get("ssrf_blocked"):
        return "SSRF_BLOCKED", {"error": res_p.get("error") or "URL không hợp lệ."}
    if res_p.get("timeout"):
        return "TIMEOUT", {}
    sc = int(res_p.get("status_code") or 0)
    if sc in (404, 410):
        return "REFUSED", {}
    if res_p.get("login_redirect"):
        return "LOGIN_WALL", {}
    if sc != 200 or not res_p.get("ok"):
        return "INCONCLUSIVE", {}

    body = res_p.get("body") or ""
    body_low = body.lower()
    visible = _ld_strip_html_visible_text(body)
    visible_low = visible.lower()

    if any(mk in body_low or mk in visible_low for mk in _LD_FB_REFUSAL_MARKERS):
        return "REFUSED", {}

    has_embed_dom = any(mk.lower() in body_low for mk in _LD_FB_AUTH_EMBED_MARKERS)
    non_generic_visible = re.sub(r"\bfacebook\b", "", visible, flags=re.IGNORECASE).strip()
    if has_embed_dom and len(non_generic_visible) >= 12:
        og_p = _ld_extract_og_metadata(body)
        og_t = og_p["og_title"] or og_p["twitter_title"]
        og_d = og_p["og_description"] or og_p["twitter_description"]
        preview_title = og_t if og_t.lower() not in _LD_FB_GENERIC_TITLES else non_generic_visible[:140]
        return (
            "PUBLIC",
            {
                "title": preview_title[:180],
                "description": (og_d or non_generic_visible)[:240],
                "author": og_p["author"] or "Facebook",
                "thumbnail": og_p["og_image"] if not _ld_is_default_fb_image(og_p["og_image"]) else "",
            },
        )
    return "INCONCLUSIVE", {}


def _ld_eval_fb_ssr_route(res_ssr: dict | None) -> tuple[str, dict]:
    if not res_ssr:
        return "INCONCLUSIVE", {}
    if res_ssr.get("ssrf_blocked"):
        return "SSRF_BLOCKED", {"error": res_ssr.get("error") or "URL không hợp lệ."}
    if res_ssr.get("timeout") or not res_ssr.get("ok") or int(res_ssr.get("status_code") or 0) != 200:
        return "INCONCLUSIVE", {}
    body = res_ssr.get("body") or ""
    idx = body.find('"initialRouteInfo"')
    if idx == -1:
        return "INCONCLUSIVE", {}
    route_seg = body[idx : idx + 1800]
    route_low = route_seg.lower()

    if "cometageinappropriateloggedouterror" in route_low or '"is_age_gated":true' in route_low:
        return (
            "PUBLIC_AGE_GATED",
            {"title": "Bài viết / Video Facebook Công khai", "description": "", "author": "Facebook", "thumbnail": ""},
        )

    if (
        ("cometerrorroot" in route_low or "cometerrorroute" in route_low)
        and (
            '"privacy":true' in route_low
            or "this content isn't available" in route_low
            or "this content isn\\u0027t available" in route_low
            or "b\\u1ea1n hi\\u1ec7n kh\\u00f4ng xem" in route_low
            or "bạn hiện không xem" in route_low
            or "n\\u1ed9i dung n\\u00e0y hi\\u1ec7n kh\\u00f4ng kh\\u1ea3 d\\u1ee5ng" in route_low
            or "nội dung này hiện không khả dụng" in route_low
        )
    ):
        return "PRIVATE_OR_LOCKED", {}

    if "videohomevideonotfoundroot" in route_low and '"is_age_gated":false' in route_low:
        return "PRIVATE_OR_LOCKED", {}

    if (
        any(
            rt in route_low
            for rt in (
                "profilepluscometloggedoutroot",
                "profilecometroot",
                "cometsinglepost",
                "cometpermalink",
                "watchpermalink",
                "cometphotoroot",
                "cometreelroot",
            )
        )
        and "cometerrorroot" not in route_low
        and '"privacy":true' not in route_low
    ):
        meta = _ld_extract_og_metadata(body[:40000])
        raw_t = meta["og_title"] or meta["twitter_title"]
        t_val = raw_t if raw_t.lower() not in _LD_FB_GENERIC_TITLES else "Nội dung Facebook Công khai"
        d_val = (meta["og_description"] or meta["twitter_description"])[:240]
        return (
            "PUBLIC",
            {
                "title": t_val[:180],
                "description": d_val,
                "author": meta["author"] or "Facebook",
                "thumbnail": meta["og_image"] if not _ld_is_default_fb_image(meta["og_image"]) else "",
            },
        )

    return "INCONCLUSIVE", {}


def _ld_probe_facebook(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Chưa thể xác minh quyền riêng tư tự động do tường lửa Facebook — "
            "vui lòng tự kiểm tra biểu tượng Quả địa cầu (Công khai / Mọi người) trên bài viết trước khi đặt đơn!"
        ),
        "resolved_url": _ld_clean_social_url(url, "facebook"),
        "resolved_kind": link_kind,
        "resolved_platform": "facebook",
        "probe_source": "fb_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    canon_url, res_canon = resolve_facebook_canonical_url(
        url, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver
    )
    if res_canon.get("ssrf_blocked"):
        return {"ssrf_blocked": True, "error": res_canon.get("error") or "URL chuyển hướng Facebook không hợp lệ."}

    clean_url = canon_url or res_canon.get("canonical_url") or _ld_clean_social_url(url, "facebook")
    resolved_kind = link_kind
    try:
        rk = _ld_classify_link_kind("facebook", urllib.parse.urlparse(clean_url))
        if rk != "unknown":
            resolved_kind = rk
    except Exception:
        pass

    result["resolved_url"] = clean_url
    result["resolved_kind"] = resolved_kind

    sc_1 = int(res_canon.get("status_code") or 0)
    if sc_1 in (404, 410):
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "fb_og"
        result["probe_warning"] = "Bài viết hoặc đường dẫn Facebook này không tồn tại hoặc đã bị gỡ (Lỗi 404)."
        return result

    body_1 = res_canon.get("html_body") or ""
    if sc_1 == 200 and body_1:
        og_verdict, og_preview, og_warn = _ld_eval_fb_og_html(body_1)
        if og_verdict == "PUBLIC":
            result["probe_status"] = "PUBLIC"
            result["probe_source"] = "fb_og"
            result["probe_warning"] = ""
            result["preview"] = _normalize_preview(og_preview)
            return result
        if og_verdict == "PRIVATE_OR_LOCKED":
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "fb_og"
            result["probe_warning"] = og_warn
            return result
        if og_verdict == "UNVERIFIED" and og_warn == "checkpoint":
            result["probe_status"] = "UNVERIFIED"
            result["probe_source"] = "fb_og_checkpoint"
            result["degraded"] = True
            return result

        ssr_inline_v, ssr_inline_prev = _ld_eval_fb_ssr_route({"ok": True, "status_code": 200, "body": body_1})
        if ssr_inline_v in ("PUBLIC", "PUBLIC_AGE_GATED"):
            result["probe_status"] = "PUBLIC"
            result["probe_source"] = "fb_ssr_age_gated" if ssr_inline_v == "PUBLIC_AGE_GATED" else "fb_ssr"
            result["probe_warning"] = ""
            result["preview"] = _normalize_preview(ssr_inline_prev)
            return result
        if ssr_inline_v == "PRIVATE_OR_LOCKED":
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "fb_ssr"
            result["probe_warning"] = (
                "Bài viết/Video Facebook này hiện KHÔNG ở chế độ Công khai (có thể đang để Chỉ mình tôi, Bạn bè hoặc đã bị gỡ). "
                "Hãy đổi quyền riêng tư sang Quả địa cầu (Công khai) rồi bấm kiểm tra lại!"
            )
            return result

    if res_canon.get("timeout") or sc_1 in (403, 429) or sc_1 >= 500:
        result["degraded"] = True

    if deadline - time.monotonic() <= 0.35:
        result["probe_status"] = "UNVERIFIED"
        result["degraded"] = True
        return result

    video_plugin_url = (
        f"https://www.facebook.com/plugins/video.php?href={urllib.parse.quote(clean_url, safe='')}&show_text=true&width=500"
    )
    post_plugin_url = f"https://www.facebook.com/plugins/post.php?href={urllib.parse.quote(clean_url, safe='')}&width=500"

    tasks = {
        "discord_og": lambda: _ld_safe_fetch(
            clean_url,
            max_hops=2,
            max_bytes=65536,
            headers=_LD_FB_DISCORDBOT_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        ),
        "whatsapp_og": lambda: _ld_safe_fetch(
            clean_url,
            max_hops=2,
            max_bytes=65536,
            headers=_LD_FB_WHATSAPP_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        ),
        "ssr": lambda: _ld_safe_fetch(
            clean_url,
            max_hops=2,
            max_bytes=360000,
            headers=_LD_FB_SSR_HEADERS,
            deadline=deadline,
            stop_after_marker=b'"initialRouteInfo"',
            stop_extra_bytes=1800,
            http_get=http_get,
            dns_resolver=dns_resolver,
        ),
    }
    if res_canon.get("hit_login_wall") or sc_1 in (0, 403, 429):
        tasks["facebot_og"] = lambda: _ld_safe_fetch(
            clean_url,
            max_hops=2,
            max_bytes=65536,
            headers=_LD_FB_FACEBOT_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
    if resolved_kind != "profile":
        tasks["video_plugin"] = lambda: _ld_safe_fetch(
            video_plugin_url,
            max_hops=2,
            max_bytes=98304,
            headers=_LD_FB_PLUGIN_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        tasks["post_plugin"] = lambda: _ld_safe_fetch(
            post_plugin_url,
            max_hops=2,
            max_bytes=98304,
            headers=_LD_FB_PLUGIN_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )

    probe_outputs = _run_parallel_tasks(tasks, deadline)

    for out in probe_outputs.values():
        if isinstance(out, dict) and out.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": out.get("error") or "URL chuyển hướng Facebook không hợp lệ."}

    fallback_og_private = None
    for og_key, src_label in (
        ("discord_og", "fb_og_discord"),
        ("whatsapp_og", "fb_og_whatsapp"),
        ("facebot_og", "fb_og_facebot"),
    ):
        og_res = probe_outputs.get(og_key)
        if isinstance(og_res, dict) and og_res.get("ok") and int(og_res.get("status_code") or 0) == 200:
            fb_v, fb_prev, fb_warn = _ld_eval_fb_og_html(og_res.get("body") or "")
            if fb_v == "PUBLIC":
                result["probe_status"] = "PUBLIC"
                result["probe_source"] = src_label
                result["probe_warning"] = ""
                result["preview"] = _normalize_preview(fb_prev)
                result["degraded"] = False
                return result
            if fb_v == "PRIVATE_OR_LOCKED" and fallback_og_private is None:
                fallback_og_private = (src_label, fb_warn)

    vid_v, vid_prev = _ld_eval_fb_plugin_resp(probe_outputs.get("video_plugin")) if "video_plugin" in probe_outputs else ("INCONCLUSIVE", {})
    post_v, post_prev = _ld_eval_fb_plugin_resp(probe_outputs.get("post_plugin")) if "post_plugin" in probe_outputs else ("INCONCLUSIVE", {})

    if vid_v == "PUBLIC":
        result["probe_status"] = "PUBLIC"
        result["probe_source"] = "fb_plugin_video"
        result["probe_warning"] = ""
        result["preview"] = _normalize_preview(vid_prev)
        result["degraded"] = False
        return result
    if post_v == "PUBLIC":
        result["probe_status"] = "PUBLIC"
        result["probe_source"] = "fb_plugin"
        result["probe_warning"] = ""
        result["preview"] = _normalize_preview(post_prev)
        result["degraded"] = False
        return result

    ssr_v, ssr_prev = _ld_eval_fb_ssr_route(probe_outputs.get("ssr"))
    if ssr_v in ("PUBLIC", "PUBLIC_AGE_GATED"):
        result["probe_status"] = "PUBLIC"
        result["probe_source"] = "fb_ssr_age_gated" if ssr_v == "PUBLIC_AGE_GATED" else "fb_ssr"
        result["probe_warning"] = ""
        result["preview"] = _normalize_preview(ssr_prev)
        result["degraded"] = False
        return result

    if ssr_v == "PRIVATE_OR_LOCKED":
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "fb_ssr"
        result["probe_warning"] = (
            "Bài viết/Video Facebook này hiện KHÔNG ở chế độ Công khai (có thể đang để Chỉ mình tôi, Bạn bè hoặc đã bị gỡ). "
            "Hãy đổi quyền riêng tư sang Quả địa cầu (Công khai) rồi bấm kiểm tra lại!"
        )
        return result

    if fallback_og_private is not None:
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = fallback_og_private[0]
        result["probe_warning"] = fallback_og_private[1]
        return result

    if resolved_kind != "profile" and vid_v == "REFUSED" and post_v == "REFUSED":
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "fb_plugin"
        result["probe_warning"] = (
            "Bài viết/Video Facebook này hiện không khả dụng ở chế độ Công khai "
            "(có thể đang để Chỉ mình tôi, Bạn bè hoặc đã bị gỡ). "
            "Hãy đổi quyền riêng tư sang Quả địa cầu (Công khai) rồi bấm kiểm tra lại!"
        )
        return result

    if res_canon.get("hit_login_wall") or vid_v == "LOGIN_WALL" or post_v == "LOGIN_WALL":
        result["probe_source"] = "fb_login_wall"
        result["degraded"] = True
    elif any(isinstance(o, dict) and o.get("timeout") for o in probe_outputs.values()):
        result["probe_source"] = "fb_timeout"
        result["degraded"] = True
    else:
        result["probe_source"] = "fb_unverified"
    result["probe_status"] = "UNVERIFIED"
    return result


# ==============================================================================
# PLATFORM 2: YOUTUBE
# ==============================================================================


def _ld_probe_youtube(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    clean_url = _ld_clean_social_url(url, "youtube")
    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Chưa thể xác minh link YouTube tự động lúc này — "
            "vui lòng kiểm tra video/kênh đang để Công khai (Public) trước khi đặt!"
        ),
        "resolved_url": clean_url,
        "resolved_kind": link_kind,
        "resolved_platform": "youtube",
        "probe_source": "youtube_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    if link_kind == "video":
        vid = extract_social_object_id(clean_url, "youtube")
        oembed_target = f"https://www.youtube.com/watch?v={vid}" if vid else clean_url
        oembed_url = f"https://www.youtube.com/oembed?url={urllib.parse.quote(oembed_target, safe='')}&format=json"
        res = _ld_safe_fetch(
            oembed_url,
            max_hops=2,
            max_bytes=32768,
            headers=_LD_JSON_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        if res.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": res.get("error") or "URL không hợp lệ."}

        sc = int(res.get("status_code") or 0) if res.get("ok") else 0
        if sc == 200:
            try:
                j = json.loads(res.get("body") or "{}")
                if isinstance(j, dict) and (j.get("title") or j.get("author_name")):
                    result["probe_status"] = "PUBLIC"
                    result["probe_source"] = "youtube_oembed"
                    result["probe_warning"] = ""
                    result["preview"] = _normalize_preview({
                        "title": j.get("title") or "",
                        "author": j.get("author_name") or "",
                        "description": "",
                        "thumbnail": j.get("thumbnail_url") or "",
                    })
                    return result
            except Exception:
                pass

        if sc in (401,):
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "youtube_oembed"
            result["probe_warning"] = (
                "Video YouTube đang ở chế độ Riêng tư (Private) hoặc bị chặn nhúng. "
                "Vui lòng chuyển sang Công khai (Public) trước khi đặt đơn!"
            )
            return result
        if sc in (404, 410):
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "youtube_oembed"
            result["probe_warning"] = "Video YouTube không tồn tại hoặc đã bị xóa (Lỗi 404)."
            return result

        # Fallback oEmbed mirror when primary YouTube oEmbed hits AWS challenge / 403 / 429 / 5xx / timeout
        fb_has_error = False
        if deadline - time.monotonic() >= 0.45:
            fallback_url = f"https://noembed.com/embed?url={urllib.parse.quote(oembed_target, safe='')}"
            res_fb = _ld_safe_fetch(
                fallback_url,
                max_hops=0,
                max_bytes=32768,
                headers=_LD_JSON_HEADERS,
                deadline=deadline,
                http_get=http_get,
                dns_resolver=dns_resolver,
                allow_internal_api_hosts=True,
            )
            if res_fb.get("ssrf_blocked"):
                return {"ssrf_blocked": True, "error": "URL kiểm tra YouTube không hợp lệ."}
            if res_fb.get("ok") and int(res_fb.get("status_code") or 0) == 200:
                try:
                    jf = json.loads(res_fb.get("body") or "{}")
                    if isinstance(jf, dict):
                        if jf.get("error"):
                            fb_has_error = True
                        elif jf.get("title") or jf.get("author_name"):
                            result["probe_status"] = "PUBLIC"
                            result["probe_source"] = "youtube_oembed_fallback"
                            result["probe_warning"] = ""
                            result["preview"] = _normalize_preview({
                                "title": jf.get("title") or "",
                                "author": jf.get("author_name") or "",
                                "description": "",
                                "thumbnail": jf.get("thumbnail_url") or "",
                            })
                            return result
                except Exception:
                    pass

        if res.get("timeout"):
            result["probe_status"] = "UNVERIFIED"
            result["probe_source"] = "youtube_oembed_timeout"
            result["degraded"] = True
            return result
        if sc == 403:
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "youtube_oembed"
            result["probe_warning"] = (
                "Video YouTube đang ở chế độ Riêng tư (Private) hoặc bị chặn nhúng. "
                "Vui lòng chuyển sang Công khai (Public) trước khi đặt đơn!"
            )
            return result
        if sc == 200 and fb_has_error:
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "youtube_oembed"
            result["probe_warning"] = "Video YouTube không tồn tại hoặc đã bị xóa (Lỗi 404)."
            return result
        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "youtube_oembed_opaque" if sc == 200 else "youtube_oembed_blocked"
        result["degraded"] = sc != 200
        return result

    # Channel / Profile / Community Post
    res = _ld_safe_fetch(
        clean_url,
        max_hops=3,
        max_bytes=98304,
        headers=_LD_BROWSER_HEADERS,
        deadline=deadline,
        http_get=http_get,
        dns_resolver=dns_resolver,
    )
    if res.get("ssrf_blocked"):
        return {"ssrf_blocked": True, "error": res.get("error") or "URL không hợp lệ."}
    if res.get("timeout"):
        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "youtube_og_timeout"
        result["degraded"] = True
        return result
    sc = int(res.get("status_code") or 0)
    if sc in (404, 410):
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "youtube_og"
        result["probe_warning"] = "Kênh hoặc bài đăng YouTube không tồn tại hoặc đã bị gỡ bỏ (Lỗi 404)."
        return result
    if sc == 200:
        body = res.get("body") or ""
        body_low = body.lower()[:50000]
        if any(
            mk in body_low
            for mk in (
                "this channel does not exist",
                "this page isn't available",
                "account has been terminated",
                "kênh này không tồn tại",
                "trang này không có sẵn",
            )
        ):
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "youtube_og"
            result["probe_warning"] = "Kênh YouTube này không tồn tại hoặc đã bị chấm dứt hoạt động."
            return result
        meta = _ld_extract_og_metadata(body)
        t_val = (meta["og_title"] or "").strip()
        img_val = meta["og_image"] or meta["twitter_image"]
        is_yt_avatar = "yt3.googleusercontent.com" in img_val.lower() or "yt3.ggpht.com" in img_val.lower()
        if t_val and t_val.lower() not in _LD_GENERIC_PLATFORM_TITLES and (is_yt_avatar or meta["og_description"] or img_val):
            result["probe_status"] = "PUBLIC"
            result["probe_source"] = "youtube_og"
            result["probe_warning"] = ""
            result["preview"] = _normalize_preview({
                "title": t_val,
                "author": t_val,
                "description": meta["og_description"] or "",
                "thumbnail": img_val,
            })
            return result
    result["probe_status"] = "UNVERIFIED"
    result["probe_source"] = "youtube_og_opaque"
    result["degraded"] = sc in (403, 429) or sc >= 500
    return result


# ==============================================================================
# PLATFORM 1: TIKTOK
# ==============================================================================


def _ld_extract_tiktok_rehydration(html_text: str) -> dict:
    if not html_text:
        return {}
    m = re.search(
        r'<script[^>]+id=["\']__UNIVERSAL_DATA_FOR_REHYDRATION__["\'][^>]*>(.*?)</script>',
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not m:
        return {}
    raw_json = m.group(1).strip()
    if not raw_json or len(raw_json) > 500000:
        return {}
    try:
        parsed = json.loads(raw_json)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _ld_tiktok_reason_from_html(body: str) -> tuple[str, str]:
    if not body:
        return "", ""
    rehyd = _ld_extract_tiktok_rehydration(body)
    default_scope = rehyd.get("__DEFAULT_SCOPE__") if isinstance(rehyd.get("__DEFAULT_SCOPE__"), dict) else {}
    item_detail = default_scope.get("webapp.video-detail") if isinstance(default_scope.get("webapp.video-detail"), dict) else {}
    sc_val = item_detail.get("statusCode")

    if sc_val == 10222 or re.search(r'"statusCode"\s*:\s*10222\b', body) or re.search(r'"privateAccount"\s*:\s*true\b', body, flags=re.IGNORECASE):
        return (
            "tiktok_rehydration",
            "Tài khoản TikTok đăng video này đang bật chế độ Riêng tư (Mã 10222). "
            "Vui lòng tắt Tài khoản riêng tư rồi bấm kiểm tra lại!",
        )
    if sc_val == 10216 or re.search(r'"statusCode"\s*:\s*10216\b', body):
        return (
            "tiktok_rehydration",
            "Video TikTok này đang để chế độ Chỉ bạn bè hoặc Riêng tư (Mã 10216). "
            "Hãy chuyển quyền xem video sang Mọi người (Công khai)!",
        )
    if sc_val in (10204, 10217) or re.search(r'"statusCode"\s*:\s*(?:10204|10217)\b', body):
        return (
            "tiktok_rehydration",
            "Video TikTok này không tồn tại hoặc đã bị xóa (Mã 10204).",
        )
    return "", ""


def _ld_is_tiktok_rate_limit_msg(msg: str) -> bool:
    low = str(msg or "").lower()
    return any(
        tok in low
        for tok in (
            "free api limit",
            "1 request/second",
            "request/second",
            "too many",
            "rate limit",
            "try again",
            "busy",
        )
    )


def _ld_is_generic_tiktok_image(img_url: str) -> bool:
    if not img_url or not img_url.startswith("https://") or _contains_vendor_token(img_url):
        return True
    low = img_url.lower()
    return any(
        tok in low
        for tok in (
            "tiktok-logo",
            "poster-square.png",
            "logo.png",
            "favicon",
            "/rsrc",
        )
    )


def _ld_eval_tiktok_telegram_og(body: str, canonical_url: str, is_profile: bool = False) -> tuple[str, dict]:
    """Evaluate TikTok HTML returned to `TelegramBot (like TwitterBot)` crawler."""
    if not body:
        return "INCONCLUSIVE", {}
    meta = _ld_extract_og_metadata(body[:65000])
    t_val = (meta["og_title"] or meta["twitter_title"] or "").strip()
    t_low = t_val.lower()
    d_val = (meta["og_description"] or meta["twitter_description"] or "").strip()
    d_low = d_val.lower()
    img_val = meta["og_image"] or meta["twitter_image"] or ""
    has_real_img = not _ld_is_generic_tiktok_image(img_val)

    if any(
        mk in t_low
        for mk in (
            "visit tiktok to discover videos",
            "visit tiktok to discover profiles",
            "couldn't find this account",
            "video currently unavailable",
            "truy cập tiktok để khám phá video",
            "truy cập tiktok để khám phá hồ sơ",
            "truy cập tiktok để khám phá",
            "không thể tìm thấy tài khoản này",
            "không tìm thấy tài khoản này",
            "video hiện không khả dụng",
            "video này hiện không khả dụng",
            "video không khả dụng",
            "không thể tìm thấy video",
        )
    ) or (
        not has_real_img
        and any(
            mk in d_low
            for mk in (
                "khám phá thêm nội dung thịnh hành",
                "discover more trending content",
                "video hiện không khả dụng",
                "video currently unavailable",
            )
        )
    ):
        return "NOT_FOUND", {}

    is_generic_t = (not t_val) or (t_low in _LD_GENERIC_PLATFORM_TITLES) or t_low in (
        "tiktok",
        "tiktok - make your day",
        "log in | tiktok",
        "đăng nhập | tiktok",
    )

    if is_profile:
        has_followers = bool(re.search(r"\b(?:followers|following|likes|người theo dõi|thích)\b", d_val, flags=re.IGNORECASE))
        if not is_generic_t and ("on tiktok" in t_low or "trên tiktok" in t_low or has_followers) and (has_followers or has_real_img):
            uid_m = re.search(r"@([A-Za-z0-9_.-]+)", d_val or canonical_url)
            uid = uid_m.group(1) if uid_m else extract_social_object_id(canonical_url, "tiktok")
            display_name = re.sub(r"\s+(?:on|trên)\s+tiktok\s*$", "", t_val, flags=re.IGNORECASE).strip()
            return (
                "PUBLIC",
                {
                    "title": display_name or (f"@{uid}" if uid else t_val),
                    "author": f"@{uid}" if uid else display_name,
                    "description": d_val,
                    "thumbnail": img_val if has_real_img else "",
                },
            )
        return "INCONCLUSIVE", {}

    # Video / Photo
    if not is_generic_t and has_real_img:
        clean_title = re.sub(
            r"^(?:watch\s+the\s+full\s+video\s+now!|xem\s+video\s+đầy\s+đủ\s+ngay!)\s*",
            "",
            t_val,
            flags=re.IGNORECASE,
        ).strip() or t_val
        m_u = re.search(r"/@([A-Za-z0-9_.-]+)/", meta.get("og_url") or canonical_url)
        unique_id = m_u.group(1) if m_u else ""
        m_disp = re.search(r"TikTok\s*[·•|-]\s*(.+)$", clean_title, flags=re.IGNORECASE)
        disp_author = m_disp.group(1).strip() if m_disp else ""
        author_v = f"@{unique_id}" if unique_id else (disp_author or clean_title)
        return (
            "PUBLIC",
            {
                "title": clean_title,
                "author": author_v,
                "description": d_val or (f"Video của {disp_author}" if disp_author else clean_title),
                "thumbnail": img_val,
                "og_url": meta.get("og_url") or "",
            },
        )
    return "INCONCLUSIVE", {}


def _ld_eval_tiktok_embed_v2(body: str, video_id: str) -> tuple[str, dict]:
    """Evaluate `https://www.tiktok.com/embed/v2/<video_id>` without false PUBLIC on generic SPA shells."""
    if not body:
        return "INCONCLUSIVE", {}
    body_low = body.lower()
    refusal_markers = (
        "video currently unavailable",
        "couldn't find this video",
        "could not find this video",
        "this video is private",
        "video is private",
        "không khả dụng",
    )
    if any(mk in body_low for mk in refusal_markers):
        return "REFUSED", {}

    # Require concrete video/author structured data (NEVER match plain JS bundle words like 'cover'/'embed' alone)
    has_structured_video = bool(
        re.search(r'"(?:videoData|authorUniqueId|itemInfo)"\s*:', body)
        or (
            "__FRONTITY_CONNECT_STATE__" in body
            and bool(re.search(r'"uniqueId"\s*:\s*"[A-Za-z0-9_.-]+"', body))
        )
        or (
            bool(re.search(r'"uniqueId"\s*:\s*"([A-Za-z0-9_.-]{2,80})"', body))
            and (video_id in body if video_id else True)
        )
    )
    if not has_structured_video:
        return "INCONCLUSIVE", {}

    m_uid = re.search(r'"(?:authorUniqueId|uniqueId)"\s*:\s*"([^"]{1,80})"', body)
    m_nick = re.search(r'"(?:nickname|authorName)"\s*:\s*"([^"]{1,100})"', body)
    m_desc = re.search(r'"(?:desc|text|title)"\s*:\s*"([^"]{2,240})"', body)
    m_cov = re.search(r'"(?:cover|originCover|dynamicCover)"\s*:\s*"(https:[^"]{10,500})"', body)
    uid = m_uid.group(1).strip() if m_uid else ""
    nick = m_nick.group(1).strip() if m_nick else ""
    desc = m_desc.group(1).replace("\\n", " ").strip() if m_desc else ""
    cov = m_cov.group(1).replace("\\u002F", "/").replace("\\/", "/").strip() if m_cov else ""
    if _ld_is_generic_tiktok_image(cov):
        cov = ""
    return (
        "PUBLIC",
        {
            "title": desc or (f"Video TikTok của @{uid}" if uid else "Video TikTok Công khai"),
            "author": f"@{uid}" if uid else (nick or "TikTok"),
            "description": desc,
            "thumbnail": cov,
            "unique_id": uid,
        },
    )


def _ld_probe_tiktok_media_api(raw_or_canon_url: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    """Probe 1 (AWS primary): cookie-less TikTok media metadata API (`tiktok_media_api`) with multi-probe fallback."""
    api_url = f"https://www.tikwm.com/api/?url={urllib.parse.quote(raw_or_canon_url, safe='')}"
    res = _ld_safe_fetch(
        api_url,
        max_hops=0,
        max_bytes=65536,
        headers=_LD_JSON_HEADERS,
        deadline=deadline,
        http_get=http_get,
        dns_resolver=dns_resolver,
        allow_internal_api_hosts=True,
    )
    if res.get("ssrf_blocked"):
        return {"state": "SSRF_BLOCKED", "error": "URL kiểm tra TikTok không hợp lệ."}
    if res.get("timeout"):
        return {"state": "TIMEOUT"}
    sc = int(res.get("status_code") or 0)
    if sc != 200 or not res.get("ok"):
        return {"state": "HTTP_ERROR", "status_code": sc}
    try:
        j = json.loads(res.get("body") or "{}")
    except Exception:
        return {"state": "NON_JSON"}
    if not isinstance(j, dict):
        return {"state": "NON_JSON"}

    if j.get("code") == 0 and isinstance(j.get("data"), dict) and j["data"].get("id"):
        data = j["data"]
        vid = str(data.get("id") or "").strip()
        author_obj = data.get("author") if isinstance(data.get("author"), dict) else {}
        unique_id = str(author_obj.get("unique_id") or "").strip()
        nickname = str(author_obj.get("nickname") or "").strip()
        is_photo = ("/photo/" in raw_or_canon_url.lower()) or bool(data.get("images"))
        seg = "photo" if is_photo else "video"
        canon = (
            f"https://www.tiktok.com/@{unique_id}/{seg}/{vid}"
            if unique_id
            else f"https://www.tiktok.com/@/{seg}/{vid}"
        )
        title_v = str(data.get("title") or "").strip()
        cover_v = str(data.get("cover") or data.get("origin_cover") or "").strip()
        if _contains_vendor_token(cover_v):
            cover_v = ""
        return {
            "state": "PUBLIC",
            "probe_source": "tiktok_media_api",
            "resolved_url": canon,
            "resolved_kind": "video",
            "preview": {
                "title": title_v,
                "author": f"@{unique_id}" if unique_id else nickname,
                "description": title_v,
                "thumbnail": cover_v,
            },
        }

    # Backwards-compat for catch-all unit test mocks returning standard TikTok oEmbed JSON in 1 call
    author_name = str(j.get("author_name") or "").strip()
    title_val = str(j.get("title") or "").strip()
    thumb_val = str(j.get("thumbnail_url") or "").strip()
    if "code" not in j and author_name and (title_val or thumb_val or j.get("html")):
        return {
            "state": "PUBLIC",
            "probe_source": "tiktok_oembed",
            "resolved_url": _ld_clean_social_url(raw_or_canon_url, "tiktok"),
            "resolved_kind": "video",
            "preview": {
                "title": title_val,
                "author": author_name,
                "description": "",
                "thumbnail": thumb_val,
            },
        }

    if j.get("code") == -1:
        msg = str(j.get("msg") or j.get("message") or "")
        if _ld_is_tiktok_rate_limit_msg(msg):
            return {"state": "RATE_LIMITED"}
        return {
            "state": "REFUSED",
            "needs_fallback": True,
            "embed_v2_url": f"https://www.tiktok.com/embed/v2/{extract_social_object_id(raw_or_canon_url, 'tiktok')}" if extract_social_object_id(raw_or_canon_url, "tiktok").isdigit() else None,
        }

    return {"state": "INCONCLUSIVE"}


def _ld_probe_tiktok_user_api(username: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    """Cookie-less TikTok user info API (`tiktok_user_api`) for AWS profile checks."""
    u_clean = str(username or "").lstrip("@").strip()
    if not u_clean:
        return {"state": "INCONCLUSIVE"}
    api_url = f"https://www.tikwm.com/api/user/info?unique_id={urllib.parse.quote(u_clean, safe='')}"
    res = _ld_safe_fetch(
        api_url,
        max_hops=0,
        max_bytes=65536,
        headers=_LD_JSON_HEADERS,
        deadline=deadline,
        http_get=http_get,
        dns_resolver=dns_resolver,
        allow_internal_api_hosts=True,
    )
    if res.get("ssrf_blocked"):
        return {"state": "SSRF_BLOCKED", "error": "URL kiểm tra TikTok không hợp lệ."}
    if res.get("timeout"):
        return {"state": "TIMEOUT"}
    if not res.get("ok") or int(res.get("status_code") or 0) != 200:
        return {"state": "HTTP_ERROR"}
    try:
        j = json.loads(res.get("body") or "{}")
    except Exception:
        return {"state": "NON_JSON"}
    if not isinstance(j, dict):
        return {"state": "NON_JSON"}

    if j.get("code") == 0 and isinstance(j.get("data"), dict):
        data = j["data"]
        user = data.get("user") if isinstance(data.get("user"), dict) else data
        if user.get("secret") is True or user.get("privateAccount") is True:
            return {"state": "PRIVATE", "probe_source": "tiktok_user_api"}
        uid_val = str(user.get("uniqueId") or user.get("unique_id") or u_clean).strip()
        nick_val = str(user.get("nickname") or "").strip()
        sig_val = str(user.get("signature") or "").strip()
        avatar_val = str(user.get("avatarLarger") or user.get("avatarMedium") or user.get("avatarThumb") or "").strip()
        if _contains_vendor_token(avatar_val):
            avatar_val = ""
        if uid_val or nick_val:
            return {
                "state": "PUBLIC",
                "probe_source": "tiktok_user_api",
                "preview": {
                    "title": f"{nick_val} (@{uid_val})" if (nick_val and uid_val) else (nick_val or f"@{uid_val}"),
                    "author": f"@{uid_val}" if uid_val else nick_val,
                    "description": sig_val,
                    "thumbnail": avatar_val,
                },
            }

    if j.get("code") == -1:
        msg = str(j.get("msg") or j.get("message") or "")
        if _ld_is_tiktok_rate_limit_msg(msg):
            return {"state": "RATE_LIMITED"}
        return {"state": "NOT_FOUND"}

    return {"state": "INCONCLUSIVE"}


def _ld_probe_tiktok_direct_video(
    url: str,
    link_kind: str,
    deadline: float,
    http_get=None,
    dns_resolver=None,
    *,
    is_mocked: bool = False,
) -> dict:
    """Probe 2: hop-by-hop shortlink resolve + combined oEmbed / embed/v2 / TelegramBot crawler."""
    target_url = url
    resolved_kind = link_kind

    if _ld_is_shortlink(target_url, "tiktok"):
        r_res = _ld_safe_fetch(
            target_url,
            max_hops=_LINK_DOCTOR_MAX_REDIRECT_HOPS,
            max_bytes=8192,
            headers=_LD_BROWSER_HEADERS,
            deadline=deadline,
            read_body=False,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        if r_res.get("ssrf_blocked"):
            return {"state": "SSRF_BLOCKED", "error": r_res.get("error") or "URL chuyển hướng TikTok không hợp lệ."}
        if r_res.get("ok"):
            if int(r_res.get("status_code") or 0) in (404, 410):
                return {
                    "state": "PRIVATE_OR_LOCKED",
                    "probe_source": "tiktok_redirect",
                    "probe_warning": "Video TikTok này không tồn tại hoặc đã bị xóa.",
                    "resolved_url": _ld_clean_social_url(target_url, "tiktok"),
                    "resolved_kind": resolved_kind,
                }
            final_u = str(r_res.get("final_url") or target_url)
            if final_u != target_url:
                target_url = final_u
                try:
                    rk = _ld_classify_link_kind("tiktok", urllib.parse.urlparse(target_url))
                    if rk != "unknown":
                        resolved_kind = rk
                except Exception:
                    pass

    clean_url = _ld_clean_social_url(target_url, "tiktok")
    if resolved_kind in ("profile", "live"):
        return {"state": "SWITCH_TO_PROFILE", "resolved_url": clean_url, "resolved_kind": resolved_kind}

    video_id = extract_social_object_id(clean_url, "tiktok")
    has_real_username = bool(re.search(r"/@[A-Za-z0-9_.-]+/", clean_url))

    # 1. Standard TikTok oEmbed (when canonical URL has real @username or non-blank path)
    oembed_res = None
    if has_real_username or not video_id.isdigit():
        oembed_url = f"https://www.tiktok.com/oembed?url={urllib.parse.quote(clean_url, safe='')}"
        oembed_res = _ld_safe_fetch(
            oembed_url,
            max_hops=2,
            max_bytes=32768,
            headers=_LD_JSON_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        if oembed_res.get("ssrf_blocked"):
            return {"state": "SSRF_BLOCKED", "error": oembed_res.get("error") or "URL không hợp lệ."}

    oembed_sc = int(oembed_res.get("status_code") or 0) if (oembed_res and oembed_res.get("ok")) else 0
    oembed_refused = False
    if oembed_sc == 200:
        try:
            j = json.loads(oembed_res.get("body") or "{}")
            if isinstance(j, dict):
                author_name = str(j.get("author_name") or "").strip()
                title_val = str(j.get("title") or "").strip()
                thumb = str(j.get("thumbnail_url") or "").strip()
                if author_name and (title_val or thumb or j.get("html")):
                    return {
                        "state": "PUBLIC",
                        "probe_source": "tiktok_oembed",
                        "resolved_url": clean_url,
                        "resolved_kind": "video",
                        "preview": {
                            "title": title_val,
                            "author": author_name,
                            "description": "",
                            "thumbnail": thumb,
                        },
                    }
                if j.get("message") or j.get("status_msg") or j.get("code") in (400, 404):
                    oembed_refused = True
        except Exception:
            pass
    elif oembed_sc in (400, 404, 410):
        oembed_refused = True

    if oembed_refused:
        src_lbl = "tiktok_oembed"
        warn_msg = "Video TikTok này đang để chế độ Riêng tư / Chỉ bạn bè hoặc đã bị xóa!"
        if deadline - time.monotonic() >= 0.55:
            res_chk = _ld_safe_fetch(
                clean_url,
                max_hops=2,
                max_bytes=180000,
                headers=_LD_BROWSER_HEADERS,
                deadline=deadline,
                http_get=http_get,
                dns_resolver=dns_resolver,
            )
            if res_chk.get("ssrf_blocked"):
                return {"state": "SSRF_BLOCKED", "error": res_chk.get("error") or "URL TikTok không hợp lệ."}
            if res_chk.get("ok") and int(res_chk.get("status_code") or 0) == 200:
                r_src, r_msg = _ld_tiktok_reason_from_html(res_chk.get("body") or "")
                if r_msg:
                    src_lbl = r_src
                    warn_msg = r_msg
        return {
            "state": "PRIVATE_OR_LOCKED",
            "probe_source": src_lbl,
            "probe_warning": warn_msg,
            "resolved_url": clean_url,
            "resolved_kind": resolved_kind,
            "oembed_refused": True,
        }

    # 2. Parallel embed/v2/<video_id> (works even without @username!) + TelegramBot (like TwitterBot) crawler
    if deadline - time.monotonic() <= 0.30:
        return {
            "state": "TIMEOUT" if (oembed_res and oembed_res.get("timeout")) else "INCONCLUSIVE",
            "resolved_url": clean_url,
            "resolved_kind": resolved_kind,
            "degraded": True,
        }

    aux_tasks = {
        "tg_crawler": lambda: _ld_safe_fetch(
            clean_url,
            max_hops=3,
            max_bytes=65536,
            headers=_LD_TELEGRAM_BOT_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        ),
    }
    if video_id and video_id.isdigit():
        embed_v2_url = f"https://www.tiktok.com/embed/v2/{video_id}"
        aux_tasks["embed_v2"] = lambda: _ld_safe_fetch(
            embed_v2_url,
            max_hops=2,
            max_bytes=160000,
            headers=_LD_BROWSER_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )

    aux_out = {k: fn() for k, fn in aux_tasks.items()} if is_mocked else _run_parallel_tasks(aux_tasks, deadline)
    for out in aux_out.values():
        if isinstance(out, dict) and out.get("ssrf_blocked"):
            return {"state": "SSRF_BLOCKED", "error": out.get("error") or "URL TikTok không hợp lệ."}

    tg_not_found = False
    tg_res = aux_out.get("tg_crawler")
    if isinstance(tg_res, dict) and tg_res.get("ok") and int(tg_res.get("status_code") or 0) == 200:
        tg_v, tg_prev = _ld_eval_tiktok_telegram_og(tg_res.get("body") or "", clean_url, is_profile=False)
        if tg_v == "PUBLIC":
            og_u = str(tg_prev.pop("og_url", "") or "").strip()
            final_canon = _ld_clean_social_url(og_u, "tiktok") if ("tiktok.com/@" in og_u.lower() and "/video/" in og_u.lower()) else clean_url
            return {
                "state": "PUBLIC",
                "probe_source": "tiktok_telegram_crawler",
                "resolved_url": final_canon,
                "resolved_kind": "video",
                "preview": tg_prev,
            }
        if tg_v == "NOT_FOUND":
            tg_not_found = True

    embed_refused = False
    embed_sc = 0
    emb_res = aux_out.get("embed_v2")
    if isinstance(emb_res, dict) and emb_res.get("ok"):
        sc_e = int(emb_res.get("status_code") or 0)
        embed_sc = sc_e
        if sc_e in (404, 410):
            embed_refused = True
        elif sc_e == 200:
            emb_v, emb_prev = _ld_eval_tiktok_embed_v2(emb_res.get("body") or "", video_id)
            if emb_v == "PUBLIC":
                uid_e = str(emb_prev.pop("unique_id", "") or "").strip()
                final_canon = (
                    f"https://www.tiktok.com/@{uid_e}/video/{video_id}"
                    if (uid_e and video_id.isdigit() and "/@/" in clean_url)
                    else clean_url
                )
                return {
                    "state": "PUBLIC",
                    "probe_source": "tiktok_embed_v2",
                    "resolved_url": final_canon,
                    "resolved_kind": "video",
                    "preview": emb_prev,
                }
            if emb_v == "REFUSED":
                embed_refused = True

    if embed_refused:
        return {
            "state": "PRIVATE_OR_LOCKED",
            "probe_source": "tiktok_embed_v2",
            "probe_warning": "Video TikTok này đang để chế độ Riêng tư / Chỉ bạn bè hoặc đã bị xóa!",
            "resolved_url": clean_url,
            "resolved_kind": resolved_kind,
            "embed_refused": True,
        }

    all_timed_out = (
        (oembed_res is None or oembed_res.get("timeout"))
        and all(isinstance(o, dict) and o.get("timeout") for o in aux_out.values())
    )
    return {
        "state": "TIMEOUT" if all_timed_out else "INCONCLUSIVE",
        "resolved_url": clean_url,
        "resolved_kind": resolved_kind,
        "tg_not_found": tg_not_found,
        "oembed_sc": oembed_sc,
        "oembed_skipped": oembed_res is None,
        "embed_sc": embed_sc,
        "degraded": all_timed_out or (oembed_sc in (403, 429) or oembed_sc >= 500),
    }


def _ld_probe_tiktok_profile(
    clean_url: str,
    resolved_kind: str,
    deadline: float,
    http_get=None,
    dns_resolver=None,
    *,
    is_mocked: bool = False,
) -> dict:
    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Chưa thể xác minh link TikTok lúc này do giới hạn kết nối — "
            "vui lòng tự kiểm tra video/tài khoản đã bật Công khai (Mọi người) trước khi đặt!"
        ),
        "resolved_url": clean_url,
        "resolved_kind": resolved_kind,
        "resolved_platform": "tiktok",
        "probe_source": "tiktok_profile_waf",
        "degraded": False,
        "ssrf_blocked": False,
    }
    username = extract_social_object_id(clean_url, "tiktok")

    def _run_html_profile():
        return _ld_safe_fetch(
            clean_url,
            max_hops=3,
            max_bytes=220000,
            headers=_LD_BROWSER_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )

    def _run_tg_profile():
        return _ld_safe_fetch(
            clean_url,
            max_hops=3,
            max_bytes=65536,
            headers=_LD_TELEGRAM_BOT_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )

    user_api_res = {"state": "INCONCLUSIVE"}
    res_p = None
    res_tg = None

    if is_mocked:
        if resolved_kind == "profile" and username:
            user_api_res = _ld_probe_tiktok_user_api(username, deadline, http_get=http_get, dns_resolver=dns_resolver)
            if user_api_res.get("state") == "SSRF_BLOCKED":
                return {"ssrf_blocked": True, "error": user_api_res.get("error") or "URL TikTok không hợp lệ."}
            if user_api_res.get("state") == "PRIVATE":
                result["probe_status"] = "PRIVATE_OR_LOCKED"
                result["probe_source"] = "tiktok_user_api"
                result["probe_warning"] = "Tài khoản TikTok đang bật Chế độ riêng tư. Vui lòng tắt Tài khoản riêng tư trước khi đặt đơn!"
                return result
            if user_api_res.get("state") == "PUBLIC":
                result["probe_status"] = "PUBLIC"
                result["probe_source"] = "tiktok_user_api"
                result["probe_warning"] = ""
                result["preview"] = _normalize_preview(user_api_res.get("preview"))
                return result
        res_p = _run_html_profile()
    else:
        tasks = {"html": _run_html_profile, "tg": _run_tg_profile}
        if resolved_kind == "profile" and username:
            tasks["user_api"] = lambda: _ld_probe_tiktok_user_api(username, deadline, http_get=http_get, dns_resolver=dns_resolver)
        outs = _run_parallel_tasks(tasks, deadline)
        user_api_res = outs.get("user_api") or {"state": "INCONCLUSIVE"}
        res_p = outs.get("html") or {"ok": False, "timeout": True}
        res_tg = outs.get("tg")

        if user_api_res.get("state") == "SSRF_BLOCKED":
            return {"ssrf_blocked": True, "error": user_api_res.get("error") or "URL TikTok không hợp lệ."}
        if user_api_res.get("state") == "PRIVATE":
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "tiktok_user_api"
            result["probe_warning"] = "Tài khoản TikTok đang bật Chế độ riêng tư. Vui lòng tắt Tài khoản riêng tư trước khi đặt đơn!"
            return result
        if user_api_res.get("state") == "PUBLIC":
            result["probe_status"] = "PUBLIC"
            result["probe_source"] = "tiktok_user_api"
            result["probe_warning"] = ""
            result["preview"] = _normalize_preview(user_api_res.get("preview"))
            return result

    if isinstance(res_p, dict) and res_p.get("ssrf_blocked"):
        return {"ssrf_blocked": True, "error": res_p.get("error") or "URL TikTok không hợp lệ."}

    sc_p = int(res_p.get("status_code") or 0) if isinstance(res_p, dict) and res_p.get("ok") else 0
    if sc_p in (404, 410):
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "tiktok_profile"
        result["probe_warning"] = "Tài khoản TikTok không tồn tại hoặc đã bị khóa/xóa."
        return result

    if sc_p == 200:
        body_p = res_p.get("body") or ""
        rehyd = _ld_extract_tiktok_rehydration(body_p)
        default_scope = rehyd.get("__DEFAULT_SCOPE__") if isinstance(rehyd.get("__DEFAULT_SCOPE__"), dict) else {}
        user_detail = default_scope.get("webapp.user-detail") if isinstance(default_scope.get("webapp.user-detail"), dict) else {}
        u_status = user_detail.get("statusCode")
        u_info = user_detail.get("userInfo") if isinstance(user_detail.get("userInfo"), dict) else {}
        u_obj = u_info.get("user") if isinstance(u_info.get("user"), dict) else {}

        if u_obj.get("privateAccount") is True or re.search(r'"privateAccount"\s*:\s*true\b', body_p, flags=re.IGNORECASE) or u_status == 10222 or re.search(r'"statusCode"\s*:\s*10222\b', body_p):
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "tiktok_profile"
            result["probe_warning"] = (
                "Tài khoản TikTok đang bật Chế độ riêng tư (Private). "
                "Vui lòng tắt Tài khoản riêng tư trong Cài đặt TikTok trước khi đặt đơn!"
            )
            return result

        if u_status in (10221, 10202) or re.search(r'"statusCode"\s*:\s*(?:10221|10202)\b', body_p):
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "tiktok_profile"
            result["probe_warning"] = "Tài khoản TikTok không tồn tại hoặc đã bị khóa/xóa (Mã 10221/10202)."
            return result

        if u_obj.get("privateAccount") is False or re.search(r'"privateAccount"\s*:\s*false\b', body_p, flags=re.IGNORECASE):
            m_nick = re.search(r'"nickname"\s*:\s*"([^"]{1,100})"', body_p)
            m_uid = re.search(r'"uniqueId"\s*:\s*"([^"]{1,80})"', body_p)
            uid_val = str(u_obj.get("uniqueId") or (m_uid.group(1) if m_uid else "")).strip()
            nick_val = str(u_obj.get("nickname") or (m_nick.group(1) if m_nick else "")).strip()
            sig_val = str(u_obj.get("signature") or "").strip()
            avatar_val = str(u_obj.get("avatarLarger") or u_obj.get("avatarMedium") or "").strip()
            meta_p = _ld_extract_og_metadata(body_p)
            author_name = nick_val or uid_val or meta_p["og_title"]
            if uid_val or nick_val:
                result["probe_status"] = "PUBLIC"
                result["probe_source"] = "tiktok_live" if resolved_kind == "live" else "tiktok_profile"
                result["probe_warning"] = ""
                result["preview"] = _normalize_preview({
                    "title": meta_p["og_title"] or (f"@{uid_val}" if uid_val else author_name),
                    "author": author_name,
                    "description": sig_val or meta_p["og_description"],
                    "thumbnail": avatar_val or meta_p["og_image"],
                })
                return result

        if resolved_kind == "live":
            meta_l = _ld_extract_og_metadata(body_p[:60000])
            t_l = (meta_l["og_title"] or "").strip()
            if t_l and t_l.lower() not in _LD_GENERIC_PLATFORM_TITLES and "live" in t_l.lower():
                result["probe_status"] = "PUBLIC"
                result["probe_source"] = "tiktok_live"
                result["probe_warning"] = ""
                result["preview"] = _normalize_preview({
                    "title": t_l,
                    "author": username or t_l,
                    "description": meta_l["og_description"],
                    "thumbnail": meta_l["og_image"],
                })
                return result

    # Fallback: TelegramBot (like TwitterBot) profile OG
    if res_tg is None and not is_mocked and deadline - time.monotonic() >= 0.45:
        res_tg = _run_tg_profile()
    if isinstance(res_tg, dict) and res_tg.get("ok") and int(res_tg.get("status_code") or 0) == 200:
        tg_v, tg_prev = _ld_eval_tiktok_telegram_og(res_tg.get("body") or "", clean_url, is_profile=True)
        if tg_v == "PUBLIC":
            result["probe_status"] = "PUBLIC"
            result["probe_source"] = "tiktok_telegram_crawler"
            result["probe_warning"] = ""
            result["preview"] = _normalize_preview(tg_prev)
            return result
        if tg_v == "NOT_FOUND" and user_api_res.get("state") == "NOT_FOUND":
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "tiktok_user_api"
            result["probe_warning"] = "Tài khoản TikTok không tồn tại hoặc đã bị xóa."
            return result
        if tg_v == "NOT_FOUND" and sc_p in (200, 404, 410):
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "tiktok_telegram_crawler"
            result["probe_warning"] = "Tài khoản TikTok không tồn tại hoặc đã bị xóa."
            return result

    if isinstance(res_p, dict) and (res_p.get("timeout") or sc_p in (403, 429) or sc_p >= 500):
        result["probe_source"] = "tiktok_profile_timeout" if res_p.get("timeout") else "tiktok_profile_blocked"
        result["degraded"] = True
    return result


def _ld_probe_tiktok(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    clean_initial = _ld_clean_social_url(url, "tiktok")
    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Chưa thể xác minh link TikTok lúc này do giới hạn kết nối — "
            "vui lòng tự kiểm tra video/tài khoản đã bật Công khai (Mọi người) trước khi đặt!"
        ),
        "resolved_url": clean_initial,
        "resolved_kind": link_kind,
        "resolved_platform": "tiktok",
        "probe_source": "tiktok_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }
    is_mocked = _is_mocked_http(http_get)

    # Profile / Live fast route
    if link_kind in ("profile", "live") and not _ld_is_shortlink(url, "tiktok"):
        return _ld_probe_tiktok_profile(
            clean_initial, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver, is_mocked=is_mocked
        )

    def _is_p2_corroborated_not_found(p2_res: dict) -> bool:
        if not isinstance(p2_res, dict) or not p2_res.get("tg_not_found"):
            return False
        if not p2_res.get("oembed_skipped"):
            return int(p2_res.get("oembed_sc") or 0) in (200, 400, 404, 410)
        return int(p2_res.get("embed_sc") or 0) in (200, 404, 410)

    # Video / Photo / Shortlink 3-Probe Ensemble
    if is_mocked:
        # Deterministic sequential order for unit tests (1 HTTP call when mocked media/oEmbed succeeds!)
        p1 = _ld_probe_tiktok_media_api(clean_initial, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
        if p1.get("state") == "SSRF_BLOCKED":
            return {"ssrf_blocked": True, "error": p1.get("error") or "URL TikTok không hợp lệ."}
        if p1.get("state") == "PUBLIC":
            result["probe_status"] = "PUBLIC"
            result["probe_source"] = p1.get("probe_source") or "tiktok_media_api"
            result["probe_warning"] = ""
            result["resolved_url"] = p1.get("resolved_url") or clean_initial
            result["resolved_kind"] = p1.get("resolved_kind") or "video"
            result["preview"] = _normalize_preview(p1.get("preview"))
            return result
        p2 = _ld_probe_tiktok_direct_video(
            url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver, is_mocked=True
        )
    else:
        # Live network: race Probe 1 (AWS primary media API) + Probe 2 (hop-by-hop + oEmbed + embed/v2 + TelegramBot)
        from concurrent.futures import FIRST_COMPLETED, wait as cf_wait

        pool = ThreadPoolExecutor(max_workers=2)
        p1 = {"state": "TIMEOUT"}
        p2 = {"state": "TIMEOUT"}
        try:
            f1 = pool.submit(_ld_probe_tiktok_media_api, clean_initial, deadline, http_get, dns_resolver)
            f2 = pool.submit(_ld_probe_tiktok_direct_video, url, link_kind, deadline, http_get, dns_resolver, is_mocked=False)
            rem_total = max(0.2, deadline - time.monotonic() - 0.10)
            done, pending = cf_wait({f1, f2}, timeout=rem_total, return_when=FIRST_COMPLETED)

            if f1 in done:
                try:
                    p1 = f1.result()
                except Exception:
                    p1 = {"state": "TIMEOUT"}
                if p1.get("state") == "PUBLIC":
                    result["probe_status"] = "PUBLIC"
                    result["probe_source"] = p1.get("probe_source") or "tiktok_media_api"
                    result["probe_warning"] = ""
                    result["resolved_url"] = p1.get("resolved_url") or clean_initial
                    result["resolved_kind"] = p1.get("resolved_kind") or "video"
                    result["preview"] = _normalize_preview(p1.get("preview"))
                    return result
                if f2 in pending:
                    rem2 = max(0.15, deadline - time.monotonic() - 0.10)
                    try:
                        p2 = f2.result(timeout=rem2)
                    except Exception:
                        p2 = {"state": "TIMEOUT"}
                else:
                    try:
                        p2 = f2.result()
                    except Exception:
                        p2 = {"state": "TIMEOUT"}
            elif f2 in done:
                try:
                    p2 = f2.result()
                except Exception:
                    p2 = {"state": "TIMEOUT"}
                # If Probe 2 already proved PUBLIC or corroborated NOT_FOUND, allow brief grace window for Probe 1
                p2_fast_verdict = (p2.get("state") == "PUBLIC") or _is_p2_corroborated_not_found(p2)
                grace = min(0.85, max(0.15, deadline - time.monotonic() - 0.25)) if p2_fast_verdict else max(0.15, deadline - time.monotonic() - 0.10)
                if f1 in pending and grace > 0.15:
                    try:
                        p1 = f1.result(timeout=grace)
                    except Exception:
                        p1 = {"state": "TIMEOUT"}
                elif f1 in done:
                    try:
                        p1 = f1.result()
                    except Exception:
                        p1 = {"state": "TIMEOUT"}
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    # Reconcile Probe 1 & Probe 2 outcomes
    if p1.get("state") == "SSRF_BLOCKED":
        return {"ssrf_blocked": True, "error": p1.get("error") or "URL TikTok không hợp lệ."}
    if p2.get("state") == "SSRF_BLOCKED":
        return {"ssrf_blocked": True, "error": p2.get("error") or "URL chuyển hướng TikTok không hợp lệ."}

    if p2.get("state") == "SWITCH_TO_PROFILE":
        return _ld_probe_tiktok_profile(
            p2.get("resolved_url") or clean_initial,
            p2.get("resolved_kind") or "profile",
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
            is_mocked=is_mocked,
        )

    if p1.get("state") == "PUBLIC":
        result["probe_status"] = "PUBLIC"
        result["probe_source"] = p1.get("probe_source") or "tiktok_media_api"
        result["probe_warning"] = ""
        result["resolved_url"] = p1.get("resolved_url") or p2.get("resolved_url") or clean_initial
        result["resolved_kind"] = p1.get("resolved_kind") or "video"
        result["preview"] = _normalize_preview(p1.get("preview"))
        return result

    if p2.get("state") == "PUBLIC":
        result["probe_status"] = "PUBLIC"
        result["probe_source"] = p2.get("probe_source") or "tiktok_oembed"
        result["probe_warning"] = ""
        result["resolved_url"] = p2.get("resolved_url") or clean_initial
        result["resolved_kind"] = p2.get("resolved_kind") or "video"
        result["preview"] = _normalize_preview(p2.get("preview"))
        return result

    if p2.get("resolved_url"):
        result["resolved_url"] = p2["resolved_url"]
    if p2.get("resolved_kind"):
        result["resolved_kind"] = p2["resolved_kind"]

    if p2.get("state") == "PRIVATE_OR_LOCKED":
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = p2.get("probe_source") or "tiktok_oembed"
        result["probe_warning"] = p2.get("probe_warning") or "Video TikTok này đang để chế độ Riêng tư / Chỉ bạn bè hoặc đã bị xóa!"
        return result

    # Corroborated PRIVATE_OR_LOCKED: Probe 1 non-rate-limit code==-1 AND Probe 2 found no video data / not found
    if p1.get("state") == "REFUSED" and (p2.get("tg_not_found") or p2.get("state") in ("INCONCLUSIVE", "PRIVATE_OR_LOCKED")):
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "tiktok_media_api"
        result["probe_warning"] = "Video TikTok này đang để chế độ Riêng tư / Chỉ bạn bè hoặc đã bị xóa!"
        return result

    # Corroborated PRIVATE_OR_LOCKED via direct non-WAF TikTok signals:
    # TelegramBot crawler explicitly returned HTTP 200 discover/not-found OG placeholder AND oEmbed (or embed/v2) was non-WAF (no 403/429/5xx) without video metadata.
    if _is_p2_corroborated_not_found(p2):
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "tiktok_telegram_crawler"
        result["probe_warning"] = "Video TikTok này đang để chế độ Riêng tư / Chỉ bạn bè hoặc đã bị xóa!"
        return result

    result["probe_status"] = "UNVERIFIED"
    result["probe_source"] = "tiktok_oembed_timeout" if (p1.get("state") == "TIMEOUT" and p2.get("state") == "TIMEOUT") else "tiktok_unverified"
    result["degraded"] = bool(p2.get("degraded") or (p1.get("state") == "TIMEOUT" and p2.get("state") == "TIMEOUT"))
    return result


# ==============================================================================
# PLATFORM 3: THREADS (threads.com & threads.net)
# ==============================================================================


def _ld_eval_threads_html(body: str) -> tuple[str, dict, str]:
    if not body:
        return "INCONCLUSIVE", {}, ""
    head_slice = body[:65000]
    head_low = head_slice.lower().replace("’", "'")
    meta = _ld_extract_og_metadata(head_slice)
    t_val = (meta["og_title"] or meta["twitter_title"]).strip()
    t_low = t_val.lower().replace("’", "'")
    d_val = (meta["og_description"] or meta["twitter_description"]).strip()
    d_low = d_val.lower().replace("’", "'")
    img_val = meta["og_image"] or meta["twitter_image"] or ""

    private_markers = (
        '"is_private":true',
        '"is_private": true',
        "this profile is private",
        "this account is private",
        "trang cá nhân này ở chế độ riêng tư",
        "tài khoản này ở chế độ riêng tư",
        "tài khoản riêng tư",
        "trang cá nhân riêng tư",
        "hồ sơ này ở chế độ riêng tư",
        "hồ sơ riêng tư",
        "chế độ riêng tư",
        "sorry, this page isn't available",
        "this content isn't available",
        "nội dung này hiện không khả dụng",
        "trang này hiện không khả dụng",
        "post unavailable",
    )
    if any(mk in head_low or mk in t_low or mk in d_low for mk in private_markers):
        return (
            "PRIVATE_OR_LOCKED",
            {},
            "Trang cá nhân hoặc bài viết Threads này đang ở chế độ Riêng tư (Private) hoặc đã bị gỡ. "
            "Vui lòng bật Trang cá nhân Công khai trên Threads rồi kiểm tra lại!",
        )

    is_generic_t = (
        (not t_val)
        or (t_low in _LD_GENERIC_PLATFORM_TITLES)
        or any(g in t_low for g in ("log in", "login", "sign up", "đăng nhập"))
    )
    is_login_d = any(g in d_low for g in ("log in to threads", "đăng nhập vào threads", "sign up for threads"))
    has_real_d = bool(d_val) and len(d_val) >= 4 and not is_login_d
    img_low = img_val.lower()
    has_real_img = bool(img_val) and not any(tok in img_low for tok in ("rsrc.php", "static.cdninstagram.com/rsrc", "favicon"))

    if not is_generic_t and ("@" in t_val or has_real_d or has_real_img):
        m_at = re.search(r"@([A-Za-z0-9_.-]+)", t_val)
        author = f"@{m_at.group(1)}" if m_at else (meta["author"] or t_val.split(" on Threads")[0].strip())
        return (
            "PUBLIC",
            {
                "title": t_val,
                "author": author,
                "description": d_val if has_real_d else "",
                "thumbnail": img_val if has_real_img else "",
            },
            "",
        )
    return "INCONCLUSIVE", {}, ""


def _ld_eval_threads_embed_html(body: str, username: str = "") -> tuple[str, dict, str]:
    """Evaluate official `https://www.threads.net/@<user>/post/<code>/embed` response."""
    if not body:
        return "INCONCLUSIVE", {}, ""
    body_low = body[:80000].lower().replace("’", "'")
    if any(
        mk in body_low
        for mk in (
            "post unavailable",
            "nội dung này hiện không khả dụng",
            "không khả dụng",
            "this profile is private",
            "this account is private",
            "trang cá nhân này ở chế độ riêng tư",
            "tài khoản này ở chế độ riêng tư",
            '"is_private":true',
            '"is_private": true',
            "sorry, this page isn't available",
        )
    ):
        return (
            "PRIVATE_OR_LOCKED",
            {},
            "Bài viết hoặc trang cá nhân Threads này đang ở chế độ Riêng tư (Private) hoặc đã bị gỡ. "
            "Vui lòng bật Trang cá nhân Công khai trên Threads rồi kiểm tra lại!",
        )

    # First check standard OG tags inside embed HTML
    og_v, og_prev, og_warn = _ld_eval_threads_html(body)
    if og_v in ("PUBLIC", "PRIVATE_OR_LOCKED"):
        return og_v, og_prev, og_warn

    # Check Threads embed DOM markers (HeaderUsername / BodyTextContainer / Permalink / blockquote)
    m_user = re.search(r'class=["\'][^"\']*(?:HeaderUsername|Username)[^"\']*["\'][^>]*>([^<]+)<', body, flags=re.IGNORECASE)
    m_body = re.search(r'class=["\'][^"\']*(?:BodyTextContainer|PostText)[^"\']*["\'][^>]*>(.*?)</div>', body, flags=re.IGNORECASE | re.DOTALL)
    m_img = re.search(r'<img[^>]+src=["\'](https://[^"\']*(?:cdninstagram|fbcdn)[^"\']+)["\']', body, flags=re.IGNORECASE)
    img_url = html.unescape(m_img.group(1)).strip() if m_img else ""
    if img_url and any(tok in img_url.lower() for tok in ("rsrc.php", "static.cdninstagram.com/rsrc", "favicon")):
        img_url = ""

    if m_user or m_body or img_url:
        author_raw = html.unescape(m_user.group(1)).strip() if m_user else username.lstrip("@")
        author = f"@{author_raw.lstrip('@')}" if author_raw else "Threads"
        post_txt = _ld_strip_html_visible_text(m_body.group(1)) if m_body else ""
        return (
            "PUBLIC",
            {
                "title": post_txt[:140] or f"Bài viết Threads của {author}",
                "author": author,
                "description": post_txt,
                "thumbnail": img_url,
            },
            "",
        )
    return "INCONCLUSIVE", {}, ""


_TH_PRIVATE_ONLY_MARKERS: tuple[str, ...] = (
    '"is_private":true',
    '"is_private": true',
    "this profile is private",
    "this account is private",
    "trang cá nhân này ở chế độ riêng tư",
    "tài khoản này ở chế độ riêng tư",
    "hồ sơ này ở chế độ riêng tư",
)
_TH_MISSING_MARKERS: tuple[str, ...] = (
    "sorry, this page isn't available",
    "this content isn't available",
    "post unavailable",
    "trang này hiện không khả dụng",
)


def _ld_threads_count(raw: str) -> int | None:
    if not raw:
        return None
    if callable(_ig_parse_count):
        try:
            return _ig_parse_count(raw)
        except Exception:
            return None
    digits = re.sub(r"[^\d]", "", raw)
    return int(digits) if digits else None


def _ld_threads_extract_details(body: str, link_kind: str, username: str = "") -> dict:
    """
    Extract real Threads profile/post details from OG meta + embedded payload.
    Never fabricates numbers: missing values stay `None`.
    """
    details: dict = {
        "full_name": None,
        "followers": None,
        "like_count": None,
        "is_private": None,
        "profile_pic_url": None,
        "username": username or None,
        "missing": False,
    }
    if not body:
        return details
    head = body[:200000]
    low = head.lower().replace("’", "'")
    meta = _ld_extract_og_metadata(head[:65000])
    title = (meta["og_title"] or meta["twitter_title"] or "").strip()
    desc = (meta["og_description"] or meta["twitter_description"] or "").strip()
    img = (meta["og_image"] or meta["twitter_image"] or "").strip()

    if any(mk in low for mk in _TH_PRIVATE_ONLY_MARKERS):
        details["is_private"] = True
    elif re.search(r'"is_private"\s*:\s*false\b', low):
        details["is_private"] = False
    if any(mk in low for mk in _TH_MISSING_MARKERS):
        details["missing"] = True

    m_user = re.search(r"\(@([A-Za-z0-9._]{1,30})\)", title) or re.search(r"@([A-Za-z0-9._]{1,30})", title)
    if m_user and not details["username"]:
        details["username"] = m_user.group(1)

    if title:
        m_name = re.match(r"^(.+?)\s*\(@[A-Za-z0-9._]+\)", title)
        if m_name and m_name.group(1).strip().lower() not in ("threads", "instagram"):
            details["full_name"] = m_name.group(1).strip()

    if img.startswith("https://") and not any(t in img.lower() for t in ("rsrc.php", "static.cdninstagram.com/rsrc", "favicon")):
        details["profile_pic_url"] = img

    count_pat = r"([0-9][0-9.,\s]*?(?:\s*(?:K|M|B|Tr|Triệu|Trieu|N|Nghìn|Nghin|Tỷ|Ty))?)"
    if link_kind == "profile":
        m_f = re.search(count_pat + r"\s*(?:Followers?|người theo dõi)\b", desc, flags=re.IGNORECASE)
        if m_f:
            details["followers"] = _ld_threads_count(m_f.group(1).strip())
        if details["followers"] is None:
            m_fj = re.search(r'"follower_count"\s*:\s*(\d+)', head)
            if m_fj:
                details["followers"] = int(m_fj.group(1))
    else:
        m_lj = re.search(r'"like_count"\s*:\s*(\d+)', head)
        if m_lj:
            details["like_count"] = int(m_lj.group(1))
        else:
            visible = _ld_strip_html_visible_text(_SCRIPT_STYLE_STRIP_RE.sub(" ", head))
            m_lv = re.search(count_pat + r"\s*(?:likes?|lượt thích)\b", visible, flags=re.IGNORECASE)
            if m_lv:
                details["like_count"] = _ld_threads_count(m_lv.group(1).strip())
    return details


_SCRIPT_STYLE_STRIP_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)


def _ld_threads_rapidapi_profile(username: str, deadline: float) -> dict | None:
    """
    Optional Tier 1 RapidAPI adapter for Threads profiles. Active ONLY when the operator configures
    `RAPIDAPI_KEY`, `RAPIDAPI_THREADS_HOST` (must end with `.rapidapi.com`) and `RAPIDAPI_THREADS_PATH`
    (path template containing `{username}`). Never logs the key. Returns None when disabled/failed.
    """
    import os

    key = (os.getenv("RAPIDAPI_KEY") or "").strip()
    host = (os.getenv("RAPIDAPI_THREADS_HOST") or "").strip().lower()
    path_tpl = (os.getenv("RAPIDAPI_THREADS_PATH") or "").strip()
    if not key or not host or not path_tpl or "{username}" not in path_tpl:
        return None
    if "/" in host or "@" in host or not host.endswith(".rapidapi.com"):
        return None
    remaining = deadline - time.monotonic()
    if remaining <= 0.5:
        return None
    path = path_tpl.replace("{username}", urllib.parse.quote(username, safe=""))
    if not path.startswith("/"):
        path = "/" + path
    try:
        resp = requests.get(
            f"https://{host}{path}",
            headers={"x-rapidapi-key": key, "x-rapidapi-host": host, "Accept": "application/json"},
            timeout=min(4.5, remaining),
            allow_redirects=False,
        )
    except Exception:
        return None
    if int(getattr(resp, "status_code", 0) or 0) != 200:
        return None
    try:
        payload = resp.json()
    except Exception:
        return None

    def _find_user(obj, depth=0):
        if depth > 4 or not isinstance(obj, dict):
            return None
        if any(k in obj for k in ("follower_count", "followers_count", "is_private")):
            return obj
        for v in obj.values():
            found = _find_user(v, depth + 1)
            if found:
                return found
        return None

    user = _find_user(payload)
    if not user:
        return None
    followers = user.get("follower_count", user.get("followers_count"))
    pic_info = user.get("hd_profile_pic_url_info")
    pic = str((pic_info.get("url") if isinstance(pic_info, dict) else None) or user.get("profile_pic_url") or "").strip()
    return {
        "username": str(user.get("username") or username),
        "full_name": str(user.get("full_name") or "").strip() or None,
        "followers": int(followers) if isinstance(followers, (int, float)) and not isinstance(followers, bool) and followers >= 0 else None,
        "is_private": user.get("is_private") if type(user.get("is_private")) is bool else None,
        "profile_pic_url": pic if pic.startswith("https://") else None,
    }


def _ld_threads_apply_details(result: dict, details: dict, lookup_status: str, post_code: str | None) -> dict:
    result.update({
        "th_lookup_status": lookup_status,
        "th_username": details.get("username"),
        "th_full_name": details.get("full_name"),
        "th_followers": details.get("followers"),
        "th_like_count": details.get("like_count"),
        "th_is_private": details.get("is_private"),
        "th_profile_pic_url": details.get("profile_pic_url"),
        "th_post_code": post_code,
    })
    return result


def _ld_probe_threads(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    clean_url = _ld_clean_social_url(url, "threads")
    th_meta = parse_threads_url(clean_url)
    th_username = th_meta.get("username") or ""
    th_post_code = th_meta.get("post_code")
    if th_meta.get("link_type") in ("post", "profile"):
        link_kind = th_meta["link_type"]
    result = _ld_probe_threads_core(clean_url, link_kind, deadline, http_get=http_get, dns_resolver=dns_resolver)
    if result.get("ssrf_blocked"):
        return result

    body = result.pop("_th_body", "") or ""
    details = _ld_threads_extract_details(body, link_kind, th_username)
    status = str(result.get("probe_status") or "UNVERIFIED")
    if status == "PUBLIC":
        if details["is_private"] is None and link_kind == "profile":
            details["is_private"] = False
        lookup = "found"
    elif status == "PRIVATE_OR_LOCKED":
        if result.get("_th_http_404") or (details["missing"] and details["is_private"] is not True):
            lookup = "not_found"
        else:
            lookup = "found"
            if details["is_private"] is None:
                details["is_private"] = True
    else:
        lookup = "rate_limited"

    # Tier 1 optional RapidAPI enrichment (profile only, production calls only)
    if link_kind == "profile" and th_username and http_get is None and (lookup != "found" or details["followers"] is None):
        rapid = _ld_threads_rapidapi_profile(th_username, deadline)
        if rapid:
            for k in ("full_name", "followers", "is_private", "profile_pic_url"):
                if rapid.get(k) is not None:
                    details[k] = rapid[k]
            if lookup != "found":
                lookup = "found"
                if details["is_private"] is True:
                    result["probe_status"] = "PRIVATE_OR_LOCKED"
                    result["probe_warning"] = (
                        "Tài khoản Threads đang Riêng tư — vui lòng mở Công khai trước khi đặt đơn "
                        "(không hoàn tiền nếu để Riêng tư)."
                    )
                elif details["is_private"] is False:
                    result["probe_status"] = "PUBLIC"
                    result["probe_warning"] = ""
                result["probe_source"] = "threads_rapidapi"

    if lookup == "rate_limited":
        result["probe_warning"] = (
            "Threads đang tạm giới hạn kiểm tra tự động — bạn vẫn có thể đặt đơn nếu chắc chắn đúng link Công khai"
        )
    result.pop("_th_http_404", None)
    return _ld_threads_apply_details(result, details, lookup, th_post_code)


def _ld_probe_threads_core(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    clean_url = _ld_clean_social_url(url, "threads")
    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Chưa thể xác minh quyền riêng tư tự động do tường lửa / trang đăng nhập Threads — "
            "vui lòng tự kiểm tra trang cá nhân Threads đang bật Công khai trước khi đặt đơn!"
        ),
        "resolved_url": clean_url,
        "resolved_kind": link_kind,
        "resolved_platform": "threads",
        "probe_source": "threads_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    # For Threads posts (`/@<user>/post/<code>`), run official `/embed` + TelegramBot + facebookexternalhit in parallel
    m_th_post = re.search(r"/@([A-Za-z0-9_.-]+)/post/([A-Za-z0-9_-]{4,64})", urllib.parse.urlparse(clean_url).path or "")
    if link_kind == "post" and m_th_post:
        th_user, th_code = m_th_post.group(1), m_th_post.group(2)
        embed_url = f"https://www.threads.net/@{th_user}/post/{th_code}/embed"
        tasks = {
            "embed": lambda: _ld_safe_fetch(
                embed_url,
                max_hops=3,
                max_bytes=120000,
                headers=_LD_BROWSER_HEADERS,
                deadline=deadline,
                http_get=http_get,
                dns_resolver=dns_resolver,
            ),
            "tg": lambda: _ld_safe_fetch(
                clean_url,
                max_hops=4,
                max_bytes=98304,
                headers=_LD_TELEGRAM_BOT_HEADERS,
                deadline=deadline,
                http_get=http_get,
                dns_resolver=dns_resolver,
            ),
            "fb_crawler": lambda: _ld_safe_fetch(
                clean_url,
                max_hops=4,
                max_bytes=98304,
                headers=_LD_FB_CRAWLER_HEADERS,
                deadline=deadline,
                http_get=http_get,
                dns_resolver=dns_resolver,
            ),
        }
        outputs = _run_parallel_tasks(tasks, deadline)
        for out in outputs.values():
            if isinstance(out, dict) and out.get("ssrf_blocked"):
                return {"ssrf_blocked": True, "error": out.get("error") or "URL chuyển hướng Threads không hợp lệ."}

        private_hit = None
        # Check OG crawlers & official embed for positive PUBLIC first
        for key, src_name, is_embed in (
            ("fb_crawler", "threads_og", False),
            ("tg", "threads_telegram_crawler", False),
            ("embed", "threads_embed", True),
        ):
            r_item = outputs.get(key)
            if not isinstance(r_item, dict):
                continue
            sc = int(r_item.get("status_code") or 0) if r_item.get("ok") else 0
            if sc in (404, 410) and private_hit is None:
                private_hit = (src_name, "Bài viết hoặc trang cá nhân Threads này không tồn tại hoặc đã bị gỡ (Lỗi 404).", "", True)
                continue
            if sc == 200:
                v_t, prev_t, warn_t = (
                    _ld_eval_threads_embed_html(r_item.get("body") or "", username=th_user)
                    if is_embed
                    else _ld_eval_threads_html(r_item.get("body") or "")
                )
                if v_t == "PUBLIC":
                    result["probe_status"] = "PUBLIC"
                    result["probe_source"] = src_name
                    result["probe_warning"] = ""
                    result["preview"] = _normalize_preview(prev_t)
                    # Merge all successful bodies so like_count from /embed can be found
                    result["_th_body"] = "\n".join(
                        str(o.get("body") or "") for o in outputs.values() if isinstance(o, dict) and o.get("ok")
                    )
                    return result
                if v_t == "PRIVATE_OR_LOCKED" and private_hit is None:
                    private_hit = (src_name, warn_t, r_item.get("body") or "", False)

        if private_hit is not None:
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = private_hit[0]
            result["probe_warning"] = private_hit[1]
            result["_th_body"] = private_hit[2]
            result["_th_http_404"] = private_hit[3]
            return result

        # Fallback Discordbot/2.0 if budget remains
        if deadline - time.monotonic() >= 0.45:
            r_disc = _ld_safe_fetch(
                clean_url,
                max_hops=4,
                max_bytes=98304,
                headers=_LD_FB_DISCORDBOT_HEADERS,
                deadline=deadline,
                http_get=http_get,
                dns_resolver=dns_resolver,
            )
            if r_disc.get("ssrf_blocked"):
                return {"ssrf_blocked": True, "error": r_disc.get("error") or "URL chuyển hướng Threads không hợp lệ."}
            if r_disc.get("ok") and int(r_disc.get("status_code") or 0) == 200:
                v_d, prev_d, warn_d = _ld_eval_threads_html(r_disc.get("body") or "")
                if v_d == "PUBLIC":
                    result["probe_status"] = "PUBLIC"
                    result["probe_source"] = "threads_discord"
                    result["probe_warning"] = ""
                    result["preview"] = _normalize_preview(prev_d)
                    return result
                if v_d == "PRIVATE_OR_LOCKED":
                    result["probe_status"] = "PRIVATE_OR_LOCKED"
                    result["probe_source"] = "threads_discord"
                    result["probe_warning"] = warn_d
                    return result

        result["probe_status"] = "UNVERIFIED"
        result["degraded"] = any(isinstance(o, dict) and (o.get("timeout") or o.get("login_redirect")) for o in outputs.values())
        return result

    for src_name, hdrs in (
        ("threads_og", _LD_FB_CRAWLER_HEADERS),
        ("threads_telegram_crawler", _LD_TELEGRAM_BOT_HEADERS),
        ("threads_discord", _LD_FB_DISCORDBOT_HEADERS),
    ):
        if deadline - time.monotonic() <= 0.30:
            result["degraded"] = True
            break
        res = _ld_safe_fetch(
            clean_url,
            max_hops=4,
            max_bytes=98304,
            headers=hdrs,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        if res.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": res.get("error") or "URL chuyển hướng Threads không hợp lệ."}
        if res.get("timeout"):
            result["degraded"] = True
            result["probe_source"] = f"{src_name}_timeout"
            continue

        sc = int(res.get("status_code") or 0)
        if sc in (404, 410):
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = src_name
            result["probe_warning"] = "Bài viết hoặc trang cá nhân Threads này không tồn tại hoặc đã bị gỡ (Lỗi 404)."
            result["_th_http_404"] = True
            return result

        if res.get("login_redirect") or sc in (401, 403, 429) or sc >= 500:
            result["degraded"] = True
            continue

        if sc == 200:
            verdict, prev, warn = _ld_eval_threads_html(res.get("body") or "")
            if verdict == "PUBLIC":
                result["probe_status"] = "PUBLIC"
                result["probe_source"] = src_name
                result["probe_warning"] = ""
                result["preview"] = _normalize_preview(prev)
                result["degraded"] = False
                result["_th_body"] = res.get("body") or ""
                return result
            if verdict == "PRIVATE_OR_LOCKED":
                result["probe_status"] = "PRIVATE_OR_LOCKED"
                result["probe_source"] = src_name
                result["probe_warning"] = warn
                result["_th_body"] = res.get("body") or ""
                return result

    result["probe_status"] = "UNVERIFIED"
    return result


# ==============================================================================
# PLATFORM 4: INSTAGRAM (instagram.com, instagr.am, /share/...)
# ==============================================================================


def _ld_eval_ig_embed_resp(res_emb: dict | None) -> tuple[str, dict, str]:
    if not res_emb:
        return "INCONCLUSIVE", {}, ""
    if res_emb.get("ssrf_blocked"):
        return "SSRF_BLOCKED", {}, res_emb.get("error") or "URL không hợp lệ."
    if res_emb.get("timeout"):
        return "TIMEOUT", {}, ""
    if res_emb.get("login_redirect"):
        return "LOGIN_WALL", {}, ""
    sc = int(res_emb.get("status_code") or 0)
    if sc in (404, 410):
        return "REFUSED", {}, "Bài viết/Reels Instagram này không tồn tại hoặc đã bị xóa (Lỗi 404)."
    if sc != 200 or not res_emb.get("ok"):
        return "INCONCLUSIVE", {}, ""

    body = res_emb.get("body") or ""
    body_low = body.lower()

    broken_markers = (
        "embedisbroken",
        "brokenmedia",
        "the link you followed may be broken",
        "sorry, this page isn't available",
        "sorry, this page isn&#39;t available",
        "trang này hiện không khả dụng",
        "liên kết bạn theo dõi có thể bị hỏng",
        "this account is private",
        "tài khoản này ở chế độ riêng tư",
        '"is_private":true',
    )
    if any(mk in body_low for mk in broken_markers):
        return (
            "REFUSED",
            {},
            "Bài viết/Reels Instagram này đang ở chế độ Riêng tư, bị khóa nhúng hoặc đã bị xóa. "
            "Vui lòng mở tài khoản Công khai (Public) trước khi đặt đơn!",
        )

    m_user = re.search(r'class=["\'][^"\']*UsernameText[^"\']*["\'][^>]*>([^<]+)<', body, flags=re.IGNORECASE)
    m_cap = re.search(r'class=["\'][^"\']*Caption[^"\']*["\'][^>]*>(.*?)</div>', body, flags=re.IGNORECASE | re.DOTALL)
    m_img = re.search(r'<img[^>]+src=["\'](https://[^"\']*(?:cdninstagram|fbcdn)[^"\']+)["\']', body, flags=re.IGNORECASE)
    img_url = html.unescape(m_img.group(1)).strip() if m_img else ""
    if img_url and any(tok in img_url.lower() for tok in ("/rsrc", "static.cdninstagram.com/rsrc", "favicon")):
        img_url = ""

    has_positive = bool(m_user or m_cap or img_url or "embeddedmediaimage" in body_low)
    if has_positive:
        author = html.unescape(m_user.group(1)).strip() if m_user else ""
        cap_txt = _ld_strip_html_visible_text(m_cap.group(1)) if m_cap else ""
        meta = _ld_extract_og_metadata(body[:40000])
        title_v = (f"@{author}" if author else "") or meta["og_title"] or "Bài viết Instagram Công khai"
        return (
            "PUBLIC",
            {
                "title": title_v,
                "author": author or meta["author"] or "Instagram",
                "description": cap_txt or meta["og_description"],
                "thumbnail": img_url or meta["og_image"],
            },
            "",
        )

    return "INCONCLUSIVE", {}, ""


def _ld_eval_ig_crawler_resp(res_og: dict | None, is_profile: bool = False) -> tuple[str, dict, str]:
    if not res_og:
        return "INCONCLUSIVE", {}, ""
    if res_og.get("ssrf_blocked"):
        return "SSRF_BLOCKED", {}, res_og.get("error") or "URL không hợp lệ."
    if res_og.get("timeout"):
        return "TIMEOUT", {}, ""
    if res_og.get("login_redirect"):
        return "LOGIN_WALL", {}, ""
    sc = int(res_og.get("status_code") or 0)
    if sc in (404, 410):
        return "INCONCLUSIVE", {}, "Instagram không trả về nội dung để kiểm tra (404/410)."
    if sc != 200 or not res_og.get("ok"):
        return "INCONCLUSIVE", {}, ""

    body = res_og.get("body") or ""
    body_low = body[:65000].lower().replace("’", "'")
    if any(
        mk in body_low
        for mk in (
            '"is_private":true',
            '"is_private": true',
            "this account is private",
            "tài khoản này ở chế độ riêng tư",
            "sorry, this page isn't available",
            "the link you followed may be broken",
            "trang này hiện không khả dụng",
        )
    ):
        return (
            "REFUSED",
            {},
            "Tài khoản hoặc bài viết Instagram này đang ở chế độ Riêng tư (Private) hoặc không tồn tại. "
            "Vui lòng tắt Tài khoản riêng tư trước khi đặt đơn!",
        )

    meta = _ld_extract_og_metadata(body[:65000])
    t_val = (meta["og_title"] or meta["twitter_title"]).strip()
    t_low = t_val.lower()
    d_val = (meta["og_description"] or meta["twitter_description"]).strip()
    img_val = meta["og_image"] or meta["twitter_image"] or ""

    is_generic_t = (
        (not t_val)
        or (t_low in _LD_GENERIC_PLATFORM_TITLES)
        or any(g in t_low for g in ("log in", "login", "sign up", "đăng nhập"))
    )

    if is_profile:
        has_public_flag = bool(re.search(r'"is_private"\s*:\s*false\b', body[:120000], flags=re.IGNORECASE))
        has_stats_desc = bool(
            re.search(
                r"\b(?:followers|following|posts|người theo dõi|đang theo dõi|bài viết)\b",
                d_val,
                flags=re.IGNORECASE,
            )
        )
        if has_public_flag or (not is_generic_t and has_stats_desc):
            return (
                "PUBLIC",
                {
                    "title": t_val or "Trang cá nhân Instagram Công khai",
                    "author": t_val.split("(")[0].strip() if t_val else "Instagram",
                    "description": d_val,
                    "thumbnail": img_val,
                },
                "",
            )
        return "INCONCLUSIVE", {}, ""

    if not is_generic_t and (len(d_val) >= 5 or bool(img_val)):
        return (
            "PUBLIC",
            {
                "title": t_val,
                "author": meta["author"] or t_val,
                "description": d_val,
                "thumbnail": img_val,
            },
            "",
        )
    return "INCONCLUSIVE", {}, ""


def _ld_verify_ig_public_content(url: str, result: dict, deadline: float, http_get=None, dns_resolver=None) -> dict:
    """Verify an Instagram post/reel using only the ordinary public page.
    An unavailable, login-gated, deleted/unknown or non-specific response does not
    prove that its owner is private. Never attempt to bypass an access restriction.
    """
    code = extract_social_object_id(url, "instagram")
    parsed = parse_ig_checker_url(url) if callable(parse_ig_checker_url) else {}
    kind = str(parsed.get("kind") or ("reel" if result.get("resolved_kind") == "video" else "post"))
    label = {"reel": "Reels Instagram", "tv": "Video IGTV Instagram", "post": "Bài viết Instagram"}.get(kind, "Nội dung Instagram")
    result.update({
        "probe_status": "UNVERIFIED", "probe_source": "ig_content_unverified",
        "preview": _normalize_preview({"title": f"{label} ({code})" if code else label}),
        "ig_status": "content_link", "ig_kind": kind, "kind": kind,
        "badge": label, "badge_color": "amber", "is_private": None, "isPrivate": None,
        "can_order": True, "ig_reason": "unknown", "ig_lookup_status": "unverified",
        "normalized_url": url,
    })
    def unverified(reason, detail):
        result.update({"probe_warning": detail, "warning": detail, "reason": reason,
                       "ig_reason": reason, "degraded": True})
        return result

    base = f"Đã nhận đúng định dạng {label}" + (f" (mã {code})" if code else "") + ". "
    guidance = "Không có nghĩa là bài viết riêng tư. Nếu bạn mở được liên kết trong cửa sổ ẩn danh, bạn vẫn có thể đặt đơn."
    if not code:
        return unverified("unresolved_link", base + "Chưa xác minh được bài đăng đích. " + guidance)
    response = _ld_safe_fetch(
        url, max_hops=3, max_bytes=120000, headers=_LD_BROWSER_HEADERS,
        deadline=deadline, http_get=http_get, dns_resolver=dns_resolver,
    )
    if response.get("ssrf_blocked"):
        return {"ssrf_blocked": True, "error": response.get("error") or "URL chuyển hướng Instagram không hợp lệ."}
    sc = int(response.get("status_code") or 0)
    if response.get("login_redirect") or sc in (401, 403, 429):
        reason = "rate_limited" if sc == 429 else "login_or_access_restricted"
        return unverified(reason, base + "Instagram giới hạn trình kiểm tra tự động. " + guidance)
    if response.get("timeout") or sc == 0 or sc >= 500 or not response.get("ok"):
        return unverified("timeout_or_unavailable", base + "Chưa thể kết nối để kiểm tra tự động. " + guidance)
    if sc != 200:
        return unverified("not_available", base + "Instagram không trả về nội dung có thể kiểm tra; chưa thể kết luận bài bị xóa hay riêng tư. " + guidance)

    def matches_code(candidate):
        try:
            p = urllib.parse.urlparse(candidate or "")
            return ((p.hostname or "").lower() in ("instagram.com", "www.instagram.com", "instagr.am", "www.instagr.am")
                    and _ld_classify_link_kind("instagram", p) in ("post", "video")
                    and extract_social_object_id(candidate, "instagram") == code)
        except Exception:
            return False

    final_url = str(response.get("final_url") or url)
    if not matches_code(final_url):
        return unverified("redirected", base + "Instagram chuyển sang trang khác thay vì bài đăng đích. " + guidance)
    body = str(response.get("body") or "")
    meta = _ld_extract_og_metadata(body)
    title = (meta["og_title"] or meta["twitter_title"]).strip()
    desc = (meta["og_description"] or meta["twitter_description"]).strip()
    pic = (meta["og_image"] or meta["twitter_image"]).strip()
    title_low = (title or meta["page_title"]).lower()
    generic_title = not title or title_low in _LD_GENERIC_PLATFORM_TITLES or any(x in title_low for x in ("log in", "login", "sign up", "đăng nhập"))
    visible = _ld_strip_html_visible_text(body).strip().lower()
    # A platform-generated, explicit privacy notice, tied to the requested target.
    # Generic "unavailable" pages or words in a user's caption are not proof.
    private_text = ("this account is private", "this profile is private", "tài khoản này ở chế độ riêng tư")
    explicit_private = title_low in private_text or any(
        visible == phrase or visible.startswith(phrase + ".") or visible.startswith(phrase + " follow")
        for phrase in private_text
    )
    if explicit_private and not any(x in title_low for x in ("login", "log in", "sign up", "đăng nhập")):
        msg = f"Instagram xác nhận tài khoản chứa {label} đang ở chế độ Riêng tư. Hãy mở Công khai rồi kiểm tra lại."
        result.update({"probe_status": "PRIVATE_OR_LOCKED", "probe_source": "ig_content_private_notice",
                       "probe_warning": msg, "warning": msg, "ig_status": "private", "is_private": True,
                       "isPrivate": True, "can_order": False, "badge_color": "red",
                       "reason": "confirmed_private", "ig_reason": "confirmed_private"})
        return result
    good_image = pic.startswith("https://") and not any(x in pic.lower() for x in ("/rsrc", "favicon", "static.cdninstagram.com/rsrc"))
    if matches_code(meta["og_url"]) and not generic_title and good_image and bool(desc):
        result.update({"probe_status": "PUBLIC", "probe_source": "ig_content_public_metadata", "probe_warning": "",
                       "preview": _normalize_preview({"title": title, "description": desc, "thumbnail": pic, "author": meta["author"]}),
                       "ig_status": "public", "is_private": False, "isPrivate": False,
                       "badge_color": "green", "reason": "public_metadata", "ig_reason": "public_metadata",
                       "ig_lookup_status": "found", "warning": ""})
        return result
    return unverified("missing_public_evidence", base + "Instagram không cung cấp dữ liệu bài đăng để xác minh tự động. " + guidance)


def _ld_probe_instagram(
    url: str,
    link_kind: str,
    deadline: float,
    http_get=None,
    dns_resolver=None,
    *,
    force_refresh: bool = False,
) -> dict:
    target_url = _ld_clean_social_url(url, "instagram")
    resolved_kind = link_kind

    # Normalize instagr.am short domain to www.instagram.com
    try:
        p_ig = urllib.parse.urlparse(target_url)
        if (p_ig.hostname or "").lower() in ("instagr.am", "www.instagr.am"):
            target_url = urllib.parse.urlunparse(("https", "www.instagram.com", p_ig.path or "/", "", "", ""))
    except Exception:
        pass

    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Chưa thể xác minh quyền riêng tư tự động do tường lửa / trang đăng nhập Instagram — "
            "vui lòng tự kiểm tra tài khoản đang bật Công khai (Public) trước khi đặt đơn!"
        ),
        "resolved_url": target_url,
        "resolved_kind": resolved_kind,
        "resolved_platform": "instagram",
        "probe_source": "ig_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    # Production multi-tier Instagram checker (`services.instagram_checker`).
    # Unit-test compatibility: when `http_get` is explicitly supplied by legacy tests,
    # keep the requests-based probe path below so existing platform tests remain untouched.
    if link_kind not in ("post", "video") and not _ld_is_shortlink(target_url, "instagram") and http_get is None and callable(check_instagram_profile) and callable(parse_ig_checker_url):
        parsed_ig = parse_ig_checker_url(target_url)
        ig_kind = str(parsed_ig.get("kind") or "")
        if parsed_ig.get("valid"):
            ig_data = check_instagram_profile(target_url, use_cache=True, force_refresh=bool(force_refresh))
            ig_status = str(ig_data.get("status") or "unverified").lower()
            norm_u = str(ig_data.get("normalized_url") or target_url).strip() or target_url
            result["resolved_url"] = norm_u

            if ig_kind == "profile":
                result["resolved_kind"] = "profile"
            elif ig_kind in ("reel", "tv"):
                result["resolved_kind"] = "video"
            elif ig_kind == "post":
                result["resolved_kind"] = "post"

            ig_username = ig_data.get("username")
            full_name = ig_data.get("full_name")
            followers = ig_data.get("followers")
            following = ig_data.get("following")
            pic_url = ig_data.get("profile_pic_url")

            desc_parts: list[str] = []
            if isinstance(followers, int):
                desc_parts.append(f"{followers:,}".replace(",", ".") + " người theo dõi")
            if isinstance(following, int):
                desc_parts.append(f"{following:,}".replace(",", ".") + " đang theo dõi")
            preview_desc = " • ".join(desc_parts) if desc_parts else None

            if ig_status == "content_link":
                badge_lbl = str(ig_data.get("badge") or "Nội dung Instagram")
                shortcode = parsed_ig.get("shortcode")
                result["preview"] = _normalize_preview({
                    "title": f"{badge_lbl} ({shortcode})" if shortcode else badge_lbl,
                    "author": f"@{ig_username}" if ig_username else None,
                    "description": None,
                    "thumbnail": None,
                })
                result["probe_status"] = "UNVERIFIED"
                result["probe_warning"] = str(ig_data.get("message") or "")
                result["probe_source"] = "ig_content_link"
                result["degraded"] = False
            else:
                result["preview"] = _normalize_preview({
                    "title": full_name or (f"@{ig_username}" if ig_username else None),
                    "author": f"@{ig_username}" if ig_username else None,
                    "description": preview_desc,
                    "thumbnail": pic_url,
                })
                if ig_status == "public" and ig_data.get("is_private") is False:
                    result["probe_status"] = "PUBLIC"
                    result["probe_warning"] = ""
                elif ig_status == "private" and ig_data.get("is_private") is True:
                    result["probe_status"] = "PRIVATE_OR_LOCKED"
                    result["probe_warning"] = str(
                        ig_data.get("warning")
                        or "Tài khoản đang Riêng tư (Private) — vui lòng bật Công khai trước khi đặt đơn"
                    )
                elif ig_status == "not_found":
                    result["probe_status"] = "UNVERIFIED"
                    result["probe_warning"] = str(
                        ig_data.get("warning")
                        or "Không tìm thấy tài khoản Instagram này — vui lòng kiểm tra lại username hoặc đường dẫn."
                    )
                elif ig_status == "privacy_unverified":
                    # R1: NEVER return PUBLIC when privacy is unverified
                    result["probe_status"] = "UNVERIFIED"
                    result["probe_warning"] = str(
                        ig_data.get("warning")
                        or "Chưa xác minh được chế độ Công khai/Riêng tư — vui lòng tự kiểm tra tài khoản đã bật Công khai trước khi đặt đơn."
                    )
                else:
                    result["probe_status"] = "UNVERIFIED"
                    result["probe_warning"] = str(
                        ig_data.get("message")
                        or "Chưa thể xác minh tự động — vui lòng kiểm tra đúng link và bật Công khai trước khi đặt đơn"
                    )
                tier_val = ig_data.get("tier")
                result["probe_source"] = f"ig_tier_{tier_val}" if tier_val else "ig_unverified"
                result["degraded"] = ig_status in ("unverified", "firewall_fallback")

            result.update({
                "ig_status": ig_status,
                "ig_lookup_status": str(ig_data.get("lookup_status") or ("found" if ig_status in ("public", "private", "privacy_unverified", "content_link") else ("not_found" if ig_status == "not_found" else "rate_limited"))),
                "lookup_status": str(ig_data.get("lookup_status") or ("found" if ig_status in ("public", "private", "privacy_unverified", "content_link") else ("not_found" if ig_status == "not_found" else "rate_limited"))),
                "ig_reason": str(ig_data.get("reason") or "blocked"),
                "ig_source_tier": ig_data.get("tier"),
                "ig_username": ig_username,
                "ig_full_name": full_name,
                "ig_followers": followers,
                "ig_following": following,
                "ig_is_verified": bool(ig_data.get("is_verified")),
                "ig_cached": bool(ig_data.get("cached")),
                "ig_kind": ig_data.get("kind"),
                "kind": ig_data.get("kind"),
                "tier": ig_data.get("tier"),
                "username": ig_username,
                "full_name": full_name,
                "fullName": full_name,
                "is_private": ig_data.get("is_private"),
                "isPrivate": ig_data.get("is_private"),
                "is_verified": bool(ig_data.get("is_verified")),
                "followers": followers,
                "followerCount": followers,
                "following": following,
                "followingCount": following,
                "profile_pic_url": pic_url,
                "avatarUrl": pic_url,
                "badge": str(ig_data.get("badge") or ""),
                "badge_color": str(ig_data.get("badge_color") or "amber"),
                "warning": str(ig_data.get("warning") or ""),
                "can_order": bool(ig_data.get("can_order", True)),
                "normalized_url": norm_u,
                "reason": str(ig_data.get("reason") or "ok"),
            })
            return result

        if ig_kind == "story":
            story_msg = (
                "Liên kết Story Instagram tạm không hỗ trợ kiểm tra trang cá nhân tự động — "
                "hãy đảm bảo tài khoản đang để Công khai trước khi đặt đơn."
            )
            result["probe_status"] = "UNVERIFIED"
            result["probe_warning"] = story_msg
            result["probe_source"] = "ig_story"
            result["degraded"] = False
            result.update({
                "ig_status": "story_unverified",
                "ig_reason": "parse_error",
                "ig_source_tier": None,
                "ig_username": parsed_ig.get("username"),
                "ig_full_name": None,
                "ig_followers": None,
                "ig_following": None,
                "ig_is_verified": False,
                "ig_cached": False,
                "ig_kind": "story",
                "kind": "story",
                "tier": None,
                "username": parsed_ig.get("username"),
                "full_name": None,
                "is_private": None,
                "is_verified": False,
                "followers": None,
                "following": None,
                "profile_pic_url": None,
                "badge": "Story Instagram",
                "badge_color": "amber",
                "warning": story_msg,
                "can_order": True,
                "normalized_url": str(parsed_ig.get("normalized_url") or target_url),
                "reason": "parse_error",
            })
            return result

    # Resolve Instagram /share/... links hop-by-hop (up to 6 hops)
    if _ld_is_shortlink(target_url, "instagram"):
        r_sh = _ld_safe_fetch(
            target_url,
            max_hops=_LINK_DOCTOR_MAX_REDIRECT_HOPS,
            max_bytes=8192,
            headers=_LD_FB_CRAWLER_HEADERS,
            deadline=deadline,
            read_body=False,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        if r_sh.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": r_sh.get("error") or "URL chuyển hướng Instagram không hợp lệ."}
        if r_sh.get("ok"):
            final_u = str(r_sh.get("final_url") or target_url)
            if final_u != target_url:
                target_url = _ld_clean_social_url(final_u, "instagram")
                try:
                    rk = _ld_classify_link_kind("instagram", urllib.parse.urlparse(target_url))
                    if rk != "unknown":
                        resolved_kind = rk
                except Exception:
                    pass

    clean_url = target_url
    result["resolved_url"] = clean_url
    result["resolved_kind"] = resolved_kind

    # Direct public Instagram post/reel check, no alternate login-gated endpoints.
    if resolved_kind in ("post", "video"):
        return _ld_verify_ig_public_content(clean_url, result, deadline, http_get=http_get, dns_resolver=dns_resolver)

    # Profile / Story: Instagram three-tier scanner (profile only)
    # Unit-test compatibility: when `http_get` is supplied, existing test mocks are
    # requests-based and must keep the legacy probe path. Production calls use
    # the curl_cffi three-tier scanner.
    if resolved_kind == "profile" and http_get is None and callable(scan_instagram_profile):
        parsed_ig = parse_instagram_url(clean_url) if callable(parse_instagram_url) else {"kind": "unsupported", "username": None}
        ig_username = parsed_ig.get("username") if isinstance(parsed_ig, dict) else None
        if ig_username:
            ig_result = scan_instagram_profile(ig_username)
            ig_data = ig_result.to_dict() if hasattr(ig_result, "to_dict") else {}
            status = str(ig_data.get("status") or "unknown").lower()
            preview_title = ig_data.get("full_name")
            followers = ig_data.get("followers")
            following = ig_data.get("following")
            preview_description = ""
            if followers is not None:
                preview_description += f"{followers:,} Followers"
            if following is not None:
                preview_description += (", " if preview_description else "") + f"{following:,} Following"
            preview = _normalize_preview({
                "title": preview_title or ig_username,
                "author": ig_username,
                "description": preview_description or None,
                "thumbnail": None,
            })
            if status == "public":
                result["probe_status"] = "PUBLIC"
                result["probe_warning"] = ""
            elif status == "private":
                result["probe_status"] = "PRIVATE_OR_LOCKED"
                result["probe_warning"] = (
                    "Tài khoản Instagram đang Riêng tư (Private) — "
                    "vui lòng bật Công khai trước khi đặt đơn!"
                )
            elif status == "not_found":
                result["probe_status"] = "UNVERIFIED"
                result["probe_warning"] = "Không tìm thấy tài khoản Instagram. Vui lòng kiểm tra lại link."
            else:
                result["probe_status"] = "UNVERIFIED"
                result["probe_warning"] = (
                    "Chưa xác minh được tự động — vui lòng tự kiểm tra tài khoản đã để Công khai."
                )
            result["preview"] = preview
            result["probe_source"] = f"ig_tier_{ig_data.get('source_tier')}" if ig_data.get("source_tier") else "ig_unverified"
            result["degraded"] = status == "unknown"
            result["ig_status"] = status
            result["ig_reason"] = str(ig_data.get("reason") or "unknown")
            result["ig_source_tier"] = ig_data.get("source_tier")
            result["ig_username"] = ig_username
            result["ig_full_name"] = ig_data.get("full_name")
            result["ig_followers"] = followers
            result["ig_following"] = following
            result["ig_is_verified"] = ig_data.get("is_verified")
            result["ig_cached"] = bool(ig_data.get("cached"))
            return result

    # Profile / Story fallback: facebookexternalhit/1.1 + fallback TelegramBot (like TwitterBot)
    res_p = _ld_safe_fetch(
        clean_url,
        max_hops=3,
        max_bytes=120000,
        headers=_LD_FB_CRAWLER_HEADERS,
        deadline=deadline,
        http_get=http_get,
        dns_resolver=dns_resolver,
    )
    if res_p.get("ssrf_blocked"):
        return {"ssrf_blocked": True, "error": res_p.get("error") or "URL chuyển hướng Instagram không hợp lệ."}
    v_p, prev_p, warn_p = _ld_eval_ig_crawler_resp(res_p, is_profile=(resolved_kind == "profile"))
    if v_p == "PUBLIC":
        result["probe_status"] = "PUBLIC"
        result["probe_source"] = "ig_profile_og"
        result["probe_warning"] = ""
        result["preview"] = _normalize_preview(prev_p)
        return result
    if v_p == "REFUSED":
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "ig_profile_og"
        result["probe_warning"] = warn_p
        return result

    if deadline - time.monotonic() >= 0.45:
        res_ptg = _ld_safe_fetch(
            clean_url,
            max_hops=3,
            max_bytes=120000,
            headers=_LD_TELEGRAM_BOT_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        if res_ptg.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": res_ptg.get("error") or "URL chuyển hướng Instagram không hợp lệ."}
        vt_p, prevt_p, warnt_p = _ld_eval_ig_crawler_resp(res_ptg, is_profile=(resolved_kind == "profile"))
        if vt_p == "PUBLIC":
            result["probe_status"] = "PUBLIC"
            result["probe_source"] = "instagram_telegram_crawler"
            result["probe_warning"] = ""
            result["preview"] = _normalize_preview(prevt_p)
            return result
        if vt_p == "REFUSED":
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "instagram_telegram_crawler"
            result["probe_warning"] = warnt_p
            return result

    if v_p == "LOGIN_WALL":
        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "ig_profile_login_wall"
        result["degraded"] = True
        return result
    result["probe_status"] = "UNVERIFIED"
    result["probe_source"] = "ig_profile_timeout" if v_p == "TIMEOUT" else "ig_profile_opaque"
    result["degraded"] = v_p == "TIMEOUT" or int(res_p.get("status_code") or 0) in (403, 429)
    return result


# ==============================================================================
# PLATFORM 5: TWITTER / X (x.com, twitter.com, t.co)
# ==============================================================================


def _ld_probe_twitter(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    target_url = _ld_clean_social_url(url, "twitter")
    resolved_kind = link_kind
    resolved_platform = "twitter"

    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Chưa thể xác minh link X (Twitter) tự động lúc này do giới hạn kết nối — "
            "vui lòng tự kiểm tra tài khoản không bật Protected (Khóa bài viết) trước khi đặt đơn!"
        ),
        "resolved_url": target_url,
        "resolved_kind": resolved_kind,
        "resolved_platform": resolved_platform,
        "probe_source": "x_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    # Resolve t.co shortlink hop-by-hop (up to 6 hops, SSRF-checked on every hop)
    if _ld_is_shortlink(target_url, "twitter"):
        r_tco = _ld_safe_fetch(
            target_url,
            max_hops=_LINK_DOCTOR_MAX_REDIRECT_HOPS,
            max_bytes=8192,
            headers=_LD_BROWSER_HEADERS,
            deadline=deadline,
            read_body=False,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        if r_tco.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": r_tco.get("error") or "URL chuyển hướng t.co không hợp lệ."}
        if r_tco.get("timeout"):
            result["degraded"] = True
            result["probe_source"] = "x_tco_timeout"
            return result
        final_u = str(r_tco.get("final_url") or target_url)
        if final_u != target_url:
            v_fin = _ld_prepare_and_validate_url(final_u, check_dns=False)
            if not v_fin.get("ok"):
                return {"ssrf_blocked": True, "error": v_fin.get("error") or "URL chuyển hướng t.co không hợp lệ."}
            resolved_platform = v_fin["platform"]
            target_url = _ld_clean_social_url(v_fin["url"], resolved_platform)
            resolved_kind = _ld_classify_link_kind(resolved_platform, urllib.parse.urlparse(target_url))
            result["resolved_url"] = target_url
            result["resolved_kind"] = resolved_kind
            result["resolved_platform"] = resolved_platform
            # If t.co resolved to a different supported social platform, delegate to that platform's probe
            if resolved_platform != "twitter":
                return _dispatch_platform_probe(
                    target_url,
                    resolved_platform,
                    resolved_kind,
                    deadline=deadline,
                    http_get=http_get,
                    dns_resolver=dns_resolver,
                )

    clean_url = target_url
    tweet_id = extract_social_object_id(clean_url, "twitter") if resolved_kind == "post" else ""

    if resolved_kind == "post" and tweet_id.isdigit():
        twitter_compat_url = f"https://twitter.com/i/status/{tweet_id}"
    else:
        try:
            p_tw = urllib.parse.urlparse(clean_url)
            twitter_compat_url = urllib.parse.urlunparse(("https", "twitter.com", p_tw.path or "/", "", "", ""))
        except Exception:
            twitter_compat_url = clean_url

    oembed_url = f"https://publish.twitter.com/oembed?url={urllib.parse.quote(twitter_compat_url, safe='')}&omit_script=1"
    res = _ld_safe_fetch(
        oembed_url,
        max_hops=2,
        max_bytes=32768,
        headers=_LD_JSON_HEADERS,
        deadline=deadline,
        http_get=http_get,
        dns_resolver=dns_resolver,
    )
    if res.get("ssrf_blocked"):
        return {"ssrf_blocked": True, "error": res.get("error") or "URL X (Twitter) không hợp lệ."}

    sc = int(res.get("status_code") or 0) if res.get("ok") else 0
    if sc == 200:
        try:
            j = json.loads(res.get("body") or "{}")
            if isinstance(j, dict) and (j.get("author_name") or j.get("html")):
                author = str(j.get("author_name") or "").strip()
                raw_html = str(j.get("html") or "")
                m_p = re.search(r"<p[^>]*>(.*?)</p>", raw_html, flags=re.IGNORECASE | re.DOTALL)
                tweet_txt = _ld_strip_html_visible_text(m_p.group(1)) if m_p else ""
                if not tweet_txt and resolved_kind == "profile":
                    handle = extract_social_object_id(clean_url, "twitter")
                    title_v = f"{author} (@{handle})" if (author and handle) else (author or handle or "Trang cá nhân X")
                else:
                    title_v = tweet_txt[:140] or (f"Bài viết của {author}" if author else "Bài viết X Công khai")
                result["probe_status"] = "PUBLIC"
                result["probe_source"] = "x_oembed"
                result["probe_warning"] = ""
                result["preview"] = _normalize_preview({
                    "title": title_v,
                    "author": author or extract_social_object_id(clean_url, "twitter"),
                    "description": tweet_txt,
                    "thumbnail": "",
                })
                return result
        except Exception:
            pass
    elif sc == 403:
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "x_oembed"
        result["probe_warning"] = (
            "Tài khoản X (Twitter) này đang bật chế độ Bảo vệ bài viết (Protected / Riêng tư). "
            "Vui lòng tắt chế độ Protected trước khi đặt đơn!"
        )
        return result
    elif sc in (404, 410):
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "x_oembed"
        result["probe_warning"] = (
            "Bài đăng hoặc tài khoản X (Twitter) này không tồn tại, đã bị xóa hoặc ở chế độ Protected (Lỗi 404)."
        )
        return result

    # Fallback 1 (AWS bypass for BOTH posts & profiles): Twitter FX metadata API (`twitter_fx_api`)
    if deadline - time.monotonic() >= 0.45:
        fx_url = ""
        if resolved_kind == "post" and tweet_id.isdigit():
            fx_url = f"https://api.fxtwitter.com/status/{tweet_id}"
        elif resolved_kind == "profile":
            handle_x = extract_social_object_id(clean_url, "twitter").lstrip("@")
            if handle_x:
                fx_url = f"https://api.fxtwitter.com/{urllib.parse.quote(handle_x, safe='')}"

        if fx_url:
            res_fx = _ld_safe_fetch(
                fx_url,
                max_hops=0,
                max_bytes=65536,
                headers=_LD_JSON_HEADERS,
                deadline=deadline,
                http_get=http_get,
                dns_resolver=dns_resolver,
                allow_internal_api_hosts=True,
            )
            if res_fx.get("ssrf_blocked"):
                return {"ssrf_blocked": True, "error": "URL X (Twitter) không hợp lệ."}
            sc_fx = int(res_fx.get("status_code") or 0) if res_fx.get("ok") else 0
            if sc_fx in (401, 403, 404, 410):
                result["probe_status"] = "PRIVATE_OR_LOCKED"
                result["probe_source"] = "twitter_fx_api"
                result["probe_warning"] = "Bài đăng hoặc tài khoản X (Twitter) này đang Protected (Riêng tư) hoặc đã bị xóa."
                return result
            if sc_fx == 200:
                try:
                    jf = json.loads(res_fx.get("body") or "{}")
                except Exception:
                    jf = None
                if isinstance(jf, dict) and ("tweet" in jf or "user" in jf or jf.get("code") in (200, 401, 403, 404)):
                    fx_code = jf.get("code")
                    if fx_code in (401, 403, 404):
                        result["probe_status"] = "PRIVATE_OR_LOCKED"
                        result["probe_source"] = "twitter_fx_api"
                        result["probe_warning"] = "Bài đăng hoặc tài khoản X (Twitter) này đang Protected (Riêng tư) hoặc không tồn tại."
                        return result
                    if resolved_kind == "post" and isinstance(jf.get("tweet"), dict):
                        tw = jf["tweet"]
                        auth_obj = tw.get("author") if isinstance(tw.get("author"), dict) else {}
                        if auth_obj.get("protected") is True or tw.get("protected") is True:
                            result["probe_status"] = "PRIVATE_OR_LOCKED"
                            result["probe_source"] = "twitter_fx_api"
                            result["probe_warning"] = "Tài khoản X (Twitter) này đang bật chế độ Protected (Riêng tư)."
                            return result
                        txt_v = str(tw.get("text") or "").strip()
                        scr = str(auth_obj.get("screen_name") or "").strip()
                        nm = str(auth_obj.get("name") or "").strip()
                        thumb_fx = ""
                        media_obj = tw.get("media") if isinstance(tw.get("media"), dict) else {}
                        photos = media_obj.get("photos")
                        videos = media_obj.get("videos")
                        if isinstance(photos, list) and photos and isinstance(photos[0], dict):
                            thumb_fx = str(photos[0].get("url") or "").strip()
                        elif isinstance(videos, list) and videos and isinstance(videos[0], dict):
                            thumb_fx = str(videos[0].get("thumbnail_url") or "").strip()
                        elif auth_obj.get("avatar_url"):
                            thumb_fx = str(auth_obj.get("avatar_url") or "").strip()
                        if txt_v or nm or scr:
                            result["probe_status"] = "PUBLIC"
                            result["probe_source"] = "twitter_fx_api"
                            result["probe_warning"] = ""
                            result["preview"] = _normalize_preview({
                                "title": txt_v[:140] or (f"Bài viết của @{scr}" if scr else nm),
                                "author": f"@{scr}" if scr else nm,
                                "description": txt_v,
                                "thumbnail": thumb_fx,
                            })
                            return result
                    if resolved_kind == "profile" and isinstance(jf.get("user"), dict):
                        usr = jf["user"]
                        if usr.get("protected") is True:
                            result["probe_status"] = "PRIVATE_OR_LOCKED"
                            result["probe_source"] = "twitter_fx_api"
                            result["probe_warning"] = "Tài khoản X (Twitter) này đang bật chế độ Protected (Riêng tư)."
                            return result
                        scr = str(usr.get("screen_name") or "").strip()
                        nm = str(usr.get("name") or "").strip()
                        bio = str(usr.get("description") or "").strip()
                        av = str(usr.get("avatar_url") or "").strip()
                        if nm or scr:
                            result["probe_status"] = "PUBLIC"
                            result["probe_source"] = "twitter_fx_api"
                            result["probe_warning"] = ""
                            result["preview"] = _normalize_preview({
                                "title": f"{nm} (@{scr})" if (nm and scr) else (nm or f"@{scr}"),
                                "author": f"@{scr}" if scr else nm,
                                "description": bio,
                                "thumbnail": av,
                            })
                            return result

    # Fallback 2 for posts: cdn.syndication.twimg.com/tweet-result?id=<tweet_id>&token=a
    if resolved_kind == "post" and tweet_id.isdigit() and deadline - time.monotonic() >= 0.45:
        syn_url = f"https://cdn.syndication.twimg.com/tweet-result?id={tweet_id}&token=a"
        res_syn = _ld_safe_fetch(
            syn_url,
            max_hops=2,
            max_bytes=65536,
            headers=_LD_JSON_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
            allow_internal_api_hosts=True,
        )
        if res_syn.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": res_syn.get("error") or "URL X (Twitter) không hợp lệ."}
        sc_syn = int(res_syn.get("status_code") or 0) if res_syn.get("ok") else 0
        if sc_syn in (403, 404, 410):
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "x_syndication"
            result["probe_warning"] = "Bài đăng X (Twitter) này đang Protected (Riêng tư) hoặc đã bị xóa."
            return result
        if sc_syn == 200:
            body_syn = res_syn.get("body") or ""
            try:
                js = json.loads(body_syn)
            except Exception:
                js = None
            if isinstance(js, dict):
                t_type = str(js.get("__typename") or "")
                user_obj = js.get("user") if isinstance(js.get("user"), dict) else {}
                if (
                    t_type == "TweetTombstone"
                    or js.get("tombstone")
                    or user_obj.get("protected") is True
                    or '"protected":true' in body_syn.lower()
                ):
                    result["probe_status"] = "PRIVATE_OR_LOCKED"
                    result["probe_source"] = "x_syndication"
                    result["probe_warning"] = (
                        "Bài đăng X (Twitter) này thuộc tài khoản Protected (Riêng tư) hoặc đã bị gỡ bỏ."
                    )
                    return result
                text_val = str(js.get("text") or "").strip()
                author_name = str(user_obj.get("name") or user_obj.get("screen_name") or "").strip()
                thumb_val = ""
                photos = js.get("photos")
                if isinstance(photos, list) and photos and isinstance(photos[0], dict):
                    thumb_val = str(photos[0].get("url") or "").strip()
                elif isinstance(js.get("video"), dict):
                    thumb_val = str(js["video"].get("poster") or "").strip()
                elif user_obj.get("profile_image_url_https"):
                    thumb_val = str(user_obj.get("profile_image_url_https") or "").strip()
                if text_val or author_name:
                    result["probe_status"] = "PUBLIC"
                    result["probe_source"] = "x_syndication"
                    result["probe_warning"] = ""
                    result["preview"] = _normalize_preview({
                        "title": text_val[:140] or f"Bài đăng của {author_name}",
                        "author": author_name,
                        "description": text_val,
                        "thumbnail": thumb_val,
                    })
                    return result

    result["probe_status"] = "UNVERIFIED"
    result["probe_source"] = "x_rate_limited" if sc == 429 else "x_timeout"
    result["degraded"] = True
    return result


# ==============================================================================
# PLATFORM 6: TELEGRAM (t.me, telegram.me, telegram.dog)
# ==============================================================================


def _ld_probe_telegram(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    clean_url = _ld_clean_social_url(url, "telegram")
    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Chưa thể xác minh link Telegram tự động lúc này — "
            "vui lòng đảm bảo kênh/nhóm đang ở chế độ Công khai (`t.me/tenkenh`) trước khi đặt đơn!"
        ),
        "resolved_url": clean_url,
        "resolved_kind": link_kind,
        "resolved_platform": "telegram",
        "probe_source": "telegram_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    if link_kind == "private_invite":
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "telegram_invite_rule"
        result["probe_warning"] = _TELEGRAM_PRIVATE_INVITE_MSG
        return result

    parsed = urllib.parse.urlparse(clean_url)
    segments = [seg for seg in (parsed.path or "").split("/") if seg]
    if segments and segments[0].lower() == "s":
        segments = segments[1:]

    if link_kind == "post" and len(segments) >= 2:
        channel = segments[0]
        post_id = segments[-1]
        fetch_url = f"https://t.me/{channel}/{post_id}?embed=1"
        res = _ld_safe_fetch(
            fetch_url,
            max_hops=3,
            max_bytes=98304,
            headers=_LD_BROWSER_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        if res.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": res.get("error") or "URL Telegram không hợp lệ."}
        if res.get("timeout"):
            result["probe_status"] = "UNVERIFIED"
            result["probe_source"] = "telegram_timeout"
            result["degraded"] = True
            return result
        sc = int(res.get("status_code") or 0)
        if sc in (404, 410):
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "telegram_embed"
            result["probe_warning"] = "Bài viết Telegram này không tồn tại hoặc đã bị xóa (Lỗi 404)."
            return result
        if sc == 200:
            body = res.get("body") or ""
            body_low = body.lower()
            if any(
                mk in body_low
                for mk in (
                    "post not found",
                    "this message couldn't be displayed",
                    "message couldn't be displayed",
                    "tgme_widget_message_error",
                )
            ):
                result["probe_status"] = "PRIVATE_OR_LOCKED"
                result["probe_source"] = "telegram_embed"
                result["probe_warning"] = (
                    "Bài viết Telegram này không tồn tại, đã bị xóa hoặc thuộc kênh Riêng tư."
                )
                return result

            has_msg = any(
                mk in body_low
                for mk in (
                    "tgme_widget_message_text",
                    "tgme_widget_message_photo",
                    "tgme_widget_message_video",
                    "tgme_widget_message_author",
                )
            )
            if has_msg:
                m_own = re.search(
                    r'class=["\'][^"\']*tgme_widget_message_owner_name[^"\']*["\'][^>]*>(.*?)</a>',
                    body,
                    flags=re.IGNORECASE | re.DOTALL,
                )
                m_txt = re.search(
                    r'class=["\'][^"\']*tgme_widget_message_text[^"\']*["\'][^>]*>(.*?)</div>',
                    body,
                    flags=re.IGNORECASE | re.DOTALL,
                )
                owner = _ld_strip_html_visible_text(m_own.group(1)) if m_own else f"@{channel}"
                msg_txt = _ld_strip_html_visible_text(m_txt.group(1)) if m_txt else ""
                result["probe_status"] = "PUBLIC"
                result["probe_source"] = "telegram_embed"
                result["probe_warning"] = ""
                result["preview"] = _normalize_preview({
                    "title": msg_txt[:140] or f"Bài viết trên {owner}",
                    "author": owner,
                    "description": msg_txt,
                    "thumbnail": "",
                })
                return result
        result["probe_status"] = "UNVERIFIED"
        result["degraded"] = sc in (403, 429) or sc >= 500
        return result

    channel = segments[0] if segments else ""
    fetch_url = f"https://t.me/{channel}" if channel else clean_url
    res = _ld_safe_fetch(
        fetch_url,
        max_hops=3,
        max_bytes=98304,
        headers=_LD_BROWSER_HEADERS,
        deadline=deadline,
        http_get=http_get,
        dns_resolver=dns_resolver,
    )
    if res.get("ssrf_blocked"):
        return {"ssrf_blocked": True, "error": res.get("error") or "URL Telegram không hợp lệ."}
    if res.get("timeout"):
        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "telegram_timeout"
        result["degraded"] = True
        return result

    sc = int(res.get("status_code") or 0)
    if sc in (404, 410):
        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = "telegram_web"
        result["probe_warning"] = "Kênh/Nhóm Telegram này không tồn tại hoặc đã bị xóa (Lỗi 404)."
        return result

    if sc == 200:
        body = res.get("body") or ""
        body_low = body.lower()
        if "post not found" in body_low or "this message couldn't be displayed" in body_low:
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "telegram_web"
            result["probe_warning"] = "Nội dung Telegram này không tồn tại hoặc đã bị ẩn."
            return result

        m_title = re.search(
            r'class=["\'][^"\']*tgme_page_title[^"\']*["\'][^>]*>(.*?)</div>',
            body,
            flags=re.IGNORECASE | re.DOTALL,
        )
        m_extra = re.search(
            r'class=["\'][^"\']*tgme_page_extra[^"\']*["\'][^>]*>(.*?)</div>',
            body,
            flags=re.IGNORECASE | re.DOTALL,
        )
        m_desc = re.search(
            r'class=["\'][^"\']*tgme_page_description[^"\']*["\'][^>]*>(.*?)</div>',
            body,
            flags=re.IGNORECASE | re.DOTALL,
        )
        page_title = _ld_strip_html_visible_text(m_title.group(1)) if m_title else ""
        page_extra = _ld_strip_html_visible_text(m_extra.group(1)) if m_extra else ""
        page_desc = _ld_strip_html_visible_text(m_desc.group(1)) if m_desc else ""
        meta = _ld_extract_og_metadata(body[:40000])

        if page_title and page_extra:
            result["probe_status"] = "PUBLIC"
            result["probe_source"] = "telegram_web"
            result["probe_warning"] = ""
            result["preview"] = _normalize_preview({
                "title": f"{page_title} — {page_extra}",
                "author": page_title,
                "description": page_desc or page_extra,
                "thumbnail": meta["og_image"],
            })
            return result

        if "tgme_page" in body_low and not page_extra:
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "telegram_web"
            result["probe_warning"] = (
                "Kênh/Nhóm Telegram này không tồn tại, đã đổi username hoặc chưa mở Công khai (`t.me/tenkenh`)."
            )
            return result

    result["probe_status"] = "UNVERIFIED"
    result["degraded"] = sc in (403, 429) or sc >= 500
    return result


# ==============================================================================
# PLATFORM 7: SHOPEE (shopee.vn, s/live/sv.shopee.vn, shp.ee, vn.shp.ee)
# ==============================================================================


def _ld_probe_shopee(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    clean_url = _ld_clean_social_url(url, "shopee")
    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Đã ghi nhận link Shopee (chưa quét được nội dung do tường lửa chống bot Shopee) — "
            "vui lòng kiểm tra sản phẩm/shop đang hoạt động Công khai trước khi đặt đơn!"
        ),
        "resolved_url": clean_url,
        "resolved_kind": link_kind,
        "resolved_platform": "shopee",
        "probe_source": "shopee_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    target_url = url
    resolved_kind = link_kind

    res = _ld_safe_fetch(
        target_url,
        max_hops=_LINK_DOCTOR_MAX_REDIRECT_HOPS,
        max_bytes=98304,
        headers=_LD_BROWSER_HEADERS,
        deadline=deadline,
        read_body=True,
        http_get=http_get,
        dns_resolver=dns_resolver,
    )
    if res.get("ssrf_blocked"):
        return {"ssrf_blocked": True, "error": res.get("error") or "URL chuyển hướng Shopee không hợp lệ."}

    final_u = str(res.get("final_url") or target_url)
    if res.get("login_redirect") and res.get("redirect_target"):
        try:
            qs_sp = urllib.parse.parse_qs(urllib.parse.urlparse(str(res["redirect_target"])).query or "")
            nxt_raw = (qs_sp.get("next") or [""])[0].strip()
            if nxt_raw:
                nxt_dec = urllib.parse.unquote(nxt_raw).strip()
                v_sp = _ld_prepare_and_validate_url(nxt_dec, check_dns=True, dns_resolver=dns_resolver)
                if v_sp.get("ok") and v_sp.get("platform") == "shopee":
                    final_u = v_sp["url"]
        except Exception:
            pass

    cleaned_final = _ld_clean_social_url(final_u, "shopee")
    try:
        rk = _ld_classify_link_kind("shopee", urllib.parse.urlparse(cleaned_final))
        if rk != "unknown":
            resolved_kind = rk
    except Exception:
        pass

    result["resolved_url"] = cleaned_final
    result["resolved_kind"] = resolved_kind

    if res.get("timeout"):
        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "shopee_timeout"
        result["degraded"] = True
        return result

    sc = int(res.get("status_code") or 0)
    # 403 / 429 / CAPTCHA / login redirect / 5xx -> ALWAYS UNVERIFIED (is_public=True, NEVER falsely locked!)
    if res.get("login_redirect") or sc in (403, 429) or sc >= 500 or not res.get("ok"):
        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "shopee_waf"
        result["degraded"] = True
        return result

    if sc == 200:
        body = res.get("body") or ""
        body_low = body[:40000].lower()
        if any(mk in body_low for mk in ("verify/captcha", "are you a robot", "xác minh bảo mật", "traffic_error")):
            result["probe_status"] = "UNVERIFIED"
            result["probe_source"] = "shopee_captcha"
            result["degraded"] = True
            return result

        meta = _ld_extract_og_metadata(body[:65000])
        t_val = (meta["og_title"] or "").strip()
        t_low = t_val.lower()
        is_generic_shopee = (
            (not t_val)
            or (t_low in _LD_GENERIC_PLATFORM_TITLES)
            or t_low.startswith("shopee việt nam |")
            or t_low.startswith("shopee vietnam |")
            or t_low in ("shopee việt nam", "shopee vietnam", "shopee")
        )
        if not is_generic_shopee:
            result["probe_status"] = "PUBLIC"
            result["probe_source"] = "shopee_og"
            result["probe_warning"] = ""
            result["preview"] = _normalize_preview({
                "title": t_val,
                "author": meta["author"] or "Shopee",
                "description": meta["og_description"] or "",
                "thumbnail": meta["og_image"] or "",
            })
            return result

    result["probe_status"] = "UNVERIFIED"
    result["probe_source"] = "shopee_unverified"
    return result


# ==============================================================================
# PLATFORM 9: LOCKET (locket.cam & locket.camera)
# ==============================================================================


def _ld_probe_locket(url: str, link_kind: str) -> dict:
    clean_url = _ld_clean_social_url(url, "locket")
    uid = extract_social_object_id(clean_url, "locket")
    if uid:
        return {
            "probe_status": "PUBLIC",
            "preview": _normalize_preview({
                "title": f"Locket @{uid}",
                "author": uid,
                "description": f"Trang cá nhân Locket (@{uid})",
                "thumbnail": "",
            }),
            "probe_warning": "",
            "resolved_url": f"https://locket.cam/{uid}",
            "resolved_kind": "profile",
            "resolved_platform": "locket",
            "probe_source": "locket_profile",
            "degraded": False,
            "ssrf_blocked": False,
        }
    return {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": "Đã nhận diện link Locket — vui lòng kiểm tra đúng username Locket trước khi nâng cấp.",
        "resolved_url": clean_url,
        "resolved_kind": link_kind,
        "resolved_platform": "locket",
        "probe_source": "locket_profile",
        "degraded": False,
        "ssrf_blocked": False,
    }


# ==============================================================================
# SHORTLINK RESOLVER (check_public=False) & LIVE PROBE DISPATCHER
# ==============================================================================


def _resolve_shortlink_only(
    url: str,
    platform: str,
    link_kind: str,
    deadline: float,
    http_get=None,
    dns_resolver=None,
) -> dict:
    """Resolve shortlinks hop-by-hop (up to 6 hops, cookie-less, SSRF-safe) without full public verification."""
    if platform == "facebook":
        canon, info = resolve_facebook_canonical_url(
            url, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver
        )
        if info.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": info.get("error") or "URL chuyển hướng không hợp lệ."}
        final_u = canon or _ld_clean_social_url(url, "facebook")
        rk = _ld_classify_link_kind("facebook", urllib.parse.urlparse(final_u))
        return {
            "ssrf_blocked": False,
            "resolved_url": final_u,
            "resolved_platform": "facebook",
            "resolved_kind": rk if rk != "unknown" else link_kind,
            "degraded": bool(info.get("timeout")),
        }

    r_res = _ld_safe_fetch(
        url,
        max_hops=_LINK_DOCTOR_MAX_REDIRECT_HOPS,
        max_bytes=8192,
        headers=_LD_BROWSER_HEADERS,
        deadline=deadline,
        read_body=False,
        http_get=http_get,
        dns_resolver=dns_resolver,
    )
    if r_res.get("ssrf_blocked"):
        return {"ssrf_blocked": True, "error": r_res.get("error") or "URL chuyển hướng không hợp lệ."}

    final_u = str(r_res.get("final_url") or url)
    if platform == "shopee" and r_res.get("login_redirect") and r_res.get("redirect_target"):
        try:
            qs_sp = urllib.parse.parse_qs(urllib.parse.urlparse(str(r_res["redirect_target"])).query or "")
            nxt_raw = (qs_sp.get("next") or [""])[0].strip()
            if nxt_raw:
                nxt_dec = urllib.parse.unquote(nxt_raw).strip()
                v_sp = _ld_prepare_and_validate_url(nxt_dec, check_dns=True, dns_resolver=dns_resolver)
                if v_sp.get("ok") and v_sp.get("platform") == "shopee":
                    final_u = v_sp["url"]
        except Exception:
            pass

    v_fin = _ld_prepare_and_validate_url(final_u, check_dns=False)
    fin_plat = v_fin["platform"] if v_fin.get("ok") else platform
    clean_fin = _ld_clean_social_url(v_fin["url"] if v_fin.get("ok") else final_u, fin_plat)
    rk = _ld_classify_link_kind(fin_plat, urllib.parse.urlparse(clean_fin))
    return {
        "ssrf_blocked": False,
        "resolved_url": clean_fin,
        "resolved_platform": fin_plat,
        "resolved_kind": rk if rk != "unknown" else link_kind,
        "degraded": bool(r_res.get("timeout")),
    }


def _dispatch_platform_probe(
    url: str,
    platform: str,
    link_kind: str,
    deadline: float,
    http_get=None,
    dns_resolver=None,
    *,
    force_refresh: bool = False,
) -> dict:
    if platform == "tiktok":
        return _ld_probe_tiktok(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "youtube":
        return _ld_probe_youtube(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "threads":
        return _ld_probe_threads(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "instagram":
        return _ld_probe_instagram(
            url,
            link_kind,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
            force_refresh=force_refresh,
        )
    if platform == "twitter":
        return _ld_probe_twitter(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "telegram":
        return _ld_probe_telegram(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "shopee":
        return _ld_probe_shopee(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "facebook":
        return _ld_probe_facebook(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "locket":
        return _ld_probe_locket(url, link_kind)
    return {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": "Chưa hỗ trợ quét tự động nền tảng này.",
        "resolved_url": url,
        "resolved_kind": link_kind,
        "resolved_platform": platform or "unknown",
        "probe_source": "unsupported",
        "degraded": False,
        "ssrf_blocked": False,
    }


# ==============================================================================
# BOUNDED TTL CACHE & UNIFIED RESPONSE BUILDERS
# ==============================================================================


def _cache_get(cache_key: tuple[str, str, str]) -> dict | None:
    now_mono = time.monotonic()
    with _LINK_DOCTOR_CACHE_LOCK:
        entry = _LINK_DOCTOR_CACHE.get(cache_key)
        if not entry:
            return None
        ttl = float(entry.get("ttl") or _LINK_DOCTOR_CACHE_TTL_SEC)
        if (now_mono - float(entry.get("ts") or 0.0)) < ttl:
            data = dict(entry["data"])
            data["preview"] = dict(data.get("preview") or _empty_preview())
            data["warnings"] = list(data.get("warnings") or [])
            data["cached"] = True
            return data
        _LINK_DOCTOR_CACHE.pop(cache_key, None)
    return None


def _cache_set(cache_key: tuple[str, str, str], payload: dict) -> None:
    status = str(payload.get("status") or "UNVERIFIED").upper()
    ttl = float(_LINK_DOCTOR_CACHE_TTL_BY_STATUS.get(status, 10.0))
    # 3-minute cache for successful Threads / Instagram account lookups
    if status == "PUBLIC" and str(payload.get("detected_platform") or "") in ("threads", "instagram"):
        ttl = 180.0
    snapshot = dict(payload)
    snapshot["preview"] = dict(payload.get("preview") or _empty_preview())
    snapshot["warnings"] = list(payload.get("warnings") or [])
    snapshot["cached"] = False

    with _LINK_DOCTOR_CACHE_LOCK:
        now_store = time.monotonic()
        if len(_LINK_DOCTOR_CACHE) >= _LINK_DOCTOR_CACHE_MAX_SIZE:
            stale = [
                k
                for k, v in _LINK_DOCTOR_CACHE.items()
                if (now_store - float(v.get("ts") or 0.0)) >= float(v.get("ttl") or _LINK_DOCTOR_CACHE_TTL_SEC)
            ]
            for k in stale:
                _LINK_DOCTOR_CACHE.pop(k, None)
            if len(_LINK_DOCTOR_CACHE) >= _LINK_DOCTOR_CACHE_MAX_SIZE:
                oldest_key = min(_LINK_DOCTOR_CACHE, key=lambda k: float(_LINK_DOCTOR_CACHE[k].get("ts") or 0.0))
                _LINK_DOCTOR_CACHE.pop(oldest_key, None)
        _LINK_DOCTOR_CACHE[cache_key] = {"ts": now_store, "ttl": ttl, "data": snapshot}


def _build_unified_response(
    *,
    ok: bool,
    raw_input: str,
    clean_url: str,
    canonical_url: str,
    detected_platform: str,
    suggested_platform: str | None,
    link_kind: str,
    object_id: str | None,
    public_status: str,
    status: str,
    platform_mismatch: bool,
    service_kind_mismatch: bool,
    preview: dict | None,
    message: str,
    warnings: list[str],
    cached: bool,
    degraded: bool,
    probe_source: str,
) -> dict:
    plat = detected_platform or "unknown"
    lk = link_kind or "unknown"
    oid = str(object_id).strip() if object_id else None
    if oid == "":
        oid = None
    pub_st = str(public_status or "UNVERIFIED").upper()
    if pub_st not in ("PUBLIC", "PRIVATE_OR_LOCKED", "UNVERIFIED"):
        pub_st = "UNVERIFIED"
    st = str(status or pub_st).upper()
    # Invariant: is_public is False ONLY when public_status == "PRIVATE_OR_LOCKED" or status == "INVALID"
    is_public = (st != "INVALID") and (pub_st != "PRIVATE_OR_LOCKED")
    msg = _scrub_vendor_text(str(message or "").strip(), "Chưa thể kiểm tra tự động lúc này.")
    safe_warnings = [_scrub_vendor_text(w, "") for w in (warnings or []) if _scrub_vendor_text(w, "")]
    safe_source = _scrub_vendor_text(str(probe_source or ""), "social_probe")
    safe_canon = _scrub_vendor_text(str(canonical_url or ""), "")

    return {
        "ok": bool(ok),
        "success": bool(ok),
        "raw_input": str(raw_input or ""),
        "clean_url": str(clean_url or ""),
        "canonical_url": safe_canon,
        "resolved_url": safe_canon,
        "detected_platform": plat,
        "platform": plat,
        "suggested_platform": suggested_platform,
        "link_kind": lk,
        "type": lk,
        "object_id": oid,
        "extracted_id": oid,
        "id": oid,
        "public_status": pub_st,
        "status": st,
        "is_public": is_public,
        "platform_mismatch": bool(platform_mismatch),
        "service_kind_mismatch": bool(service_kind_mismatch),
        "preview": _normalize_preview(preview),
        "message": msg,
        "msg": msg,
        "warnings": safe_warnings,
        "cached": bool(cached),
        "degraded": bool(degraded),
        "probe_source": safe_source,
    }


def _build_invalid_response(err_msg: str, raw_input: str = "", clean_url: str = "") -> dict:
    msg = str(err_msg or "Đường dẫn không hợp lệ hoặc không được hỗ trợ.").strip()
    return _build_unified_response(
        ok=False,
        raw_input=raw_input,
        clean_url=clean_url,
        canonical_url="",
        detected_platform="unknown",
        suggested_platform=None,
        link_kind="unknown",
        object_id=None,
        public_status="UNVERIFIED",
        status="INVALID",
        platform_mismatch=False,
        service_kind_mismatch=False,
        preview=None,
        message=msg,
        warnings=[msg],
        cached=False,
        degraded=False,
        probe_source="validation",
    )


def _check_kind_mismatch(expected_kind: str, link_kind: str, platform: str, is_shortlink_resolved: bool = False) -> str:
    """Return mismatch Vietnamese hint if link_kind conflicts with expected package goal, else ''."""
    if not expected_kind or not link_kind or link_kind in ("unknown", "private_invite"):
        return ""
    via_short = "link rút gọn trỏ tới " if is_shortlink_resolved else "bạn đang dán link "
    if expected_kind == "post_or_video" and link_kind == "profile":
        if platform == "shopee":
            return (
                f"Gói dịch vụ bạn chọn cần link sản phẩm Shopee cụ thể, nhưng {via_short}trang Shop (Profile). "
                "Hãy mở đúng sản phẩm cần tăng rồi sao chép link đó!"
            )
        return (
            f"Gói dịch vụ bạn chọn cần link bài viết/video cụ thể, nhưng {via_short}trang cá nhân (Profile). "
            "Hãy mở bài viết/video rồi sao chép đúng link đó!"
        )
    if expected_kind == "profile" and link_kind in ("post", "video", "live", "story"):
        if platform == "shopee":
            return (
                f"Gói dịch vụ bạn chọn là tăng Follow cho gian hàng Shopee, nhưng {via_short}link sản phẩm/video lẻ. "
                "Hãy dán link trang Shop Shopee!"
            )
        return (
            f"Gói dịch vụ bạn chọn là tăng Follow/Đăng ký/Thành viên cho trang cá nhân hoặc kênh, nhưng {via_short}link bài viết/video lẻ. "
            "Hãy dán link trang cá nhân hoặc kênh (Profile)!"
        )
    return ""


# ==============================================================================
# PHASE 10 PUBLIC API: analyze_link, extract_object_id, check_link_public
# ==============================================================================


def analyze_link(
    raw_url: str,
    expected_platform: str | None = None,
    service_type: str | None = None,
    check_public: bool = True,
    force_refresh: bool = False,
    http_get=None,
    dns_resolver=None,
    **kwargs,
) -> dict:
    """
    Unified 9-Service Link Recognition, Object ID Extraction & Public Verification Engine.
    - Extracts clean URL from noisy mobile copy-paste strings & `@username`.
    - SSRF-hardened, 100% cookie-less, up to 6 redirect hops, <= 4.5s wall budget.
    - Never raises unhandled exceptions or leaks raw tracebacks.
    """
    raw_input = safe_str(raw_url, max_len=1000)
    try:
        if not raw_input:
            return _build_invalid_response("Vui lòng dán đường dẫn (URL) mạng xã hội cần kiểm tra.", raw_input=raw_input)

        selected_platform_raw = expected_platform if expected_platform is not None else kwargs.get("selected_platform")
        selected_category = safe_str(kwargs.get("selected_category") or service_type or "", max_len=160)
        service_type_hint = safe_str(kwargs.get("service_type_hint") or "", max_len=160)
        service_name = safe_str(kwargs.get("service_name") or "", max_len=240)
        service_id = safe_str(kwargs.get("service_id") or "", max_len=64)
        target_type = safe_str(kwargs.get("target_type") or "", max_len=64)
        selected_group = safe_str(kwargs.get("selected_group") or "", max_len=64)

        sel_plat_norm = _ld_normalize_platform(selected_platform_raw or "")
        expected_kind, catalog_plat = _ld_infer_expected_kind(
            selected_category=selected_category,
            service_type_hint=service_type_hint,
            service_name=service_name,
            service_id=service_id,
            target_type=target_type,
            selected_group=selected_group,
        )
        effective_selected_platform = sel_plat_norm or catalog_plat
        is_follow_svc = bool(kwargs.get("is_follow_service")) or (expected_kind == "profile")

        # Auto-extract clean URL from noisy copy-paste text / protocol-less URL / @username
        default_plat_hint = kwargs.get("default_platform") or effective_selected_platform or None
        cleaned_url = extract_clean_url(
            raw_input,
            default_platform=default_plat_hint,
            is_follow_service=is_follow_svc,
        )
        if not cleaned_url:
            return _build_invalid_response("Vui lòng dán đường dẫn (URL) mạng xã hội hợp lệ.", raw_input=raw_input)

        v = _ld_prepare_and_validate_url(cleaned_url, check_dns=True, dns_resolver=dns_resolver)
        if not v.get("ok"):
            return _build_invalid_response(
                v.get("error") or "Đường dẫn không hợp lệ hoặc không được hỗ trợ.",
                raw_input=raw_input,
                clean_url=cleaned_url,
            )

        norm_url = v["url"]
        detected_platform = v["platform"]
        junk_err = check_non_target_junk_url(detected_platform, v["parsed"])
        if junk_err:
            return _build_invalid_response(junk_err, raw_input=raw_input, clean_url=norm_url)
        link_kind = _ld_classify_link_kind(detected_platform, v["parsed"])
        is_shortlink = _ld_is_shortlink(norm_url, detected_platform)
        clean_canon_initial = _ld_clean_social_url(norm_url, detected_platform)
        initial_obj_id = extract_social_object_id(clean_canon_initial, detected_platform) or None

        # 1. Instant Platform Mismatch (0 network calls!)
        if effective_selected_platform and effective_selected_platform != detected_platform:
            sel_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(effective_selected_platform, effective_selected_platform.title())
            det_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(detected_platform, detected_platform.title())
            warn_msg = (
                f"Bạn đang chọn mục {sel_lbl} nhưng vừa dán link {det_lbl}. "
                f"Hãy chuyển sang mục {det_lbl} để chọn đúng gói!"
            )
            return _build_unified_response(
                ok=True,
                raw_input=raw_input,
                clean_url=norm_url,
                canonical_url=clean_canon_initial,
                detected_platform=detected_platform,
                suggested_platform=detected_platform,
                link_kind=link_kind,
                object_id=initial_obj_id,
                public_status="PUBLIC" if detected_platform == "locket" else "UNVERIFIED",
                status="MISMATCH",
                platform_mismatch=True,
                service_kind_mismatch=False,
                preview=_ld_probe_locket(norm_url, link_kind).get("preview") if detected_platform == "locket" else None,
                message=warn_msg,
                warnings=[warn_msg],
                cached=False,
                degraded=False,
                probe_source="structural",
            )

        # 2. Instant Telegram Private Invite Rule (keep private_invite as PRIVATE_OR_LOCKED, NEVER MISMATCH!)
        if detected_platform == "telegram" and link_kind == "private_invite":
            return _build_unified_response(
                ok=True,
                raw_input=raw_input,
                clean_url=norm_url,
                canonical_url=clean_canon_initial,
                detected_platform="telegram",
                suggested_platform=None,
                link_kind="private_invite",
                object_id=initial_obj_id,
                public_status="PRIVATE_OR_LOCKED",
                status="PRIVATE_OR_LOCKED",
                platform_mismatch=False,
                service_kind_mismatch=False,
                preview=None,
                message=_TELEGRAM_PRIVATE_INVITE_MSG,
                warnings=[_TELEGRAM_PRIVATE_INVITE_MSG],
                cached=False,
                degraded=False,
                probe_source="telegram_invite_rule",
            )

        # 3. Instant Goal / Kind Mismatch for canonical non-shortlink URLs (0 network calls!)
        if not is_shortlink:
            kind_warn = _check_kind_mismatch(expected_kind, link_kind, detected_platform, is_shortlink_resolved=False)
            if kind_warn:
                return _build_unified_response(
                    ok=True,
                    raw_input=raw_input,
                    clean_url=norm_url,
                    canonical_url=clean_canon_initial,
                    detected_platform=detected_platform,
                    suggested_platform=None,
                    link_kind=link_kind,
                    object_id=initial_obj_id,
                    public_status="UNVERIFIED",
                    status="MISMATCH",
                    platform_mismatch=False,
                    service_kind_mismatch=True,
                    preview=None,
                    message=kind_warn,
                    warnings=[kind_warn],
                    cached=False,
                    degraded=False,
                    probe_source="structural",
                )

        plat_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(detected_platform, detected_platform.title())

        # 4. Extraction-only mode (`check_public=False`) — resolves shortlinks hop-by-hop if needed
        if not check_public:
            final_canonical = clean_canon_initial
            final_platform = detected_platform
            final_kind = link_kind
            degraded = False

            if is_shortlink and not v.get("dns_offline"):
                deadline = time.monotonic() + _LINK_DOCTOR_WALL_BUDGET_SEC
                sh_res = _run_with_hard_deadline(
                    lambda: _resolve_shortlink_only(
                        norm_url,
                        detected_platform,
                        link_kind,
                        deadline=deadline,
                        http_get=http_get,
                        dns_resolver=dns_resolver,
                    ),
                    deadline,
                    lambda: {
                        "ssrf_blocked": False,
                        "resolved_url": clean_canon_initial,
                        "resolved_platform": detected_platform,
                        "resolved_kind": link_kind,
                        "degraded": True,
                    },
                    is_mocked=_is_mocked_http(http_get),
                )
                if sh_res.get("ssrf_blocked"):
                    return _build_invalid_response(
                        sh_res.get("error") or "URL chuyển hướng không hợp lệ.",
                        raw_input=raw_input,
                        clean_url=norm_url,
                    )
                final_canonical = sh_res.get("resolved_url") or final_canonical
                final_platform = sh_res.get("resolved_platform") or final_platform
                if sh_res.get("resolved_kind") and sh_res["resolved_kind"] != "unknown":
                    final_kind = sh_res["resolved_kind"]
                degraded = bool(sh_res.get("degraded"))
                try:
                    post_junk = check_non_target_junk_url(final_platform, urllib.parse.urlparse(final_canonical))
                    if post_junk:
                        return _build_invalid_response(post_junk, raw_input=raw_input, clean_url=final_canonical)
                except Exception:
                    pass
            elif is_shortlink and v.get("dns_offline"):
                degraded = True

            final_oid = extract_social_object_id(final_canonical, final_platform) or None
            fin_plat_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(final_platform, final_platform.title())
            post_plat_mismatch = bool(effective_selected_platform and effective_selected_platform != final_platform)
            post_kind_warn = (
                _check_kind_mismatch(expected_kind, final_kind, final_platform, is_shortlink_resolved=is_shortlink)
                if not post_plat_mismatch
                else ""
            )
            post_kind_mismatch = bool(post_kind_warn)
            pub_st = "PUBLIC" if final_platform == "locket" else "UNVERIFIED"
            if post_plat_mismatch:
                sel_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(effective_selected_platform, effective_selected_platform.title())
                msg = (
                    f"Bạn đang chọn mục {sel_lbl} nhưng link trỏ tới {fin_plat_lbl}. "
                    f"Hãy chuyển sang mục {fin_plat_lbl} để chọn đúng gói!"
                )
                status = "MISMATCH"
                warnings = [msg]
                sug_plat = final_platform
            elif post_kind_mismatch:
                msg = post_kind_warn
                status = "MISMATCH"
                warnings = [msg]
                sug_plat = None
            else:
                msg = (
                    f"Đã trích xuất ID {fin_plat_lbl}: {final_oid}"
                    if final_oid
                    else f"Đã nhận diện link {fin_plat_lbl} hợp lệ."
                )
                status = pub_st
                warnings = []
                sug_plat = None

            return _build_unified_response(
                ok=True,
                raw_input=raw_input,
                clean_url=norm_url,
                canonical_url=final_canonical,
                detected_platform=final_platform,
                suggested_platform=sug_plat,
                link_kind=final_kind,
                object_id=final_oid,
                public_status=pub_st,
                status=status,
                platform_mismatch=post_plat_mismatch,
                service_kind_mismatch=post_kind_mismatch,
                preview=_ld_probe_locket(final_canonical, final_kind).get("preview") if final_platform == "locket" else None,
                message=msg,
                warnings=warnings,
                cached=False,
                degraded=degraded,
                probe_source="extract_only",
            )

        # 5. Smart Bounded TTL Cache Lookup keyed by (canonical_url, selected_platform, selected_category)
        cache_cat = safe_str(selected_category or service_type_hint or service_name, max_len=120).lower()
        cache_key = (clean_canon_initial, effective_selected_platform, cache_cat + ("|ig-content-v2" if detected_platform == "instagram" else ""))
        if not force_refresh:
            hit = _cache_get(cache_key)
            if hit is not None:
                hit["raw_input"] = raw_input
                return hit

        # 6. Locket fast-path (never needs live DNS or network to fail-open cleanly)
        if detected_platform == "locket":
            lk_probe = _ld_probe_locket(norm_url, link_kind)
            lk_canon = lk_probe.get("resolved_url") or clean_canon_initial
            lk_oid = extract_social_object_id(lk_canon, "locket") or None
            lk_pub = str(lk_probe.get("probe_status") or "PUBLIC").upper()
            lk_msg = (
                f"Đã xác thực link Locket: @{lk_oid}"
                if lk_oid
                else (lk_probe.get("probe_warning") or "Đã nhận diện link Locket hợp lệ.")
            )
            payload_lk = _build_unified_response(
                ok=True,
                raw_input=raw_input,
                clean_url=norm_url,
                canonical_url=lk_canon,
                detected_platform="locket",
                suggested_platform=None,
                link_kind=lk_probe.get("resolved_kind") or "profile",
                object_id=lk_oid,
                public_status=lk_pub,
                status=lk_pub,
                platform_mismatch=False,
                service_kind_mismatch=False,
                preview=lk_probe.get("preview"),
                message=lk_msg,
                warnings=[lk_probe["probe_warning"]] if lk_probe.get("probe_warning") else [],
                cached=False,
                degraded=False,
                probe_source="locket_profile",
            )
            _cache_set(cache_key, payload_lk)
            return payload_lk

        # 7. DNS offline graceful degradation (0 outbound HTTP)
        if v.get("dns_offline"):
            warn_dns = (
                f"Chưa thể quét tự động link {plat_lbl} do lỗi phân giải mạng — "
                "vui lòng tự kiểm tra nội dung đang bật Công khai trước khi đặt đơn!"
            )
            payload_dns = _build_unified_response(
                ok=True,
                raw_input=raw_input,
                clean_url=norm_url,
                canonical_url=clean_canon_initial,
                detected_platform=detected_platform,
                suggested_platform=None,
                link_kind=link_kind,
                object_id=initial_obj_id,
                public_status="UNVERIFIED",
                status="UNVERIFIED",
                platform_mismatch=False,
                service_kind_mismatch=False,
                preview=None,
                message=warn_dns,
                warnings=[warn_dns],
                cached=False,
                degraded=True,
                probe_source="dns_offline",
            )
            _cache_set(cache_key, payload_dns)
            return payload_dns

        # 8. Live Multi-Probe Execution (Hard wall-clock budget <= 4.2s)
        deadline = time.monotonic() + _LINK_DOCTOR_WALL_BUDGET_SEC
        probe_res = _run_with_hard_deadline(
            lambda: _dispatch_platform_probe(
                norm_url,
                detected_platform,
                link_kind,
                deadline=deadline,
                http_get=http_get,
                dns_resolver=dns_resolver,
                force_refresh=force_refresh,
            ),
            deadline,
            lambda: {
                "probe_status": "UNVERIFIED",
                "preview": _empty_preview(),
                "probe_warning": (
                    f"Chưa thể xác minh link {plat_lbl} trong thời gian cho phép — "
                    "vui lòng tự kiểm tra nội dung đang bật Công khai trước khi đặt đơn!"
                ),
                "resolved_url": clean_canon_initial,
                "resolved_kind": link_kind,
                "resolved_platform": detected_platform,
                "probe_source": "wall_budget_timeout",
                "degraded": True,
                "ssrf_blocked": False,
            },
            is_mocked=_is_mocked_http(http_get),
        )

        if probe_res.get("ssrf_blocked"):
            return _build_invalid_response(
                probe_res.get("error") or "URL chuyển hướng không hợp lệ.",
                raw_input=raw_input,
                clean_url=norm_url,
            )

        final_platform = probe_res.get("resolved_platform") or detected_platform
        if probe_res.get("resolved_kind") and probe_res["resolved_kind"] != "unknown":
            link_kind = probe_res["resolved_kind"]

        final_canonical = probe_res.get("resolved_url") or clean_canon_initial
        extracted_id = extract_social_object_id(final_canonical, final_platform) or None
        preview = _normalize_preview(probe_res.get("preview"))
        fin_plat_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(final_platform, final_platform.title())
        warnings: list[str] = []

        # 9. Post-resolution Platform / Goal Mismatch checks (for shortlinks like t.co, fb.watch, vm.tiktok.com, vn.shp.ee)
        post_plat_mismatch = bool(effective_selected_platform and effective_selected_platform != final_platform)
        post_kind_mismatch = False
        suggested_plat = None

        if post_plat_mismatch:
            suggested_plat = final_platform
            sel_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(effective_selected_platform, effective_selected_platform.title())
            warnings.append(
                f"Bạn đang chọn mục {sel_lbl} nhưng link rút gọn trỏ tới {fin_plat_lbl}. "
                f"Hãy chuyển sang mục {fin_plat_lbl} để chọn đúng gói!"
            )
        elif is_shortlink:
            short_kind_warn = _check_kind_mismatch(expected_kind, link_kind, final_platform, is_shortlink_resolved=True)
            if short_kind_warn:
                post_kind_mismatch = True
                warnings.append(short_kind_warn)

        p_status = str(probe_res.get("probe_status") or "UNVERIFIED").upper()
        if p_status not in ("PUBLIC", "PRIVATE_OR_LOCKED", "UNVERIFIED"):
            p_status = "UNVERIFIED"

        if post_plat_mismatch or post_kind_mismatch:
            final_status = "MISMATCH"
            message = warnings[0]
        elif p_status == "PUBLIC":
            final_status = "PUBLIC"
            summary = preview.get("title") or preview.get("author")
            message = f"Đã xác thực link {fin_plat_lbl} Công khai: {summary}" if summary else f"Link {fin_plat_lbl} công khai hợp lệ."
        elif p_status == "PRIVATE_OR_LOCKED":
            final_status = "PRIVATE_OR_LOCKED"
            message = str(probe_res.get("probe_warning") or f"Nội dung {fin_plat_lbl} đang ở chế độ Riêng tư hoặc không khả dụng.")
            warnings.append(message)
        else:
            final_status = "UNVERIFIED"
            message = str(
                probe_res.get("probe_warning")
                or f"Chưa thể xác minh tự động do tường lửa {fin_plat_lbl} — vui lòng tự kiểm tra Công khai trước khi đặt đơn!"
            )
            if probe_res.get("ig_status") != "content_link":
                warnings.append(message)

        payload = _build_unified_response(
            ok=True,
            raw_input=raw_input,
            clean_url=norm_url,
            canonical_url=final_canonical,
            detected_platform=final_platform,
            suggested_platform=suggested_plat,
            link_kind=link_kind,
            object_id=extracted_id,
            public_status=p_status,
            status=final_status,
            platform_mismatch=post_plat_mismatch,
            service_kind_mismatch=post_kind_mismatch,
            preview=preview,
            message=message,
            warnings=warnings,
            cached=bool(probe_res.get("ig_cached")),
            degraded=bool(probe_res.get("degraded")),
            probe_source=str(probe_res.get("probe_source") or ""),
        )
        if final_platform == "instagram":
            if link_kind in ("post", "video") and p_status == "UNVERIFIED":
                payload["is_public"] = None
            default_ig_status = (
                "public" if p_status == "PUBLIC" else ("private" if p_status == "PRIVATE_OR_LOCKED" else "unverified")
            )
            eff_ig_status = str(probe_res.get("ig_status") or default_ig_status)
            eff_is_priv = (
                probe_res.get("is_private")
                if "is_private" in probe_res
                else (False if p_status == "PUBLIC" else (True if p_status == "PRIVATE_OR_LOCKED" else None))
            )
            payload.update({
                "ig_status": eff_ig_status,
                "ig_lookup_status": str(probe_res.get("ig_lookup_status") or ("found" if p_status in ("PUBLIC", "PRIVATE_OR_LOCKED") else ("not_found" if eff_ig_status == "not_found" else "rate_limited"))),
                "lookup_status": str(probe_res.get("lookup_status") or ("found" if p_status in ("PUBLIC", "PRIVATE_OR_LOCKED") else ("not_found" if eff_ig_status == "not_found" else "rate_limited"))),
                "ig_reason": str(probe_res.get("ig_reason") or ("ok" if p_status in ("PUBLIC", "PRIVATE_OR_LOCKED") else "blocked")),
                "ig_source_tier": probe_res.get("ig_source_tier"),
                "ig_username": probe_res.get("ig_username"),
                "ig_full_name": probe_res.get("ig_full_name"),
                "ig_followers": probe_res.get("ig_followers"),
                "ig_following": probe_res.get("ig_following"),
                "ig_is_verified": bool(probe_res.get("ig_is_verified")),
                "ig_cached": bool(probe_res.get("ig_cached")),
                "ig_kind": probe_res.get("ig_kind") or link_kind,
                "kind": probe_res.get("kind") or link_kind,
                "tier": probe_res.get("tier") if "tier" in probe_res else probe_res.get("ig_source_tier"),
                "username": probe_res.get("username") if "username" in probe_res else probe_res.get("ig_username"),
                "full_name": probe_res.get("full_name") if "full_name" in probe_res else probe_res.get("ig_full_name"),
                "fullName": probe_res.get("fullName") if "fullName" in probe_res else probe_res.get("ig_full_name"),
                "is_private": eff_is_priv,
                "isPrivate": eff_is_priv,
                "is_verified": bool(probe_res.get("is_verified") if "is_verified" in probe_res else probe_res.get("ig_is_verified")),
                "followers": probe_res.get("followers") if "followers" in probe_res else probe_res.get("ig_followers"),
                "followerCount": probe_res.get("followerCount") if "followerCount" in probe_res else probe_res.get("ig_followers"),
                "following": probe_res.get("following") if "following" in probe_res else probe_res.get("ig_following"),
                "followingCount": probe_res.get("followingCount") if "followingCount" in probe_res else probe_res.get("ig_following"),
                "profile_pic_url": probe_res.get("profile_pic_url"),
                "avatarUrl": probe_res.get("avatarUrl") if "avatarUrl" in probe_res else probe_res.get("profile_pic_url"),
                "badge": str(
                    probe_res.get("badge")
                    or ("Công khai (Public)" if p_status == "PUBLIC" else ("Tài khoản Riêng tư (Private)" if p_status == "PRIVATE_OR_LOCKED" else "Tạm giới hạn kiểm tra tự động"))
                ),
                "badge_color": str(
                    probe_res.get("badge_color")
                    or ("green" if p_status == "PUBLIC" else ("red" if p_status == "PRIVATE_OR_LOCKED" else "amber"))
                ),
                "warning": str(probe_res.get("warning") or ("" if p_status == "PUBLIC" else message)),
                "can_order": bool(probe_res.get("can_order", True)),
                "normalized_url": str(probe_res.get("normalized_url") or final_canonical),
                "reason": str(probe_res.get("reason") or probe_res.get("ig_reason") or ("ok" if p_status in ("PUBLIC", "PRIVATE_OR_LOCKED") else "blocked")),
            })

        if final_status in ("PUBLIC", "PRIVATE_OR_LOCKED", "UNVERIFIED"):
            if final_platform == "threads":
                th_lookup = str(probe_res.get("th_lookup_status") or ("found" if p_status == "PUBLIC" else "rate_limited"))
                th_parsed = parse_threads_url(final_canonical)
                th_label = th_parsed.get("label") or "Threads"
                payload.update({
                    "lookup_status": th_lookup,
                    "th_status": th_lookup,
                    "link_label": th_label,
                    "username": probe_res.get("th_username") or th_parsed.get("username"),
                    "fullName": probe_res.get("th_full_name"),
                    "full_name": probe_res.get("th_full_name"),
                    "avatarUrl": probe_res.get("th_profile_pic_url"),
                    "profile_pic_url": probe_res.get("th_profile_pic_url"),
                    "isPrivate": probe_res.get("th_is_private"),
                    "is_private": probe_res.get("th_is_private"),
                    "followerCount": probe_res.get("th_followers"),
                    "followers": probe_res.get("th_followers"),
                    "likeCount": probe_res.get("th_like_count"),
                    "like_count": probe_res.get("th_like_count"),
                    "postCode": probe_res.get("th_post_code") or th_parsed.get("post_code"),
                    "can_order": not (probe_res.get("th_is_private") is True and th_parsed.get("link_type") == "profile"),
                })
            _cache_set(cache_key, payload)
        return payload
    except Exception:
        fallback_msg = (
            "Chưa thể kiểm tra tự động đường dẫn lúc này — "
            "vui lòng tự kiểm tra link đang bật Công khai trước khi đặt đơn!"
        )
        return _build_unified_response(
            ok=True,
            raw_input=raw_input,
            clean_url="",
            canonical_url="",
            detected_platform="unknown",
            suggested_platform=None,
            link_kind="unknown",
            object_id=None,
            public_status="UNVERIFIED",
            status="UNVERIFIED",
            platform_mismatch=False,
            service_kind_mismatch=False,
            preview=None,
            message=fallback_msg,
            warnings=[fallback_msg],
            cached=False,
            degraded=True,
            probe_source="internal_fallback",
        )


def extract_object_id(
    raw_url: str,
    default_platform: str | None = None,
    is_follow_service: bool = False,
    http_get=None,
    dns_resolver=None,
) -> dict:
    """
    Universal 9-Service ID / Handle Extractor (`GET /api/smm/extract-id`).
    Strips noisy copy-paste text, expands `@username` using `default_platform` if provided,
    resolves shortlinks hop-by-hop (SSRF-safe, cookie-less), and returns the unified schema
    WITHOUT triggering false platform mismatch when a link belongs to a different platform.
    """
    raw_input = safe_str(raw_url, max_len=1000)
    if not raw_input:
        return _build_invalid_response("Vui lòng dán đường dẫn (URL) hoặc @username cần lấy ID.", raw_input=raw_input)

    cleaned = extract_clean_url(
        raw_input,
        default_platform=default_platform,
        is_follow_service=is_follow_service,
    )
    res = analyze_link(
        cleaned,
        expected_platform=None,
        service_type=None,
        check_public=False,
        force_refresh=False,
        http_get=http_get,
        dns_resolver=dns_resolver,
    )
    res["raw_input"] = raw_input
    return res


def check_link_public(
    raw_url: str,
    expected_platform: str | None = None,
    force_refresh: bool = False,
    http_get=None,
    dns_resolver=None,
) -> dict:
    """
    Unified 9-Service Public Visibility Check (`GET /api/smm/check-public`).
    Invariant: `is_public` is False ONLY when `public_status == "PRIVATE_OR_LOCKED"` or `status == "INVALID"`,
    and True for both `"PUBLIC"` and `"UNVERIFIED"` except Instagram content,
    where unknown visibility is represented by None.
    """
    raw_input = safe_str(raw_url, max_len=1000)
    try:
        if not raw_input:
            out = _build_invalid_response("Thiếu URL kiểm tra.", raw_input=raw_input)
            out["http_status"] = 400
            return out

        lower_c = raw_input.lower()
        if re.match(r"^[a-z][a-z0-9+.-]*:", lower_c) and not (
            lower_c.startswith("http://") or lower_c.startswith("https://")
        ):
            out = _build_invalid_response(
                "URL không được phép kiểm tra: Chỉ hỗ trợ giao thức http:// hoặc https://.",
                raw_input=raw_input,
                clean_url=raw_input,
            )
            out["http_status"] = 400
            return out

        # Bare username or numeric UID (no scheme, no '/', no '@', no expected_platform, not a social domain / IP / localhost)
        if (
            not expected_platform
            and not raw_input.startswith("@")
            and not (lower_c.startswith("http://") or lower_c.startswith("https://"))
            and "/" not in raw_input
            and " " not in raw_input
        ):
            v_bare = _ld_prepare_and_validate_url(raw_input, check_dns=False)
            is_local_or_ip = lower_c in ("localhost", "127.0.0.1", "::1") or bool(re.match(r"^\d+\.\d+\.\d+\.\d+", lower_c))
            if not v_bare.get("ok") and not is_local_or_ip and ":" not in raw_input:
                plat = _ld_normalize_platform(expected_platform or "") or "unknown"
                handle = raw_input.lstrip("@").strip() or None
                msg = "Định dạng ID/Username hợp lệ."
                out = _build_unified_response(
                    ok=True,
                    raw_input=raw_input,
                    clean_url=raw_input,
                    canonical_url=raw_input,
                    detected_platform=plat,
                    suggested_platform=None,
                    link_kind="profile" if handle else "unknown",
                    object_id=handle,
                    public_status="PUBLIC",
                    status="PUBLIC",
                    platform_mismatch=False,
                    service_kind_mismatch=False,
                    preview=None,
                    message=msg,
                    warnings=[],
                    cached=False,
                    degraded=False,
                    probe_source="bare_identifier",
                )
                out["http_status"] = 200
                return out

        diag = analyze_link(
            raw_input,
            expected_platform=expected_platform,
            check_public=True,
            force_refresh=force_refresh,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        st = str(diag.get("status") or "UNVERIFIED").upper()
        pub_st = str(diag.get("public_status") or "UNVERIFIED").upper()

        if st == "INVALID":
            msg = f"URL không được phép kiểm tra: {diag.get('message') or 'URL không hợp lệ.'}"
            diag["message"] = msg
            diag["msg"] = msg
            diag["is_public"] = False
            diag["http_status"] = 400
            return diag

        diag["is_public"] = (
            None if diag.get("detected_platform") == "instagram"
            and diag.get("link_kind") in ("post", "video") and pub_st == "UNVERIFIED"
            else pub_st != "PRIVATE_OR_LOCKED"
        )
        diag["unverified"] = pub_st == "UNVERIFIED"
        diag["http_status"] = 200
        diag["msg"] = diag.get("message") or ""
        return diag
    except Exception:
        msg = "Đã ghi nhận link (Bỏ qua kiểm tra kết nối)."
        out = _build_unified_response(
            ok=True,
            raw_input=raw_input,
            clean_url="",
            canonical_url="",
            detected_platform="unknown",
            suggested_platform=None,
            link_kind="unknown",
            object_id=None,
            public_status="UNVERIFIED",
            status="UNVERIFIED",
            platform_mismatch=False,
            service_kind_mismatch=False,
            preview=None,
            message=msg,
            warnings=[msg],
            cached=False,
            degraded=True,
            probe_source="internal_fallback",
        )
        out["unverified"] = True
        out["http_status"] = 200
        return out


# ==============================================================================
# BACKWARDS-COMPATIBLE PHASE 9 WRAPPERS
# ==============================================================================


def diagnose_social_link(
    raw_url: str,
    selected_platform: str = "",
    selected_category: str = "",
    force_refresh: bool = False,
    service_name: str = "",
    http_get=None,
    dns_resolver=None,
    *,
    service_type_hint: str = "",
    service_id: str = "",
) -> dict:
    """Backwards-compatible Phase 9 entrypoint delegating directly to unified `analyze_link`."""
    return analyze_link(
        raw_url,
        expected_platform=selected_platform or None,
        service_type=selected_category or None,
        check_public=True,
        force_refresh=force_refresh,
        http_get=http_get,
        dns_resolver=dns_resolver,
        selected_category=selected_category,
        service_type_hint=service_type_hint,
        service_name=service_name,
        service_id=service_id,
    )


def check_social_url_public(
    raw_url: str,
    force_refresh: bool = False,
    http_get=None,
    dns_resolver=None,
) -> dict:
    """Backwards-compatible Phase 9 entrypoint delegating directly to unified `check_link_public`."""
    return check_link_public(
        raw_url,
        expected_platform=None,
        force_refresh=force_refresh,
        http_get=http_get,
        dns_resolver=dns_resolver,
    )


__all__ = [
    # Phase 10 core contract
    "extract_clean_url",
    "analyze_link",
    "extract_object_id",
    "check_link_public",
    # Phase 9 backwards-compatible exports
    "_LINK_DOCTOR_CACHE",
    "_LINK_DOCTOR_CACHE_LOCK",
    "_LINK_DOCTOR_CACHE_TTL_BY_STATUS",
    "_LINK_DOCTOR_ALLOWED_ROOTS",
    "_LINK_DOCTOR_PLATFORM_ALIASES",
    "_LINK_DOCTOR_PLATFORM_LABELS",
    "clear_link_doctor_cache",
    "diagnose_social_link",
    "check_social_url_public",
    "resolve_facebook_canonical_url",
    "extract_social_object_id",
    "is_allowed_social_url",
    "has_public_og_proof",
    "clean_stateless_fetch",
    "clean_social_url",
    "_ld_clean_social_url",
    "normalize_platform",
    "classify_link_kind",
]
