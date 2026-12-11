"""Shared resilient HTTP/JSON utilities for external partner APIs.

Provides:
- Config/env secret and base URL normalization (strips whitespace/newlines/trailing slash).
- Browser-compatible standard headers (Accept: application/json + Chrome User-Agent) so
  upstream WAF/Cloudflare does not reject default python-requests with blank/HTML 403/503.
- Secret redaction so API keys/tokens never appear in logs or returned error messages.
- Safe JSON response parsing that never raises raw `Expecting value: line 1 column 1 (char 0)`,
  logging diagnostics safely and returning clear Vietnamese error descriptions.
- Smart retry ONLY for idempotent read-only operations (1 fast backoff within 15s cap);
  write/order-add requests must never blindly retry on ambiguous response errors.
"""

from __future__ import annotations

import json
import logging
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
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
    "User-Agent": DEFAULT_PARTNER_USER_AGENT,
}

_TRANSIENT_HTTP_STATUSES = frozenset({429, 502, 503, 504})
_SENSITIVE_QUERY_KEYS = frozenset({
    "key", "api_key", "apikey", "token", "access_token", "secret", "password", "pass", "sign",
})
_INLINE_SECRET_RE = re.compile(
    r"(?i)((?:key|api[_-]?key|apikey|token|access_token|secret|password|x-api-token|authorization)"
    r"\s*[=:]\s*(?:bearer\s+|apikey\s+)?)([^\s&\"',;}{]+)"
)
_TG_BOT_SECRET_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]{10,}")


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
    *,
    mask_replacements: dict[str, str] | None = None,
) -> str:
    """Scrub explicit secrets, query tokens, and Telegram bot tokens from log/error strings."""
    s = str(text or "")
    if not s:
        return ""
    if isinstance(mask_replacements, dict):
        for raw_sec, replacement in mask_replacements.items():
            sec = clean_secret_value(raw_sec)
            if sec and len(sec) >= 4:
                s = s.replace(sec, str(replacement))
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
    *,
    mask_replacements: dict[str, str] | None = None,
) -> str:
    """Mask sensitive query parameters and secret substrings in a URL for safe logging."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw)
        if parsed.query:
            pairs = parse_qsl(parsed.query, keep_blank_values=True)
            masked_pairs = [
                (k, "[REDACTED]" if str(k).strip().lower() in _SENSITIVE_QUERY_KEYS else v)
                for k, v in pairs
            ]
            raw = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(masked_pairs), parsed.fragment))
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
        marker in low[:400]
        for marker in (
            "<html",
            "</html>",
            "bad gateway",
            "service unavailable",
            "gateway time-out",
            "cloudflare",
            "attention required",
            "just a moment",
            "bảo trì",
            "maintenance",
        )
    )


def safe_parse_json_response(
    resp: Any,
    *,
    partner_name: str = "MXH",
    url: str = "",
    secret_values: Iterable[Any] = (),
    mask_replacements: dict[str, str] | None = None,
) -> tuple[bool, Any, str]:
    """Safely parse HTTP response JSON without ever surfacing raw JSONDecodeError strings.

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
    content_type = ""
    if hasattr(headers_obj, "get"):
        content_type = str(headers_obj.get("Content-Type") or headers_obj.get("content-type") or "").strip()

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
        snippet = redact_partner_secrets(stripped, secret_values, mask_replacements=mask_replacements)[:200].replace("\r", " ").replace("\n", " ")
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
        if _is_html_or_maintenance_body(stripped, content_type):
            return (
                False,
                None,
                f"Máy chủ {label} trả về HTML/bảo trì (HTTP {status_disp}) — kiểm tra lại cấu hình/API đối tác",
            )
        return (
            False,
            None,
            f"Máy chủ {label} trả về dữ liệu không phải JSON (HTTP {status_disp}) — kiểm tra lại cấu hình/API đối tác",
        )
    except Exception as exc:
        safe_exc = redact_partner_secrets(str(exc), secret_values, mask_replacements=mask_replacements)
        snippet = redact_partner_secrets(stripped, secret_values, mask_replacements=mask_replacements)[:200].replace("\r", " ").replace("\n", " ")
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
    norm_url = normalize_partner_url(url)
    if not norm_url:
        return False, None, None, f"Chưa cấu hình URL máy chủ {partner_name}"

    req_kwargs = dict(req_kwargs)
    req_kwargs.setdefault("timeout", (4, 8))
    if "headers" in req_kwargs and isinstance(req_kwargs["headers"], dict):
        req_kwargs["headers"] = build_partner_headers(req_kwargs["headers"], form_encoded=form_encoded)
    else:
        req_kwargs["headers"] = build_partner_headers(form_encoded=form_encoded)

    retries = (1 if max_retries is None else max(0, int(max_retries))) if read_only else 0
    total_attempts = 1 + retries
    masked_url = mask_url_secrets(norm_url, secret_values, mask_replacements=mask_replacements)

    last_resp = None
    last_err = f"Không thể kết nối máy chủ {partner_name}"

    for attempt in range(total_attempts):
        try:
            if callable(http_fn):
                resp = http_fn(norm_url, requests_mod=req_lib, **req_kwargs)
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
