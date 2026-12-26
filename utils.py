import math
import string
import os
import re
import time
import secrets
import hmac
import hashlib
from datetime import datetime, timedelta, timezone
from validation import (
    safe_json_dict,
    safe_str,
    safe_int,
    safe_float,
    safe_amount,
    parse_ts_seconds,
    sanitize_csv_cell,
    ZALO_REQUIRED_ERROR_MSG,
    validate_required_vn_zalo,
    build_zalo_error_payload,
    is_safe_avatar_proxy_url,
)

VN_TZ = timezone(timedelta(hours=7))

HMAC_SECRET_KEY = os.environ.get("HMAC_SECRET_KEY", "").strip()


def _hmac_secret_bytes():
    secret = str(os.environ.get("HMAC_SECRET_KEY") or HMAC_SECRET_KEY or "").strip()
    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError("HMAC_SECRET_KEY must be configured with at least 32 characters.")
    return secret.encode("utf-8")

def now_gmt7():
    return datetime.now(VN_TZ)


def now_utc_ms() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def format_datetime_vn(value, fmt: str = "%Y-%m-%d %H:%M:%S"):
    if value is None:
        return None
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            iso = s[:-1] + "+00:00" if s.endswith("Z") else s
            value = datetime.fromisoformat(iso)
        except ValueError:
            return s
    if value.tzinfo is None:
        value = value.replace(tzinfo=VN_TZ)
    else:
        value = value.astimezone(VN_TZ)
    return value.strftime(fmt or "%Y-%m-%d %H:%M:%S")


def to_unix_ms(value, assume_vn_if_naive=True):
    """
    Convert numeric timestamp (s/ms), datetime, or ISO string to UTC Unix milliseconds.
    If naive datetime/string, attach VN_TZ (UTC+7) when assume_vn_if_naive=True (matching now_gmt7()),
    else UTC, then convert to UTC epoch ms.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if value <= 0:
            return None
        return int(value * 1000) if value < 1e12 else int(value)
    dt = None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            num = float(s)
            if num <= 0:
                return None
            return int(num * 1000) if num < 1e12 else int(num)
        except ValueError:
            pass
        iso = s[:-1] + "+00:00" if s.endswith("Z") else s
        try:
            dt = datetime.fromisoformat(iso)
        except ValueError:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
                try:
                    dt = datetime.strptime(s, fmt)
                    break
                except ValueError:
                    continue
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=VN_TZ if assume_vn_if_naive else timezone.utc)
    return int(dt.astimezone(timezone.utc).timestamp() * 1000)

def format_currency_vnd(amount):
    try:
        val = int(round(float(amount)))
        return f"{val:,}".replace(",", ".") + "đ"
    except Exception:
        return f"{amount}đ"

def round_price_vnd(amount, step=1000):
    try:
        val = int(round(float(amount)))
        if step > 0:
            val = int(round(val / step) * step)
        return max(0, val)
    except Exception:
        return 0

def generate_order_id(prefix="LK"):
    # Chuẩn hóa VietQR: Prefix (CS, HL, LK, TT, PR) + 6 ký tự ngẫu nhiên [A-Z0-9]
    # Tuyệt đối không dùng dấu gạch ngang, gạch dưới để app ngân hàng không lọc mất
    clean_prefix = re.sub(r'[^A-Z]', '', str(prefix).upper())[:2]
    if clean_prefix not in ("CS", "HL", "LK", "TT", "PR"):
        clean_prefix = "LK"
    chars = string.ascii_uppercase + string.digits
    rand_chars = "".join(secrets.choice(chars) for _ in range(6))
    return f"{clean_prefix}{rand_chars}"

_LOCKET_LINK_RE = re.compile(
    r"(?:https?://)?(?:www\.)?locket\.(?:cam|com|camera)/(?:[^\s/?#]+/)*@?([A-Za-z0-9_.-]+)/?(?=[?#\s]|$)",
    re.IGNORECASE,
)
_LOCKET_BARE_HOST_RE = re.compile(r"^(?:https?://)?(?:www\.)?locket\.(?:cam|com|camera)/?$", re.IGNORECASE)
_LOCKET_PATH_WORDS = frozenset({"u", "user", "users", "links", "friend", "invite", "share", "profile"})


def clean_locket_username(val):
    """Username from "@name", "name" or a locket.cam link anywhere in the text; "" when there is none.

    The one normalizer for every route. Bad input is refused, never repaired: dropping the brackets of
    "<b>x</b>" would silently turn it into somebody else's username.
    """
    if not val:
        return ""
    val = str(val).strip()
    if "<" in val or ">" in val:
        return ""
    link = _LOCKET_LINK_RE.search(val)
    if link:
        return "" if link.group(1).lower() in _LOCKET_PATH_WORDS else link.group(1)
    if _LOCKET_BARE_HOST_RE.match(val) or re.search(r"[\"'`\\;(){}\[\]\r\n\t]", val):
        return ""
    if "http" in val:
        m = re.search(r"/(?:links|user|u)/([A-Za-z0-9_.-]+)", val)
        if m:
            return m.group(1).strip()
        val = val.split("?")[0].split("#")[0].rstrip("/").split("/")[-1]

    stripped = val.lstrip("@").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", stripped):
        return ""
    return stripped


def extract_invite_code(text):
    """Chung Suc invite code from a bare code, a share link or a pasted message; "" when there is none."""
    if not text:
        return ""
    text = str(text).strip()
    if "<" in text or ">" in text:
        return ""  # markup is not an invite code; stripping the brackets would turn '<b>xx</b>' into 'bxxb'
    match_dash = re.search(r"--\s*([A-Za-z0-9_-]+)\s*--", text)
    if match_dash:
        return match_dash.group(1).strip()
    if "http" in text:
        match_url = re.search(r"[?&](?:code|id|invite|c|token)=([A-Za-z0-9_-]+)", text)
        if match_url:
            return match_url.group(1).strip()
    cleaned = re.sub(r"\[\[.*?\]\]", "", text).strip()
    match_kw = re.search(r"(?:mã\s*mời|mã|code)[:\s\-]*([A-Za-z0-9_-]{4,30})", cleaned, re.IGNORECASE)
    if match_kw:
        return match_kw.group(1).strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{4,35}", cleaned):
        tokens = re.findall(r"[A-Za-z0-9_-]{6,30}", cleaned)
        if tokens:
            return tokens[0]
    return re.sub(r"[^A-Za-z0-9_-]", "", cleaned)

# Whitespace, markup and quotes never belong in an MXH link or username.
MXH_UNSAFE_TARGET_RE = re.compile(r"[\s<>\"'`]")
_DANGEROUS_URL_SCHEME_RE = re.compile(r"^\s*(?:javascript|data|vbscript|file)\s*:", re.IGNORECASE)

# VietQR cannot charge less than this.
MIN_VIETQR_AMOUNT = 2000


def apply_vietqr_minimum(amount) -> int:
    """What the customer really pays by VietQR. 0 (paid in full by a voucher) stays 0."""
    amt = int(amount or 0)
    return MIN_VIETQR_AMOUNT if 0 < amt < MIN_VIETQR_AMOUNT else amt


def has_dangerous_url_scheme(raw_val) -> bool:
    return bool(_DANGEROUS_URL_SCHEME_RE.match(str(raw_val or "")))


def is_safe_mxh_target(raw_val, cleaned) -> bool:
    """An MXH link or username without markup, spaces or a script scheme. Every order channel uses this."""
    return bool(cleaned) and not (
        has_dangerous_url_scheme(raw_val) or has_dangerous_url_scheme(cleaned) or MXH_UNSAFE_TARGET_RE.search(cleaned)
    )


def clean_mxh_link(text):
    if not text:
        return ""
    text = str(text).strip()
    # If customer pasted messy message with URL
    m = re.search(r'(https?://[^\s]+)', text)
    if m:
        url = m.group(1)
        # Strip tracking query params
        url = re.sub(r'[?&](?:utm_[^&]+|fbclid|is_from_webapp|sender_device)=[^&]*', '', url)
        url = url.rstrip('?&')
        return url
    return text

def normalize_phone_vn(phone) -> str:
    if phone is None:
        return ""
    raw = str(phone).strip()
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return ""
    if digits.startswith("84") and len(digits) >= 10:
        digits = "0" + digits[2:]
    if len(digits) < 9:
        return ""
    return digits

def mask_phone(phone_str):
    if not phone_str:
        return "N/A"
    p = str(phone_str).strip()
    if len(p) >= 9:
        return f"{p[:3]}****{p[-3:]}"
    return p

def mask_uid(uid_str):
    if not uid_str:
        return "N/A"
    u = str(uid_str).strip()
    if len(u) >= 10:
        return f"{u[:4]}****{u[-4:]}"
    return u

def extract_social_uid(text, platform=None):
    """
    Tự động chuyển đổi Link sang UID/Object ID:
    - Facebook: Profile/Post/Reel/Group -> bóc regex UID / fbid / post_id / username.
    - TikTok: vt.tiktok.com/... hoặc tiktok.com/@user/video/... -> bóc username / video_id.
    """
    if not text:
        return {"object_id": "", "platform": "unknown", "raw": text}
    raw = str(text).strip()
    
    # 1. TikTok Matching
    if "tiktok.com" in raw or (platform and platform.lower() == "tiktok"):
        # Video ID: @user/video/1234567890123456789
        m_vid = re.search(r'/video/(\d+)', raw)
        if m_vid:
            return {"object_id": m_vid.group(1), "platform": "tiktok", "type": "video_id", "raw": raw}
        
        # Short link: vt.tiktok.com/ZS...
        m_short = re.search(r'vt\.tiktok\.com/([A-Za-z0-9_-]+)', raw)
        if m_short:
            return {"object_id": m_short.group(1), "platform": "tiktok", "type": "short_link", "raw": raw}

        # Username: @username
        m_user = re.search(r'@([A-Za-z0-9_.-]+)', raw)
        if m_user:
            return {"object_id": f"@{m_user.group(1)}", "platform": "tiktok", "type": "username", "raw": raw}

        # Bare username in path: tiktok.com/@abc
        clean = raw.rstrip('/').split('/')[-1].lstrip('@')
        if clean:
            return {"object_id": f"@{clean}", "platform": "tiktok", "type": "username", "raw": raw}

    # 2. Facebook Matching
    if "facebook.com" in raw or "fb.com" in raw or "fb.watch" in raw or (platform and platform.lower() == "facebook"):
        # Profile ID param: profile.php?id=1000...
        m_fbid = re.search(r'[?&]id=(\d+)', raw)
        if m_fbid:
            return {"object_id": m_fbid.group(1), "platform": "facebook", "type": "profile_id", "raw": raw}
        
        # Story / Post FBID param
        m_story = re.search(r'story_fbid=(\d+)', raw)
        if m_story:
            return {"object_id": m_story.group(1), "platform": "facebook", "type": "post_id", "raw": raw}

        # Post / Reel / Video ID in path
        m_post = re.search(r'/(?:posts|reel|videos|watch)/(\d+)', raw)
        if m_post:
            return {"object_id": m_post.group(1), "platform": "facebook", "type": "post_id", "raw": raw}

        # Group post: /groups/123/posts/456
        m_grp = re.search(r'/groups/[^/]+/posts/(\d+)', raw)
        if m_grp:
            return {"object_id": m_grp.group(1), "platform": "facebook", "type": "post_id", "raw": raw}

        # Numeric ID directly: fb.com/1000...
        m_num = re.search(r'(?:facebook\.com|fb\.com)/(\d+)/?$', raw)
        if m_num:
            return {"object_id": m_num.group(1), "platform": "facebook", "type": "uid", "raw": raw}

        # Username in URL: facebook.com/user.name
        m_uname = re.search(r'(?:facebook\.com|fb\.com)/([A-Za-z0-9._-]+)/?$', raw)
        if m_uname and not any(w in m_uname.group(1).lower() for w in ["profile", "share", "watch", "photo", "groups"]):
            return {"object_id": m_uname.group(1), "platform": "facebook", "type": "username", "raw": raw}

    # 3. Instagram Matching
    if "instagram.com" in raw:
        m_ig_p = re.search(r'/(?:p|reel)/([A-Za-z0-9_-]+)', raw)
        if m_ig_p:
            return {"object_id": m_ig_p.group(1), "platform": "instagram", "type": "post_code", "raw": raw}
        m_ig_u = re.search(r'instagram\.com/([A-Za-z0-9_.-]+)', raw)
        if m_ig_u and m_ig_u.group(1) not in ("p", "reel", "stories"):
            return {"object_id": f"@{m_ig_u.group(1)}", "platform": "instagram", "type": "username", "raw": raw}

    return {"object_id": raw, "platform": "general", "type": "raw_link", "raw": raw}


def generate_signed_url(file_type, uid, client_ip, expires_in_seconds=600, order_id=None):
    """
    HMAC Signed URL cho file Module / DNS Config:
    Khi có order_id: Token = hmac(SECRET_KEY, f"{order_id}:{uid}:{expires}:{ip_subnet}")
    Hạn sử dụng mặc định: 10 phút (600s).
    """
    secret = _hmac_secret_bytes()
    expires = int(time.time()) + int(expires_in_seconds)
    ip_str = str(client_ip or "0.0.0.0").strip()
    uid_str = str(uid or "VIP").strip()
    oid_str = str(order_id or "").strip().upper()
    # Nới lỏng subnet /24 để hỗ trợ khách dùng mạng 4G/LTE
    ip_parts = ip_str.split(".")
    ip_subnet = f"{ip_parts[0]}.{ip_parts[1]}.{ip_parts[2]}.0" if len(ip_parts) == 4 else ip_str

    if oid_str:
        raw_payload = f"{oid_str}:{uid_str}:{expires}:{ip_subnet}".encode()
        token = hmac.new(secret, raw_payload, hashlib.sha256).hexdigest()
        return f"/api/download/{file_type}?token={token}&expires={expires}&uid={uid_str}&order_id={oid_str}"

    raw_payload = f"{uid_str}:{expires}:{ip_subnet}".encode()
    token = hmac.new(secret, raw_payload, hashlib.sha256).hexdigest()
    return f"/api/download/{file_type}?token={token}&expires={expires}&uid={uid_str}"


def verify_hmac_download_token(uid, expires, client_ip, token, order_id=None):
    """
    Kiểm tra chữ ký HMAC và hạn dùng 10 phút.
    Khi truyền order_id: bắt buộc chữ ký HMAC phải gắn chặt với đúng order_id đó.
    """
    if not token or not expires or not uid:
        return False, "Thiếu tham số chữ ký bảo mật (token, expires, uid)."

    try:
        exp_int = int(expires)
    except (ValueError, TypeError):
        return False, "Thời hạn expires không hợp lệ."

    # 1. Expiration Check (10 mins)
    now_ts = int(time.time())
    if now_ts > exp_int:
        return False, "Link tải đã hết hạn (hạn sử dụng 10 phút). Vui lòng tra cứu lại đơn để nhận link mới!"

    # 2. HMAC Signature Check
    try:
        secret = _hmac_secret_bytes()
    except RuntimeError as exc:
        return False, str(exc)
    ip_str = str(client_ip or "0.0.0.0").strip()
    uid_str = str(uid).strip()
    oid_str = str(order_id or "").strip().upper()

    # Subnet /24 (3 octet đầu) cho 4G/LTE
    ip_parts = ip_str.split(".")
    ip_subnet = f"{ip_parts[0]}.{ip_parts[1]}.{ip_parts[2]}.0" if len(ip_parts) == 4 else ip_str

    if oid_str:
        candidate_payloads = [
            f"{oid_str}:{uid_str}:{exp_int}:{ip_subnet}".encode(),
            f"{oid_str}:{uid_str}:{exp_int}:{ip_str}".encode(),
            f"{oid_str}:{uid_str}:{exp_int}:0.0.0.0".encode(),
            f"{oid_str}:{uid_str}:{exp_int}".encode(),
        ]
    else:
        candidate_payloads = [
            f"{uid_str}:{exp_int}:{ip_subnet}".encode(),
            f"{uid_str}:{exp_int}:{ip_str}".encode(),
            f"{uid_str}:{exp_int}:0.0.0.0".encode(),
            f"{uid_str}:{exp_int}".encode(),
        ]

    for payload in candidate_payloads:
        candidate_token = hmac.new(secret, payload, hashlib.sha256).hexdigest()
        if hmac.compare_digest(token, candidate_token):
            return True, "Hợp lệ"

    return False, "Chữ ký HMAC không hợp lệ hoặc đã hết hạn!"


def generate_tg_bind_token(order_id):
    """Sinh chữ ký HMAC rút gọn (16 hex) để xác thực /start order_<OID>_<sig> trên Telegram Bot."""
    secret = _hmac_secret_bytes()
    oid = str(order_id or "").strip().upper()
    return hmac.new(secret, f"tg_bind:{oid}".encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def verify_tg_bind_token(order_id, sig):
    if not order_id or not sig:
        return False
    try:
        expected = generate_tg_bind_token(order_id)
    except RuntimeError:
        return False
    return hmac.compare_digest(str(sig).strip().lower(), expected.lower())


def generate_hmac_video_token(order_id):
    secret = _hmac_secret_bytes()
    oid = str(order_id or '').strip().upper()
    return hmac.new(secret, f'video:{oid}'.encode(), hashlib.sha256).hexdigest()

def verify_hmac_video_token(order_id, token, order_token=None):
    if not token or not order_id:
        return False
    tok_clean = str(token).strip()
    if order_token and hmac.compare_digest(tok_clean, str(order_token).strip()):
        return True
    try:
        secret = _hmac_secret_bytes()
    except RuntimeError:
        return False
    oid = str(order_id).strip().upper()
    expected1 = hmac.new(secret, f'video:{oid}'.encode(), hashlib.sha256).hexdigest()
    if hmac.compare_digest(tok_clean, expected1):
        return True
    expected2 = hmac.new(secret, oid.encode(), hashlib.sha256).hexdigest()
    if hmac.compare_digest(tok_clean, expected2):
        return True
    if order_token:
        expected3 = hmac.new(secret, f'{oid}:{str(order_token).strip()}'.encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(tok_clean, expected3):
            return True
    return False


# ==============================================================================
# SHARED PRICING, CLASSIFICATION, PLATFORM VALIDATION & UPSTREAM BALANCE GUARDS
# ==============================================================================

def classify_order_service_type(order_or_stype, order_id: str = "") -> str:
    """
    Phân loại service_type chuẩn hóa, LUÔN ưu tiên `order.service_type` tường minh
    trước tiền tố `order_id` (`CS`/`HL`/`LK`/`TT`/`PR`).
    """
    if isinstance(order_or_stype, dict):
        stype = str(order_or_stype.get("service_type") or "").strip().lower()
        oid = str(
            order_or_stype.get("order_id")
            or order_or_stype.get("order_code")
            or order_id
            or ""
        ).strip().upper()
    elif hasattr(order_or_stype, "service_type"):
        stype = str(getattr(order_or_stype, "service_type", "") or "").strip().lower()
        oid = str(getattr(order_or_stype, "order_id", "") or order_id or "").strip().upper()
    else:
        stype = str(order_or_stype or "").strip().lower()
        oid = str(order_id or "").strip().upper()

    if stype:
        return stype
    if oid.startswith("CS"):
        return "chungsuc"
    if oid.startswith("HL"):
        return "hotlike"
    if oid.startswith(("LK", "DIRECT")):
        return "locket"
    if oid.startswith("TT"):
        return "mxh"
    if oid.startswith("PR"):
        return "premium"
    return ""


def is_locket_order_classification(order_or_stype, order_id: str = "") -> bool:
    """True chỉ khi đơn thực sự thuộc Locket (ưu tiên order.service_type hơn prefix LK)."""
    return classify_order_service_type(order_or_stype, order_id) == "locket"


def is_sale_campaign_active(cfg) -> tuple[bool, float]:
    """Kiểm tra chiến dịch giảm giá toàn cục (tương thích cả có và không có cửa sổ start/end)."""
    sale = cfg.get("sale_campaign", {}) if isinstance(cfg, dict) else {}
    if not isinstance(sale, dict) or not sale.get("enabled", False):
        return False, 0.0
    pct = safe_float(sale.get("discount_percent", 0), default=0.0, min_v=0.0, max_v=99.0)
    if pct <= 0:
        return False, 0.0
    has_window = ("start_time" in sale) or ("end_time" in sale)
    if has_window:
        now = time.time()
        start_t = parse_ts_seconds(sale.get("start_time", 0))
        end_t = parse_ts_seconds(sale.get("end_time", 0))
        if not (start_t <= now <= end_t):
            return False, 0.0
    return True, float(pct)


def apply_vip_discount_vnd(base_amount: int, vip_pct: int, min_amount: int = 1000, round_step: int = 1000) -> int:
    """Công thức giảm giá VIP thống nhất 100% giữa đơn lẻ và Giỏ hàng."""
    import math
    amt = max(0, int(base_amount or 0))
    pct = max(0, min(50, int(vip_pct or 0)))
    if pct <= 0 or amt <= 0:
        return amt
    if round_step and int(round_step) > 0:
        discounted = amt - int(amt * pct / 100)
        return max(int(min_amount), round_price_vnd(discounted, int(round_step)))
    return max(int(min_amount), math.ceil(amt * (100 - pct) / 100))


def _locket_package_catalog(cfg) -> dict:
    cfg_dict = cfg if isinstance(cfg, dict) else {}
    pay_cfg = cfg_dict.get("payment") if isinstance(cfg_dict.get("payment"), dict) else {}
    catalog = (
        cfg_dict.get("locket_packages") or cfg_dict.get("locket_pricing")
        or pay_cfg.get("locket_packages") or pay_cfg.get("packages") or {}
    )
    return catalog if isinstance(catalog, dict) else {}


def validate_locket_order_package(cfg, payload: dict) -> str:
    """Validate supplied package aliases before an order/quote uses the pricing helper.
    
    The old omitted-package default remains, but an explicitly invalid or conflicting
    identifier can never silently select with_dns.
    """
    supplied = [payload[k] for k in ("package_type", "package_id") if k in payload]
    if any(not isinstance(raw, str) or not raw.strip() or len(raw.strip()) > 64
           for raw in supplied):
        raise ValueError("Gói Locket không hợp lệ.")
    ids = {raw.strip() for raw in supplied}
    if len(ids) > 1:
        raise ValueError("Gói Locket không hợp lệ.")
    pkg_type = next(iter(ids)) if ids else "with_dns"
    pkg = _locket_package_catalog(cfg).get(pkg_type)
    if not isinstance(pkg, dict) or not pkg:
        raise ValueError("Gói Locket không hợp lệ.")
    if pkg.get("active", True) is False or pkg.get("enabled", True) is False or pkg.get("is_maintenance") is True:
        raise ValueError("Gói Locket hiện không nhận đơn.")
    return pkg_type


def resolve_locket_package_pricing(cfg, pkg_type_raw=None, vip_pct: int = 0) -> dict:
    """
    Tính giá Locket Gold thống nhất giữa /api/locket/order, /api/order/create,
    /api/public/services và /api/cart/checkout:
    - Nhận đồng nhất package_type / package_id (mặc định with_dns).
    - KHÔNG tự động áp sale_campaign toàn cục cho Locket trừ khi chính gói có cờ sale riêng.
    - Áp VIP discount theo công thức apply_vip_discount_vnd thống nhất.
    """
    cfg_dict = cfg if isinstance(cfg, dict) else {}
    locket_pkgs = _locket_package_catalog(cfg_dict)
    pkg_type = safe_str(pkg_type_raw, max_len=64) or "with_dns"

    pkg = locket_pkgs.get(pkg_type, {}) if isinstance(locket_pkgs.get(pkg_type), dict) else {}
    if not pkg and (locket_pkgs or pkg_type not in ("with_dns", "no_dns")):
        return {
            "package_type": pkg_type, "pkg": {}, "package_name": "",
            "base_amount": 0, "amount_after_sale": 0, "amount": 0,
            "cost_amount": 0, "sale_applied": False, "found": False,
        }
    # The public landing may display legacy default rows without a catalog.
    # The order-specific validator always requires a configured package.
    default_price = 30000 if pkg_type == "with_dns" else 10000
    base_amount = safe_amount(pkg.get("price"), min_v=1000, max_v=500_000_000, default=default_price)

    amount_after_sale = base_amount
    sale_applied = False
    if pkg:
        pkg_sale_flag = bool(
            pkg.get("sale_enabled")
            or pkg.get("on_sale")
            or pkg.get("has_sale")
            or pkg.get("apply_sale_campaign")
        )
        if pkg_sale_flag:
            pkg_sale_price = safe_amount(pkg.get("sale_price"), min_v=0, max_v=500_000_000, default=0)
            pkg_sale_pct = safe_float(pkg.get("sale_discount_percent"), default=0.0, min_v=0.0, max_v=99.0)
            if 0 < pkg_sale_price < base_amount:
                amount_after_sale = max(1000, pkg_sale_price)
                sale_applied = True
            elif pkg_sale_pct > 0:
                amount_after_sale = max(1000, int(round(base_amount * (100.0 - pkg_sale_pct) / 100.0)))
                sale_applied = True
            elif pkg.get("apply_sale_campaign"):
                is_sale, sale_pct = is_sale_campaign_active(cfg_dict)
                if is_sale and 0 < sale_pct < 100:
                    amount_after_sale = max(1000, int(round(base_amount * (100.0 - sale_pct) / 100.0)))
                    sale_applied = True

    final_amount = apply_vip_discount_vnd(amount_after_sale, vip_pct, min_amount=1000)
    cost_amount = safe_amount(
        pkg.get("cost_price") if pkg.get("cost_price") is not None else pkg.get("provider_cost"),
        min_v=0,
        max_v=500_000_000,
        default=0,
    )
    from services.partner_tiers import enabled, configured_cost, protect_price
    if enabled(cfg_dict):
        quote = protect_price(amount_after_sale, vip_pct, configured_cost(pkg))
        final_amount = max(1000, quote["amount"])
    default_name = "Giữ Gold (Vĩnh Viễn)" if pkg_type == "with_dns" else "Không Giữ Gold"
    pkg_name = safe_str(pkg.get("name"), max_len=160) or default_name
    return {
        "package_type": pkg_type,
        "pkg": pkg,
        "package_name": pkg_name,
        "base_amount": base_amount,
        "amount_after_sale": amount_after_sale,
        "amount": final_amount,
        "cost_amount": cost_amount,
        "sale_applied": sale_applied,
        "found": bool(pkg),
    }


def extract_mxh_raw_unit_price(item: dict, cfg: dict = None) -> float:
    if not isinstance(item, dict):
        return 0.0
    unit_p = safe_float(
        item.get("price_per_unit") or item.get("unit_price"),
        default=0.0,
        min_v=0.0,
        max_v=10_000_000.0,
    )
    if unit_p <= 0 and item.get("price"):
        qty = max(1, safe_int(item.get("default_qty"), default=1000, min_v=1))
        unit_p = safe_float(item.get("price"), default=0.0, min_v=0.0, max_v=500_000_000.0) / qty
    if unit_p <= 0 and item.get("base_price"):
        tt = (cfg or {}).get("tangtim", {}) if isinstance(cfg, dict) else {}
        margin_pct = safe_float(tt.get("margin_percent", 50), default=50.0, min_v=0.0, max_v=1000.0)
        unit_p = safe_float(item.get("base_price"), default=0.0, min_v=0.0) * (1.0 + margin_pct / 100.0)
    elif unit_p <= 0 and (item.get("rate_usd_per_1k") or item.get("rate")):
        tt = (cfg or {}).get("tangtim", {}) if isinstance(cfg, dict) else {}
        usd_rate = safe_float(tt.get("usd_rate", 25500), default=25500.0, min_v=1000.0)
        margin_pct = safe_float(tt.get("margin_percent", 50), default=50.0, min_v=0.0, max_v=1000.0)
        rate_v = safe_float(item.get("rate_usd_per_1k") or item.get("rate"), default=0.0, min_v=0.0)
        unit_p = rate_v * usd_rate / 1000.0 * (1.0 + margin_pct / 100.0)
    return unit_p


def compute_mxh_unit_and_total(
    s_target: dict,
    cfg: dict,
    quantity: int,
    vip_pct: int = 0,
    sale_override=None,
) -> dict:
    """
    Công thức tính giá MXH và giá vốn (`cost_amount`) thống nhất 100% giữa
    /api/mxh/services, /api/public/services, /api/mxh/order, /api/order/create và /api/cart/checkout.
    """
    cfg_dict = cfg if isinstance(cfg, dict) else {}
    s_dict = s_target if isinstance(s_target, dict) else {}
    qty = max(0, int(quantity or 0))

    raw_unit = extract_mxh_raw_unit_price(s_dict, cfg=cfg_dict)
    unit_price = round(float(raw_unit), 2) if raw_unit > 0 else 0.0
    if raw_unit > 0 and unit_price <= 0:
        unit_price = 0.01

    if sale_override is not None:
        is_sale, sale_pct = bool(sale_override[0]), safe_float(sale_override[1], default=0.0, min_v=0.0, max_v=99.0)
    else:
        is_sale, sale_pct = is_sale_campaign_active(cfg_dict)

    if is_sale and sale_pct > 0 and unit_price > 0:
        sale_raw = unit_price * (1.0 - float(sale_pct) / 100.0)
        effective_unit = round(sale_raw, 2)
        if sale_raw > 0 and effective_unit <= 0:
            effective_unit = 0.01
    else:
        effective_unit = unit_price

    if effective_unit <= 0 or qty <= 0:
        return {
            "unit_price": unit_price,
            "effective_unit_price": effective_unit,
            "is_sale": is_sale,
            "sale_pct": sale_pct,
            "base_amount": 0,
            "amount": 0,
            "cost_amount": 0,
        }

    base_amount = max(1000, int(round(qty * effective_unit)))
    final_amount = apply_vip_discount_vnd(base_amount, vip_pct, min_amount=1000)

    tt_cfg = cfg_dict.get("tangtim", {}) if isinstance(cfg_dict.get("tangtim"), dict) else {}
    usd_rate = safe_float(tt_cfg.get("usd_rate", 25500), default=25500.0, min_v=1000.0)
    base_unit_cost = safe_float(
        s_dict.get("base_price")
        if s_dict.get("base_price") not in (None, "", 0, 0.0)
        else (
            s_dict.get("cost_price")
            if s_dict.get("cost_price") not in (None, "", 0, 0.0)
            else s_dict.get("provider_cost")
        ),
        default=0.0,
        min_v=0.0,
    )
    if base_unit_cost <= 0:
        rate_usd = safe_float(s_dict.get("rate_usd_per_1k") or s_dict.get("rate"), default=0.0, min_v=0.0)
        if rate_usd > 0:
            base_unit_cost = rate_usd * usd_rate / 1000.0

    raw_cost = qty * base_unit_cost
    cost_amount = max(1, int(math.ceil(raw_cost))) if raw_cost > 0 else 0
    from services.partner_tiers import enabled, protect_price
    if enabled(cfg_dict):
        final_amount = max(1000, protect_price(base_amount, vip_pct, raw_cost if raw_cost > 0 else None)["amount"])

    return {
        "unit_price": unit_price,
        "effective_unit_price": effective_unit,
        "is_sale": is_sale,
        "sale_pct": sale_pct,
        "base_amount": base_amount,
        "amount": final_amount,
        "cost_amount": cost_amount,
    }


_MXH_PLATFORM_DOMAINS = {
    "tiktok": ("tiktok.com", "tiktokv.com"),
    "facebook": ("facebook.com", "fb.com", "fb.watch", "fb.me"),
    "instagram": ("instagram.com", "instagr.am"),
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "telegram": ("t.me", "telegram.me", "telegram.dog"),
    "threads": ("threads.net", "threads.com"),
    "twitter": ("twitter.com", "x.com", "t.co"),
    "shopee": ("shopee.vn", "shp.ee", "shopee.com"),
}

_MXH_PLATFORM_LABELS = {
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "instagram": "Instagram",
    "youtube": "YouTube",
    "telegram": "Telegram",
    "threads": "Threads",
    "twitter": "X (Twitter)",
    "shopee": "Shopee",
}

_MXH_PLATFORM_HINTS = {
    "tiktok": "https://www.tiktok.com/@username/video/...",
    "facebook": "https://www.facebook.com/...",
    "instagram": "https://www.instagram.com/...",
    "youtube": "https://www.youtube.com/watch?v=...",
    "telegram": "https://t.me/...",
    "threads": "https://www.threads.net/@username",
    "twitter": "https://x.com/username",
    "shopee": "https://shopee.vn/...",
}

_MXH_PLATFORM_ALIASES = {
    "tiktok": "tiktok",
    "tik tok": "tiktok",
    "tt": "tiktok",
    "facebook": "facebook",
    "fb": "facebook",
    "instagram": "instagram",
    "ig": "instagram",
    "insta": "instagram",
    "youtube": "youtube",
    "yt": "youtube",
    "ytb": "youtube",
    "telegram": "telegram",
    "tg": "telegram",
    "tele": "telegram",
    "threads": "threads",
    "thread": "threads",
    "twitter": "twitter",
    "x": "twitter",
    "x.com": "twitter",
    "shopee": "shopee",
    "shoppe": "shopee",
}


def normalize_mxh_platform(raw_platform: str = "", category: str = "", name: str = "") -> str:
    p = str(raw_platform or "").strip().lower()
    if p in _MXH_PLATFORM_ALIASES:
        return _MXH_PLATFORM_ALIASES[p]
    for text in (str(category or "").lower(), str(name or "").lower()):
        if not text:
            continue
        if "tik tok" in text or "tiktok" in text:
            return "tiktok"
        if "facebook" in text or re.search(r"\bfb\b", text):
            return "facebook"
        if "instagram" in text or re.search(r"\b(ig|insta)\b", text):
            return "instagram"
        if "youtube" in text or re.search(r"\byt\b", text):
            return "youtube"
        if "telegram" in text or re.search(r"\btele\b", text):
            return "telegram"
        if "threads" in text:
            return "threads"
        if "twitter" in text or "x.com" in text or "x - twitter" in text:
            return "twitter"
        if "shopee" in text or "shoppe" in text:
            return "shopee"
    return ""


def _detect_host_social_platform(host: str) -> str:
    h = str(host or "").strip().lower().rstrip(".")
    if not h:
        return ""
    for plat, domains in _MXH_PLATFORM_DOMAINS.items():
        for dom in domains:
            if h == dom or h.endswith("." + dom):
                return plat
    return ""


_FB_POST_SEGMENTS = frozenset({
    "posts", "videos", "video", "photos", "photo", "reel", "reels", "permalink", "share",
    "story", "stories", "live_videos",
})
_FB_POST_QUERY_KEYS = frozenset({"fbid", "story_fbid", "v", "post_id", "multi_permalinks", "set"})
_FB_POST_ACTIONS = frozenset({"like", "comment", "share"})


def _ascii_fold(text: str) -> str:
    import unicodedata

    folded = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def _is_facebook_post_package(s_dict: dict) -> bool:
    """Like / comment / share packages act on one post; monthly packages watch a whole profile or page."""
    folded = _ascii_fold(f"{s_dict.get('category', '')} {s_dict.get('name', '')}")
    if "thang" in folded:
        return False
    action = str(s_dict.get("action") or "").strip().lower()
    if action in _FB_POST_ACTIONS:
        return True
    return bool(re.search(r"like bai viet|binh luan|share", _ascii_fold(s_dict.get("category", ""))))


def _facebook_url_points_at_post(parsed) -> bool:
    """True for post / video / reel / photo / share links; False for profile.php, bare usernames and pages."""
    from urllib.parse import parse_qs

    host = (parsed.hostname or "").lower()
    if host == "fb.watch":
        return True
    if host == "fb.me":
        return True  # short link: the real target is unknown until it is followed
    if set(parse_qs(parsed.query or "")) & _FB_POST_QUERY_KEYS:
        return True
    segments = [seg.lower() for seg in (parsed.path or "").split("/") if seg]
    # The keyword must be followed by an id: "/user/posts/123" is a post, "/user/videos" is a tab.
    return any(seg in _FB_POST_SEGMENTS for seg in segments[:-1])



def validate_mxh_link_platform(link: str, s_target: dict = None, explicit_platform: str = "") -> tuple[bool, str]:
    """
    Xác thực tên miền của link MXH khớp đúng nền tảng của gói dịch vụ đã chọn.
    Trả về (True, "") nếu hợp lệ hoặc dịch vụ đa nền tảng;
    Trả về (False, hướng_dẫn_tiếng_Việt) nếu link sai nền tảng / sai domain.
    """
    from urllib.parse import urlparse

    if MXH_UNSAFE_TARGET_RE.search(str(link or "").strip()):
        return False, "Vui lòng nhập Link hoặc Tên người dùng MXH hợp lệ."

    s_dict = s_target if isinstance(s_target, dict) else {}
    expected = normalize_mxh_platform(
        s_dict.get("platform") or explicit_platform,
        s_dict.get("category", ""),
        s_dict.get("name", ""),
    )
    if not expected:
        return True, ""

    raw = str(link or "").strip()
    if not raw or raw.upper() == "GIFT_PENDING":
        return True, ""

    candidate_url = ""
    if re.match(r"^https?://", raw, flags=re.IGNORECASE):
        candidate_url = raw
    else:
        m_dom = re.search(
            r"(?<![A-Za-z0-9._@-])((?:[a-z0-9-]+\.)+[a-z]{2,})(?=[/?#:]|$)",
            raw,
            flags=re.IGNORECASE,
        )
        if m_dom:
            candidate_url = "https://" + raw.lstrip("/")

    post_only = expected == "facebook" and _is_facebook_post_package(s_dict)
    post_hint = (
        "Gói này tăng tương tác cho một bài viết / video / ảnh cụ thể, không dùng cho trang cá nhân. "
        "Vui lòng dán link bài viết Facebook (ví dụ: https://www.facebook.com/tên.trang/posts/…)."
    )

    if not candidate_url:
        # Bare username / numeric UID (cho phép cho một số dịch vụ Follow / Profile)
        if post_only and not re.fullmatch(r"[0-9]{5,25}", raw):
            return False, post_hint  # a bare name is a profile; a numeric id may be a post id
        return True, ""

    try:
        parsed = urlparse(candidate_url)
        host = (parsed.hostname or "").strip().lower()
    except Exception:
        host = ""

    if not host:
        return True, ""

    detected = _detect_host_social_platform(host)
    exp_label = _MXH_PLATFORM_LABELS.get(expected, expected.title())
    exp_hint = _MXH_PLATFORM_HINTS.get(expected, "")

    if detected == expected:
        if post_only and not _facebook_url_points_at_post(parsed):
            return False, post_hint
        return True, ""

    if detected and detected != expected:
        det_label = _MXH_PLATFORM_LABELS.get(detected, detected.title())
        return (
            False,
            f"Link bạn nhập thuộc nền tảng {det_label}, không khớp với gói dịch vụ {exp_label} đã chọn. "
            f"Vui lòng dán đúng link {exp_label} (ví dụ: {exp_hint}) hoặc chọn lại đúng nền tảng!",
        )

    return (
        False,
        f"Đường dẫn ({host}) không thuộc nền tảng {exp_label}. "
        f"Vui lòng dán đúng link {exp_label} (ví dụ: {exp_hint})!",
    )


_UNSET_SEND_MSG_FN = object()


def resolve_hotlike_package_spec(service_cfg, default_mother_price: int = 0) -> tuple[int, int, int, int]:
    """Return (min_quantity, markup_percent, mother_price_per_thousand, min_cost) for a hotlike package."""
    svc = service_cfg if isinstance(service_cfg, dict) else {}
    try:
        minimum = max(2000, int(svc.get("min_quantity", 2000)))
    except (TypeError, ValueError):
        minimum = 2000
    try:
        markup = min(1000, max(0, int(svc.get("markup_percent", 200))))
    except (TypeError, ValueError):
        markup = 200
    try:
        mother_price = int(svc.get("mother_price_per_thousand"))
    except (TypeError, ValueError):
        mother_price = 0
    if mother_price <= 0:
        legacy_tiers = svc.get("price_tiers", [])
        if isinstance(legacy_tiers, list):
            valid_tiers = []
            for tier in legacy_tiers:
                if not isinstance(tier, dict):
                    continue
                try:
                    quantity = int(tier.get("quantity"))
                    provider_cost = int(tier.get("provider_cost"))
                except (TypeError, ValueError):
                    continue
                if quantity > 0 and provider_cost > 0:
                    valid_tiers.append((quantity, provider_cost))
            if valid_tiers:
                quantity, provider_cost = min(valid_tiers, key=lambda tier: tier[0])
                mother_price = (provider_cost * 1000 + quantity - 1) // quantity
    if mother_price <= 0 and default_mother_price > 0 and "mother_price_per_thousand" not in svc and "price_tiers" not in svc:
        mother_price = default_mother_price
    min_cost = (minimum * mother_price + 999) // 1000 if mother_price > 0 else 0
    return minimum, markup, mother_price, min_cost


def check_upstream_balance_guard(
    cfg,
    partner: str,
    cost_amount: int,
    *,
    send_msg_fn=_UNSET_SEND_MSG_FN,
    context_label: str = "",
) -> tuple[bool, str]:
    """
    Kiểm tra số dư bộ đệm (cached balance) của đối tác (TangTim / AutoNhanh) trước khi nhận đơn:
    - Nếu `cost_amount` vượt quá số dư khả dụng đã biết, HOẶC chế độ chặn số dư thấp (`low_balance_block`)
      đang bật khi số dư dưới ngưỡng: lập tức cảnh báo Telegram Admin và trả về (False, thông_báo_bảo_trì).
    - Không bao giờ lộ tên đối tác hay thông tin số dư trong thông báo gửi khách.
    """
    cfg_dict = cfg if isinstance(cfg, dict) else {}
    pkey = str(partner or "").strip().lower()
    req_cost = max(0, int(cost_amount or 0))

    known_bal = None
    threshold = 0
    block_mode = bool(
        cfg_dict.get("low_balance_block_enabled")
        or cfg_dict.get("block_orders_on_low_balance")
    )

    if pkey == "tangtim":
        tt_cfg = cfg_dict.get("tangtim") if isinstance(cfg_dict.get("tangtim"), dict) else {}
        if tt_cfg.get("last_balance_vnd") is not None:
            try:
                known_bal = int(round(float(tt_cfg.get("last_balance_vnd"))))
            except (TypeError, ValueError):
                known_bal = None
        elif tt_cfg.get("last_balance_usd") is not None or tt_cfg.get("last_balance") is not None:
            raw_b = tt_cfg.get("last_balance_usd") if tt_cfg.get("last_balance_usd") is not None else tt_cfg.get("last_balance")
            usd_rate = safe_float(tt_cfg.get("usd_rate", 25500), default=25500.0, min_v=1000.0)
            try:
                known_bal = int(round(float(raw_b) * usd_rate))
            except (TypeError, ValueError):
                known_bal = None
        block_mode = block_mode or bool(
            tt_cfg.get("low_balance_block")
            or tt_cfg.get("block_on_low_balance")
        )
        threshold = safe_int(
            tt_cfg.get("balance_alert_threshold") or cfg_dict.get("min_tangtim_balance"),
            default=0,
            min_v=0,
        )
    elif pkey == "autonhanh":
        an_cfg = cfg_dict.get("autonhanh") if isinstance(cfg_dict.get("autonhanh"), dict) else {}
        hl_cfg = cfg_dict.get("hotlike_services") if isinstance(cfg_dict.get("hotlike_services"), dict) else {}
        raw_an_bal = an_cfg.get("last_balance") if an_cfg.get("last_balance") is not None else an_cfg.get("last_balance_vnd")
        if raw_an_bal is not None:
            try:
                known_bal = int(round(float(raw_an_bal)))
            except (TypeError, ValueError):
                known_bal = None
        block_mode = block_mode or bool(
            an_cfg.get("low_balance_block")
            or an_cfg.get("block_on_low_balance")
            or hl_cfg.get("low_balance_block")
        )
        threshold = safe_int(
            hl_cfg.get("balance_alert_threshold")
            or an_cfg.get("balance_alert_threshold")
            or cfg_dict.get("min_mother_balance"),
            default=0,
            min_v=0,
        )
    else:
        return True, ""

    if known_bal is None:
        return True, ""

    exceeds_balance = (req_cost > 0 and known_bal < req_cost)
    below_block_threshold = block_mode and (known_bal <= 0 or (threshold > 0 and known_bal < threshold))
    if not exceeds_balance and not below_block_threshold:
        return True, ""

    reason_admin = (
        f"Đơn mới ({context_label or pkey}) cần giá vốn {format_currency_vnd(req_cost)} "
        f"nhưng số dư khả dụng hiện tại chỉ còn {format_currency_vnd(known_bal)}."
        if exceeds_balance
        else f"Chế độ bảo vệ số dư thấp đang bật: số dư {format_currency_vnd(known_bal)} "
             f"dưới ngưỡng an toàn {format_currency_vnd(threshold)}."
    )

    should_notify = send_msg_fn is not None
    actual_send_msg_fn = None if send_msg_fn is _UNSET_SEND_MSG_FN else send_msg_fn

    if should_notify:
        alerted = False
        try:
            from services.telegram_bot import send_low_balance_alert_with_qr
            partner_topup_all = cfg_dict.get("partner_topup") if isinstance(cfg_dict.get("partner_topup"), dict) else {}
            p_topup = partner_topup_all.get(pkey) if isinstance(partner_topup_all.get(pkey), dict) else {}
            res_tg = send_low_balance_alert_with_qr(
                partner=pkey,
                balance=int(known_bal),
                threshold=max(threshold, req_cost),
                reason=reason_admin,
                force=True,
                partner_cfg=p_topup,
                send_msg_fn=actual_send_msg_fn,
            )
            alerted = bool(isinstance(res_tg, dict) and res_tg.get("ok"))
        except Exception:
            alerted = False

        if not alerted:
            try:
                tg_sender = actual_send_msg_fn
                if not callable(tg_sender):
                    from services.telegram_bot import send_telegram_msg as tg_sender
                tg_sender(
                    f"🚨 <b>[CHẶN ĐƠN TỰ ĐỘNG - SỐ DƯ {pkey.upper()} THẤP]</b>\n"
                    f"• Số dư hiện tại: <b>{format_currency_vnd(known_bal)}</b>\n"
                    f"• Giá vốn đơn yêu cầu: <b>{format_currency_vnd(req_cost)}</b>\n"
                    f"• Lý do: {reason_admin}\n"
                    f"👉 Vui lòng nạp thêm số dư để hệ thống nhận đơn lại bình thường!"
                )
            except Exception:
                pass

    return (
        False,
        "Dịch vụ hiện đang tạm bảo trì hệ thống xử lý tự động. "
        "Vui lòng thử lại sau ít phút hoặc liên hệ CSKH để được hỗ trợ ngay!",
    )

