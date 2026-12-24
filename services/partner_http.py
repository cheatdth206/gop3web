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

    path = parsed.path.rstrip("/")
    if path in ("", "/"):
        path = "/api/v2"
    elif is_tangtim_host and path.lower() == "/api":
        path = "/api/v2"

    return urlunsplit((scheme, parsed.netloc, path, parsed.query, parsed.fragment))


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


def _strip_user_agent_header(headers: dict[str, str] | None) -> dict[str, str] | None:
    """Remove explicit User-Agent so curl_cffi `impersonate='chrome'` keeps its native UA + Client Hints."""
    if not isinstance(headers, dict):
        return None
    cleaned: dict[str, str] = {}
    for k, v in headers.items():
        if str(k).strip().lower() == "user-agent":
            continue
        if v is not None:
            cleaned[str(k)] = str(v)
    return cleaned


def build_partner_headers(
    extra_headers: dict[str, str] | None = None,
    *,
    accept: str = "application/json, text/plain, */*",
    form_encoded: bool = False,
) -> dict[str, str]:
    """Build standard browser-like headers preserving any caller overrides."""
    merged = {
        "Accept": accept,
        "Accept-Language": DEFAULT_PARTNER_HEADERS["Accept-Language"],
        "User-Agent": DEFAULT_PARTNER_USER_AGENT,
    }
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


def curl_cffi_available() -> bool:
    """True only if `curl_cffi` really imports (no silent fallback to `requests` unnoticed)."""
    try:
        import curl_cffi  # type: ignore  # noqa: F401

        return True
    except Exception:
        return False


def classify_waf_block(
    status_code: Any = None,
    title: str = "",
    server: str = "",
    cf_mitigated: str = "",
    body_text: str = "",
) -> tuple[str, str]:
    """Return `(kind, vietnamese_hint)` explaining WHY a 403/503 was returned.

    kinds: `cf_challenge` (Just a moment... JS/TLS challenge), `ip_blocked` (Access denied / 1020 /
    1006-1010: IP AWS/Vercel bị chặn), `waf` (other WAF), or `""` when not a block.
    """
    try:
        code = int(status_code) if status_code is not None else 0
    except (TypeError, ValueError):
        code = 0
    if code not in (403, 429, 503):
        return "", ""
    hay = f"{title}\n{str(body_text or '')[:1500]}".lower()
    cfm = str(cf_mitigated or "").lower()
    if "challenge" in cfm or "just a moment" in hay or "checking your browser" in hay or "challenge-platform" in hay:
        return (
            "cf_challenge",
            "Cloudflare JS/TLS Challenge ('Just a moment...') — cần TLS impersonation (curl_cffi) hoặc MXH_PROXY_URL",
        )
    if (
        "access denied" in hay
        or "error 1020" in hay
        or "error code: 1020" in hay
        or any(f"error {n}" in hay for n in (1006, 1007, 1008, 1009, 1010))
        or "banned your access" in hay
    ):
        return (
            "ip_blocked",
            "Cloudflare chặn IP (Access denied / 1020) — IP AWS/Vercel bị cấm, cần MXH_PROXY_URL (proxy IP sạch) hoặc nhờ tangtim.vn whitelist IP",
        )
    if "cloudflare" in str(server or "").lower() or "cloudflare" in hay:
        return "waf", "Cloudflare/WAF chặn (không rõ loại) — thử MXH_PROXY_URL hoặc kiểm tra API URL"
    if code == 403:
        return "waf", "Máy chủ từ chối 403 — kiểm tra WAF, IP whitelist, API URL"
    return "", ""


def _waf_diag_suffix(resp: Any, body_text: str, title: str) -> str:
    """` | Server=... | cf-mitigated=... | <hint>` suffix for 403 messages."""
    headers_obj = getattr(resp, "headers", None)
    server = _get_header_ci(headers_obj, "server")
    cfm = _get_header_ci(headers_obj, "cf-mitigated")
    _, hint = classify_waf_block(getattr(resp, "status_code", None), title, server, cfm, body_text)
    parts = []
    if server:
        parts.append(f"Server={server[:40]}")
    if cfm:
        parts.append(f"cf-mitigated={cfm[:40]}")
    if hint:
        parts.append(hint)
    return (" | " + " | ".join(parts)) if parts else ""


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
    server_hdr = redact_partner_secrets(
        _get_header_ci(headers_obj, "Server"),
        secret_values,
        mask_replacements=mask_replacements,
    )
    cf_mitigated_hdr = redact_partner_secrets(
        _get_header_ci(headers_obj, "cf-mitigated"),
        secret_values,
        mask_replacements=mask_replacements,
    )

    has_text, raw_text = _extract_response_body_text(resp)
    stripped = raw_text.strip() if has_text else ""
    title_for_log = extract_html_title(stripped, secret_values=secret_values) if stripped else ""
    preview_200 = (
        redact_partner_secrets(stripped, secret_values, mask_replacements=mask_replacements)[:200]
        .replace("\r", " ")
        .replace("\n", " ")
        if stripped
        else ""
    )

    if has_text and not stripped:
        logger.warning(
            "[%s HTTP Empty] status=%s url=%s content_type=%s title=%r server=%r cf_mitigated=%r body_preview=%r",
            label,
            status_disp,
            masked_url or "<unknown>",
            content_type or "<unknown>",
            "",
            server_hdr,
            cf_mitigated_hdr,
            "",
        )
        if status_code == 403:
            return (
                False,
                None,
                f"Bị chặn truy cập hoặc phản hồi rỗng từ {label} (HTTP 403 Forbidden{_waf_diag_suffix(resp, '', '')}) — kiểm tra Cloudflare/WAF, IP whitelist hoặc cấu hình API",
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
        logger.warning(
            "[%s HTTP Non-JSON] status=%s url=%s content_type=%s title=%r server=%r cf_mitigated=%r body_preview=%r",
            label,
            status_disp,
            masked_url or "<unknown>",
            content_type or "<unknown>",
            title_for_log,
            server_hdr,
            cf_mitigated_hdr,
            preview_200,
        )
        if not has_text or not stripped:
            if status_code == 403:
                return (
                    False,
                    None,
                    f"Bị chặn truy cập hoặc phản hồi rỗng từ {label} (HTTP 403 Forbidden{_waf_diag_suffix(resp, '', '')}) — kiểm tra Cloudflare/WAF, IP whitelist hoặc cấu hình API",
                )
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
                    f"Bị {provider_lbl} chặn khi gọi {label} (HTTP 403{detail_lbl}{_waf_diag_suffix(resp, stripped, title)}) — kiểm tra TLS/proxy (MXH_PROXY_URL), IP whitelist hoặc API URL",
                )
            detail_lbl = title_suffix or " Forbidden"
            return (
                False,
                None,
                f"Máy chủ {label} từ chối truy cập (HTTP 403{detail_lbl}{_waf_diag_suffix(resp, stripped, title)}) — kiểm tra WAF, IP whitelist hoặc cấu hình API",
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
        logger.warning(
            "[%s HTTP Parse Failure] status=%s url=%s content_type=%s title=%r server=%r cf_mitigated=%r err=%s body_preview=%r",
            label,
            status_disp,
            masked_url or "<unknown>",
            content_type or "<unknown>",
            title_for_log,
            server_hdr,
            cf_mitigated_hdr,
            safe_exc,
            preview_200,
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
    if (isinstance(parsed, dict) and parsed.get("error")) or (isinstance(status_code, int) and status_code >= 400):
        json_preview = preview_200 or redact_partner_secrets(
            json.dumps(parsed, ensure_ascii=False, default=str),
            secret_values,
            mask_replacements=mask_replacements,
        )[:200]
        logger.warning(
            "[%s HTTP JSON Error] status=%s url=%s content_type=%s title=%r server=%r cf_mitigated=%r body_preview=%r",
            label,
            status_disp,
            masked_url or "<unknown>",
            content_type or "<unknown>",
            title_for_log,
            server_hdr,
            cf_mitigated_hdr,
            json_preview,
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
    strict_curl: bool = False,
    secret_values: Iterable[Any] = (),
) -> tuple[Any, str]:
    """Execute request via `curl_cffi` (`impersonate='chrome'`, never overriding User-Agent).

    When `strict_curl=True` (primary MXH transport when `MXH_PREFER_CURL_CFFI` is enabled),
    errors are raised cleanly so `mxh_partner_request` never silently falls back to `requests`.
    """
    from services.http_pool import validate_outbound_url

    safe_url = validate_outbound_url(url, resolve_dns=True)
    proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None
    req_method = str(method or "POST").strip().upper()
    redacted_secrets = tuple(s for s in (*(secret_values or ()), proxy_url) if s)
    masked_url = mask_url_secrets(safe_url, redacted_secrets)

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

    # CRITICAL: NEVER override User-Agent when impersonate="chrome" is active!
    impersonate_headers = _strip_user_agent_header(headers)

    # 1. Preferred: curl_cffi Chrome TLS + HTTP/2 impersonation
    try:
        from curl_cffi import requests as curl_requests  # type: ignore

        for profile in ("chrome", "chrome124", "chrome120", "chrome110"):
            try:
                kw: dict[str, Any] = {
                    "headers": impersonate_headers,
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
                safe_exc = redact_partner_secrets(str(exc), redacted_secrets)
                logger.warning(
                    "[MXH curl_cffi Error] profile=%s method=%s url=%s err=%s",
                    profile,
                    req_method,
                    masked_url,
                    safe_exc,
                )
                if strict_curl:
                    if "timeout" in type(exc).__name__.lower() or "timed out" in msg_low or "curl: (28)" in msg_low:
                        raise requests.exceptions.Timeout(safe_exc) from exc
                    raise requests.exceptions.ConnectionError(safe_exc) from exc
                break
    except ImportError as exc:
        safe_exc = redact_partner_secrets(str(exc), redacted_secrets)
        logger.warning("[MXH curl_cffi Unavailable] %s", safe_exc)
        if strict_curl:
            raise requests.exceptions.ConnectionError(f"curl_cffi không khả dụng: {safe_exc}") from exc
    except requests.exceptions.RequestException:
        raise
    except Exception as exc:
        safe_exc = redact_partner_secrets(str(exc), redacted_secrets)
        logger.warning("[MXH curl_cffi Init Error] url=%s err=%s", masked_url, safe_exc)
        if strict_curl:
            raise requests.exceptions.ConnectionError(safe_exc) from exc

    if strict_curl:
        raise requests.exceptions.ConnectionError("curl_cffi không hỗ trợ profile Chrome impersonate")

    # 2. Secondary fallback only for non-strict 403 retry: cloudscraper (if available)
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
    if orig_sess_req is not None and http_pool._SESSION.request != orig_sess_req:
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


def _prefer_curl_cffi_setting() -> bool:
    raw = str(os.environ.get("MXH_PREFER_CURL_CFFI", "1")).strip().lower()
    return raw not in ("0", "false", "no", "off")


def _prefer_curl_cffi_enabled() -> bool:
    return _prefer_curl_cffi_setting() and curl_cffi_available()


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
    _mxh_origin_hdrs = {"Origin": "https://tangtim.vn", "Referer": "https://tangtim.vn/"}
    if "headers" in req_kwargs and isinstance(req_kwargs["headers"], dict):
        req_kwargs["headers"] = build_partner_headers(
            {**_mxh_origin_hdrs, **req_kwargs["headers"]}, form_encoded=form_encoded
        )
    else:
        req_kwargs["headers"] = build_partner_headers(_mxh_origin_hdrs, form_encoded=form_encoded)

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
            resp = None
            # Prefer Chrome TLS impersonation (curl_cffi) for real (unpatched) transport
            if (
                patched_http_fn is None
                and not is_patched
                and allow_cf_fallback
                and not cf_hook_patched
                and _prefer_curl_cffi_setting()
            ):
                used_transport = "curl_cffi"
                pref_resp, pref_transport = _cf_tls_fallback_request(
                    method.upper(),
                    norm_url,
                    headers=req_kwargs.get("headers"),
                    data=req_kwargs.get("data"),
                    params=req_kwargs.get("params"),
                    timeout=req_kwargs.get("timeout", (4, 8)),
                    proxy_url=eff_proxy,
                    strict_curl=True,
                    secret_values=all_secrets,
                )
                resp = pref_resp
                used_transport = pref_transport or "curl_cffi"
            if resp is not None:
                pass
            elif patched_http_fn is not None:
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

            # Automatic Chrome TLS fallback strictly on non-JSON HTTP 403 Cloudflare/WAF blocks
            if (
                read_only
                and not ok_json
                and status_code == 403
                and allow_cf_fallback
                and ((not is_patched) or cf_hook_patched)
                and not str(used_transport).startswith(("curl_cffi", "cloudscraper"))
            ):
                fb_resp, fb_transport = _cf_tls_fallback_request(
                    method.upper(),
                    norm_url,
                    headers=req_kwargs.get("headers"),
                    data=req_kwargs.get("data"),
                    params=req_kwargs.get("params"),
                    timeout=req_kwargs.get("timeout", (4, 8)),
                    proxy_url=eff_proxy,
                    secret_values=all_secrets,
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


def diagnose_mxh_connection(**kwargs: Any) -> dict[str, Any]:
    """Read-only MXH diagnostic + WAF classification (`waf_kind`, `waf_hint`, `curl_cffi_available`)."""
    diag = _diagnose_mxh_connection_core(**kwargs)
    try:
        kind, hint = ("", "")
        if not diag.get("ok"):
            kind, hint = classify_waf_block(
                diag.get("status_code"),
                diag.get("title") or "",
                diag.get("server") or "",
                diag.get("cf_mitigated") or "",
                diag.get("error") or "",
            )
        diag["waf_kind"] = kind
        diag["waf_hint"] = hint
        diag["curl_cffi_available"] = curl_cffi_available()
        if hint and hint not in str(diag.get("error") or ""):
            extra = f" | Title={diag.get('title') or 'N/A'} | Server={diag.get('server') or 'N/A'} | cf-mitigated={diag.get('cf_mitigated') or 'N/A'} | {hint}"
            if not diag.get("curl_cffi_available"):
                extra += " | CẢNH BÁO: curl_cffi chưa được cài/import được, đang dùng requests"
            diag["error"] = str(diag.get("error") or "") + extra
            diag["msg"] = diag["error"]
    except Exception:
        pass
    return diag


def _diagnose_mxh_connection_core(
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
    norm_url = normalize_mxh_api_url(api_url or tt_cfg.get("api_url"), DEFAULT_MXH_API_URL)
    clean_key = clean_secret_value(api_key or tt_cfg.get("api_key") or os.environ.get("TANGTIM_API_KEY") or "")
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
    if isinstance(data, dict) and data.get("balance") is not None and not data.get("error"):
        try:
            raw_bal = float(data.get("balance") or 0)
        except (TypeError, ValueError):
            raw_bal = 0.0
        currency = str(data.get("currency") or "USD").strip().upper()
        rate = float(usd_rate or tt_cfg.get("usd_rate") or 25500)
        if currency == "VND":
            bal_vnd = int(round(raw_bal))
            bal_usd = round(raw_bal / rate, 4) if rate > 0 else 0.0
        else:
            bal_usd = round(raw_bal, 4)
            bal_vnd = int(round(raw_bal * rate))
        bal_fmt = f"{bal_vnd:,}".replace(",", ".") + "đ"
        msg = f"Kết nối MXH thành công (HTTP {status_code or 200} via {transport}, {latency_ms}ms) — Số dư: {bal_usd}$ (~{bal_fmt})"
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

    api_err = ""
    if isinstance(data, dict):
        api_err = str(data.get("error") or data.get("message") or "").strip()
    err_msg = redact_partner_secrets(api_err or f"Không đọc được số dư từ phản hồi HTTP {status_code or 'N/A'}", (clean_key,))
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
    is_patched = _is_transport_monkeypatched(req_lib, http_fn=http_fn)
    cf_hook_patched = _cf_tls_fallback_request is not _ORIG_CF_FALLBACK_FN
    retries = (1 if max_retries is None else max(0, int(max_retries))) if read_only else 0
    total_attempts = 1 + retries
    masked_url = mask_url_secrets(norm_url, secret_values, mask_replacements=mask_replacements)

    last_resp = None
    last_err = f"Không thể kết nối máy chủ {partner_name}"

    for attempt in range(total_attempts):
        try:
            used_cf_tls = False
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
            if (
                read_only
                and not ok_json
                and status_code == 403
                and ((not is_patched) or cf_hook_patched)
                and not used_cf_tls
            ):
                fb_resp, _fb_transport = _cf_tls_fallback_request(
                    method.upper(),
                    norm_url,
                    headers=req_kwargs.get("headers"),
                    data=req_kwargs.get("data"),
                    params=req_kwargs.get("params"),
                    timeout=req_kwargs.get("timeout", (4, 8)),
                    secret_values=secret_values,
                )
                if fb_resp is not None:
                    fb_ok, fb_parsed, fb_err = safe_parse_json_response(
                        fb_resp,
                        partner_name=partner_name,
                        url=norm_url,
                        secret_values=secret_values,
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
            if ok_json and (not isinstance(status_code, int) or status_code not in _TRANSIENT_HTTP_STATUSES):
                return True, resp, parsed, ""
            if ok_json and isinstance(status_code, int) and status_code in _TRANSIENT_HTTP_STATUSES:
                last_err = f"Máy chủ {partner_name} tạm quá tải (HTTP {status_code})"
            else:
                last_err = parse_err or f"Máy chủ {partner_name} trả lỗi HTTP {status_code or 'N/A'}"
                # Never retry static-key auth rejections (401) or non-idempotent requests
                if not read_only or status_code == 401:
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
