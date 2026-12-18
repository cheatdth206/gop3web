"""
SSRF-hardened, multi-tier Instagram URL parser & profile scanner (`instagram_checker`).

Important operational notes (Vercel Serverless):
  - Process memory cache is per-instance and best-effort (reset when Vercel recycles instances).
  - Datacenter IPs (e.g. AWS/Vercel) are frequently challenged by Instagram's login wall;
    `curl_cffi` impersonates Chrome TLS fingerprints, while `IG_PROXY_URL` / `MXH_PROXY_URL`
    can be supplied via environment variables when residential egress is needed.
  - Never fabricates privacy states: `public` / `private` require an explicit boolean signal.
"""

from __future__ import annotations

import html
import json
import logging
import os
import re
import threading
import time
import urllib.parse
from typing import Any

logger = logging.getLogger(__name__)

# Time budget constants (fits comfortably within Vercel maxDuration = 15s & Link Doctor 6.0s wall budget)
TOTAL_BUDGET_SECONDS = 6.0
MIN_REMAINING_FOR_TIER_SECONDS = 0.25
TIER1_RAPIDAPI_TIMEOUT_SECONDS = 2.5
TIER2_API_TIMEOUT_SECONDS = 1.8
TIER3_EMBED_TIMEOUT_SECONDS = 1.5
TIER4_OG_TIMEOUT_SECONDS = 1.4

MAX_BODY_BYTES = 2_000_000
MAX_REDIRECTS = 2
CACHE_MAX_ENTRIES = 500

# 3-minute positive cache for successful (`found`) lookups by username
DEFAULT_POS_TTL_SECONDS = 180.0
MIN_POS_TTL_SECONDS = 60.0
MAX_POS_TTL_SECONDS = 1800.0

DEFAULT_NEG_TTL_SECONDS = 20.0
MIN_NEG_TTL_SECONDS = 5.0
MAX_NEG_TTL_SECONDS = 300.0

IG_WEB_HOST = "www.instagram.com"
IG_API_HOST = "i.instagram.com"
IG_APP_ID = "936619743392459"
DEFAULT_RAPIDAPI_IG_HOST = "instagram-scraper-api2.p.rapidapi.com"

_INPUT_IG_HOSTS = frozenset({
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com",
    "i.instagram.com",
    "instagr.am",
    "www.instagr.am",
})

_ALLOWED_REDIRECT_HOSTS = frozenset({
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com",
    "i.instagram.com",
})

RESERVED_PATHS = frozenset({
    "p",
    "reel",
    "reels",
    "stories",
    "story",
    "explore",
    "accounts",
    "tv",
    "direct",
    "about",
    "legal",
    "developer",
    "directory",
    "web",
    "challenge",
    "emails",
    "session",
    "oauth",
    "static",
    "graphql",
    "api",
    "share",
    "s",
    "privacy",
    "terms",
    "ar",
    "topics",
    "locations",
    "audio",
})

_PROFILE_SUBTABS = frozenset({
    "reels",
    "tagged",
    "channel",
    "guides",
    "saved",
})

REASON_ENUM = frozenset({
    "ok",
    "login_wall",
    "rate_limited",
    "blocked",
    "not_found",
    "parse_error",
    "timeout",
    "network_error",
    "missing_curl_cffi",
})

_USERNAME_RE = re.compile(r"^[a-z0-9._]{1,30}$")
_SHORTCODE_RE = re.compile(r"^[A-Za-z0-9_-]{3,64}$")
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_BARE_IG_HOST_RE = re.compile(r"^(?:www\.|m\.|i\.)?(?:instagram\.com|instagr\.am)(?:[:/]|$)", re.IGNORECASE)

_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")

# Injectable monotonic clock for deterministic unit testing (K11)
_now = time.monotonic

_CACHE_LOCK = threading.RLock()
# username -> (expires_at, result_dict)
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _clamp_env_ttl(env_name: str, default: float, low: float, high: float) -> float:
    raw = os.getenv(env_name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        val = float(str(raw).strip())
    except (TypeError, ValueError):
        return default
    if not (val == val):  # NaN guard
        return default
    return max(low, min(high, val))


def _get_pos_ttl() -> float:
    return _clamp_env_ttl(
        "IG_CACHE_TTL_SECONDS",
        DEFAULT_POS_TTL_SECONDS,
        MIN_POS_TTL_SECONDS,
        MAX_POS_TTL_SECONDS,
    )


def _get_neg_ttl() -> float:
    return _clamp_env_ttl(
        "IG_NEG_CACHE_TTL_SECONDS",
        DEFAULT_NEG_TTL_SECONDS,
        MIN_NEG_TTL_SECONDS,
        MAX_NEG_TTL_SECONDS,
    )


def clear_instagram_cache() -> None:
    """Clear the in-process Instagram scan cache."""
    with _CACHE_LOCK:
        _CACHE.clear()


def _cache_get(username: str) -> dict[str, Any] | None:
    now_ts = float(_now())
    with _CACHE_LOCK:
        entry = _CACHE.get(username)
        if entry is None:
            return None
        expires_at, payload = entry
        if now_ts >= expires_at:
            _CACHE.pop(username, None)
            return None
        cloned = dict(payload)
        cloned["cached"] = True
        return cloned


def _cache_set(username: str, payload: dict[str, Any], *, is_positive: bool) -> None:
    now_ts = float(_now())
    ttl = _get_pos_ttl() if is_positive else _get_neg_ttl()
    stored = dict(payload)
    stored["cached"] = False
    with _CACHE_LOCK:
        if username not in _CACHE and len(_CACHE) >= CACHE_MAX_ENTRIES:
            # 1) Purge expired entries first
            expired_keys = [k for k, (exp, _) in _CACHE.items() if now_ts >= exp]
            for k in expired_keys:
                _CACHE.pop(k, None)
            # 2) If still at capacity, evict the entry expiring soonest
            while len(_CACHE) >= CACHE_MAX_ENTRIES:
                soonest_key = min(_CACHE.items(), key=lambda kv: kv[1][0])[0]
                _CACHE.pop(soonest_key, None)
        _CACHE[username] = (now_ts + ttl, stored)


def _is_valid_username(candidate: str) -> bool:
    """
    Validate Instagram username rules:
    - 1..30 chars of `[a-z0-9._]` (caller lowercases)
    - No consecutive `..`
    - Cannot start or end with `.`
    - Ending with `_` (including right after `.`, e.g. `dth206._`) is 100% VALID.
    """
    if not candidate or not _USERNAME_RE.fullmatch(candidate):
        return False
    if candidate.startswith(".") or candidate.endswith(".") or ".." in candidate:
        return False
    if candidate.replace(".", "") == "":
        return False
    return True


def parse_instagram_url(raw_url: Any) -> dict[str, Any]:
    """
    Pure URL / @handle parser (0 network I/O).
    Handles:
      - `https://www.instagram.com/dth206._/`
      - `https://www.instagram.com/dth206._?igsh=...`
      - `@dth206._` (with optional leading/trailing whitespace)
      - Profile subtabs `/<u>/reels/`, `/<u>/tagged/`
      - Content links `/p/`, `/reel/`, `/reels/<c>`, `/tv/<c>`, `/<u>/p/<c>`, `/share/...`
      - Stories `/stories/...` (`valid=False, kind="story"`)
    """
    base_invalid = {
        "valid": False,
        "kind": "invalid",
        "username": None,
        "owner_username": None,
        "shortcode": None,
        "normalized_url": "",
    }
    if not isinstance(raw_url, str):
        return dict(base_invalid)

    text = raw_url.strip()
    if not text or any(ch in text for ch in ("\r", "\n", "\t", " ")):
        return dict(base_invalid)

    # Direct `@username` handle (e.g. `@dth206._`) — NEVER strip trailing `_`
    if text.startswith("@"):
        cand = text[1:].strip().lower()
        if cand and cand not in RESERVED_PATHS and _is_valid_username(cand):
            return {
                "valid": True,
                "kind": "profile",
                "username": cand,
                "owner_username": None,
                "shortcode": None,
                "normalized_url": f"https://{IG_WEB_HOST}/{cand}/",
            }
        return dict(base_invalid)

    if not _SCHEME_RE.match(text):
        if _BARE_IG_HOST_RE.match(text):
            text = "https://" + text
        else:
            return dict(base_invalid)

    try:
        parsed = urllib.parse.urlparse(text)
    except Exception:
        return dict(base_invalid)

    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return dict(base_invalid)
    if parsed.username or parsed.password:
        return dict(base_invalid)

    host = (parsed.hostname or "").lower()
    if host not in _INPUT_IG_HOSTS:
        return dict(base_invalid)

    segments = [urllib.parse.unquote(seg).strip() for seg in (parsed.path or "").split("/") if seg.strip()]
    if not segments:
        return {
            "valid": False,
            "kind": "unsupported",
            "username": None,
            "owner_username": None,
            "shortcode": None,
            "normalized_url": f"https://{IG_WEB_HOST}/",
        }

    first_low = segments[0].lower()

    # Short domain instagr.am/p/<code> or direct /p/, /reel/, /reels/, /tv/
    if first_low in ("p", "reel", "reels", "tv"):
        if len(segments) >= 2 and _SHORTCODE_RE.fullmatch(segments[1]):
            code = segments[1]
            if first_low == "p":
                return {
                    "valid": True,
                    "kind": "post",
                    "username": None,
                    "owner_username": None,
                    "shortcode": code,
                    "normalized_url": f"https://{IG_WEB_HOST}/p/{code}/",
                }
            if first_low in ("reel", "reels"):
                return {
                    "valid": True,
                    "kind": "reel",
                    "username": None,
                    "owner_username": None,
                    "shortcode": code,
                    "normalized_url": f"https://{IG_WEB_HOST}/reel/{code}/",
                }
            return {
                "valid": True,
                "kind": "tv",
                "username": None,
                "owner_username": None,
                "shortcode": code,
                "normalized_url": f"https://{IG_WEB_HOST}/tv/{code}/",
            }
        return {
            "valid": False,
            "kind": "unsupported",
            "username": None,
            "owner_username": None,
            "shortcode": None,
            "normalized_url": "",
        }

    # /share/p/<code>, /share/reel/<code>, /share/<code> (no network call per K8)
    if first_low == "share":
        if len(segments) >= 3 and segments[1].lower() in ("p", "reel", "reels", "tv") and _SHORTCODE_RE.fullmatch(segments[2]):
            sub = segments[1].lower()
            code = segments[2]
            kind = "reel" if sub in ("reel", "reels") else ("tv" if sub == "tv" else "post")
            path_prefix = "reel" if kind == "reel" else ("tv" if kind == "tv" else "p")
            return {
                "valid": True,
                "kind": kind,
                "username": None,
                "owner_username": None,
                "shortcode": code,
                "normalized_url": f"https://{IG_WEB_HOST}/{path_prefix}/{code}/",
            }
        if len(segments) == 2 and _SHORTCODE_RE.fullmatch(segments[1]):
            code = segments[1]
            return {
                "valid": True,
                "kind": "post",
                "username": None,
                "owner_username": None,
                "shortcode": code,
                "normalized_url": f"https://{IG_WEB_HOST}/share/{code}/",
            }
        return {
            "valid": False,
            "kind": "unsupported",
            "username": None,
            "owner_username": None,
            "shortcode": None,
            "normalized_url": "",
        }

    # /stories/<u>/<id> -> kind="story", valid=False (consistent per K8)
    if first_low in ("stories", "story"):
        story_user = segments[1].lower() if len(segments) >= 2 and _is_valid_username(segments[1].lower()) else None
        story_id = segments[2] if len(segments) >= 3 and _SHORTCODE_RE.fullmatch(segments[2]) else None
        norm = f"https://{IG_WEB_HOST}/stories/{story_user}/" if story_user else ""
        return {
            "valid": False,
            "kind": "story",
            "username": story_user,
            "owner_username": story_user,
            "shortcode": story_id,
            "normalized_url": norm,
        }

    if first_low in RESERVED_PATHS:
        return {
            "valid": False,
            "kind": "unsupported",
            "username": None,
            "owner_username": None,
            "shortcode": None,
            "normalized_url": "",
        }

    if not _is_valid_username(first_low):
        return dict(base_invalid)

    # /<u>
    if len(segments) == 1:
        return {
            "valid": True,
            "kind": "profile",
            "username": first_low,
            "owner_username": None,
            "shortcode": None,
            "normalized_url": f"https://{IG_WEB_HOST}/{first_low}/",
        }

    second_low = segments[1].lower()

    # /<u>/reels/ or /<u>/tagged/ -> profile
    if len(segments) == 2 and second_low in _PROFILE_SUBTABS:
        return {
            "valid": True,
            "kind": "profile",
            "username": first_low,
            "owner_username": None,
            "shortcode": None,
            "normalized_url": f"https://{IG_WEB_HOST}/{first_low}/",
        }

    # /<u>/p/<code>, /<u>/reel/<code>, /<u>/tv/<code> -> content link (NOT scanned as username)
    if second_low in ("p", "reel", "reels", "tv") and len(segments) >= 3 and _SHORTCODE_RE.fullmatch(segments[2]):
        code = segments[2]
        kind = "reel" if second_low in ("reel", "reels") else ("tv" if second_low == "tv" else "post")
        path_prefix = "reel" if kind == "reel" else ("tv" if kind == "tv" else "p")
        return {
            "valid": True,
            "kind": kind,
            "username": None,
            "owner_username": first_low,
            "shortcode": code,
            "normalized_url": f"https://{IG_WEB_HOST}/{path_prefix}/{code}/",
        }

    return {
        "valid": False,
        "kind": "unsupported",
        "username": None,
        "owner_username": None,
        "shortcode": None,
        "normalized_url": "",
    }


def _parse_count(raw_val: Any) -> int | None:
    """Parse English & Vietnamese follower/following counts safely (K9)."""
    if isinstance(raw_val, bool) or raw_val is None:
        return None
    if isinstance(raw_val, int):
        return raw_val if raw_val >= 0 else None
    if isinstance(raw_val, float):
        return int(raw_val) if raw_val >= 0 and raw_val.is_integer() else None
    if not isinstance(raw_val, str):
        return None

    s = raw_val.strip().upper()
    if not s:
        return None

    m = re.fullmatch(
        r"([0-9][0-9.,\s]*?)\s*(K|M|B|TR|TRIỆU|TRIEU|N|NGHÌN|NGHIN|TỶ|TY)?",
        s,
        flags=re.IGNORECASE,
    )
    if not m:
        return None

    num_part = re.sub(r"\s+", "", m.group(1))
    suffix = (m.group(2) or "").upper()

    mult_map = {
        "": 1,
        "K": 1_000,
        "N": 1_000,
        "NGHIN": 1_000,
        "NGHÌN": 1_000,
        "M": 1_000_000,
        "TR": 1_000_000,
        "TRIEU": 1_000_000,
        "TRIỆU": 1_000_000,
        "B": 1_000_000_000,
        "TY": 1_000_000_000,
        "TỶ": 1_000_000_000,
    }
    mult = mult_map.get(suffix, 1)

    if mult > 1:
        # With suffix (e.g. "1.2M", "1,2M", "1,25 Tr"), single separator is decimal
        if "," in num_part and "." not in num_part:
            num_part = num_part.replace(",", ".")
        elif "," in num_part and "." in num_part:
            num_part = num_part.replace(",", "")
        try:
            return int(round(float(num_part) * mult))
        except ValueError:
            return None

    # No suffix: dots or commas separating 3-digit groups are thousands separators ("1,234" or "1.234.567")
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", num_part):
        return int(num_part.replace(",", ""))
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", num_part):
        return int(num_part.replace(".", ""))
    if re.fullmatch(r"\d+", num_part):
        return int(num_part)
    return None


def _is_allowed_ig_host(url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:
        return False
    return host in _ALLOWED_REDIRECT_HOSTS


def _get_proxy_dict() -> dict[str, str] | None:
    proxy = (os.getenv("IG_PROXY_URL") or os.getenv("MXH_PROXY_URL") or "").strip()
    if not proxy:
        return None
    return {"http": proxy, "https": proxy}


def _get_ig_cookie() -> str:
    return (os.getenv("IG_COOKIE") or "").strip()


def _get_rapidapi_config() -> tuple[str, str]:
    """Return `(rapidapi_key, rapidapi_host)` from env; empty key disables Tier 1 RapidAPI."""
    key = (os.getenv("RAPIDAPI_KEY") or "").strip()
    if not key:
        return "", ""
    host = (os.getenv("RAPIDAPI_INSTAGRAM_HOST") or DEFAULT_RAPIDAPI_IG_HOST).strip().lower()
    # SSRF safety: only allow RapidAPI hosts
    if not host or "/" in host or "@" in host or not (host.endswith(".p.rapidapi.com") or host.endswith(".rapidapi.com")):
        host = DEFAULT_RAPIDAPI_IG_HOST
    return key, host


def _fetch_rapidapi_profile(
    curl_requests: Any,
    username: str,
    *,
    rapidapi_key: str,
    rapidapi_host: str,
    deadline: float,
) -> tuple[dict[str, Any] | None, str]:
    """
    Tier 1 optional RapidAPI adapter. Never logs `rapidapi_key` and never sends `IG_COOKIE`.
    Returns `(parsed_profile_or_none, reason_token)`.
    """
    remaining = deadline - float(_now())
    if remaining <= MIN_REMAINING_FOR_TIER_SECONDS:
        return None, "timeout"
    req_timeout = min(TIER1_RAPIDAPI_TIMEOUT_SECONDS, remaining)
    safe_u = urllib.parse.quote(username, safe="")
    url = f"https://{rapidapi_host}/v1/info?username_or_id_or_url={safe_u}"
    headers = {
        "x-rapidapi-key": rapidapi_key,
        "x-rapidapi-host": rapidapi_host,
        "Accept": "application/json",
    }
    try:
        resp = curl_requests.request(
            "GET",
            url,
            headers=headers,
            timeout=req_timeout,
            allow_redirects=False,
        )
    except Exception as exc:
        err_low = type(exc).__name__.lower() + " " + str(exc).lower()
        return None, "timeout" if ("timeout" in err_low or "timed out" in err_low) else "network_error"

    code = int(getattr(resp, "status_code", 0) or 0)
    if code == 429:
        return None, "rate_limited"
    if code in (401, 403):
        return None, "blocked"
    if code == 404:
        return None, "not_found"
    if code != 200:
        return None, "blocked"

    raw_text = getattr(resp, "text", "") or ""
    try:
        payload = json.loads(raw_text)
    except Exception:
        return None, "parse_error"
    if not isinstance(payload, dict):
        return None, "parse_error"

    user = payload.get("data")
    if isinstance(user, dict) and isinstance(user.get("user"), dict):
        user = user["user"]
    elif not isinstance(user, dict):
        user = payload.get("user") if isinstance(payload.get("user"), dict) else payload

    if not isinstance(user, dict) or not (user.get("username") or user.get("id") or "is_private" in user or "follower_count" in user):
        return None, "parse_error"

    is_priv = user.get("is_private")
    if type(is_priv) is not bool:
        is_priv = None
    is_ver = user.get("is_verified") if type(user.get("is_verified")) is bool else False

    fb_obj = user.get("edge_followed_by")
    fl_obj = user.get("edge_follow")
    followers = _parse_count(user.get("follower_count"))
    if followers is None and isinstance(fb_obj, dict):
        followers = _parse_count(fb_obj.get("count"))
    following = _parse_count(user.get("following_count"))
    if following is None and isinstance(fl_obj, dict):
        following = _parse_count(fl_obj.get("count"))

    pic = str(user.get("profile_pic_url_hd") or user.get("profile_pic_url") or user.get("avatar_url") or "").strip() or None
    if pic and not pic.startswith(("https://", "http://")):
        pic = None

    uname = str(user.get("username") or username).strip().lower() or username
    full_name = str(user.get("full_name") or "").strip() or None
    return {
        "username": uname,
        "full_name": full_name,
        "is_private": is_priv,
        "is_verified": is_ver,
        "followers": followers,
        "following": following,
        "profile_pic_url": pic,
    }, "ok"


def _extract_meta_tags(body: str) -> dict[str, str]:
    def _find(name: str) -> str:
        pats = (
            rf'<meta[^>]+(?:property|name)=["\']{re.escape(name)}["\'][^>]+content=["\']([^"\']*)["\']',
            rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\']{re.escape(name)}["\']',
        )
        for pat in pats:
            m = re.search(pat, body, flags=re.IGNORECASE)
            if m:
                return html.unescape(m.group(1)).strip()
        return ""

    title_tag_m = re.search(r"<title[^>]*>(.*?)</title>", body, flags=re.IGNORECASE | re.DOTALL)
    html_title = html.unescape(title_tag_m.group(1)).strip() if title_tag_m else ""

    return {
        "og_title": _find("og:title") or _find("twitter:title"),
        "og_description": _find("og:description") or _find("twitter:description") or _find("description"),
        "og_image": _find("og:image") or _find("twitter:image"),
        "html_title": html_title,
    }


def _is_explicit_ig_api_json_404(status_code: int, body: str) -> bool:
    """
    Return True ONLY when `web_profile_info` returned HTTP 404 with a genuine Instagram JSON
    error object (NEVER HTML/Cloudflare/WAF/empty body, and NEVER a login/rate-limit payload).
    """
    if status_code != 404:
        return False
    stripped = (body or "").strip()
    if not stripped.startswith("{") or stripped.lstrip().startswith("<"):
        return False
    low = stripped[:4000].lower()
    if any(
        tok in low
        for tok in (
            "login_required",
            "require_login",
            "checkpoint_required",
            "challenge_required",
            "rate_limit",
            "please wait",
            "/accounts/login",
            "cloudflare",
            "access denied",
        )
    ):
        return False
    try:
        payload = json.loads(stripped)
    except Exception:
        return False
    if not isinstance(payload, dict) or not payload:
        return False
    if payload.get("require_login") is True or payload.get("spam") is True:
        return False
    has_ig_err_shape = bool(
        payload.get("status") == "fail"
        or payload.get("message")
        or payload.get("error")
        or ("data" in payload and payload.get("data") is None)
    )
    return has_ig_err_shape


def _classify_http_response(status_code: int, body: str, final_url: str, *, expect_json: bool = False) -> str:
    """
    Shared HTTP response classifier (fixes K3, K6, K7, K8).
    Returns a reason in REASON_ENUM.
    """
    if final_url and not _is_allowed_ig_host(final_url):
        return "blocked"

    parsed_final = urllib.parse.urlparse(final_url or "")
    final_path_low = (parsed_final.path or "").lower()
    if final_path_low.startswith("/accounts/login") or "/challenge/" in final_path_low:
        return "login_wall"

    if status_code == 429:
        return "rate_limited"

    # Check explicit JSON login_required / require_login markers without matching arbitrary HTML JS bundles
    stripped = (body or "").lstrip()
    is_json_like = stripped.startswith("{")
    if is_json_like:
        try:
            j = json.loads(stripped)
            if isinstance(j, dict):
                msg_low = str(j.get("message") or "").lower()
                if j.get("require_login") is True or msg_low in ("login_required", "checkpoint_required", "challenge_required"):
                    return "login_wall"
                if "rate_limit" in msg_low or j.get("spam") is True:
                    return "rate_limited"
        except Exception:
            if expect_json and status_code == 200:
                return "parse_error"

    if status_code in (401, 403):
        if is_json_like and ("login_required" in stripped.lower() or "require_login" in stripped.lower()):
            return "login_wall"
        return "blocked"

    if status_code == 404:
        low_head = stripped[:4000].lower()
        if any(
            tok in low_head
            for tok in (
                "login_required",
                "require_login",
                "rate_limit",
                "challenge_required",
                "checkpoint_required",
                "please wait",
                "/accounts/login",
                "cloudflare",
                "just a moment",
            )
        ):
            return "blocked"
        if expect_json and not _is_explicit_ig_api_json_404(status_code, body):
            # Non-JSON 404 on JSON API endpoint (e.g. HTML error shell / datacenter WAF) is NOT a valid not_found
            return "blocked"
        return "not_found"

    if status_code != 200:
        return "blocked" if status_code > 0 else "network_error"

    # On 200 HTML, check if Instagram served the standalone Login page instead of profile
    if not expect_json and not is_json_like:
        meta = _extract_meta_tags(body[:65536])
        t_low = (meta["html_title"] or "").lower()
        if (t_low.startswith("login • instagram") or t_low.startswith("đăng nhập • instagram")) and not meta["og_description"]:
            return "login_wall"

    return "ok"


def _fetch_ig_tier(
    curl_requests: Any,
    url: str,
    *,
    headers: dict[str, str],
    deadline: float,
    tier_cap: float,
    proxies: dict[str, str] | None,
    send_cookie: bool,
) -> tuple[int, str, str, str]:
    """
    Execute up to MAX_REDIRECTS hops strictly within _ALLOWED_REDIRECT_HOSTS and deadline.
    Returns (status_code, body, final_url, transport_or_guard_reason).
    """
    current_url = url
    cookie_val = _get_ig_cookie() if send_cookie else ""

    for hop in range(MAX_REDIRECTS + 1):
        if not _is_allowed_ig_host(current_url):
            return 0, "", current_url, "blocked"

        remaining = deadline - float(_now())
        if remaining <= MIN_REMAINING_FOR_TIER_SECONDS and hop == 0:
            return 0, "", current_url, "timeout"
        if remaining <= 0.05:
            return 0, "", current_url, "timeout"

        req_timeout = min(tier_cap, remaining)
        req_headers = dict(headers)
        # R4: Cookie is ONLY attached after verifying current_url host is *.instagram.com
        if cookie_val and _is_allowed_ig_host(current_url):
            req_headers["Cookie"] = cookie_val

        try:
            resp = curl_requests.request(
                "GET",
                current_url,
                headers=req_headers,
                timeout=req_timeout,
                impersonate="chrome",
                allow_redirects=False,
                proxies=proxies,
            )
        except Exception as exc:
            err_low = type(exc).__name__.lower() + " " + str(exc).lower()
            if "timeout" in err_low or "timed out" in err_low:
                return 0, "", current_url, "timeout"
            return 0, "", current_url, "network_error"

        status_code = int(getattr(resp, "status_code", 0) or 0)
        resp_url = str(getattr(resp, "url", "") or current_url)
        if resp_url and not _is_allowed_ig_host(resp_url):
            return status_code, "", resp_url, "blocked"

        resp_headers = getattr(resp, "headers", None) or {}
        try:
            cl_raw = resp_headers.get("content-length") or resp_headers.get("Content-Length")
            if cl_raw is not None and int(cl_raw) > MAX_BODY_BYTES:
                return status_code, "", resp_url, "parse_error"
        except (TypeError, ValueError):
            pass

        if status_code in (301, 302, 303, 307, 308):
            loc = ""
            try:
                loc = str(resp_headers.get("location") or resp_headers.get("Location") or "").strip()
            except Exception:
                loc = ""
            if not loc:
                return status_code, "", resp_url, "blocked"
            next_url = urllib.parse.urljoin(resp_url, loc)
            if not _is_allowed_ig_host(next_url):
                return status_code, "", next_url, "blocked"
            next_path = (urllib.parse.urlparse(next_url).path or "").lower()
            if next_path.startswith("/accounts/login") or "/challenge/" in next_path:
                return status_code, "", next_url, "login_wall"
            if hop >= MAX_REDIRECTS:
                return status_code, "", next_url, "blocked"
            current_url = next_url
            continue

        raw_content = getattr(resp, "content", None)
        if isinstance(raw_content, (bytes, bytearray)):
            if len(raw_content) > MAX_BODY_BYTES:
                return status_code, "", resp_url, "parse_error"
            body = bytes(raw_content).decode("utf-8", errors="replace")
        else:
            raw_text = getattr(resp, "text", "") or ""
            if not isinstance(raw_text, str):
                raw_text = str(raw_text)
            if len(raw_text.encode("utf-8", errors="replace")) > MAX_BODY_BYTES:
                return status_code, "", resp_url, "parse_error"
            body = raw_text

        return status_code, body, resp_url, ""

    return 0, "", current_url, "blocked"


def _parse_tier1_json(body: str, expected_username: str) -> tuple[dict[str, Any] | None, str]:
    try:
        payload = json.loads(body)
    except Exception:
        return None, "parse_error"

    if not isinstance(payload, dict):
        return None, "parse_error"

    user = payload.get("user")
    if not isinstance(user, dict):
        data_obj = payload.get("data")
        if isinstance(data_obj, dict):
            user = data_obj.get("user")

    if user is None:
        # Unauthenticated / datacenter `web_profile_info` frequently returns `{"data":{"user":null},"status":"ok"}`
        # even for real active accounts (e.g. qahn_gru). NEVER conclude `not_found` from `user: null`!
        return None, "parse_error"

    if not isinstance(user, dict):
        return None, "parse_error"

    is_priv = user.get("is_private")
    if type(is_priv) is not bool:
        return None, "parse_error"

    is_ver = user.get("is_verified")
    if type(is_ver) is not bool:
        is_ver = False

    fb_obj = user.get("edge_followed_by")
    fl_obj = user.get("edge_follow")
    followers = _parse_count(fb_obj.get("count")) if isinstance(fb_obj, dict) else _parse_count(user.get("follower_count"))
    following = _parse_count(fl_obj.get("count")) if isinstance(fl_obj, dict) else _parse_count(user.get("following_count"))

    pic = str(user.get("profile_pic_url_hd") or user.get("profile_pic_url") or "").strip() or None
    if pic and not pic.startswith(("https://", "http://")):
        pic = None

    uname = str(user.get("username") or expected_username).strip().lower() or expected_username
    full_name = str(user.get("full_name") or "").strip() or None

    return {
        "username": uname,
        "full_name": full_name,
        "is_private": is_priv,
        "is_verified": is_ver,
        "followers": followers,
        "following": following,
        "profile_pic_url": pic,
    }, "ok"


def _extract_scoped_is_private(text: str, username: str) -> bool | None:
    """
    Extract explicit JSON boolean `is_private` without guessing (K1, K2).
    Prefers matches near `"username":"<username>"`; rejects ambiguous conflicting booleans.
    """
    u_esc = re.escape(username)
    scoped_patterns = (
        rf'"username"\s*:\s*"{u_esc}"[^{{}}]{{0,800}}?"is_private"\s*:\s*(true|false)\b',
        rf'"is_private"\s*:\s*(true|false)\b[^{{}}]{{0,800}}?"username"\s*:\s*"{u_esc}"',
    )
    for pat in scoped_patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            return m.group(1).lower() == "true"

    all_matches = {m.group(1).lower() for m in re.finditer(r'"is_private"\s*:\s*(true|false)\b', text, flags=re.IGNORECASE)}
    if len(all_matches) == 1:
        only_val = next(iter(all_matches))
        return only_val == "true"
    return None


def _parse_embed_html(body: str, username: str) -> tuple[dict[str, Any] | None, str, bool]:
    """
    Parse `/<u>/embed/` HTML (fixes K1 & K2 + handles escaped `contextJSON` & visible embed DOM).
    Returns `(parsed_dict_or_none, reason, confirmed_missing)`.
    - NEVER infers `is_private=False` from `EmbeddedMedia` / `"View this profile"` (K1).
    - NEVER scans `<script>` tags for free-text `"this account is private"` (K2).
    """
    if not body:
        return None, "parse_error", False

    candidate_blobs = [body]
    # Decode escaped `contextJSON` string literal if present in Instagram embed page
    for ctx_m in re.finditer(r'"contextJSON"\s*:\s*("(?:\\.|[^"\\])*")', body):
        try:
            decoded_ctx = json.loads(ctx_m.group(1))
            if isinstance(decoded_ctx, str):
                candidate_blobs.insert(0, decoded_ctx)
        except Exception:
            pass

    is_priv: bool | None = None
    followers: int | None = None
    following: int | None = None
    full_name: str | None = None
    is_ver: bool | None = None
    pic: str | None = None
    has_json_username = False
    u_esc = re.escape(username)

    for blob in candidate_blobs:
        if not has_json_username and re.search(rf'"username"\s*:\s*"{u_esc}"', blob, flags=re.IGNORECASE):
            has_json_username = True
        if is_priv is None:
            is_priv = _extract_scoped_is_private(blob, username)
        if followers is None:
            fm = re.search(r'"(?:followers_count|follower_count)"\s*:\s*(\d+)\b', blob)
            if not fm:
                fm = re.search(r'"edge_followed_by"\s*:\s*\{\s*"count"\s*:\s*(\d+)\b', blob)
            if fm:
                followers = _parse_count(int(fm.group(1)))
        if following is None:
            flm = re.search(r'"following_count"\s*:\s*(\d+)\b', blob)
            if not flm:
                flm = re.search(r'"edge_follow"\s*:\s*\{\s*"count"\s*:\s*(\d+)\b', blob)
            if flm:
                following = _parse_count(int(flm.group(1)))
        if is_ver is None:
            vm = re.search(r'"is_verified"\s*:\s*(true|false)\b', blob, flags=re.IGNORECASE)
            if vm:
                is_ver = vm.group(1).lower() == "true"
        if full_name is None:
            nm = re.search(r'"full_name"\s*:\s*("(?:\\.|[^"\\])*")', blob)
            if nm:
                try:
                    parsed_nm = json.loads(nm.group(1))
                    if isinstance(parsed_nm, str) and parsed_nm.strip():
                        full_name = parsed_nm.strip()
                except Exception:
                    pass
        if pic is None:
            pm = re.search(r'"(?:profile_pic_url_hd|profile_pic_url)"\s*:\s*("(?:\\.|[^"\\])*")', blob)
            if pm:
                try:
                    parsed_pic = json.loads(pm.group(1))
                    if isinstance(parsed_pic, str) and parsed_pic.startswith(("https://", "http://")):
                        pic = parsed_pic
                except Exception:
                    pass

    meta = _extract_meta_tags(body)
    if not full_name and meta["og_title"]:
        cleaned_title = re.sub(r"\s*\(@[^)]+\).*$", "", meta["og_title"]).strip()
        if cleaned_title and cleaned_title.lower() not in ("instagram", username):
            full_name = cleaned_title
    if not pic and meta["og_image"] and meta["og_image"].startswith(("https://", "http://")):
        if not any(tok in meta["og_image"].lower() for tok in ("/rsrc.php", "static.cdninstagram.com/rsrc", "favicon")):
            pic = meta["og_image"]

    # Check visible DOM text ONLY after stripping all <script> and <style> blocks (fixes K2)
    stripped_dom = _SCRIPT_STYLE_RE.sub(" ", body)
    visible_only = _HTML_TAG_RE.sub(" ", stripped_dom)
    vis_norm = re.sub(r"\s+", " ", html.unescape(visible_only)).strip()
    vis_low = vis_norm.lower()

    is_broken_embed = bool(
        re.search(r'class=["\'][^"\']*(?:EmbedIsBroken|ebm_broken_link)[^"\']*["\']', stripped_dom, flags=re.IGNORECASE)
        or "ebm_broken_link" in body.lower()
        or "sorry, this page isn't available" in vis_low
        or "the link you followed may be broken" in vis_low
        or "trang này hiện không khả dụng" in vis_low
        or "liên kết bạn theo dõi có thể bị hỏng" in vis_low
    )

    if is_priv is None:
        if "this account is private" in vis_low or "tài khoản này ở chế độ riêng tư" in vis_low:
            is_priv = True

    if followers is None:
        dom_flw = re.search(
            r"([0-9][0-9.,\s]*?(?:\s*(?:K|M|B|Tr|Triệu|Trieu|N|Nghìn|Nghin|Tỷ|Ty))?)\s*(?:followers|người theo dõi)\b",
            vis_norm,
            flags=re.IGNORECASE,
        )
        if dom_flw:
            followers = _parse_count(dom_flw.group(1))

    if following is None:
        dom_flg = re.search(
            r"([0-9][0-9.,\s]*?(?:\s*(?:K|M|B|Tr|Triệu|Trieu|N|Nghìn|Nghin|Tỷ|Ty))?)\s*(?:following|đang theo dõi)\b",
            vis_norm,
            flags=re.IGNORECASE,
        )
        if dom_flg:
            following = _parse_count(dom_flg.group(1))

    has_dom_username = bool(
        not is_broken_embed
        and (
            re.search(rf'class=["\'][^"\']*UsernameText[^"\']*["\'][^>]*>\s*@?{u_esc}\s*<', stripped_dom, flags=re.IGNORECASE)
            or re.search(rf"(?:^|\s)@{u_esc}(?:\s|$|[•·|)])", vis_norm, flags=re.IGNORECASE)
        )
    )

    if type(is_priv) is bool:
        return {
            "status": "private" if is_priv else "public",
            "username": username,
            "full_name": full_name,
            "is_private": is_priv,
            "is_verified": bool(is_ver) if is_ver is not None else False,
            "followers": followers,
            "following": following,
            "profile_pic_url": pic,
        }, "ok", False

    # K1: If embed rendered user identity/stats/name without explicit is_private, return privacy_unverified (NEVER public, NEVER not_found!)
    if not is_broken_embed and (
        followers is not None
        or following is not None
        or full_name is not None
        or pic is not None
        or has_json_username
        or has_dom_username
    ):
        return {
            "status": "privacy_unverified",
            "username": username,
            "full_name": full_name,
            "is_private": None,
            "is_verified": bool(is_ver) if is_ver is not None else False,
            "followers": followers,
            "following": following,
            "profile_pic_url": pic,
        }, "ok", False

    if is_broken_embed:
        return None, "not_found", True

    return None, "parse_error", False


def _parse_tier3_meta_html(body: str, username: str) -> tuple[dict[str, Any] | None, str, bool]:
    """
    Parse main profile HTML `<meta>` tags (`og:title` / `og:description` / `description`).
    Returns `(parsed_dict_or_none, reason, confirmed_missing)`.
    Tier 3 alone NEVER concludes `public` or `private` -> always `privacy_unverified` (R1).
    """
    if not body:
        return None, "parse_error", False

    head_slice = body[:120_000]
    meta = _extract_meta_tags(head_slice)
    desc = meta["og_description"]
    title = meta["og_title"] or meta["html_title"]
    combined = f"{desc} | {title}".strip(" |")

    stripped_dom = _SCRIPT_STYLE_RE.sub(" ", head_slice)
    vis_low = re.sub(r"\s+", " ", html.unescape(_HTML_TAG_RE.sub(" ", stripped_dom))).strip().lower()
    t_low_all = (title or "").lower()
    is_missing_page = bool(
        "page not found" in t_low_all
        or "không tìm thấy trang" in t_low_all
        or "sorry, this page isn't available" in vis_low
        or "the link you followed may be broken" in vis_low
        or "trang này hiện không khả dụng" in vis_low
    )

    if not combined:
        return (None, "not_found", True) if is_missing_page else (None, "parse_error", False)

    flw_m = re.search(
        r"([0-9][0-9.,\s]*?(?:\s*(?:K|M|B|Tr|Triệu|Trieu|N|Nghìn|Nghin|Tỷ|Ty))?)\s*(?:Followers|Người theo dõi)\b",
        combined,
        flags=re.IGNORECASE,
    )
    flg_m = re.search(
        r"([0-9][0-9.,\s]*?(?:\s*(?:K|M|B|Tr|Triệu|Trieu|N|Nghìn|Nghin|Tỷ|Ty))?)\s*(?:Following|Đang theo dõi)\b",
        combined,
        flags=re.IGNORECASE,
    )
    followers = _parse_count(flw_m.group(1)) if flw_m else None
    following = _parse_count(flg_m.group(1)) if flg_m else None

    full_name: str | None = None
    has_handle_in_meta = bool(re.search(rf"\(@{re.escape(username)}\)", combined, flags=re.IGNORECASE))
    if meta["og_title"]:
        t_low = meta["og_title"].lower()
        if not any(g in t_low for g in ("login", "log in", "đăng nhập", "sign up", "page not found")) and t_low != "instagram":
            m_name = re.match(r"^(.+?)\s*\(@[A-Za-z0-9._]+\)", meta["og_title"])
            if m_name:
                cand = m_name.group(1).strip()
                if cand and cand.lower() != "instagram":
                    full_name = cand

    pic = meta["og_image"] if meta["og_image"].startswith(("https://", "http://")) else None
    if pic and any(tok in pic.lower() for tok in ("/rsrc.php", "static.cdninstagram.com/rsrc", "favicon")):
        pic = None

    if followers is None and following is None and full_name is None and not has_handle_in_meta:
        return (None, "not_found", True) if is_missing_page else (None, "parse_error", False)

    return {
        "status": "privacy_unverified",
        "username": username,
        "full_name": full_name,
        "is_private": None,
        "is_verified": False,
        "followers": followers,
        "following": following,
        "profile_pic_url": pic,
    }, "ok", False


def _build_contract_result(
    *,
    ok: bool,
    kind: str,
    status: str,
    tier: int | None,
    username: str | None,
    full_name: str | None = None,
    is_private: bool | None = None,
    is_verified: bool = False,
    followers: int | None = None,
    following: int | None = None,
    profile_pic_url: str | None = None,
    badge: str = "",
    badge_color: str = "amber",
    warning: str = "",
    can_order: bool = True,
    cached: bool = False,
    message: str = "",
    normalized_url: str = "",
    reason: str = "ok",
    lookup_status: str | None = None,
) -> dict[str, Any]:
    safe_reason = reason if reason in REASON_ENUM else "blocked"
    if lookup_status is None:
        if status in ("public", "private", "privacy_unverified", "content_link"):
            lookup_status = "found"
        elif status == "not_found":
            lookup_status = "not_found"
        elif status == "invalid_url":
            lookup_status = "invalid_url"
        else:
            lookup_status = "rate_limited"
    return {
        "ok": bool(ok),
        "platform": "instagram",
        "kind": kind,
        "status": status,
        "lookup_status": lookup_status,
        "tier": tier,
        "username": username,
        "full_name": full_name,
        "fullName": full_name,
        "is_private": is_private,
        "isPrivate": is_private,
        "is_verified": bool(is_verified),
        "followers": followers,
        "followerCount": followers,
        "following": following,
        "followingCount": following,
        "profile_pic_url": profile_pic_url,
        "avatarUrl": profile_pic_url,
        "badge": badge,
        "badge_color": badge_color,
        "warning": warning,
        "can_order": bool(can_order),
        "cached": bool(cached),
        "message": message,
        "normalized_url": normalized_url,
        "reason": safe_reason,
    }


def _decorate_profile_result(
    *,
    status: str,
    tier: int | None,
    username: str,
    normalized_url: str,
    reason: str,
    full_name: str | None = None,
    is_private: bool | None = None,
    is_verified: bool = False,
    followers: int | None = None,
    following: int | None = None,
    profile_pic_url: str | None = None,
    cached: bool = False,
) -> dict[str, Any]:
    if status == "public":
        return _build_contract_result(
            ok=True,
            kind="profile",
            status="public",
            tier=tier,
            username=username,
            full_name=full_name,
            is_private=False,
            is_verified=is_verified,
            followers=followers,
            following=following,
            profile_pic_url=profile_pic_url,
            badge="Công khai (Public)",
            badge_color="green",
            warning="",
            can_order=True,
            cached=cached,
            message="Tài khoản Instagram đang ở chế độ Công khai (Public) — sẵn sàng đặt đơn.",
            normalized_url=normalized_url,
            reason="ok",
        )

    if status == "private":
        warn = "Vui lòng mở Công khai tài khoản trước khi đặt đơn (không hoàn tiền nếu để Riêng tư)"
        return _build_contract_result(
            ok=True,
            kind="profile",
            status="private",
            lookup_status="found",
            tier=tier,
            username=username,
            full_name=full_name,
            is_private=True,
            is_verified=is_verified,
            followers=followers,
            following=following,
            profile_pic_url=profile_pic_url,
            badge="Tài khoản Riêng tư (Private)",
            badge_color="red",
            warning=warn,
            can_order=False,
            cached=cached,
            message=warn,
            normalized_url=normalized_url,
            reason="ok",
        )

    if status == "not_found":
        warn = "Không tìm thấy tài khoản Instagram này — vui lòng kiểm tra lại username hoặc đường dẫn."
        return _build_contract_result(
            ok=True,
            kind="profile",
            status="not_found",
            tier=tier,
            username=username,
            is_private=None,
            badge="Không tìm thấy",
            badge_color="red",
            warning=warn,
            can_order=True,
            cached=cached,
            message=warn,
            normalized_url=normalized_url,
            reason="not_found",
        )

    if status == "privacy_unverified":
        warn = "Chưa xác minh được chế độ Công khai/Riêng tư — vui lòng tự kiểm tra tài khoản đã bật Công khai trước khi đặt đơn."
        return _build_contract_result(
            ok=True,
            kind="profile",
            status="privacy_unverified",
            tier=tier,
            username=username,
            full_name=full_name,
            is_private=None,
            is_verified=is_verified,
            followers=followers,
            following=following,
            profile_pic_url=profile_pic_url,
            badge="Chưa xác minh riêng tư",
            badge_color="amber",
            warning=warn,
            can_order=True,
            cached=cached,
            message=warn,
            normalized_url=normalized_url,
            reason="ok" if reason == "ok" else reason,
        )

    # Default: rate_limited / unverified (never blocks ordering, never falsely claims not_found)
    eff_status = "unverified" if status == "unverified" else "rate_limited"
    warn = "Instagram đang tạm giới hạn kiểm tra tự động — bạn vẫn có thể đặt đơn nếu chắc chắn đúng link và tài khoản đã mở Công khai"
    return _build_contract_result(
        ok=True,
        kind="profile",
        status=eff_status,
        lookup_status="rate_limited",
        tier=None,
        username=username,
        full_name=full_name,
        is_private=None,
        is_verified=is_verified,
        followers=followers,
        following=following,
        profile_pic_url=profile_pic_url,
        badge="Tạm giới hạn kiểm tra tự động",
        badge_color="amber",
        warning=warn,
        can_order=True,
        cached=cached,
        message=warn,
        normalized_url=normalized_url,
        reason=reason if reason in REASON_ENUM and reason != "ok" else "blocked",
    )


def _log_scan(username: str, result: dict[str, Any], start_ts: float, tier_trace: list[str] | None = None) -> None:
    elapsed_ms = max(0, int(round((float(_now()) - start_ts) * 1000)))
    trace_str = ",".join(tier_trace) if tier_trace else ("cache_hit" if result.get("cached") else "none")
    logger.info(
        "ig_scan username=%s status=%s tier=%s reason=%s trace=%s ms=%d cached=%s",
        username,
        result.get("status"),
        result.get("tier"),
        result.get("reason"),
        trace_str,
        elapsed_ms,
        bool(result.get("cached")),
    )


def check_instagram_profile(
    raw_url: Any,
    *,
    use_cache: bool = True,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """
    Validate & inspect an Instagram URL across 3+ fallback tiers within <= 6.0s total budget.
    Strict `not_found` rule: ONLY returns `not_found` when `web_profile_info` returns HTTP 404
    with an explicit Instagram JSON error AND `/embed/` AND main profile HTML both confirm absence.
    Never raises uncaught exceptions; always returns whitelisted contract dict.
    """
    start_ts = float(_now())
    parsed = parse_instagram_url(raw_url)
    kind = parsed["kind"]
    norm_url = parsed["normalized_url"]

    if not parsed["valid"]:
        msg = (
            "Liên kết Story Instagram tạm không hỗ trợ kiểm tra trang cá nhân — vui lòng dán link trang cá nhân hoặc bài viết/Reels."
            if kind == "story"
            else "Đường dẫn Instagram không hợp lệ — vui lòng kiểm tra lại link trước khi đặt đơn."
        )
        return _build_contract_result(
            ok=False,
            kind=kind,
            status="invalid_url",
            tier=None,
            username=parsed["username"],
            is_private=None,
            badge="Link không hợp lệ",
            badge_color="red",
            warning=msg,
            can_order=False,
            cached=False,
            message=msg,
            normalized_url=norm_url,
            reason="parse_error",
        )

    if kind in ("post", "reel", "tv"):
        kind_labels = {
            "post": "Bài viết Instagram",
            "reel": "Reels Instagram",
            "tv": "Video IGTV Instagram",
        }
        label = kind_labels.get(kind, "Bài viết Instagram")
        return _build_contract_result(
            ok=True,
            kind=kind,
            status="content_link",
            tier=None,
            username=parsed["owner_username"],
            is_private=None,
            badge=label,
            badge_color="blue",
            warning="",
            can_order=True,
            cached=False,
            message=f"Đã nhận diện {label} hợp lệ — hãy đảm bảo bài đăng ở chế độ Công khai trước khi đặt đơn.",
            normalized_url=norm_url,
            reason="ok",
        )

    username = str(parsed["username"] or "").lower()
    if not _is_valid_username(username):
        return _build_contract_result(
            ok=False,
            kind="invalid",
            status="invalid_url",
            tier=None,
            username=None,
            is_private=None,
            badge="Link không hợp lệ",
            badge_color="red",
            warning="Username Instagram không hợp lệ.",
            can_order=False,
            cached=False,
            message="Username Instagram không hợp lệ.",
            normalized_url="",
            reason="parse_error",
        )

    if force_refresh:
        with _CACHE_LOCK:
            _CACHE.pop(username, None)
    elif use_cache:
        hit = _cache_get(username)
        if hit is not None:
            _log_scan(username, hit, start_ts)
            return hit

    try:
        from curl_cffi import requests as curl_requests
    except Exception:
        fallback = _decorate_profile_result(
            status="unverified",
            tier=None,
            username=username,
            normalized_url=norm_url,
            reason="missing_curl_cffi",
        )
        _log_scan(username, fallback, start_ts, ["nocurl"])
        return fallback

    deadline = start_ts + TOTAL_BUDGET_SECONDS
    proxies = _get_proxy_dict()
    last_reason = "blocked"
    safe_u = urllib.parse.quote(username, safe="")
    tier_trace: list[str] = []

    t1_json_404 = False
    t2_confirmed_missing = False
    t3_confirmed_missing = False
    embed_partial: dict[str, Any] | None = None
    t3_partial: dict[str, Any] | None = None

    tier1_headers = {
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "X-IG-App-ID": IG_APP_ID,
        "X-ASBD-ID": "129477",
        "X-IG-WWW-Claim": "0",
        "X-Requested-With": "XMLHttpRequest",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
        "Referer": f"https://{IG_WEB_HOST}/{safe_u}/",
    }

    def _run_tier1_endpoint(label: str, t1_url: str, t1_cap: float) -> dict[str, Any] | None:
        nonlocal last_reason, t1_json_404
        if deadline - float(_now()) <= MIN_REMAINING_FOR_TIER_SECONDS:
            if last_reason == "blocked":
                last_reason = "timeout"
            tier_trace.append(f"{label}:skip_budget")
            return None

        code, body, final_u, transport_err = _fetch_ig_tier(
            curl_requests,
            t1_url,
            headers=tier1_headers,
            deadline=deadline,
            tier_cap=t1_cap,
            proxies=proxies,
            send_cookie=True,
        )
        if transport_err:
            last_reason = transport_err
            tier_trace.append(f"{label}:err_{transport_err}")
            return None

        if _is_explicit_ig_api_json_404(code, body):
            # Record Tier-1 JSON 404 candidate; MUST cross-check /embed/ and main HTML before concluding not_found!
            t1_json_404 = True
            last_reason = "not_found"
            tier_trace.append(f"{label}:404_json")
            return None

        cls_reason = _classify_http_response(code, body, final_u, expect_json=True)
        if cls_reason != "ok":
            last_reason = "blocked" if cls_reason == "not_found" else cls_reason
            tier_trace.append(f"{label}:{code}_{last_reason}")
            return None

        parsed_t1, p_reason = _parse_tier1_json(body, username)
        if parsed_t1 is not None:
            tier_trace.append(f"{label}:200_ok")
            return parsed_t1

        last_reason = p_reason
        tier_trace.append(f"{label}:200_{p_reason}")
        return None

    # ------------------------------------------------------------------
    # STEP 0 (Tier 1 Optional): RapidAPI Scraper Adapter when RAPIDAPI_KEY is configured
    # ------------------------------------------------------------------
    rapid_key, rapid_host = _get_rapidapi_config()
    if rapid_key:
        r_data, r_reason = _fetch_rapidapi_profile(
            curl_requests,
            username,
            rapidapi_key=rapid_key,
            rapidapi_host=rapid_host,
            deadline=deadline,
        )
        if r_data is not None:
            tier_trace.append("t0_rapidapi:200_ok")
            st = (
                "private"
                if r_data["is_private"] is True
                else ("public" if r_data["is_private"] is False else "privacy_unverified")
            )
            res = _decorate_profile_result(
                status=st,
                tier=1,
                username=r_data["username"],
                normalized_url=norm_url,
                reason="ok",
                full_name=r_data["full_name"],
                is_private=r_data["is_private"],
                is_verified=r_data["is_verified"],
                followers=r_data["followers"],
                following=r_data["following"],
                profile_pic_url=r_data["profile_pic_url"],
            )
            if use_cache:
                _cache_set(username, res, is_positive=(st in ("public", "private")))
            _log_scan(username, res, start_ts, tier_trace)
            return res
        tier_trace.append(f"t0_rapidapi:{r_reason}")

    # ------------------------------------------------------------------
    # STEP 1 (Tier 2a): `www.instagram.com` web_profile_info JSON API
    # ------------------------------------------------------------------
    t1_www_data = _run_tier1_endpoint(
        "t1_www",
        f"https://{IG_WEB_HOST}/api/v1/users/web_profile_info/?username={safe_u}",
        TIER2_API_TIMEOUT_SECONDS,
    )
    if t1_www_data is not None:
        st = "private" if t1_www_data["is_private"] else "public"
        res = _decorate_profile_result(
            status=st,
            tier=1,
            username=t1_www_data["username"],
            normalized_url=norm_url,
            reason="ok",
            full_name=t1_www_data["full_name"],
            is_private=t1_www_data["is_private"],
            is_verified=t1_www_data["is_verified"],
            followers=t1_www_data["followers"],
            following=t1_www_data["following"],
            profile_pic_url=t1_www_data["profile_pic_url"],
        )
        if use_cache:
            _cache_set(username, res, is_positive=True)
        _log_scan(username, res, start_ts, tier_trace)
        return res

    # ------------------------------------------------------------------
    # STEP 2: Tier 2 Public iframe `/<u>/embed/`
    # ------------------------------------------------------------------
    if deadline - float(_now()) > MIN_REMAINING_FOR_TIER_SECONDS:
        t2_url = f"https://{IG_WEB_HOST}/{safe_u}/embed/"
        t2_headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Sec-Fetch-Dest": "iframe",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "cross-site",
            "Referer": f"https://{IG_WEB_HOST}/",
        }
        code, body, final_u, transport_err = _fetch_ig_tier(
            curl_requests,
            t2_url,
            headers=t2_headers,
            deadline=deadline,
            tier_cap=TIER3_EMBED_TIMEOUT_SECONDS,
            proxies=proxies,
            send_cookie=False,
        )
        if transport_err:
            last_reason = transport_err
            tier_trace.append(f"t2_embed:err_{transport_err}")
        else:
            cls_reason = _classify_http_response(code, body, final_u, expect_json=False)
            if cls_reason == "not_found":
                t2_confirmed_missing = True
                tier_trace.append("t2_embed:404")
            elif cls_reason != "ok":
                last_reason = cls_reason
                tier_trace.append(f"t2_embed:{code}_{cls_reason}")
            else:
                parsed_t2, p2_reason, emb_missing = _parse_embed_html(body, username)
                if emb_missing:
                    t2_confirmed_missing = True
                    tier_trace.append("t2_embed:200_broken")
                elif parsed_t2 is not None:
                    if parsed_t2["status"] in ("public", "private"):
                        tier_trace.append(f"t2_embed:200_{parsed_t2['status']}")
                        res = _decorate_profile_result(
                            status=parsed_t2["status"],
                            tier=2,
                            username=username,
                            normalized_url=norm_url,
                            reason="ok",
                            full_name=parsed_t2["full_name"],
                            is_private=parsed_t2["is_private"],
                            is_verified=parsed_t2["is_verified"],
                            followers=parsed_t2["followers"],
                            following=parsed_t2["following"],
                            profile_pic_url=parsed_t2["profile_pic_url"],
                        )
                        if use_cache:
                            _cache_set(username, res, is_positive=True)
                        _log_scan(username, res, start_ts, tier_trace)
                        return res
                    embed_partial = parsed_t2
                    tier_trace.append("t2_embed:200_partial")
                else:
                    last_reason = p2_reason
                    tier_trace.append(f"t2_embed:200_{p2_reason}")

    # ------------------------------------------------------------------
    # STEP 3: Tier 3 Profile HTML `<meta property="og:...">`
    # ------------------------------------------------------------------
    if deadline - float(_now()) > MIN_REMAINING_FOR_TIER_SECONDS:
        t3_url = f"https://{IG_WEB_HOST}/{safe_u}/"
        t3_headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Upgrade-Insecure-Requests": "1",
        }
        code, body, final_u, transport_err = _fetch_ig_tier(
            curl_requests,
            t3_url,
            headers=t3_headers,
            deadline=deadline,
            tier_cap=TIER4_OG_TIMEOUT_SECONDS,
            proxies=proxies,
            send_cookie=True,
        )
        if transport_err:
            last_reason = transport_err
            tier_trace.append(f"t3_html:err_{transport_err}")
        else:
            cls_reason = _classify_http_response(code, body, final_u, expect_json=False)
            if cls_reason == "not_found":
                t3_confirmed_missing = True
                tier_trace.append("t3_html:404")
            elif cls_reason != "ok":
                last_reason = cls_reason
                tier_trace.append(f"t3_html:{code}_{cls_reason}")
            else:
                parsed_t3, p3_reason, html_missing = _parse_tier3_meta_html(body, username)
                if html_missing:
                    t3_confirmed_missing = True
                    tier_trace.append("t3_html:200_missing")
                elif parsed_t3 is not None:
                    t3_partial = parsed_t3
                    tier_trace.append("t3_html:200_meta")
                else:
                    last_reason = p3_reason
                    tier_trace.append(f"t3_html:200_{p3_reason}")

    # ------------------------------------------------------------------
    # STEP 3b (Tier 4): Link-Preview OG Crawler fallback (`facebookexternalhit/1.1` -> `TelegramBot`)
    # ------------------------------------------------------------------
    if (
        t3_partial is None
        and not t3_confirmed_missing
        and last_reason != "timeout"
        and deadline - float(_now()) > MIN_REMAINING_FOR_TIER_SECONDS
    ):
        t3b_url = f"https://{IG_WEB_HOST}/{safe_u}/"
        for crawler_tag, crawler_ua in (
            ("t3_og_fb", "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)"),
            ("t3_og_tg", "TelegramBot (like TwitterBot)"),
        ):
            if t3_partial is not None or deadline - float(_now()) <= MIN_REMAINING_FOR_TIER_SECONDS:
                break
            t3b_headers = {
                "User-Agent": crawler_ua,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
            }
            code, body, final_u, transport_err = _fetch_ig_tier(
                curl_requests,
                t3b_url,
                headers=t3b_headers,
                deadline=deadline,
                tier_cap=1.0,
                proxies=proxies,
                send_cookie=False,
            )
            if transport_err:
                tier_trace.append(f"{crawler_tag}:err_{transport_err}")
                continue
            cls_reason = _classify_http_response(code, body, final_u, expect_json=False)
            if cls_reason == "ok":
                parsed_t3b, _, html_missing_b = _parse_tier3_meta_html(body, username)
                if parsed_t3b is not None:
                    t3_partial = parsed_t3b
                    tier_trace.append(f"{crawler_tag}:200_meta")
                    break
                if html_missing_b:
                    t3_confirmed_missing = True
                    tier_trace.append(f"{crawler_tag}:200_missing")
                    break
                tier_trace.append(f"{crawler_tag}:200_empty")
            else:
                tier_trace.append(f"{crawler_tag}:{code}_{cls_reason}")

    # ------------------------------------------------------------------
    # STEP 4 (Tier 2b): `i.instagram.com` fallback (unless all 3 tiers already confirmed 404)
    # ------------------------------------------------------------------
    if not (t1_json_404 and t2_confirmed_missing and t3_confirmed_missing):
        t1_i_data = _run_tier1_endpoint(
            "t1_i",
            f"https://{IG_API_HOST}/api/v1/users/web_profile_info/?username={safe_u}",
            TIER2_API_TIMEOUT_SECONDS,
        )
        if t1_i_data is not None:
            st = "private" if t1_i_data["is_private"] else "public"
            merged_name = t1_i_data["full_name"] or (t3_partial and t3_partial["full_name"]) or (embed_partial and embed_partial["full_name"])
            merged_flw = (
                t1_i_data["followers"]
                if t1_i_data["followers"] is not None
                else ((t3_partial and t3_partial["followers"]) if (t3_partial and t3_partial["followers"] is not None) else (embed_partial and embed_partial["followers"]))
            )
            merged_flg = (
                t1_i_data["following"]
                if t1_i_data["following"] is not None
                else ((t3_partial and t3_partial["following"]) if (t3_partial and t3_partial["following"] is not None) else (embed_partial and embed_partial["following"]))
            )
            merged_pic = t1_i_data["profile_pic_url"] or (t3_partial and t3_partial["profile_pic_url"]) or (embed_partial and embed_partial["profile_pic_url"])
            res = _decorate_profile_result(
                status=st,
                tier=1,
                username=t1_i_data["username"],
                normalized_url=norm_url,
                reason="ok",
                full_name=merged_name,
                is_private=t1_i_data["is_private"],
                is_verified=bool(t1_i_data["is_verified"] or (embed_partial and embed_partial["is_verified"])),
                followers=merged_flw,
                following=merged_flg,
                profile_pic_url=merged_pic,
            )
            if use_cache:
                _cache_set(username, res, is_positive=True)
            _log_scan(username, res, start_ts, tier_trace)
            return res

    # ------------------------------------------------------------------
    # FINAL RESOLUTION: Partial Profile -> Cross-Verified 404 -> Safe Unverified
    # ------------------------------------------------------------------
    if t3_partial is not None or embed_partial is not None:
        primary_tier = 2 if embed_partial is not None else 3
        res = _decorate_profile_result(
            status="privacy_unverified",
            tier=primary_tier,
            username=username,
            normalized_url=norm_url,
            reason="ok",
            full_name=(embed_partial and embed_partial["full_name"]) or (t3_partial and t3_partial["full_name"]),
            is_private=None,
            is_verified=bool(embed_partial and embed_partial["is_verified"]),
            followers=(
                embed_partial["followers"]
                if (embed_partial and embed_partial["followers"] is not None)
                else (t3_partial and t3_partial["followers"])
            ),
            following=(
                embed_partial["following"]
                if (embed_partial and embed_partial["following"] is not None)
                else (t3_partial and t3_partial["following"])
            ),
            profile_pic_url=(embed_partial and embed_partial["profile_pic_url"]) or (t3_partial and t3_partial["profile_pic_url"]),
        )
        if use_cache:
            _cache_set(username, res, is_positive=False)
        _log_scan(username, res, start_ts, tier_trace)
        return res

    # Strict 100% cross-verified `not_found`: requires explicit JSON 404 from `web_profile_info`
    # AND both `/embed/` and main HTML confirming absence (no login wall / 401 / 403 / 429 / WAF).
    if t1_json_404 and t2_confirmed_missing and t3_confirmed_missing:
        res = _decorate_profile_result(
            status="not_found",
            tier=1,
            username=username,
            normalized_url=norm_url,
            reason="not_found",
        )
        if use_cache:
            # Never cache `not_found` with long positive TTL
            _cache_set(username, res, is_positive=False)
        _log_scan(username, res, start_ts, tier_trace)
        return res

    safe_reason = last_reason if last_reason in REASON_ENUM and last_reason not in ("ok", "not_found") else "blocked"
    fallback_res = _decorate_profile_result(
        status="unverified",
        tier=None,
        username=username,
        normalized_url=norm_url,
        reason=safe_reason,
    )
    if use_cache and safe_reason not in ("timeout", "network_error", "missing_curl_cffi"):
        _cache_set(username, fallback_res, is_positive=False)
    _log_scan(username, fallback_res, start_ts, tier_trace)
    return fallback_res
