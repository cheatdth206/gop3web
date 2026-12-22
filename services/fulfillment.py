"""
Unified, Serverless-safe, strictly idempotent Order & Cart Batch Fulfillment Engine.

- ZERO detached `threading.Thread(..., daemon=True).start()` after HTTP return.
- Multi-item cart batches fan out via `concurrent.futures.ThreadPoolExecutor(max_workers=3)`
  and ALWAYS `.result(timeout=...)` + commit final DB states before returning HTTP response.
- Multiple Locket items targeting the same username/UID run sequentially with shared UID cache.
- Strict idempotency locks (`is_dispatched` / `provider_pushed` / `partner_order_id` / `fulfilled_at`)
  guarantee external paid partner APIs (AutoNhanh, TangTim) are NEVER double-dispatched.
"""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import timedelta
import html
import json
import logging
import math
import os
import re
import secrets
import threading
import time
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError

import models
from utils import clean_locket_username, format_currency_vnd, normalize_phone_vn, now_gmt7

logger = logging.getLogger("fulfillment_service")

LOCKET_SHADOW_MODULE_URL = "https://raw.githubusercontent.com/dth20006/shadow/main/dth.sgmodule"
STUCK_DISPATCHING_SECONDS = 180
PARTNER_CALL_TIMEOUT_SECONDS = 5.5
CART_BATCH_OVERALL_TIMEOUT_SECONDS = 9.5
_AFFILIATE_ELIGIBLE_ORDER_STATUSES = frozenset({
    "PAID",
    "DISPATCHING",
    "PROCESSING",
    "COMPLETED",
    "DONE",
})


def _new_independent_session():
    """Create a brand-new independent SQLAlchemy Session (never shares Flask scoped_session across threads)."""
    factory = getattr(models.SessionLocal, "session_factory", None)
    if callable(factory):
        return factory()
    return models.SessionLocal()


def _resolve_affiliate_voucher_code(sess, affiliate, referrer_zalo_norm: str) -> str:
    """Return existing reward_voucher_code for affiliate or deterministically derive a collision-free AFFxxxxxx code."""
    existing_code = str(getattr(affiliate, "reward_voucher_code", None) or "").strip().upper()
    if existing_code:
        return existing_code

    for salt in range(0, 8):
        cand = str(models.generate_affiliate_voucher_code(referrer_zalo_norm, salt=salt) or "").strip().upper()
        if not cand:
            continue
        other_aff = (
            sess.query(models.AffiliateAccount.id)
            .filter(
                models.AffiliateAccount.reward_voucher_code == cand,
                models.AffiliateAccount.id != affiliate.id,
            )
            .first()
        )
        if other_aff is not None:
            continue
        other_v = (
            sess.query(models.RefundVoucher)
            .filter(func.upper(models.RefundVoucher.code) == cand)
            .first()
        )
        if other_v is not None:
            bound_norm = normalize_phone_vn(getattr(other_v, "bound_target", None))
            if bound_norm and bound_norm != referrer_zalo_norm:
                continue
        return cand

    return str(models.generate_affiliate_voucher_code(referrer_zalo_norm) or "").strip().upper()


def award_affiliate_commission_if_eligible(session, order) -> dict | None:
    """
    Idempotently award affiliate referral commission into the referrer's dedicated
    RefundVoucher wallet (`AFFxxxxxx`) when an order is paid with real cash.

    Enforces ALL 4 Anti-Fraud Gates:
      1) Affiliate program enabled (`cfg["enabled"] is True`) & valid `ref_code` matching an `AffiliateAccount`.
      2) Block self-referral: normalized buyer Zalo must be non-empty and != normalized referrer Zalo.
      3) Real cash paid ONLY: excludes Voucher-paid portions, `paid_by_voucher`, and `#GC...` / `0đ` GiftCode orders;
         requires `cash_paid_amount >= cfg["min_order_cash_amount"]` and `cash_paid_amount > 0`.
      4) At-most-once idempotency via UNIQUE `AffiliateCommissionLog.order_id` inside a savepoint
         (`session.begin_nested()`), catching `IntegrityError` -> `None`.

    Never raises to callers so payment confirmation and order fulfillment are never disrupted.
    Returns a payout summary dict on newly awarded commission, or `None` if ineligible/already rewarded.
    """
    if order is None:
        return None

    owns_session = session is None
    sess = _new_independent_session() if owns_session else session
    try:
        if isinstance(order, str):
            lookup_oid = order.strip().upper()
            if not lookup_oid:
                return None
            order = sess.get(models.Order, lookup_oid)
            if order is None:
                return None

        oid = str(getattr(order, "order_id", "") or "").strip().upper()
        if not oid or oid.startswith("GC"):
            return None

        order_status = str(getattr(order, "status", "") or "").strip().upper()
        if order_status not in _AFFILIATE_ELIGIBLE_ORDER_STATUSES:
            return None

        # Gate 1: Affiliate program enabled + valid ref_code matching existing AffiliateAccount
        cfg = models.get_affiliate_config()
        if not isinstance(cfg, dict) or cfg.get("enabled") is not True:
            return None

        ref_code = str(models.get_order_ref_code(order) or "").strip().upper()
        if not ref_code:
            return None

        affiliate = (
            sess.query(models.AffiliateAccount)
            .filter(models.AffiliateAccount.ref_code == ref_code)
            .first()
        )
        if affiliate is None:
            return None

        # Gate 2: Block self-referral & require non-empty normalized buyer Zalo
        buyer_zalo_norm = normalize_phone_vn(getattr(order, "zalo", None))
        referrer_zalo_raw = str(getattr(affiliate, "zalo_phone", "") or "").strip()
        referrer_zalo_norm = normalize_phone_vn(referrer_zalo_raw)
        if not buyer_zalo_norm or not referrer_zalo_norm:
            return None
        if buyer_zalo_norm == referrer_zalo_norm:
            return None

        # Gate 3: Real cash paid ONLY (strictly excludes voucher-paid / paid_by_voucher / #GC GiftCode / 0đ)
        cash_paid_amount = int(models.get_order_cash_paid_amount(order) or 0)
        min_cash_amount = max(0, int(cfg.get("min_order_cash_amount") or 0))
        if cash_paid_amount <= 0 or cash_paid_amount < min_cash_amount:
            return None

        # Commission rate clamped strictly within [1.0, 30.0]
        raw_rate = (
            affiliate.custom_rate_pct
            if getattr(affiliate, "custom_rate_pct", None) is not None
            else cfg.get("default_commission_pct", 5.0)
        )
        try:
            pct = float(raw_rate)
            if not math.isfinite(pct):
                pct = float(cfg.get("default_commission_pct", 5.0))
        except (TypeError, ValueError):
            pct = float(cfg.get("default_commission_pct", 5.0))
        pct = round(max(1.0, min(30.0, pct)), 2)

        commission = int(round(cash_paid_amount * pct / 100.0))
        if commission <= 0:
            return None

        # Fast-path idempotency check before entering nested savepoint
        existing_log = (
            sess.query(models.AffiliateCommissionLog.id)
            .filter(models.AffiliateCommissionLog.order_id == oid)
            .first()
        )
        if existing_log is not None:
            return None

        vcode = _resolve_affiliate_voucher_code(sess, affiliate, referrer_zalo_norm)
        if not vcode:
            return None

        fmt_amount = f"{commission:,}".replace(",", ".")
        history_note = f"+{fmt_amount}đ hoa hồng giới thiệu đơn #{oid}"
        buyer_zalo_masked = models.mask_phone_public(buyer_zalo_norm)
        referrer_phone = referrer_zalo_raw or referrer_zalo_norm
        aff_id = affiliate.id
        aff_ref_code = str(affiliate.ref_code or ref_code).strip().upper()
        now_dt = now_gmt7()
        now_ts = int(now_dt.timestamp())
        now_iso = models._dt_to_iso(now_dt) if hasattr(models, "_dt_to_iso") else now_dt.isoformat()

        is_pg = bool(
            getattr(sess, "bind", None) is not None
            and getattr(getattr(sess.bind, "dialect", None), "name", "") == "postgresql"
        )

        # Gate 4: Atomic savepoint enforcing UNIQUE(AffiliateCommissionLog.order_id) lock
        new_voucher_balance = commission
        try:
            with sess.begin_nested():
                # Insert log FIRST and flush immediately so concurrent duplicates abort before touching voucher/stats
                comm_log = models.AffiliateCommissionLog(
                    order_id=oid,
                    ref_code=aff_ref_code,
                    referrer_zalo=referrer_phone,
                    buyer_zalo_masked=buyer_zalo_masked,
                    cash_paid_amount=cash_paid_amount,
                    commission_pct=pct,
                    commission_amount=commission,
                    created_at=now_dt,
                )
                sess.add(comm_log)
                sess.flush()

                voucher_q = sess.query(models.RefundVoucher).filter(
                    func.upper(models.RefundVoucher.code) == vcode
                )
                if is_pg:
                    voucher_q = voucher_q.with_for_update()
                voucher = voucher_q.first()

                if voucher is None:
                    hist_list = [
                        {
                            "type": "TOPUP",
                            "source": "AFFILIATE",
                            "order_id": oid,
                            "amount": commission,
                            "remaining_after": commission,
                            "initial_after": commission,
                            "note": history_note,
                            "at": now_ts,
                            "at_iso": now_iso,
                        }
                    ]
                    voucher = models.RefundVoucher(
                        code=vcode,
                        order_id=oid,
                        order_code=oid,
                        amount=commission,
                        initial_amount=commission,
                        remaining_amount=commission,
                        used_amount=0,
                        usage_history=json.dumps(hist_list, ensure_ascii=False),
                        bound_target=referrer_phone,
                        status="ACTIVE",
                        note=history_note,
                        created_at=now_dt,
                    )
                    sess.add(voucher)
                    new_voucher_balance = commission
                else:
                    old_init, old_rem, _old_used, raw_hist = models._resolve_voucher_balances(
                        voucher.amount,
                        getattr(voucher, "initial_amount", None),
                        getattr(voucher, "remaining_amount", None),
                        getattr(voucher, "used_amount", 0),
                        voucher.status,
                        getattr(voucher, "usage_history", None),
                    )
                    new_rem = old_rem + commission
                    new_init = old_init + commission
                    new_used = max(0, new_init - new_rem)
                    topup_entry = {
                        "type": "TOPUP",
                        "source": "AFFILIATE",
                        "order_id": oid,
                        "amount": commission,
                        "remaining_after": new_rem,
                        "initial_after": new_init,
                        "note": history_note,
                        "at": now_ts,
                        "at_iso": now_iso,
                    }
                    # Re-assign fresh copied list serialized to JSON so SQLAlchemy change tracking always persists it
                    new_hist = list(raw_hist) + [topup_entry]
                    voucher.amount = new_rem
                    voucher.initial_amount = new_init
                    voucher.remaining_amount = new_rem
                    voucher.used_amount = new_used
                    voucher.status = "ACTIVE"
                    voucher.bound_target = referrer_phone
                    voucher.usage_history = json.dumps(new_hist, ensure_ascii=False)
                    existing_note = str(voucher.note or "").strip()
                    updated_note = f"{existing_note} | {history_note}" if existing_note else history_note
                    voucher.note = updated_note[-2000:]
                    new_voucher_balance = new_rem

                sess.query(models.AffiliateAccount).filter(
                    models.AffiliateAccount.id == aff_id
                ).update(
                    {
                        "reward_voucher_code": vcode,
                        "referred_orders_count": func.coalesce(models.AffiliateAccount.referred_orders_count, 0) + 1,
                        "total_commission_earned": func.coalesce(models.AffiliateAccount.total_commission_earned, 0) + commission,
                    },
                    synchronize_session=False,
                )
                sess.flush()
        except IntegrityError:
            logger.debug("[Affiliate Commission] Duplicate payout blocked idempotently for order #%s", oid)
            return None

        try:
            sess.expire(affiliate)
        except Exception:
            pass

        if not sess.in_nested_transaction():
            sess.commit()

        logger.info(
            "[Affiliate Commission] Awarded +%sđ (%s%% of %sđ) to %s (voucher %s, balance=%sđ) for order #%s",
            fmt_amount,
            pct,
            cash_paid_amount,
            aff_ref_code,
            vcode,
            new_voucher_balance,
            oid,
        )
        return {
            "ok": True,
            "order_id": oid,
            "ref_code": aff_ref_code,
            "referrer_zalo": referrer_phone,
            "buyer_zalo_masked": buyer_zalo_masked,
            "cash_paid_amount": cash_paid_amount,
            "commission_pct": pct,
            "commission_amount": commission,
            "voucher_code": vcode,
            "voucher_remaining_amount": new_voucher_balance,
            "history_note": history_note,
        }
    except Exception as exc:
        logger.warning(
            "[award_affiliate_commission_if_eligible Error] order=%r: %s",
            getattr(order, "order_id", order),
            exc,
        )
        if owns_session or not getattr(sess, "is_active", True):
            try:
                sess.rollback()
            except Exception:
                pass
        return None
    finally:
        if owns_session:
            try:
                sess.close()
            except Exception:
                pass


def _is_stale_dispatching(order_obj) -> bool:
    """Return True if an order is stuck in DISPATCHING longer than STUCK_DISPATCHING_SECONDS without partner_order_id."""
    if not order_obj:
        return False
    st = str(getattr(order_obj, "status", "") or "").strip().upper()
    pst = str(getattr(order_obj, "partner_status", "") or "").strip().upper()
    if st != "DISPATCHING" and pst != "DISPATCHING":
        return False
    if getattr(order_obj, "partner_order_id", None):
        return False
    now_ms = models.now_utc_ms()
    ts_val = getattr(order_obj, "updated_at", None)
    if ts_val is None and hasattr(order_obj, "get_extra"):
        ts_val = order_obj.get_extra("dispatch_started_at")
    ts_ms = models.to_unix_ms(ts_val, assume_vn_if_naive=True) if ts_val is not None else None
    if ts_ms is None:
        return True
    return (now_ms - ts_ms) >= (STUCK_DISPATCHING_SECONDS * 1000)

_ORDER_LOCKS_GUARD = threading.Lock()
_ORDER_LOCKS: dict[str, threading.Lock] = {}

_LOCKET_USER_LOCKS_GUARD = threading.Lock()
_LOCKET_USER_LOCKS: dict[str, threading.Lock] = {}


def _get_order_lock(order_id: str) -> threading.Lock:
    key = str(order_id or "").strip().upper()
    with _ORDER_LOCKS_GUARD:
        lk = _ORDER_LOCKS.get(key)
        if lk is None:
            if len(_ORDER_LOCKS) > 2000:
                _ORDER_LOCKS.clear()
            lk = threading.Lock()
            _ORDER_LOCKS[key] = lk
        return lk


def _get_locket_user_lock(username_key: str) -> threading.Lock:
    key = str(username_key or "").strip().lower() or "_default"
    with _LOCKET_USER_LOCKS_GUARD:
        lk = _LOCKET_USER_LOCKS.get(key)
        if lk is None:
            if len(_LOCKET_USER_LOCKS) > 1000:
                _LOCKET_USER_LOCKS.clear()
            lk = threading.Lock()
            _LOCKET_USER_LOCKS[key] = lk
        return lk


def _is_locket_keep_gold(order_obj) -> bool:
    pkg_type = str(getattr(order_obj, "package_type", "") or getattr(order_obj, "package_id", "") or "").strip().lower()
    pkg_name = str(getattr(order_obj, "package_name", "") or "").strip().lower()
    if pkg_type == "no_dns" or "không giữ gold" in pkg_name or "khong giu gold" in pkg_name or "no_dns" in pkg_name:
        return False
    return (
        pkg_type == "with_dns"
        or "giữ gold" in pkg_name
        or "giu gold" in pkg_name
        or "vĩnh viễn" in pkg_name
        or "vinh vien" in pkg_name
        or "with_dns" in pkg_name
        or pkg_type == ""
    )


def _resolve_locket_uid_safe(clean_u: str, uid_cache: dict | None = None, allow_remote: bool = True) -> str | None:
    """Resolve Locket username -> UID safely with cache reuse; NEVER calls RevenueCat."""
    if not clean_u or clean_u.upper() in ("VIP", "GIFT_PENDING"):
        return None
    if re.fullmatch(r"[A-Za-z0-9_-]{28}", clean_u):
        return clean_u

    cache_key = clean_u.lower()
    if isinstance(uid_cache, dict) and cache_key in uid_cache:
        return uid_cache[cache_key]

    try:
        from locket_api import get_cached_profile
        cached = get_cached_profile(clean_u)
        if isinstance(cached, dict) and cached.get("uid"):
            uid_val = str(cached["uid"]).strip()
            if isinstance(uid_cache, dict):
                uid_cache[cache_key] = uid_val
            return uid_val
    except Exception:
        pass

    if not allow_remote:
        return None

    try:
        from locket_api import LocketAPI
        api = LocketAPI()
        try:
            uid_val = api.resolve_uid(clean_u, max_seconds=min(6.5, PARTNER_CALL_TIMEOUT_SECONDS))
        except TypeError:
            uid_val = api.resolve_uid(clean_u)
        if uid_val:
            uid_str = str(uid_val).strip()
            if isinstance(uid_cache, dict):
                uid_cache[cache_key] = uid_str
            return uid_str
    except Exception as exc:
        logger.debug("[Locket UID resolve fallback] @%s: %s", clean_u, exc)
    return None


def _detect_partner_and_error_kind(order_obj, error_msg: str) -> tuple[str, bool, bool]:
    """Identify partner ('tangtim'|'autonhanh') and whether error is low-balance or timeout."""
    oid = str(getattr(order_obj, "order_id", "") or "").strip().upper()
    stype = str(getattr(order_obj, "service_type", "") or "").strip().lower()
    err_low = str(error_msg or "").strip().lower()

    if stype == "mxh" or (not stype and oid.startswith("TT")) or "tangtim" in err_low:
        partner = "tangtim"
    elif stype in ("hotlike", "chungsuc") or (not stype and oid.startswith(("HL", "CS"))) or "autonhanh" in err_low:
        partner = "autonhanh"
    else:
        partner = "autonhanh"

    is_low_balance = any(
        kw in err_low
        for kw in (
            "not enough balance",
            "insufficient balance",
            "insufficient funds",
            "insufficient",
            "low balance",
            "không đủ số dư",
            "khong du so du",
            "hết xu",
            "het xu",
            "out_of_balance",
        )
    ) or ("thiếu " in err_low and ("xu" in err_low or "số dư" in err_low))

    is_timeout = any(
        kw in err_low
        for kw in (
            "read timed out",
            "timed out",
            "readtimeout",
            "connecttimeout",
            "timeout",
            "hết thời gian chờ",
        )
    )
    return partner, is_low_balance, is_timeout


def _send_fulfillment_failure_alert(order_obj, error_msg: str):
    """
    Notify Admin Telegram once with actionable [🚀 Đẩy Lại Đơn Ngay] button when fulfillment fails.
    - For dealer low-balance errors ('Not enough balance' / 'Thiếu Xu'): IMMEDIATELY sends partner top-up QR + Retry button.
    - For ReadTimeout / timeout errors: flags needs_sync_verify=True and sends Retry button.
    """
    try:
        if order_obj.get_extra("fail_alert_sent"):
            return
        from services.telegram_bot import (
            send_telegram_msg,
            _send_msg_with_optional_markup,
            send_low_balance_alert_with_qr,
        )
        oid = str(getattr(order_obj, "order_id", "") or "").strip().upper()
        bcode = str(getattr(order_obj, "batch_code", None) or order_obj.get_extra("batch_code") or "").strip().upper()
        partner, is_low_balance, is_timeout = _detect_partner_and_error_kind(order_obj, error_msg)
        partner_title = "TangTim" if partner == "tangtim" else "AutoNhanh"

        if is_low_balance:
            send_low_balance_alert_with_qr(
                partner=partner,
                reason=f"Đơn #{oid} ({order_obj.package_name or order_obj.service_type}) kẹt ví {partner_title}: {str(error_msg)[:180]}",
                force=True,
                order_id=oid,
                batch_code=bcode,
                send_msg_fn=send_telegram_msg,
            )
            order_obj.set_extra("fail_alert_sent", True)
            return

        kb = None
        try:
            from services.telegram_admin_bot import build_order_alert_keyboard
            kb = build_order_alert_keyboard(oid, order_obj.service_type, status="FAILED")
        except Exception:
            kb = None
        target = order_obj.uid or order_obj.username or order_obj.code or order_obj.link or order_obj.target or "N/A"
        batch_line = f"• Lô giỏ hàng: <code>{html.escape(bcode)}</code>\n" if bcode else ""
        if is_timeout:
            header = f"⏱ <b>[TIMEOUT ĐỐI TÁC {html.escape(partner_title.upper())}: #{html.escape(oid)}]</b>"
            sync_line = "🛡 <i>Đã bật chống đẩy trùng (needs_sync_verify=True): bấm Đẩy Lại sẽ kiểm tra /batches trước.</i>\n"
        else:
            header = f"🚨 <b>[LỖI ĐẨY ĐƠN TỰ ĐỘNG ({html.escape(partner_title)}): #{html.escape(oid)}]</b>"
            sync_line = ""
        msg = (
            f"{header}\n"
            f"{batch_line}"
            f"• Dịch vụ: <b>{html.escape(str(order_obj.package_name or order_obj.service_type or ''))}</b>\n"
            f"• Mục tiêu: <code>{html.escape(str(target))}</code>\n"
            f"• Lý do kỹ thuật: <code>{html.escape(str(error_msg)[:320])}</code>\n"
            f"{sync_line}"
            f"👉 Bấm <b>🚀 Đẩy Lại Đơn Ngay</b> hoặc xử lý trong Admin."
        )
        _send_msg_with_optional_markup(send_telegram_msg, msg, reply_markup=kb)
        order_obj.set_extra("fail_alert_sent", True)
    except Exception as exc:
        logger.warning("[Fulfillment failure alert error] #%s: %s", getattr(order_obj, "order_id", "?"), exc)


def _extract_partner_order_id(res) -> str | None:
    if res is None:
        return None
    if isinstance(res, dict):
        for k in ("id", "order_id", "order", "batch_id", "external_order_id"):
            val = res.get(k)
            if val:
                return str(val).strip()
        return None
    if isinstance(res, (int, str)):
        s = str(res).strip()
        if s and len(s) <= 64 and " " not in s:
            return s
    return None


_USER_FACING_VENDOR_RE = re.compile(
    r"(?:https?://\S*(?:autonhanh|autonanh|tangtim|tikwm|hotlike\.vn)\S*|autonhanh(?:\.com)?|autonanh(?:\.com)?|tangtim(?:\.vn)?|tikwm(?:\.com)?|hotlike\.vn)",
    re.IGNORECASE,
)


def _scrub_partner_error_for_user(raw_err: str) -> str:
    txt = str(raw_err or "").strip()
    if not txt:
        return "Hệ thống đang điều phối xử lý ưu tiên, vui lòng chờ giây lát."
    if _USER_FACING_VENDOR_RE.search(txt):
        return "Hệ thống đang điều phối xử lý ưu tiên, vui lòng kiểm tra lại sau ít phút."
    return txt[:300]


def _is_gift_order_pending(db, order_obj) -> bool:
    if hasattr(models, "mark_gift_ready_by_order"):
        try:
            models.mark_gift_ready_by_order(db, order_obj.order_id)
        except Exception:
            try:
                if db is not None:
                    db.rollback()
            except Exception:
                pass
    if hasattr(models, "is_gift_order") and models.is_gift_order(db, order_obj):
        return True
    for attr in ("target", "code", "username", "link", "uid"):
        if str(getattr(order_obj, attr, "") or "").strip().upper() == "GIFT_PENDING":
            return True
    return False


def order_needs_rescue(order_obj, db=None) -> bool:
    """Return True strictly when a paid/processing/stuck-dispatching order has NOT yet been fulfilled/dispatched."""
    if not order_obj:
        return False
    status = str(getattr(order_obj, "status", "") or "").strip().upper()
    if status == "DISPATCHING":
        return _is_stale_dispatching(order_obj)
    if status not in ("PAID", "PROCESSING"):
        return False

    if db is not None and _is_gift_order_pending(db, order_obj):
        return False
    for attr in ("target", "code", "username", "link", "uid"):
        if str(getattr(order_obj, attr, "") or "").strip().upper() == "GIFT_PENDING":
            return False

    pstat = str(getattr(order_obj, "partner_status", "") or "").strip().upper()
    if pstat == "GIFT_READY":
        return False

    oid = str(getattr(order_obj, "order_id", "") or "").strip().upper()
    stype = str(getattr(order_obj, "service_type", "") or "").strip().lower()
    if not stype:
        if oid.startswith("LK"):
            stype = "locket"
        elif oid.startswith("PR"):
            stype = "premium"

    if stype == "locket":
        # Any PAID/PROCESSING Locket order not yet COMPLETED must be completed immediately
        return status != "COMPLETED"

    if stype == "premium":
        # Premium requires manual admin delivery; only rescue if never marked dispatched/waiting delivery
        return not (
            order_obj.get_extra("is_dispatched")
            or order_obj.get_extra("provider_pushed")
            or pstat in ("WAITING_DELIVERY", "SUCCESS", "COMPLETED")
        )

    # Hotlike / Chung Sức / MXH: ONLY rescue if NOT already dispatched to Web Mẹ
    if getattr(order_obj, "partner_order_id", None):
        return False
    if order_obj.get_extra("is_dispatched") or order_obj.get_extra("provider_pushed") or order_obj.get_extra("fulfilled_at"):
        return False
    if pstat == "DISPATCHING":
        return _is_stale_dispatching(order_obj)
    if pstat in ("PROCESSING", "RUNNING", "SUCCESS", "FAILED", "ERROR", "MANUAL_REVIEW", "GIFT_READY"):
        return False
    return True


def _call_partner_bounded(
    fn,
    order_payload: dict,
    *,
    force: bool = False,
    accept_force: bool = False,
    timeout_sec: float = PARTNER_CALL_TIMEOUT_SECONDS,
) -> tuple[bool, bool, object]:
    """
    Invoke partner dispatch function under a strict bounded wall-clock timeout (<= 7.5s)
    so Vercel 15s serverless limits cannot be exceeded by slow partner sockets.
    Returns (timed_out, ok, res_or_err).
    """
    eff_timeout = min(
        PARTNER_CALL_TIMEOUT_SECONDS,
        max(0.1, float(PARTNER_CALL_TIMEOUT_SECONDS if timeout_sec is None else timeout_sec)),
    )
    req_timeout = (min(2.0, max(0.5, eff_timeout * 0.4)), max(1.0, min(4.0, eff_timeout * 0.8)))

    def _invoke():
        if accept_force:
            for call_args, call_kwargs in (
                ((order_payload,), {"force": force, "timeout": req_timeout}),
                ((order_payload,), {"force": force}),
                ((order_payload,), {"timeout": req_timeout}),
                ((order_payload,), {}),
            ):
                try:
                    return fn(*call_args, **call_kwargs)
                except TypeError as te:
                    if "unexpected keyword" in str(te) or "positional" in str(te):
                        continue
                    raise
        for call_args, call_kwargs in (
            ((order_payload,), {"timeout": req_timeout}),
            ((order_payload,), {}),
        ):
            try:
                return fn(*call_args, **call_kwargs)
            except TypeError as te:
                if "unexpected keyword" in str(te) or "positional" in str(te):
                    continue
                raise
        return fn(order_payload)

    pool = ThreadPoolExecutor(max_workers=1)
    timed_out = False
    try:
        fut = pool.submit(_invoke)
        ok, res_or_err = fut.result(timeout=eff_timeout)
        return False, bool(ok), res_or_err
    except FuturesTimeoutError:
        timed_out = True
        return True, False, (
            f"Hết thời gian chờ đối tác (>{eff_timeout:g}s) — đơn đang ở trạng thái chờ đồng bộ tự động."
        )
    except Exception as exc:
        return False, False, str(exc)
    finally:
        pool.shutdown(wait=not timed_out, cancel_futures=True)


def complete_locket_order_in_db(db, order, now_dt=None, *, notify_customer: bool = True) -> dict:
    """Complete a Locket Gold order (or mark unclaimed gift ready) in DB with strict paywall links and hooks."""
    now_dt = now_dt or now_gmt7()
    oid = str(getattr(order, "order_id", "") or "").strip().upper()
    try:
        if models.is_gift_order(db, order):
            try:
                models.mark_gift_ready_by_order(db, oid)
            except Exception as gift_exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                logger.warning("[complete_locket_order_in_db gift ready warning] #%s: %s", oid, gift_exc)

            order.status = "PAID"
            order.partner_status = "GIFT_READY"
            order.paid_at = getattr(order, "paid_at", None) or now_dt
            if hasattr(order, "updated_at"):
                order.updated_at = now_dt
            db.commit()

            try:
                award_affiliate_commission_if_eligible(db, order)
            except Exception as aff_exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                logger.warning("[complete_locket_order_in_db gift affiliate warning] #%s: %s", oid, aff_exc)

            return {
                "is_gift_ready": True,
                "status": "PAID",
                "partner_status": "GIFT_READY",
                "msg": f"Đã duyệt đơn quà tặng #{oid} — Chờ người nhận mở quà.",
            }

        order.token = getattr(order, "token", None) or secrets.token_hex(16)
        raw_user = str(getattr(order, "username", None) or getattr(order, "target", None) or "").strip()
        clean_u = clean_locket_username(raw_user) or re.sub(r"[^A-Za-z0-9_.-]", "", raw_user.lstrip("@")) or "VIP"
        pkg_type = str(getattr(order, "package_type", None) or getattr(order, "package_id", None) or "").strip().lower()
        keep_gold = pkg_type != "no_dns"

        order.status = "COMPLETED"
        order.partner_status = "SUCCESS"
        order.paid_at = getattr(order, "paid_at", None) or now_dt
        order.completed_at = getattr(order, "completed_at", None) or now_dt
        if hasattr(order, "updated_at"):
            order.updated_at = now_dt

        if keep_gold:
            order.dns_link = f"/download-config?u={clean_u}&order_id={oid}&token={order.token}"
            order.module_link = f"/api/download/sgmodule?order_id={oid}&token={order.token}"
        else:
            order.dns_link = None
            order.module_link = None

        if hasattr(order, "set_extra"):
            order.set_extra("gold_status", "ACTIVE")
            order.set_extra("show_locket_vip_config", bool(keep_gold))
            order.set_extra("is_dispatched", True)
            order.set_extra("provider_pushed", True)
            order.set_extra("fulfilled_at", now_dt.isoformat())
            order.set_extra("error_msg", None)
        db.commit()

        try:
            award_affiliate_commission_if_eligible(db, order)
        except Exception as aff_exc:
            try:
                db.rollback()
            except Exception:
                pass
            logger.warning("[complete_locket_order_in_db affiliate warning] #%s: %s", oid, aff_exc)

        bcode = getattr(order, "batch_code", None) or (
            order.get_extra("batch_code") if hasattr(order, "get_extra") else None
        )
        if bcode:
            try:
                models.cleanup_or_sync_cart_batch(db, bcode)
            except Exception as batch_exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                logger.warning("[complete_locket_order_in_db batch sync warning] #%s (%s): %s", oid, bcode, batch_exc)

        if notify_customer:
            try:
                from services.telegram_customer_service import notify_customer_order_status
                notify_customer_order_status(order, "COMPLETED")
            except Exception as notify_exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                logger.warning("[complete_locket_order_in_db notify warning] #%s: %s", oid, notify_exc)

        return {
            "is_gift_ready": False,
            "status": "COMPLETED",
            "partner_status": "SUCCESS",
            "order_id": oid,
            "token": order.token,
            "dns_link": getattr(order, "dns_link", None),
            "module_link": getattr(order, "module_link", None),
            "msg": f"Đã hoàn thành đơn Locket #{oid}!",
        }
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise


def fulfill_single_order(
    order_id: str,
    *,
    force: bool = False,
    resolve_uid_remote: bool = True,
    uid_cache: dict | None = None,
    autonhanh_fn=None,
    tangtim_fn=None,
    notify_fail: bool = True,
    partner_timeout: float = PARTNER_CALL_TIMEOUT_SECONDS,
    overall_deadline_ts: float | None = None,
) -> dict:
    """
    Synchronously fulfill ONE paid order with strict per-order idempotency locking.
    Guaranteed to persist final status (`COMPLETED` / `PROCESSING` / `PAID` / `FAILED`) into DB
    before returning. Never spawns detached background threads.
    """
    oid = str(order_id or "").strip().upper()
    if not oid:
        return {"ok": False, "order_id": oid, "status": "FAILED", "error": "Thiếu mã đơn hàng."}

    lock = _get_order_lock(oid)
    with lock:
        db = _new_independent_session()
        try:
            order = db.get(models.Order, oid)
            if not order:
                return {"ok": False, "order_id": oid, "status": "NOT_FOUND", "error": "Không tìm thấy đơn hàng."}

            cur_status = str(order.status or "").strip().upper()
            cur_pstat = str(order.partner_status or "").strip().upper()

            # Idempotent affiliate commission hook for real-cash paid orders (bank-confirmed & admin-approved)
            if cur_status in _AFFILIATE_ELIGIBLE_ORDER_STATUSES:
                try:
                    award_affiliate_commission_if_eligible(db, order)
                except Exception as aff_err:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    logger.warning("[fulfill_single_order affiliate hook error] #%s: %s", oid, aff_err)
                    order = db.get(models.Order, oid) or order

            stype = str(order.service_type or "").strip().lower()
            if not stype:
                if oid.startswith("LK"):
                    stype = "locket"
                elif oid.startswith("HL"):
                    stype = "hotlike"
                elif oid.startswith("CS"):
                    stype = "chungsuc"
                elif oid.startswith("TT"):
                    stype = "mxh"
                elif oid.startswith("PR"):
                    stype = "premium"

            # Gift orders wait for recipient claim before fulfillment
            if _is_gift_order_pending(db, order):
                if cur_pstat != "GIFT_READY":
                    order.partner_status = "GIFT_READY"
                    db.commit()
                return {
                    "ok": True,
                    "skipped": True,
                    "order_id": oid,
                    "status": order.status,
                    "partner_status": "GIFT_READY",
                }

            # ---- 1. LOCKET GOLD ----
            if stype == "locket":
                keep_gold = _is_locket_keep_gold(order)
                already_done = (
                    not force
                    and cur_status == "COMPLETED"
                    and cur_pstat == "SUCCESS"
                    and (not keep_gold or (bool(order.dns_link) and bool(order.module_link)))
                )
                if already_done:
                    return {
                        "ok": True,
                        "skipped": True,
                        "order_id": oid,
                        "status": "COMPLETED",
                        "partner_status": "SUCCESS",
                        "uid": order.uid,
                    }

                raw_user = str(order.username or order.target or "").strip()
                clean_u = clean_locket_username(raw_user) or re.sub(r"[^A-Za-z0-9_.-]", "", raw_user.lstrip("@")) or "VIP"

                user_lock = _get_locket_user_lock(clean_u)
                with user_lock:
                    resolved_uid = str(order.uid or "").strip() or None
                    if not resolved_uid:
                        resolved_uid = _resolve_locket_uid_safe(
                            clean_u,
                            uid_cache=uid_cache,
                            allow_remote=resolve_uid_remote,
                        )
                    elif isinstance(uid_cache, dict) and clean_u:
                        uid_cache[clean_u.lower()] = resolved_uid

                    now_dt = now_gmt7()
                    if resolved_uid and not order.uid:
                        order.uid = resolved_uid
                    if not order.username and clean_u != "VIP":
                        order.username = clean_u
                    if not order.target and clean_u != "VIP":
                        order.target = clean_u

                    order.token = order.token or secrets.token_hex(16)
                    order.status = "COMPLETED"
                    order.partner_status = "SUCCESS"
                    order.paid_at = getattr(order, "paid_at", None) or now_dt
                    order.completed_at = order.completed_at or now_dt
                    if keep_gold:
                        order.dns_link = f"/download-config?u={clean_u}&order_id={oid}&token={order.token}"
                        order.module_link = f"/api/download/sgmodule?order_id={oid}&token={order.token}"
                    else:
                        order.dns_link = None
                        order.module_link = None

                    order.set_extra("gold_status", "ACTIVE")
                    order.set_extra("show_locket_vip_config", bool(keep_gold))
                    order.set_extra("is_dispatched", True)
                    order.set_extra("provider_pushed", True)
                    order.set_extra("fulfilled_at", now_dt.isoformat())
                    order.set_extra("error_msg", None)
                    order.set_extra("note", None)
                    db.commit()

                    try:
                        from services.telegram_customer_service import notify_customer_order_status
                        notify_customer_order_status(order, "COMPLETED")
                    except Exception:
                        pass

                    return {
                        "ok": True,
                        "skipped": False,
                        "order_id": oid,
                        "status": "COMPLETED",
                        "partner_status": "SUCCESS",
                        "uid": order.uid,
                    }

            # ---- 2. PREMIUM (Instant Stock Vault Auto-Release -> Manual Admin Fallback) ----
            if stype in ("premium", "vip") or oid.startswith(("PR", "VIP")):
                if not force and (order.get_extra("is_dispatched") or cur_status in ("COMPLETED", "DONE")):
                    return {
                        "ok": True,
                        "skipped": True,
                        "order_id": oid,
                        "status": order.status,
                        "partner_status": order.partner_status,
                    }
                try:
                    from services.revenue_automation import try_instant_fulfill_premium_from_vault
                    vault_res = try_instant_fulfill_premium_from_vault(db, order)
                    if isinstance(vault_res, dict) and vault_res.get("ok"):
                        return vault_res
                except Exception as vault_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    order = db.get(models.Order, oid) or order
                    logger.warning("[try_instant_fulfill_premium_from_vault fallback] #%s: %s", oid, vault_exc)

                now_dt = now_gmt7()
                order.partner_status = "WAITING_DELIVERY"
                order.set_extra("is_dispatched", True)
                order.set_extra("provider_pushed", True)
                order.set_extra("fulfilled_at", now_dt.isoformat())
                db.commit()
                try:
                    from services.telegram_bot import send_telegram_msg
                    v_code = order.get_extra("voucher_code")
                    v_note = (
                        f"• Voucher: <code>{html.escape(str(v_code))}</code> (-{format_currency_vnd(int(order.get_extra('voucher_discount') or 0))})\n"
                        if v_code
                        else ""
                    )
                    send_telegram_msg(
                        f"👑 <b>[ĐƠN PREMIUM CHỜ BÀN GIAO: #{html.escape(oid)}]</b>\n"
                        f"• Gói: <b>{html.escape(str(order.package_name or ''))}</b>\n"
                        f"• Tài khoản: <code>{html.escape(str(order.target or 'N/A'))}</code>\n"
                        f"• Zalo: <code>{html.escape(str(order.zalo or 'N/A'))}</code>\n"
                        f"{v_note}"
                        f"👉 Admin bàn giao tài khoản trong trang Quản Trị."
                    )
                except Exception:
                    pass
                return {
                    "ok": True,
                    "skipped": False,
                    "order_id": oid,
                    "status": order.status,
                    "partner_status": "WAITING_DELIVERY",
                }

            # ---- 3. EXTERNAL PAID APIs (HOTLIKE / CHUNG SỨC / MXH) ----
            is_stale_lock = _is_stale_dispatching(order)
            already_dispatched = (
                not force
                and (
                    bool(order.partner_order_id)
                    or bool(order.get_extra("is_dispatched"))
                    or bool(order.get_extra("provider_pushed"))
                    or bool(order.get_extra("fulfilled_at"))
                    or cur_pstat in ("PROCESSING", "RUNNING", "SUCCESS")
                    or ((cur_status == "DISPATCHING" or cur_pstat == "DISPATCHING") and not is_stale_lock)
                    or cur_status in ("COMPLETED", "DONE", "EXPIRED", "CANCELED", "CANCELLED")
                )
            )
            if already_dispatched:
                return {
                    "ok": True,
                    "skipped": True,
                    "order_id": oid,
                    "status": order.status,
                    "partner_status": order.partner_status,
                }

            # High #8: Atomic SQL claim (DISPATCHING) verifying rowcount == 1 BEFORE hitting external partner API.
            # Allows claiming PAID/FAILED/MANUAL_REVIEW (plus reclaiming stuck DISPATCHING > 180s).
            now_claim_dt = now_gmt7()
            stale_cutoff = now_claim_dt - timedelta(seconds=STUCK_DISPATCHING_SECONDS)
            claimable_statuses = ["PAID", "FAILED", "MANUAL_REVIEW"]
            if force:
                claimable_statuses.append("PROCESSING")
            elif cur_status == "PROCESSING" and not order.partner_order_id and cur_pstat not in ("PROCESSING", "RUNNING", "SUCCESS", "DISPATCHING"):
                claimable_statuses.append("PROCESSING")

            claim_cond = and_(
                models.Order.order_id == oid,
                or_(
                    models.Order.status.in_(claimable_statuses),
                    and_(
                        models.Order.status == "DISPATCHING",
                        or_(
                            models.Order.updated_at.is_(None),
                            models.Order.updated_at <= stale_cutoff,
                        ),
                    ),
                ),
            )
            if not force:
                claim_cond = and_(
                    claim_cond,
                    or_(models.Order.partner_order_id.is_(None), models.Order.partner_order_id == ""),
                )

            claimed_rowcount = db.query(models.Order).filter(claim_cond).update(
                {
                    "status": "DISPATCHING",
                    "partner_status": "DISPATCHING",
                    "updated_at": now_claim_dt,
                },
                synchronize_session=False,
            )
            db.commit()
            if claimed_rowcount != 1:
                db.expire_all()
                latest_ord = db.get(models.Order, oid)
                return {
                    "ok": True,
                    "skipped": True,
                    "order_id": oid,
                    "status": latest_ord.status if latest_ord else cur_status,
                    "partner_status": latest_ord.partner_status if latest_ord else cur_pstat,
                }

            db.expire_all()
            order = db.get(models.Order, oid)
            if not order:
                return {"ok": False, "order_id": oid, "status": "NOT_FOUND", "error": "Không tìm thấy đơn hàng."}

            order.set_extra("dispatch_started_at", now_claim_dt.isoformat())
            order.set_extra("error_msg", None)
            if force:
                order.set_extra("fail_alert_sent", False)
            db.commit()

            if overall_deadline_ts is not None:
                rem_total = float(overall_deadline_ts) - time.monotonic()
                if rem_total < 1.25:
                    # Preserve PAID pending-dispatch status cleanly before Vercel 15s cap
                    order.status = "PAID" if (cur_status in ("PAID", "DISPATCHING") or getattr(order, "paid_at", None)) else cur_status
                    if str(order.partner_status or "").upper() in ("", "DISPATCHING", "APPROVED"):
                        order.partner_status = "WAITING"
                    order.set_extra("note", "Hệ thống đang xếp hàng đẩy đơn sang đối tác, vui lòng đợi giây lát.")
                    db.commit()
                    return {
                        "ok": False,
                        "deferred": True,
                        "skipped": False,
                        "order_id": oid,
                        "status": order.status,
                        "partner_status": order.partner_status,
                        "error": "Sắp chạm giới hạn 15s, giữ đơn ở trạng thái PAID chờ đẩy.",
                    }
                eff_call_timeout = min(float(partner_timeout or PARTNER_CALL_TIMEOUT_SECONDS), max(0.5, rem_total - 0.5))
            else:
                eff_call_timeout = float(partner_timeout or PARTNER_CALL_TIMEOUT_SECONDS)

            order_payload = order.to_dict()
            ok = False
            res_or_err = None
            partner_timed_out = False
            try:
                if stype in ("chungsuc", "hotlike"):
                    fn = autonhanh_fn
                    if fn is None:
                        from services.partners import autonhanh_process_order as fn
                    partner_timed_out, ok, res_or_err = _call_partner_bounded(
                        fn,
                        order_payload,
                        force=force,
                        accept_force=True,
                        timeout_sec=eff_call_timeout,
                    )
                elif stype == "mxh":
                    fn = tangtim_fn
                    if fn is None:
                        from services.partners import tangtim_process_order as fn
                    partner_timed_out, ok, res_or_err = _call_partner_bounded(
                        fn,
                        order_payload,
                        accept_force=False,
                        timeout_sec=eff_call_timeout,
                    )
                else:
                    ok, res_or_err = False, f"Loại dịch vụ không được hỗ trợ tự động: {stype}"
            except Exception as exc:
                ok = False
                res_or_err = str(exc)

            # Reload fresh state (partner function may have updated order in its own DB session)
            db.expire_all()
            fresh = db.get(models.Order, oid)
            if not fresh:
                return {"ok": bool(ok), "order_id": oid, "status": "UNKNOWN", "error": None if ok else str(res_or_err)}

            if not ok and partner_timed_out:
                already_done_in_thread = (
                    str(fresh.status or "").strip().upper() in ("PROCESSING", "COMPLETED", "DONE")
                    or bool(fresh.partner_order_id)
                    or bool(fresh.get_extra("is_dispatched"))
                    or bool(fresh.get_extra("provider_pushed"))
                )
                if already_done_in_thread:
                    ok = True
                else:
                    # Preserve PAID state on timeout while marking needs_sync_verify=True
                    # so Admin retry or next status check inspects /batches before creating duplicates.
                    safe_wait_note = _scrub_partner_error_for_user(str(res_or_err or ""))
                    if cur_status in ("PAID", "DISPATCHING") or getattr(fresh, "paid_at", None):
                        fresh.status = "PAID"
                    elif str(fresh.status or "").strip().upper() not in ("PAID", "PROCESSING", "DISPATCHING"):
                        fresh.status = "DISPATCHING"
                    fresh.partner_status = "DISPATCHING"
                    fresh.set_extra("needs_sync_verify", True)
                    fresh.set_extra("note", safe_wait_note)
                    fresh.set_extra("partner_push_error", str(res_or_err or "")[:500])
                    fresh.set_extra("error_msg", None)
                    if notify_fail:
                        _send_fulfillment_failure_alert(fresh, str(res_or_err or "Hết thời gian chờ đối tác."))
                    db.commit()
                    return {
                        "ok": False,
                        "skipped": False,
                        "timed_out": True,
                        "order_id": oid,
                        "status": fresh.status,
                        "partner_status": fresh.partner_status,
                        "error": str(res_or_err),
                    }

            if ok:
                now_dt = now_gmt7()
                ext_id = _extract_partner_order_id(res_or_err)
                if ext_id and not fresh.partner_order_id:
                    fresh.partner_order_id = ext_id
                if str(fresh.status or "").upper() == "DISPATCHING":
                    fresh.status = "PROCESSING"
                if str(fresh.partner_status or "").upper() in ("", "WAITING", "DISPATCHING"):
                    fresh.partner_status = "PROCESSING"
                fresh.updated_at = now_dt
                fresh.set_extra("is_dispatched", True)
                fresh.set_extra("provider_pushed", True)
                fresh.set_extra("fulfilled_at", now_dt.isoformat())
                fresh.set_extra("needs_sync_verify", False)
                fresh.set_extra("fail_alert_sent", False)
                fresh.set_extra("error_msg", None)
                fresh.set_extra("note", None)
                db.commit()
                if (
                    cur_status not in _AFFILIATE_ELIGIBLE_ORDER_STATUSES
                    and str(fresh.status or "").strip().upper() in _AFFILIATE_ELIGIBLE_ORDER_STATUSES
                ):
                    try:
                        award_affiliate_commission_if_eligible(db, fresh)
                    except Exception as aff_err:
                        try:
                            db.rollback()
                        except Exception:
                            pass
                        logger.warning("[fulfill_single_order post-retry affiliate hook error] #%s: %s", oid, aff_err)
                return {
                    "ok": True,
                    "skipped": False,
                    "order_id": oid,
                    "status": fresh.status,
                    "partner_status": fresh.partner_status,
                    "partner_order_id": fresh.partner_order_id,
                }

            # Failure path: distinguish customer target mistake vs upstream/partner API error.
            # If the customer ALREADY paid and upstream/partner API errored or timed out,
            # NEVER erase the paid state back to FAILED — keep status="PAID" with partner_status="FAILED",
            # record error details for Admin retry, and notify Telegram Admin immediately.
            err_text = str(res_or_err or "Đối tác từ chối đơn hoặc lỗi kết nối.").strip()[:500]
            _, _, is_timeout_err = _detect_partner_and_error_kind(fresh, err_text)
            safe_user_note = _scrub_partner_error_for_user(err_text)
            err_low = err_text.lower()
            is_upstream_err = any(
                tok in err_low
                for tok in (
                    "balance",
                    "số dư",
                    "xu",
                    "api key",
                    "timeout",
                    "timed out",
                    "http 4",
                    "http 5",
                    "cloudflare",
                    "waf",
                    "forbidden",
                    "từ chối truy cập",
                    "máy chủ",
                    "phản hồi rỗng",
                    "trả về html",
                    "bảo trì",
                    "không phải json",
                    "cần kiểm tra",
                    "kết nối",
                    "autonhanh",
                    "tangtim",
                    "maintenance",
                )
            )
            is_customer_target_err = (
                bool(fresh.get_extra("needs_customer_update"))
                or (
                    not is_upstream_err
                    and any(
                        tok in err_low
                        for tok in (
                            "riêng tư",
                            "private",
                            "invalid link",
                            "incorrect link",
                            "sai link",
                            "link bài viết",
                            "mã mời",
                            "invite_code",
                            "invalid_service_code",
                            "uid không hợp lệ",
                            "bài viết đã xóa",
                        )
                    )
                )
            )
            has_paid_record = bool(getattr(fresh, "paid_at", None)) or str(fresh.status or "").strip().upper() in ("PAID", "DISPATCHING")
            preserve_paid_state = has_paid_record and not is_customer_target_err

            fresh.status = "PAID" if preserve_paid_state else "FAILED"
            fresh.partner_status = "FAILED"
            fresh.updated_at = now_gmt7()
            fresh.cancel_reason = err_text
            fresh.set_extra("error_msg", err_text)
            fresh.set_extra("partner_push_error", err_text)
            fresh.set_extra("note", safe_user_note)
            fresh.set_extra("is_dispatched", False)
            fresh.set_extra("provider_pushed", False)
            if is_timeout_err or is_upstream_err:
                fresh.set_extra("needs_sync_verify", True)
            if notify_fail:
                _send_fulfillment_failure_alert(fresh, err_text)
            db.commit()
            return {
                "ok": False,
                "skipped": False,
                "order_id": oid,
                "status": fresh.status,
                "partner_status": "FAILED",
                "error": err_text,
            }
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
            raise
        finally:
            db.close()


def compute_batch_aggregate_status(batch_orders) -> str:
    if not batch_orders:
        return "PENDING"
    statuses = [str(getattr(o, "status", "") or "PENDING").strip().upper() for o in batch_orders]
    if all(st in ("COMPLETED", "DONE") for st in statuses):
        return "COMPLETED"
    if all(st == "EXPIRED" for st in statuses):
        return "EXPIRED"
    if all(st in ("FAILED", "MANUAL_REVIEW") for st in statuses):
        return "FAILED"
    if any(st in ("PROCESSING", "DISPATCHING") for st in statuses):
        return "PROCESSING"
    if any(st == "PAID" for st in statuses):
        return "PAID"
    if any(st in ("FAILED", "MANUAL_REVIEW") for st in statuses):
        return "FAILED"
    if any(st in ("COMPLETED", "DONE") for st in statuses):
        return "COMPLETED"
    return "PENDING"


def sync_cart_batch_status(db, batch_code: str) -> str:
    """Recompute and persist aggregate CartBatch.status + items_json from child Orders."""
    bcode = str(batch_code or "").strip().upper()
    if not bcode:
        return "PENDING"
    own_db = db is None
    sess = _new_independent_session() if own_db else db
    try:
        from sqlalchemy import or_
        if hasattr(models.Order, "batch_code"):
            children = (
                sess.query(models.Order)
                .filter(or_(models.Order.batch_code == bcode, models.Order.order_id.like(f"{bcode}-%")))
                .order_by(models.Order.order_id.asc())
                .all()
            )
        else:
            children = (
                sess.query(models.Order)
                .filter(models.Order.order_id.like(f"{bcode}-%"))
                .order_by(models.Order.order_id.asc())
                .all()
            )
        if not children:
            return "PENDING"

        agg = compute_batch_aggregate_status(children)
        if hasattr(models, "CartBatch"):
            cb = sess.get(models.CartBatch, bcode)
            if cb is not None:
                cb.status = agg
                if agg in ("PAID", "PROCESSING", "COMPLETED") and not cb.paid_at:
                    cb.paid_at = next((c.paid_at for c in children if c.paid_at), None) or now_gmt7()
                summary = []
                for c in children:
                    item_amt = int(c.get_extra("item_amount") or 0) or (
                        int(c.amount or 0) + int(c.get_extra("voucher_discount") or 0)
                    )
                    summary.append({
                        "order_id": c.order_id,
                        "service_type": c.service_type,
                        "package_name": c.package_name,
                        "amount": int(c.amount or 0),
                        "item_amount": item_amt,
                        "item_amount_formatted": format_currency_vnd(item_amt),
                        "status": c.status,
                        "partner_status": c.partner_status,
                        "target": c.uid or c.username or c.code or c.link or c.target or "",
                        "error_msg": c.get_extra("error_msg") or c.cancel_reason,
                    })
                cb.items_json = json.dumps(summary, ensure_ascii=False)
                sess.commit()
        return agg
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def fulfill_cart_batch(
    batch_code: str,
    *,
    force: bool = False,
    resolve_uid_remote: bool = True,
    autonhanh_fn=None,
    tangtim_fn=None,
    notify_fail: bool = True,
    max_workers: int = 3,
    per_item_timeout: float = PARTNER_CALL_TIMEOUT_SECONDS,
    overall_timeout: float = CART_BATCH_OVERALL_TIMEOUT_SECONDS,
) -> dict:
    """
    Execute all child orders in a CARTxxxxxx batch synchronously before HTTP return.
    - Locket items sharing the same username/UID run sequentially in one lane with shared UID cache.
    - Independent lanes execute concurrently via ThreadPoolExecutor(max_workers=3) with bounded
      overall deadline (default 11.0s) and per-item partner timeout (<= 7.5s) so Vercel 15s
      serverless limit is respected.
    - Each worker creates and closes its own independent SQLAlchemy Session inside try...finally.
    - Uncompleted child orders remain in a safe recoverable state (`PAID` / `PROCESSING` / `DISPATCHING`)
      so `rescue_stuck_order_if_needed` / `rescue_stuck_batch_if_needed` can recover without double-fulfill.
    - Always updates CartBatch aggregate status in DB before returning.
    """
    bcode = str(batch_code or "").strip().upper()
    if not bcode:
        return {"ok": False, "batch_code": bcode, "status": "PENDING", "results": [], "failed_ids": []}

    # Dynamic Bundle Builder integration: delegate Combo batches to strictly idempotent dispatcher
    if hasattr(models, "BundleOrderMap"):
        db_bchk = _new_independent_session()
        try:
            has_bundle_maps = (
                db_bchk.query(models.BundleOrderMap.id)
                .filter(models.BundleOrderMap.parent_order_code == bcode)
                .first()
                is not None
            )
        except Exception:
            try:
                db_bchk.rollback()
            except Exception:
                pass
            has_bundle_maps = False
        finally:
            db_bchk.close()

        if has_bundle_maps:
            from services.bundle_service import dispatch_bundle_children
            b_res = dispatch_bundle_children(bcode, db=None, force=force)
            try:
                import app as _app_mod
                if hasattr(_app_mod, "invalidate_runtime_caches"):
                    _app_mod.invalidate_runtime_caches()
            except Exception:
                pass
            child_results = list(b_res.get("results") or [])
            failed_ids = [
                str(r.get("child_order_code") or r.get("order_id") or "")
                for r in child_results
                if not r.get("ok")
            ]
            return {
                "ok": bool(b_res.get("ok")),
                "batch_code": bcode,
                "is_bundle": True,
                "status": b_res.get("status") or "PROCESSING",
                "results": child_results,
                "failed_ids": failed_ids,
                "dispatched_count": int(b_res.get("dispatched_count") or 0),
                "skipped_count": int(b_res.get("skipped_count") or 0),
            }

    db = _new_independent_session()
    try:
        if hasattr(models.Order, "batch_code"):
            children = (
                db.query(models.Order)
                .filter(or_(models.Order.batch_code == bcode, models.Order.order_id.like(f"{bcode}-%")))
                .order_by(models.Order.order_id.asc())
                .all()
            )
        else:
            children = (
                db.query(models.Order)
                .filter(models.Order.order_id.like(f"{bcode}-%"))
                .order_by(models.Order.order_id.asc())
                .all()
            )
        child_specs = [
            (
                c.order_id,
                str(c.service_type or "").strip().lower(),
                clean_locket_username(c.username or c.target or "").lower()
                if str(c.service_type or "").strip().lower() == "locket"
                else "",
            )
            for c in children
        ]
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()

    if not child_specs:
        return {"ok": False, "batch_code": bcode, "status": "NOT_FOUND", "results": [], "failed_ids": []}

    # Group same-username Locket items into one sequential lane so they never collide on Locket API
    lanes: list[list[str]] = []
    locket_lanes: dict[str, list[str]] = {}
    for oid, stype, locket_u in child_specs:
        if stype == "locket" and locket_u:
            if locket_u not in locket_lanes:
                lane: list[str] = []
                locket_lanes[locket_u] = lane
                lanes.append(lane)
            locket_lanes[locket_u].append(oid)
        else:
            lanes.append([oid])

    shared_uid_cache: dict[str, str] = {}
    uid_cache_lock = threading.Lock()

    overall_budget = max(
        0.25,
        float(CART_BATCH_OVERALL_TIMEOUT_SECONDS if overall_timeout is None else overall_timeout),
    )
    per_item_budget = min(
        PARTNER_CALL_TIMEOUT_SECONDS,
        max(0.25, float(PARTNER_CALL_TIMEOUT_SECONDS if per_item_timeout is None else per_item_timeout)),
    )
    deadline = time.monotonic() + overall_budget

    def _run_lane(oid_list: list[str]) -> list[dict]:
        # Each worker lane owns an isolated copy/proxy of UID cache and each fulfill_single_order
        # creates & closes its own independent SQLAlchemy Session inside try...finally.
        lane_out = []
        for child_oid in oid_list:
            rem_budget = deadline - time.monotonic()
            if rem_budget <= 0:
                raise FuturesTimeoutError("Cart batch overall deadline reached before starting item")
            item_partner_timeout = min(per_item_budget, max(0.25, rem_budget))
            with uid_cache_lock:
                local_cache = dict(shared_uid_cache)
            try:
                res_item = fulfill_single_order(
                    child_oid,
                    force=force,
                    resolve_uid_remote=resolve_uid_remote,
                    uid_cache=local_cache,
                    autonhanh_fn=autonhanh_fn,
                    tangtim_fn=tangtim_fn,
                    notify_fail=notify_fail,
                    partner_timeout=item_partner_timeout,
                )
            except TypeError:
                res_item = fulfill_single_order(
                    child_oid,
                    force=force,
                    resolve_uid_remote=resolve_uid_remote,
                    uid_cache=local_cache,
                    autonhanh_fn=autonhanh_fn,
                    tangtim_fn=tangtim_fn,
                    notify_fail=notify_fail,
                )
            if local_cache:
                with uid_cache_lock:
                    shared_uid_cache.update(local_cache)
            lane_out.append(res_item)
        return lane_out

    results: list[dict] = []
    workers = max(1, min(int(max_workers or 3), len(lanes)))
    pool = ThreadPoolExecutor(max_workers=workers)
    timed_out_any = False
    try:
        future_map = [(lane, pool.submit(_run_lane, lane)) for lane in lanes]
        for lane, fut in future_map:
            lane_budget = per_item_budget * max(1, len(lane))
            rem_overall = deadline - time.monotonic()
            remaining = 0.0 if rem_overall <= 0 else min(lane_budget, rem_overall)
            try:
                results.extend(fut.result(timeout=remaining))
            except FuturesTimeoutError:
                fut.cancel()
                timed_out_any = True
                timeout_msg = "Hệ thống đang điều phối xử lý ưu tiên, vui lòng kiểm tra lại sau ít phút."
                db_to = _new_independent_session()
                try:
                    now_to = now_gmt7()
                    for child_oid in lane:
                        ch = db_to.get(models.Order, child_oid)
                        if not ch:
                            results.append({
                                "ok": False,
                                "timed_out": True,
                                "order_id": child_oid,
                                "status": "NOT_FOUND",
                                "error": "Không tìm thấy đơn hàng.",
                            })
                            continue
                        st = str(ch.status or "").strip().upper()
                        pst = str(ch.partner_status or "").strip().upper()
                        already_dispatched = (
                            st in ("COMPLETED", "DONE")
                            or bool(ch.partner_order_id)
                            or bool(ch.get_extra("is_dispatched"))
                            or bool(ch.get_extra("provider_pushed"))
                            or bool(ch.get_extra("fulfilled_at"))
                            or pst in ("PROCESSING", "RUNNING", "SUCCESS", "WAITING_DELIVERY")
                        )
                        if already_dispatched:
                            results.append({
                                "ok": True,
                                "order_id": child_oid,
                                "status": st or "PROCESSING",
                                "partner_status": pst or "PROCESSING",
                            })
                            continue
                        if st in ("FAILED", "CANCELLED", "CANCELED", "EXPIRED"):
                            results.append({
                                "ok": False,
                                "order_id": child_oid,
                                "status": st,
                                "error": ch.get_extra("error_msg") or ch.cancel_reason or timeout_msg,
                            })
                            continue

                        # Keep uncompleted child order in safe recoverable PAID state (never lose paid state)
                        is_dispatched_now = st == "DISPATCHING"
                        if st not in ("PAID", "PROCESSING"):
                            ch.status = "PAID"
                            st = "PAID"
                        if is_dispatched_now:
                            ch.partner_status = "DISPATCHING"
                            ch.set_extra("needs_sync_verify", True)
                            if notify_fail:
                                _send_fulfillment_failure_alert(ch, timeout_msg)
                        else:
                            if pst in ("", "FAILED", "ERROR", "MANUAL_REVIEW", "DISPATCHING"):
                                ch.partner_status = "WAITING"
                            ch.updated_at = now_to
                        ch.set_extra("note", timeout_msg)
                        results.append({
                            "ok": False,
                            "timed_out": True,
                            "order_id": child_oid,
                            "status": ch.status,
                            "partner_status": ch.partner_status,
                            "error": timeout_msg,
                        })
                    db_to.commit()
                except Exception:
                    try:
                        db_to.rollback()
                    except Exception:
                        pass
                    raise
                finally:
                    db_to.close()
            except Exception as exc:
                for child_oid in lane:
                    results.append({
                        "ok": False,
                        "order_id": child_oid,
                        "status": "FAILED",
                        "error": str(exc),
                    })
    finally:
        pool.shutdown(wait=not timed_out_any, cancel_futures=True)

    agg_status = sync_cart_batch_status(None, bcode)
    try:
        import app as _app_mod
        if hasattr(_app_mod, "invalidate_runtime_caches"):
            _app_mod.invalidate_runtime_caches()
    except Exception:
        pass

    failed_ids = [r["order_id"] for r in results if not r.get("ok")]
    return {
        "ok": len(failed_ids) == 0,
        "batch_code": bcode,
        "status": agg_status,
        "results": results,
        "failed_ids": failed_ids,
    }


def rescue_stuck_batch_if_needed(db, batch_code: str, *, resolve_uid_remote: bool = True) -> bool:
    """
    Idempotent Auto-Rescue for CARTxxxxxx batches stuck in PAID/PROCESSING (e.g. #CARTCDA8E1).
    Returns True if any rescue or status sync action was executed.
    """
    bcode = str(batch_code or "").strip().upper()
    if not bcode:
        return False

    own_db = db is None
    sess = _new_independent_session() if own_db else db
    try:
        from sqlalchemy import or_
        if hasattr(models.Order, "batch_code"):
            children = (
                sess.query(models.Order)
                .filter(or_(models.Order.batch_code == bcode, models.Order.order_id.like(f"{bcode}-%")))
                .order_by(models.Order.order_id.asc())
                .all()
            )
        else:
            children = (
                sess.query(models.Order)
                .filter(models.Order.order_id.like(f"{bcode}-%"))
                .order_by(models.Order.order_id.asc())
                .all()
            )
        if not children:
            return False

        needs_fulfill = any(order_needs_rescue(ch, db=sess) for ch in children)
        if needs_fulfill:
            fulfill_cart_batch(bcode, force=False, resolve_uid_remote=resolve_uid_remote)
            sess.expire_all()
            return True

        # Even if children are already completed, keep CartBatch.status in sync
        if hasattr(models, "CartBatch"):
            cb = sess.get(models.CartBatch, bcode)
            expected_agg = compute_batch_aggregate_status(children)
            if cb is not None and str(cb.status or "").upper() != expected_agg:
                sync_cart_batch_status(sess, bcode)
                return True
        return False
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_db:
            sess.close()


def rescue_stuck_order_if_needed(db, order_obj, *, resolve_uid_remote: bool = True) -> bool:
    """Idempotent Auto-Rescue for a single paid order stuck in PAID/PROCESSING without fulfillment."""
    if not order_obj or not order_needs_rescue(order_obj, db=db):
        return False
    fulfill_single_order(order_obj.order_id, force=False, resolve_uid_remote=resolve_uid_remote)
    if db is not None:
        db.expire_all()
    bcode = getattr(order_obj, "batch_code", None) or order_obj.get_extra("batch_code")
    if bcode:
        sync_cart_batch_status(db, bcode)
    return True
