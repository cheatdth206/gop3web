"""
8-Platform Pre-Flight Link Doctor Core Engine (Phase 9).

SSRF-hardened, 100% cookie-less, <= 4.5s wall-clock budget social link diagnostics
supporting: YouTube, TikTok, Facebook, Threads (.net & .com), Instagram, X/Twitter,
Telegram, and Shopee.

3-Tier Transparent Verdict (Zero False Public, Zero False Locked):
- PUBLIC            : Concrete content proof from platform server (oEmbed 200, valid embed,
                      real non-generic OG title/description/media, verified Comet SSR age-gated).
- PRIVATE_OR_LOCKED : Explicit privacy/refusal/deletion/private-invite signal from platform.
- UNVERIFIED        : Cloud/AWS IP firewall, CAPTCHA, 429/403, opaque login wall, or timeout
                      without explicit privacy refusal.
- MISMATCH          : Platform mismatch or link_kind vs package goal mismatch.
- INVALID           : Malformed URL, disallowed domain/scheme/port, or SSRF IP block.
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
# ALLOWLISTS, PLATFORM METADATA & CACHE CONSTANTS
# ==============================================================================

_LINK_DOCTOR_ALLOWED_ROOTS: dict[str, str] = {
    # 1. YouTube
    "youtube.com": "youtube",
    "youtu.be": "youtube",
    # 2. TikTok
    "tiktok.com": "tiktok",
    # 3. Facebook
    "facebook.com": "facebook",
    "fb.watch": "facebook",
    "fb.com": "facebook",
    # 4. Threads (BOTH .net AND .com)
    "threads.net": "threads",
    "threads.com": "threads",
    # 5. Instagram
    "instagram.com": "instagram",
    "instagr.am": "instagram",
    # 6. Twitter / X
    "x.com": "twitter",
    "twitter.com": "twitter",
    # 7. Telegram
    "t.me": "telegram",
    "telegram.me": "telegram",
    "telegram.dog": "telegram",
    # 8. Shopee
    "shopee.vn": "shopee",
    "shp.ee": "shopee",
}

# Trusted internal API probe hosts (NEVER accepted as user-submitted social URLs;
# only allowed for server-initiated fallback probes with full DNS SSRF checks).
_INTERNAL_PROBE_API_HOSTS: set[str] = {
    "cdn.syndication.twimg.com",
}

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
}

_LINK_DOCTOR_PLATFORM_LABELS: dict[str, str] = {
    "youtube": "YouTube",
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "threads": "Threads",
    "instagram": "Instagram",
    "twitter": "X (Twitter)",
    "telegram": "Telegram",
    "shopee": "Shopee",
}

_LINK_DOCTOR_CACHE_VERSION = "v9"
_LINK_DOCTOR_CACHE: dict = {}
_LINK_DOCTOR_CACHE_LOCK = threading.Lock()
_LINK_DOCTOR_CACHE_TTL_BY_STATUS: dict[str, float] = {
    "PUBLIC": 120.0,
    "PRIVATE_OR_LOCKED": 15.0,
    "UNVERIFIED": 10.0,
}
_LINK_DOCTOR_CACHE_TTL_SEC = 120.0
_LINK_DOCTOR_CACHE_MAX_SIZE = 512
_LINK_DOCTOR_WALL_BUDGET_SEC = 4.2

_ORIG_REQUESTS_GET = requests.get

_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
_METADATA_NET = ipaddress.ip_network("169.254.0.0/16")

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
# CACHE HELPERS
# ==============================================================================


def clear_link_doctor_cache() -> None:
    """Clear the module-level bounded TTL cache."""
    with _LINK_DOCTOR_CACHE_LOCK:
        _LINK_DOCTOR_CACHE.clear()


def _empty_preview() -> dict[str, str]:
    return {"title": "", "author": "", "description": "", "thumbnail": ""}


def _normalize_preview(raw: dict | None) -> dict[str, str]:
    if not isinstance(raw, dict):
        return _empty_preview()
    thumb = str(raw.get("thumbnail") or "").strip()[:600]
    if thumb and not thumb.startswith("https://"):
        thumb = ""
    return {
        "title": str(raw.get("title") or "").strip()[:180],
        "author": str(raw.get("author") or "").strip()[:100],
        "description": str(raw.get("description") or "").strip()[:240],
        "thumbnail": thumb,
    }


# ==============================================================================
# SSRF & DOMAIN VALIDATION
# ==============================================================================


def _is_ip_blocked(ip_obj) -> bool:
    """Return True if IP is non-public (private, loopback, link-local, metadata, CGNAT, multicast, reserved)."""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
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
    """Strictly match allowlisted 8-platform root domains & valid subdomains (blocks suffix spoofing & IP literals)."""
    h = (host or "").strip().lower().rstrip(".")
    if not h or ".." in h or len(h) > 253:
        return ""
    # Reject explicit IP literals (IPv4 / IPv6)
    try:
        ipaddress.ip_address(h)
        return ""
    except ValueError:
        pass
    # Reject decimal/octal/hex obfuscated IP literals
    if re.fullmatch(r"(?:0x[0-9a-f]+|0[0-7]+|\d+)", h):
        return ""
    if allow_internal_api_hosts and h in _INTERNAL_PROBE_API_HOSTS:
        return "twitter"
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
    - If ANY resolved IP is private/loopback/link-local/metadata/reserved -> (False, False, error_msg).
    - If DNS is temporarily unavailable (OSError / empty) -> (True, True, "").
    - If all IPs are public -> (True, False, "").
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
        # Strip IPv6 zone index if present (e.g. fe80::1%eth0)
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
    Validate and normalize a social URL with strict SSRF protection:
    - Only https:// (upgrades http:// or bare allowlisted domains to https://; blocks file://, javascript:, data:, etc.)
    - Strict 8-platform domain allowlist (blocks suffix spoofing, @ userinfo, IP literals, non-standard ports, control chars)
    - DNS resolution blocking ALL private/loopback/link-local/reserved/multicast/metadata IPv4/IPv6.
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
                "Tên miền không nằm trong danh sách mạng xã hội được hỗ trợ "
                "(YouTube, TikTok, Facebook, Threads, Instagram, X, Telegram, Shopee)."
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
    Public SSRF guard for all 8 supported social platforms.
    Validates scheme, host allowlist, port, userinfo, and public DNS resolution (fail-closed).
    """
    v = _ld_prepare_and_validate_url(url, check_dns=True, dns_resolver=dns_resolver)
    if not v.get("ok"):
        return False, str(v.get("error") or "URL không được phép.")
    if v.get("dns_offline"):
        return False, "Không thể phân giải địa chỉ IP công khai cho tên miền."
    return True, ""


# ==============================================================================
# LINK KIND CLASSIFICATION, CLEANING & OBJECT ID EXTRACTION (ALL 8 PLATFORMS)
# ==============================================================================


def _ld_classify_link_kind(platform: str, parsed_url) -> str:
    """Classify social URL into video | post | profile | story | product | private_invite | unknown."""
    host = (parsed_url.hostname or "").strip().lower().rstrip(".")
    path = (parsed_url.path or "").strip()
    path_lower = path.lower()
    segments = [seg for seg in path.split("/") if seg]
    qs = urllib.parse.parse_qs(parsed_url.query or "")

    # 1. YouTube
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

    # 2. TikTok
    if platform == "tiktok":
        if host in ("vm.tiktok.com", "vt.tiktok.com") or "/video/" in path_lower or path_lower.startswith(("/t/", "/v/")):
            return "video"
        if "/photo/" in path_lower:
            return "post"
        if segments and segments[0].startswith("@") and len(segments) == 1:
            return "profile"
        return "unknown"

    # 3. Facebook
    if platform == "facebook":
        if path_lower.startswith("/stories/"):
            return "story"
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

    # 4. Threads (threads.net & threads.com)
    if platform == "threads":
        if "/post/" in path_lower or path_lower.startswith("/t/"):
            return "post"
        if segments and segments[0].startswith("@") and len(segments) == 1:
            return "profile"
        return "unknown"

    # 5. Instagram
    if platform == "instagram":
        if "/reel/" in path_lower or "/reels/" in path_lower or path_lower.startswith("/tv/"):
            return "video"
        if path_lower.startswith("/stories/"):
            return "story"
        if path_lower.startswith("/p/") or "/p/" in path_lower:
            return "post"
        ig_reserved = {
            "explore", "accounts", "direct", "reels", "reel", "p", "tv",
            "stories", "about", "developer", "legal", "api", "challenge",
        }
        if len(segments) == 1 and segments[0].lower() not in ig_reserved:
            return "profile"
        return "unknown"

    # 6. Twitter / X
    if platform == "twitter":
        if "/status/" in path_lower:
            return "post"
        x_reserved = {
            "home", "explore", "notifications", "messages", "i", "search",
            "settings", "compose", "login", "signup", "tos", "privacy", "intent", "share",
        }
        if len(segments) == 1 and segments[0].lower() not in x_reserved:
            return "profile"
        return "unknown"

    # 7. Telegram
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

    # 8. Shopee
    if platform == "shopee":
        if host in ("shp.ee", "vn.shp.ee", "s.shopee.vn") or host.endswith(".shp.ee"):
            return "unknown"
        if re.search(r"-i\.\d+\.\d+", path_lower) or re.match(r"^/(?:product|item)/\d+/\d+", path_lower):
            return "product"
        if path_lower.startswith("/shop/") and len(segments) >= 2:
            return "profile"
        shopee_reserved = {
            "cart", "checkout", "search", "flash_sale", "buyer", "user",
            "mall", "daily_discover", "verify", "m", "a", "product", "item", "shop",
        }
        if len(segments) == 1 and segments[0].lower() not in shopee_reserved:
            return "profile"
        return "unknown"

    return "unknown"


classify_link_kind = _ld_classify_link_kind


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
        return host in ("vm.tiktok.com", "vt.tiktok.com") or path_low.startswith("/t/")
    if platform == "shopee":
        return host in ("shp.ee", "vn.shp.ee", "s.shopee.vn") or host.endswith(".shp.ee")
    if platform == "instagram":
        return host == "instagr.am" or host.endswith(".instagr.am")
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

    if plat in ("tiktok", "threads", "instagram", "twitter", "telegram", "shopee"):
        return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", "", "")).rstrip("?")

    return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", parsed.query, "")).rstrip("?")


clean_social_url = _ld_clean_social_url


def extract_social_object_id(canonical_url: str, platform: str) -> str:
    """Extract clean social object_id / video_id / post_id / product_id / username across all 8 platforms."""
    raw = str(canonical_url or "").strip()
    if not raw:
        return ""
    plat = _ld_normalize_platform(platform) or str(platform or "").strip().lower()
    try:
        parsed = urllib.parse.urlparse(raw)
        path = parsed.path or ""
        segments = [seg for seg in path.split("/") if seg]
        qs = urllib.parse.parse_qs(parsed.query or "")
    except Exception:
        path = raw
        segments = []
        qs = {}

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
            return segments[0][:80]
        m_cu = re.search(r"/(?:c|user)/([A-Za-z0-9_.-]+)", path)
        if m_cu:
            return m_cu.group(1)[:80]
        return ""

    if plat == "tiktok":
        m_vid = re.search(r"/(?:video|photo|v)/(\d{6,30})", path)
        if m_vid:
            return m_vid.group(1)
        m_u = re.search(r"/@([A-Za-z0-9_.-]+)", path)
        if m_u:
            return f"@{m_u.group(1)}"[:80]
        if segments:
            tok = segments[-1]
            if tok and tok.lower() not in ("t", "video", "photo"):
                return tok[:80]
        return ""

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
                if oid and oid.lower() not in (
                    "watch", "share", "posts", "videos", "reel", "reels", "photo", "photos", "stories"
                ):
                    return oid[:120]
            except Exception:
                pass
        return ""

    if plat == "threads":
        m_tp = re.search(r"/(?:post|t)/([A-Za-z0-9_-]{4,64})", path)
        if m_tp:
            return m_tp.group(1)
        m_tu = re.search(r"/@([A-Za-z0-9_.-]+)", path)
        if m_tu:
            return f"@{m_tu.group(1)}"[:80]
        return ""

    if plat == "instagram":
        m_ig = re.search(r"/(?:p|reel|reels|tv)/([A-Za-z0-9_-]{4,64})", path)
        if m_ig:
            return m_ig.group(1)
        m_st = re.search(r"/stories/([A-Za-z0-9_.-]+)(?:/(\d+))?", path)
        if m_st:
            return m_st.group(2) or f"@{m_st.group(1)}"
        if len(segments) == 1 and segments[0].lower() not in ("p", "reel", "reels", "tv", "stories", "explore", "accounts"):
            return f"@{segments[0].lstrip('@')}"[:80]
        return ""

    if plat == "twitter":
        m_tw = re.search(r"/status/(\d{5,30})", path)
        if m_tw:
            return m_tw.group(1)
        if len(segments) == 1 and segments[0].lower() not in ("home", "explore", "i", "search", "intent", "share"):
            return f"@{segments[0].lstrip('@')}"[:80]
        return ""

    if plat == "telegram":
        if segments and segments[0].startswith("+"):
            return segments[0][:80]
        if len(segments) >= 2 and segments[0].lower() == "joinchat":
            return f"joinchat/{segments[1]}"[:80]
        if len(segments) >= 3 and segments[0].lower() == "c" and segments[1].isdigit() and segments[2].isdigit():
            return f"c/{segments[1]}/{segments[2]}"[:80]
        if len(segments) >= 3 and segments[0].lower() == "s" and segments[2].isdigit():
            return f"{segments[1]}/{segments[2]}"[:80]
        if len(segments) >= 2 and segments[-1].isdigit():
            return f"{segments[-2]}/{segments[-1]}"[:80]
        if len(segments) == 2 and segments[0].lower() == "s":
            return f"@{segments[1]}"[:80]
        if len(segments) == 1:
            return f"@{segments[0]}"[:80]
        return ""

    if plat == "shopee":
        m_sp1 = re.search(r"-i\.(\d+)\.(\d+)", path)
        if m_sp1:
            return f"{m_sp1.group(1)}.{m_sp1.group(2)}"
        m_sp2 = re.search(r"/(?:product|item)/(\d+)/(\d+)", path)
        if m_sp2:
            return f"{m_sp2.group(1)}.{m_sp2.group(2)}"
        m_shop = re.search(r"/shop/(\d+)", path)
        if m_shop:
            return m_shop.group(1)
        if len(segments) == 1 and segments[0].lower() not in ("cart", "checkout", "search", "buyer", "verify"):
            return segments[0][:80]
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


def _ld_infer_expected_kind(
    selected_category: str = "",
    service_type_hint: str = "",
    service_name: str = "",
    service_id: str = "",
) -> tuple[str, str]:
    """
    Infer expected link kind ('profile' | 'post_or_video' | '') and optional catalog platform
    from selected_category, service_type_hint, service_name, and catalog service_id.
    """
    parts = [
        safe_str(selected_category, max_len=160),
        safe_str(service_type_hint, max_len=160),
        safe_str(service_name, max_len=240),
    ]
    catalog_plat = ""
    catalog_action = ""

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
                        parts.append(str(item.get("name") or ""))
                        parts.append(str(item.get("category") or ""))
                        catalog_action = str(item.get("action") or "").strip().lower()
                        catalog_plat = _ld_normalize_platform(str(item.get("platform") or ""))
                        break
        except Exception:
            pass

    blob = " ".join(p for p in parts if p).lower()
    if catalog_action in ("follow", "sub", "subscribe", "member", "page_like"):
        return "profile", catalog_plat
    if catalog_action in ("like", "view", "comment", "share", "save", "livestream", "reaction"):
        return "post_or_video", catalog_plat

    if not blob:
        return "", catalog_plat

    profile_kw = (
        "follow",
        "theo dõi",
        "theo doi",
        "sub",
        "subscribe",
        "đăng ký",
        "dang ky",
        "member",
        "thành viên",
        "thanh vien",
        "like page",
        "thích trang",
        "thich trang",
        "fanpage",
        "người theo dõi",
        "nguoi theo doi",
    )
    post_kw = (
        "tim",
        "tym",
        "thả tim",
        "tha tim",
        "like bài",
        "like bai",
        "like ảnh",
        "like anh",
        "like video",
        "like post",
        "view",
        "lượt xem",
        "luot xem",
        "comment",
        "cmt",
        "bình luận",
        "binh luan",
        "share",
        "chia sẻ",
        "chia se",
        "save",
        "lưu",
        "luu",
        "yêu thích",
        "yeu thich",
        "mắt",
        "livestream",
        "cảm xúc",
        "cam xuc",
        "reaction",
        "retweet",
        "repost",
        "bookmark",
        "vote",
        "poll",
        "sản phẩm",
        "san pham",
        "like",
    )
    if any(kw in blob for kw in profile_kw):
        return "profile", catalog_plat
    if any(kw in blob for kw in post_kw):
        return "post_or_video", catalog_plat
    return "", catalog_plat


# ==============================================================================
# STRICTLY COOKIE-LESS, SSRF-SAFE HTTP ENGINE
# ==============================================================================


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
    - On live network, creates a fresh `requests.Session()`, calls `session.cookies.clear()`,
      and returns `(resp, sess)` so callers close `sess` unconditionally in `finally`.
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
    max_hops: int = 5,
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
    SSRF-safe, cookie-less HTTP GET with manual hop-by-hop redirect walking (max_hops <= 5):
    - Enforces domain allowlist + public DNS resolution on initial hop AND EVERY redirect hop.
    - Enforces strict wall-clock deadline and bounded streaming read.
    """
    req_headers = dict(headers) if headers else dict(_LD_BROWSER_HEADERS)
    cur_url = url
    visited: set[str] = set()
    hops = min(max(0, int(max_hops)), 5)

    for _hop in range(hops + 1):
        if deadline is not None:
            rem = deadline - time.monotonic()
            if rem <= 0.25:
                return {"ok": False, "timeout": True, "final_url": cur_url}
            req_timeout = (min(1.1, max(0.30, rem * 0.40)), min(2.2, max(0.40, rem * 0.85)))
        else:
            req_timeout = (1.1, 2.2)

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
            except requests.RequestException:
                pass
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
# PLATFORM 3: FACEBOOK (BATTLE-TESTED PHASE 7 + PHASE 8 ENGINE)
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
    """
    Phase 8 Positive Evidence Priority Evaluator:
    - Returns ('UNVERIFIED', {}, 'checkpoint') on temporary block / checkpoint.
    - Returns ('PRIVATE_OR_LOCKED', {}, reason) on explicit unavailable/privacy warnings.
    - Ignores generic Facebook Watch homepage OG.
    - Returns ('PUBLIC', preview, '') IMMEDIATELY if NO unavailable warning AND >= 1 of 3 proofs:
        1) Non-empty non-login og:description / twitter:description
        2) Concrete non-generic og:title / twitter:title
        3) Real scontent/fbcdn og:image / twitter:image (excluding default icons & empty safe_image.php)
    """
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
    Stateless cookie-less hop-by-hop Facebook canonical URL resolver (max 5 hops).

    Returns `(canonical_url, details_dict)` where `details_dict` has keys:
    `ok`, `canonical_url`, `html_body`, `status_code`, `hit_login_wall`, `timeout`,
    `ssrf_blocked`, `error`.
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

    for _hop in range(5):
        rem = eff_deadline - time.monotonic()
        if rem <= 0.25:
            timed_out = True
            break
        req_timeout = (min(1.1, max(0.30, rem * 0.42)), min(2.2, max(0.40, rem * 0.85)))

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

    # 1. SSRF check across all probes first
    for out in probe_outputs.values():
        if isinstance(out, dict) and out.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": out.get("error") or "URL chuyển hướng Facebook không hợp lệ."}

    # 2. Positive OG Priority (`Discordbot/2.0`, `WhatsApp`, `FACEBOT`) — NEVER vetoed by plugins!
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

    # 3. Auxiliary Plugins OR-gate for PUBLIC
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

    # 4. Comet SSR `initialRouteInfo`
    ssr_v, ssr_prev = _ld_eval_fb_ssr_route(probe_outputs.get("ssr"))
    if ssr_v in ("PUBLIC", "PUBLIC_AGE_GATED"):
        result["probe_status"] = "PUBLIC"
        result["probe_source"] = "fb_ssr_age_gated" if ssr_v == "PUBLIC_AGE_GATED" else "fb_ssr"
        result["probe_warning"] = ""
        result["preview"] = _normalize_preview(ssr_prev)
        result["degraded"] = False
        return result

    # 5. Conclusive PRIVATE_OR_LOCKED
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

    # 6. Otherwise: honest UNVERIFIED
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
# PLATFORM 1: YOUTUBE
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
        "probe_source": "youtube_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    if link_kind == "video":
        oembed_target = clean_url
        try:
            p_yt = urllib.parse.urlparse(clean_url)
            if (p_yt.hostname or "").lower() == "music.youtube.com":
                vid = extract_social_object_id(clean_url, "youtube")
                if vid:
                    oembed_target = f"https://www.youtube.com/watch?v={vid}"
        except Exception:
            pass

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
        if res.get("timeout"):
            result["probe_status"] = "UNVERIFIED"
            result["probe_source"] = "youtube_oembed_timeout"
            result["degraded"] = True
            return result
        sc = int(res.get("status_code") or 0)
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
            result["probe_status"] = "UNVERIFIED"
            result["probe_source"] = "youtube_oembed_opaque"
            return result
        if sc in (401, 403):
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
        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "youtube_oembed_blocked"
        result["degraded"] = True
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
# PLATFORM 2: TIKTOK
# ==============================================================================


def _ld_extract_tiktok_rehydration(html_text: str) -> dict:
    """Parse TikTok __UNIVERSAL_DATA_FOR_REHYDRATION__ script JSON if present (safe, bounded)."""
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
    """Extract exact TikTok unavailability reason (10222 / 10216 / 10204) from HTML/rehydration JSON."""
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


def _ld_probe_tiktok(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Chưa thể xác minh link TikTok lúc này do giới hạn kết nối — "
            "vui lòng tự kiểm tra video/tài khoản đã bật Công khai (Mọi người) trước khi đặt!"
        ),
        "resolved_url": _ld_clean_social_url(url, "tiktok"),
        "resolved_kind": link_kind,
        "probe_source": "tiktok_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    target_url = url
    resolved_kind = link_kind

    # Hop-by-hop shortlink resolution (vm.tiktok.com / vt.tiktok.com / /t/)
    if _ld_is_shortlink(target_url, "tiktok"):
        r_res = _ld_safe_fetch(
            target_url,
            max_hops=5,
            max_bytes=8192,
            headers=_LD_BROWSER_HEADERS,
            deadline=deadline,
            read_body=False,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        if r_res.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": r_res.get("error") or "URL chuyển hướng TikTok không hợp lệ."}
        if r_res.get("ok"):
            if int(r_res.get("status_code") or 0) in (404, 410):
                result["probe_status"] = "PRIVATE_OR_LOCKED"
                result["probe_source"] = "tiktok_redirect"
                result["probe_warning"] = "Video TikTok này không tồn tại hoặc đã bị xóa."
                return result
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
    result["resolved_url"] = clean_url
    result["resolved_kind"] = resolved_kind

    # Profile probe (@username)
    if resolved_kind == "profile":
        res_p = _ld_safe_fetch(
            clean_url,
            max_hops=3,
            max_bytes=220000,
            headers=_LD_BROWSER_HEADERS,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        if res_p.get("ssrf_blocked"):
            return {"ssrf_blocked": True, "error": res_p.get("error") or "URL TikTok không hợp lệ."}
        if res_p.get("timeout"):
            result["probe_status"] = "UNVERIFIED"
            result["probe_source"] = "tiktok_profile_timeout"
            result["degraded"] = True
            return result
        sc_p = int(res_p.get("status_code") or 0)
        if sc_p in (404, 410):
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "tiktok_profile"
            result["probe_warning"] = "Tài khoản TikTok này không tồn tại hoặc đã bị khóa/xóa."
            return result
        if sc_p in (403, 429) or sc_p >= 500 or not res_p.get("ok"):
            result["probe_status"] = "UNVERIFIED"
            result["probe_source"] = "tiktok_profile_blocked"
            result["degraded"] = True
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
                    "Tài khoản TikTok này đang để chế độ Riêng tư (Private). "
                    "Vui lòng tắt Tài khoản riêng tư trong Cài đặt TikTok trước khi đặt đơn!"
                )
                return result

            if u_status in (10221, 10202) or re.search(r'"statusCode"\s*:\s*(?:10221|10202)\b', body_p):
                result["probe_status"] = "PRIVATE_OR_LOCKED"
                result["probe_source"] = "tiktok_profile"
                result["probe_warning"] = "Tài khoản TikTok này không tồn tại hoặc đã bị khóa/xóa (Mã 10221/10202)."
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
                    result["probe_source"] = "tiktok_profile"
                    result["probe_warning"] = ""
                    result["preview"] = _normalize_preview({
                        "title": meta_p["og_title"] or (f"@{uid_val}" if uid_val else author_name),
                        "author": author_name,
                        "description": sig_val or meta_p["og_description"],
                        "thumbnail": avatar_val or meta_p["og_image"],
                    })
                    return result

        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "tiktok_profile_waf"
        return result

    # Video / Photo oEmbed probe
    oembed_url = f"https://www.tiktok.com/oembed?url={urllib.parse.quote(clean_url, safe='')}"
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
    if res.get("timeout"):
        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "tiktok_oembed_timeout"
        result["degraded"] = True
        return result

    sc = int(res.get("status_code") or 0)
    oembed_refused = False
    if sc == 200:
        try:
            j = json.loads(res.get("body") or "{}")
            if isinstance(j, dict):
                author_name = str(j.get("author_name") or "").strip()
                title_val = str(j.get("title") or "").strip()
                thumb = str(j.get("thumbnail_url") or "").strip()
                if author_name and (title_val or thumb or j.get("html")):
                    result["probe_status"] = "PUBLIC"
                    result["probe_source"] = "tiktok_oembed"
                    result["probe_warning"] = ""
                    result["preview"] = _normalize_preview({
                        "title": title_val,
                        "author": author_name,
                        "description": "",
                        "thumbnail": thumb,
                    })
                    if str(j.get("type") or "").lower() == "video":
                        result["resolved_kind"] = "video"
                    return result
                if j.get("message") or j.get("status_msg") or j.get("code") in (400, 404):
                    oembed_refused = True
        except Exception:
            pass
        if not oembed_refused:
            result["probe_status"] = "UNVERIFIED"
            result["probe_source"] = "tiktok_oembed_opaque"
            return result

    if sc in (400, 404, 410) or oembed_refused:
        src_lbl = "tiktok_oembed"
        warn_msg = (
            "Video TikTok đang ở chế độ Riêng tư / Chỉ bạn bè hoặc đã bị xóa. "
            "Hãy mở Công khai (Mọi người) trước khi đặt đơn!"
        )
        # Cross-check __UNIVERSAL_DATA_FOR_REHYDRATION__ for exact TikTok statusCode (10222 / 10216 / 10204)
        if deadline - time.monotonic() >= 0.65:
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
                return {"ssrf_blocked": True, "error": res_chk.get("error") or "URL TikTok không hợp lệ."}
            if res_chk.get("ok") and int(res_chk.get("status_code") or 0) == 200:
                r_src, r_msg = _ld_tiktok_reason_from_html(res_chk.get("body") or "")
                if r_msg:
                    src_lbl = r_src
                    warn_msg = r_msg

        result["probe_status"] = "PRIVATE_OR_LOCKED"
        result["probe_source"] = src_lbl
        result["probe_warning"] = warn_msg
        return result

    result["probe_status"] = "UNVERIFIED"
    result["probe_source"] = "tiktok_oembed_blocked"
    result["degraded"] = True
    return result


# ==============================================================================
# PLATFORM 4: THREADS (threads.net & threads.com)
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


def _ld_probe_threads(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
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
        "probe_source": "threads_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    for src_name, hdrs in (
        ("threads_og", _LD_FB_CRAWLER_HEADERS),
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
            return result

        if res.get("login_redirect") or sc in (403, 429) or sc >= 500:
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
                return result
            if verdict == "PRIVATE_OR_LOCKED":
                result["probe_status"] = "PRIVATE_OR_LOCKED"
                result["probe_source"] = src_name
                result["probe_warning"] = warn
                return result

    result["probe_status"] = "UNVERIFIED"
    return result


# ==============================================================================
# PLATFORM 5: INSTAGRAM (instagram.com & instagr.am)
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
        return "REFUSED", {}, "Tài khoản hoặc bài viết Instagram này không tồn tại hoặc đã bị xóa (Lỗi 404)."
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


def _ld_probe_instagram(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    clean_url = _ld_clean_social_url(url, "instagram")
    # Normalize instagr.am short domain to www.instagram.com for reliable embed & OG probes
    try:
        p_ig = urllib.parse.urlparse(clean_url)
        if (p_ig.hostname or "").lower() in ("instagr.am", "www.instagr.am"):
            clean_url = urllib.parse.urlunparse(("https", "www.instagram.com", p_ig.path or "/", "", "", ""))
    except Exception:
        pass

    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Chưa thể xác minh quyền riêng tư tự động do tường lửa / trang đăng nhập Instagram — "
            "vui lòng tự kiểm tra tài khoản đang bật Công khai (Public) trước khi đặt đơn!"
        ),
        "resolved_url": clean_url,
        "resolved_kind": link_kind,
        "probe_source": "ig_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    # Post / Reel / Video: parallel embed/captioned + facebookexternalhit/1.1
    if link_kind in ("post", "video"):
        code = extract_social_object_id(clean_url, "instagram")
        path_low = urllib.parse.urlparse(clean_url).path.lower()
        seg_kind = "reel" if ("/reel/" in path_low or "/reels/" in path_low) else "p"
        tasks = {
            "crawler": lambda: _ld_safe_fetch(
                clean_url,
                max_hops=3,
                max_bytes=98304,
                headers=_LD_FB_CRAWLER_HEADERS,
                deadline=deadline,
                http_get=http_get,
                dns_resolver=dns_resolver,
            ),
        }
        if code:
            embed_url = f"https://www.instagram.com/{seg_kind}/{code}/embed/captioned/"
            tasks["embed"] = lambda: _ld_safe_fetch(
                embed_url,
                max_hops=3,
                max_bytes=120000,
                headers=_LD_BROWSER_HEADERS,
                deadline=deadline,
                http_get=http_get,
                dns_resolver=dns_resolver,
            )

        outputs = _run_parallel_tasks(tasks, deadline)
        for out in outputs.values():
            if isinstance(out, dict) and out.get("ssrf_blocked"):
                return {"ssrf_blocked": True, "error": out.get("error") or "URL chuyển hướng Instagram không hợp lệ."}

        emb_v, emb_prev, emb_warn = _ld_eval_ig_embed_resp(outputs.get("embed")) if "embed" in outputs else ("INCONCLUSIVE", {}, "")
        og_v, og_prev, og_warn = _ld_eval_ig_crawler_resp(outputs.get("crawler"), is_profile=False)

        if emb_v == "PUBLIC":
            result["probe_status"] = "PUBLIC"
            result["probe_source"] = "ig_embed"
            result["probe_warning"] = ""
            result["preview"] = _normalize_preview(emb_prev)
            return result
        if og_v == "PUBLIC":
            result["probe_status"] = "PUBLIC"
            result["probe_source"] = "ig_og"
            result["probe_warning"] = ""
            result["preview"] = _normalize_preview(og_prev)
            return result
        if emb_v == "REFUSED":
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "ig_embed"
            result["probe_warning"] = emb_warn
            return result
        if og_v == "REFUSED":
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "ig_og"
            result["probe_warning"] = og_warn
            return result
        # If BOTH the public captioned embed AND crawler are hard-redirected to /accounts/login/ on a Post/Reel
        if og_v == "LOGIN_WALL" and (emb_v == "LOGIN_WALL" or "embed" not in outputs):
            result["probe_status"] = "PRIVATE_OR_LOCKED"
            result["probe_source"] = "ig_login_wall"
            result["probe_warning"] = (
                "Bài viết/Reels Instagram này yêu cầu đăng nhập hoặc thuộc tài khoản Riêng tư (Private). "
                "Vui lòng bật Công khai (Public) trước khi đặt đơn!"
            )
            return result

        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "ig_opaque"
        result["degraded"] = emb_v == "TIMEOUT" or og_v == "TIMEOUT"
        return result

    # Profile / Story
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
    v_p, prev_p, warn_p = _ld_eval_ig_crawler_resp(res_p, is_profile=(link_kind == "profile"))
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
# PLATFORM 6: TWITTER / X (x.com, twitter.com, mobile.twitter.com)
# ==============================================================================


def _ld_probe_twitter(url: str, link_kind: str, deadline: float, http_get=None, dns_resolver=None) -> dict:
    clean_url = _ld_clean_social_url(url, "twitter")
    result = {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": (
            "Chưa thể xác minh link X (Twitter) tự động lúc này do giới hạn kết nối — "
            "vui lòng tự kiểm tra tài khoản không bật Protected (Khóa bài viết) trước khi đặt đơn!"
        ),
        "resolved_url": clean_url,
        "resolved_kind": link_kind,
        "probe_source": "x_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    # Build canonical twitter.com URL for publish.twitter.com/oembed compatibility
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
                if not tweet_txt and link_kind == "profile":
                    handle = extract_social_object_id(clean_url, "twitter")
                    title_v = f"{author} ({handle})" if (author and handle) else (author or handle or "Trang cá nhân X")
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

    # Fallback for posts: cdn.syndication.twimg.com/tweet-result?id=<tweet_id>&token=a
    if link_kind == "post" and deadline - time.monotonic() >= 0.45:
        tweet_id = extract_social_object_id(clean_url, "twitter")
        if tweet_id and tweet_id.isdigit():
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
# PLATFORM 7: TELEGRAM (t.me, telegram.me, telegram.dog)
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
        "probe_source": "telegram_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    # Instant private invite link verdict (t.me/+..., t.me/joinchat/..., t.me/c/...)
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
        channel, post_id = segments[0], segments[1]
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

    # Public Channel / Group / Profile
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

        # Telegram returns HTTP 200 with tgme_page_wrap but NO tgme_page_extra for non-existent usernames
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
# PLATFORM 8: SHOPEE (shopee.vn, vn.shp.ee, shp.ee, s.shopee.vn)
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
        "probe_source": "shopee_unverified",
        "degraded": False,
        "ssrf_blocked": False,
    }

    target_url = url
    resolved_kind = link_kind
    fetched_res = None

    # Resolve shortlinks hop-by-hop (vn.shp.ee / shp.ee / s.shopee.vn) or fetch shopee.vn directly
    res = _ld_safe_fetch(
        target_url,
        max_hops=5,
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
    # If Shopee shortlink redirected to /buyer/login?next=<encoded shopee.vn url> or /verify/captcha?next=...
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
    fetched_res = res

    if fetched_res.get("timeout"):
        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "shopee_timeout"
        result["degraded"] = True
        return result

    sc = int(fetched_res.get("status_code") or 0)
    # 403 / 429 / CAPTCHA / login redirect / 5xx -> ALWAYS UNVERIFIED (NEVER falsely PRIVATE_OR_LOCKED!)
    if fetched_res.get("login_redirect") or sc in (403, 429) or sc >= 500 or not fetched_res.get("ok"):
        result["probe_status"] = "UNVERIFIED"
        result["probe_source"] = "shopee_waf"
        result["degraded"] = True
        return result

    if sc == 200:
        body = fetched_res.get("body") or ""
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
# LIVE PROBE DISPATCHER & BOUNDED TTL CACHE
# ==============================================================================


def _dispatch_platform_probe(
    url: str,
    platform: str,
    link_kind: str,
    deadline: float,
    http_get=None,
    dns_resolver=None,
) -> dict:
    if platform == "youtube":
        return _ld_probe_youtube(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "tiktok":
        return _ld_probe_tiktok(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "facebook":
        return _ld_probe_facebook(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "threads":
        return _ld_probe_threads(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "instagram":
        return _ld_probe_instagram(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "twitter":
        return _ld_probe_twitter(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "telegram":
        return _ld_probe_telegram(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    if platform == "shopee":
        return _ld_probe_shopee(url, link_kind, deadline=deadline, http_get=http_get, dns_resolver=dns_resolver)
    return {
        "probe_status": "UNVERIFIED",
        "preview": _empty_preview(),
        "probe_warning": "Chưa hỗ trợ quét tự động nền tảng này.",
        "resolved_url": url,
        "resolved_kind": link_kind,
        "probe_source": "unsupported",
        "degraded": False,
        "ssrf_blocked": False,
    }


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


def _build_invalid_response(err_msg: str) -> dict:
    msg = str(err_msg or "Đường dẫn không hợp lệ hoặc không được hỗ trợ.").strip()
    return {
        "ok": False,
        "success": False,
        "status": "INVALID",
        "detected_platform": None,
        "suggested_platform": None,
        "link_kind": "unknown",
        "canonical_url": "",
        "resolved_url": "",
        "extracted_id": "",
        "preview": _empty_preview(),
        "message": msg,
        "msg": msg,
        "warnings": [msg],
        "cached": False,
        "degraded": False,
        "probe_source": "validation",
    }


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
    if expected_kind == "profile" and link_kind in ("post", "video", "product", "story"):
        if platform == "shopee":
            return (
                f"Gói dịch vụ bạn chọn là tăng Follow cho gian hàng Shopee, nhưng {via_short}link sản phẩm lẻ. "
                "Hãy dán link trang Shop Shopee!"
            )
        return (
            f"Gói dịch vụ bạn chọn là tăng Follow/Đăng ký/Thành viên cho trang cá nhân hoặc kênh, nhưng {via_short}link bài viết/video lẻ. "
            "Hãy dán link trang cá nhân hoặc kênh (Profile)!"
        )
    return ""


# ==============================================================================
# PUBLIC API: diagnose_social_link & check_social_url_public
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
    """
    8-Platform Pre-Flight Link Doctor (SSRF-safe, cookie-less, <= 4.5s budget).
    Never raises unhandled exceptions or leaks raw tracebacks.
    """
    try:
        cleaned_input = safe_str(raw_url, max_len=1000)
        if not cleaned_input:
            return _build_invalid_response("Vui lòng dán đường dẫn (URL) mạng xã hội cần kiểm tra.")

        v = _ld_prepare_and_validate_url(cleaned_input, check_dns=True, dns_resolver=dns_resolver)
        if not v.get("ok"):
            return _build_invalid_response(v.get("error") or "Đường dẫn không hợp lệ hoặc không được hỗ trợ.")

        norm_url = v["url"]
        detected_platform = v["platform"]
        link_kind = _ld_classify_link_kind(detected_platform, v["parsed"])
        sel_plat_norm = _ld_normalize_platform(selected_platform)
        expected_kind, catalog_plat = _ld_infer_expected_kind(
            selected_category=selected_category,
            service_type_hint=service_type_hint,
            service_name=service_name,
            service_id=service_id,
        )
        effective_selected_platform = sel_plat_norm or catalog_plat
        is_shortlink = _ld_is_shortlink(norm_url, detected_platform)
        clean_canon_initial = _ld_clean_social_url(norm_url, detected_platform)

        # 1. Instant Platform Mismatch (0 network calls!)
        if effective_selected_platform and effective_selected_platform != detected_platform:
            sel_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(effective_selected_platform, effective_selected_platform.title())
            det_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(detected_platform, detected_platform.title())
            warn_msg = (
                f"Bạn đang chọn mục {sel_lbl} nhưng vừa dán link {det_lbl}. "
                f"Hãy chuyển sang mục {det_lbl} để chọn đúng gói!"
            )
            return {
                "ok": True,
                "success": True,
                "status": "MISMATCH",
                "detected_platform": detected_platform,
                "suggested_platform": detected_platform,
                "link_kind": link_kind,
                "canonical_url": clean_canon_initial,
                "resolved_url": clean_canon_initial,
                "extracted_id": extract_social_object_id(clean_canon_initial, detected_platform),
                "preview": _empty_preview(),
                "message": warn_msg,
                "warnings": [warn_msg],
                "cached": False,
                "degraded": False,
                "probe_source": "structural",
            }

        # 2. Instant Telegram Private Invite Rule (keep private_invite as PRIVATE_OR_LOCKED, NEVER MISMATCH!)
        if detected_platform == "telegram" and link_kind == "private_invite":
            return {
                "ok": True,
                "success": True,
                "status": "PRIVATE_OR_LOCKED",
                "detected_platform": "telegram",
                "suggested_platform": None,
                "link_kind": "private_invite",
                "canonical_url": clean_canon_initial,
                "resolved_url": clean_canon_initial,
                "extracted_id": extract_social_object_id(clean_canon_initial, "telegram"),
                "preview": _empty_preview(),
                "message": _TELEGRAM_PRIVATE_INVITE_MSG,
                "warnings": [_TELEGRAM_PRIVATE_INVITE_MSG],
                "cached": False,
                "degraded": False,
                "probe_source": "telegram_invite_rule",
            }

        # 3. Instant Goal / Kind Mismatch for canonical non-shortlink URLs (0 network calls!)
        if not is_shortlink:
            kind_warn = _check_kind_mismatch(expected_kind, link_kind, detected_platform, is_shortlink_resolved=False)
            if kind_warn:
                return {
                    "ok": True,
                    "success": True,
                    "status": "MISMATCH",
                    "detected_platform": detected_platform,
                    "suggested_platform": None,
                    "link_kind": link_kind,
                    "canonical_url": clean_canon_initial,
                    "resolved_url": clean_canon_initial,
                    "extracted_id": extract_social_object_id(clean_canon_initial, detected_platform),
                    "preview": _empty_preview(),
                    "message": kind_warn,
                    "warnings": [kind_warn],
                    "cached": False,
                    "degraded": False,
                    "probe_source": "structural",
                }

        # 4. Smart Bounded TTL Cache Lookup keyed by (canonical_url, selected_platform, selected_category)
        cache_cat = safe_str(selected_category or service_type_hint or service_name, max_len=120).lower()
        cache_key = (clean_canon_initial, effective_selected_platform, cache_cat)
        if not force_refresh:
            hit = _cache_get(cache_key)
            if hit is not None:
                return hit

        # 5. Live Multi-Probe Execution (Hard wall-clock budget <= 4.2s)
        plat_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(detected_platform, detected_platform.title())
        if v.get("dns_offline"):
            warn_dns = (
                f"Chưa thể quét tự động link {plat_lbl} do lỗi phân giải mạng — "
                "vui lòng tự kiểm tra nội dung đang bật Công khai trước khi đặt đơn!"
            )
            payload_dns = {
                "ok": True,
                "success": True,
                "status": "UNVERIFIED",
                "detected_platform": detected_platform,
                "suggested_platform": None,
                "link_kind": link_kind,
                "canonical_url": clean_canon_initial,
                "resolved_url": clean_canon_initial,
                "extracted_id": extract_social_object_id(clean_canon_initial, detected_platform),
                "preview": _empty_preview(),
                "message": warn_dns,
                "warnings": [warn_dns],
                "cached": False,
                "degraded": True,
                "probe_source": "dns_offline",
            }
            _cache_set(cache_key, payload_dns)
            return payload_dns

        deadline = time.monotonic() + _LINK_DOCTOR_WALL_BUDGET_SEC
        probe_res = _dispatch_platform_probe(
            norm_url,
            detected_platform,
            link_kind,
            deadline=deadline,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )

        if probe_res.get("ssrf_blocked"):
            return _build_invalid_response(probe_res.get("error") or "URL chuyển hướng không hợp lệ.")

        if probe_res.get("resolved_kind") and probe_res["resolved_kind"] != "unknown":
            link_kind = probe_res["resolved_kind"]

        final_canonical = probe_res.get("resolved_url") or clean_canon_initial
        extracted_id = extract_social_object_id(final_canonical, detected_platform)
        preview = _normalize_preview(probe_res.get("preview"))
        warnings: list[str] = []

        # 6. Post-resolution Goal/Kind Mismatch for shortlinks
        has_mismatch = False
        if is_shortlink:
            short_kind_warn = _check_kind_mismatch(expected_kind, link_kind, detected_platform, is_shortlink_resolved=True)
            if short_kind_warn:
                has_mismatch = True
                warnings.append(short_kind_warn)

        p_status = str(probe_res.get("probe_status") or "UNVERIFIED").upper()
        if has_mismatch:
            final_status = "MISMATCH"
            message = warnings[0]
        elif p_status == "PUBLIC":
            final_status = "PUBLIC"
            summary = preview.get("title") or preview.get("author")
            message = f"Đã xác thực link {plat_lbl} Công khai: {summary}" if summary else f"Link {plat_lbl} công khai hợp lệ."
        elif p_status == "PRIVATE_OR_LOCKED":
            final_status = "PRIVATE_OR_LOCKED"
            message = str(probe_res.get("probe_warning") or f"Nội dung {plat_lbl} đang ở chế độ Riêng tư hoặc không khả dụng.")
            warnings.append(message)
        else:
            final_status = "UNVERIFIED"
            message = str(
                probe_res.get("probe_warning")
                or f"Chưa thể xác minh tự động do tường lửa {plat_lbl} — vui lòng tự kiểm tra Công khai trước khi đặt đơn!"
            )
            warnings.append(message)

        payload = {
            "ok": True,
            "success": True,
            "status": final_status,
            "detected_platform": detected_platform,
            "suggested_platform": None,
            "link_kind": link_kind,
            "canonical_url": final_canonical,
            "resolved_url": final_canonical,
            "extracted_id": extracted_id,
            "preview": preview,
            "message": message,
            "warnings": warnings,
            "cached": False,
            "degraded": bool(probe_res.get("degraded")),
            "probe_source": str(probe_res.get("probe_source") or ""),
        }

        if final_status in ("PUBLIC", "PRIVATE_OR_LOCKED", "UNVERIFIED"):
            _cache_set(cache_key, payload)
        return payload
    except Exception:
        fallback_msg = (
            "Chưa thể kiểm tra tự động đường dẫn lúc này — "
            "vui lòng tự kiểm tra link đang bật Công khai trước khi đặt đơn!"
        )
        return {
            "ok": True,
            "success": True,
            "status": "UNVERIFIED",
            "detected_platform": None,
            "suggested_platform": None,
            "link_kind": "unknown",
            "canonical_url": "",
            "resolved_url": "",
            "extracted_id": "",
            "preview": _empty_preview(),
            "message": fallback_msg,
            "warnings": [fallback_msg],
            "cached": False,
            "degraded": True,
            "probe_source": "internal_fallback",
        }


def check_social_url_public(
    raw_url: str,
    force_refresh: bool = False,
    http_get=None,
    dns_resolver=None,
) -> dict:
    """
    Unified public-visibility check for `GET /api/smm/check-public` across all 8 social platforms.
    Preserves backwards-compatible fields (`success`, `is_public`, `status`, `msg`, `message`,
    `canonical_url`, `preview`, `unverified`, `http_status`) with zero raw tracebacks.
    """
    try:
        cleaned = safe_str(raw_url, max_len=1000)
        if not cleaned:
            return {
                "success": False,
                "ok": False,
                "is_public": False,
                "status": "INVALID",
                "msg": "Thiếu URL kiểm tra.",
                "message": "Thiếu URL kiểm tra.",
                "http_status": 400,
            }

        lower_c = cleaned.lower()
        # Reject dangerous non-http(s) schemes (file://, javascript:, data:, etc.)
        if re.match(r"^[a-z][a-z0-9+.-]*:", lower_c) and not (
            lower_c.startswith("http://") or lower_c.startswith("https://")
        ):
            msg = "URL không được phép kiểm tra: Chỉ hỗ trợ giao thức http:// hoặc https://."
            return {
                "success": False,
                "ok": False,
                "is_public": False,
                "status": "INVALID",
                "msg": msg,
                "message": msg,
                "http_status": 400,
            }

        # Bare username or numeric UID (no scheme, no '/', and not an allowlisted social domain / IP / localhost)
        if not (lower_c.startswith("http://") or lower_c.startswith("https://")) and "/" not in cleaned:
            v_bare = _ld_prepare_and_validate_url(cleaned, check_dns=False)
            is_local_or_ip = lower_c in ("localhost", "127.0.0.1", "::1") or bool(re.match(r"^\d+\.\d+\.\d+\.\d+", lower_c))
            if not v_bare.get("ok") and not is_local_or_ip and ":" not in cleaned:
                msg = "Định dạng ID/Username hợp lệ."
                return {
                    "success": True,
                    "ok": True,
                    "is_public": True,
                    "status": "PUBLIC",
                    "msg": msg,
                    "message": msg,
                    "http_status": 200,
                }

        diag = diagnose_social_link(
            cleaned,
            force_refresh=force_refresh,
            http_get=http_get,
            dns_resolver=dns_resolver,
        )
        st = str(diag.get("status") or "UNVERIFIED").upper()

        if st == "INVALID":
            msg = f"URL không được phép kiểm tra: {diag.get('message') or 'URL không hợp lệ.'}"
            return {
                "success": False,
                "ok": False,
                "is_public": False,
                "status": "INVALID",
                "msg": msg,
                "message": msg,
                "http_status": 400,
            }

        if st == "PRIVATE_OR_LOCKED":
            msg = diag.get("message") or "Nội dung đang ở chế độ Riêng tư (Private) hoặc không khả dụng!"
            return {
                "success": True,
                "ok": True,
                "is_public": False,
                "status": "PRIVATE_OR_LOCKED",
                "detected_platform": diag.get("detected_platform"),
                "link_kind": diag.get("link_kind"),
                "canonical_url": diag.get("canonical_url") or cleaned,
                "resolved_url": diag.get("resolved_url") or cleaned,
                "extracted_id": diag.get("extracted_id") or "",
                "preview": diag.get("preview") or _empty_preview(),
                "probe_source": diag.get("probe_source") or "",
                "cached": bool(diag.get("cached")),
                "msg": msg,
                "message": msg,
                "http_status": 200,
            }

        if st == "PUBLIC":
            plat_lbl = _LINK_DOCTOR_PLATFORM_LABELS.get(str(diag.get("detected_platform") or ""), "mạng xã hội")
            msg = diag.get("message") or f"Link {plat_lbl} công khai hợp lệ."
            return {
                "success": True,
                "ok": True,
                "is_public": True,
                "status": "PUBLIC",
                "detected_platform": diag.get("detected_platform"),
                "link_kind": diag.get("link_kind"),
                "canonical_url": diag.get("canonical_url") or cleaned,
                "resolved_url": diag.get("resolved_url") or cleaned,
                "extracted_id": diag.get("extracted_id") or "",
                "preview": diag.get("preview") or _empty_preview(),
                "probe_source": diag.get("probe_source") or "",
                "cached": bool(diag.get("cached")),
                "msg": msg,
                "message": msg,
                "http_status": 200,
            }

        msg = diag.get("message") or "Đã ghi nhận link (chưa xác minh tự động do tường lửa nền tảng — vui lòng tự kiểm tra Công khai)."
        return {
            "success": True,
            "ok": True,
            "is_public": True,
            "unverified": True,
            "status": "UNVERIFIED",
            "detected_platform": diag.get("detected_platform"),
            "link_kind": diag.get("link_kind"),
            "canonical_url": diag.get("canonical_url") or cleaned,
            "resolved_url": diag.get("resolved_url") or cleaned,
            "extracted_id": diag.get("extracted_id") or "",
            "preview": diag.get("preview") or _empty_preview(),
            "probe_source": diag.get("probe_source") or "",
            "cached": bool(diag.get("cached")),
            "degraded": bool(diag.get("degraded")),
            "msg": msg,
            "message": msg,
            "http_status": 200,
        }
    except Exception:
        msg = "Đã ghi nhận link (Bỏ qua kiểm tra kết nối)."
        return {
            "success": True,
            "ok": True,
            "is_public": True,
            "unverified": True,
            "status": "UNVERIFIED",
            "msg": msg,
            "message": msg,
            "http_status": 200,
        }


__all__ = [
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
