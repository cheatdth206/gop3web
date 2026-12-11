"""Shared resilient HTTP/JSON utilities for external partner APIs.

Provides:
- Config/env secret and base URL normalization (strips whitespace/newlines/trailing slash,
  plus SMM Panel v2 MXH endpoint normalization).
- Browser-compatible standard headers (Accept: application/json, text/plain, */* + Chrome User-Agent)
  so upstream WAF/Cloudflare does not reject default python-requests with blank/HTML 403/503.
- Optional proxy (`MXH_PROXY_URL`) and automatic TLS-impersonation fallback (`curl_cffi` / `cloudscraper`)
  when Cloudflare/WAF returns HTTP 403 challenge/block.
- Secret redaction so API keys/tokens/proxy credentials never appear in logs or returned errors.
- Safe JSON response parsing that distinguishes HTTP 403 Cloudflare/WAF blocks from HTTP 502/503
  maintenance, extracting a redacted HTML `<title>` for fast admin diagnostics.
- Smart retry ONLY for idempotent read-only operations (1 fast backoff within 15s cap);
  write/order-add requests must never blindly retry on ambiguous response errors.
"""

from __future__ import annotations

import html as _html
import json
import logging
import os
import re
import time
from typing import Any, Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

logger = logging.getLogger(__name__)

DEFAULT_PARTNER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

DEFAULT_PARTNER_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8",
    "User-Agent": DEFAULT_PARTNER_USER_AGENT,
}

DEFAULT_MXH_API_URL = "https://tangtim.vn/api/v2"

_TRANSIENT_HTTP_STATUSES = frozenset({429, 502, 503, 504})
_ALLOWED_PROXY_SCHEMES = frozenset({"http", "https", "socks4", "socks5", "socks5h"})
_SENSITIVE_QUERY_KEYS = frozenset({
    "key", "api_key", "apikey", "token", "access_token", "secret", "password", "pass", "sign",
})
_INLINE_SECRET_RE = re.compile(
    r"(?i)((?:key|api[_-]?key|apikey|token|access_token|secret|password|x-api-token|authorization)"
    r"\s*[=:]\s*(?:bearer\s+|apikey\s+)?)([^\s&\"',;}{]+)"
)
_TG_BOT_SECRET_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]{10,}")
_HTML_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def clean_secret_value(raw_val: Any) -> str:
    """Strip whitespace, newlines, and hidden zero-width characters from API keys/secrets."""
    if raw_val is None:
        return ""
    s = str(raw_val).strip().strip("\r\n\t\x00\u200b\ufeff")
    return s.strip()


def normalize_partner_url(
    raw_url: Any,
    default_url: str = "",
    *,
    strip_trailing_slash: bool = True,
) -> str:
    """Normalize partner base/endpoint URL: strip hidden whitespace and avoid trailing slash redirect loss."""
    cleaned = clean_secret_value(raw_url)
    if not cleaned:
        cleaned = clean_secret_value(default_url)
    if not cleaned:
        return ""
    if strip_trailing_slash and len(cleaned) > 1 and not cleaned.endswith("://"):
        parsed = urlsplit(cleaned)
        if parsed.scheme and parsed.netloc:
            path = parsed.path.rstrip("/") if parsed.path not in ("", "/") else parsed.path
            # Avoid sending "https://host/" when an endpoint base has empty path vs explicit root
            if path == "/" and not parsed.query and not parsed.fragment:
                path = ""
            cleaned = urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment))
        else:
            cleaned = cleaned.rstrip("/")
    return cleaned


def normalize_mxh_api_url(raw_url: Any, default_url: str = DEFAULT_MXH_API_URL) -> str:
    """Normalize SMM Panel v2 (MXH/TangTim) endpoint URL.

    - Strips whitespace/trailing slash (prevents 301 redirect dropping POST body).
    - Adds `https://` if scheme is omitted.
    - Upgrades `http://tangtim.vn` -> `https://tangtim.vn` (avoids 301 POST->GET body loss).
    - Appends `/api/v2` when only bare domain is given, and fixes `tangtim.vn/api` -> `/api/v2`.
    """
    cleaned = clean_secret_value(raw_url)
    if not cleaned:
        cleaned = clean_secret_value(default_url)
    if not cleaned:
        return ""
    if "://" not in cleaned and not cleaned.startswith("/"):
        cleaned = f"https://{cleaned}"
    parsed = urlsplit(cleaned)
    if not parsed.scheme or not parsed.netloc:
        return normalize_partner_url(cleaned, default_url)

    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    is_tangtim_host = host == "tangtim.vn" or host.endswith(".tangtim.vn")
    if scheme == "http" and is_tangtim_host:
        scheme = "https"

    path = re.sub(r"/+", "/", parsed.path or "").rstrip("/")
    if path in ("", "/"):
        path = "/api/v2"
    elif is_tangtim_host and path.lower() == "/api":
        path = "/api/v2"

    return urlunsplit((scheme, parsed.netloc, path, parsed.query, parsed.fragment))


_MASKED_SECRET_RE = re.compile(r"^[*\u2022]{3,}$")


def is_masked_secret_value(raw_val: Any) -> bool:
    """Return True if value is a UI mask placeholder like `********` or `••••••••`."""
    cleaned = clean_secret_value(raw_val)
    return bool(cleaned and _MASKED_SECRET_RE.fullmatch(cleaned))


def resolve_tangtim_credentials(
    cfg: dict | None = None,
    *,
    api_url: Any = "",
    api_key: Any = "",
    default_url: str = DEFAULT_MXH_API_URL,
) -> tuple[str, str]:
    """Resolve normalized TangTim API URL and trimmed non-masked API Key from explicit/config/env."""
    tt_cfg = cfg.get("tangtim", {}) if isinstance(cfg, dict) and isinstance(cfg.get("tangtim"), dict) else {}

    raw_url = (
        clean_secret_value(api_url)
        or clean_secret_value(tt_cfg.get("api_url"))
        or clean_secret_value(os.environ.get("TANGTIM_API_URL"))
        or default_url
    )
    norm_url = normalize_mxh_api_url(raw_url, default_url)

    resolved_key = ""
    for candidate in (api_key, tt_cfg.get("api_key"), os.environ.get("TANGTIM_API_KEY")):
        cleaned = clean_secret_value(candidate)
        if cleaned and not is_masked_secret_value(cleaned):
            resolved_key = cleaned
            break

    return norm_url, resolved_key


def get_mxh_proxy_url(cfg: dict | None = None) -> str:
    """Return optional clean proxy URL from `MXH_PROXY_URL` / `TANGTIM_PROXY_URL` or config."""
    raw = os.environ.get("MXH_PROXY_URL") or os.environ.get("TANGTIM_PROXY_URL") or ""
    if not raw and isinstance(cfg, dict):
        tt_cfg = cfg.get("tangtim")
        if isinstance(tt_cfg, dict):
            raw = tt_cfg.get("proxy_url") or ""
    cleaned = clean_secret_value(raw)
    if not cleaned:
        return ""
    parsed = urlsplit(cleaned)
    if (parsed.scheme or "").lower() not in _ALLOWED_PROXY_SCHEMES or not parsed.netloc:
        logger.warning("[MXH Proxy] Ignoring invalid proxy URL scheme")
        return ""
    return cleaned


def build_partner_headers(
    extra_headers: dict[str, str] | None = None,
    *,
    accept: str = "application/json, text/plain, */*",
    form_encoded: bool = False,
    origin: str | None = None,
    referer: str | None = None,
) -> dict[str, str]:
    """Build standard browser-like headers preserving any caller overrides."""
    merged = {
        "Accept": accept,
        "Accept-Language": DEFAULT_PARTNER_HEADERS["Accept-Language"],
        "User-Agent": DEFAULT_PARTNER_USER_AGENT,
    }
    if origin:
        merged["Origin"] = str(origin)
    if referer:
        merged["Referer"] = str(referer)
    if form_encoded:
        merged["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
    if isinstance(extra_headers, dict):
        for k, v in extra_headers.items():
            if k is not None and v is not None:
                merged[str(k)] = str(v)
    return merged


def redact_partner_secrets(
    text: Any,
    secret_values: Iterable[Any] = (),
    mask_replacements: dict[str, str] | None = None,
) -> str:
    """Scrub explicit secrets, custom mask replacements, query tokens, and Telegram bot tokens."""
    s = str(text or "")
    if not s:
        return ""
    if isinstance(mask_replacements, dict):
        for raw_sec, repl in mask_replacements.items():
            sec = clean_secret_value(raw_sec)
            if sec and len(sec) >= 4:
                s = s.replace(sec, str(repl or "[REDACTED]"))
    for raw_sec in secret_values or ():
        sec = clean_secret_value(raw_sec)
        if sec and len(sec) >= 4:
            s = s.replace(sec, "[REDACTED]")
    s = _TG_BOT_SECRET_RE.sub("bot[REDACTED]", s)
    s = _INLINE_SECRET_RE.sub(r"\1[REDACTED]", s)
    return s


def mask_url_secrets(
    url: str,
    secret_values: Iterable[Any] = (),
    mask_replacements: dict[str, str] | None = None,
) -> str:
    """Mask URL userinfo credentials, sensitive query parameters, and secret substrings."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw)
        netloc = parsed.netloc
        if "@" in netloc:
            _, host_part = netloc.rsplit("@", 1)
            netloc = f"[REDACTED]@{host_part}"
        query_str = parsed.query
        if parsed.query:
            pairs = parse_qsl(parsed.query, keep_blank_values=True)
            masked_pairs = [
                (k, "[REDACTED]" if str(k).strip().lower() in _SENSITIVE_QUERY_KEYS else v)
                for k, v in pairs
            ]
            query_str = urlencode(masked_pairs)
        raw = urlunsplit((parsed.scheme, netloc, parsed.path, query_str, parsed.fragment))
    except Exception:
        pass
    return redact_partner_secrets(raw, secret_values, mask_replacements=mask_replacements)


def _extract_response_body_text(resp: Any) -> tuple[bool, str]:
    """Return `(has_text_repr, body_text)` handling mock test responses that only implement `.json()`."""
    if resp is None:
        return True, ""
    raw_text = getattr(resp, "text", None)
    if isinstance(raw_text, str):
        return True, raw_text
    raw_bytes = getattr(resp, "content", None)
    if isinstance(raw_bytes, (bytes, bytearray)):
        return True, bytes(raw_bytes).decode("utf-8", errors="replace")
    return False, ""


def _get_header_ci(headers_obj: Any, name: str) -> str:
    if not headers_obj or not hasattr(headers_obj, "get"):
        return ""
    val = headers_obj.get(name)
    if val is None and hasattr(headers_obj, "items"):
        target = name.lower()
        for k, v in headers_obj.items():
            if str(k).lower() == target:
                val = v
                break
    return str(val or "").strip()


def extract_html_title(
    body_text: str,
    *,
    secret_values: Iterable[Any] = (),
    max_len: int = 90,
) -> str:
    """Extract and sanitize `<title>...</title>` from an HTML response, redacting any secrets."""
    raw = str(body_text or "")
    if not raw:
        return ""
    match = _HTML_TITLE_RE.search(raw[:8192])
    if not match:
        return ""
    title = _html.unescape(match.group(1) or "")
    title = " ".join(title.split())
    title = redact_partner_secrets(title, secret_values)
    if len(title) > max_len:
        title = title[: max_len - 3].rstrip() + "..."
    return title


def _is_html_or_maintenance_body(body_text: str, content_type: str = "") -> bool:
    ct_low = str(content_type or "").lower()
    if "text/html" in ct_low or "application/xhtml" in ct_low:
        return True
    low = str(body_text or "").strip().lower()
    if not low:
        return False
    if low.startswith(("<!doctype", "<html", "<head", "<body", "<script", "<?xml")):
        return True
    return any(
        marker in low[:600]
        for marker in (
            "<html",
            "</html>",
            "<title",
            "bad gateway",
            "service unavailable",
            "gateway time-out",
            "cloudflare",
            "attention required",
            "just a moment",
            "bảo trì",
            "maintenance",
            "forbidden",
            "access denied",
        )
    )


def is_cloudflare_or_waf_block(
    resp: Any,
    body_text: str = "",
    content_type: str = "",
    *,
    secret_values: Iterable[Any] = (),
) -> tuple[bool, str, str]:
    """Detect Cloudflare JS/Managed Challenge, Bot Fight Mode, or WAF blocks.

    Returns `(is_waf_block, provider_label, redacted_html_title)`.
    """
    status_code = getattr(resp, "status_code", None)
    headers_obj = getattr(resp, "headers", None)
    cf_mitigated = _get_header_ci(headers_obj, "cf-mitigated").lower()
    cf_ray = _get_header_ci(headers_obj, "cf-ray")
    server_hdr = _get_header_ci(headers_obj, "server").lower()

    if not body_text and resp is not None:
        _, body_text = _extract_response_body_text(resp)
    title = extract_html_title(body_text, secret_values=secret_values)
    hay = f"{title}\n{str(body_text or '')[:1500]}".lower()

    cf_challenge_markers = (
        "just a moment",
        "attention required",
        "cf-browser-verification",
        "cf-error-details",
        "checking your browser",
        "enable javascript and cookies",
        "challenge-platform",
        "__cf_chl_",
        "error 1020",
        "error 1010",
        "cloudflare",
    )
    waf_markers = (
        "imunify360",
        "mod_security",
        "modsecurity",
        "aws waf",
        "awswaf",
        "sucuri",
        "wordfence",
        "access denied",
        "403 forbidden",
        "request blocked",
        "web application firewall",
    )

    if "challenge" in cf_mitigated:
        return True, "Cloudflare", title

    is_cf_header = ("cloudflare" in server_hdr) or bool(cf_ray)
    has_cf_marker = any(m in hay for m in cf_challenge_markers)
    has_waf_marker = any(m in hay for m in waf_markers)

    if is_cf_header and (status_code == 403 or has_cf_marker):
        return True, "Cloudflare", title
    if has_cf_marker and status_code in (403, 429, 503):
        return True, "Cloudflare", title
    if has_waf_marker and status_code == 403:
        return True, "WAF", title
    if status_code == 403 and ("text/html" in str(content_type or "").lower() or "<html" in hay or "forbidden" in hay):
        return False, "", title
    return False, "", title


def safe_parse_json_response(
    resp: Any,
    *,
    partner_name: str = "MXH",
    url: str = "",
    secret_values: Iterable[Any] = (),
    mask_replacements: dict[str, str] | None = None,
) -> tuple[bool, Any, str]:
    """Safely parse HTTP response JSON without ever surfacing raw JSONDecodeError strings.

    Distinguishes HTTP 403 Cloudflare/WAF/Access-Denied blocks from HTTP 502/503 maintenance
    and extracts a sanitized HTML `<title>` when available.

    Returns `(ok, parsed_data, vietnamese_error_message)`.
    """
    label = str(partner_name or "đối tác").strip() or "đối tác"
    masked_url = mask_url_secrets(
        url or str(getattr(resp, "url", "") or ""),
        secret_values,
        mask_replacements=mask_replacements,
    )
    if resp is None:
        logger.warning("[%s HTTP] Null response object url=%s", label, masked_url)
        return False, None, f"Máy chủ {label} không phản hồi (HTTP N/A)"

    status_code = getattr(resp, "status_code", None)
    status_disp = status_code if status_code is not None else "N/A"
    headers_obj = getattr(resp, "headers", None)
    content_type = _get_header_ci(headers_obj, "Content-Type")

    has_text, raw_text = _extract_response_body_text(resp)
    stripped = raw_text.strip() if has_text else ""

    if has_text and not stripped:
        logger.warning(
            "[%s HTTP Empty] status=%s url=%s content_type=%s body=<empty>",
            label,
            status_disp,
            masked_url or "<unknown>",
            content_type or "<unknown>",
        )
        if status_code == 403:
            return (
                False,
                None,
                f"Bị chặn truy cập hoặc phản hồi rỗng từ {label} (HTTP 403 Forbidden) — kiểm tra Cloudflare/WAF, IP whitelist hoặc cấu hình API",
            )
        return (
            False,
            None,
            f"Máy chủ {label} phản hồi rỗng (HTTP {status_disp}) — kiểm tra lại cấu hình/API đối tác",
        )

    parsed: Any = None
    try:
        json_fn = getattr(resp, "json", None)
        if callable(json_fn):
            parsed = json_fn()
        elif has_text:
            parsed = json.loads(stripped)
        else:
            return False, None, f"Máy chủ {label} không trả dữ liệu JSON (HTTP {status_disp})"
    except (ValueError, TypeError):
        snippet = redact_partner_secrets(
            stripped, secret_values, mask_replacements=mask_replacements
        )[:200].replace("\r", " ").replace("\n", " ")
        logger.warning(
            "[%s HTTP Non-JSON] status=%s url=%s content_type=%s body_preview=%r",
            label,
            status_disp,
            masked_url or "<unknown>",
            content_type or "<unknown>",
            snippet,
        )
        if not has_text or not stripped:
            return (
                False,
                None,
                f"Máy chủ {label} phản hồi rỗng (HTTP {status_disp}) — kiểm tra lại cấu hình/API đối tác",
            )

        is_cf_waf, waf_provider, title = is_cloudflare_or_waf_block(
            resp,
            stripped,
            content_type,
            secret_values=secret_values,
        )
        is_html = _is_html_or_maintenance_body(stripped, content_type)
        title_suffix = f": {title}" if title else ""

        if status_code == 403:
            if is_cf_waf:
                provider_lbl = "Cloudflare/WAF" if waf_provider == "Cloudflare" else (waf_provider or "Cloudflare/WAF")
                detail_lbl = title_suffix or " Forbidden"
                return (
                    False,
                    None,
                    f"Bị {provider_lbl} chặn khi gọi {label} (HTTP 403{detail_lbl}) — kiểm tra TLS/proxy (MXH_PROXY_URL), IP whitelist hoặc API URL",
                )
            detail_lbl = title_suffix or " Forbidden"
            return (
                False,
                None,
                f"Máy chủ {label} từ chối truy cập (HTTP 403{detail_lbl}) — kiểm tra WAF, IP whitelist hoặc cấu hình API",
            )

        if status_code == 401:
            return (
                False,
                None,
                f"Máy chủ {label} từ chối xác thực (HTTP 401{title_suffix}) — kiểm tra lại API Key/Token đối tác",
            )

        if status_code in (404, 405):
            return (
                False,
                None,
                f"Đường dẫn API {label} không hợp lệ hoặc sai phương thức (HTTP {status_disp}{title_suffix}) — kiểm tra lại API URL (/api/v2)",
            )

        if status_code in (502, 503, 504):
            hay_low = f"{title} {stripped[:600]}".lower()
            if is_cf_waf and any(
                k in hay_low
                for k in ("just a moment", "attention required", "checking your browser", "cf-browser-verification")
            ):
                return (
                    False,
                    None,
                    f"Bị Cloudflare/WAF chặn kiểm tra trình duyệt khi gọi {label} (HTTP {status_disp}{title_suffix}) — kiểm tra proxy (MXH_PROXY_URL) hoặc cấu hình API",
                )
            return (
                False,
                None,
                f"Máy chủ {label} trả về HTML/bảo trì (HTTP {status_disp}{title_suffix}) — kiểm tra lại cấu hình/API đối tác",
            )

        if is_html:
            if status_code == 200:
                return (
                    False,
                    None,
                    f"Máy chủ {label} trả về trang HTML thay vì JSON (HTTP 200{title_suffix}) — kiểm tra lại đường dẫn API URL (thiếu /api/v2?)",
                )
            return (
                False,
                None,
                f"Máy chủ {label} trả về HTML lỗi (HTTP {status_disp}{title_suffix}) — kiểm tra lại cấu hình/API đối tác",
            )

        return (
            False,
            None,
            f"Máy chủ {label} trả về dữ liệu không phải JSON (HTTP {status_disp}) — kiểm tra lại cấu hình/API đối tác",
        )
    except Exception as exc:
        safe_exc = redact_partner_secrets(str(exc), secret_values, mask_replacements=mask_replacements)
        snippet = redact_partner_secrets(
            stripped, secret_values, mask_replacements=mask_replacements
        )[:200].replace("\r", " ").replace("\n", " ")
        logger.warning(
            "[%s HTTP Parse Failure] status=%s url=%s content_type=%s err=%s body_preview=%r",
            label,
            status_disp,
            masked_url or "<unknown>",
            content_type or "<unknown>",
            safe_exc,
            snippet,
        )
        return (
            False,
            None,
            f"Lỗi đọc phản hồi máy chủ {label} (HTTP {status_disp}) — kiểm tra lại cấu hình/API đối tác",
        )

    if isinstance(status_code, int) and status_code >= 400 and parsed is None:
        return (
            False,
            None,
            f"Máy chủ {label} báo lỗi HTTP {status_code} — kiểm tra lại cấu hình/API đối tác",
        )
    return True, parsed, ""


def _cf_tls_fallback_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    data: Any = None,
    json_body: Any = None,
    params: Any = None,
    timeout: Any = (4, 8),
    proxy_url: str = "",
) -> tuple[Any, str]:
    """Attempt a Chrome-TLS-impersonated fallback via `curl_cffi` or `cloudscraper`.

    Never raises; returns `(response_obj, transport_name)` or `(None, "")`.
    """
    from services.http_pool import validate_outbound_url

    safe_url = validate_outbound_url(url, resolve_dns=True)
    proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None
    req_method = str(method or "POST").strip().upper()

    # Convert (connect, read) tuple cleanly for curl_cffi
    if isinstance(timeout, (tuple, list)) and len(timeout) == 2:
        timeout_val: Any = (float(timeout[0]), float(timeout[1]))
        timeout_scalar = float(timeout[1])
    elif isinstance(timeout, (int, float)) and timeout > 0:
        timeout_val = float(timeout)
        timeout_scalar = float(timeout)
    else:
        timeout_val = (4.0, 8.0)
        timeout_scalar = 8.0

    # 1. Preferred: curl_cffi Chrome TLS + HTTP/2 impersonation
    try:
        from curl_cffi import requests as curl_requests  # type: ignore

        for profile in ("chrome", "chrome124", "chrome120", "chrome110"):
            try:
                kw: dict[str, Any] = {
                    "headers": headers,
                    "data": data,
                    "json": json_body,
                    "params": params,
                    "timeout": timeout_val,
                    "impersonate": profile,
                    "allow_redirects": True,
                }
                if proxies:
                    kw["proxies"] = proxies
                resp = curl_requests.request(req_method, safe_url, **kw)
                return resp, f"curl_cffi:{profile}"
            except Exception as exc:
                msg_low = str(exc).lower()
                if "impersonate" in msg_low or "browser" in msg_low:
                    continue
                logger.debug("[MXH curl_cffi fallback failed] %s", redact_partner_secrets(str(exc), (proxy_url,)))
                break
    except ImportError:
        pass
    except Exception as exc:
        logger.debug("[MXH curl_cffi import/init failed] %s", redact_partner_secrets(str(exc), (proxy_url,)))

    # 2. Secondary: cloudscraper (if available)
    try:
        import cloudscraper  # type: ignore

        scraper = cloudscraper.create_scraper(browser={"browser": "chrome", "platform": "windows", "desktop": True})
        kw2: dict[str, Any] = {
            "headers": headers,
            "data": data,
            "json": json_body,
            "params": params,
            "timeout": timeout_scalar,
            "allow_redirects": True,
        }
        if proxies:
            kw2["proxies"] = proxies
        resp2 = scraper.request(req_method, safe_url, **kw2)
        return resp2, "cloudscraper"
    except ImportError:
        pass
    except Exception as exc:
        logger.debug("[MXH cloudscraper fallback failed] %s", redact_partner_secrets(str(exc), (proxy_url,)))

    return None, ""


_ORIG_CF_FALLBACK_FN = _cf_tls_fallback_request


def _resolve_patched_http_fn(http_fn: Any = None, post_fn: Any = None) -> Any:
    """Return caller-supplied `http_fn`/`post_fn` ONLY when monkeypatched away from `http_pool` originals."""
    from services import http_pool

    for fn in (post_fn, http_fn):
        if fn is None:
            continue
        if fn not in (http_pool.pooled_post, http_pool.pooled_get, http_pool.pooled_put, http_pool.pooled_delete, http_pool.pooled_request):
            return fn
    return None


def _is_transport_monkeypatched(req_lib: Any, post_fn: Any = None, http_fn: Any = None) -> bool:
    from services import http_pool

    if _resolve_patched_http_fn(http_fn=http_fn, post_fn=post_fn) is not None:
        return True
    orig_sess_req = getattr(http_pool, "_ORIG_SESSION_REQUEST", None)
    if orig_sess_req is not None and http_pool._SESSION.request is not orig_sess_req:
        return True
    if req_lib is not None:
        cand_post = getattr(req_lib, "post", None)
        if cand_post is not None and cand_post is not http_pool._ORIG_POST:
            return True
        cand_get = getattr(req_lib, "get", None)
        if cand_get is not None and cand_get is not http_pool._ORIG_GET:
            return True
        cand_req = getattr(req_lib, "request", None)
        if cand_req is not None and cand_req is not http_pool._ORIG_REQUEST:
            return True
    return False


def _extract_response_meta(
    resp: Any,
    *,
    secret_values: Iterable[Any] = (),
) -> dict[str, Any]:
    if resp is None:
        return {
            "status_code": None,
            "title": "",
            "cf_mitigated": "",
            "server": "",
            "content_type": "",
        }
    headers_obj = getattr(resp, "headers", None)
    _, body_text = _extract_response_body_text(resp)
    return {
        "status_code": getattr(resp, "status_code", None),
        "title": extract_html_title(body_text, secret_values=secret_values),
        "cf_mitigated": _get_header_ci(headers_obj, "cf-mitigated"),
        "server": _get_header_ci(headers_obj, "server"),
        "content_type": _get_header_ci(headers_obj, "Content-Type"),
    }


def mxh_partner_request(
    method: str,
    url: str,
    *,
    partner_name: str = "MXH",
    read_only: bool = True,
    max_retries: int | None = None,
    backoff_sec: float = 0.45,
    secret_values: Iterable[Any] = (),
    mask_replacements: dict[str, str] | None = None,
    requests_mod: Any = None,
    post_fn: Any = None,
    http_fn: Any = None,
    form_encoded: bool = True,
    proxy_url: str | None = None,
    allow_cf_fallback: bool = True,
    **req_kwargs: Any,
) -> dict[str, Any]:
    """Execute SMM Panel v2 (MXH/TangTim) request with:
    - SMM endpoint URL normalization (`normalize_mxh_api_url`)
    - Standard browser headers + `application/x-www-form-urlencoded` (`data=...`)
    - Optional `MXH_PROXY_URL` routing when set
    - Automatic Chrome TLS fallback (`curl_cffi` / `cloudscraper`) ONLY when primary hits HTTP 403 WAF/Cloudflare
    - Accurate 403 vs 502/503 error reporting with redacted `<title>` diagnostics
    - Zero blind retries for order creation (`read_only=False`) on Timeout/5xx/empty responses.
    """
    from services.http_pool import pooled_request

    req_lib = requests_mod or requests
    norm_url = normalize_mxh_api_url(url)
    if not norm_url:
        return {
            "ok": False,
            "response": None,
            "data": None,
            "error": f"Chưa cấu hình URL máy chủ {partner_name}",
            "status_code": None,
            "title": "",
            "transport": "none",
            "via_proxy": False,
            "cf_mitigated": "",
            "server": "",
            "content_type": "",
            "api_url": "",
            "latency_ms": 0,
        }

    eff_proxy = clean_secret_value(proxy_url) if proxy_url is not None else get_mxh_proxy_url()
    all_secrets = tuple(s for s in (*(secret_values or ()), eff_proxy) if clean_secret_value(s))

    req_kwargs = dict(req_kwargs)
    req_kwargs.setdefault("timeout", (4, 8))
    parsed_mxh = urlsplit(norm_url)
    origin_hdr = (
        f"{parsed_mxh.scheme}://{parsed_mxh.netloc}"
        if parsed_mxh.scheme and parsed_mxh.netloc
        else "https://tangtim.vn"
    )
    referer_hdr = f"{origin_hdr}/"
    if "headers" in req_kwargs and isinstance(req_kwargs["headers"], dict):
        req_kwargs["headers"] = build_partner_headers(
            req_kwargs["headers"],
            form_encoded=form_encoded,
            origin=origin_hdr,
            referer=referer_hdr,
        )
    else:
        req_kwargs["headers"] = build_partner_headers(
            form_encoded=form_encoded,
            origin=origin_hdr,
            referer=referer_hdr,
        )

    # SMM Panel v2 requires POST form-urlencoded (`data=`), never JSON body
    if "json" in req_kwargs and "data" not in req_kwargs:
        json_val = req_kwargs.pop("json")
        if isinstance(json_val, dict):
            req_kwargs["data"] = json_val

    if eff_proxy and "proxies" not in req_kwargs:
        req_kwargs["proxies"] = {"http": eff_proxy, "https": eff_proxy}

    patched_http_fn = _resolve_patched_http_fn(http_fn=http_fn, post_fn=post_fn)
    is_patched = _is_transport_monkeypatched(req_lib, post_fn=post_fn, http_fn=http_fn)
    cf_hook_patched = _cf_tls_fallback_request is not _ORIG_CF_FALLBACK_FN

    retries = (1 if max_retries is None else max(0, int(max_retries))) if read_only else 0
    total_attempts = 1 + retries
    masked_url = mask_url_secrets(norm_url, all_secrets, mask_replacements=mask_replacements)

    last_resp = None
    last_err = f"Không thể kết nối máy chủ {partner_name}"
    used_transport = "requests"
    t0 = time.monotonic()

    for attempt in range(total_attempts):
        try:
            call_kw = dict(req_kwargs)
            if patched_http_fn is not None:
                resp = patched_http_fn(norm_url, requests_mod=req_lib, **call_kw)
            else:
                if not is_patched:
                    call_kw["preserve_post_redirects"] = True
                resp = pooled_request(method.upper(), norm_url, requests_mod=req_lib, **call_kw)

            last_resp = resp
            ok_json, parsed, parse_err = safe_parse_json_response(
                resp,
                partner_name=partner_name,
                url=norm_url,
                secret_values=all_secrets,
                mask_replacements=mask_replacements,
            )
            status_code = getattr(resp, "status_code", None)

            # Automatic Chrome TLS fallback strictly on non-JSON HTTP 403 (or read-only CF 503) WAF blocks
            should_cf_fallback = False
            if not ok_json and allow_cf_fallback and ((not is_patched) or cf_hook_patched):
                if status_code == 403:
                    should_cf_fallback = True
                elif status_code == 503 and read_only:
                    is_cf_503, _, _ = is_cloudflare_or_waf_block(resp, secret_values=all_secrets)
                    should_cf_fallback = is_cf_503
            if should_cf_fallback:
                fb_resp, fb_transport = _cf_tls_fallback_request(
                    method.upper(),
                    norm_url,
                    headers=req_kwargs.get("headers"),
                    data=req_kwargs.get("data"),
                    params=req_kwargs.get("params"),
                    timeout=req_kwargs.get("timeout", (4, 8)),
                    proxy_url=eff_proxy,
                )
                if fb_resp is not None:
                    fb_ok, fb_parsed, fb_err = safe_parse_json_response(
                        fb_resp,
                        partner_name=partner_name,
                        url=norm_url,
                        secret_values=all_secrets,
                        mask_replacements=mask_replacements,
                    )
                    fb_status = getattr(fb_resp, "status_code", None)
                    if fb_ok or fb_status != 403:
                        resp = fb_resp
                        last_resp = fb_resp
                        ok_json = fb_ok
                        parsed = fb_parsed
                        parse_err = fb_err
                        status_code = fb_status
                        used_transport = fb_transport or "curl_cffi"

            if ok_json and (not isinstance(status_code, int) or status_code not in _TRANSIENT_HTTP_STATUSES):
                meta = _extract_response_meta(resp, secret_values=all_secrets)
                return {
                    "ok": True,
                    "response": resp,
                    "data": parsed,
                    "error": "",
                    "transport": used_transport,
                    "via_proxy": bool(eff_proxy),
                    "api_url": masked_url,
                    "latency_ms": int(round((time.monotonic() - t0) * 1000)),
                    **meta,
                }

            if ok_json and isinstance(status_code, int) and status_code in _TRANSIENT_HTTP_STATUSES:
                last_err = f"Máy chủ {partner_name} tạm quá tải (HTTP {status_code})"
            else:
                last_err = parse_err or f"Máy chủ {partner_name} trả lỗi HTTP {status_code or 'N/A'}"
                if not read_only:
                    meta = _extract_response_meta(resp, secret_values=all_secrets)
                    return {
                        "ok": False,
                        "response": resp,
                        "data": parsed,
                        "error": last_err,
                        "transport": used_transport,
                        "via_proxy": bool(eff_proxy),
                        "api_url": masked_url,
                        "latency_ms": int(round((time.monotonic() - t0) * 1000)),
                        **meta,
                    }
        except requests.exceptions.Timeout as exc:
            safe_exc = redact_partner_secrets(str(exc), all_secrets, mask_replacements=mask_replacements)
            logger.warning(
                "[%s HTTP Timeout] attempt=%s/%s url=%s err=%s",
                partner_name,
                attempt + 1,
                total_attempts,
                masked_url,
                safe_exc,
            )
            last_err = f"Máy chủ {partner_name} phản hồi quá thời gian (Timeout)"
            if not read_only:
                break
        except requests.exceptions.RequestException as exc:
            safe_exc = redact_partner_secrets(str(exc), all_secrets, mask_replacements=mask_replacements)
            logger.warning(
                "[%s HTTP Error] attempt=%s/%s url=%s err=%s",
                partner_name,
                attempt + 1,
                total_attempts,
                masked_url,
                safe_exc,
            )
            last_err = f"Lỗi kết nối máy chủ {partner_name}: {safe_exc}"
            if not read_only:
                break
        except Exception as exc:
            safe_exc = redact_partner_secrets(str(exc), all_secrets, mask_replacements=mask_replacements)
            logger.warning(
                "[%s Unexpected HTTP Error] attempt=%s/%s url=%s err=%s",
                partner_name,
                attempt + 1,
                total_attempts,
                masked_url,
                safe_exc,
            )
            last_err = f"Lỗi kết nối máy chủ {partner_name}: {safe_exc}"
            if not read_only:
                break

        if attempt + 1 < total_attempts and backoff_sec > 0:
            time.sleep(min(float(backoff_sec), 1.0))

    meta = _extract_response_meta(last_resp, secret_values=all_secrets)
    return {
        "ok": False,
        "response": last_resp,
        "data": None,
        "error": last_err,
        "transport": used_transport,
        "via_proxy": bool(eff_proxy),
        "api_url": masked_url,
        "latency_ms": int(round((time.monotonic() - t0) * 1000)),
        **meta,
    }


def diagnose_mxh_connection(
    *,
    api_url: str = "",
    api_key: str = "",
    action: str = "balance",
    usd_rate: float = 25500.0,
    cfg: dict | None = None,
    requests_mod: Any = None,
    timeout: Any = (4, 8),
) -> dict[str, Any]:
    """Read-only MXH partner connection diagnostic (ONLY calls `balance` or `services`, never `add`)."""
    tt_cfg = cfg.get("tangtim", {}) if isinstance(cfg, dict) and isinstance(cfg.get("tangtim"), dict) else {}
    norm_url, clean_key = resolve_tangtim_credentials(cfg, api_url=api_url, api_key=api_key)
    eff_action = "services" if str(action or "").strip().lower() == "services" else "balance"
    eff_proxy = get_mxh_proxy_url(cfg)

    if not norm_url:
        return {
            "ok": False,
            "success": False,
            "api_key_configured": bool(clean_key),
            "action_tested": eff_action,
            "api_url": "",
            "status_code": None,
            "title": "",
            "cf_mitigated": "",
            "server": "",
            "content_type": "",
            "transport": "none",
            "via_proxy": bool(eff_proxy),
            "latency_ms": 0,
            "error": "Chưa cấu hình URL API đối tác MXH.",
            "msg": "Chưa cấu hình URL API đối tác MXH.",
        }

    probe_key = clean_key or "probe_no_key_check"
    secret_tuple = (clean_key,) if clean_key else (probe_key,)
    res = mxh_partner_request(
        "POST",
        norm_url,
        partner_name="MXH",
        read_only=True,
        max_retries=0,
        secret_values=secret_tuple,
        requests_mod=requests_mod or requests,
        proxy_url=eff_proxy,
        data={"key": probe_key, "action": eff_action},
        timeout=timeout,
    )

    status_code = res.get("status_code")
    title = res.get("title") or ""
    transport = res.get("transport") or "requests"
    via_proxy = bool(res.get("via_proxy"))
    latency_ms = int(res.get("latency_ms") or 0)
    data = res.get("data")

    if not clean_key:
        if res.get("ok"):
            detail_msg = (
                f"Chưa cấu hình API Key TangTim (endpoint phản hồi HTTP {status_code or 200} via {transport}, {latency_ms}ms — chưa bị Cloudflare chặn)"
            )
        else:
            detail_msg = f"Chưa cấu hình API Key TangTim. Kết quả probe endpoint: {res.get('error') or f'HTTP {status_code}'}"
        return {
            "ok": False,
            "success": False,
            "api_key_configured": False,
            "action_tested": eff_action,
            "api_url": res.get("api_url") or norm_url,
            "status_code": status_code,
            "title": title,
            "cf_mitigated": res.get("cf_mitigated") or "",
            "server": res.get("server") or "",
            "content_type": res.get("content_type") or "",
            "transport": transport,
            "via_proxy": via_proxy,
            "latency_ms": latency_ms,
            "error": detail_msg,
            "msg": detail_msg,
        }

    if not res.get("ok"):
        err_txt = str(res.get("error") or f"HTTP {status_code or 'N/A'}")
        return {
            "ok": False,
            "success": False,
            "api_key_configured": True,
            "action_tested": eff_action,
            "api_url": res.get("api_url") or norm_url,
            "status_code": status_code,
            "title": title,
            "cf_mitigated": res.get("cf_mitigated") or "",
            "server": res.get("server") or "",
            "content_type": res.get("content_type") or "",
            "transport": transport,
            "via_proxy": via_proxy,
            "latency_ms": latency_ms,
            "error": err_txt,
            "msg": err_txt,
        }

    if eff_action == "services":
        if isinstance(data, list):
            msg = f"Kết nối MXH thành công (HTTP {status_code or 200} via {transport}, {latency_ms}ms) — {len(data)} dịch vụ"
            return {
                "ok": True,
                "success": True,
                "api_key_configured": True,
                "action_tested": "services",
                "api_url": res.get("api_url") or norm_url,
                "status_code": status_code,
                "title": title,
                "cf_mitigated": res.get("cf_mitigated") or "",
                "server": res.get("server") or "",
                "content_type": res.get("content_type") or "",
                "transport": transport,
                "via_proxy": via_proxy,
                "latency_ms": latency_ms,
                "services_count": len(data),
                "error": "",
                "msg": msg,
            }
        err_api = redact_partner_secrets(
            str((data or {}).get("error") or (data or {}).get("message") or "Phản hồi services không hợp lệ"),
            (clean_key,),
        )
        return {
            "ok": False,
            "success": False,
            "api_key_configured": True,
            "action_tested": "services",
            "api_url": res.get("api_url") or norm_url,
            "status_code": status_code,
            "title": title,
            "cf_mitigated": res.get("cf_mitigated") or "",
            "server": res.get("server") or "",
            "content_type": res.get("content_type") or "",
            "transport": transport,
            "via_proxy": via_proxy,
            "latency_ms": latency_ms,
            "error": err_api,
            "msg": f"HTTP {status_code or 'N/A'}: {err_api}",
        }

    # action == "balance"
    rate = float(usd_rate or tt_cfg.get("usd_rate") or 25500)
    ok_bal, bal_info, bal_err = parse_tangtim_balance_payload(
        data,
        usd_rate=rate,
        secret_values=(clean_key,),
    )
    if ok_bal and isinstance(bal_info, dict):
        bal_usd = bal_info["balance_usd"]
        bal_vnd = bal_info["balance_vnd"]
        bal_fmt = bal_info["balance_formatted"]
        currency = bal_info["currency"]
        if currency == "VND":
            bal_desc = f"{bal_fmt} (VND)"
        else:
            bal_desc = f"{bal_usd}$ (~{bal_fmt})"
        msg = f"Kết nối MXH thành công (HTTP {status_code or 200} via {transport}, {latency_ms}ms) — Số dư: {bal_desc}"
        return {
            "ok": True,
            "success": True,
            "api_key_configured": True,
            "action_tested": "balance",
            "api_url": res.get("api_url") or norm_url,
            "status_code": status_code,
            "title": title,
            "cf_mitigated": res.get("cf_mitigated") or "",
            "server": res.get("server") or "",
            "content_type": res.get("content_type") or "",
            "transport": transport,
            "via_proxy": via_proxy,
            "latency_ms": latency_ms,
            "balance_usd": bal_usd,
            "balance_vnd": bal_vnd,
            "balance_formatted": bal_fmt,
            "currency": currency,
            "error": "",
            "msg": msg,
        }

    err_msg = bal_err or redact_partner_secrets(f"Không đọc được số dư từ phản hồi HTTP {status_code or 'N/A'}", (clean_key,))
    return {
        "ok": False,
        "success": False,
        "api_key_configured": True,
        "action_tested": "balance",
        "api_url": res.get("api_url") or norm_url,
        "status_code": status_code,
        "title": title,
        "cf_mitigated": res.get("cf_mitigated") or "",
        "server": res.get("server") or "",
        "content_type": res.get("content_type") or "",
        "transport": transport,
        "via_proxy": via_proxy,
        "latency_ms": latency_ms,
        "error": err_msg,
        "msg": f"HTTP {status_code or 'N/A'}: {err_msg}",
    }


def parse_api_bool(val: Any, default: bool = False) -> bool:
    """Parse boolean values safely across JSON booleans, ints, and `"0"`/`"1"`/`"false"`/`"true"` strings."""
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    low = str(val).strip().lower()
    if low in ("1", "true", "yes", "y", "on"):
        return True
    if low in ("0", "false", "no", "n", "off", "none", "null", ""):
        return False
    return default


def parse_api_float(val: Any, default: float | None = None) -> float | None:
    """Parse numeric API value (including comma-separated strings) into a finite float."""
    if val is None or isinstance(val, (bool, dict, list, tuple, set)):
        return default
    if isinstance(val, (int, float)):
        f = float(val)
        return f if f == f and abs(f) != float("inf") else default
    txt = str(val).strip().replace(" ", "")
    if not txt:
        return default
    if "," in txt and "." in txt:
        txt = txt.replace(",", "")
    elif "," in txt and re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+", txt):
        txt = txt.replace(",", "")
    elif "," in txt:
        txt = txt.replace(",", ".")
    try:
        f = float(txt)
        return f if f == f and abs(f) != float("inf") else default
    except (TypeError, ValueError):
        return default


def parse_api_int(val: Any, default: int | None = None) -> int | None:
    """Parse numeric API value into int (supports float/string numbers like `"-2"` or `"1,000"`)."""
    f = parse_api_float(val, default=None)
    if f is None:
        return default
    try:
        return int(round(f)) if isinstance(val, float) or ("." in str(val)) else int(f)
    except (TypeError, ValueError, OverflowError):
        return default


def parse_tangtim_balance_payload(
    data: Any,
    *,
    usd_rate: float = 25500.0,
    secret_values: Iterable[Any] = (),
) -> tuple[bool, dict[str, Any] | None, str]:
    """Parse TangTim `action=balance` payload `{"balance": "...", "currency": "VND"|"USD"}`."""
    if not isinstance(data, dict):
        return False, None, "Phản hồi số dư MXH không hợp lệ"
    if data.get("error"):
        err = redact_partner_secrets(str(data.get("error")), secret_values)
        return False, None, err
    if data.get("balance") is None:
        msg = str(data.get("message") or "").strip()
        return False, None, redact_partner_secrets(msg or "Không đọc được số dư đối tác MXH", secret_values)

    raw_bal = parse_api_float(data.get("balance"), default=None)
    if raw_bal is None:
        return False, None, "Giá trị số dư đối tác MXH không hợp lệ"

    currency = str(data.get("currency") or "USD").strip().upper()
    rate = float(usd_rate or 25500.0)
    if currency == "VND":
        bal_vnd = int(round(raw_bal))
        bal_usd = round(raw_bal / rate, 4) if rate > 0 else 0.0
    else:
        bal_usd = round(raw_bal, 4)
        bal_vnd = int(round(raw_bal * rate))

    return True, {
        "raw_balance": raw_bal,
        "currency": currency,
        "balance_vnd": bal_vnd,
        "balance_usd": bal_usd,
        "balance_formatted": f"{bal_vnd:,}".replace(",", ".") + "đ",
    }, ""


def parse_tangtim_service_item(item: Any) -> dict[str, Any] | None:
    """Normalize a single TangTim `action=services` object `{service, name, type, category, rate, min, max, refill}`."""
    if not isinstance(item, dict):
        return None
    raw_sid = item.get("service") if item.get("service") is not None else item.get("service_id")
    sid_str = str(raw_sid or "").strip()
    if not sid_str:
        return None
    sid_int = parse_api_int(sid_str, default=None)
    service_val: int | str = sid_int if (sid_int is not None and sid_int > 0) else sid_str

    rate_val = parse_api_float(item.get("rate"), default=0.0) or 0.0
    min_val = parse_api_int(item.get("min"), default=10)
    if min_val is None or min_val < 1:
        min_val = 10
    max_val = parse_api_int(item.get("max"), default=1000000)
    if max_val is None or max_val < min_val:
        max_val = max(min_val, 1000000)

    out: dict[str, Any] = {
        "service": service_val,
        "service_id": service_val,
        "name": str(item.get("name") or "").strip(),
        "type": str(item.get("type") or "Default").strip() or "Default",
        "category": str(item.get("category") or "").strip(),
        "rate": rate_val,
        "min": min_val,
        "max": max_val,
        "refill": parse_api_bool(item.get("refill"), default=False),
    }
    if "is_maintenance" in item:
        out["is_maintenance"] = parse_api_bool(item.get("is_maintenance"), default=False)
    if "cancel" in item:
        out["cancel"] = parse_api_bool(item.get("cancel"), default=False)
    if "dripfeed" in item:
        out["dripfeed"] = parse_api_bool(item.get("dripfeed"), default=False)
    for opt_k in ("description", "details", "action"):
        if opt_k in item and item.get(opt_k) is not None:
            out[opt_k] = item.get(opt_k)
    return out


def parse_tangtim_services_response(
    data: Any,
    *,
    secret_values: Iterable[Any] = (),
) -> tuple[bool, list[dict[str, Any]], str]:
    """Parse TangTim `action=services` list or `{"error": "..."}` response cleanly."""
    if isinstance(data, dict):
        if data.get("error"):
            return False, [], redact_partner_secrets(str(data.get("error")), secret_values)
        nested = data.get("services") or data.get("data")
        if isinstance(nested, list):
            data = nested
        else:
            msg = str(data.get("message") or "").strip()
            return False, [], redact_partner_secrets(msg or "Phản hồi danh mục dịch vụ MXH không hợp lệ", secret_values)
    if not isinstance(data, list):
        return False, [], "Phản hồi danh mục dịch vụ MXH không phải danh sách"
    parsed = [norm for item in data if (norm := parse_tangtim_service_item(item)) is not None]
    return True, parsed, ""


def parse_tangtim_add_response(
    data: Any,
    *,
    status_code: int | None = 200,
    secret_values: Iterable[Any] = (),
) -> tuple[bool, Any, str]:
    """Parse TangTim `action=add` response (`{"order": 99999}` vs `{"error": "..."}`)."""
    if not isinstance(data, dict):
        return False, None, "Máy chủ MXH trả phản hồi tạo đơn không hợp lệ"
    if data.get("error"):
        return False, None, redact_partner_secrets(str(data.get("error")), secret_values)
    order_val = data.get("order")
    order_str = str(order_val).strip() if order_val is not None else ""
    if (status_code is None or status_code == 200) and order_str and order_str != "0":
        return True, order_val, ""
    fallback = (
        data.get("message")
        or (f"HTTP {status_code}" if isinstance(status_code, int) and status_code >= 400 else "Không thể khởi tạo tiến trình MXH")
    )
    return False, None, redact_partner_secrets(str(fallback), secret_values)


_TT_COMPLETED_STATUSES = frozenset({
    "completed", "complete", "hoàn thành", "hoan thanh", "success", "done", "finish", "finished", "da chay",
})
_TT_PARTIAL_STATUSES = frozenset({
    "partial", "hoàn thành một phần", "hoan thanh mot phan",
})
_TT_CANCELED_STATUSES = frozenset({
    "canceled", "cancelled", "refunded", "failed", "error",
    "hủy", "đã hủy", "huy", "da huy", "hoàn tiền", "hoan tien",
})
_TT_IN_PROGRESS_STATUSES = frozenset({
    "in progress", "running", "đang chạy", "dang chay",
})
_TT_PROCESSING_STATUSES = frozenset({"processing"})
_TT_PENDING_STATUSES = frozenset({"pending", "queued"})


def normalize_tangtim_order_status(raw_status: Any) -> dict[str, Any]:
    """Map TangTim API v2 statuses (`Pending`, `Processing`, `In progress`, `Completed`, `Partial`, `Canceled`)
    to canonical web internal statuses. Strictly ONLY `Completed` maps to `COMPLETED` (100%)."""
    raw = str(raw_status or "").strip()
    norm = re.sub(r"[\s_-]+", " ", raw.lower()).strip()

    if norm in _TT_COMPLETED_STATUSES:
        return {
            "raw_status": raw,
            "canonical_status": "Completed",
            "internal_status": "COMPLETED",
            "partner_status": "SUCCESS",
            "is_completed": True,
        }
    if norm in _TT_PARTIAL_STATUSES:
        return {
            "raw_status": raw,
            "canonical_status": "Partial",
            "internal_status": "MANUAL_REVIEW",
            "partner_status": "PARTIAL",
            "is_completed": False,
        }
    if norm in _TT_CANCELED_STATUSES:
        return {
            "raw_status": raw,
            "canonical_status": "Canceled",
            "internal_status": "FAILED",
            "partner_status": "FAILED",
            "is_completed": False,
        }
    if norm in _TT_IN_PROGRESS_STATUSES:
        return {
            "raw_status": raw,
            "canonical_status": "In progress",
            "internal_status": "PROCESSING",
            "partner_status": "PROCESSING",
            "is_completed": False,
        }
    if norm in _TT_PROCESSING_STATUSES:
        return {
            "raw_status": raw,
            "canonical_status": "Processing",
            "internal_status": "PROCESSING",
            "partner_status": "PROCESSING",
            "is_completed": False,
        }
    if norm in _TT_PENDING_STATUSES:
        return {
            "raw_status": raw,
            "canonical_status": "Pending",
            "internal_status": "PROCESSING",
            "partner_status": "PENDING",
            "is_completed": False,
        }
    return {
        "raw_status": raw,
        "canonical_status": raw or "Unknown",
        "internal_status": None,
        "partner_status": None,
        "is_completed": False,
    }


def parse_tangtim_status_entry(
    info: Any,
    *,
    quantity: int = 0,
    secret_values: Iterable[Any] = (),
) -> dict[str, Any]:
    """Parse `{charge, start_count, status, remains}` (clamping negative `remains` like `-2` to `0`)."""
    if not isinstance(info, dict):
        return {"ok": False, "error": "Phản hồi trạng thái đơn không hợp lệ"}
    if info.get("error"):
        return {"ok": False, "error": redact_partner_secrets(str(info.get("error")), secret_values)}

    qty = max(0, int(quantity or 0))
    charge_val = parse_api_float(info.get("charge"), default=None)
    currency = str(info.get("currency") or "").strip().upper()

    raw_sc = parse_api_int(info.get("start_count"), default=None)
    start_count = max(0, raw_sc) if raw_sc is not None else None

    raw_rem = parse_api_int(info.get("remains"), default=None)
    # Clamp negative `remains` (e.g. "-2" on over-delivery) to 0 so customer UI never shows <0 or >100%
    remains = max(0, raw_rem) if raw_rem is not None else None

    mapped = normalize_tangtim_order_status(info.get("status"))
    is_completed = bool(mapped["is_completed"])

    if is_completed:
        remains = 0
        delivered = qty if qty > 0 else 0
        progress = 100
    else:
        if qty > 0 and remains is not None:
            clamped_rem = min(qty, remains)
            delivered = max(0, min(qty, qty - clamped_rem))
            progress = max(0, min(99, int(round(delivered * 100 / qty))))
        else:
            delivered = None
            progress = 0 if mapped["canonical_status"] == "Canceled" else None

    return {
        "ok": True,
        "error": "",
        "charge": charge_val,
        "currency": currency,
        "start_count": start_count,
        "raw_remains": raw_rem,
        "remains": remains,
        "delivered": delivered,
        "progress": progress,
        **mapped,
    }


def tangtim_check_orders_status_request(
    order_ids: str | int | Iterable[Any],
    *,
    api_url: str,
    api_key: str,
    requests_mod: Any = None,
    http_fn: Any = None,
    timeout: Any = (3, 8),
) -> dict[str, dict[str, Any]]:
    """Query TangTim `action=status` for single `order` or batched `orders` (up to 100 IDs per request)."""
    norm_url = normalize_mxh_api_url(api_url)
    clean_key = clean_secret_value(api_key)
    if not norm_url or not clean_key:
        return {}

    if isinstance(order_ids, (str, int)):
        raw_list = [p.strip() for p in str(order_ids).split(",") if p.strip()]
    else:
        raw_list = [str(i).strip() for i in (order_ids or ()) if str(i).strip()]

    # Deduplicate preserving order
    clean_ids: list[str] = []
    seen: set[str] = set()
    for oid in raw_list:
        if oid not in seen:
            seen.add(oid)
            clean_ids.append(oid)
    if not clean_ids:
        return {}

    results: dict[str, dict[str, Any]] = {}
    for idx in range(0, len(clean_ids), 100):
        chunk = clean_ids[idx : idx + 100]
        if len(chunk) == 1:
            payload = {"key": clean_key, "action": "status", "order": chunk[0]}
        else:
            payload = {"key": clean_key, "action": "status", "orders": ",".join(chunk)}

        res = mxh_partner_request(
            "POST",
            norm_url,
            partner_name="MXH",
            read_only=True,
            secret_values=(clean_key,),
            requests_mod=requests_mod,
            http_fn=http_fn,
            form_encoded=True,
            data=payload,
            timeout=timeout,
        )
        if not res.get("ok"):
            continue
        data = res.get("data")
        if not isinstance(data, dict):
            continue

        if len(chunk) == 1:
            if chunk[0] in data and isinstance(data[chunk[0]], dict):
                results[chunk[0]] = data[chunk[0]]
            elif not data.get("error"):
                results[chunk[0]] = data
        else:
            # Batch returns { "123": {...}, "456": {"error": "..."} }
            has_id_keys = any(str(k).strip() in seen for k in data.keys())
            if data.get("error") and not has_id_keys:
                continue
            for k, v in data.items():
                k_str = str(k).strip()
                if isinstance(v, dict) and k_str:
                    results[k_str] = v

    return results


def _normalize_id_list(raw_ids: Any) -> tuple[bool, list[str]]:
    """Return `(is_single_input, deduplicated_id_list)`."""
    if raw_ids is None:
        return True, []
    if isinstance(raw_ids, (int, str)):
        parts = [p.strip() for p in str(raw_ids).split(",") if p.strip()]
        is_single = isinstance(raw_ids, int) or ("," not in str(raw_ids) and len(parts) <= 1)
        seen: set[str] = set()
        out = [p for p in parts if not (p in seen or seen.add(p))]
        return is_single, out
    seen_seq: set[str] = set()
    out_seq: list[str] = []
    for item in raw_ids:
        s = str(item or "").strip()
        if s and s not in seen_seq:
            seen_seq.add(s)
            out_seq.append(s)
    return False, out_seq


def _extract_nested_error(val: Any, secret_values: Iterable[Any] = ()) -> str:
    if isinstance(val, dict) and val.get("error"):
        return redact_partner_secrets(str(val.get("error")), secret_values)
    return ""


def tangtim_create_refill_request(
    order_ids: str | int | Iterable[Any],
    *,
    api_url: str,
    api_key: str,
    requests_mod: Any = None,
    http_fn: Any = None,
    timeout: Any = (4, 8),
) -> dict[str, Any]:
    """Create refill(s) via TangTim `action=refill` (`order` single or `orders` up to 100 IDs).
    Write action: NEVER retries blindly. Handles both dict and array responses with item `{"error": ...}`.
    """
    norm_url = normalize_mxh_api_url(api_url)
    clean_key = clean_secret_value(api_key)
    if not norm_url or not clean_key:
        return {"ok": False, "refill": None, "results": [], "succeeded": [], "failed": [], "error": "Chưa cấu hình API Key hoặc URL TangTim."}

    is_single, clean_ids = _normalize_id_list(order_ids)
    if not clean_ids:
        return {"ok": False, "refill": None, "results": [], "succeeded": [], "failed": [], "error": "Thiếu mã đơn TangTim để bảo hành (refill)."}

    results: list[dict[str, Any]] = []
    succeeded: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    raw_responses: list[Any] = []
    top_errors: list[str] = []

    for idx in range(0, len(clean_ids), 100):
        chunk = clean_ids[idx : idx + 100]
        use_single_param = is_single and len(chunk) == 1
        payload = (
            {"key": clean_key, "action": "refill", "order": chunk[0]}
            if use_single_param
            else {"key": clean_key, "action": "refill", "orders": ",".join(chunk)}
        )

        res = mxh_partner_request(
            "POST",
            norm_url,
            partner_name="MXH",
            read_only=False,
            secret_values=(clean_key,),
            requests_mod=requests_mod,
            http_fn=http_fn,
            form_encoded=True,
            data=payload,
            timeout=timeout,
        )
        if not res.get("ok"):
            err_txt = str(res.get("error") or "Lỗi kết nối máy chủ MXH")
            top_errors.append(err_txt)
            for oid in chunk:
                row = {"order": oid, "ok": False, "refill": None, "error": err_txt}
                results.append(row)
                failed.append(row)
            continue

        data = res.get("data")
        raw_responses.append(data)

        if isinstance(data, dict):
            top_err = _extract_nested_error(data, (clean_key,))
            if top_err:
                top_errors.append(top_err)
                for oid in chunk:
                    row = {"order": oid, "ok": False, "refill": None, "error": top_err}
                    results.append(row)
                    failed.append(row)
            elif "refill" in data:
                ref_raw = data.get("refill")
                nested_err = _extract_nested_error(ref_raw, (clean_key,))
                if nested_err or not ref_raw:
                    err_txt = nested_err or "Không tạo được yêu cầu refill"
                    row = {"order": chunk[0], "ok": False, "refill": None, "error": err_txt}
                    results.append(row)
                    failed.append(row)
                    top_errors.append(err_txt)
                else:
                    row = {"order": chunk[0], "ok": True, "refill": str(ref_raw).strip(), "error": ""}
                    results.append(row)
                    succeeded.append(row)
            else:
                # Dict keyed by order id?
                matched_any = False
                for oid in chunk:
                    if oid in data and isinstance(data[oid], dict):
                        matched_any = True
                        sub = data[oid]
                        sub_err = _extract_nested_error(sub, (clean_key,)) or _extract_nested_error(sub.get("refill"), (clean_key,))
                        if sub_err:
                            row = {"order": oid, "ok": False, "refill": None, "error": sub_err}
                            results.append(row)
                            failed.append(row)
                        else:
                            ref_val = sub.get("refill")
                            row = {"order": oid, "ok": bool(ref_val), "refill": str(ref_val).strip() if ref_val else None, "error": "" if ref_val else "Thiếu mã refill"}
                            results.append(row)
                            (succeeded if row["ok"] else failed).append(row)
                if not matched_any:
                    err_txt = "Phản hồi refill không hợp lệ"
                    top_errors.append(err_txt)
                    for oid in chunk:
                        row = {"order": oid, "ok": False, "refill": None, "error": err_txt}
                        results.append(row)
                        failed.append(row)
        elif isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                oid_val = str(item.get("order") or "").strip()
                item_err = _extract_nested_error(item, (clean_key,)) or _extract_nested_error(item.get("refill"), (clean_key,))
                ref_val = item.get("refill")
                if item_err:
                    row = {"order": oid_val, "ok": False, "refill": None, "error": item_err}
                    results.append(row)
                    failed.append(row)
                elif ref_val is not None and str(ref_val).strip() and str(ref_val).strip() != "0":
                    row = {"order": oid_val, "ok": True, "refill": str(ref_val).strip(), "error": ""}
                    results.append(row)
                    succeeded.append(row)
                else:
                    row = {"order": oid_val, "ok": False, "refill": None, "error": "Không tạo được yêu cầu refill"}
                    results.append(row)
                    failed.append(row)
        else:
            err_txt = "Phản hồi refill không hợp lệ"
            top_errors.append(err_txt)
            for oid in chunk:
                row = {"order": oid, "ok": False, "refill": None, "error": err_txt}
                results.append(row)
                failed.append(row)

    first_refill = succeeded[0]["refill"] if len(succeeded) == 1 and is_single else None
    overall_ok = len(succeeded) > 0 and (not is_single or len(failed) == 0)
    overall_err = ""
    if not overall_ok:
        overall_err = top_errors[0] if top_errors else (failed[0]["error"] if failed else "Không tạo được yêu cầu refill")

    return {
        "ok": overall_ok,
        "refill": first_refill,
        "results": results,
        "succeeded": succeeded,
        "failed": failed,
        "error": overall_err,
        "raw": raw_responses[0] if len(raw_responses) == 1 else raw_responses,
    }


def tangtim_check_refill_status_request(
    refill_ids: str | int | Iterable[Any],
    *,
    api_url: str,
    api_key: str,
    requests_mod: Any = None,
    http_fn: Any = None,
    timeout: Any = (4, 8),
) -> dict[str, Any]:
    """Query refill status via TangTim `action=refill_status` (`refill` single or `refills` up to 100 IDs).
    Read-only: allows 1x fast retry on transient network/5xx. Handles dict and array responses with `{"error": ...}`.
    """
    norm_url = normalize_mxh_api_url(api_url)
    clean_key = clean_secret_value(api_key)
    if not norm_url or not clean_key:
        return {"ok": False, "status": "", "results": [], "by_id": {}, "error": "Chưa cấu hình API Key hoặc URL TangTim."}

    is_single, clean_ids = _normalize_id_list(refill_ids)
    if not clean_ids:
        return {"ok": False, "status": "", "results": [], "by_id": {}, "error": "Thiếu mã refill để kiểm tra."}

    results: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    raw_responses: list[Any] = []
    top_errors: list[str] = []

    for idx in range(0, len(clean_ids), 100):
        chunk = clean_ids[idx : idx + 100]
        use_single_param = is_single and len(chunk) == 1
        payload = (
            {"key": clean_key, "action": "refill_status", "refill": chunk[0]}
            if use_single_param
            else {"key": clean_key, "action": "refill_status", "refills": ",".join(chunk)}
        )

        res = mxh_partner_request(
            "POST",
            norm_url,
            partner_name="MXH",
            read_only=True,
            secret_values=(clean_key,),
            requests_mod=requests_mod,
            http_fn=http_fn,
            form_encoded=True,
            data=payload,
            timeout=timeout,
        )
        if not res.get("ok"):
            err_txt = str(res.get("error") or "Lỗi kết nối máy chủ MXH")
            top_errors.append(err_txt)
            for rid in chunk:
                row = {"refill": rid, "ok": False, "status": "", "error": err_txt}
                results.append(row)
                by_id[rid] = row
            continue

        data = res.get("data")
        raw_responses.append(data)

        if isinstance(data, dict):
            top_err = _extract_nested_error(data, (clean_key,))
            if top_err:
                top_errors.append(top_err)
                for rid in chunk:
                    row = {"refill": rid, "ok": False, "status": "", "error": top_err}
                    results.append(row)
                    by_id[rid] = row
            elif "status" in data:
                st_raw = data.get("status")
                nested_err = _extract_nested_error(st_raw, (clean_key,))
                if nested_err:
                    row = {"refill": chunk[0], "ok": False, "status": "", "error": nested_err}
                    top_errors.append(nested_err)
                else:
                    row = {"refill": chunk[0], "ok": bool(st_raw), "status": str(st_raw or "").strip(), "error": "" if st_raw else "Không có trạng thái refill"}
                results.append(row)
                by_id[chunk[0]] = row
            else:
                matched_any = False
                for rid in chunk:
                    if rid in data and isinstance(data[rid], dict):
                        matched_any = True
                        sub = data[rid]
                        sub_err = _extract_nested_error(sub, (clean_key,)) or _extract_nested_error(sub.get("status"), (clean_key,))
                        if sub_err:
                            row = {"refill": rid, "ok": False, "status": "", "error": sub_err}
                        else:
                            st_val = str(sub.get("status") or "").strip()
                            row = {"refill": rid, "ok": bool(st_val), "status": st_val, "error": "" if st_val else "Không có trạng thái refill"}
                        results.append(row)
                        by_id[rid] = row
                if not matched_any:
                    err_txt = "Phản hồi trạng thái refill không hợp lệ"
                    top_errors.append(err_txt)
                    for rid in chunk:
                        row = {"refill": rid, "ok": False, "status": "", "error": err_txt}
                        results.append(row)
                        by_id[rid] = row
        elif isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                rid_val = str(item.get("refill") or "").strip()
                item_err = _extract_nested_error(item, (clean_key,)) or _extract_nested_error(item.get("status"), (clean_key,))
                st_val = item.get("status")
                if item_err:
                    row = {"refill": rid_val, "ok": False, "status": "", "error": item_err}
                elif st_val is not None and str(st_val).strip():
                    row = {"refill": rid_val, "ok": True, "status": str(st_val).strip(), "error": ""}
                else:
                    row = {"refill": rid_val, "ok": False, "status": "", "error": "Không có trạng thái refill"}
                results.append(row)
                if rid_val:
                    by_id[rid_val] = row
        else:
            err_txt = "Phản hồi trạng thái refill không hợp lệ"
            top_errors.append(err_txt)
            for rid in chunk:
                row = {"refill": rid, "ok": False, "status": "", "error": err_txt}
                results.append(row)
                by_id[rid] = row

    any_ok = any(r.get("ok") for r in results)
    overall_ok = any_ok and (not is_single or len(top_errors) == 0)
    single_status = results[0]["status"] if (is_single and len(results) == 1 and results[0].get("ok")) else ""
    overall_err = ""
    if not overall_ok:
        overall_err = top_errors[0] if top_errors else next((r["error"] for r in results if r.get("error")), "Không kiểm tra được trạng thái refill")

    return {
        "ok": overall_ok,
        "status": single_status,
        "results": results,
        "by_id": by_id,
        "error": overall_err,
        "raw": raw_responses[0] if len(raw_responses) == 1 else raw_responses,
    }


def safe_partner_request(
    method: str,
    url: str,
    *,
    partner_name: str = "MXH",
    read_only: bool = True,
    max_retries: int | None = None,
    backoff_sec: float = 0.45,
    secret_values: Iterable[Any] = (),
    mask_replacements: dict[str, str] | None = None,
    requests_mod: Any = None,
    http_fn: Any = None,
    form_encoded: bool = False,
    **req_kwargs: Any,
) -> tuple[bool, Any, Any, str]:
    """Execute partner HTTP request with standard headers, URL normalization, safe JSON parsing,
    and smart 1x retry strictly for idempotent read-only operations.

    Returns `(ok, response_obj, parsed_json, error_msg)`.
    """
    from services.http_pool import pooled_request

    req_lib = requests_mod or requests
    is_mxh = str(partner_name or "").strip().upper() == "MXH"
    norm_url = normalize_mxh_api_url(url) if is_mxh else normalize_partner_url(url)
    if not norm_url:
        return False, None, None, f"Chưa cấu hình URL máy chủ {partner_name}"

    if is_mxh:
        res = mxh_partner_request(
            method,
            norm_url,
            partner_name=partner_name,
            read_only=read_only,
            max_retries=max_retries,
            backoff_sec=backoff_sec,
            secret_values=secret_values,
            mask_replacements=mask_replacements,
            requests_mod=req_lib,
            http_fn=http_fn,
            form_encoded=form_encoded,
            **req_kwargs,
        )
        return bool(res.get("ok")), res.get("response"), res.get("data"), str(res.get("error") or "")

    req_kwargs = dict(req_kwargs)
    req_kwargs.setdefault("timeout", (4, 8))
    if "headers" in req_kwargs and isinstance(req_kwargs["headers"], dict):
        req_kwargs["headers"] = build_partner_headers(req_kwargs["headers"], form_encoded=form_encoded)
    else:
        req_kwargs["headers"] = build_partner_headers(form_encoded=form_encoded)

    patched_http_fn = _resolve_patched_http_fn(http_fn=http_fn)
    retries = (1 if max_retries is None else max(0, int(max_retries))) if read_only else 0
    total_attempts = 1 + retries
    masked_url = mask_url_secrets(norm_url, secret_values, mask_replacements=mask_replacements)

    last_resp = None
    last_err = f"Không thể kết nối máy chủ {partner_name}"

    for attempt in range(total_attempts):
        try:
            if patched_http_fn is not None:
                resp = patched_http_fn(norm_url, requests_mod=req_lib, **req_kwargs)
            else:
                resp = pooled_request(method.upper(), norm_url, requests_mod=req_lib, **req_kwargs)
            last_resp = resp
            ok_json, parsed, parse_err = safe_parse_json_response(
                resp,
                partner_name=partner_name,
                url=norm_url,
                secret_values=secret_values,
                mask_replacements=mask_replacements,
            )
            status_code = getattr(resp, "status_code", None)
            if ok_json and (not isinstance(status_code, int) or status_code not in _TRANSIENT_HTTP_STATUSES):
                return True, resp, parsed, ""
            if ok_json and isinstance(status_code, int) and status_code in _TRANSIENT_HTTP_STATUSES:
                last_err = f"Máy chủ {partner_name} tạm quá tải (HTTP {status_code})"
            else:
                last_err = parse_err or f"Máy chủ {partner_name} trả lỗi HTTP {status_code or 'N/A'}"
                # If non-empty JSON wasn't parsed because HTTP 401/403/400 HTML or 5xx:
                if not read_only:
                    return False, resp, parsed, last_err
        except requests.exceptions.Timeout as exc:
            safe_exc = redact_partner_secrets(str(exc), secret_values, mask_replacements=mask_replacements)
            logger.warning(
                "[%s HTTP Timeout] attempt=%s/%s url=%s err=%s",
                partner_name,
                attempt + 1,
                total_attempts,
                masked_url,
                safe_exc,
            )
            last_err = f"Máy chủ {partner_name} phản hồi quá thời gian (Timeout)"
            if not read_only:
                return False, None, None, last_err
        except requests.exceptions.RequestException as exc:
            safe_exc = redact_partner_secrets(str(exc), secret_values, mask_replacements=mask_replacements)
            logger.warning(
                "[%s HTTP Error] attempt=%s/%s url=%s err=%s",
                partner_name,
                attempt + 1,
                total_attempts,
                masked_url,
                safe_exc,
            )
            last_err = f"Lỗi kết nối máy chủ {partner_name}: {safe_exc}"
            if not read_only:
                return False, None, None, last_err
        except Exception as exc:
            safe_exc = redact_partner_secrets(str(exc), secret_values, mask_replacements=mask_replacements)
            logger.warning(
                "[%s Unexpected HTTP Error] attempt=%s/%s url=%s err=%s",
                partner_name,
                attempt + 1,
                total_attempts,
                masked_url,
                safe_exc,
            )
            last_err = f"Lỗi kết nối máy chủ {partner_name}: {safe_exc}"
            if not read_only:
                return False, None, None, last_err

        if attempt + 1 < total_attempts and backoff_sec > 0:
            time.sleep(min(float(backoff_sec), 1.0))

    return False, last_resp, None, last_err
