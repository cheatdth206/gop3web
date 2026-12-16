from __future__ import annotations

import html
import os
import re
import threading
import time
import urllib.parse
from collections import OrderedDict
from dataclasses import asdict, dataclass
from typing import Callable


IG_DEADLINE_SECONDS = 6.0
IG_TIER1_TIMEOUT_SECONDS = 2.5
IG_TIER2_TIMEOUT_SECONDS = 2.0
IG_TIER3_TIMEOUT_SECONDS = 1.5
IG_BODY_LIMIT = 1_500_000

_SYSTEM_PATHS = {
    "p", "reel", "reels", "stories", "explore", "accounts", "tv",
    "direct", "about", "legal", "developer", "directory", "web",
    "challenge", "emails", "session", "oauth", "static", "graphql",
    "api", "share", "s", "privacy", "terms",
}
_USERNAME_RE = re.compile(r"^[a-z0-9._]{1,30}$")


@dataclass
class IgScanResult:
    status: str
    reason: str
    source_tier: int | None
    username: str | None
    full_name: str | None = None
    followers: int | None = None
    following: int | None = None
    is_verified: bool | None = None
    cached: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def parse_instagram_url(raw: str) -> dict:
    text = str(raw or "").strip()
    if not text:
        return {"kind": "unsupported", "username": None, "shortcode": None}

    text = text.replace("\r", "").replace("\n", "").strip()
    if not re.match(r"(?i)^https?://", text):
        text = "https://" + text
    try:
        parsed = urllib.parse.urlparse(text)
    except Exception:
        return {"kind": "unsupported", "username": None, "shortcode": None}

    host = (parsed.hostname or "").lower()
    if host not in ("instagram.com", "www.instagram.com", "m.instagram.com", "i.instagram.com"):
        return {"kind": "unsupported", "username": None, "shortcode": None}
    if parsed.username or parsed.password:
        return {"kind": "unsupported", "username": None, "shortcode": None}

    segments = [urllib.parse.unquote(p) for p in parsed.path.split("/") if p]
    if not segments:
        return {"kind": "unsupported", "username": None, "shortcode": None}

    lower_segments = [p.lower() for p in segments]
    if lower_segments[0] in _SYSTEM_PATHS:
        if lower_segments[0] in ("p", "tv"):
            if len(segments) >= 2:
                return {"kind": "post" if lower_segments[0] == "p" else "post", "username": None, "shortcode": segments[1]}
        if lower_segments[0] == "reel":
            if len(segments) >= 2:
                return {"kind": "reel", "username": None, "shortcode": segments[1]}
        if lower_segments[0] == "share" and len(segments) >= 3:
            kind = "reel" if lower_segments[1] == "reel" else "post" if lower_segments[1] == "p" else "unsupported"
            return {"kind": kind, "username": None, "shortcode": segments[2] if kind != "unsupported" else None}
        return {"kind": "unsupported", "username": None, "shortcode": None}

    if len(segments) >= 2:
        prefix = segments[0].lower()
        second = segments[1].lower()
        if second in ("p", "reel", "tv") and len(segments) >= 3:
            return {
                "kind": "reel" if second == "reel" else "post",
                "username": None,
                "shortcode": segments[2],
            }

    username = segments[0].lower()
    if not _USERNAME_RE.fullmatch(username):
        return {"kind": "unsupported", "username": None, "shortcode": None}
    if len(segments) > 1 and lower_segments[1] in _SYSTEM_PATHS:
        return {"kind": "profile", "username": username, "shortcode": None}
    return {"kind": "profile", "username": username, "shortcode": None}


class IgProcessCache:
    def __init__(self, ttl_success: float = 300.0, ttl_negative: float = 90.0, max_size: int = 500, clock=None):
        self.ttl_success = max(300.0, min(600.0, ttl_success))
        self.ttl_negative = max(60.0, min(120.0, ttl_negative))
        self.max_size = max_size
        self._clock = clock or time.monotonic
        self._data: OrderedDict[str, tuple[float, IgScanResult]] = OrderedDict()
        self._lock = threading.RLock()

    def get(self, username: str) -> IgScanResult | None:
        now = self._clock()
        with self._lock:
            entry = self._data.get(username)
            if not entry:
                return None
            expires, result = entry
            if now >= expires:
                self._data.pop(username, None)
                return None
            self._data.move_to_end(username)
            cached = result.to_dict()
            cached["cached"] = True
            return IgScanResult(**cached)

    def set(self, username: str, result: IgScanResult) -> None:
        ttl = self.ttl_success if result.status in ("public", "private", "not_found") else self.ttl_negative
        with self._lock:
            while len(self._data) >= self.max_size:
                self._data.popitem(last=False)
            snapshot = IgScanResult(**result.to_dict())
            snapshot.cached = False
            self._data[username] = (self._clock() + ttl, snapshot)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


def _env_float(name: str, default: float, minimum: float, maximum: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


_CLOCK = time.monotonic
_CACHE = IgProcessCache(
    ttl_success=_env_float("IG_CACHE_TTL_SECONDS", 300.0, 300.0, 600.0),
    ttl_negative=_env_float("IG_NEG_CACHE_TTL_SECONDS", 90.0, 60.0, 120.0),
)
_CIRCUIT_FAILURES = 0
_CIRCUIT_UNTIL = 0.0
_INFLIGHT: dict[str, threading.Event] = {}
_INFLIGHT_RESULTS: dict[str, IgScanResult] = {}


def clear_ig_scan_cache() -> None:
    global _CIRCUIT_FAILURES, _CIRCUIT_UNTIL
    _CACHE.clear()
    _CIRCUIT_FAILURES = 0
    _CIRCUIT_UNTIL = 0.0


def _host_allowed(url: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return host == "www.instagram.com" or host == "i.instagram.com"


def _is_login_wall(status_code: int, body: str, final_url: str) -> bool:
    low = (body or "").lower()
    if status_code in (401, 403) and (
        "login_required" in low or "login" in low or "accounts/login" in final_url.lower()
    ):
        return True
    if "/accounts/login" in final_url.lower():
        return True
    if "<form" in low and "password" in low and "instagram" in low:
        return True
    return False


def _parse_count(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if not isinstance(value, str):
        return None
    text = value.strip().upper().replace(",", "")
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([KMB]?)", text)
    if not match:
        return None
    number = float(match.group(1))
    multiplier = {"": 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}[match.group(2)]
    return int(number * multiplier)


def _extract_meta(body: str) -> dict:
    def tag(name: str) -> str:
        patterns = (
            rf'<meta[^>]+(?:property|name)=["\']{re.escape(name)}["\'][^>]+content=["\']([^"\']*)',
            rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\']{re.escape(name)}["\']',
        )
        for pattern in patterns:
            match = re.search(pattern, body, flags=re.IGNORECASE)
            if match:
                return html.unescape(match.group(1)).strip()
        return ""

    return {
        "title": tag("og:title") or tag("twitter:title"),
        "description": tag("og:description") or tag("twitter:description"),
        "image": tag("og:image") or tag("twitter:image"),
    }


def _tier1_parse(payload: object) -> IgScanResult | None:
    if not isinstance(payload, dict):
        return IgScanResult("unknown", "parse_error", 1, None)
    user = payload.get("user")
    if not isinstance(user, dict):
        nested = payload.get("data")
        if isinstance(nested, dict):
            user = nested.get("user")
    if not isinstance(user, dict):
        return IgScanResult("unknown", "parse_error", 1, None)
    is_private = user.get("is_private")
    if type(is_private) is not bool:
        return IgScanResult("unknown", "parse_error", 1, None)

    username = str(user.get("username") or "").lower()
    full_name = str(user.get("full_name") or "").strip() or None
    followers = user.get("edge_followed_by")
    following = user.get("edge_follow")
    follower_count = followers.get("count") if isinstance(followers, dict) else None
    following_count = following.get("count") if isinstance(following, dict) else None
    if not isinstance(follower_count, int) or isinstance(follower_count, bool):
        follower_count = None
    if not isinstance(following_count, int) or isinstance(following_count, bool):
        following_count = None
    is_verified = user.get("is_verified")
    if type(is_verified) is not bool:
        is_verified = None
    return IgScanResult(
        "private" if is_private else "public",
        "ok",
        1,
        username or None,
        full_name,
        follower_count,
        following_count,
        is_verified,
    )


def _tier2_parse(body: str, username: str) -> IgScanResult | None:
    low = body.lower()
    private_match = re.search(r'"is_private"\s*:\s*true\b', body, flags=re.IGNORECASE)
    public_match = re.search(r'"is_private"\s*:\s*false\b', body, flags=re.IGNORECASE)
    if private_match:
        meta = _extract_meta(body)
        return IgScanResult("private", "ok", 2, username, meta["title"].strip() or None)
    if public_match:
        meta = _extract_meta(body)
        name = meta["title"].strip() or None
        return IgScanResult("public", "ok", 2, username, name)
    if "this account is private" in low or "đang ở chế độ riêng tư" in low:
        return IgScanResult("private", "ok", 2, username)
    return None


def _tier3_parse(body: str, username: str) -> IgScanResult:
    meta = _extract_meta(body)
    text = f"{meta['title']} {meta['description']}"
    follower_match = re.search(r"([0-9][0-9.,]*(?:[kmb])?)\s*(?:followers|người theo dõi)", text, flags=re.IGNORECASE)
    following_match = re.search(r"([0-9][0-9.,]*(?:[kmb])?)\s*(?:following|đang theo dõi)", text, flags=re.IGNORECASE)
    followers = _parse_count(follower_match.group(1)) if follower_match else None
    following = _parse_count(following_match.group(1)) if following_match else None
    title = meta["title"].strip() or None
    return IgScanResult("unknown", "ok", 3, username, title, followers, following)


def _response_parts(response) -> tuple[int, str, str]:
    status_code = int(getattr(response, "status_code", 0) or 0)
    body = getattr(response, "text", "") or ""
    if not isinstance(body, str):
        try:
            body = bytes(body).decode("utf-8", errors="replace")
        except Exception:
            body = str(body)
    body = body[:IG_BODY_LIMIT]
    final_url = str(getattr(response, "url", "") or "")
    return status_code, body, final_url


def _safe_proxy() -> str | None:
    return os.getenv("IG_PROXY_URL") or os.getenv("MXH_PROXY_URL") or None


def _safe_cookie_headers() -> dict:
    cookie = os.getenv("IG_COOKIE")
    return {"Cookie": cookie} if cookie else {}


def scan_instagram_profile(
    username: str,
    *,
    clock: Callable[[], float] = time.monotonic,
    force_refresh: bool = False,
) -> IgScanResult:
    username = str(username or "").lower()
    if not _USERNAME_RE.fullmatch(username):
        return IgScanResult("unknown", "parse_error", None, None)

    global _CACHE, _CIRCUIT_FAILURES, _CIRCUIT_UNTIL
    if not force_refresh:
        cached = _CACHE.get(username)
        if cached is not None:
            return cached

    now = clock()
    if _CIRCUIT_UNTIL and now < _CIRCUIT_UNTIL:
        return IgScanResult("unknown", "blocked", None, username)

    event = threading.Event()
    with threading.Lock():
        pass

    global _INFLIGHT
    in_flight_event = None
    with threading.RLock():
        in_flight_event = _INFLIGHT.get(username)
        if in_flight_event is None:
            _INFLIGHT[username] = event
            owner = True
        else:
            owner = False
    if not owner:
        in_flight_event.wait(timeout=6.0)
        if not force_refresh:
            cached = _CACHE.get(username)
            if cached is not None:
                return cached
        return _INFLIGHT_RESULTS.get(username) or IgScanResult("unknown", "timeout", None, username)

    deadline = clock() + IG_DEADLINE_SECONDS
    final_result = IgScanResult("unknown", "network_error", None, username)
    meaningful_reason = "network_error"
    tier_result: IgScanResult | None = None

    try:
        from curl_cffi import requests as curl_requests
    except Exception:
        final_result = IgScanResult("unknown", "blocked", None, username)
        tier_result = final_result
    else:
        proxy = _safe_proxy()
        proxies = {"http": proxy, "https": proxy} if proxy else None

        def request(url: str, timeout: float, tier: int) -> tuple[int, str, str, str]:
            remaining = deadline - clock()
            if remaining <= 0:
                return 0, "", "", "timeout"
            timeout = min(timeout, max(0.05, remaining))
            try:
                response = curl_requests.request(
                    "GET",
                    url,
                    headers={
                        "Accept-Language": "en-US,en;q=0.9",
                        "X-IG-App-ID": "936619743392459",
                        "X-Requested-With": "XMLHttpRequest",
                        "Referer": f"https://www.instagram.com/{username}/",
                        **(_safe_cookie_headers() if tier == 3 else {}),
                    },
                    timeout=timeout,
                    impersonate="chrome",
                    allow_redirects=False,
                    proxies=proxies,
                )
            except Exception as exc:
                text = str(exc).lower()
                if "timeout" in text or "timed out" in text:
                    return 0, "", "", "timeout"
                return 0, "", "", "network_error"

            status_code, body, final_url = _response_parts(response)
            if status_code in (301, 302, 303, 307, 308):
                location = ""
                try:
                    location = str(response.headers.get("location") or "")
                except Exception:
                    location = ""
                if location:
                    final_url = urllib.parse.urljoin(final_url or url, location)
                if not _host_allowed(final_url):
                    return status_code, body, final_url, "blocked"
            return status_code, body, final_url, ""

        tier1_hosts = ("www.instagram.com", "i.instagram.com")
        for host in tier1_hosts:
            if clock() >= deadline:
                meaningful_reason = "timeout"
                break
            url = f"https://{host}/api/v1/users/web_profile_info/?username={urllib.parse.quote(username)}"
            status_code, body, final_url, transport_reason = request(url, IG_TIER1_TIMEOUT_SECONDS, 1)
            if transport_reason:
                meaningful_reason = transport_reason
                continue
            if _is_login_wall(status_code, body, final_url):
                meaningful_reason = "login_wall"
                continue
            if status_code == 429:
                meaningful_reason = "rate_limited"
                continue
            if status_code == 404:
                meaningful_reason = "not_found"
                final_result = IgScanResult("not_found", "not_found", 1, username)
                break
            if status_code in (401, 403):
                meaningful_reason = "blocked"
                continue
            if status_code in (301, 302, 303, 307, 308):
                meaningful_reason = "login_wall" if "/accounts/login" in final_url.lower() else "blocked"
                continue
            if status_code != 200:
                meaningful_reason = "blocked" if status_code else "network_error"
                continue
            try:
                payload = __import__("json").loads(body)
            except Exception:
                meaningful_reason = "parse_error"
                continue
            parsed = _tier1_parse(payload)
            if parsed is not None:
                tier_result = parsed
                if parsed.status in ("public", "private"):
                    final_result = parsed
                    break
                if parsed.reason == "parse_error":
                    meaningful_reason = "parse_error"

        if final_result.status not in ("public", "private", "not_found"):
            if clock() < deadline:
                url = f"https://www.instagram.com/{username}/embed/"
                status_code, body, final_url, transport_reason = request(url, IG_TIER2_TIMEOUT_SECONDS, 2)
                if transport_reason:
                    meaningful_reason = transport_reason
                elif _is_login_wall(status_code, body, final_url):
                    meaningful_reason = "login_wall"
                elif status_code == 429:
                    meaningful_reason = "rate_limited"
                elif status_code == 404:
                    meaningful_reason = "not_found"
                elif status_code in (401, 403):
                    meaningful_reason = "blocked"
                elif status_code in (301, 302, 303, 307, 308):
                    meaningful_reason = "login_wall" if "/accounts/login" in final_url.lower() else "blocked"
                elif status_code == 200:
                    parsed_embed = _tier2_parse(body, username)
                    if parsed_embed is not None:
                        tier_result = parsed_embed
                        final_result = parsed_embed
                    else:
                        meaningful_reason = "parse_error"
                else:
                    meaningful_reason = "blocked"

        if final_result.status not in ("public", "private", "not_found"):
            if clock() < deadline:
                url = f"https://www.instagram.com/{username}/"
                status_code, body, final_url, transport_reason = request(url, IG_TIER3_TIMEOUT_SECONDS, 3)
                if transport_reason:
                    meaningful_reason = transport_reason
                elif _is_login_wall(status_code, body, final_url):
                    meaningful_reason = "login_wall"
                elif status_code == 429:
                    meaningful_reason = "rate_limited"
                elif status_code == 404:
                    meaningful_reason = "not_found"
                elif status_code in (401, 403):
                    meaningful_reason = "blocked"
                elif status_code == 200:
                    tier_result = _tier3_parse(body, username)
                    meta = _extract_meta(body)
                    if tier_result.followers is not None or tier_result.following is not None or meta["title"]:
                        final_result = tier_result
                        if meaningful_reason in ("network_error", "parse_error", ""):
                            meaningful_reason = "ok"
                    else:
                        meaningful_reason = "parse_error"
                else:
                    meaningful_reason = "blocked"

    if final_result.status not in ("public", "private", "not_found") and final_result.reason != "parse_error":
        final_result = IgScanResult("unknown", meaningful_reason, tier_result.source_tier if tier_result else None, username,
                                    tier_result.full_name if tier_result else None,
                                    tier_result.followers if tier_result else None,
                                    tier_result.following if tier_result else None,
                                    tier_result.is_verified if tier_result else None)

    if final_result.status in ("public", "private", "unknown", "not_found"):
        _CACHE.set(username, final_result)

    if final_result.status == "unknown" and final_result.reason in ("blocked", "login_wall", "rate_limited", "timeout", "network_error", "parse_error"):
        _CIRCUIT_FAILURES += 1
        if _CIRCUIT_FAILURES >= 3:
            _CIRCUIT_UNTIL = clock() + 90.0
    else:
        _CIRCUIT_FAILURES = 0

    with threading.RLock():
        _INFLIGHT_RESULTS[username] = final_result
        _INFLIGHT.pop(username, None)
    event.set()
    return final_result

