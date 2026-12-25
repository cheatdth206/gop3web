"""
Vercel Edge CDN & Private No-Store Cache-Control Helpers (Phase 18 — Track B1).

Rules:
- Public read-only pages/APIs (zero PII): use `set_edge_cache(...)` which removes
  `Set-Cookie`, `Pragma`, `Expires`, and `Vary` so Vercel Edge PoPs serve shared
  cached responses cleanly (< 200ms TTFB; Vercel handles Accept-Encoding compression at Edge).
- Sensitive/private/authenticated/transactional paths (`/admin*`, `/api/admin*`,
  `/api/order*`, `/api/cart*`, `/api/bundles/order*`, `/api/payment*`, `/pay*`,
  `/gift*`, `/api/giftcode*`, `/api/telegram*`, `/api/cron*`): ALWAYS enforce
  `set_no_store(...)` (`private, no-cache, no-store, must-revalidate, max-age=0`).
"""

from __future__ import annotations

PRIVATE_NO_STORE_VALUE = "private, no-cache, no-store, must-revalidate, max-age=0"
IMMUTABLE_STATIC_VALUE = "public, max-age=31536000, immutable"

_SENSITIVE_EXACT_PATHS = frozenset({
    "/admin",
    "/api/admin",
    "/api/v1",
    "/api/vip",
    "/api/pool",
    "/pay",
    "/gift",
    "/gop-quy",
    "/download-config",
    "/lumi",
})

_SENSITIVE_PREFIXES = (
    "/admin/",
    "/api/lumi/",
    "/api/admin/",
    "/api/v1/",
    "/api/order",
    "/api/vip/",
    "/api/pool/",
    "/api/cart",
    "/api/bundles/order",
    "/api/payment",
    "/pay/",
    "/api/pay-for-me",
    "/gift/",
    "/api/gift/",
    "/api/giftcode",
    "/gop-quy/",
    "/api/telegram",
    "/api/cron",
    "/api/download",
    "/api/video/guide",
    "/modules/",
    "/static/videos/",
    "/static/modules/",
)

_SENSITIVE_SUFFIXES = (
    ".mobileconfig",
    ".sgmodule",
)


def set_edge_cache(resp, s_maxage: int = 60, swr: int = 300, max_age: int = 0):
    """
    Mark a public read-only Flask response as Vercel Edge CDN cacheable.
    Strips `Set-Cookie`, `Pragma`, `Expires`, and `Vary` so Vercel Edge PoPs
    can serve shared responses cleanly without cookie/vary fragmentation.
    """
    s_max = max(0, int(s_maxage))
    swr_val = max(0, int(swr))
    max_a = max(0, int(max_age))

    resp.headers.pop("Set-Cookie", None)
    resp.headers.pop("Pragma", None)
    resp.headers.pop("Expires", None)
    resp.headers.pop("Vary", None)
    resp.headers["Cache-Control"] = (
        f"public, max-age={max_a}, s-maxage={s_max}, stale-while-revalidate={swr_val}"
    )
    return resp


def apply_edge_cache(resp, s_maxage: int = 120, swr: int = 600, max_age: int = 30):
    """Apply Vercel Edge CDN caching (`s-maxage=120, stale-while-revalidate=600`) with zero Set-Cookie/Vary."""
    return set_edge_cache(resp, s_maxage=s_maxage, swr=swr, max_age=max_age)


def set_no_store(resp):
    """Enforce strict private no-store caching on sensitive/dynamic/PII responses."""
    resp.headers["Cache-Control"] = PRIVATE_NO_STORE_VALUE
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


def is_sensitive_private_path(path: str) -> bool:
    """
    Return True if `path` is a private, authenticated, transactional, or PII-bearing
    route that MUST NEVER be publicly cached at the CDN Edge.
    """
    raw = str(path or "").strip()
    if not raw:
        return False
    # Strip query string / fragment if passed directly
    clean = raw.split("?", 1)[0].split("#", 1)[0].strip()
    if not clean:
        return False
    norm = "/" + clean.lstrip("/")
    norm_low = norm.lower()
    norm_no_trail = norm_low.rstrip("/") or "/"

    if norm_no_trail in _SENSITIVE_EXACT_PATHS:
        return True
    if norm_low.startswith(_SENSITIVE_PREFIXES):
        return True
    if norm_no_trail.endswith(_SENSITIVE_SUFFIXES):
        return True
    return False
