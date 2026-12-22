"""Hardened Order Lookup service (Item D1-D5).

Rules enforced strictly server-side:
- Mode (a): Logged-in user (shared Zalo/Telegram session) + order_code -> ONLY returns order owned by user_id.
- Mode (b): Guest or unlinked order -> MUST provide BOTH order_code AND full normalized phone matching order.zalo.
- No 3rd mode (no phone-only, no email-only, no OTP).
- Rate limit: 10 req/min/IP, 30 req/hour/IP, and 5 failures -> 15-minute IP lockout.
- Unified error message: "Không tìm thấy đơn phù hợp." (never reveals existence).
- Strict whitelist output: never returns user_id, admin notes, IP, internal notes, token, or raw phone.
- 15-minute signed server lookup session cookie (also consumed by Item E4 review gate).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
from typing import Any, Optional

from flask import Request, Response

import models
from services.auth_session import (
    get_session_secret,
    is_secure_request,
    normalize_vn_phone,
)
from utils import format_currency_vnd

UNIFIED_NOT_FOUND_MSG = "Không tìm thấy đơn phù hợp."
LOOKUP_COOKIE_NAME = "dth_lookup_sess"
LOOKUP_SESSION_TTL_SECONDS = 15 * 60

RATE_LIMIT_PER_MIN = 10
RATE_LIMIT_PER_HOUR = 30
MAX_CONSECUTIVE_FAILURES = 5
FAILURE_LOCKOUT_SECONDS = 15 * 60

_RL_LOCK = threading.Lock()
_REQ_MIN: dict[str, list[float]] = {}
_REQ_HOUR: dict[str, list[float]] = {}
_FAIL_STREAK: dict[str, int] = {}
_LOCKED_UNTIL: dict[str, float] = {}

SERVICE_LABELS = {
    "hotlike": "Tăng Hot / Like Liên Quân",
    "chungsuc": "Sự Kiện Chung Sức Liên Quân",
    "locket": "Nâng Cấp Locket Gold VIP",
    "mxh": "Dịch Vụ Tăng Tương Tác MXH",
    "premium": "Dịch Vụ Tài Khoản Premium",
}

WHITELIST_KEYS = (
    "order_id",
    "service_type",
    "service_label",
    "package_name",
    "amount",
    "amount_formatted",
    "status",
    "status_key",
    "created_at",
    "can_review",
)


def reset_lookup_rate_limits() -> None:
    with _RL_LOCK:
        _REQ_MIN.clear()
        _REQ_HOUR.clear()
        _FAIL_STREAK.clear()
        _LOCKED_UNTIL.clear()


def canonical_status_key(raw_status: Optional[str]) -> str:
    up = str(raw_status or "PENDING").strip().upper()
    if up in ("COMPLETED", "DONE", "SUCCESS"):
        return "completed"
    if up in ("CANCELLED", "CANCELED", "FAILED", "EXPIRED", "REFUNDED"):
        return "cancelled"
    if up in ("PROCESSING", "DISPATCHING", "IN_PROGRESS", "MANUAL_REVIEW", "WAITING_GIFT_CLAIM"):
        return "processing"
    if up == "PAID":
        return "paid"
    return "pending"


def check_lookup_rate_limit(client_ip: str) -> tuple[bool, int]:
    """Check 15-min lockout, 10/min, and 30/hour limits. Returns (allowed, retry_after_sec)."""
    ip = str(client_ip or "127.0.0.1").strip() or "127.0.0.1"
    now = time.monotonic()
    with _RL_LOCK:
        if len(_REQ_HOUR) > 2048:
            for k in [bk for bk, ts in _REQ_HOUR.items() if not ts or ts[-1] <= now - 3600.0]:
                _REQ_HOUR.pop(k, None)
                _REQ_MIN.pop(k, None)
        if len(_LOCKED_UNTIL) > 2048:
            for k in [bk for bk, exp in _LOCKED_UNTIL.items() if exp <= now]:
                _LOCKED_UNTIL.pop(k, None)
        if len(_FAIL_STREAK) > 2048:
            _FAIL_STREAK.clear()

        lock_exp = _LOCKED_UNTIL.get(ip, 0.0)
        if lock_exp > now:
            return False, max(1, int(lock_exp - now))

        min_hist = [t for t in _REQ_MIN.get(ip, []) if t > now - 60.0]
        hour_hist = [t for t in _REQ_HOUR.get(ip, []) if t > now - 3600.0]

        if len(min_hist) >= RATE_LIMIT_PER_MIN:
            _REQ_MIN[ip] = min_hist
            return False, max(1, int(60.0 - (now - min_hist[0])))
        if len(hour_hist) >= RATE_LIMIT_PER_HOUR:
            _REQ_HOUR[ip] = hour_hist
            return False, max(1, int(3600.0 - (now - hour_hist[0])))

        min_hist.append(now)
        hour_hist.append(now)
        _REQ_MIN[ip] = min_hist
        _REQ_HOUR[ip] = hour_hist
        return True, 0


def record_lookup_failure(client_ip: str) -> bool:
    """Increment failure streak; return True if IP is now locked for 15 minutes."""
    ip = str(client_ip or "127.0.0.1").strip() or "127.0.0.1"
    now = time.monotonic()
    with _RL_LOCK:
        streak = _FAIL_STREAK.get(ip, 0) + 1
        if streak >= MAX_CONSECUTIVE_FAILURES:
            _FAIL_STREAK[ip] = 0
            _LOCKED_UNTIL[ip] = now + FAILURE_LOCKOUT_SECONDS
            return True
        _FAIL_STREAK[ip] = streak
        return False


def clear_lookup_failures(client_ip: str) -> None:
    ip = str(client_ip or "127.0.0.1").strip() or "127.0.0.1"
    with _RL_LOCK:
        _FAIL_STREAK.pop(ip, None)


def serialize_order_whitelisted(order: models.Order) -> dict[str, Any]:
    """D5: Strictly whitelisted public order payload (zero user_id/IP/admin/internal notes)."""
    st_raw = str(order.status or "PENDING").strip().upper()
    st_key = canonical_status_key(st_raw)
    stype = str(order.service_type or "").strip().lower()
    amt = int(order.amount or 0)
    return {
        "order_id": str(order.order_id),
        "service_type": stype,
        "service_label": SERVICE_LABELS.get(stype, stype.upper() or "Dịch vụ DTHub"),
        "package_name": str(order.package_name or SERVICE_LABELS.get(stype) or "Gói dịch vụ"),
        "amount": amt,
        "amount_formatted": format_currency_vnd(amt),
        "status": st_raw,
        "status_key": st_key,
        "created_at": models.format_datetime_vn(order.created_at) if order.created_at else "—",
        "can_review": st_key == "completed",
    }


def _sign_lookup_token(order_id: str, exp_unix: int) -> str:
    payload = f"{order_id.upper()}|{exp_unix}"
    sig = hmac.new(get_session_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def set_lookup_session_cookie(response: Response, order_id: str, req: Request) -> int:
    exp_unix = int(time.time()) + LOOKUP_SESSION_TTL_SECONDS
    token = _sign_lookup_token(order_id, exp_unix)
    response.set_cookie(
        LOOKUP_COOKIE_NAME,
        token,
        max_age=LOOKUP_SESSION_TTL_SECONDS,
        httponly=True,
        secure=is_secure_request(req),
        samesite="Lax",
        path="/",
    )
    return LOOKUP_SESSION_TTL_SECONDS


def verify_lookup_session_cookie(req: Request, expected_order_id: Optional[str] = None) -> tuple[Optional[str], bool]:
    """Verify 15-min lookup session cookie. Returns (verified_order_id_or_None, was_expired)."""
    raw = req.cookies.get(LOOKUP_COOKIE_NAME)
    if not raw or "." not in raw:
        return None, False
    payload, sig = raw.rsplit(".", 1)
    expected_sig = hmac.new(get_session_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig.encode("utf-8"), expected_sig.encode("utf-8")):
        return None, False
    parts = payload.split("|", 1)
    if len(parts) != 2:
        return None, False
    oid, exp_str = parts[0].strip().upper(), parts[1].strip()
    try:
        exp_unix = int(exp_str)
    except ValueError:
        return None, False
    if expected_order_id and oid != expected_order_id.strip().upper():
        return None, False
    if int(time.time()) > exp_unix:
        return None, True
    return oid, False


def authorize_order_lookup(
    db,
    *,
    order_code: str,
    phone: str,
    current_user: Optional[dict],
) -> Optional[models.Order]:
    """D1 2-mode verification gate. Returns Order only if strictly authorized, else None."""
    clean_code = str(order_code or "").strip().lstrip("#").upper()
    if not clean_code or len(clean_code) < 3 or len(clean_code) > 48:
        return None

    order = db.query(models.Order).filter(models.Order.order_id == clean_code).first()
    if order is None:
        return None

    order_uid = str(getattr(order, "user_id", "") or "").strip()

    # Mode (a): Order belongs to a registered user_id -> ONLY that user's session may view it
    if order_uid:
        if current_user and str(current_user.get("id") or "") == order_uid:
            return order
        # Never return another user's order even if caller knows the code or phone
        return None

    # Mode (b): Unlinked / guest order -> MUST provide FULL phone matching order.zalo
    provided_phone = normalize_vn_phone(phone)
    stored_phone = normalize_vn_phone(getattr(order, "zalo", "") or "")
    if not provided_phone or not stored_phone or len(provided_phone) < 9:
        return None
    if hmac.compare_digest(provided_phone.encode("utf-8"), stored_phone.encode("utf-8")):
        return order
    return None


def build_order_share_token(order: models.Order) -> str:
    """Derive a deterministic, non-sequential HMAC share token bound to order_id + order.token."""
    oid = str(getattr(order, "order_id", "") or "").strip().upper()
    raw_tok = str(getattr(order, "token", "") or "").strip()
    if not oid or not raw_tok:
        return ""
    msg = f"share:{oid}:{raw_tok}".encode("utf-8")
    return hmac.new(get_session_secret(), msg, hashlib.sha256).hexdigest()[:32]


def verify_order_share_token(order: models.Order, provided_token: Optional[str]) -> bool:
    """Constant-time verification of share-link ?token=xxx without leaking order existence."""
    candidate = str(provided_token or "").strip()
    if not candidate or len(candidate) < 16 or len(candidate) > 128:
        return False
    expected_share = build_order_share_token(order)
    if expected_share and hmac.compare_digest(candidate.encode("utf-8"), expected_share.encode("utf-8")):
        return True
    raw_tok = str(getattr(order, "token", "") or "").strip()
    if len(raw_tok) >= 16 and hmac.compare_digest(candidate.encode("utf-8"), raw_tok.encode("utf-8")):
        return True
    return False


def build_order_share_url(order: models.Order, origin: str) -> str:
    """Build real external share URL `/don-hang/[id]?token=xxx`."""
    oid = str(getattr(order, "order_id", "") or "").strip().upper()
    tok = build_order_share_token(order)
    base = str(origin or "https://dth206.vercel.app").strip().rstrip("/")
    if not oid or not tok:
        return f"{base}/tra-cuu"
    return f"{base}/don-hang/{oid}?token={tok}"


def resolve_order_vietqr_url(order: models.Order, cfg: Optional[dict] = None) -> str:
    """Return existing order.qr_url or construct VietQR image URL for pending orders when bank config exists."""
    direct = str(getattr(order, "qr_url", "") or "").strip()
    if direct.startswith(("https://", "http://", "data:image/", "/")):
        return direct
    payment = (cfg or {}).get("payment") if isinstance(cfg, dict) else None
    if not isinstance(payment, dict):
        return ""
    bank_id = str(payment.get("bank_id") or "").strip()
    acc_no = str(payment.get("account_number") or "").strip()
    acc_name = str(payment.get("account_name") or "").strip()
    amt = int(getattr(order, "amount", 0) or 0)
    oid = str(getattr(order, "order_id", "") or "").strip().upper()
    if not bank_id or not acc_no or amt <= 0 or not oid:
        return ""
    from urllib.parse import quote

    url = f"https://img.vietqr.io/image/{quote(bank_id)}-{quote(acc_no)}-compact2.png?amount={amt}&addInfo={quote(oid)}"
    if acc_name:
        url += f"&accountName={quote(acc_name)}"
    return url
