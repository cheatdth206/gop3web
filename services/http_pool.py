"""Shared HTTP connection pool with strict SSRF protection, redirect re-validation, timeout preservation, and monkeypatch safety."""

import ipaddress
import math
import re
import socket
import urllib.parse

import requests
from requests.adapters import HTTPAdapter

DEFAULT_HTTP_TIMEOUT = (3, 8)
MAX_SAFE_REDIRECTS = 5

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

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_SESSION = requests.Session()
_ADAPTER = HTTPAdapter(pool_connections=16, pool_maxsize=32, max_retries=0)
_SESSION.mount("http://", _ADAPTER)
_SESSION.mount("https://", _ADAPTER)
_SESSION.headers.update({
    "Connection": "keep-alive",
    "User-Agent": DEFAULT_USER_AGENT,
})
_ORIG_SESSION_REQUEST = _SESSION.request
_ORIG_SESSION_CLASS_REQUEST = requests.Session.request

_BLOCKED_HOSTNAMES = frozenset({
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata",
    "metadata.goog",
    "metadata.google.internal",
    "instance-data",
    "instance-data.ec2.internal",
})
_BLOCKED_HOST_SUFFIXES = (
    ".localhost",
    ".localdomain",
    ".local",
    ".internal",
)
_BLOCKED_NETS_V4 = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
)
_BLOCKED_NETS_V6 = (
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
)
_NUMERIC_LABEL_RE = re.compile(r"^(?:0x[0-9a-f]+|0[0-7]+|\d+)$", re.IGNORECASE)
_REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})
_SENSITIVE_REDIRECT_HEADERS = frozenset({"authorization", "proxy-authorization", "cookie"})


class SSRFBlockedError(requests.exceptions.InvalidURL, ValueError):
    """Raised when an outbound URL violates SSRF safety rules."""


def _is_blocked_ip(ip_obj) -> bool:
    """Return True if an IPv4/IPv6 address is non-public, loopback, link-local, RFC1918, metadata, or reserved."""
    if isinstance(ip_obj, ipaddress.IPv6Address):
        if ip_obj.ipv4_mapped is not None:
            return _is_blocked_ip(ip_obj.ipv4_mapped)
        if ip_obj.sixtofour is not None and _is_blocked_ip(ip_obj.sixtofour):
            return True
        if ip_obj.teredo is not None:
            server_ip, client_ip = ip_obj.teredo
            if _is_blocked_ip(server_ip) or _is_blocked_ip(client_ip):
                return True
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
            or not ip_obj.is_global
        ):
            return True
        return any(ip_obj in net for net in _BLOCKED_NETS_V6)

    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    ):
        return True
    return any(ip_obj in net for net in _BLOCKED_NETS_V4)


def _check_resolved_host_ips(host: str, port: int) -> None:
    """Resolve DNS for `host` and reject if any returned IP is non-public/internal."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return
    for item in infos or ():
        if not (isinstance(item, (tuple, list)) and len(item) >= 5 and item[4]):
            continue
        raw_ip = str(item[4][0]).split("%", 1)[0].strip()
        if not raw_ip:
            continue
        try:
            ip_obj = ipaddress.ip_address(raw_ip)
        except ValueError:
            raise SSRFBlockedError(f"Blocked invalid resolved IP for host: {host}")
        if _is_blocked_ip(ip_obj):
            raise SSRFBlockedError(f"Blocked outbound SSRF destination IP for host: {host}")


def validate_outbound_url(url, *, resolve_dns: bool = True) -> str:
    """
    Validate an outbound HTTP(S) URL against SSRF attacks:
      - Only http:// and https:// schemes.
      - Rejects embedded credentials/userinfo (`@`), control chars, and backslashes.
      - Rejects localhost, cloud metadata endpoints, loopback, RFC1918, link-local (169.254.0.0/16),
        CGNAT, ULA, IPv4-mapped IPv6, and hex/octal/integer IP obfuscations.
      - When `resolve_dns=True`, resolves DNS and blocks any private/internal target IP.
    """
    if not isinstance(url, str):
        raise SSRFBlockedError("Outbound URL must be a string.")
    raw = url.strip()
    if not raw or len(raw) > 4096 or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw) or "\\" in raw:
        raise SSRFBlockedError("Outbound URL contains invalid or control characters.")

    parsed = urllib.parse.urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise SSRFBlockedError(f"Blocked non-HTTP(S) outbound scheme: {scheme!r}")
    if parsed.username or parsed.password or "@" in (parsed.netloc or ""):
        raise SSRFBlockedError("Blocked outbound URL containing userinfo credentials.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise SSRFBlockedError("Outbound URL has an invalid port.") from exc

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or ".." in host or len(host) > 253:
        raise SSRFBlockedError("Outbound URL has an invalid host.")
    if host in _BLOCKED_HOSTNAMES or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise SSRFBlockedError(f"Blocked internal/metadata outbound host: {host}")

    host_no_zone = host.split("%", 1)[0]
    try:
        ip_literal = ipaddress.ip_address(host_no_zone)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if _is_blocked_ip(ip_literal):
            raise SSRFBlockedError(f"Blocked non-public outbound IP: {host}")
        return raw

    labels = host.split(".")
    if labels and all(_NUMERIC_LABEL_RE.match(lbl) for lbl in labels):
        raise SSRFBlockedError(f"Blocked obfuscated numeric IP host: {host}")

    if resolve_dns:
        _check_resolved_host_ips(host, port or (443 if scheme == "https" else 80))

    return raw


def _is_same_origin(url_a: str, url_b: str) -> bool:
    pa = urllib.parse.urlparse(url_a)
    pb = urllib.parse.urlparse(url_b)
    sa = (pa.scheme or "").lower()
    sb = (pb.scheme or "").lower()
    port_a = pa.port or (443 if sa == "https" else 80)
    port_b = pb.port or (443 if sb == "https" else 80)
    return sa == sb and (pa.hostname or "").lower() == (pb.hostname or "").lower() and port_a == port_b


def _is_same_host_redirect(url_a: str, url_b: str) -> bool:
    """Return True when redirect stays on same host (or strips/adds www. on same domain)."""
    pa = urllib.parse.urlparse(url_a)
    pb = urllib.parse.urlparse(url_b)
    ha = (pa.hostname or "").lower().removeprefix("www.")
    hb = (pb.hostname or "").lower().removeprefix("www.")
    return bool(ha) and ha == hb


def _strip_sensitive_headers(headers):
    if not headers:
        return headers
    return {k: v for k, v in dict(headers).items() if str(k).lower() not in _SENSITIVE_REDIRECT_HEADERS}


def _normalize_timeout_number(val, fallback):
    if val is None or isinstance(val, bool):
        return fallback
    try:
        num = float(val)
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(num):
        return fallback
    if num <= 0:
        return 0.1
    return int(num) if num.is_integer() else num


def clamp_timeout(timeout=None):
    """Preserve caller-supplied positive timeout; ONLY apply DEFAULT_HTTP_TIMEOUT (3, 8) when timeout is None."""
    default_connect, default_read = DEFAULT_HTTP_TIMEOUT
    if timeout is None:
        return DEFAULT_HTTP_TIMEOUT
    if isinstance(timeout, (tuple, list)) and len(timeout) == 2:
        return (
            _normalize_timeout_number(timeout[0], default_connect),
            _normalize_timeout_number(timeout[1], default_read),
        )
    if isinstance(timeout, (int, float)) and not isinstance(timeout, bool):
        return _normalize_timeout_number(timeout, default_read)
    return DEFAULT_HTTP_TIMEOUT


def pooled_request(method, url, *, requests_mod=None, timeout=None, preserve_post_redirects=False, **kwargs):
    """Execute an SSRF-guarded HTTP request via shared keep-alive Session, preserving caller timeout and honoring monkeypatches."""
    method_lower = str(method or "GET").strip().lower()
    effective_timeout = clamp_timeout(timeout)

    patched_fn = None
    patched_req = None
    if requests_mod is not None:
        candidate_fn = getattr(requests_mod, method_lower, None)
        orig_fn = _ORIG_METHOD_MAP.get(method_lower)
        if candidate_fn is not None and orig_fn is not None and candidate_fn is not orig_fn:
            patched_fn = candidate_fn
        else:
            candidate_req = getattr(requests_mod, "request", None)
            if candidate_req is not None and candidate_req is not _ORIG_REQUEST:
                patched_req = candidate_req

    is_patched = (patched_fn is not None) or (patched_req is not None)
    safe_url = validate_outbound_url(url, resolve_dns=not is_patched)

    if patched_fn is not None:
        return patched_fn(safe_url, timeout=effective_timeout, **kwargs)
    if patched_req is not None:
        return patched_req(method_lower.upper(), safe_url, timeout=effective_timeout, **kwargs)

    req_kwargs = dict(kwargs)
    follow_redirects = bool(req_kwargs.pop("allow_redirects", True))
    current_method = method_lower.upper()
    current_url = safe_url

    for hop in range(MAX_SAFE_REDIRECTS + 1):
        resp = _SESSION.request(
            current_method,
            current_url,
            timeout=effective_timeout,
            allow_redirects=False,
            **req_kwargs,
        )
        if not follow_redirects:
            return resp

        location = resp.headers.get("Location") if hasattr(resp, "headers") else None
        status_code = getattr(resp, "status_code", 0)
        if status_code not in _REDIRECT_STATUS_CODES or not location:
            return resp

        if hop >= MAX_SAFE_REDIRECTS:
            resp.close()
            raise requests.exceptions.TooManyRedirects(f"Exceeded {MAX_SAFE_REDIRECTS} redirects.")

        next_url = urllib.parse.urljoin(current_url, str(location).strip())
        try:
            next_url = validate_outbound_url(next_url, resolve_dns=True)
        except Exception:
            resp.close()
            raise

        resp.close()

        if not _is_same_origin(current_url, next_url) and "headers" in req_kwargs:
            req_kwargs["headers"] = _strip_sensitive_headers(req_kwargs["headers"])

        keep_post = bool(preserve_post_redirects and current_method == "POST" and _is_same_host_redirect(current_url, next_url))
        if status_code == 303 and current_method not in ("GET", "HEAD"):
            current_method = "GET"
            req_kwargs.pop("data", None)
            req_kwargs.pop("json", None)
            req_kwargs.pop("files", None)
        elif status_code in (301, 302) and current_method == "POST" and not keep_post:
            current_method = "GET"
            req_kwargs.pop("data", None)
            req_kwargs.pop("json", None)
            req_kwargs.pop("files", None)

        req_kwargs.pop("params", None)
        current_url = next_url

    raise requests.exceptions.TooManyRedirects(f"Exceeded {MAX_SAFE_REDIRECTS} redirects.")


def pooled_get(url, *, requests_mod=None, timeout=None, **kwargs):
    """Pooled HTTP GET with SSRF guard, tight timeout, and monkeypatch safety."""
    return pooled_request("GET", url, requests_mod=requests_mod, timeout=timeout, **kwargs)


def pooled_post(url, *, requests_mod=None, timeout=None, **kwargs):
    """Pooled HTTP POST with SSRF guard, tight timeout, and monkeypatch safety."""
    return pooled_request("POST", url, requests_mod=requests_mod, timeout=timeout, **kwargs)


def pooled_put(url, *, requests_mod=None, timeout=None, **kwargs):
    """Pooled HTTP PUT with SSRF guard, tight timeout, and monkeypatch safety."""
    return pooled_request("PUT", url, requests_mod=requests_mod, timeout=timeout, **kwargs)


def pooled_delete(url, *, requests_mod=None, timeout=None, **kwargs):
    """Pooled HTTP DELETE with SSRF guard, tight timeout, and monkeypatch safety."""
    return pooled_request("DELETE", url, requests_mod=requests_mod, timeout=timeout, **kwargs)
