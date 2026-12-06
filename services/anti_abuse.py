# -*- coding: utf-8 -*-
"""
Cluster 4 Feature 10: Anti-Abuse Guard (`services/anti_abuse.py`).
  - Affiliate self-referral blocker (matching Zalo phone, IP, or browser fingerprint).
  - Voucher & GiftCode brute-force rate limiter (> 8 wrong attempts / 5 min / IP).
  - Limited-slot simultaneous PENDING spam throttle.
  - Persistent audit logging into `models.AbuseSignalLog`.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from datetime import timedelta

import models
from utils import now_gmt7
from validation import safe_str

logger = logging.getLogger("anti_abuse")

_BRUTE_LOCK = threading.Lock()
_BRUTE_BUCKETS: dict[str, list[float]] = {}
_BRUTE_WINDOW_SEC = 300.0  # 5 minutes
_BRUTE_MAX_FAILS = 8
_BRUTE_MAX_KEYS = 4096

_FP_AFFILIATE_LOCK = threading.Lock()
_AFFILIATE_IP_FP_MAP: dict[str, set[str]] = {}  # ref_code -> set of known owner ip/fp tokens
_AFFILIATE_MAX_CODES = 2048
_AFFILIATE_MAX_TOKENS_PER_CODE = 64


def reset_anti_abuse_state() -> None:
    """Clear in-memory rate-limit buckets (used by isolated tests)."""
    with _BRUTE_LOCK:
        _BRUTE_BUCKETS.clear()
    with _FP_AFFILIATE_LOCK:
        _AFFILIATE_IP_FP_MAP.clear()


def _norm_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    return digits


def log_abuse_signal(
    signal_type: str,
    ip_address: str = "",
    phone: str = "",
    detail: str = "",
    blocked: bool = False,
    db=None,
) -> dict | None:
    """Persist an anti-abuse event into `models.AbuseSignalLog` safely (never raises to caller)."""
    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        row = models.AbuseSignalLog(
            signal_type=safe_str(signal_type, max_len=48) or "unknown",
            ip_address=safe_str(ip_address, max_len=64),
            phone=_norm_phone(phone)[:32],
            detail=safe_str(detail, max_len=500),
            blocked=bool(blocked),
            created_at=now_gmt7(),
        )
        sess.add(row)
        sess.commit()
        sess.refresh(row)
        return row.to_dict()
    except Exception as exc:
        try:
            sess.rollback()
        except Exception:
            pass
        logger.warning("[anti_abuse log warning] %s", exc)
        return None
    finally:
        if own_db:
            sess.close()


def register_affiliate_owner_signal(ref_code: str, ip_address: str = "", fingerprint: str = "") -> None:
    """Remember an affiliate owner's IP / browser fingerprint when they create/manage their referral link."""
    code = safe_str(ref_code, max_len=32).upper()
    if not code:
        return
    with _FP_AFFILIATE_LOCK:
        if code not in _AFFILIATE_IP_FP_MAP and len(_AFFILIATE_IP_FP_MAP) >= _AFFILIATE_MAX_CODES:
            oldest_key = next(iter(_AFFILIATE_IP_FP_MAP))
            _AFFILIATE_IP_FP_MAP.pop(oldest_key, None)
        bucket = _AFFILIATE_IP_FP_MAP.setdefault(code, set())
        if len(bucket) < _AFFILIATE_MAX_TOKENS_PER_CODE:
            if ip_address and ip_address not in ("127.0.0.1", ""):
                bucket.add(f"ip:{ip_address.strip()}")
            if fingerprint:
                bucket.add(f"fp:{fingerprint.strip()[:120]}")


def check_affiliate_self_referral(
    ref_code: str,
    buyer_phone: str = "",
    buyer_ip: str = "",
    fingerprint: str = "",
    db=None,
) -> tuple[bool, str]:
    """
    Detect and block Affiliate self-referral when the buyer matches the affiliate owner's:
      - Zalo phone number, OR
      - Registered/recent IP address, OR
      - Browser fingerprint token.
    Returns `(is_blocked, reason)`.
    """
    code = safe_str(ref_code, max_len=32).upper()
    if not code:
        return False, ""

    b_phone = _norm_phone(buyer_phone)
    b_ip = safe_str(buyer_ip, max_len=64)
    b_fp = safe_str(fingerprint, max_len=120)

    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        aff = None
        if hasattr(models, "AffiliateAccount"):
            aff = sess.query(models.AffiliateAccount).filter_by(ref_code=code).first()

        reason = ""
        if aff is not None:
            aff_phone = _norm_phone(getattr(aff, "zalo_phone", "") or "")
            if aff_phone and b_phone and aff_phone == b_phone:
                reason = "Phát hiện tự giới thiệu Affiliate trùng số điện thoại Zalo chủ mã ref."

        if not reason:
            with _FP_AFFILIATE_LOCK:
                known = _AFFILIATE_IP_FP_MAP.get(code, set())
                if b_ip and f"ip:{b_ip}" in known:
                    reason = "Phát hiện tự giới thiệu Affiliate trùng địa chỉ IP với chủ mã ref."
                elif b_fp and f"fp:{b_fp}" in known:
                    reason = "Phát hiện tự giới thiệu Affiliate trùng dấu vân tay trình duyệt (fingerprint)."

        if not reason and aff is not None and b_ip and b_ip not in ("127.0.0.1", ""):
            # Cross-check if affiliate's own zalo_phone recently placed an order from this exact IP
            aff_phone = _norm_phone(getattr(aff, "zalo_phone", "") or "")
            if aff_phone:
                same_ip_order = (
                    sess.query(models.Order.order_id)
                    .filter(
                        models.Order.zalo == aff_phone,
                        models.Order.ip_address == b_ip,
                    )
                    .first()
                )
                if same_ip_order is not None:
                    reason = "Phát hiện tự giới thiệu Affiliate cùng IP với tài khoản chủ mã ref."

        if reason:
            log_abuse_signal(
                signal_type="affiliate_self_referral",
                ip_address=b_ip,
                phone=b_phone,
                detail=f"ref={code} | {reason}",
                blocked=True,
                db=sess,
            )
            return True, reason
        return False, ""
    except Exception as exc:
        try:
            sess.rollback()
        except Exception:
            pass
        logger.warning("[check_affiliate_self_referral warning] %s", exc)
        return False, ""
    finally:
        if own_db:
            sess.close()


def is_code_bruteforce_blocked(ip_address: str) -> bool:
    ip = safe_str(ip_address, max_len=64) or "unknown"
    now_mono = time.monotonic()
    with _BRUTE_LOCK:
        hits = [ts for ts in _BRUTE_BUCKETS.get(ip, []) if (now_mono - ts) < _BRUTE_WINDOW_SEC]
        if hits:
            _BRUTE_BUCKETS[ip] = hits
        else:
            _BRUTE_BUCKETS.pop(ip, None)
        return len(hits) > _BRUTE_MAX_FAILS


def record_code_bruteforce_failure(
    ip_address: str,
    code_type: str = "voucher",
    code_attempted: str = "",
    db=None,
) -> tuple[bool, int]:
    """
    Record an invalid Voucher / GiftCode attempt for `ip_address`.
    If failures exceed 8 within 5 minutes, blocks further attempts and logs to `AbuseSignalLog`.
    Returns `(is_now_blocked, failure_count)`.
    """
    ip = safe_str(ip_address, max_len=64) or "unknown"
    now_mono = time.monotonic()
    with _BRUTE_LOCK:
        if ip not in _BRUTE_BUCKETS and len(_BRUTE_BUCKETS) >= _BRUTE_MAX_KEYS:
            stale = [
                k for k, arr in _BRUTE_BUCKETS.items()
                if not any((now_mono - ts) < _BRUTE_WINDOW_SEC for ts in arr)
            ]
            for k in stale:
                _BRUTE_BUCKETS.pop(k, None)
            if len(_BRUTE_BUCKETS) >= _BRUTE_MAX_KEYS:
                _BRUTE_BUCKETS.pop(next(iter(_BRUTE_BUCKETS)), None)
        hits = [ts for ts in _BRUTE_BUCKETS.get(ip, []) if (now_mono - ts) < _BRUTE_WINDOW_SEC]
        hits.append(now_mono)
        _BRUTE_BUCKETS[ip] = hits
        cnt = len(hits)

    blocked = cnt > _BRUTE_MAX_FAILS
    if blocked or cnt in (5, _BRUTE_MAX_FAILS):
        log_abuse_signal(
            signal_type="voucher_giftcode_bruteforce",
            ip_address=ip,
            detail=f"type={code_type} attempts_5m={cnt} last_code={safe_str(code_attempted, max_len=32)}",
            blocked=blocked,
            db=db,
        )
    return blocked, cnt


def check_limited_slot_pending_spam(
    ip_address: str,
    phone: str = "",
    service_type: str = "",
    max_pending: int = 3,
    window_minutes: int = 30,
    db=None,
) -> tuple[bool, str]:
    """
    Throttle excessive simultaneous PENDING orders on limited-slot services (`premium`, `chungsuc`, `locket`)
    to prevent slot hoarding without payment.
    """
    stype = safe_str(service_type, max_len=32).lower()
    if stype not in ("premium", "chungsuc", "locket"):
        return False, ""

    ip = safe_str(ip_address, max_len=64)
    norm_ph = _norm_phone(phone)
    if not ip and not norm_ph:
        return False, ""

    own_db = db is None
    sess = models.SessionLocal() if own_db else db
    try:
        cutoff = now_gmt7() - timedelta(minutes=window_minutes)
        q = sess.query(models.Order).filter(
            models.Order.service_type == stype,
            models.Order.status == "PENDING",
            models.Order.created_at >= cutoff,
        )
        filters = []
        if ip:
            filters.append(models.Order.ip_address == ip)
        if norm_ph:
            filters.append(models.Order.zalo == norm_ph)
        if not filters:
            return False, ""

        from sqlalchemy import or_
        pending_cnt = q.filter(or_(*filters)).count()
        if pending_cnt >= max_pending:
            reason = (
                f"Bạn đang có {pending_cnt} đơn chờ thanh toán cho dịch vụ giới hạn slot ({stype}). "
                "Vui lòng hoàn tất hoặc chờ đơn cũ hết hạn trước khi tạo thêm!"
            )
            log_abuse_signal(
                signal_type="limited_slot_pending_spam",
                ip_address=ip,
                phone=norm_ph,
                detail=f"service={stype} pending_30m={pending_cnt}",
                blocked=True,
                db=sess,
            )
            return True, reason
        return False, ""
    except Exception as exc:
        try:
            sess.rollback()
        except Exception:
            pass
        logger.warning("[check_limited_slot_pending_spam warning] %s", exc)
        return False, ""
    finally:
        if own_db:
            sess.close()
