"""Shared HTTP connection pool with tight connect/read timeouts and test-safe monkeypatch fallback."""

import requests
from requests.adapters import HTTPAdapter

DEFAULT_HTTP_TIMEOUT = (3, 8)

_ORIG_GET = requests.get
_ORIG_POST = requests.post
_ORIG_PUT = requests.put
_ORIG_DELETE = requests.delete
_ORIG_REQUEST = requests.request

_ORIG_METHOD_MAP = {
    "get": _ORIG_GET,
    "post": _ORIG_POST,
    "put": _ORIG_PUT,
    "delete": _ORIG_DELETE,
    "request": _ORIG_REQUEST,
}

_SESSION = requests.Session()
_ADAPTER = HTTPAdapter(pool_connections=16, pool_maxsize=32, max_retries=0)
_SESSION.mount("http://", _ADAPTER)
_SESSION.mount("https://", _ADAPTER)
_SESSION.headers.update({"Connection": "keep-alive"})


def _clamp_number(val, max_val):
    if val is None:
        return max_val
    try:
        num = float(val)
    except (TypeError, ValueError):
        return max_val
    if num <= 0:
        return 0.1
    clamped = min(float(max_val), num)
    return int(clamped) if clamped.is_integer() else clamped


def clamp_timeout(timeout=None):
    """Clamp HTTP timeout to DEFAULT_HTTP_TIMEOUT (3, 8) unless caller requests smaller."""
    max_connect, max_read = DEFAULT_HTTP_TIMEOUT
    if timeout is None:
        return DEFAULT_HTTP_TIMEOUT
    if isinstance(timeout, (tuple, list)) and len(timeout) == 2:
        return (
            _clamp_number(timeout[0], max_connect),
            _clamp_number(timeout[1], max_read),
        )
    if isinstance(timeout, (int, float)) and not isinstance(timeout, bool):
        return (
            _clamp_number(timeout, max_connect),
            _clamp_number(timeout, max_read),
        )
    return DEFAULT_HTTP_TIMEOUT


def pooled_request(method, url, *, requests_mod=None, timeout=None, **kwargs):
    """Execute an HTTP request via shared keep-alive Session, honoring monkeypatched requests_mod."""
    method_lower = str(method or "GET").strip().lower()
    effective_timeout = clamp_timeout(timeout)

    if requests_mod is not None:
        patched_fn = getattr(requests_mod, method_lower, None)
        orig_fn = _ORIG_METHOD_MAP.get(method_lower)
        monkey_timeout = (
            timeout
            if isinstance(timeout, (int, float)) and not isinstance(timeout, bool) and 0 < timeout <= DEFAULT_HTTP_TIMEOUT[1]
            else effective_timeout
        )
        if patched_fn is not None and orig_fn is not None and patched_fn is not orig_fn:
            return patched_fn(url, timeout=monkey_timeout, **kwargs)
        patched_req = getattr(requests_mod, "request", None)
        if patched_req is not None and patched_req is not _ORIG_REQUEST:
            return patched_req(method_lower.upper(), url, timeout=monkey_timeout, **kwargs)

    return _SESSION.request(method_lower.upper(), url, timeout=effective_timeout, **kwargs)


def pooled_get(url, *, requests_mod=None, timeout=None, **kwargs):
    """Pooled HTTP GET with tight timeout and monkeypatch safety."""
    return pooled_request("GET", url, requests_mod=requests_mod, timeout=timeout, **kwargs)


def pooled_post(url, *, requests_mod=None, timeout=None, **kwargs):
    """Pooled HTTP POST with tight timeout and monkeypatch safety."""
    return pooled_request("POST", url, requests_mod=requests_mod, timeout=timeout, **kwargs)


def pooled_put(url, *, requests_mod=None, timeout=None, **kwargs):
    """Pooled HTTP PUT with tight timeout and monkeypatch safety."""
    return pooled_request("PUT", url, requests_mod=requests_mod, timeout=timeout, **kwargs)


def pooled_delete(url, *, requests_mod=None, timeout=None, **kwargs):
    """Pooled HTTP DELETE with tight timeout and monkeypatch safety."""
    return pooled_request("DELETE", url, requests_mod=requests_mod, timeout=timeout, **kwargs)
