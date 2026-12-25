"""
Centralized input validation, sanitization, SSRF guard, and secret-masking helpers.
Located at top-level `validation.py` (never inside a `utils/` package, to avoid shadowing `utils.py`).
"""

from __future__ import annotations

import copy
import ipaddress
import math
import os
import re
import socket
import urllib.parse
from datetime import datetime, timedelta, timezone

VN_TZ = timezone(timedelta(hours=7))

SECRET_MASK = "********"

_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata.goog",
    "metadata",
    "instance-data",
    "169.254.169.254",
    "0.0.0.0",
    "::1",
    "::",
}

_BLOCKED_HOST_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".localdomain",
    ".home.arpa",
    ".corp",
    ".lan",
)

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_json_dict(req) -> dict:
    """Safely parse Flask request JSON body, always returning a dict (never crashing on [], 123, 'str', None)."""
    if req is None:
        return {}
    try:
        data = req.get_json(silent=True)
    except Exception:
        data = None
    return data if isinstance(data, dict) else {}


def safe_str(val, max_len: int = 500, default: str = "", strip: bool = True) -> str:
    """Safely coerce primitive values to bounded string; cleanly reject dicts/lists/bools/None without AttributeError."""
    if val is None or isinstance(val, (bool, dict, list, tuple, set, bytes, bytearray)):
        return default
    if isinstance(val, float):
        if not math.isfinite(val):
            return default
        s = str(int(val)) if val.is_integer() else str(val)
    else:
        s = str(val)
    if strip:
        s = s.strip()
    if max_len is not None and max_len >= 0:
        s = s[:max_len]
    return s if s else default


def safe_int(val, default: int = 0, min_v: int = 0, max_v: int = 10_000_000) -> int:
    """Safely parse bounded finite integer, rejecting bool, NaN, Infinity, huge ints (e.g. 10**25), and non-numeric values."""
    if val is None or isinstance(val, (bool, dict, list, tuple, set)):
        return default
    parsed = None
    if isinstance(val, int):
        parsed = val
    elif isinstance(val, float):
        if not math.isfinite(val) or not val.is_integer():
            return default
        try:
            parsed = int(val)
        except (ValueError, OverflowError):
            return default
    elif isinstance(val, str):
        s = val.strip()
        if not s or len(s) > 32:
            return default
        if re.fullmatch(r"[+-]?[0-9]+", s):
            try:
                parsed = int(s)
            except (ValueError, OverflowError):
                return default
        else:
            return default
    else:
        return default

    if parsed < min_v or parsed > max_v:
        return default
    return parsed


def parse_strict_int_bounded(
    val,
    min_v: int = 0,
    max_v: int = 500_000_000,
    label: str = "Giá trị",
    allow_formatted: bool = False,
) -> tuple[bool, int, str]:
    """Strictly parse a bounded integer for API inputs, returning (ok, int_val, error_msg)."""
    if val is None or isinstance(val, (bool, dict, list, tuple, set)):
        return False, 0, f"{label} không hợp lệ."
    parsed = None
    if isinstance(val, int):
        parsed = val
    elif isinstance(val, float):
        if not math.isfinite(val) or not val.is_integer():
            return False, 0, f"{label} phải là số nguyên hợp lệ."
        try:
            parsed = int(val)
        except (ValueError, OverflowError):
            return False, 0, f"{label} vượt quá giới hạn cho phép."
    elif isinstance(val, str):
        s = val.strip()
        if not s or len(s) > 32:
            return False, 0, f"{label} không hợp lệ."
        if allow_formatted and re.fullmatch(r"[0-9]{1,3}([.,])[0-9]{3}(?:\1[0-9]{3})*", s):
            s = re.sub(r"[.,]", "", s)
        if not re.fullmatch(r"[+-]?[0-9]+", s):
            return False, 0, f"{label} phải là số nguyên hợp lệ."
        try:
            parsed = int(s)
        except (ValueError, OverflowError):
            return False, 0, f"{label} vượt quá giới hạn cho phép."
    else:
        return False, 0, f"{label} không hợp lệ."

    if parsed < min_v:
        return False, 0, f"{label} tối thiểu là {min_v:,}."
    if parsed > max_v:
        return False, 0, f"{label} vượt quá giới hạn tối đa ({max_v:,})."
    return True, parsed, ""


def safe_float(val, default: float = 0.0, min_v: float = -1e9, max_v: float = 1e9) -> float:
    """Safely parse finite bounded float, rejecting bool, NaN, Infinity, and out-of-range numbers."""
    if val is None or isinstance(val, (bool, dict, list, tuple, set)):
        return default
    try:
        if isinstance(val, str):
            s = val.strip()
            if not s or len(s) > 40:
                return default
            f = float(s)
        elif isinstance(val, (int, float)):
            f = float(val)
        else:
            return default
    except (ValueError, TypeError, OverflowError):
        return default
    if not math.isfinite(f) or f < min_v or f > max_v:
        return default
    return f


def safe_amount(val, min_v: int = 0, max_v: int = 500_000_000, default: int = 0) -> int:
    """Finite bounded integer currency amount (VND)."""
    return safe_int(val, default=default, min_v=min_v, max_v=max_v)


def parse_ts_seconds(val, default: float = 0.0) -> float:
    """
    Parse timestamps cleanly into UTC epoch seconds (float).
    Supports:
    - int/float epoch seconds or epoch milliseconds (>= 1e12)
    - datetime (naive assumed VN_TZ GMT+7, aware converted to UTC)
    - 'YYYY-MM-DD HH:MM:SS' (assumed VN_TZ GMT+7)
    - ISO-8601 strings (with 'Z' or timezone offset)
    - numeric strings
    Never raises ValueError/TypeError.
    """
    if val is None or isinstance(val, (bool, dict, list, tuple, set)):
        return float(default)
    if isinstance(val, (int, float)):
        if not math.isfinite(val) or val <= 0:
            return float(default)
        return float(val) / 1000.0 if val >= 1e12 else float(val)
    if isinstance(val, datetime):
        dt = val if val.tzinfo is not None else val.replace(tzinfo=VN_TZ)
        return float(dt.astimezone(timezone.utc).timestamp())
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return float(default)
        # Numeric string
        if re.fullmatch(r"\d+(?:\.\d+)?", s):
            try:
                num = float(s)
                if math.isfinite(num) and num > 0:
                    return num / 1000.0 if num >= 1e12 else num
            except (ValueError, OverflowError):
                pass
        # ISO-8601 string
        iso = s[:-1] + "+00:00" if s.endswith("Z") else s
        dt = None
        try:
            dt = datetime.fromisoformat(iso)
        except ValueError:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
                try:
                    dt = datetime.strptime(s, fmt)
                    break
                except ValueError:
                    continue
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=VN_TZ)
            return float(dt.astimezone(timezone.utc).timestamp())
    return float(default)


def sanitize_csv_cell(val):
    """Defend CSV exports against spreadsheet Formula Injection (=, +, -, @, tab, CR)."""
    if val is None:
        return ""
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return val
    s = str(val)
    if s and (s[0] in _CSV_FORMULA_PREFIXES or s.lstrip(" ")[0:1] in _CSV_FORMULA_PREFIXES):
        return "'" + s
    return s


def _is_ip_blocked(ip_obj) -> bool:
    """Return True if IP address is non-public (private, loopback, link-local, multicast, reserved, unspecified)."""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    )


def is_safe_public_http_url(url: str) -> tuple[bool, str]:
    """
    Validate an HTTP(S) URL against SSRF attacks:
    - Scheme must be http or https
    - Hostname must be public (reject localhost, .local, .internal, metadata IPs, private/loopback/link-local CIDRs)
    - All DNS-resolved A/AAAA records must be globally routable public IPs
    """
    if not isinstance(url, str):
        return False, "URL không hợp lệ."
    raw = url.strip()
    if not raw or len(raw) > 2048 or any(ch.isspace() for ch in raw):
        return False, "URL không hợp lệ."
    try:
        parsed = urllib.parse.urlparse(raw)
    except Exception:
        return False, "URL không đúng định dạng."

    if parsed.scheme not in ("http", "https"):
        return False, "Chỉ hỗ trợ giao thức http:// hoặc https://."
    if parsed.username or parsed.password:
        return False, "URL không được chứa thông tin xác thực."

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False, "Thiếu tên miền trong URL."
    if host in _BLOCKED_HOSTNAMES or any(host.endswith(suf) for suf in _BLOCKED_HOST_SUFFIXES):
        return False, "URL nội bộ không được phép truy cập."

    port = parsed.port
    if port is not None and port not in (80, 443):
        return False, "Cổng kết nối không được phép."

    # Reject explicit IP literals if private/internal
    try:
        ip_lit = ipaddress.ip_address(host)
        if _is_ip_blocked(ip_lit):
            return False, "Địa chỉ IP nội bộ không được phép truy cập."
        return True, ""
    except ValueError:
        pass

    # Reject decimal/octal/hex obfuscated IP literals like http://2130706433 or http://0x7f000001
    if re.fullmatch(r"(?:0x[0-9a-f]+|\d+)", host):
        return False, "Địa chỉ host không hợp lệ."
    if "." not in host:
        return False, "Tên miền không hợp lệ."

    # Resolve DNS and ensure EVERY returned IP is strictly public
    try:
        infos = socket.getaddrinfo(host, port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError:
        return False, "Không thể phân giải tên miền."

    if not infos:
        return False, "Không tìm thấy địa chỉ IP công khai cho tên miền."

    for _family, _socktype, _proto, _canonname, sockaddr in infos:
        ip_str = sockaddr[0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            return False, "Địa chỉ IP phân giải không hợp lệ."
        if _is_ip_blocked(ip_obj):
            return False, "Tên miền trỏ tới địa chỉ nội bộ không được phép truy cập."

    return True, ""


def is_masked_secret(val) -> bool:
    """Return True if value is a placeholder mask ('********', '••••', '••••••••1234', '****1234')."""
    if not isinstance(val, str):
        return False
    s = val.strip()
    if not s:
        return False
    if set(s) <= {"*", "•"}:
        return True
    return ("••" in s) or ("****" in s)


def mask_last4_secret(val) -> str:
    """Mask a secret keeping only its last 4 characters as '••••••••xxxx' (or '••••••••' if <= 4 chars)."""
    s = str(val or "").strip()
    if not s:
        return ""
    if is_masked_secret(s):
        return s
    if len(s) <= 4:
        return "••••••••"
    return "••••••••" + s[-4:]


_TOP_LEVEL_SECRET_KEYS = {
    "admin_password",
    "cron_secret_key",
}

_BANK_API_SECRET_PATHS = frozenset({
    ("payment", "bank_api_key"),
    ("payment", "thueapibank_token"),
    ("payment", "thueapibank", "token"),
})

_NESTED_SECRET_PATHS = (
    ("autonhanh", "password"),
    ("autonhanh", "api_token"),
    ("autonhanh", "token"),
    ("tangtim", "api_key"),
    ("payment", "bank_api_key"),
    ("payment", "thueapibank_token"),
    ("payment", "thueapibank", "token"),
    ("payment", "thueapibank", "signature"),
    ("github", "token"),
    ("telegram", "bot_token"),
    ("telegram", "webhook_secret"),
    ("telegram", "customer_webhook_secret"),
    ("api_tokens", "locket_bearer"),
    ("api_tokens", "locket_refresh_token"),
    ("api_tokens", "firebase_appcheck"),
    ("api_tokens", "firebase_instance_id_token"),
    ("api_tokens", "firebase_web_api_key"),
    ("locket", "bearer_token"),
    ("locket", "refresh_token"),
    ("locket", "appcheck_token"),
    ("security", "cf_turnstile_secret"),
)


def _rewrite_config_secrets(cfg: dict, replacement: str, keep_bank_last4: bool = False) -> dict:
    if not isinstance(cfg, dict):
        return {}
    out = copy.deepcopy(cfg)
    for k in _TOP_LEVEL_SECRET_KEYS:
        if out.get(k):
            out[k] = replacement
    for path in _NESTED_SECRET_PATHS:
        cur = out
        for seg in path[:-1]:
            nxt = cur.get(seg)
            if not isinstance(nxt, dict):
                cur = None
                break
            cur = nxt
        if isinstance(cur, dict) and cur.get(path[-1]):
            if keep_bank_last4 and path in _BANK_API_SECRET_PATHS:
                cur[path[-1]] = mask_last4_secret(cur[path[-1]])
            else:
                cur[path[-1]] = replacement
    return out


def mask_config_secrets(cfg: dict) -> dict:
    """Return a deep copy of config with secrets masked ('••••••••xxxx' for Bank API keys, '********' for others)."""
    return _rewrite_config_secrets(cfg, SECRET_MASK, keep_bank_last4=True)


def redact_config_secrets_for_backup(cfg: dict) -> dict:
    """Return a deep copy of config with all secrets stripped to '' before pushing any GitHub backup."""
    return _rewrite_config_secrets(cfg, "", keep_bank_last4=False)


def resolve_trusted_public_base_url() -> str:
    """
    Resolve the application's public base URL strictly from trusted server environment variables
    (PUBLIC_BASE_URL, VERCEL_PROJECT_PRODUCTION_URL, VERCEL_URL) — NEVER from untrusted X-Forwarded-Host.
    """
    for env_name in ("PUBLIC_BASE_URL", "APP_BASE_URL", "VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_URL"):
        raw = str(os.environ.get(env_name) or "").strip()
        if not raw:
            continue
        if not raw.startswith(("http://", "https://")):
            raw = f"https://{raw}"
        try:
            parsed = urllib.parse.urlparse(raw)
            if parsed.scheme in ("http", "https") and parsed.netloc:
                return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
        except Exception:
            continue
    return ""


def canonical_origin() -> str:
    """Origin for <link rel="canonical">, og:url and the sitemap.

    Only an address the owner configured counts: the request host and VERCEL_URL change with
    every alias and preview deployment, and would make copies of a page compete with it.
    """
    for env_name in ("PUBLIC_BASE_URL", "APP_BASE_URL"):
        raw = str(os.environ.get(env_name) or "").strip()
        parsed = urllib.parse.urlsplit(raw)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
    return "https://dth206.vercel.app"


ZALO_REQUIRED_ERROR_MSG = (
    "Vui lòng nhập số điện thoại Zalo thật (10 số đầu 03, 05, 07, 08, 09) "
    "để tạo đơn, tích điểm VIP và nhận bảo hành!"
)

_ZALO_JUNK_NUMBERS = frozenset({
    "0000000000",
    "0123456789",
    "0987654321",
})


def validate_required_vn_zalo(raw_val) -> tuple[str | None, str | None]:
    """
    Strictly validate and normalize a mandatory 10-digit Vietnamese Zalo mobile number.
    - Strips spaces, dots, hyphens, parentheses ('0899.195.660' -> '0899195660')
    - Converts leading '+84' or 11-digit '84' to '0'
    - Must match ^0[35789]\\d{8}$
    - Rejects empty/None, non-strings (bool/int/list/dict), invalid prefixes, wrong length,
      and obvious junk/fake numbers (0000000000, 0123456789, 0987654321, repeated single digit
      like 0333333333 / 0999999999) while accepting normal phones like 0912345678 / 0899195660.
    Returns (normalized_zalo, None) if valid, or (None, error_msg) if invalid.
    """
    if not isinstance(raw_val, str):
        return None, ZALO_REQUIRED_ERROR_MSG
    stripped = raw_val.strip()
    if not stripped or len(stripped) > 32:
        return None, ZALO_REQUIRED_ERROR_MSG

    compact = re.sub(r"[\s.\-()]+", "", stripped)
    if compact.startswith("+84"):
        compact = "0" + compact[3:]
    elif compact.startswith("84") and len(compact) == 11:
        compact = "0" + compact[2:]

    if not re.fullmatch(r"0[35789][0-9]{8}", compact):
        return None, ZALO_REQUIRED_ERROR_MSG

    if compact in _ZALO_JUNK_NUMBERS:
        return None, ZALO_REQUIRED_ERROR_MSG

    # Reject repeated single digit like 0333333333, 0555555555, 0777777777, 0888888888, 0999999999
    if len(set(compact)) == 1 or len(set(compact[1:])) == 1:
        return None, ZALO_REQUIRED_ERROR_MSG

    return compact, None


def build_zalo_error_payload(error_msg: str | None = None) -> dict:
    msg = error_msg or ZALO_REQUIRED_ERROR_MSG
    return {
        "ok": False,
        "success": False,
        "field": "zalo",
        "error": msg,
        "msg": msg,
    }


_AVATAR_PROXY_EXACT_HOSTS = frozenset({
    "firebasestorage.googleapis.com",
    "lh3.googleusercontent.com",
    "locketcamera.com",
})

_DNS_PREFIX_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)


def is_safe_avatar_proxy_url(url: str) -> tuple[bool, str]:
    """
    Strict allowlist + SSRF validator for GET /api/tools/avatar-proxy:
    - HTTPS ONLY
    - No userinfo ('@' / username / password) and no non-443 port
    - Strict hostname allowlist: firebasestorage.googleapis.com, lh3.googleusercontent.com,
      locketcamera.com, *.locketcamera.com (prevents evil-locketcamera.com suffix tricks)
    - Resolves DNS before connecting and blocks ANY private/loopback/link-local/reserved/
      multicast/metadata/non-global IPv4 or IPv6 address.
    """
    if not isinstance(url, str):
        return False, "URL ảnh đại diện không hợp lệ."
    raw = url.strip()
    if not raw or len(raw) > 2048 or any(ch.isspace() or ord(ch) < 32 for ch in raw):
        return False, "URL ảnh đại diện không hợp lệ."

    try:
        parsed = urllib.parse.urlparse(raw)
    except Exception:
        return False, "URL ảnh đại diện không đúng định dạng."

    if parsed.scheme.lower() != "https":
        return False, "Chỉ hỗ trợ ảnh đại diện qua giao thức HTTPS."
    if "@" in (parsed.netloc or "") or parsed.username is not None or parsed.password is not None:
        return False, "URL không được chứa thông tin xác thực."

    try:
        port = parsed.port
    except ValueError:
        return False, "Cổng kết nối không hợp lệ."
    if port is not None and port != 443:
        return False, "Chỉ hỗ trợ cổng HTTPS tiêu chuẩn (443)."

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False, "Thiếu tên miền trong URL ảnh đại diện."

    # Reject explicit IP literals immediately
    try:
        ipaddress.ip_address(host)
        return False, "Không cho phép truy cập trực tiếp bằng địa chỉ IP."
    except ValueError:
        pass

    host_allowed = host in _AVATAR_PROXY_EXACT_HOSTS
    if not host_allowed and host.endswith(".locketcamera.com"):
        prefix = host[: -len(".locketcamera.com")]
        if prefix and _DNS_PREFIX_RE.fullmatch(prefix):
            host_allowed = True
    if not host_allowed:
        return False, "Tên miền ảnh đại diện không nằm trong danh sách được phép."

    # Resolve DNS and verify EVERY returned IPv4/IPv6 record is strictly globally routable
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False, "Không thể phân giải tên miền ảnh đại diện."

    if not infos:
        return False, "Không tìm thấy địa chỉ IP công khai cho tên miền."

    for _family, _socktype, _proto, _canonname, sockaddr in infos:
        ip_str = sockaddr[0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            return False, "Địa chỉ IP phân giải không hợp lệ."
        if _is_ip_blocked(ip_obj):
            return False, "Tên miền trỏ tới địa chỉ nội bộ không được phép truy cập."

    return True, ""


PREMIUM_INPUT_TYPES = ("email", "email_or_zalo", "account")


def premium_input_type(platform="", platform_config=None) -> str:
    """What a Premium product is delivered to: "email", "email_or_zalo" or "account".

    `input_type` in the catalog decides. Entries without it fall back to their label, read the same way
    as validatePremiumTarget() in static/js/app.js, so both sides accept the same values.
    """
    cfg = platform_config if isinstance(platform_config, dict) else {}
    explicit = str(cfg.get("input_type") or "").strip().lower()
    if explicit in PREMIUM_INPUT_TYPES:
        return explicit
    if str(platform or "").lower() == "canva":
        return "email"
    label = str(cfg.get("input_label") or "").lower()
    if "email" not in label:
        return "account"
    # "Email tài khoản Spotify" asks for an email; "Email hoặc Tài khoản" and "Tài khoản / Email" do not.
    alternative = re.search(r"(?:hoặc|\bor\b).*?(zalo|tài khoản|account|username)", label)
    if alternative:
        return "email_or_zalo" if alternative.group(1) == "zalo" else "account"
    if re.search(r"(?:tài khoản|account|username)\s*/|/\s*(?:tài khoản|account|username)", label):
        return "account"
    return "email"


def validate_premium_target(target, platform="", platform_config=None, *, is_gift=False):
    """Validate required Premium target; account/username products need not use an email."""
    cfg = platform_config if isinstance(platform_config, dict) else {}
    val = str(target or "").strip()
    if is_gift and val in ("", "GIFT_PENDING"):
        return None
    if not val or len(val) > 256 or val == "GIFT_PENDING":
        return "Vui lòng nhập tài khoản / Email nhận gói Premium hợp lệ."
    if any(ch.isspace() or ord(ch) < 32 or ch in "<>" for ch in val):
        return "Tài khoản / Email nhận gói Premium không hợp lệ."
    input_type = premium_input_type(platform, cfg)
    if input_type == "email" or "@" in val:
        if not re.fullmatch(r"[^\s@<>]+@[^\s@<>.]+(?:\.[^\s@<>.]+)+", val):
            return "Email nhận gói Premium không hợp lệ."
    elif input_type == "email_or_zalo" and validate_required_vn_zalo(val)[1]:
        return "Vui lòng nhập Email hoặc số Zalo Việt Nam hợp lệ để nhận gói Premium."
    return None
