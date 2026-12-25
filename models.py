import os
import math
import re
import time
import json
import hmac
import hashlib
import secrets
import threading
import logging
import calendar
import ipaddress
import unicodedata
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import (
    create_engine, event, Column, String, Integer, BigInteger, Float, Boolean, Text, DateTime, ForeignKey, Index, UniqueConstraint, CheckConstraint, desc, text, func, or_, inspect as sa_inspect
)
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, InterfaceError, OperationalError, ProgrammingError
from sqlalchemy.orm import Session, declarative_base, sessionmaker, scoped_session, validates
from sqlalchemy.pool import NullPool, QueuePool
from utils import format_currency_vnd, format_datetime_vn, to_unix_ms, now_utc_ms

_db_logger = logging.getLogger("models")
_DB_INITIALIZED = False
_DB_INITIALIZED_ENGINE_ID = None
_DB_INIT_LOCK = threading.Lock()
_PG_INIT_ADVISORY_LOCK_KEY = 882062026
CURRENT_SCHEMA_VERSION = "2026_12_25_auth_login_challenges_v4"

# Canonical AppConfig (`app_config`) keys for website popup & persistent Flask SECRET_KEY
POPUP_KEY_ENABLED = "popup_enabled"
POPUP_KEY_TITLE = "popup_title"
POPUP_KEY_CONTENT = "popup_content"
POPUP_KEY_UPDATED_AT = "popup_updated_at"
POPUP_CONFIG_KEYS = (
    POPUP_KEY_ENABLED,
    POPUP_KEY_TITLE,
    POPUP_KEY_CONTENT,
    POPUP_KEY_UPDATED_AT,
)
PERSISTENT_SECRET_KEY_NAME = "persistent_flask_secret_key"

DEFAULT_POPUP_ENABLED = True
DEFAULT_POPUP_TITLE = "🎉 THÔNG BÁO TỪ HỆ THỐNG"
DEFAULT_POPUP_CONTENT = (
    "Chào mừng bạn đến với DTHub! Hệ thống dịch vụ tự động 24/7 — chúc bạn một ngày tốt lành."
)
DEFAULT_POPUP_UPDATED_AT = "2026-12-06T00:00:00.000000+07:00"

GLOBAL_BANK_SCAN_COOLDOWN_SECONDS = 12.0
_GLOBAL_BANK_SCAN_KEY = "global_last_bank_scan_ts"
_global_bank_scan_lock = threading.Lock()
_last_global_bank_scan_mono = 0.0

# GMT+7 Timezone (Asia/Ho_Chi_Minh)
VN_TZ = timezone(timedelta(hours=7))

def now_gmt7():
    return datetime.now(VN_TZ)

Base = declarative_base()

BIGINT_VND = BigInteger().with_variant(Integer, "sqlite")

class AppConfig(Base):
    __tablename__ = "app_config"

    key = Column(String(64), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)


Setting = AppConfig


class DthSchemaMeta(Base):
    """Lightweight schema version stamp so serverless cold starts skip redundant ALTER TABLE DDL."""
    __tablename__ = "dth_schema_meta"

    meta_key = Column(String(64), primary_key=True)
    meta_value = Column(String(128), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)

def _safe_build_tg_deeplink(order_code) -> str:
    code = str(order_code or "").strip()
    if not code:
        return "https://t.me/huonglyai_bot?start=web"
    try:
        from services.telegram_customer_service import build_telegram_order_deeplink
        return build_telegram_order_deeplink(code)
    except Exception:
        return "https://t.me/huonglyai_bot?start=web"


def _safe_build_tg_start_param(order_code) -> str:
    code = str(order_code or "").strip()
    if not code:
        return ""
    try:
        from services.telegram_bot import build_telegram_start_param
        return build_telegram_start_param(code)
    except Exception:
        return f"order_{code}"


class Order(Base):
    __tablename__ = "orders"

    order_id = Column(String(32), primary_key=True, index=True)
    service_type = Column(String(32), index=True, nullable=False) # chungsuc, locket, mxh, premium
    package_id = Column(String(64), nullable=True)
    package_type = Column(String(64), nullable=True)
    package_name = Column(String(255), nullable=True)
    amount = Column(Integer, default=0, nullable=False)
    amount_formatted = Column(String(64), nullable=True)
    status = Column(String(32), default="PENDING", index=True, nullable=False) # PENDING, PAID, PROCESSING, COMPLETED, PARTIAL_PAID, EXPIRED, CANCELLED, FAILED
    partner_status = Column(String(32), default="WAITING", nullable=False) # WAITING, PROCESSING, SUCCESS, FAILED
    
    # Idempotency flags
    is_notified = Column(Boolean, default=False, nullable=False) # Telegram payment notification sent flag
    telegram_gold_notified = Column(Boolean, default=False, nullable=False) # Locket gold activation telegram flag
    
    bank_trans_id = Column(String(128), nullable=True)
    zalo = Column(String(64), index=True, nullable=True)
    username = Column(String(128), index=True, nullable=True)
    uid = Column(String(128), nullable=True)
    avatar_url = Column(Text, nullable=True)
    code = Column(String(255), nullable=True)
    raw_code = Column(Text, nullable=True)
    link = Column(Text, nullable=True)
    target = Column(Text, nullable=True)
    token = Column(String(64), unique=True, index=True, nullable=False)
    
    qr_url = Column(Text, nullable=True)
    dns_link = Column(Text, nullable=True)
    module_link = Column(Text, nullable=True)
    
    quantity = Column(Integer, default=0)
    delivered = Column(Integer, default=0)
    remains = Column(Integer, default=0)
    start_count = Column(BIGINT_VND, default=None, nullable=True)
    partner_order_id = Column(String(64), nullable=True)
    idempotency_key = Column(String(64), nullable=True)
    cancel_reason = Column(Text, nullable=True)
    cost_amount = Column(Integer, default=0, nullable=True)
    discount_pct = Column(Integer, default=0, nullable=True)
    vip_tier = Column(String(32), nullable=True)
    telegram_chat_id = Column(String(64), nullable=True)
    batch_code = Column(String(64), nullable=True, index=True)
    ip_address = Column(String(64), nullable=True)
    user_id = Column(String(64), nullable=True, index=True)
    
    rating = Column(Integer, nullable=True)
    review_comment = Column(Text, nullable=True)
    extra_data = Column(Text, nullable=True) # JSON serialized data
    
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)
    updated_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    paid_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    def _safe_attr(self, attr, default=None):
        """Read scalar column safely without ever raising DetachedInstanceError on expired/detached instances."""
        try:
            state = sa_inspect(self, raiseerr=False)
            if state is not None and state.detached:
                if attr in state.dict:
                    return state.dict[attr]
                pk_val = state.dict.get("order_id") or (state.identity[0] if state.identity else None)
                if pk_val:
                    sess = SessionLocal.session_factory()
                    try:
                        fresh = sess.get(Order, pk_val)
                        if fresh is not None:
                            return getattr(fresh, attr, default)
                    except Exception:
                        try:
                            sess.rollback()
                        except Exception:
                            pass
                    finally:
                        sess.close()
                return default
            return getattr(self, attr, default)
        except Exception:
            try:
                return self.__dict__.get(attr, default)
            except Exception:
                return default

    def get_extra(self, key, default=None):
        raw_extra = self._safe_attr("extra_data", None)
        if not raw_extra:
            return default
        try:
            data = json.loads(raw_extra)
            return data.get(key, default)
        except Exception:
            return default

    def set_extra(self, key, value):
        data = {}
        raw_extra = self._safe_attr("extra_data", None)
        if raw_extra:
            try:
                data = json.loads(raw_extra)
            except Exception:
                data = {}
        data[key] = value
        self.extra_data = json.dumps(data)

    def to_dict(self):
        oid = self._safe_attr("order_id")
        stype = self._safe_attr("service_type")
        pkg_id = self._safe_attr("package_id")
        pkg_type = self._safe_attr("package_type")
        pkg_name = self._safe_attr("package_name")
        amt = int(self._safe_attr("amount", 0) or 0)
        amt_fmt = self._safe_attr("amount_formatted")
        st = self._safe_attr("status") or "PENDING"
        p_st = self._safe_attr("partner_status") or "WAITING"
        sc = self._safe_attr("start_count", None)
        if sc is None:
            sc = self.get_extra("start_count")
        qty = max(0, int(self._safe_attr("quantity", 0) or 0))
        deliv_raw = max(0, int(self._safe_attr("delivered", 0) or 0))
        rem_raw = self._safe_attr("remains", None)
        st_up = str(st or "PENDING").strip().upper()
        if st_up in ("PENDING", "UNPAID", "WAITING_PAYMENT", "PARTIAL_PAID"):
            deliv_raw, rem_raw = 0, qty
        if st_up in ("COMPLETED", "DONE", "SUCCESS"):
            deliv = max(deliv_raw, qty) if qty > 0 else deliv_raw
            rem = 0
            prog = 100
        elif qty > 0:
            if rem_raw is not None:
                rem = max(0, min(qty, int(rem_raw or 0)))
                deliv = max(deliv_raw, qty - rem)
            else:
                deliv = min(qty, deliv_raw)
                rem = max(0, qty - deliv)
            prog = 0 if st_up in ("CANCELLED", "CANCELED", "REFUNDED", "EXPIRED", "FAILED") else max(0, min(99, int(round(deliv * 100 / qty))))
        else:
            deliv = deliv_raw
            rem = max(0, int(rem_raw or 0)) if rem_raw is not None else 0
            prog = 0
        curr = (sc + deliv) if sc is not None else None

        created_at_val = self._safe_attr("created_at", None)
        expires_at_val = self._safe_attr("expires_at", None)
        exp_dt = expires_at_val or (created_at_val + timedelta(minutes=15) if created_at_val else None)
        exp_ms = to_unix_ms(exp_dt, assume_vn_if_naive=True) if exp_dt else None
        srv_ms = now_utc_ms()

        v_disc = int(self.get_extra("voucher_discount") or 0)
        item_amt = int(self.get_extra("item_amount") or 0) or (amt + v_disc)
        partner_oid = self._safe_attr("partner_order_id", None) or self.get_extra("partner_order_id")
        cancel_rsn = self._safe_attr("cancel_reason", None)

        return {
            "order_id": oid,
            "order_code": oid,
            "content": oid,
            "service_type": stype,
            "package_id": pkg_id,
            "package_type": pkg_type,
            "package_name": pkg_name,
            "amount": amt,
            "amount_formatted": amt_fmt or f"{amt:,}đ",
            "cost_amount": int(self._safe_attr("cost_amount", 0) or 0),
            "discount_pct": int(self._safe_attr("discount_pct", 0) or 0),
            "vip_tier": self._safe_attr("vip_tier", None),
            "batch_code": self._safe_attr("batch_code", None),
            "status": st,
            "partner_status": p_st,
            "is_notified": bool(self._safe_attr("is_notified", False)),
            "bank_trans_id": self._safe_attr("bank_trans_id", None),
            "zalo": self._safe_attr("zalo", None),
            "username": self._safe_attr("username", None),
            "uid": self._safe_attr("uid", None),
            "avatar_url": self._safe_attr("avatar_url", None),
            "code": self._safe_attr("code", None),
            "link": self._safe_attr("link", None),
            "target": self._safe_attr("target", None),
            "token": self._safe_attr("token", None),
            "qr_url": self._safe_attr("qr_url", None),
            "dns_link": self._safe_attr("dns_link", None),
            "module_link": self._safe_attr("module_link", None),
            "quantity": qty,
            "delivered": deliv,
            "remains": rem,
            "start_count": sc,
            "current_count": curr,
            "buff_count": deliv,
            "progress": prog,
            "partner_order_id": partner_oid,
            "rating": self._safe_attr("rating", None),
            "review_comment": self._safe_attr("review_comment", None),
            "created_at": format_datetime_vn(created_at_val),
            "updated_at": format_datetime_vn(self._safe_attr("updated_at", None)),
            "cancel_reason": cancel_rsn,
            "expires_at": format_datetime_vn(exp_dt),
            "expires_at_ms": exp_ms,
            "server_time": srv_ms,
            "server_time_ms": srv_ms,
            "paid_at": format_datetime_vn(self._safe_attr("paid_at", None)),
            "completed_at": format_datetime_vn(self._safe_attr("completed_at", None)),
            "item_amount": item_amt,
            "item_amount_formatted": format_currency_vnd(item_amt),
            "pkg_type": pkg_type or pkg_id or self.get_extra("pkg_type"),
            "service_id": pkg_id or self.get_extra("service_id"),
            "tangtim_service_id": self.get_extra("tangtim_service_id"),
            "tangtim_error": self.get_extra("tangtim_error"),
            "voucher_code": self.get_extra("voucher_code"),
            "voucher_discount": v_disc,
            "voucher_initial_amount": int(self.get_extra("voucher_initial_amount") or 0),
            "voucher_remaining_after": self.get_extra("voucher_remaining_after"),
            "paid_by_voucher": bool(self.get_extra("paid_by_voucher")),
            "is_gift": bool(self.get_extra("is_gift")),
            "is_dispatched": bool(
                self.get_extra("is_dispatched")
                or self.get_extra("provider_pushed")
                or partner_oid
                or self.get_extra("fulfilled_at")
            ),
            "provider_pushed": bool(
                self.get_extra("provider_pushed")
                or self.get_extra("is_dispatched")
                or partner_oid
            ),
            "fulfilled_at": self.get_extra("fulfilled_at"),
            "delivery_info": self.get_extra("delivery_info"),
            "platform_name": self.get_extra("platform_name"),
            "duration": self.get_extra("duration"),
            "has_dns": self.get_extra("has_dns"),
            "is_giftcode": bool(self.get_extra("is_giftcode")) or str(oid or "").upper().startswith("GC"),
            "giftcode": self.get_extra("giftcode"),
            "track_url": f"/track/{oid}" if oid else None,
            "telegram_link_url": _safe_build_tg_deeplink(oid) if oid else None,
            "telegram_start_param": _safe_build_tg_start_param(oid) if oid else None,
            "error_msg": self.get_extra("error_msg") or cancel_rsn,
            "note": self.get_extra("note") or self.get_extra("error_msg") or cancel_rsn,
        }

    def sanitize_for_client(self, exact_match=False, token_match=False):
        d = self.to_dict()
        show_locket_vip = is_locket_vip_order(d)
        # Anonymous gift privacy: never expose buyer's Zalo phone to unverified/public viewers
        if d.get("is_gift") and not token_match:
            d["zalo"] = None
            d["zalo_masked"] = None
        else:
            # Mask sensitive info if not exact match or token verified
            zalo_str = str(d.get("zalo") or "")
            if len(zalo_str) >= 8:
                d["zalo_masked"] = f"{zalo_str[:3]}****{zalo_str[-3:]}"
            else:
                d["zalo_masked"] = zalo_str

            if not (exact_match or token_match):
                d["zalo"] = d["zalo_masked"]
            # Hide private assets for non-verified inquiries
        d["show_locket_vip_config"] = bool(show_locket_vip)
        if not show_locket_vip:
            d["dns_link"] = None
            d["module_link"] = None

        # Clean upstream references and internal error leakage (final defense-in-depth layer)
        d = sanitize_client_payload_dict(d, preserve_vip_links=show_locket_vip)
        d["batch_code"] = d.get("batch_code")
        return d


class ProcessedTransaction(Base):
    __tablename__ = "processed_transactions"

    transaction_id = Column(String(128), primary_key=True, unique=True, index=True)
    amount = Column(Integer, nullable=False)
    description = Column(Text, nullable=True)
    bank_name = Column(String(128), nullable=True)
    matched_order_id = Column(String(32), index=True, nullable=True)
    processed_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)


class UnmatchedTransaction(Base):
    __tablename__ = "unmatched_transactions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    trans_id = Column(String(128), unique=True, index=True, nullable=False)
    amount = Column(Integer, nullable=False)
    description = Column(Text, nullable=True)
    bank_name = Column(String(128), nullable=True)
    trans_time = Column(DateTime(timezone=True), default=now_gmt7, index=True)
    status = Column(String(32), default="PENDING", index=True) # PENDING, MATCHED, REFUNDED
    matched_order_id = Column(String(32), index=True, nullable=True)
    reason_code = Column(String(48), nullable=True)
    mismatch_reason = Column(Text, nullable=True)

    def to_dict(self):
        st_up = str(self.status or "PENDING").strip().upper()
        if st_up == "MATCHED":
            status_group = "MATCHED"
        elif st_up == "IGNORED":
            status_group = "IGNORED"
        else:
            status_group = "UNMATCHED"
        return {
            "id": self.id,
            "trans_id": self.trans_id,
            "amount": self.amount,
            "amount_formatted": format_currency_vnd(self.amount),
            "description": self.description,
            "bank_name": self.bank_name,
            "trans_time": format_datetime_vn(self.trans_time),
            "trans_time_iso": _dt_to_iso(self.trans_time),
            "status": self.status,
            "status_group": status_group,
            "matched_order_id": self.matched_order_id,
            "reason_code": getattr(self, "reason_code", None),
            # Money received for an order that can no longer be served.
            "needs_refund": st_up == "PENDING" and self.reason_code in ("CANCELLED_ORDER", "EXPIRED_ORDER"),
            "mismatch_reason": getattr(self, "mismatch_reason", None),
        }


class ServiceConfig(Base):
    __tablename__ = "services_config"

    service_key = Column(String(32), primary_key=True) # chungsuc, locket, mxh, premium
    is_active = Column(Boolean, default=True, nullable=False)
    status_state = Column(String(32), default="OPERATIONAL", nullable=False) # OPERATIONAL, DEGRADED, MAINTENANCE
    maintenance_msg = Column(Text, nullable=True)
    reopen_at = Column(DateTime(timezone=True), nullable=True) # Countdown timestamp
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)

    def to_dict(self):
        return {
            "service_key": self.service_key,
            "is_active": self.is_active,
            "status_state": self.status_state,
            "maintenance_msg": self.maintenance_msg,
            "reopen_at": format_datetime_vn(self.reopen_at),
            "reopen_at_ts": int(to_unix_ms(self.reopen_at, assume_vn_if_naive=True) // 1000) if self.reopen_at else None,
            "updated_at": format_datetime_vn(self.updated_at)
        }


class HotlikeMaintenanceState(Base):
    __tablename__ = "hotlike_maintenance_state"

    id = Column(Integer, primary_key=True, default=1)
    chung_suc_maintenance = Column(Boolean, default=False, nullable=False)
    fire_maintenance = Column(Boolean, default=False, nullable=False)
    moment_maintenance = Column(Boolean, default=False, nullable=False)
    chung_suc_status = Column(String(32), default="UNKNOWN", nullable=False)
    fire_status = Column(String(32), default="UNKNOWN", nullable=False)
    moment_status = Column(String(32), default="UNKNOWN", nullable=False)
    checked_at = Column(DateTime(timezone=True), nullable=True)
    raw_reason = Column(Text, nullable=True)

    def to_dict(self):
        reason_txt = str(self.raw_reason or "")
        return {
            "chung_suc_maintenance": bool(getattr(self, "chung_suc_maintenance", False)),
            "fire_maintenance": bool(self.fire_maintenance),
            "moment_maintenance": bool(self.moment_maintenance),
            "chung_suc_status": str(getattr(self, "chung_suc_status", None) or "UNKNOWN"),
            "fire_status": str(self.fire_status or "UNKNOWN"),
            "moment_status": str(self.moment_status or "UNKNOWN"),
            "checked_at": _dt_to_iso(self.checked_at),
            "raw_reason": reason_txt,
            "detail": reason_txt,
        }


class ActivationLog(Base):
    __tablename__ = "activation_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    uid = Column(String(128), index=True, nullable=False)
    order_id = Column(String(32), index=True, nullable=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    action_type = Column(String(64), default="activate", index=True, nullable=False) # activate, download_module, download_config
    timestamp = Column(DateTime(timezone=True), default=now_gmt7, index=True)
    extra_info = Column(Text, nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "uid": self.uid,
            "order_id": self.order_id,
            "ip_address": self.ip_address,
            "user_agent": self.user_agent,
            "action_type": self.action_type,
            "timestamp": format_datetime_vn(self.timestamp),
            "extra_info": self.extra_info
        }


class Blacklist(Base):
    __tablename__ = "blacklists"

    id = Column(Integer, primary_key=True, autoincrement=True)
    type = Column(String(16), nullable=False) # 'ip' or 'phone'
    value = Column(String(128), index=True, nullable=False)
    reason = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)

    def to_dict(self):
        return {
            "id": self.id,
            "type": self.type,
            "value": self.value,
            "reason": self.reason,
            "created_at": format_datetime_vn(self.created_at)
        }


class Review(Base):
    __tablename__ = "reviews"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(32), index=True, nullable=False)
    service_type = Column(String(32), index=True, nullable=False)
    rating = Column(Integer, nullable=False) # 1 - 5
    comment = Column(Text, nullable=True)
    customer_name = Column(String(128), nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)


class RefundVoucher(Base):
    __tablename__ = "refund_vouchers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(32), unique=True, index=True, nullable=False)
    order_id = Column(String(32), nullable=True, index=True)
    order_code = Column(String(32), nullable=True, index=True)
    amount = Column(Integer, default=0, nullable=False)
    initial_amount = Column(Integer, nullable=True)
    remaining_amount = Column(Integer, nullable=True)
    used_amount = Column(Integer, default=0, nullable=False)
    usage_history = Column(Text, nullable=True)
    bound_target = Column(String(128), nullable=True)
    status = Column(String(20), default="ACTIVE", nullable=False)
    used_order_id = Column(String(32), nullable=True)
    used_order_code = Column(String(32), nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)
    used_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self):
        init_amt, rem_amt, used_amt, hist = _resolve_voucher_balances(
            self.amount,
            getattr(self, "initial_amount", None),
            getattr(self, "remaining_amount", None),
            getattr(self, "used_amount", 0),
            self.status,
            getattr(self, "usage_history", None),
        )
        active_hist = [h for h in hist if not h.get("released")]
        return {
            "id": self.id,
            "code": self.code,
            "amount": rem_amt,
            "initial_amount": init_amt,
            "remaining_amount": rem_amt,
            "used_amount": used_amt,
            "usage_history": active_hist,
            "order_code": self.order_code or self.order_id,
            "order_id": self.order_id or self.order_code,
            "bound_target": self.bound_target,
            "status": self.status,
            "used_order_code": self.used_order_code or self.used_order_id,
            "note": self.note,
            "created_at": _dt_to_iso(self.created_at),
            "used_at": _dt_to_iso(self.used_at),
        }


def hash_gift_riddle_answer(raw_answer: str) -> str:
    """Normalize a gift riddle answer (NFC + strip + collapse spaces + lowercase) and return SHA-256 hex."""
    if raw_answer is None:
        return ""
    normalized = unicodedata.normalize("NFC", str(raw_answer))
    normalized = re.sub(r"\s+", " ", normalized.strip()).lower()
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def verify_gift_riddle_answer(raw_answer: str, expected_hash: str) -> bool:
    """Constant-time verification of a gift riddle answer against its stored SHA-256 hex digest."""
    exp = str(expected_hash or "").strip().lower()
    if not exp:
        return False
    candidate = hash_gift_riddle_answer(raw_answer)
    if not candidate:
        return False
    return hmac.compare_digest(candidate, exp)


class GiftLink(Base):
    __tablename__ = "gift_links"

    id = Column(Integer, primary_key=True, autoincrement=True)
    gift_token = Column(String(64), unique=True, index=True, nullable=False)
    order_code = Column(String(32), index=True, nullable=False)
    service_code = Column(String(32), nullable=False)
    package_name = Column(String(128), nullable=True)
    quantity = Column(Integer, default=1, nullable=False)
    sender_name = Column(String(80), default="", nullable=False)
    wish_message = Column(Text, default="", nullable=False)
    card_theme = Column(String(32), default="birthday", nullable=False)
    music_box_enabled = Column(Boolean, default=True, nullable=False)
    riddle_question = Column(String(200), default="", nullable=False)
    riddle_answer_hash = Column(String(128), default="", nullable=False)
    unlock_at = Column(DateTime(timezone=True), nullable=True)
    claim_status = Column(String(32), default="WAITING_PAYMENT", nullable=False)
    claimed_target = Column(String(255), nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)

    def to_public_dict(self) -> dict:
        """Public-safe gift payload (NEVER leaks riddle_answer_hash, order_code, or buyer PII)."""
        unlock_dt = _parse_dt_vn(self.unlock_at)
        is_locked = bool(unlock_dt is not None and unlock_dt > now_gmt7())
        riddle_hash = str(self.riddle_answer_hash or "").strip()
        return {
            "service_code": self.service_code,
            "package_name": self.package_name,
            "quantity": int(self.quantity or 1),
            "sender_name": self.sender_name or "",
            "wish_message": self.wish_message or "",
            "claim_status": self.claim_status,
            "card_theme": str(self.card_theme or "birthday").strip() or "birthday",
            "music_box_enabled": True if self.music_box_enabled is None else bool(self.music_box_enabled),
            "has_riddle": bool(riddle_hash),
            "riddle_question": str(self.riddle_question or "").strip(),
            "unlock_at": format_datetime_vn(unlock_dt) if unlock_dt else None,
            "unlock_at_iso": _dt_to_iso(unlock_dt) if unlock_dt else None,
            "is_locked_by_time": is_locked,
        }

    def to_dict(self) -> dict:
        """Admin/internal dict representation (still never exposes riddle_answer_hash)."""
        data = self.to_public_dict()
        data.update({
            "id": self.id,
            "gift_token": self.gift_token,
            "order_code": self.order_code,
            "claimed_target": self.claimed_target,
            "claimed_at": format_datetime_vn(self.claimed_at) if self.claimed_at else None,
            "claimed_at_iso": _dt_to_iso(self.claimed_at),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
        })
        return data


class CartBatch(Base):
    __tablename__ = "cart_batches"

    batch_code = Column(String(64), primary_key=True, index=True)
    zalo = Column(String(64), nullable=True, index=True)
    total_amount = Column(Integer, default=0, nullable=False)
    amount_formatted = Column(String(64), nullable=True)
    status = Column(String(32), default="PENDING", nullable=False, index=True)
    qr_url = Column(Text, nullable=True)
    bank_name = Column(String(128), nullable=True)
    account_number = Column(String(64), nullable=True)
    account_name = Column(String(128), nullable=True)
    voucher_code = Column(String(32), nullable=True)
    voucher_discount = Column(Integer, default=0, nullable=False)
    voucher_initial_amount = Column(Integer, default=0, nullable=False)
    voucher_remaining_after = Column(Integer, nullable=True)
    item_count = Column(Integer, default=0, nullable=False)
    items_json = Column(Text, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)
    paid_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self, for_client: bool = True):
        try:
            items = json.loads(self.items_json) if self.items_json else []
            if not isinstance(items, list):
                items = []
        except Exception:
            items = []
        if for_client:
            items = [
                sanitize_client_payload_dict(it, preserve_vip_links=bool(it.get("show_locket_vip_config")))
                if isinstance(it, dict) else it
                for it in items
            ]
        exp_dt = self.expires_at or (self.created_at + timedelta(minutes=15) if self.created_at else None)
        exp_ms = to_unix_ms(exp_dt, assume_vn_if_naive=True) if exp_dt else None
        srv_ms = now_utc_ms()
        st_up = str(self.status or "PENDING").strip().upper()
        any_customer_update = any(isinstance(it, dict) and bool(it.get("needs_customer_update")) for it in items)
        batch_dispatching = bool(
            for_client
            and st_up in ("DISPATCHING", "COORDINATING", "PAID_PENDING", "MANUAL_REVIEW")
            and not any_customer_update
        )
        batch_negative = st_up in ("CANCELLED", "CANCELED", "REFUNDED", "EXPIRED", "FAILED")
        batch_status_text = (
            PUBLIC_DISPATCHING_STATUS_TEXT
            if batch_dispatching
            else ("Thất bại" if (for_client and st_up == "FAILED") else None)
        )
        payload = {
            "batch_code": self.batch_code,
            "order_id": self.batch_code,
            "order_code": self.batch_code,
            "content": self.batch_code,
            "is_cart_batch": True,
            "zalo": self.zalo or "",
            "amount": int(self.total_amount or 0),
            "total_amount": int(self.total_amount or 0),
            "amount_formatted": self.amount_formatted or f"{int(self.total_amount or 0):,}đ",
            "status": self.status or "PENDING",
            "is_system_dispatching": batch_dispatching,
            "is_terminal_negative": batch_negative,
            "display_status": "DISPATCHING" if batch_dispatching else st_up,
            "status_text": batch_status_text,
            "note": PUBLIC_DISPATCHING_NOTE if batch_dispatching else None,
            "qr_url": self.qr_url or "",
            "bank_name": self.bank_name or "",
            "bank_number": self.account_number or "",
            "account_number": self.account_number or "",
            "bank_holder_name": self.account_name or "",
            "account_name": self.account_name or "",
            "voucher_code": self.voucher_code,
            "voucher_discount": int(self.voucher_discount or 0),
            "voucher_initial_amount": int(self.voucher_initial_amount or 0),
            "voucher_remaining_after": self.voucher_remaining_after,
            "item_count": int(self.item_count or len(items)),
            "items": items,
            "created_at": format_datetime_vn(self.created_at),
            "paid_at": format_datetime_vn(self.paid_at),
            "expires_at": format_datetime_vn(exp_dt),
            "expires_at_ms": exp_ms,
            "server_time": srv_ms,
            "server_time_ms": srv_ms,
        }
        return payload


class CustomerNoteVip(Base):
    """Hồ sơ CRM khách hàng theo SĐT Zalo (biệt danh, đặc cách VIP, ghi chú nội bộ Admin)."""
    __tablename__ = "customer_notes_vip"

    id = Column(Integer, primary_key=True, autoincrement=True)
    zalo_phone = Column(String(32), unique=True, index=True, nullable=False)
    display_alias = Column(String(128), nullable=True)
    vip_override_tier = Column(String(64), nullable=True)
    vip_override_discount_pct = Column(Integer, nullable=True)
    admin_note = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)

    def to_dict(self):
        return {
            "id": self.id,
            "zalo_phone": self.zalo_phone,
            "display_alias": self.display_alias or "",
            "vip_override_tier": self.vip_override_tier or "",
            "vip_override_discount_pct": self.vip_override_discount_pct,
            "admin_note": self.admin_note or "",
            "updated_at": format_datetime_vn(self.updated_at),
        }


class DailyTrafficStat(Base):
    """Tổng hợp lưu lượng truy cập theo từng ngày giờ Việt Nam (YYYY-MM-DD)."""
    __tablename__ = "daily_traffic_stats"

    stat_date = Column(String(10), primary_key=True)  # YYYY-MM-DD (GMT+7)
    unique_visitors = Column(Integer, default=0, nullable=False)
    total_pageviews = Column(Integer, default=0, nullable=False)
    mobile_views = Column(Integer, default=0, nullable=False)
    desktop_views = Column(Integer, default=0, nullable=False)
    sources_json = Column(Text, default="{}", nullable=False)
    tabs_json = Column(Text, default="{}", nullable=False)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)


class MonthlyVisitorDedup(Base):
    """Khử trùng lặp khách duy nhất theo từng tháng lịch (YYYY-MM) & theo dõi tỷ lệ quay lại."""
    __tablename__ = "monthly_visitor_dedup"
    __table_args__ = (
        UniqueConstraint("visitor_id", "year_month", name="uq_monthly_visitor_dedup_vid_ym"),
        Index("ix_monthly_visitor_dedup_ym_lastdate", "year_month", "last_visit_date"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    visitor_id = Column(String(64), nullable=False, index=True)
    year_month = Column(String(7), nullable=False, index=True)  # YYYY-MM
    first_visit_date = Column(String(10), nullable=False)       # YYYY-MM-DD
    last_visit_date = Column(String(10), nullable=False, index=True)
    visit_days_count = Column(Integer, default=1, nullable=False)
    last_source = Column(String(32), default="Trực tiếp", nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)


class VisitorPresence(Base):
    """Theo dõi khách đang hoạt động gần đây để tính Online Now (5 phút gần nhất)."""
    __tablename__ = "visitor_presences"

    visitor_id = Column(String(64), primary_key=True)
    last_seen_at = Column(DateTime(timezone=True), default=now_gmt7, index=True, nullable=False)
    last_tab = Column(String(32), nullable=True)
    last_source = Column(String(32), nullable=True)
    device = Column(String(16), nullable=True)


class GiftCodeCampaign(Base):
    """Chiến dịch GiftCode phát quà 0đ đa dịch vụ, hỗ trợ cộng/trừ lượt và khóa IP/mục tiêu."""
    __tablename__ = "gift_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(40), unique=True, index=True, nullable=False)
    title = Column(String(160), default="Quà Tặng Tri Ân Từ DTH Services", nullable=False)
    reward_mode = Column(String(24), default="CHOOSE_ONE", nullable=False)  # CHOOSE_ONE | ALL_SERVICES
    rewards_json = Column(Text, default="[]", nullable=False)
    max_uses = Column(Integer, default=1, nullable=False)
    used_count = Column(Integer, default=0, nullable=False)
    one_per_ip = Column(Boolean, default=True, nullable=False)
    one_per_target = Column(Boolean, default=True, nullable=False)
    allowed_targets_json = Column(Text, default="[]", nullable=False)
    auto_fulfill = Column(Boolean, default=True, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)

    def get_rewards(self) -> list:
        try:
            parsed = json.loads(self.rewards_json or "[]")
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []

    def get_allowed_targets(self) -> list:
        try:
            parsed = json.loads(self.allowed_targets_json or "[]")
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []

    def is_expired(self, now_dt: datetime = None) -> bool:
        if not self.expires_at:
            return False
        ref_now = now_dt if now_dt is not None else now_gmt7()
        exp = self.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=VN_TZ)
        else:
            exp = exp.astimezone(VN_TZ)
        if ref_now.tzinfo is None:
            ref_now = ref_now.replace(tzinfo=VN_TZ)
        else:
            ref_now = ref_now.astimezone(VN_TZ)
        return ref_now >= exp

    def to_admin_dict(self) -> dict:
        rewards = self.get_rewards()
        allowed = self.get_allowed_targets()
        max_u = max(0, int(self.max_uses or 0))
        used_u = max(0, int(self.used_count or 0))
        rem_u = max(0, max_u - used_u)
        expired = self.is_expired()
        if not self.is_active:
            status_code = "PAUSED"
            status_label = "Tạm dừng"
        elif expired:
            status_code = "EXPIRED"
            status_label = "Hết hạn"
        elif rem_u <= 0:
            status_code = "EXHAUSTED"
            status_label = "Hết lượt"
        else:
            status_code = "ACTIVE"
            status_label = "Đang mở"
        return {
            "id": self.id,
            "code": self.code,
            "title": self.title or "Quà Tặng Từ DTH Services",
            "reward_mode": str(self.reward_mode or "CHOOSE_ONE").upper(),
            "rewards": rewards,
            "max_uses": max_u,
            "used_count": used_u,
            "remaining_uses": rem_u,
            "one_per_ip": bool(self.one_per_ip),
            "one_per_target": bool(self.one_per_target),
            "allowed_targets": allowed,
            "allowed_targets_count": len(allowed),
            "is_restricted": len(allowed) > 0,
            "auto_fulfill": bool(self.auto_fulfill),
            "is_active": bool(self.is_active),
            "is_expired": expired,
            "status_code": status_code,
            "status_label": status_label,
            "expires_at": format_datetime_vn(self.expires_at) if self.expires_at else "",
            "expires_at_iso": self.expires_at.astimezone(VN_TZ).strftime("%Y-%m-%dT%H:%M") if (self.expires_at and self.expires_at.tzinfo) else (self.expires_at.strftime("%Y-%m-%dT%H:%M") if self.expires_at else ""),
            "note": self.note or "",
            "created_at": format_datetime_vn(self.created_at),
            "updated_at": format_datetime_vn(self.updated_at),
        }

    def to_public_dict(self) -> dict:
        """Payload an toàn cho khách: tuyệt đối không lộ allowed_targets, note nội bộ hay IP người khác."""
        rewards = self.get_rewards()
        max_u = max(0, int(self.max_uses or 0))
        used_u = max(0, int(self.used_count or 0))
        rem_u = max(0, max_u - used_u)
        expired = self.is_expired()
        return {
            "code": self.code,
            "title": self.title or "Quà Tặng Từ DTH Services",
            "reward_mode": str(self.reward_mode or "CHOOSE_ONE").upper(),
            "rewards": rewards,
            "max_uses": max_u,
            "used_count": used_u,
            "remaining_uses": rem_u,
            "one_per_ip": bool(self.one_per_ip),
            "one_per_target": bool(self.one_per_target),
            "requires_zalo": True,
            "is_restricted": len(self.get_allowed_targets()) > 0,
            "auto_fulfill": bool(self.auto_fulfill),
            "is_active": bool(self.is_active),
            "is_expired": expired,
            "expires_at": format_datetime_vn(self.expires_at) if self.expires_at else "",
        }


class GiftCodeRedemption(Base):
    """Lịch sử người dùng đã nhận GiftCode, có khóa Unique chống đua luồng (gift_code_id, ip_lock_key)."""
    __tablename__ = "gift_code_redemptions"
    __table_args__ = (
        UniqueConstraint("gift_code_id", "ip_lock_key", name="uq_gift_code_redemptions_gc_iplock"),
        Index("ix_gift_code_redemptions_gc_ip", "gift_code_id", "client_ip"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    gift_code_id = Column(Integer, ForeignKey("gift_codes.id", ondelete="CASCADE"), index=True, nullable=False)
    code = Column(String(40), index=True, nullable=False)
    client_ip = Column(String(64), index=True, nullable=False)
    ip_lock_key = Column(String(64), nullable=True)  # == client_ip khi one_per_ip=True, NULL khi tắt khóa IP
    device_vid = Column(String(64), nullable=True)
    zalo_phone = Column(String(32), nullable=True)
    targets_summary = Column(Text, default="", nullable=False)
    targets_norm_json = Column(Text, default="[]", nullable=False)
    selected_rewards_json = Column(Text, default="[]", nullable=False)
    created_order_ids_json = Column(Text, default="[]", nullable=False)
    redeemed_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)

    def to_admin_dict(self) -> dict:
        try:
            rewards = json.loads(self.selected_rewards_json or "[]")
        except Exception:
            rewards = []
        try:
            order_ids = json.loads(self.created_order_ids_json or "[]")
        except Exception:
            order_ids = []
        return {
            "id": self.id,
            "gift_code_id": self.gift_code_id,
            "code": self.code,
            "client_ip": self.client_ip,
            "device_vid": self.device_vid or "",
            "zalo_phone": self.zalo_phone or "",
            "targets_summary": self.targets_summary or "",
            "selected_rewards": rewards if isinstance(rewards, list) else [],
            "created_order_ids": order_ids if isinstance(order_ids, list) else [],
            "redeemed_at": format_datetime_vn(self.redeemed_at),
        }


class GiftCodeTargetLock(Base):
    """Khóa nguyên tử UNIQUE(gift_code_id, target_key) chống 10x Race Condition cho one_per_target."""
    __tablename__ = "gift_code_target_locks"
    __table_args__ = (
        UniqueConstraint("gift_code_id", "target_key", name="uq_gift_code_target_lock"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    gift_code_id = Column(Integer, index=True, nullable=False)
    target_key = Column(String(255), nullable=False)
    redemption_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)


class AffiliateAccount(Base):
    """Tài khoản Cộng Tác Viên / Giới thiệu bạn bè (Affiliate Referral Core)."""
    __tablename__ = "affiliate_accounts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    zalo_phone = Column(String(32), unique=True, index=True, nullable=False)
    ref_code = Column(String(16), unique=True, index=True, nullable=False)
    reward_voucher_code = Column(String(32), unique=True, index=True, nullable=True)
    custom_rate_pct = Column(Float, nullable=True)
    clicks_count = Column(Integer, default=0, nullable=False)
    referred_orders_count = Column(Integer, default=0, nullable=False)
    total_commission_earned = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)

    def to_dict(self, include_phone: bool = False) -> dict:
        out = {
            "id": self.id,
            "ref_code": self.ref_code,
            "reward_voucher_code": self.reward_voucher_code or "",
            "custom_rate_pct": self.custom_rate_pct,
            "clicks_count": int(self.clicks_count or 0),
            "referred_orders_count": int(self.referred_orders_count or 0),
            "total_commission_earned": int(self.total_commission_earned or 0),
            "created_at": format_datetime_vn(self.created_at),
        }
        if include_phone:
            out["zalo_phone"] = self.zalo_phone
        else:
            out["zalo_masked"] = mask_phone_public(self.zalo_phone)
        return out


class AffiliateCommissionLog(Base):
    """Nhật ký trả hoa hồng Affiliate — khóa UNIQUE order_id chống trả trùng tuyệt đối."""
    __tablename__ = "affiliate_commission_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(64), unique=True, index=True, nullable=False)
    ref_code = Column(String(16), index=True, nullable=False)
    referrer_zalo = Column(String(32), index=True, nullable=False)
    buyer_zalo_masked = Column(String(32), nullable=True)
    cash_paid_amount = Column(Integer, default=0, nullable=False)
    commission_pct = Column(Float, default=5.0, nullable=False)
    commission_amount = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)

    def to_dict(self, include_referrer_phone: bool = False) -> dict:
        out = {
            "id": self.id,
            "order_id": self.order_id,
            "ref_code": self.ref_code,
            "buyer_zalo_masked": self.buyer_zalo_masked or "",
            "cash_paid_amount": int(self.cash_paid_amount or 0),
            "commission_pct": float(self.commission_pct or 0.0),
            "commission_amount": int(self.commission_amount or 0),
            "created_at": format_datetime_vn(self.created_at),
        }
        if include_referrer_phone:
            out["referrer_zalo"] = self.referrer_zalo
        return out


class SeoArticle(Base):
    """Bài viết SEO động quản trị từ Admin SEO Studio, hiển thị công khai tại /<slug>."""
    __tablename__ = "seo_articles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    slug = Column(String(140), unique=True, index=True, nullable=False)
    category = Column(String(32), default="mxh", index=True, nullable=False)
    primary_keyword = Column(String(200), default="", nullable=False)
    meta_title = Column(String(255), nullable=False)
    meta_description = Column(String(320), default="", nullable=False)
    h1_title = Column(String(255), nullable=False)
    content_html = Column(Text, default="", nullable=False)
    faqs_json = Column(Text, default="[]", nullable=False)
    cta_label = Column(String(160), default="Đặt Đơn Ngay", nullable=False)
    cta_url = Column(String(255), default="/?tab=mxh", nullable=False)
    is_published = Column(Boolean, default=True, index=True, nullable=False)
    views_count = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)

    def get_faqs(self) -> list:
        try:
            raw = json.loads(self.faqs_json or "[]")
        except Exception:
            return []
        if not isinstance(raw, list):
            return []
        cleaned = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            q = str(item.get("q") or "").strip()
            a = str(item.get("a") or "").strip()
            if q and a:
                cleaned.append({"q": q, "a": a})
        return cleaned

    def to_dict(self) -> dict:
        slug_val = str(self.slug or "").strip().lstrip("/")
        faqs = self.get_faqs()
        desc_val = str(self.meta_description or "").strip()
        updated_dt = self.updated_at or self.created_at
        return {
            "id": self.id,
            "slug": slug_val,
            "url": f"/{slug_val}" if slug_val else "/",
            "category": str(self.category or "mxh"),
            "primary_keyword": str(self.primary_keyword or ""),
            "meta_title": str(self.meta_title or ""),
            "meta_description": desc_val,
            "excerpt": desc_val[:220],
            "h1_title": str(self.h1_title or ""),
            "content_html": str(self.content_html or ""),
            "faqs_json": self.faqs_json or "[]",
            "faqs": faqs,
            "cta_label": str(self.cta_label or "Đặt Đơn Ngay"),
            "cta_url": str(self.cta_url or "/?tab=mxh"),
            "is_published": bool(self.is_published),
            "views_count": int(self.views_count or 0),
            "source": "dynamic",
            "is_dynamic": True,
            "is_tool": False,
            "created_at": format_datetime_vn(self.created_at),
            "updated_at": format_datetime_vn(updated_dt),
            "updated_at_iso": _dt_to_iso(updated_dt),
        }


class FirewallRule(Base):
    """Tường lửa chống spam/abuse chặn theo IP/CIDR, số điện thoại hoặc target/UID."""
    __tablename__ = "firewall_rules"
    __table_args__ = (
        Index("ix_firewall_type_val_active", "rule_type", "value", "is_active"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    rule_type = Column(String(24), index=True, nullable=False)  # "ip" | "phone" | "target"
    value = Column(String(255), index=True, nullable=False)
    reason = Column(Text, default="", nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)  # None = permanent
    is_active = Column(Boolean, default=True, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)

    def to_dict(self) -> dict:
        exp_dt = _parse_dt_vn(self.expires_at)
        is_permanent = exp_dt is None
        is_expired = bool((not is_permanent) and exp_dt <= now_gmt7())
        return {
            "id": self.id,
            "rule_type": str(self.rule_type or "").strip().lower(),
            "value": str(self.value or ""),
            "reason": str(self.reason or ""),
            "expires_at": format_datetime_vn(exp_dt) if exp_dt else None,
            "expires_at_iso": _dt_to_iso(exp_dt) if exp_dt else None,
            "is_active": bool(self.is_active),
            "is_permanent": is_permanent,
            "is_expired": is_expired,
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
        }


class ServiceBundle(Base):
    """Gói Combo Ưu Đãi kết hợp nhiều dịch vụ với mức giá khuyến mãi."""
    __tablename__ = "service_bundles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    slug = Column(String(80), unique=True, index=True, nullable=False)
    title = Column(String(160), nullable=False)
    description = Column(Text, default="", nullable=False)
    items_json = Column(Text, default="[]", nullable=False)
    promo_price = Column(Integer, default=0, nullable=False)
    original_price = Column(Integer, default=0, nullable=False)
    is_active = Column(Boolean, default=True, index=True, nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)

    def get_items(self) -> list:
        try:
            raw = json.loads(self.items_json or "[]")
        except Exception:
            return []
        if not isinstance(raw, list):
            return []
        return [dict(item) for item in raw if isinstance(item, dict)]

    def to_dict(self) -> dict:
        items = self.get_items()
        promo = int(self.promo_price or 0)
        orig = int(self.original_price or 0)
        savings = max(0, orig - promo)
        discount_pct = int(round((savings / orig) * 100)) if orig > 0 and savings > 0 else 0
        return {
            "id": self.id,
            "slug": str(self.slug or "").strip(),
            "title": str(self.title or ""),
            "description": str(self.description or ""),
            "items_json": self.items_json or "[]",
            "items": items,
            "promo_price": promo,
            "promo_price_formatted": format_currency_vnd(promo),
            "original_price": orig,
            "original_price_formatted": format_currency_vnd(orig),
            "savings": savings,
            "savings_formatted": format_currency_vnd(savings),
            "discount_pct": discount_pct,
            "is_active": bool(self.is_active),
            "sort_order": int(self.sort_order or 0),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
            "updated_at": format_datetime_vn(self.updated_at) if self.updated_at else None,
            "updated_at_iso": _dt_to_iso(self.updated_at),
        }

    def to_public_dict(self) -> dict:
        """Public storefront representation stripping provider/partner/cost metadata."""
        hidden_keys = {
            "provider", "provider_id", "provider_service_id", "partner", "partner_id",
            "partner_service_id", "cost", "cost_amount", "cost_price", "api_key",
            "internal_note", "supplier", "supplier_id", "upstream", "upstream_id",
        }
        hidden_prefixes = ("provider_", "partner_", "cost_", "internal_", "supplier_", "upstream_", "_")
        public_items = []
        for item in self.get_items():
            safe_item = {}
            for k, v in item.items():
                k_low = str(k or "").strip().lower()
                if k_low in hidden_keys or k_low.startswith(hidden_prefixes):
                    continue
                safe_item[k] = v
            public_items.append(safe_item)

        promo = int(self.promo_price or 0)
        orig = int(self.original_price or 0)
        savings = max(0, orig - promo)
        discount_pct = int(round((savings / orig) * 100)) if orig > 0 and savings > 0 else 0
        return {
            "id": self.id,
            "slug": str(self.slug or "").strip(),
            "title": str(self.title or ""),
            "description": str(self.description or ""),
            "items": public_items,
            "promo_price": promo,
            "promo_price_formatted": format_currency_vnd(promo),
            "original_price": orig,
            "original_price_formatted": format_currency_vnd(orig),
            "savings": savings,
            "savings_formatted": format_currency_vnd(savings),
            "discount_pct": discount_pct,
            "sort_order": int(self.sort_order or 0),
        }


class BundleOrderMap(Base):
    """Ánh xạ đơn Combo cha (parent_order_code) với từng đơn dịch vụ con (child_order_code)."""
    __tablename__ = "bundle_order_maps"

    id = Column(Integer, primary_key=True, autoincrement=True)
    bundle_id = Column(Integer, index=True, nullable=True)
    bundle_slug = Column(String(80), nullable=True)
    parent_order_code = Column(String(64), index=True, nullable=False)
    child_order_code = Column(String(64), unique=True, index=True, nullable=False)
    service_type = Column(String(32), default="", nullable=False)
    status = Column(String(32), default="PENDING", index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "bundle_id": self.bundle_id,
            "bundle_slug": str(self.bundle_slug or "") if self.bundle_slug else None,
            "parent_order_code": str(self.parent_order_code or ""),
            "child_order_code": str(self.child_order_code or ""),
            "service_type": str(self.service_type or ""),
            "status": str(self.status or "PENDING"),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
        }


class PayForMeLink(Base):
    """Liên kết 'Nhờ Thanh Toán Hộ' hiển thị mã VietQR công khai không lộ thông tin cá nhân người đặt."""
    __tablename__ = "pay_for_me_links"

    id = Column(Integer, primary_key=True, autoincrement=True)
    token = Column(String(64), unique=True, index=True, nullable=False)
    order_code = Column(String(64), index=True, nullable=False)
    is_cart = Column(Boolean, default=False, nullable=False)
    sender_alias = Column(String(80), default="", nullable=False)
    message = Column(Text, default="", nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)

    def to_dict(self) -> dict:
        exp_dt = _parse_dt_vn(self.expires_at)
        is_expired = bool(exp_dt is not None and exp_dt <= now_gmt7())
        return {
            "id": self.id,
            "token": str(self.token or ""),
            "order_code": str(self.order_code or ""),
            "is_cart": bool(self.is_cart),
            "sender_alias": str(self.sender_alias or ""),
            "message": str(self.message or ""),
            "expires_at": format_datetime_vn(exp_dt) if exp_dt else None,
            "expires_at_iso": _dt_to_iso(exp_dt) if exp_dt else None,
            "is_expired": is_expired,
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
        }


_BIO_PIN_PBKDF2_ITERATIONS = 120_000


def hash_bio_pin(raw_pin: str) -> str:
    """Hash a Bio Page management PIN using salted PBKDF2-HMAC-SHA256 ('pbkdf2_sha256$<salt>$<hex>')."""
    pin = str(raw_pin or "").strip()
    if not pin:
        return ""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        pin.encode("utf-8"),
        salt.encode("utf-8"),
        _BIO_PIN_PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def verify_bio_pin(raw_pin: str, stored_hash: str) -> bool:
    """Constant-time verification of a Bio Page PIN against stored PBKDF2-HMAC-SHA256 hash."""
    pin = str(raw_pin or "").strip()
    stored = str(stored_hash or "").strip()
    if not pin or not stored:
        return False
    parts = stored.split("$")
    if len(parts) == 3:
        algo, salt, expected_hex = parts
        iterations = _BIO_PIN_PBKDF2_ITERATIONS
    elif len(parts) == 4:
        algo, raw_iters, salt, expected_hex = parts
        try:
            iterations = int(raw_iters)
        except (TypeError, ValueError):
            return False
        if iterations < 10_000 or iterations > 2_000_000:
            return False
    else:
        return False

    if algo != "pbkdf2_sha256" or not salt or not expected_hex:
        return False
    actual_hex = hashlib.pbkdf2_hmac(
        "sha256",
        pin.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(actual_hex, expected_hex.lower())


class UserBioPage(Base):
    """Trang Bio Link cá nhân miễn phí tại /u/<username> kèm Liên Quân UID & VietQR Donate."""
    __tablename__ = "user_bio_pages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(32), unique=True, index=True, nullable=False)
    display_name = Column(String(80), default="", nullable=False)
    bio_text = Column(Text, default="", nullable=False)
    avatar_url = Column(String(512), default="", nullable=False)
    theme = Column(String(32), default="liquid_aurora", nullable=False)
    links_json = Column(Text, default="[]", nullable=False)
    lq_uid = Column(String(32), default="", nullable=False)
    vietqr_json = Column(Text, default="{}", nullable=False)
    pin_hash = Column(String(160), nullable=False)
    views_count = Column(Integer, default=0, nullable=False)
    creator_ip = Column(String(64), default="", index=True, nullable=False)
    is_active = Column(Boolean, default=True, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)

    def get_links(self) -> list:
        try:
            raw = json.loads(self.links_json or "[]")
        except Exception:
            return []
        if not isinstance(raw, list):
            return []
        return [dict(item) for item in raw if isinstance(item, dict)]

    def get_vietqr(self) -> dict:
        try:
            raw = json.loads(self.vietqr_json or "{}")
        except Exception:
            return {}
        return dict(raw) if isinstance(raw, dict) else {}

    def to_public_dict(self) -> dict:
        """Public representation of a Bio Page (NEVER leaks pin_hash or creator_ip)."""
        uname = str(self.username or "").strip().lower()
        return {
            "id": self.id,
            "username": uname,
            "url": f"/u/{uname}" if uname else "/tao-bio-mien-phi",
            "display_name": str(self.display_name or ""),
            "bio_text": str(self.bio_text or ""),
            "avatar_url": str(self.avatar_url or ""),
            "theme": str(self.theme or "liquid_aurora").strip() or "liquid_aurora",
            "links": self.get_links(),
            "lq_uid": str(self.lq_uid or ""),
            "vietqr": self.get_vietqr(),
            "views_count": int(self.views_count or 0),
            "is_active": bool(self.is_active),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
            "updated_at": format_datetime_vn(self.updated_at) if self.updated_at else None,
            "updated_at_iso": _dt_to_iso(self.updated_at),
        }


class TelegramCustomerSession(Base):
    """Trạng thái hội thoại đặt đơn & tra cứu của khách hàng qua Telegram Customer Bot."""
    __tablename__ = "telegram_customer_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    chat_id = Column(String(64), unique=True, index=True, nullable=False)
    state = Column(String(48), default="IDLE", nullable=False)
    draft_json = Column(Text, default="{}", nullable=False)
    zalo_phone = Column(String(32), default="", nullable=False)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)

    def get_draft(self) -> dict:
        try:
            raw = json.loads(self.draft_json or "{}")
        except Exception:
            return {}
        return dict(raw) if isinstance(raw, dict) else {}

    def set_draft(self, data: dict) -> None:
        payload = data if isinstance(data, dict) else {}
        self.draft_json = json.dumps(payload, ensure_ascii=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "chat_id": str(self.chat_id or ""),
            "state": str(self.state or "IDLE"),
            "draft": self.get_draft(),
            "draft_json": self.draft_json or "{}",
            "zalo_phone": str(self.zalo_phone or ""),
            "updated_at": format_datetime_vn(self.updated_at) if self.updated_at else None,
            "updated_at_iso": _dt_to_iso(self.updated_at),
        }


class TelegramSubscriber(Base):
    """Danh sách khách hàng đăng ký nhận tin nhắn / ưu đãi qua Telegram Customer Bot."""
    __tablename__ = "telegram_subscribers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    chat_id = Column(String(64), unique=True, index=True, nullable=False)
    username = Column(String(80), default="", nullable=False)
    first_name = Column(String(120), default="", nullable=False)
    zalo_phone = Column(String(32), default="", index=True, nullable=False)
    is_subscribed = Column(Boolean, default=True, index=True, nullable=False)
    is_blocked = Column(Boolean, default=False, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)
    last_active_at = Column(DateTime(timezone=True), default=now_gmt7)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "chat_id": str(self.chat_id or ""),
            "username": str(self.username or ""),
            "first_name": str(self.first_name or ""),
            "zalo_phone": str(self.zalo_phone or ""),
            "is_subscribed": bool(self.is_subscribed),
            "is_blocked": bool(self.is_blocked),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
            "last_active_at": format_datetime_vn(self.last_active_at) if self.last_active_at else None,
            "last_active_at_iso": _dt_to_iso(self.last_active_at),
        }


class TelegramBroadcastCampaign(Base):
    """Chiến dịch gửi thông báo / khuyến mãi hàng loạt qua Telegram Customer Bot."""
    __tablename__ = "telegram_broadcast_campaigns"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(160), default="", nullable=False)
    message_html = Column(Text, default="", nullable=False)
    photo_url = Column(String(512), default="", nullable=False)
    cta_label = Column(String(80), default="", nullable=False)
    cta_url = Column(String(512), default="", nullable=False)
    target_segment = Column(String(40), default="all_active", nullable=False)
    total_targets = Column(Integer, default=0, nullable=False)
    sent_count = Column(Integer, default=0, nullable=False)
    failed_count = Column(Integer, default=0, nullable=False)
    blocked_count = Column(Integer, default=0, nullable=False)
    status = Column(String(32), default="DRAFT", index=True, nullable=False)
    created_by = Column(String(64), default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": str(self.title or ""),
            "message_html": str(self.message_html or ""),
            "photo_url": str(self.photo_url or ""),
            "cta_label": str(self.cta_label or ""),
            "cta_url": str(self.cta_url or ""),
            "target_segment": str(self.target_segment or "all_active"),
            "total_targets": int(self.total_targets or 0),
            "sent_count": int(self.sent_count or 0),
            "failed_count": int(self.failed_count or 0),
            "blocked_count": int(self.blocked_count or 0),
            "status": str(self.status or "DRAFT"),
            "created_by": str(self.created_by or ""),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
            "completed_at": format_datetime_vn(self.completed_at) if self.completed_at else None,
            "completed_at_iso": _dt_to_iso(self.completed_at),
        }


class TelegramBroadcastLog(Base):
    """Nhật ký gửi từng người nhận của một chiến dịch Telegram Broadcast (chống gửi trùng)."""
    __tablename__ = "telegram_broadcast_logs"
    __table_args__ = (
        UniqueConstraint("campaign_id", "chat_id", name="uq_tg_broadcast_campaign_chat"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    campaign_id = Column(Integer, index=True, nullable=False)
    chat_id = Column(String(64), index=True, nullable=False)
    status = Column(String(32), default="SENT", nullable=False)
    error_message = Column(Text, default="", nullable=False)
    sent_at = Column(DateTime(timezone=True), default=now_gmt7)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "campaign_id": self.campaign_id,
            "chat_id": str(self.chat_id or ""),
            "status": str(self.status or "SENT"),
            "error_message": str(self.error_message or ""),
            "sent_at": format_datetime_vn(self.sent_at) if self.sent_at else None,
            "sent_at_iso": _dt_to_iso(self.sent_at),
        }


class VerifiedReview(Base):
    """Đánh giá xác thực VietQR: chỉ chấp nhận đơn COMPLETED, tối đa 1 đánh giá/đơn."""
    __tablename__ = "verified_reviews"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_code = Column(String(64), unique=True, index=True, nullable=False)
    service_name = Column(String(200), default="", nullable=False)
    rating = Column(Integer, default=5, nullable=False)
    comment = Column(Text, default="", nullable=False)
    masked_buyer = Column(String(80), default="", nullable=False)
    is_approved = Column(Boolean, default=True, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "order_code": str(self.order_code or ""),
            "service_name": str(self.service_name or ""),
            "rating": int(self.rating or 5),
            "comment": str(self.comment or ""),
            "masked_buyer": str(self.masked_buyer or ""),
            "is_approved": bool(self.is_approved),
            "verified_badge": f"✓ Đã mua gói {self.service_name} • Xác thực hệ thống",
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
        }


class SupportTicket(Base):
    """Hộp thư hỗ trợ hợp nhất Web + Customer Telegram Bot (@huonglyai_bot)."""
    __tablename__ = "support_tickets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ticket_code = Column(String(32), unique=True, index=True, nullable=False)
    source = Column(String(24), default="web", index=True, nullable=False)  # web | telegram
    telegram_chat_id = Column(String(64), default="", index=True, nullable=False)
    zalo_phone = Column(String(32), default="", index=True, nullable=False)
    order_code = Column(String(64), default="", index=True, nullable=False)
    subject = Column(String(200), default="", nullable=False)
    status = Column(String(24), default="OPEN", index=True, nullable=False)  # OPEN | ANSWERED | CLOSED
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ticket_code": str(self.ticket_code or ""),
            "source": str(self.source or "web"),
            "telegram_chat_id": str(self.telegram_chat_id or ""),
            "zalo_phone": str(self.zalo_phone or ""),
            "order_code": str(self.order_code or ""),
            "subject": str(self.subject or ""),
            "status": str(self.status or "OPEN"),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
            "updated_at": format_datetime_vn(self.updated_at) if self.updated_at else None,
            "updated_at_iso": _dt_to_iso(self.updated_at),
        }


class SupportMessage(Base):
    """Từng tin nhắn trong cuộc hội thoại SupportTicket."""
    __tablename__ = "support_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ticket_id = Column(Integer, index=True, nullable=False)
    sender = Column(String(24), default="customer", nullable=False)  # customer | admin
    body = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ticket_id": self.ticket_id,
            "sender": str(self.sender or "customer"),
            "body": str(self.body or ""),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
        }


class PoolPot(Base):
    """Góp Quỹ Chung (Group PoolPot) tạo mã GOP<id> để nhiều bạn bè cùng góp tiền VietQR kích hoạt đơn."""
    __tablename__ = "pool_pots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    token = Column(String(64), unique=True, index=True, nullable=False)
    pay_code = Column(String(32), unique=True, index=True, nullable=False)
    title = Column(String(180), default="", nullable=False)
    service_type = Column(String(32), default="hotlike", nullable=False)
    package_id = Column(String(80), default="", nullable=False)
    package_name = Column(String(220), default="", nullable=False)
    target_value = Column(Text, default="", nullable=False)
    creator_phone = Column(String(32), default="", nullable=False)
    goal_amount = Column(Integer, default=0, nullable=False)
    current_amount = Column(Integer, default=0, nullable=False)
    status = Column(String(24), default="COLLECTING", index=True, nullable=False)  # COLLECTING | COMPLETED | EXPIRED
    triggered_order_code = Column(String(64), default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)

    def to_dict(self, mask_creator: bool = True) -> dict:
        goal = max(1, int(self.goal_amount or 0))
        cur = max(0, int(self.current_amount or 0))
        pct = min(100, int(round((cur / goal) * 100)))
        phone = str(self.creator_phone or "")
        masked_phone = (phone[:3] + "****" + phone[-3:]) if len(phone) >= 7 else phone
        return {
            "id": self.id,
            "token": str(self.token or ""),
            "pay_code": str(self.pay_code or ""),
            "title": str(self.title or ""),
            "service_type": str(self.service_type or ""),
            "package_id": str(self.package_id or ""),
            "package_name": str(self.package_name or ""),
            "target_value": str(self.target_value or ""),
            "creator_phone": masked_phone if mask_creator else phone,
            "goal_amount": int(self.goal_amount or 0),
            "goal_amount_formatted": format_currency_vnd(int(self.goal_amount or 0)),
            "current_amount": cur,
            "current_amount_formatted": format_currency_vnd(cur),
            "remaining_amount": max(0, int(self.goal_amount or 0) - cur),
            "remaining_amount_formatted": format_currency_vnd(max(0, int(self.goal_amount or 0) - cur)),
            "progress_pct": pct,
            "status": str(self.status or "COLLECTING"),
            "triggered_order_code": str(self.triggered_order_code or ""),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
        }


class PoolContribution(Base):
    """Khoản đóng góp vào PoolPot, chống cộng trùng tuyệt đối theo `bank_tx_id` unique."""
    __tablename__ = "pool_contributions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    pot_id = Column(Integer, index=True, nullable=False)
    contributor_name = Column(String(120), default="Bạn ẩn danh", nullable=False)
    message = Column(String(240), default="", nullable=False)
    amount = Column(Integer, default=0, nullable=False)
    bank_tx_id = Column(String(128), unique=True, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "pot_id": self.pot_id,
            "contributor_name": str(self.contributor_name or "Bạn ẩn danh"),
            "message": str(self.message or ""),
            "amount": int(self.amount or 0),
            "amount_formatted": format_currency_vnd(int(self.amount or 0)),
            "bank_tx_id": str(self.bank_tx_id or ""),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
        }


class AbuseSignalLog(Base):
    """Nhật ký chặn gian lận (tự ref Affiliate, brute-force Voucher/GiftCode, spam PENDING giữ slot)."""
    __tablename__ = "abuse_signal_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    signal_type = Column(String(48), index=True, nullable=False)
    ip_address = Column(String(64), default="", index=True, nullable=False)
    phone = Column(String(32), default="", index=True, nullable=False)
    detail = Column(Text, default="", nullable=False)
    blocked = Column(Boolean, default=False, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "signal_type": str(self.signal_type or ""),
            "ip_address": str(self.ip_address or ""),
            "phone": str(self.phone or ""),
            "detail": str(self.detail or ""),
            "blocked": bool(self.blocked),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
        }


DEFAULT_DIGITAL_STOCK_CATEGORIES = (
    {
        "name_vi": "ChatGPT & AI",
        "name_en": "ChatGPT & AI",
        "name_zh": "ChatGPT 与 AI",
        "sort_order": 1,
    },
    {
        "name_vi": "Claude & Coding",
        "name_en": "Claude & Coding",
        "name_zh": "Claude 与编程",
        "sort_order": 2,
    },
    {
        "name_vi": "Canva & Thiết kế",
        "name_en": "Canva & Design",
        "name_zh": "Canva 与设计",
        "sort_order": 3,
    },
    {
        "name_vi": "YouTube & Giải trí",
        "name_en": "YouTube & Entertainment",
        "name_zh": "YouTube 与娱乐",
        "sort_order": 4,
    },
    {
        "name_vi": "VPN & Bảo mật",
        "name_en": "VPN & Security",
        "name_zh": "VPN 与安全",
        "sort_order": 5,
    },
)


def hash_tg_wallet_api_key(raw_key: str) -> str:
    """Return lowercase SHA-256 hex digest for a Telegram wallet partner API key."""
    cleaned = str(raw_key or "").strip()
    if not cleaned:
        return ""
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def compute_stock_payload_hash(secret_payload: str) -> str:
    """Return deterministic SHA-256 hex digest of a normalized digital stock payload."""
    cleaned = str(secret_payload or "").strip()
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def _default_stock_payload_hash(context) -> str:
    """SQLAlchemy insert default computing SHA-256 hash when payload_hash is omitted."""
    params = context.get_current_parameters() if context else {}
    return compute_stock_payload_hash(params.get("secret_payload") or "")


class TelegramWalletUser(Base):
    """Tài khoản ví nạp tiền & đại lý cho Telegram Shop Bot."""
    __tablename__ = "telegram_wallet_users"
    __table_args__ = (
        CheckConstraint("balance_vnd >= 0", name="ck_tg_wallet_users_balance_nonneg"),
        CheckConstraint(
            "referrer_chat_id IS NULL OR referrer_chat_id <> chat_id",
            name="ck_tg_wallet_users_no_self_ref",
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    chat_id = Column(String(64), unique=True, index=True, nullable=False)
    username = Column(String(128), default="", nullable=True)
    full_name = Column(String(255), default="", nullable=True)
    zalo_phone = Column(String(32), default="", index=True, nullable=True)
    lang = Column(String(8), default="vi", nullable=False)
    balance_vnd = Column(BIGINT_VND, default=0, nullable=False)
    total_deposited_vnd = Column(BIGINT_VND, default=0, nullable=False)
    referrer_chat_id = Column(String(64), index=True, nullable=True)
    referral_earned_vnd = Column(BIGINT_VND, default=0, nullable=False)
    api_key_hash = Column(String(64), unique=True, index=True, nullable=True)
    api_key_prefix = Column(String(24), nullable=True)
    is_partner = Column(Boolean, default=False, index=True, nullable=False)
    partner_discount_pct = Column(Float, default=0.0, nullable=False)
    is_banned = Column(Boolean, default=False, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7)

    @validates("referrer_chat_id", "api_key_hash", "api_key_prefix")
    def _normalize_nullable_unique_str(self, key, value):
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    def bind_referrer(self, candidate_chat_id) -> bool:
        """Attach referrer_chat_id once, strictly rejecting empty or self-referral."""
        cand = str(candidate_chat_id or "").strip()
        me = str(self.chat_id or "").strip()
        if not cand or not me or cand == me:
            return False
        if str(self.referrer_chat_id or "").strip():
            return False
        self.referrer_chat_id = cand
        return True

    def set_api_key(self, raw_key: str) -> str:
        """Store only SHA-256 hex digest and short display prefix; never store plaintext."""
        cleaned = str(raw_key or "").strip()
        if not cleaned:
            self.api_key_hash = None
            self.api_key_prefix = None
            return ""
        digest = hash_tg_wallet_api_key(cleaned)
        self.api_key_hash = digest
        self.api_key_prefix = cleaned[:12]
        return digest

    def verify_api_key(self, raw_key: str) -> bool:
        """Constant-time verification of raw partner API key against stored SHA-256 hash."""
        stored = str(self.api_key_hash or "").strip().lower()
        cand = hash_tg_wallet_api_key(raw_key)
        if not stored or not cand:
            return False
        return hmac.compare_digest(stored, cand.lower())

    def to_dict(self) -> dict:
        bal = int(self.balance_vnd or 0)
        tot_dep = int(self.total_deposited_vnd or 0)
        ref_earn = int(self.referral_earned_vnd or 0)
        return {
            "id": self.id,
            "chat_id": str(self.chat_id or ""),
            "username": str(self.username or ""),
            "full_name": str(self.full_name or ""),
            "zalo_phone": str(self.zalo_phone or ""),
            "lang": str(self.lang or "vi"),
            "balance_vnd": bal,
            "balance_vnd_formatted": format_currency_vnd(bal),
            "total_deposited_vnd": tot_dep,
            "total_deposited_vnd_formatted": format_currency_vnd(tot_dep),
            "referrer_chat_id": self.referrer_chat_id,
            "referral_earned_vnd": ref_earn,
            "referral_earned_vnd_formatted": format_currency_vnd(ref_earn),
            "has_api_key": bool(self.api_key_hash),
            "api_key_prefix": self.api_key_prefix,
            "is_partner": bool(self.is_partner),
            "partner_discount_pct": float(self.partner_discount_pct or 0.0),
            "is_banned": bool(self.is_banned),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
            "updated_at": format_datetime_vn(self.updated_at) if self.updated_at else None,
            "updated_at_iso": _dt_to_iso(self.updated_at),
        }


def set_telegram_wallet_referrer(db, chat_id: str, referrer_chat_id: str) -> bool:
    """Safely bind referrer_chat_id on an existing TelegramWalletUser without self-referral."""
    me = str(chat_id or "").strip()
    ref = str(referrer_chat_id or "").strip()
    if not me or not ref or me == ref:
        return False
    user = db.query(TelegramWalletUser).filter_by(chat_id=me).first()
    if user is None:
        return False
    return user.bind_referrer(ref)


class TelegramWalletTx(Base):
    """Sổ cái giao dịch ví Telegram Shop (nạp VietQR/USDT, mua hàng, hold/hoàn pre-order, hoa hồng)."""
    __tablename__ = "telegram_wallet_txs"
    __table_args__ = (
        Index("ix_tg_wallet_txs_chat_created", "chat_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    tx_code = Column(String(64), unique=True, index=True, nullable=False)
    chat_id = Column(String(64), index=True, nullable=False)
    tx_type = Column(String(32), index=True, nullable=False)
    amount_vnd = Column(BIGINT_VND, default=0, nullable=False)
    amount_usdt = Column(Float, default=0.0, nullable=False)
    balance_after_vnd = Column(BIGINT_VND, default=0, nullable=False)
    gateway_tx_id = Column(String(128), unique=True, index=True, nullable=True)
    status = Column(String(24), default="pending", index=True, nullable=False)
    note = Column(Text, default="", nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)

    @validates("gateway_tx_id")
    def _normalize_gateway_tx_id(self, key, value):
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    def to_dict(self) -> dict:
        amt = int(self.amount_vnd or 0)
        bal_after = int(self.balance_after_vnd or 0)
        return {
            "id": self.id,
            "tx_code": str(self.tx_code or ""),
            "chat_id": str(self.chat_id or ""),
            "tx_type": str(self.tx_type or ""),
            "amount_vnd": amt,
            "amount_vnd_formatted": format_currency_vnd(amt),
            "amount_usdt": float(self.amount_usdt or 0.0),
            "balance_after_vnd": bal_after,
            "balance_after_vnd_formatted": format_currency_vnd(bal_after),
            "gateway_tx_id": self.gateway_tx_id,
            "status": str(self.status or "pending"),
            "note": str(self.note or ""),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
        }


class DigitalStockCategory(Base):
    """Danh mục sản phẩm số đa ngôn ngữ trong kho tự động Telegram Shop."""
    __tablename__ = "digital_stock_categories"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name_vi = Column(String(120), nullable=False)
    name_en = Column(String(120), default="", nullable=False)
    name_zh = Column(String(120), default="", nullable=False)
    sort_order = Column(Integer, default=0, index=True, nullable=False)
    is_active = Column(Boolean, default=True, index=True, nullable=False)

    def get_name(self, lang: str = "vi") -> str:
        code = str(lang or "vi").strip().lower()
        if code.startswith("en") and str(self.name_en or "").strip():
            return str(self.name_en).strip()
        if code.startswith("zh") and str(self.name_zh or "").strip():
            return str(self.name_zh).strip()
        return str(self.name_vi or self.name_en or self.name_zh or "").strip()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name_vi": str(self.name_vi or ""),
            "name_en": str(self.name_en or ""),
            "name_zh": str(self.name_zh or ""),
            "sort_order": int(self.sort_order or 0),
            "is_active": bool(self.is_active),
        }


class DigitalStockProduct(Base):
    """Sản phẩm tài khoản / key / voucher số bán tự động theo danh mục."""
    __tablename__ = "digital_stock_products"
    __table_args__ = (
        CheckConstraint("price_vnd >= 0", name="ck_digital_stock_products_price_nonneg"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    category_id = Column(Integer, ForeignKey("digital_stock_categories.id"), index=True, nullable=False)
    name_vi = Column(String(160), nullable=False)
    name_en = Column(String(160), default="", nullable=True)
    name_zh = Column(String(160), default="", nullable=True)
    price_vnd = Column(BIGINT_VND, default=0, nullable=False)
    warranty_desc = Column(Text, default="", nullable=True)
    is_active = Column(Boolean, default=True, index=True, nullable=False)
    sort_order = Column(Integer, default=0, index=True, nullable=False)
    premium_service_key = Column(String(64), index=True, nullable=True)

    @validates("premium_service_key")
    def _normalize_premium_service_key(self, key, value):
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    def get_name(self, lang: str = "vi") -> str:
        code = str(lang or "vi").strip().lower()
        if code.startswith("en") and str(self.name_en or "").strip():
            return str(self.name_en).strip()
        if code.startswith("zh") and str(self.name_zh or "").strip():
            return str(self.name_zh).strip()
        return str(self.name_vi or self.name_en or self.name_zh or "").strip()

    def to_dict(self) -> dict:
        price = int(self.price_vnd or 0)
        return {
            "id": self.id,
            "category_id": self.category_id,
            "name_vi": str(self.name_vi or ""),
            "name_en": str(self.name_en or ""),
            "name_zh": str(self.name_zh or ""),
            "price_vnd": price,
            "price_vnd_formatted": format_currency_vnd(price),
            "warranty_desc": str(self.warranty_desc or ""),
            "is_active": bool(self.is_active),
            "sort_order": int(self.sort_order or 0),
            "premium_service_key": self.premium_service_key,
        }


class DigitalStockItem(Base):
    """Từng item tài khoản/key trong kho số — chống nạp trùng theo (product_id, payload_hash) trên dòng available."""
    __tablename__ = "digital_stock_items"
    __table_args__ = (
        Index(
            "uq_digital_stock_items_prod_hash_avail",
            "product_id",
            "payload_hash",
            unique=True,
            sqlite_where=text("status = 'available'"),
            postgresql_where=text("status = 'available'"),
        ),
        Index("ix_digital_stock_items_product_status", "product_id", "status"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, ForeignKey("digital_stock_products.id"), index=True, nullable=False)
    secret_payload = Column(Text, nullable=False)
    acquisition_cost_vnd = Column(BIGINT_VND, nullable=True)
    payload_hash = Column(String(64), index=True, default=_default_stock_payload_hash, nullable=False)
    status = Column(String(24), default="available", index=True, nullable=False)
    order_code = Column(String(64), index=True, nullable=True)
    buyer_chat_id = Column(String(64), index=True, nullable=True)
    sold_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)

    def __init__(self, **kwargs):
        if not kwargs.get("payload_hash") and kwargs.get("secret_payload") is not None:
            kwargs["payload_hash"] = compute_stock_payload_hash(kwargs["secret_payload"])
        super().__init__(**kwargs)

    @validates("order_code", "buyer_chat_id")
    def _normalize_nullable_ids(self, key, value):
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    def to_dict(self, include_secret: bool = False) -> dict:
        out = {
            "id": self.id,
            "product_id": self.product_id,
            "payload_hash": str(self.payload_hash or ""),
            "acquisition_cost_vnd": int(self.acquisition_cost_vnd) if self.acquisition_cost_vnd is not None else None,
            "status": str(self.status or "available"),
            "order_code": self.order_code,
            "buyer_chat_id": self.buyer_chat_id,
            "sold_at": format_datetime_vn(self.sold_at) if self.sold_at else None,
            "sold_at_iso": _dt_to_iso(self.sold_at),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
        }
        if include_secret:
            out["secret_payload"] = str(self.secret_payload or "")
        return out


class DigitalPreOrder(Base):
    """Đơn đặt trước (Pre-order) giữ tiền khi kho tạm hết hàng, tự động trả FIFO khi nhập kho."""
    __tablename__ = "digital_pre_orders"
    __table_args__ = (
        CheckConstraint("quantity >= 1", name="ck_digital_pre_orders_qty_pos"),
        CheckConstraint("unit_price_vnd >= 0", name="ck_digital_pre_orders_unit_price_nonneg"),
        CheckConstraint("total_paid_vnd >= 0", name="ck_digital_pre_orders_total_paid_nonneg"),
        Index("ix_digital_pre_orders_prod_status_created", "product_id", "status", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    preorder_code = Column(String(64), unique=True, index=True, nullable=False)
    chat_id = Column(String(64), index=True, nullable=False)
    product_id = Column(Integer, ForeignKey("digital_stock_products.id"), index=True, nullable=False)
    quantity = Column(Integer, default=1, nullable=False)
    unit_price_vnd = Column(BIGINT_VND, default=0, nullable=False)
    total_paid_vnd = Column(BIGINT_VND, default=0, nullable=False)
    status = Column(String(24), default="preorder_pending", index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)
    fulfilled_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self) -> dict:
        unit_p = int(self.unit_price_vnd or 0)
        tot_p = int(self.total_paid_vnd or 0)
        return {
            "id": self.id,
            "preorder_code": str(self.preorder_code or ""),
            "chat_id": str(self.chat_id or ""),
            "product_id": self.product_id,
            "quantity": int(self.quantity or 1),
            "unit_price_vnd": unit_p,
            "unit_price_vnd_formatted": format_currency_vnd(unit_p),
            "total_paid_vnd": tot_p,
            "total_paid_vnd_formatted": format_currency_vnd(tot_p),
            "status": str(self.status or "preorder_pending"),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
            "fulfilled_at": format_datetime_vn(self.fulfilled_at) if self.fulfilled_at else None,
            "fulfilled_at_iso": _dt_to_iso(self.fulfilled_at),
        }


class MaintenanceAlert(Base):
    """Đăng ký nhận thông báo mở lại khi dịch vụ đang bảo trì (Telegram / Zalo)."""
    __tablename__ = "maintenance_alerts"
    __table_args__ = (
        Index("ix_maintenance_alerts_service_status", "service_key", "status"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    service_key = Column(String(64), index=True, nullable=False)
    target_channel = Column(String(32), default="telegram", nullable=False)
    zalo_phone = Column(String(32), index=True, nullable=True)
    telegram_chat_id = Column(String(64), default="", index=True, nullable=True)
    telegram_username = Column(String(64), nullable=True)
    email = Column(String(255), index=True, nullable=True)
    status = Column(String(24), default="PENDING", index=True, nullable=False)  # PENDING | NOTIFIED | CANCELLED
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)
    notified_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "service_key": str(self.service_key or ""),
            "target_channel": str(self.target_channel or "telegram"),
            "zalo_phone": self.zalo_phone,
            "telegram_chat_id": str(self.telegram_chat_id or ""),
            "telegram_username": self.telegram_username,
            "email": self.email,
            "status": str(self.status or "PENDING"),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
            "notified_at": format_datetime_vn(self.notified_at) if self.notified_at else None,
            "notified_at_iso": _dt_to_iso(self.notified_at),
        }


class PaymentSelfClaim(Base):
    """Khách tự nhận tiền chuyển khoản sai/thiếu nội dung (Self-Claim cho Dòng Tiền Chờ)."""
    __tablename__ = "payment_self_claims"
    __table_args__ = (
        Index("ix_payment_self_claims_status_created", "status", "created_at"),
        Index("ix_payment_self_claims_ft_amount", "bank_ft_code", "claimed_amount"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    claim_code = Column(String(32), unique=True, index=True, nullable=False)
    order_code = Column(String(32), index=True, nullable=True)
    zalo_phone = Column(String(32), index=True, nullable=False)
    claimed_amount = Column(BIGINT_VND, default=0, nullable=False)
    bank_ft_code = Column(String(128), index=True, nullable=False)
    bank_name = Column(String(64), nullable=True)
    transfer_note = Column(String(255), nullable=True)
    receipt_image_data = Column(Text, nullable=True)
    status = Column(String(24), default="PENDING_REVIEW", index=True, nullable=False)  # PENDING_REVIEW | AUTO_MATCHED | APPROVED | REJECTED
    candidate_trans_id = Column(String(128), index=True, nullable=True)
    matched_trans_id = Column(String(128), index=True, nullable=True)
    confidence_score = Column(Integer, default=0, nullable=False)
    admin_note = Column(Text, nullable=True)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    def to_dict(self, include_receipt: bool = False) -> dict:
        amt = int(self.claimed_amount or 0)
        out = {
            "id": self.id,
            "claim_code": str(self.claim_code or ""),
            "order_code": self.order_code,
            "zalo_phone": str(self.zalo_phone or ""),
            "claimed_amount": amt,
            "claimed_amount_formatted": format_currency_vnd(amt),
            "bank_ft_code": str(self.bank_ft_code or ""),
            "bank_name": self.bank_name,
            "transfer_note": self.transfer_note,
            "has_receipt": bool(self.receipt_image_data),
            "status": str(self.status or "PENDING_REVIEW"),
            "candidate_trans_id": self.candidate_trans_id,
            "matched_trans_id": self.matched_trans_id,
            "confidence_score": int(self.confidence_score or 0),
            "admin_note": self.admin_note,
            "created_at": format_datetime_vn(self.created_at) if self.created_at else None,
            "created_at_iso": _dt_to_iso(self.created_at),
            "resolved_at": format_datetime_vn(self.resolved_at) if self.resolved_at else None,
            "resolved_at_iso": _dt_to_iso(self.resolved_at),
        }
        if include_receipt:
            out["receipt_image_data"] = self.receipt_image_data
        return out


class AuthUser(Base):
    """Unified end-user account for Zalo OAuth v4, Telegram Mini App, and Email Magic Link."""
    __tablename__ = "auth_users"
    __table_args__ = (
        UniqueConstraint("provider", "external_id", name="uq_auth_users_provider_ext"),
    )

    id = Column(String(64), primary_key=True)
    provider = Column(String(32), index=True, nullable=False)  # zalo | telegram | email
    external_id = Column(String(128), index=True, nullable=False)
    zalo_id = Column(String(128), unique=True, index=True, nullable=True)
    telegram_id = Column(String(128), unique=True, index=True, nullable=True)
    email = Column(String(255), unique=True, index=True, nullable=True)
    display_name = Column(String(160), default="Khách hàng", nullable=False)
    avatar_url = Column(Text, nullable=True)
    phone = Column(String(32), index=True, nullable=True)
    phone_verified_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)
    last_login_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)

    def to_public_dict(self) -> dict:
        return {
            "id": str(self.id),
            "provider": str(self.provider or ""),
            "display_name": str(self.display_name or "Khách hàng"),
            "avatar_url": str(self.avatar_url or ""),
            "phone": str(self.phone or ""),
            "phone_verified": bool(self.phone_verified_at),
            "created_at": _dt_to_iso(self.created_at),
            "last_login_at": _dt_to_iso(self.last_login_at),
        }


class AuthSession(Base):
    """Single shared session table for Zalo Login (Item C), Email Magic Link, and TMA (Item F)."""
    __tablename__ = "auth_sessions"

    session_hash = Column(String(64), primary_key=True)
    user_id = Column(String(64), index=True, nullable=False)
    provider = Column(String(32), nullable=False)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)
    expires_at = Column(DateTime(timezone=True), index=True, nullable=False)

    revoked_at = Column(DateTime(timezone=True), nullable=True)


class AuthOAuthPkce(Base):
    """Temporary PKCE S256 + state store (TTL 10 minutes, one-time consumption)."""
    __tablename__ = "auth_oauth_pkce"

    state = Column(String(128), primary_key=True)
    code_verifier = Column(String(255), nullable=False)
    next_path = Column(String(255), default="/tai-khoan", nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)
    expires_at = Column(DateTime(timezone=True), index=True, nullable=False)

    consumed_at = Column(DateTime(timezone=True), nullable=True)


class AuthUsedCode(Base):
    """Atomic one-time replay guard for OAuth authorization codes."""
    __tablename__ = "auth_used_codes"

    code_hash = Column(String(64), primary_key=True)
    provider = Column(String(32), nullable=False)
    used_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)


class TelegramAccountLink(Base):
    """Retired: linking now uses AuthLoginChallenge. Kept so existing databases stay valid."""
    __tablename__ = "telegram_account_links"
    token_hash = Column(String(64), primary_key=True)
    user_id = Column(String(64), index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)
    expires_at = Column(DateTime(timezone=True), index=True, nullable=False)
    consumed_at = Column(DateTime(timezone=True), nullable=True)


class TelegramUpdateReceipt(Base):
    """DB-backed at-most-once webhook receipt. Uncertain updates require review, never blind replay."""
    __tablename__ = "telegram_update_receipts"
    bot = Column(String(16), primary_key=True)
    update_id = Column(BIGINT_VND, primary_key=True)
    state = Column(String(16), nullable=False, default="PROCESSING", index=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)


class TelegramAdminIntent(Base):
    """Actor-bound, expiring admin confirmation with encrypted pending payload."""
    __tablename__ = "telegram_admin_intents"
    token_hash = Column(String(64), primary_key=True)
    actor_id = Column(String(64), nullable=False, index=True)
    action_name = Column(String(64), nullable=False)
    payload_cipher = Column(Text, nullable=False)
    state = Column(String(16), nullable=False, default="PENDING", index=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)
    expires_at = Column(DateTime(timezone=True), index=True, nullable=False)
    consumed_at = Column(DateTime(timezone=True), nullable=True)


class TelegramOrderNotification(Base):
    """Durable, deduplicated customer order event delivery (no phone routing)."""
    __tablename__ = "telegram_order_notifications"
    event_id = Column(String(64), primary_key=True)
    order_code = Column(String(64), nullable=False, index=True)
    event_type = Column(String(32), nullable=False)
    chat_id = Column(String(64), nullable=False)
    payload_cipher = Column(Text, nullable=False, default="")
    state = Column(String(16), nullable=False, default="SENDING", index=True)
    attempts = Column(Integer, nullable=False, default=1)
    last_attempt_at = Column(DateTime(timezone=True), nullable=False, default=now_gmt7)
    next_attempt_at = Column(DateTime(timezone=True), nullable=True, index=True)


class AuthLoginChallenge(Base):
    """One browser-bound login or account-link attempt, completed by a one-time code."""
    __tablename__ = "auth_login_challenges"

    challenge_hash = Column(String(64), primary_key=True)
    purpose = Column(String(16), nullable=False)  # login | link
    channel = Column(String(16), nullable=False)  # email | telegram
    user_id = Column(String(64), nullable=True)  # set for "link" only
    email = Column(String(255), index=True, nullable=True)
    telegram_id = Column(String(64), index=True, nullable=True)
    display_name = Column(String(160), nullable=True)
    deeplink_hash = Column(String(64), unique=True, nullable=True)
    code_hash = Column(String(64), nullable=True)
    sends = Column(Integer, default=0, nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    next_path = Column(String(255), default="/tai-khoan", nullable=False)
    created_at = Column(DateTime(timezone=True), index=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True), nullable=True)


class AuthMagicLink(Base):
    """Retired: email login now uses AuthLoginChallenge. Kept so existing databases stay valid."""
    __tablename__ = "auth_magic_links"

    token_hash = Column(String(64), primary_key=True)
    email = Column(String(255), index=True, nullable=False)
    next_path = Column(String(255), default="/tai-khoan", nullable=False)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)
    expires_at = Column(DateTime(timezone=True), index=True, nullable=False)

    consumed_at = Column(DateTime(timezone=True), nullable=True)


class OrderPhotoReview(Base):
    """Verified star rating + compressed photo reviews with moderation (Item E)."""
    __tablename__ = "order_photo_reviews"
    __table_args__ = (
        UniqueConstraint("order_id", "user_id", name="uq_order_photo_reviews_order_user"),
    )

    id = Column(String(64), primary_key=True)
    order_id = Column(String(32), unique=True, index=True, nullable=False)
    user_id = Column(String(64), index=True, nullable=True)
    reviewer_label = Column(String(80), default="Khách DTHub", nullable=False)
    service_type = Column(String(32), default="", nullable=False)
    rating = Column(Integer, nullable=False)
    comment = Column(Text, default="", nullable=False)
    photos_json = Column(Text, default="[]", nullable=False)
    moderation_status = Column(String(24), default="approved", index=True, nullable=False)  # approved | hidden
    created_at = Column(DateTime(timezone=True), default=now_gmt7, index=True, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=now_gmt7, onupdate=now_gmt7, nullable=False)

    def to_public_dict(self) -> dict:
        try:
            photos = json.loads(self.photos_json or "[]")
            if not isinstance(photos, list):
                photos = []
        except Exception:
            photos = []
        oid = str(self.order_id or "")
        masked_oid = (oid[:4] + "***" + oid[-2:]) if len(oid) > 6 else oid
        return {
            "id": str(self.id),
            "order_id_masked": masked_oid,
            "reviewer_label": str(self.reviewer_label or "Khách DTHub"),
            "service_type": str(self.service_type or ""),
            "rating": int(self.rating or 5),
            "comment": str(self.comment or ""),
            "photos": photos[:5],
            "moderation_status": str(self.moderation_status or "approved"),
            "created_at": format_datetime_vn(self.created_at) if self.created_at else "",
        }


class AuthTelegramReplay(Base):
    """24-hour anti-replay table for verified Telegram Mini App initData hashes (Item F3)."""
    __tablename__ = "auth_telegram_replays"

    init_hash = Column(String(64), primary_key=True)
    telegram_id = Column(String(64), index=True, nullable=False)
    used_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)
    expires_at = Column(DateTime(timezone=True), index=True, nullable=False)


class PushSubscription(Base):
    """Web Push subscriptions with unique endpoint index and dead-endpoint cleanup (Item G5 / Feature 81)."""
    __tablename__ = "push_subscriptions"

    endpoint_hash = Column(String(64), primary_key=True)
    endpoint = Column(Text, unique=True, nullable=False)
    p256dh = Column(String(255), nullable=False)
    auth_key = Column(String(255), nullable=False)
    user_id = Column(String(64), index=True, nullable=True)
    order_contact = Column(String(128), index=True, nullable=True)
    order_id = Column(String(32), index=True, nullable=True)
    user_agent = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)
    last_used_at = Column(DateTime(timezone=True), default=now_gmt7, nullable=False)
    last_seen = Column(DateTime(timezone=True), default=now_gmt7, nullable=True)

    @property
    def id(self) -> str:
        return self.endpoint_hash

    @property
    def auth(self) -> str:
        return self.auth_key


def seed_default_digital_stock_categories(session=None, *, db=None) -> int:
    """
    Idempotently seed the 5 default DigitalStockCategory rows ONLY when table is empty.
    Never deletes or alters existing rows if any category already exists.
    """
    passed_session = session if session is not None else db
    owns_session = passed_session is None
    sess = passed_session if passed_session is not None else SessionLocal()
    try:
        has_any = sess.query(DigitalStockCategory.id).first() is not None
        if has_any:
            return 0
        for item in DEFAULT_DIGITAL_STOCK_CATEGORIES:
            sess.add(
                DigitalStockCategory(
                    name_vi=item["name_vi"],
                    name_en=item["name_en"],
                    name_zh=item["name_zh"],
                    sort_order=item["sort_order"],
                    is_active=True,
                )
            )
        sess.flush()
        if owns_session:
            sess.commit()
        return len(DEFAULT_DIGITAL_STOCK_CATEGORIES)
    except Exception:
        if owns_session:
            try:
                sess.rollback()
            except Exception:
                pass
        raise
    finally:
        if owns_session:
            sess.close()


_seed_default_digital_stock_categories = seed_default_digital_stock_categories


# Database Engine Setup (Warm Container Pool for PostgreSQL + Safe SQLite Fallback)
DATABASE_URL = os.environ.get("DATABASE_URL")

_PG_WARM_POOL_CONFIG = {
    "pool_size": 5,
    "max_overflow": 5,
    "pool_recycle": 240,
    "pool_pre_ping": True,
}

_TRANSIENT_DB_ERRORS = (OperationalError, InterfaceError, TimeoutError, OSError)


def _is_disconnected_db_error(exc: Exception) -> bool:
    """Detect dropped/stale PostgreSQL/pg8000 socket errors eligible for 1 safe dispose+reconnect retry."""
    if getattr(exc, "connection_invalidated", False):
        return True
    orig = getattr(exc, "orig", None)
    combined = f"{exc} {orig or ''}".lower()
    return any(
        marker in combined
        for marker in (
            "connection",
            "closed",
            "broken pipe",
            "reset by peer",
            "eof",
            "terminated",
            "server closed",
            "ssl",
            "timeout",
            "interface",
            "network",
            "discarded",
            "cannot operate on a closed",
        )
    )


def _wrap_pg_connection_safe_close(dbapi_connection) -> None:
    """Wrap dbapi_connection.close so dead/timed-out pg8000 sockets never raise InterfaceError/TimeoutError on close."""
    orig_close = getattr(dbapi_connection, "close", None)
    if not callable(orig_close) or getattr(orig_close, "_dth_safe_close", False):
        return

    def _safe_close(*args, **kwargs):
        try:
            return orig_close(*args, **kwargs)
        except Exception as exc:
            cls_name = exc.__class__.__name__
            if isinstance(exc, (InterfaceError, OperationalError, TimeoutError, OSError, BrokenPipeError)) or cls_name in (
                "InterfaceError",
                "OperationalError",
                "DatabaseError",
                "TimeoutError",
            ):
                for attr in ("_sock", "sock", "_usock"):
                    raw_sock = getattr(dbapi_connection, attr, None)
                    if raw_sock is not None and callable(getattr(raw_sock, "close", None)):
                        try:
                            raw_sock.close()
                        except Exception:
                            pass
                return None
            raise

    _safe_close._dth_safe_close = True
    try:
        setattr(dbapi_connection, "close", _safe_close)
    except Exception:
        pass


def _attach_pg_disconnect_listener(pg_engine) -> None:
    """Mark broken pg8000 sockets as disconnected and swallow InterfaceError/TimeoutError on dead socket close."""
    @event.listens_for(pg_engine, "connect")
    def _on_pg_connect(dbapi_connection, _connection_record):
        _wrap_pg_connection_safe_close(dbapi_connection)

    @event.listens_for(pg_engine, "handle_error")
    def _on_pg_error(exception_context):
        exc = exception_context.sqlalchemy_exception or exception_context.original_exception
        if exc is not None and _is_disconnected_db_error(exc):
            exception_context.is_disconnect = True


def _should_use_pg_null_pool(db_url, raw_url: str = "") -> bool:
    """Use NullPool on Serverless Vercel or Neon PgBouncer (-pooler + pg8000) to avoid frozen dead TCP sockets."""
    is_serverless = (
        os.environ.get("VERCEL") == "1"
        or bool(str(os.environ.get("VERCEL_ENV") or "").strip())
        or bool(str(os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or "").strip())
    )
    if is_serverless:
        return True
    driver_low = str(getattr(db_url, "drivername", "") or "").lower()
    host_low = str(getattr(db_url, "host", "") or "").lower()
    raw_low = str(raw_url or "").lower()
    is_pooler = ("-pooler" in host_low) or ("-pooler" in raw_low)
    return bool(is_pooler and "pg8000" in driver_low)


def normalize_postgres_database_url(raw_url: str) -> str:
    url = str(raw_url or "").strip()
    if url.startswith("postgres://"):
        return "postgresql+pg8000://" + url[len("postgres://"):]
    if url.startswith("postgresql+psycopg2://"):
        return "postgresql+pg8000://" + url[len("postgresql+psycopg2://"):]
    if url.startswith("postgresql+psycopg://"):
        return "postgresql+pg8000://" + url[len("postgresql+psycopg://"):]
    if url.startswith("postgresql://") and "+" not in url.split("://", 1)[0]:
        return "postgresql+pg8000://" + url[len("postgresql://"):]
    return url


def build_db_engine(raw_database_url=None):
    """Build SQLAlchemy engine: NullPool on Serverless/pg8000-pooler, QueuePool(5+5) locally, or safe SQLite."""
    raw = str(raw_database_url or "").strip()
    if raw:
        normalized = normalize_postgres_database_url(raw)
        db_url = make_url(normalized)
        if db_url.drivername.startswith("sqlite"):
            return create_engine(
                db_url,
                connect_args={"check_same_thread": False, "timeout": 30},
                pool_pre_ping=True,
            )

        connect_args = {}
        query = dict(db_url.query)
        sslmode = query.pop("sslmode", None)
        query.pop("channel_binding", None)
        db_url = db_url.set(query=query)
        if sslmode is not None:
            sslmode = str(sslmode).lower()
            if sslmode in ("require", "verify-ca", "verify-full"):
                import ssl
                connect_args["ssl_context"] = ssl.create_default_context()
            elif sslmode != "disable":
                raise ValueError(f"Unsupported PostgreSQL sslmode for pg8000: {sslmode}")

        if _should_use_pg_null_pool(db_url, normalized):
            pg_engine = create_engine(
                db_url,
                poolclass=NullPool,
                connect_args=connect_args,
            )
        else:
            # Local warm QueuePool with pre_ping=True and 240s recycle to drop dead idle TLS sockets cleanly.
            pg_engine = create_engine(
                db_url,
                poolclass=QueuePool,
                pool_size=_PG_WARM_POOL_CONFIG["pool_size"],
                max_overflow=_PG_WARM_POOL_CONFIG["max_overflow"],
                pool_recycle=_PG_WARM_POOL_CONFIG["pool_recycle"],
                pool_pre_ping=_PG_WARM_POOL_CONFIG["pool_pre_ping"],
                connect_args=connect_args,
            )
        _attach_pg_disconnect_listener(pg_engine)
        return pg_engine

    # SQLite local & Vercel fallback
    base_dir = os.path.dirname(os.path.abspath(__file__))
    is_vercel = os.environ.get("VERCEL") == "1"
    if is_vercel:
        logging.warning(
            "[DATABASE WARNING] Running on Serverless/Vercel with SQLite fallback (/tmp/dth_services.db). "
            "Data will be ephemeral across function cold starts! Please configure DATABASE_URL (PostgreSQL) for persistent production storage."
        )
    db_path = "/tmp/dth_services.db" if is_vercel else os.path.join(base_dir, "dth_services.db")
    return create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
        pool_pre_ping=True,
    )


if DATABASE_URL:
    DATABASE_URL = normalize_postgres_database_url(DATABASE_URL)

engine = build_db_engine(DATABASE_URL)

SessionLocal = scoped_session(
    sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine)
)

_DEFAULT_ENGINE = engine
_DEFAULT_SESSION_LOCAL = SessionLocal


@event.listens_for(Session, "after_flush")
def _dth_after_flush_order_push(session, flush_context):
    try:
        from services.order_push_hook import collect_completed_orders_on_flush
        collect_completed_orders_on_flush(session, Order)
    except Exception:
        pass


@event.listens_for(Session, "after_rollback")
def _dth_after_rollback_order_push(session):
    try:
        from services.order_push_hook import clear_pending_completed_orders
        clear_pending_completed_orders(session)
    except Exception:
        pass


@event.listens_for(Session, "after_commit")
def _dth_after_commit_order_push(session):
    try:
        from services.order_push_hook import dispatch_completed_orders_on_commit
        dispatch_completed_orders_on_commit(session)
    except Exception:
        pass


@event.listens_for(Session, "after_flush")
def _dth_after_flush_lumi(session, flush_context):
    _call_lumi_hook("collect", session)


@event.listens_for(Session, "after_rollback")
def _dth_after_rollback_lumi(session):
    _call_lumi_hook("forget", session)


@event.listens_for(Session, "after_commit")
def _dth_after_commit_lumi(session):
    _call_lumi_hook("act", session)


def _call_lumi_hook(name: str, session) -> None:
    """The pet follows orders and accounts. It must never be able to break them."""
    try:
        from services.lumi import hooks
        getattr(hooks, name)(session)
    except Exception:
        logging.getLogger("dth.lumi.hooks").exception("lumi_hook_failed what=%s", name)


def dispose_stale_engine(target_engine=None) -> None:
    """Safely dispose stale pooled connections and clear thread-local scoped session."""
    eng = target_engine or engine
    try:
        SessionLocal.remove()
    except Exception:
        pass
    try:
        eng.dispose()
    except Exception:
        pass


def run_with_db_retry(fn, *, target_engine=None):
    """Execute a DB operation with 1 safe dispose+reconnect retry on OperationalError/InterfaceError."""
    try:
        return fn()
    except _TRANSIENT_DB_ERRORS as exc:
        if not _is_disconnected_db_error(exc):
            raise
        _db_logger.warning(
            "[DB Retry] Idle/stale DB connection error (%s); disposing pool and retrying once.",
            exc,
        )
        dispose_stale_engine(target_engine)
        return fn()


def link_telegram_chat_to_order(order_code, chat_id, conn=None):
    """Attach a Telegram chat to one order or every child in a cart batch (SQLAlchemy, SQLite ? & Postgres %s)."""
    code = str(order_code or "").strip().lstrip("#").upper()
    telegram_chat_id = str(chat_id or "").strip()
    if not code or not telegram_chat_id:
        return []

    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        if _is_sa_session(db):
            from sqlalchemy import func
            if code.startswith("CART"):
                orders = (
                    db.query(Order)
                    .filter(func.upper(Order.batch_code) == code)
                    .order_by(Order.created_at.asc(), Order.order_id.asc())
                    .all()
                )
            else:
                order = db.query(Order).filter(func.upper(Order.order_id) == code).first()
                orders = [order] if order else []

            if not orders:
                return []

            for order in orders:
                order.telegram_chat_id = telegram_chat_id
            db.commit()

            return [
                {
                    "order_id": order.order_id,
                    "service_type": order.service_type,
                    "status": order.status,
                    "quantity": int(order.quantity or 0),
                    "delivered": int(order.delivered or 0),
                }
                for order in orders
            ]

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            if code.startswith("CART"):
                cur.execute(
                    f"SELECT order_id, service_type, status, quantity, delivered FROM orders "
                    f"WHERE UPPER(batch_code) = {ph} ORDER BY created_at ASC, order_id ASC",
                    (code,),
                )
            else:
                cur.execute(
                    f"SELECT order_id, service_type, status, quantity, delivered FROM orders "
                    f"WHERE UPPER(order_id) = {ph} LIMIT 1",
                    (code,),
                )
            rows = cur.fetchall() or []
            if not rows:
                return []

            if code.startswith("CART"):
                cur.execute(
                    f"UPDATE orders SET telegram_chat_id = {ph} WHERE UPPER(batch_code) = {ph}",
                    (telegram_chat_id, code),
                )
            else:
                cur.execute(
                    f"UPDATE orders SET telegram_chat_id = {ph} WHERE UPPER(order_id) = {ph}",
                    (telegram_chat_id, code),
                )
            db.commit()

            return [
                {
                    "order_id": _row_val(r, 0, "order_id"),
                    "service_type": _row_val(r, 1, "service_type"),
                    "status": _row_val(r, 2, "status"),
                    "quantity": int(_row_val(r, 3, "quantity") or 0),
                    "delivered": int(_row_val(r, 4, "delivered") or 0),
                }
                for r in rows
            ]
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_session:
            db.close()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Danh sách mã giao dịch vĩnh cửu chống trùng lặp khi Vercel cold-start hoặc DB reset
KNOWN_PROCESSED_TRANSACTIONS = {
    "261104002753031", # Đơn CS8IMCWT (Gói 1k2 Lượt SSS - Zalo 0343817944) - Khóa vĩnh viễn
    "261103005554547", # Đơn LKG2BZMH (@dal.207)
    "261103005550313", # Đơn LK46K80R (@amoam)
    "261104000081012",
    "261103005585923",
    "261103005578035",
    "261103005073065",
    "261103004810842",
    "261103004715978",
    "261103003584912",
    "261103000897524",
    "261102005755411",
    "261102005747615",
    "261102005681550",
    "261102005625975",
    "261102005625719",
    "261102005617044",
    "261102005615867",
    "261102005596666",
    "261102005574710",
    "261102005308498",
    "261102004776378",
    "261102004456952",
    "261102004442095",
    "261102003749080",
    "261102003730227",
    "261102000097048",
    "261101004657072",
    "261101004653662",
    "261101004492728",
    "261101004476012"
}

def is_transaction_processed(trans_id: str) -> bool:
    """
    Kiểm tra Idempotency tuyệt đối trước khi xử lý:
    1. Kiểm tra bộ nhớ KNOWN_PROCESSED_TRANSACTIONS.
    2. Kiểm tra Database (bảng processed_transactions có ràng buộc UNIQUE).
    3. Kiểm tra file backup bank_cache.json (/tmp và local).
    """
    if not trans_id:
        return False
    t_clean = str(trans_id).strip()
    if not t_clean:
        return False

    if t_clean in KNOWN_PROCESSED_TRANSACTIONS:
        return True

    # 1. Kiểm tra Database
    db = SessionLocal.session_factory()
    try:
        exists = db.query(ProcessedTransaction.transaction_id).filter_by(transaction_id=t_clean).first()
        if exists:
            KNOWN_PROCESSED_TRANSACTIONS.add(t_clean)
            return True
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()

    # 2. Kiểm tra bank_cache.json
    base_dir = os.path.dirname(os.path.abspath(__file__))
    for cache_p in [
        os.path.join(base_dir, "bank_cache.json"),
        "/tmp/bank_cache.json" if os.environ.get("VERCEL") == "1" else None
    ]:
        if cache_p and os.path.exists(cache_p):
            try:
                with open(cache_p, "r", encoding="utf-8") as f:
                    cdata = json.load(f)
                    if t_clean in cdata.get("processed_trans", []):
                        KNOWN_PROCESSED_TRANSACTIONS.add(t_clean)
                        return True
            except Exception:
                pass

    return False

def record_processed_transaction(
    trans_id: str,
    amount: int = 0,
    description: str = "",
    bank_name: str = "",
    matched_order_id: str = "",
    processed_at=None,
    *,
    db=None,
) -> bool:
    """
    Ghi nhận nguyên tử (insert-only) transaction_id vào Database (chống 1-trả-N / replay).
    Khi truyền db, chỉ claim trong transaction của caller; không commit hay ghi cache trước khi nghiệp vụ hoàn tất.
    Trả về True CHỈ KHI chèn mới thành công; trả về False nếu transaction_id đã tồn tại (IntegrityError) hoặc lỗi.
    """
    if not trans_id:
        return False
    t_clean = str(trans_id).strip()
    if not t_clean:
        return False

    resolved_ts = None
    if processed_at is not None:
        if isinstance(processed_at, datetime):
            resolved_ts = (
                processed_at.astimezone(VN_TZ)
                if processed_at.tzinfo is not None
                else processed_at.replace(tzinfo=VN_TZ)
            )
        else:
            resolved_ts = _parse_dt_vn(processed_at)
    if resolved_ts is None:
        resolved_ts = now_gmt7()

    # Reconciliation owns its SQL transaction. A claim is only durable together
    # with the corresponding order, wallet ledger or unmatched inbox row.
    if db is not None:
        dialect = db.get_bind().dialect.name
        if dialect == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        elif dialect == "sqlite":
            from sqlalchemy.dialects.sqlite import insert
        else:
            raise RuntimeError("Unsupported bank reconciliation database")
        result = db.execute(
            insert(ProcessedTransaction.__table__).values(
                transaction_id=t_clean,
                amount=int(amount or 0),
                description=str(description or "")[:500],
                bank_name=str(bank_name or "BVBank - ZaloPay")[:128],
                matched_order_id=str(matched_order_id or "")[:32],
                processed_at=resolved_ts,
            ).on_conflict_do_nothing(index_elements=["transaction_id"])
        )
        return result.rowcount == 1

    # Compatibility for existing explicitly stand-alone callers.
    # 1. Atomic INSERT vào Database (KHÔNG dùng db.merge() để tránh ghi đè / lặp giao dịch)
    db = SessionLocal.session_factory()
    try:
        pt = ProcessedTransaction(
            transaction_id=t_clean,
            amount=int(amount or 0),
            description=str(description or "")[:500],
            bank_name=str(bank_name or "BVBank - ZaloPay (99ZP24261M43061759)")[:128],
            matched_order_id=str(matched_order_id or "")[:32],
            processed_at=resolved_ts,
        )
        db.add(pt)
        db.commit()
    except IntegrityError:
        db.rollback()
        KNOWN_PROCESSED_TRANSACTIONS.add(t_clean)
        return False
    except Exception as e:
        db.rollback()
        _db_logger.warning("[record_processed_transaction error] tx=%s: %s", t_clean, e)
        return False
    finally:
        db.close()

    KNOWN_PROCESSED_TRANSACTIONS.add(t_clean)

    # 2. Lưu ngay vào bank_cache.json để chống mất khi serverless cold-start
    base_dir = os.path.dirname(os.path.abspath(__file__))
    for cache_p in [
        os.path.join(base_dir, "bank_cache.json"),
        "/tmp/bank_cache.json" if os.environ.get("VERCEL") == "1" else None
    ]:
        if cache_p and os.path.exists(cache_p):
            try:
                with open(cache_p, "r", encoding="utf-8") as f:
                    cdata = json.load(f)
                plist = cdata.get("processed_trans", [])
                if t_clean not in plist:
                    plist.append(t_clean)
                    cdata["processed_trans"] = plist[-500:]
                    with open(cache_p, "w", encoding="utf-8") as f:
                        json.dump(cdata, f, indent=2, ensure_ascii=False)
            except Exception:
                pass

    return True


def claim_order_for_dispatch(
    order_id: str,
    stale_seconds: int = 180,
    allowed_statuses=("PAID", "FAILED", "MANUAL_REVIEW"),
    db=None,
) -> bool:
    """
    Atomic SQL compare-and-swap lock chuyển đơn sang trạng thái DISPATCHING.
    Đồng thời cho phép giải cứu đơn bị kẹt DISPATCHING quá `stale_seconds` giây (mặc định 180s).
    Trả về True chỉ khi giành được quyền đẩy đơn duy nhất (rowcount == 1).
    """
    oid = str(order_id or "").strip().upper()
    if not oid:
        return False
    from sqlalchemy import and_, or_
    owns_db = db is None
    sess = SessionLocal.session_factory() if owns_db else db
    try:
        now_dt = now_gmt7()
        stale_cutoff = now_dt - timedelta(seconds=max(30, int(stale_seconds or 180)))
        allowed_tuple = tuple(str(s).strip().upper() for s in (allowed_statuses or ("PAID", "FAILED", "MANUAL_REVIEW")))
        updated = (
            sess.query(Order)
            .filter(
                Order.order_id == oid,
                or_(
                    Order.status.in_(allowed_tuple),
                    and_(
                        Order.status == "DISPATCHING",
                        or_(Order.updated_at.is_(None), Order.updated_at < stale_cutoff),
                    ),
                ),
            )
            .update(
                {"status": "DISPATCHING", "updated_at": now_dt},
                synchronize_session=False,
            )
        )
        if owns_db:
            sess.commit()
        else:
            sess.flush()
        return int(updated or 0) == 1
    except Exception as exc:
        if owns_db:
            try:
                sess.rollback()
            except Exception:
                pass
        _db_logger.warning("[claim_order_for_dispatch error] oid=%s: %s", oid, exc)
        return False
    finally:
        if owns_db:
            sess.close()


def cleanup_or_sync_cart_batch(db, batch_code: str) -> bool:
    """
    Đồng bộ hoặc dọn dẹp CartBatch khi đơn con thay đổi/bị xóa:
    - Nếu không còn bất kỳ đơn con nào trong DB -> XÓA luôn bản ghi CartBatch mồ côi.
    - Nếu vẫn còn đơn con -> cập nhật item_count, items_json và status tổng hợp.
    """
    bcode = str(batch_code or "").strip().upper()
    if not bcode or not hasattr(Order, "batch_code"):
        return False
    owns_db = db is None
    sess = SessionLocal() if owns_db else db
    try:
        children = (
            sess.query(Order)
            .filter(or_(Order.batch_code == bcode, Order.order_id.like(f"{bcode}-%")))
            .order_by(Order.order_id.asc())
            .all()
        )
        cb = sess.get(CartBatch, bcode)
        if not children:
            if cb is not None:
                sess.delete(cb)
                sess.commit()
            return True
        if cb is not None:
            agg = compute_batch_aggregate_status(children)
            cb.item_count = len(children)
            cb.status = agg
            cb.total_amount = sum(int(o.amount or 0) for o in children)
            cb.amount_formatted = format_currency_vnd(cb.total_amount)
            cb.items_json = json.dumps(
                [
                    {
                        "order_id": o.order_id,
                        "service_type": o.service_type,
                        "package_id": o.package_id,
                        "package_type": o.package_type,
                        "package_name": o.package_name,
                        "quantity": int(o.quantity or 1),
                        "item_amount": int(o.get_extra("item_amount") or o.amount or 0),
                        "amount": int(o.amount or 0),
                        "amount_formatted": o.amount_formatted or format_currency_vnd(int(o.amount or 0)),
                        "status": o.status,
                        "target": o.uid or o.username or o.code or o.link or o.target or "",
                    }
                    for o in children
                ],
                ensure_ascii=False,
            )
            sess.commit()
        return True
    except Exception as exc:
        try:
            sess.rollback()
        except Exception:
            pass
        _db_logger.warning("[cleanup_or_sync_cart_batch warning] %s: %s", bcode, exc)
        return False
    finally:
        if owns_db:
            sess.close()


def cleanup_order_dependents(db, order_codes, batch_codes=None) -> dict:
    """
    Delete orphan GiftLink & PayForMeLink rows associated with deleted `order_codes`,
    and delete any CartBatch (plus its PayForMeLink) that no longer has remaining child Orders.
    Uses caller's transaction (`flush()`) when `db` is passed; commits only when `db` is None.
    """
    cleaned_orders = [str(c or "").strip() for c in (order_codes or []) if str(c or "").strip()]
    cleaned_batches = {str(b or "").strip().upper() for b in (batch_codes or []) if str(b or "").strip()}
    for oc in cleaned_orders:
        up = oc.upper()
        if up.startswith(("CART", "BATCH")) and "-" in up:
            cleaned_batches.add(up.split("-", 1)[0])
        elif up.startswith(("CART", "BATCH")):
            cleaned_batches.add(up)

    result = {"gift_links_deleted": 0, "pay_for_me_deleted": 0, "cart_batches_deleted": 0}
    if not cleaned_orders and not cleaned_batches:
        return result

    owns_db = db is None
    sess = SessionLocal() if owns_db else db
    try:
        if cleaned_orders:
            result["gift_links_deleted"] = int(
                sess.query(GiftLink)
                .filter(GiftLink.order_code.in_(cleaned_orders))
                .delete(synchronize_session=False)
                or 0
            )
            result["pay_for_me_deleted"] = int(
                sess.query(PayForMeLink)
                .filter(PayForMeLink.order_code.in_(cleaned_orders))
                .delete(synchronize_session=False)
                or 0
            )
        for bcode in sorted(cleaned_batches):
            remaining = (
                sess.query(Order.order_id)
                .filter(or_(Order.batch_code == bcode, Order.order_id.like(f"{bcode}-%")))
                .first()
            )
            if remaining is None:
                deleted_cb = int(
                    sess.query(CartBatch)
                    .filter(CartBatch.batch_code == bcode)
                    .delete(synchronize_session=False)
                    or 0
                )
                result["cart_batches_deleted"] += deleted_cb
                result["pay_for_me_deleted"] += int(
                    sess.query(PayForMeLink)
                    .filter(PayForMeLink.order_code == bcode)
                    .delete(synchronize_session=False)
                    or 0
                )
        if owns_db:
            sess.commit()
        else:
            sess.flush()
        return result
    except Exception:
        try:
            sess.rollback()
        except Exception:
            pass
        raise
    finally:
        if owns_db:
            sess.close()


def _is_concurrent_ddl_error(exc: Exception) -> bool:
    """Detect benign PostgreSQL/SQLite concurrent cold-start DDL race errors (42P07 / 23505)."""
    msg = str(exc or "").lower()
    return any(
        token in msg
        for token in (
            "already exists",
            "42p07",
            "pg_type_typname_nsp_index",
            "23505",
            "duplicate key",
            "duplicate column",
            "duplicate table",
            "duplicate object",
        )
    )


def _format_migration_sql(sql: str, is_postgres: bool) -> str:
    """Make ALTER TABLE migrations idempotent with ADD COLUMN IF NOT EXISTS on PostgreSQL."""
    if not is_postgres:
        return sql
    out = re.sub(
        r"(?i)^(ALTER\s+TABLE\s+\S+\s+ADD\s+COLUMN)\s+(?!IF\s+NOT\s+EXISTS\b)",
        r"\1 IF NOT EXISTS ",
        sql.strip(),
    )
    out = re.sub(r"(?i)\bBOOLEAN\s+DEFAULT\s+0\b", "BOOLEAN DEFAULT FALSE", out)
    out = re.sub(r"(?i)\bBOOLEAN\s+DEFAULT\s+1\b", "BOOLEAN DEFAULT TRUE", out)
    return out


def _safe_migrate_sql(conn, sql, is_postgres: bool = False):
    """Run DDL safely across SQLite and Postgres, rolling back on error to keep conn healthy."""
    stmt = _format_migration_sql(sql, is_postgres=is_postgres)
    try:
        conn.execute(text(stmt))
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass


HOT_INDEX_STATEMENTS = (
    "CREATE INDEX IF NOT EXISTS ix_orders_created_at ON orders (created_at)",
    "CREATE INDEX IF NOT EXISTS ix_orders_status ON orders (status)",
    "CREATE INDEX IF NOT EXISTS ix_orders_status_created_at ON orders (status, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS ix_orders_zalo ON orders (zalo)",
    "CREATE INDEX IF NOT EXISTS ix_unmatched_transactions_status ON unmatched_transactions (status)",
    "CREATE INDEX IF NOT EXISTS ix_daily_traffic_stats_date ON daily_traffic_stats (stat_date)",
    "CREATE INDEX IF NOT EXISTS ix_services_config_is_active ON services_config (is_active)",
    "CREATE INDEX IF NOT EXISTS ix_service_bundles_is_active ON service_bundles (is_active)",
)


def ensure_hot_indexes(conn, is_postgres: bool = False) -> None:
    """Create idempotent hot-path query indexes across PostgreSQL & SQLite."""
    for idx_sql in HOT_INDEX_STATEMENTS:
        _safe_migrate_sql(conn, idx_sql, is_postgres=is_postgres)

    try:
        has_page_visits = False
        if is_postgres:
            has_page_visits = bool(
                conn.execute(text("SELECT to_regclass('public.page_visits')")).scalar()
            )
        else:
            has_page_visits = bool(
                conn.execute(
                    text("SELECT name FROM sqlite_master WHERE type='table' AND name='page_visits'")
                ).scalar()
            )
        if has_page_visits:
            _safe_migrate_sql(
                conn,
                "CREATE INDEX IF NOT EXISTS ix_page_visits_created_at ON page_visits (created_at)",
                is_postgres=is_postgres,
            )
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass


def _ensure_schema_columns(conn, is_postgres: bool = False) -> None:
    """Idempotently ensure newly added columns exist on SQLite (PRAGMA) and PostgreSQL (IF NOT EXISTS)."""
    amt_def = "BIGINT" if is_postgres else "INTEGER"
    ts_def = "TIMESTAMPTZ" if is_postgres else "TIMESTAMP"
    bool_true = "TRUE" if is_postgres else "1"
    bool_false = "FALSE" if is_postgres else "0"

    table_col_migrations = {
        "gift_links": [
            ("card_theme", "VARCHAR(32) NOT NULL DEFAULT 'birthday'"),
            ("music_box_enabled", f"BOOLEAN NOT NULL DEFAULT {bool_true}"),
            ("riddle_question", "VARCHAR(200) NOT NULL DEFAULT ''"),
            ("riddle_answer_hash", "VARCHAR(128) NOT NULL DEFAULT ''"),
            ("unlock_at", ts_def),
        ],
        "telegram_wallet_users": [
            ("chat_id", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ("username", "VARCHAR(128) DEFAULT ''"),
            ("full_name", "VARCHAR(255) DEFAULT ''"),
            ("zalo_phone", "VARCHAR(32) DEFAULT ''"),
            ("lang", "VARCHAR(8) NOT NULL DEFAULT 'vi'"),
            ("balance_vnd", f"{amt_def} NOT NULL DEFAULT 0"),
            ("total_deposited_vnd", f"{amt_def} NOT NULL DEFAULT 0"),
            ("referrer_chat_id", "VARCHAR(64)"),
            ("referral_earned_vnd", f"{amt_def} NOT NULL DEFAULT 0"),
            ("api_key_hash", "VARCHAR(64)"),
            ("api_key_prefix", "VARCHAR(24)"),
            ("is_partner", f"BOOLEAN NOT NULL DEFAULT {bool_false}"),
            ("partner_discount_pct", "FLOAT NOT NULL DEFAULT 0.0"),
            ("is_banned", f"BOOLEAN NOT NULL DEFAULT {bool_false}"),
            ("created_at", ts_def),
            ("updated_at", ts_def),
        ],
        "telegram_wallet_txs": [
            ("tx_code", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ("chat_id", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ("tx_type", "VARCHAR(32) NOT NULL DEFAULT ''"),
            ("amount_vnd", f"{amt_def} NOT NULL DEFAULT 0"),
            ("amount_usdt", "FLOAT NOT NULL DEFAULT 0.0"),
            ("balance_after_vnd", f"{amt_def} NOT NULL DEFAULT 0"),
            ("gateway_tx_id", "VARCHAR(128)"),
            ("status", "VARCHAR(24) NOT NULL DEFAULT 'pending'"),
            ("note", "TEXT DEFAULT ''"),
            ("created_at", ts_def),
        ],
        "digital_stock_categories": [
            ("name_vi", "VARCHAR(120) NOT NULL DEFAULT ''"),
            ("name_en", "VARCHAR(120) NOT NULL DEFAULT ''"),
            ("name_zh", "VARCHAR(120) NOT NULL DEFAULT ''"),
            ("sort_order", "INTEGER NOT NULL DEFAULT 0"),
            ("is_active", f"BOOLEAN NOT NULL DEFAULT {bool_true}"),
        ],
        "digital_stock_products": [
            ("category_id", "INTEGER NOT NULL DEFAULT 0"),
            ("name_vi", "VARCHAR(160) NOT NULL DEFAULT ''"),
            ("name_en", "VARCHAR(160) DEFAULT ''"),
            ("name_zh", "VARCHAR(160) DEFAULT ''"),
            ("price_vnd", f"{amt_def} NOT NULL DEFAULT 0"),
            ("warranty_desc", "TEXT DEFAULT ''"),
            ("is_active", f"BOOLEAN NOT NULL DEFAULT {bool_true}"),
            ("sort_order", "INTEGER NOT NULL DEFAULT 0"),
            ("premium_service_key", "VARCHAR(64)"),
        ],
        "digital_stock_items": [
            ("product_id", "INTEGER NOT NULL DEFAULT 0"),
            ("secret_payload", "TEXT NOT NULL DEFAULT ''"),
            ("acquisition_cost_vnd", amt_def),
            ("payload_hash", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ("status", "VARCHAR(24) NOT NULL DEFAULT 'available'"),
            ("order_code", "VARCHAR(64)"),
            ("buyer_chat_id", "VARCHAR(64)"),
            ("sold_at", ts_def),
            ("created_at", ts_def),
        ],
        "digital_pre_orders": [
            ("preorder_code", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ("chat_id", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ("product_id", "INTEGER NOT NULL DEFAULT 0"),
            ("quantity", "INTEGER NOT NULL DEFAULT 1"),
            ("unit_price_vnd", f"{amt_def} NOT NULL DEFAULT 0"),
            ("total_paid_vnd", f"{amt_def} NOT NULL DEFAULT 0"),
            ("status", "VARCHAR(24) NOT NULL DEFAULT 'preorder_pending'"),
            ("created_at", ts_def),
            ("fulfilled_at", ts_def),
        ],
        "orders": [
            ("start_count", f"{amt_def}"),
        ],
        "unmatched_transactions": [
            ("reason_code", "VARCHAR(48)"),
            ("mismatch_reason", "TEXT"),
        ],
        "maintenance_alerts": [
            ("service_key", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ("target_channel", "VARCHAR(32) NOT NULL DEFAULT 'telegram'"),
            ("zalo_phone", "VARCHAR(32)"),
            ("telegram_chat_id", "VARCHAR(64) DEFAULT ''"),
            ("telegram_username", "VARCHAR(64)"),
            ("email", "VARCHAR(255)"),
            ("status", "VARCHAR(24) NOT NULL DEFAULT 'PENDING'"),
            ("created_at", ts_def),
            ("notified_at", ts_def),
        ],
    }

    for tbl, col_defs in table_col_migrations.items():
        if is_postgres:
            for col_name, col_type in col_defs:
                alter_sql = f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS {col_name} {col_type}"
                _safe_migrate_sql(conn, alter_sql, is_postgres=True)
        else:
            existing_cols = set()
            try:
                pragma_rows = conn.execute(text(f"PRAGMA table_info({tbl})")).fetchall()
                existing_cols = {
                    str(row[1]).strip().lower() for row in pragma_rows if len(row) > 1
                }
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                existing_cols = set()
            if not existing_cols:
                continue
            for col_name, col_type in col_defs:
                if col_name.lower() not in existing_cols:
                    alter_sql = f"ALTER TABLE {tbl} ADD COLUMN {col_name} {col_type}"
                    _safe_migrate_sql(conn, alter_sql, is_postgres=False)

    if is_postgres:
        _safe_migrate_sql(conn, "ALTER TABLE orders ALTER COLUMN start_count TYPE BIGINT", is_postgres=True)
        _safe_migrate_sql(conn, "ALTER TABLE orders ALTER COLUMN start_count DROP DEFAULT", is_postgres=True)


_ensure_schema_migrations = _ensure_schema_columns


def init_db(force: bool = False):
    """
    Cold-start-safe DB initialization optimized for Vercel Hobby Fluid CPU.
    - Guarded by process-level _DB_INITIALIZED + engine identity + threading.Lock().
    - Unless `force=True` or `FORCE_DB_MIGRATE=1`:
      * PostgreSQL fast-path: 1 ultra-light O(1) SQL check via `to_regclass('public.user_bio_pages')`
        and `to_regclass('public.abuse_signal_logs')` — if present, skips ALL create_all/ALTER TABLE/inspect/seeding.
      * SQLite fast-path: 1 lightweight `dth_schema_meta` version check.
    - On PostgreSQL full migration, acquires non-blocking pg_try_advisory_lock(882062026) on a dedicated
      connection so concurrent Vercel Serverless cold starts NEVER race on create_all().
    - Gracefully catches 42P07 / 23505 (already exists / pg_type_typname_nsp_index).
    """
    global _DB_INITIALIZED, _DB_INITIALIZED_ENGINE_ID
    env_force = str(os.environ.get("FORCE_DB_MIGRATE") or "").strip().lower() in ("1", "true", "yes")
    effective_force = bool(force or env_force)
    cur_eng_id = id(engine)
    if _DB_INITIALIZED and not effective_force and _DB_INITIALIZED_ENGINE_ID == cur_eng_id:
        return

    with _DB_INIT_LOCK:
        cur_eng_id = id(engine)
        if _DB_INITIALIZED and not effective_force and _DB_INITIALIZED_ENGINE_ID == cur_eng_id:
            return

        is_postgres = engine.dialect.name in ("postgresql", "postgres")

        # Ultra-light cold-start schema check BEFORE allocating any DDL strings or running ALTER TABLE loops
        if not effective_force:
            fast_conn = None
            try:
                fast_conn = engine.connect()
                if is_postgres:
                    tables_ready = bool(
                        fast_conn.execute(
                            text(
                                "SELECT "
                                "to_regclass('public.user_bio_pages') IS NOT NULL "
                                "AND to_regclass('public.abuse_signal_logs') IS NOT NULL "
                                "AND to_regclass('public.telegram_wallet_users') IS NOT NULL "
                                "AND to_regclass('public.telegram_wallet_txs') IS NOT NULL "
                                "AND to_regclass('public.digital_stock_categories') IS NOT NULL "
                                "AND to_regclass('public.digital_stock_products') IS NOT NULL "
                                "AND to_regclass('public.digital_stock_items') IS NOT NULL "
                                "AND to_regclass('public.digital_pre_orders') IS NOT NULL "
                                "AND to_regclass('public.maintenance_alerts') IS NOT NULL "
                                "AND to_regclass('public.auth_users') IS NOT NULL "
                                "AND to_regclass('public.auth_sessions') IS NOT NULL "
                                "AND to_regclass('public.auth_oauth_pkce') IS NOT NULL "
                                "AND to_regclass('public.auth_used_codes') IS NOT NULL "
                                "AND to_regclass('public.auth_magic_links') IS NOT NULL "
                                "AND to_regclass('public.auth_login_challenges') IS NOT NULL "
                                "AND to_regclass('public.payment_self_claims') IS NOT NULL "
                                "AND EXISTS ("
                                "  SELECT 1 FROM dth_schema_meta "
                                "  WHERE meta_key = 'schema_version' AND meta_value = :ver"
                                ")"
                            ),
                            {"ver": CURRENT_SCHEMA_VERSION},
                        ).scalar()
                    )
                    if tables_ready:
                        _DB_INITIALIZED = True
                        _DB_INITIALIZED_ENGINE_ID = cur_eng_id
                        return
                else:
                    existing_ver = fast_conn.execute(
                        text("SELECT meta_value FROM dth_schema_meta WHERE meta_key = 'schema_version'")
                    ).scalar()
                    if str(existing_ver or "") == CURRENT_SCHEMA_VERSION:
                        _DB_INITIALIZED = True
                        _DB_INITIALIZED_ENGINE_ID = cur_eng_id
                        return
            except Exception:
                if fast_conn is not None:
                    try:
                        fast_conn.rollback()
                    except Exception:
                        pass
            finally:
                if fast_conn is not None:
                    try:
                        fast_conn.close()
                    except Exception:
                        pass

        dth_schema_meta_ddl = (
            "CREATE TABLE IF NOT EXISTS dth_schema_meta ("
            "meta_key VARCHAR(64) PRIMARY KEY, "
            "meta_value VARCHAR(128) NOT NULL, "
            "updated_at TIMESTAMPTZ)"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS dth_schema_meta ("
            "meta_key VARCHAR(64) PRIMARY KEY, "
            "meta_value VARCHAR(128) NOT NULL, "
            "updated_at TIMESTAMP)"
        )
        seo_articles_ddl = (
            "CREATE TABLE IF NOT EXISTS seo_articles ("
            "id SERIAL PRIMARY KEY, "
            "slug VARCHAR(140) NOT NULL UNIQUE, "
            "category VARCHAR(32) NOT NULL DEFAULT 'mxh', "
            "primary_keyword VARCHAR(200) NOT NULL DEFAULT '', "
            "meta_title VARCHAR(255) NOT NULL, "
            "meta_description VARCHAR(320) NOT NULL DEFAULT '', "
            "h1_title VARCHAR(255) NOT NULL, "
            "content_html TEXT NOT NULL DEFAULT '', "
            "faqs_json TEXT NOT NULL DEFAULT '[]', "
            "cta_label VARCHAR(160) NOT NULL DEFAULT 'Đặt Đơn Ngay', "
            "cta_url VARCHAR(255) NOT NULL DEFAULT '/?tab=mxh', "
            "is_published BOOLEAN NOT NULL DEFAULT TRUE, "
            "views_count INTEGER NOT NULL DEFAULT 0, "
            "created_at TIMESTAMPTZ, "
            "updated_at TIMESTAMPTZ)"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS seo_articles ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "slug VARCHAR(140) NOT NULL UNIQUE, "
            "category VARCHAR(32) NOT NULL DEFAULT 'mxh', "
            "primary_keyword VARCHAR(200) NOT NULL DEFAULT '', "
            "meta_title VARCHAR(255) NOT NULL, "
            "meta_description VARCHAR(320) NOT NULL DEFAULT '', "
            "h1_title VARCHAR(255) NOT NULL, "
            "content_html TEXT NOT NULL DEFAULT '', "
            "faqs_json TEXT NOT NULL DEFAULT '[]', "
            "cta_label VARCHAR(160) NOT NULL DEFAULT 'Đặt Đơn Ngay', "
            "cta_url VARCHAR(255) NOT NULL DEFAULT '/?tab=mxh', "
            "is_published BOOLEAN NOT NULL DEFAULT 1, "
            "views_count INTEGER NOT NULL DEFAULT 0, "
            "created_at TIMESTAMP, "
            "updated_at TIMESTAMP)"
        )
        gift_code_target_locks_ddl = (
            "CREATE TABLE IF NOT EXISTS gift_code_target_locks ("
            "id SERIAL PRIMARY KEY, "
            "gift_code_id INTEGER NOT NULL, "
            "target_key VARCHAR(255) NOT NULL, "
            "redemption_id INTEGER, "
            "created_at TIMESTAMPTZ, "
            "CONSTRAINT uq_gift_code_target_lock UNIQUE (gift_code_id, target_key))"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS gift_code_target_locks ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "gift_code_id INTEGER NOT NULL, "
            "target_key VARCHAR(255) NOT NULL, "
            "redemption_id INTEGER, "
            "created_at TIMESTAMP, "
            "CONSTRAINT uq_gift_code_target_lock UNIQUE (gift_code_id, target_key))"
        )
        firewall_rules_ddl = (
            "CREATE TABLE IF NOT EXISTS firewall_rules ("
            "id SERIAL PRIMARY KEY, "
            "rule_type VARCHAR(24) NOT NULL, "
            "value VARCHAR(255) NOT NULL, "
            "reason TEXT NOT NULL DEFAULT '', "
            "expires_at TIMESTAMPTZ, "
            "is_active BOOLEAN NOT NULL DEFAULT TRUE, "
            "created_at TIMESTAMPTZ)"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS firewall_rules ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "rule_type VARCHAR(24) NOT NULL, "
            "value VARCHAR(255) NOT NULL, "
            "reason TEXT NOT NULL DEFAULT '', "
            "expires_at TIMESTAMP, "
            "is_active BOOLEAN NOT NULL DEFAULT 1, "
            "created_at TIMESTAMP)"
        )
        service_bundles_ddl = (
            "CREATE TABLE IF NOT EXISTS service_bundles ("
            "id SERIAL PRIMARY KEY, "
            "slug VARCHAR(80) NOT NULL UNIQUE, "
            "title VARCHAR(160) NOT NULL, "
            "description TEXT NOT NULL DEFAULT '', "
            "items_json TEXT NOT NULL DEFAULT '[]', "
            "promo_price INTEGER NOT NULL DEFAULT 0, "
            "original_price INTEGER NOT NULL DEFAULT 0, "
            "is_active BOOLEAN NOT NULL DEFAULT TRUE, "
            "sort_order INTEGER NOT NULL DEFAULT 0, "
            "created_at TIMESTAMPTZ, "
            "updated_at TIMESTAMPTZ)"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS service_bundles ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "slug VARCHAR(80) NOT NULL UNIQUE, "
            "title VARCHAR(160) NOT NULL, "
            "description TEXT NOT NULL DEFAULT '', "
            "items_json TEXT NOT NULL DEFAULT '[]', "
            "promo_price INTEGER NOT NULL DEFAULT 0, "
            "original_price INTEGER NOT NULL DEFAULT 0, "
            "is_active BOOLEAN NOT NULL DEFAULT 1, "
            "sort_order INTEGER NOT NULL DEFAULT 0, "
            "created_at TIMESTAMP, "
            "updated_at TIMESTAMP)"
        )
        bundle_order_maps_ddl = (
            "CREATE TABLE IF NOT EXISTS bundle_order_maps ("
            "id SERIAL PRIMARY KEY, "
            "bundle_id INTEGER, "
            "bundle_slug VARCHAR(80), "
            "parent_order_code VARCHAR(64) NOT NULL, "
            "child_order_code VARCHAR(64) NOT NULL UNIQUE, "
            "service_type VARCHAR(32) NOT NULL DEFAULT '', "
            "status VARCHAR(32) NOT NULL DEFAULT 'PENDING', "
            "created_at TIMESTAMPTZ)"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS bundle_order_maps ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "bundle_id INTEGER, "
            "bundle_slug VARCHAR(80), "
            "parent_order_code VARCHAR(64) NOT NULL, "
            "child_order_code VARCHAR(64) NOT NULL UNIQUE, "
            "service_type VARCHAR(32) NOT NULL DEFAULT '', "
            "status VARCHAR(32) NOT NULL DEFAULT 'PENDING', "
            "created_at TIMESTAMP)"
        )
        pay_for_me_links_ddl = (
            "CREATE TABLE IF NOT EXISTS pay_for_me_links ("
            "id SERIAL PRIMARY KEY, "
            "token VARCHAR(64) NOT NULL UNIQUE, "
            "order_code VARCHAR(64) NOT NULL, "
            "is_cart BOOLEAN NOT NULL DEFAULT FALSE, "
            "sender_alias VARCHAR(80) NOT NULL DEFAULT '', "
            "message TEXT NOT NULL DEFAULT '', "
            "expires_at TIMESTAMPTZ, "
            "created_at TIMESTAMPTZ)"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS pay_for_me_links ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "token VARCHAR(64) NOT NULL UNIQUE, "
            "order_code VARCHAR(64) NOT NULL, "
            "is_cart BOOLEAN NOT NULL DEFAULT 0, "
            "sender_alias VARCHAR(80) NOT NULL DEFAULT '', "
            "message TEXT NOT NULL DEFAULT '', "
            "expires_at TIMESTAMP, "
            "created_at TIMESTAMP)"
        )
        user_bio_pages_ddl = (
            "CREATE TABLE IF NOT EXISTS user_bio_pages ("
            "id SERIAL PRIMARY KEY, "
            "username VARCHAR(32) NOT NULL UNIQUE, "
            "display_name VARCHAR(80) NOT NULL DEFAULT '', "
            "bio_text TEXT NOT NULL DEFAULT '', "
            "avatar_url VARCHAR(512) NOT NULL DEFAULT '', "
            "theme VARCHAR(32) NOT NULL DEFAULT 'liquid_aurora', "
            "links_json TEXT NOT NULL DEFAULT '[]', "
            "lq_uid VARCHAR(32) NOT NULL DEFAULT '', "
            "vietqr_json TEXT NOT NULL DEFAULT '{}', "
            "pin_hash VARCHAR(160) NOT NULL, "
            "views_count INTEGER NOT NULL DEFAULT 0, "
            "creator_ip VARCHAR(64) NOT NULL DEFAULT '', "
            "is_active BOOLEAN NOT NULL DEFAULT TRUE, "
            "created_at TIMESTAMPTZ, "
            "updated_at TIMESTAMPTZ)"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS user_bio_pages ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "username VARCHAR(32) NOT NULL UNIQUE, "
            "display_name VARCHAR(80) NOT NULL DEFAULT '', "
            "bio_text TEXT NOT NULL DEFAULT '', "
            "avatar_url VARCHAR(512) NOT NULL DEFAULT '', "
            "theme VARCHAR(32) NOT NULL DEFAULT 'liquid_aurora', "
            "links_json TEXT NOT NULL DEFAULT '[]', "
            "lq_uid VARCHAR(32) NOT NULL DEFAULT '', "
            "vietqr_json TEXT NOT NULL DEFAULT '{}', "
            "pin_hash VARCHAR(160) NOT NULL, "
            "views_count INTEGER NOT NULL DEFAULT 0, "
            "creator_ip VARCHAR(64) NOT NULL DEFAULT '', "
            "is_active BOOLEAN NOT NULL DEFAULT 1, "
            "created_at TIMESTAMP, "
            "updated_at TIMESTAMP)"
        )
        telegram_customer_sessions_ddl = (
            "CREATE TABLE IF NOT EXISTS telegram_customer_sessions ("
            "id SERIAL PRIMARY KEY, "
            "chat_id VARCHAR(64) NOT NULL UNIQUE, "
            "state VARCHAR(48) NOT NULL DEFAULT 'IDLE', "
            "draft_json TEXT NOT NULL DEFAULT '{}', "
            "zalo_phone VARCHAR(32) NOT NULL DEFAULT '', "
            "updated_at TIMESTAMPTZ)"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS telegram_customer_sessions ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "chat_id VARCHAR(64) NOT NULL UNIQUE, "
            "state VARCHAR(48) NOT NULL DEFAULT 'IDLE', "
            "draft_json TEXT NOT NULL DEFAULT '{}', "
            "zalo_phone VARCHAR(32) NOT NULL DEFAULT '', "
            "updated_at TIMESTAMP)"
        )
        telegram_subscribers_ddl = (
            "CREATE TABLE IF NOT EXISTS telegram_subscribers ("
            "id SERIAL PRIMARY KEY, "
            "chat_id VARCHAR(64) NOT NULL UNIQUE, "
            "username VARCHAR(80) NOT NULL DEFAULT '', "
            "first_name VARCHAR(120) NOT NULL DEFAULT '', "
            "zalo_phone VARCHAR(32) NOT NULL DEFAULT '', "
            "is_subscribed BOOLEAN NOT NULL DEFAULT TRUE, "
            "is_blocked BOOLEAN NOT NULL DEFAULT FALSE, "
            "created_at TIMESTAMPTZ, "
            "last_active_at TIMESTAMPTZ)"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS telegram_subscribers ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "chat_id VARCHAR(64) NOT NULL UNIQUE, "
            "username VARCHAR(80) NOT NULL DEFAULT '', "
            "first_name VARCHAR(120) NOT NULL DEFAULT '', "
            "zalo_phone VARCHAR(32) NOT NULL DEFAULT '', "
            "is_subscribed BOOLEAN NOT NULL DEFAULT 1, "
            "is_blocked BOOLEAN NOT NULL DEFAULT 0, "
            "created_at TIMESTAMP, "
            "last_active_at TIMESTAMP)"
        )
        telegram_broadcast_campaigns_ddl = (
            "CREATE TABLE IF NOT EXISTS telegram_broadcast_campaigns ("
            "id SERIAL PRIMARY KEY, "
            "title VARCHAR(160) NOT NULL DEFAULT '', "
            "message_html TEXT NOT NULL DEFAULT '', "
            "photo_url VARCHAR(512) NOT NULL DEFAULT '', "
            "cta_label VARCHAR(80) NOT NULL DEFAULT '', "
            "cta_url VARCHAR(512) NOT NULL DEFAULT '', "
            "target_segment VARCHAR(40) NOT NULL DEFAULT 'all_active', "
            "total_targets INTEGER NOT NULL DEFAULT 0, "
            "sent_count INTEGER NOT NULL DEFAULT 0, "
            "failed_count INTEGER NOT NULL DEFAULT 0, "
            "blocked_count INTEGER NOT NULL DEFAULT 0, "
            "status VARCHAR(32) NOT NULL DEFAULT 'DRAFT', "
            "created_by VARCHAR(64) NOT NULL DEFAULT '', "
            "created_at TIMESTAMPTZ, "
            "completed_at TIMESTAMPTZ)"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS telegram_broadcast_campaigns ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "title VARCHAR(160) NOT NULL DEFAULT '', "
            "message_html TEXT NOT NULL DEFAULT '', "
            "photo_url VARCHAR(512) NOT NULL DEFAULT '', "
            "cta_label VARCHAR(80) NOT NULL DEFAULT '', "
            "cta_url VARCHAR(512) NOT NULL DEFAULT '', "
            "target_segment VARCHAR(40) NOT NULL DEFAULT 'all_active', "
            "total_targets INTEGER NOT NULL DEFAULT 0, "
            "sent_count INTEGER NOT NULL DEFAULT 0, "
            "failed_count INTEGER NOT NULL DEFAULT 0, "
            "blocked_count INTEGER NOT NULL DEFAULT 0, "
            "status VARCHAR(32) NOT NULL DEFAULT 'DRAFT', "
            "created_by VARCHAR(64) NOT NULL DEFAULT '', "
            "created_at TIMESTAMP, "
            "completed_at TIMESTAMP)"
        )
        telegram_broadcast_logs_ddl = (
            "CREATE TABLE IF NOT EXISTS telegram_broadcast_logs ("
            "id SERIAL PRIMARY KEY, "
            "campaign_id INTEGER NOT NULL, "
            "chat_id VARCHAR(64) NOT NULL, "
            "status VARCHAR(32) NOT NULL DEFAULT 'SENT', "
            "error_message TEXT NOT NULL DEFAULT '', "
            "sent_at TIMESTAMPTZ, "
            "CONSTRAINT uq_tg_broadcast_campaign_chat UNIQUE (campaign_id, chat_id))"
            if is_postgres
            else
            "CREATE TABLE IF NOT EXISTS telegram_broadcast_logs ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "campaign_id INTEGER NOT NULL, "
            "chat_id VARCHAR(64) NOT NULL, "
            "status VARCHAR(32) NOT NULL DEFAULT 'SENT', "
            "error_message TEXT NOT NULL DEFAULT '', "
            "sent_at TIMESTAMP, "
            "CONSTRAINT uq_tg_broadcast_campaign_chat UNIQUE (campaign_id, chat_id))"
        )
        pk_def = "SERIAL PRIMARY KEY" if is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        amt_def = "BIGINT" if is_postgres else "INTEGER"
        ts_def = "TIMESTAMPTZ" if is_postgres else "TIMESTAMP"
        bool_true = "TRUE" if is_postgres else "1"
        bool_false = "FALSE" if is_postgres else "0"
        verified_reviews_ddl = (
            f"CREATE TABLE IF NOT EXISTS verified_reviews ("
            f"id {pk_def}, order_code VARCHAR(64) NOT NULL UNIQUE, "
            f"service_name VARCHAR(200) NOT NULL DEFAULT '', rating INTEGER NOT NULL DEFAULT 5, "
            f"comment TEXT NOT NULL DEFAULT '', masked_buyer VARCHAR(80) NOT NULL DEFAULT '', "
            f"is_approved BOOLEAN NOT NULL DEFAULT {bool_true}, created_at {ts_def})"
        )
        support_tickets_ddl = (
            f"CREATE TABLE IF NOT EXISTS support_tickets ("
            f"id {pk_def}, ticket_code VARCHAR(32) NOT NULL UNIQUE, "
            f"source VARCHAR(24) NOT NULL DEFAULT 'web', telegram_chat_id VARCHAR(64) NOT NULL DEFAULT '', "
            f"zalo_phone VARCHAR(32) NOT NULL DEFAULT '', order_code VARCHAR(64) NOT NULL DEFAULT '', "
            f"subject VARCHAR(200) NOT NULL DEFAULT '', status VARCHAR(24) NOT NULL DEFAULT 'OPEN', "
            f"created_at {ts_def}, updated_at {ts_def})"
        )
        support_messages_ddl = (
            f"CREATE TABLE IF NOT EXISTS support_messages ("
            f"id {pk_def}, ticket_id INTEGER NOT NULL, "
            f"sender VARCHAR(24) NOT NULL DEFAULT 'customer', body TEXT NOT NULL DEFAULT '', "
            f"created_at {ts_def})"
        )
        pool_pots_ddl = (
            f"CREATE TABLE IF NOT EXISTS pool_pots ("
            f"id {pk_def}, token VARCHAR(64) NOT NULL UNIQUE, pay_code VARCHAR(32) NOT NULL UNIQUE, "
            f"title VARCHAR(180) NOT NULL DEFAULT '', service_type VARCHAR(32) NOT NULL DEFAULT 'hotlike', "
            f"package_id VARCHAR(80) NOT NULL DEFAULT '', package_name VARCHAR(220) NOT NULL DEFAULT '', "
            f"target_value TEXT NOT NULL DEFAULT '', creator_phone VARCHAR(32) NOT NULL DEFAULT '', "
            f"goal_amount INTEGER NOT NULL DEFAULT 0, current_amount INTEGER NOT NULL DEFAULT 0, "
            f"status VARCHAR(24) NOT NULL DEFAULT 'COLLECTING', "
            f"triggered_order_code VARCHAR(64) NOT NULL DEFAULT '', created_at {ts_def})"
        )
        pool_contributions_ddl = (
            f"CREATE TABLE IF NOT EXISTS pool_contributions ("
            f"id {pk_def}, pot_id INTEGER NOT NULL, "
            f"contributor_name VARCHAR(120) NOT NULL DEFAULT 'Bạn ẩn danh', "
            f"message VARCHAR(240) NOT NULL DEFAULT '', amount INTEGER NOT NULL DEFAULT 0, "
            f"bank_tx_id VARCHAR(128) NOT NULL UNIQUE, created_at {ts_def})"
        )
        abuse_signal_logs_ddl = (
            f"CREATE TABLE IF NOT EXISTS abuse_signal_logs ("
            f"id {pk_def}, signal_type VARCHAR(48) NOT NULL, "
            f"ip_address VARCHAR(64) NOT NULL DEFAULT '', phone VARCHAR(32) NOT NULL DEFAULT '', "
            f"detail TEXT NOT NULL DEFAULT '', blocked BOOLEAN NOT NULL DEFAULT {bool_false}, "
            f"created_at {ts_def})"
        )
        telegram_wallet_users_ddl = (
            f"CREATE TABLE IF NOT EXISTS telegram_wallet_users ("
            f"id {pk_def}, "
            f"chat_id VARCHAR(64) NOT NULL UNIQUE, "
            f"username VARCHAR(128) DEFAULT '', "
            f"full_name VARCHAR(255) DEFAULT '', "
            f"zalo_phone VARCHAR(32) DEFAULT '', "
            f"lang VARCHAR(8) NOT NULL DEFAULT 'vi', "
            f"balance_vnd {amt_def} NOT NULL DEFAULT 0, "
            f"total_deposited_vnd {amt_def} NOT NULL DEFAULT 0, "
            f"referrer_chat_id VARCHAR(64), "
            f"referral_earned_vnd {amt_def} NOT NULL DEFAULT 0, "
            f"api_key_hash VARCHAR(64) UNIQUE, "
            f"api_key_prefix VARCHAR(24), "
            f"is_partner BOOLEAN NOT NULL DEFAULT {bool_false}, "
            f"partner_discount_pct FLOAT NOT NULL DEFAULT 0.0, "
            f"is_banned BOOLEAN NOT NULL DEFAULT {bool_false}, "
            f"created_at {ts_def}, "
            f"updated_at {ts_def}, "
            f"CONSTRAINT ck_tg_wallet_users_balance_nonneg CHECK (balance_vnd >= 0), "
            f"CONSTRAINT ck_tg_wallet_users_no_self_ref CHECK (referrer_chat_id IS NULL OR referrer_chat_id <> chat_id))"
        )
        telegram_wallet_txs_ddl = (
            f"CREATE TABLE IF NOT EXISTS telegram_wallet_txs ("
            f"id {pk_def}, "
            f"tx_code VARCHAR(64) NOT NULL UNIQUE, "
            f"chat_id VARCHAR(64) NOT NULL, "
            f"tx_type VARCHAR(32) NOT NULL, "
            f"amount_vnd {amt_def} NOT NULL DEFAULT 0, "
            f"amount_usdt FLOAT NOT NULL DEFAULT 0.0, "
            f"balance_after_vnd {amt_def} NOT NULL DEFAULT 0, "
            f"gateway_tx_id VARCHAR(128) UNIQUE, "
            f"status VARCHAR(24) NOT NULL DEFAULT 'pending', "
            f"note TEXT DEFAULT '', "
            f"created_at {ts_def})"
        )
        digital_stock_categories_ddl = (
            f"CREATE TABLE IF NOT EXISTS digital_stock_categories ("
            f"id {pk_def}, "
            f"name_vi VARCHAR(120) NOT NULL, "
            f"name_en VARCHAR(120) NOT NULL DEFAULT '', "
            f"name_zh VARCHAR(120) NOT NULL DEFAULT '', "
            f"sort_order INTEGER NOT NULL DEFAULT 0, "
            f"is_active BOOLEAN NOT NULL DEFAULT {bool_true})"
        )
        digital_stock_products_ddl = (
            f"CREATE TABLE IF NOT EXISTS digital_stock_products ("
            f"id {pk_def}, "
            f"category_id INTEGER NOT NULL REFERENCES digital_stock_categories(id), "
            f"name_vi VARCHAR(160) NOT NULL, "
            f"name_en VARCHAR(160) DEFAULT '', "
            f"name_zh VARCHAR(160) DEFAULT '', "
            f"price_vnd {amt_def} NOT NULL DEFAULT 0, "
            f"warranty_desc TEXT DEFAULT '', "
            f"is_active BOOLEAN NOT NULL DEFAULT {bool_true}, "
            f"sort_order INTEGER NOT NULL DEFAULT 0, "
            f"premium_service_key VARCHAR(64), "
            f"CONSTRAINT ck_digital_stock_products_price_nonneg CHECK (price_vnd >= 0))"
        )
        digital_stock_items_ddl = (
            f"CREATE TABLE IF NOT EXISTS digital_stock_items ("
            f"id {pk_def}, "
            f"product_id INTEGER NOT NULL REFERENCES digital_stock_products(id), "
            f"secret_payload TEXT NOT NULL, "
            f"acquisition_cost_vnd {amt_def}, "
            f"payload_hash VARCHAR(64) NOT NULL, "
            f"status VARCHAR(24) NOT NULL DEFAULT 'available', "
            f"order_code VARCHAR(64), "
            f"buyer_chat_id VARCHAR(64), "
            f"sold_at {ts_def}, "
            f"created_at {ts_def})"
        )
        digital_pre_orders_ddl = (
            f"CREATE TABLE IF NOT EXISTS digital_pre_orders ("
            f"id {pk_def}, "
            f"preorder_code VARCHAR(64) NOT NULL UNIQUE, "
            f"chat_id VARCHAR(64) NOT NULL, "
            f"product_id INTEGER NOT NULL REFERENCES digital_stock_products(id), "
            f"quantity INTEGER NOT NULL DEFAULT 1, "
            f"unit_price_vnd {amt_def} NOT NULL DEFAULT 0, "
            f"total_paid_vnd {amt_def} NOT NULL DEFAULT 0, "
            f"status VARCHAR(24) NOT NULL DEFAULT 'preorder_pending', "
            f"created_at {ts_def}, "
            f"fulfilled_at {ts_def}, "
            f"CONSTRAINT ck_digital_pre_orders_qty_pos CHECK (quantity >= 1), "
            f"CONSTRAINT ck_digital_pre_orders_unit_price_nonneg CHECK (unit_price_vnd >= 0), "
            f"CONSTRAINT ck_digital_pre_orders_total_paid_nonneg CHECK (total_paid_vnd >= 0))"
        )
        maintenance_alerts_ddl = (
            f"CREATE TABLE IF NOT EXISTS maintenance_alerts ("
            f"id {pk_def}, "
            f"service_key VARCHAR(64) NOT NULL, "
            f"target_channel VARCHAR(32) NOT NULL DEFAULT 'telegram', "
            f"zalo_phone VARCHAR(32), "
            f"telegram_chat_id VARCHAR(64) DEFAULT '', "
            f"telegram_username VARCHAR(64), "
            f"status VARCHAR(24) NOT NULL DEFAULT 'PENDING', "
            f"created_at {ts_def}, "
            f"notified_at {ts_def})"
        )
        migrations = [
            verified_reviews_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_verified_reviews_order_code ON verified_reviews (order_code)",
            "CREATE INDEX IF NOT EXISTS ix_verified_reviews_is_approved ON verified_reviews (is_approved)",
            support_tickets_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_support_tickets_ticket_code ON support_tickets (ticket_code)",
            "CREATE INDEX IF NOT EXISTS ix_support_tickets_status ON support_tickets (status)",
            "CREATE INDEX IF NOT EXISTS ix_support_tickets_zalo_phone ON support_tickets (zalo_phone)",
            "CREATE INDEX IF NOT EXISTS ix_support_tickets_telegram_chat_id ON support_tickets (telegram_chat_id)",
            support_messages_ddl,
            "CREATE INDEX IF NOT EXISTS ix_support_messages_ticket_id ON support_messages (ticket_id)",
            pool_pots_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_pool_pots_token ON pool_pots (token)",
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_pool_pots_pay_code ON pool_pots (pay_code)",
            "CREATE INDEX IF NOT EXISTS ix_pool_pots_status ON pool_pots (status)",
            pool_contributions_ddl,
            "CREATE INDEX IF NOT EXISTS ix_pool_contributions_pot_id ON pool_contributions (pot_id)",
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_pool_contributions_bank_tx_id ON pool_contributions (bank_tx_id)",
            abuse_signal_logs_ddl,
            "CREATE INDEX IF NOT EXISTS ix_abuse_signal_logs_signal_type ON abuse_signal_logs (signal_type)",
            "CREATE INDEX IF NOT EXISTS ix_abuse_signal_logs_ip_address ON abuse_signal_logs (ip_address)",
            "CREATE INDEX IF NOT EXISTS ix_abuse_signal_logs_created_at ON abuse_signal_logs (created_at)",
            seo_articles_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_seo_articles_slug ON seo_articles (slug)",
            "CREATE INDEX IF NOT EXISTS ix_seo_articles_category ON seo_articles (category)",
            "CREATE INDEX IF NOT EXISTS ix_seo_articles_is_published ON seo_articles (is_published)",
            gift_code_target_locks_ddl,
            "CREATE INDEX IF NOT EXISTS ix_gift_code_target_locks_gift_code_id ON gift_code_target_locks (gift_code_id)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_gift_code_target_lock_idx ON gift_code_target_locks (gift_code_id, target_key)",
            firewall_rules_ddl,
            "CREATE INDEX IF NOT EXISTS ix_firewall_rules_rule_type ON firewall_rules (rule_type)",
            "CREATE INDEX IF NOT EXISTS ix_firewall_rules_value ON firewall_rules (value)",
            "CREATE INDEX IF NOT EXISTS ix_firewall_rules_is_active ON firewall_rules (is_active)",
            "CREATE INDEX IF NOT EXISTS ix_firewall_type_val_active ON firewall_rules (rule_type, value, is_active)",
            service_bundles_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_service_bundles_slug ON service_bundles (slug)",
            "CREATE INDEX IF NOT EXISTS ix_service_bundles_is_active ON service_bundles (is_active)",
            bundle_order_maps_ddl,
            "CREATE INDEX IF NOT EXISTS ix_bundle_order_maps_bundle_id ON bundle_order_maps (bundle_id)",
            "CREATE INDEX IF NOT EXISTS ix_bundle_order_maps_parent_order_code ON bundle_order_maps (parent_order_code)",
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_bundle_order_maps_child_order_code ON bundle_order_maps (child_order_code)",
            "CREATE INDEX IF NOT EXISTS ix_bundle_order_maps_status ON bundle_order_maps (status)",
            pay_for_me_links_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_pay_for_me_links_token ON pay_for_me_links (token)",
            "CREATE INDEX IF NOT EXISTS ix_pay_for_me_links_order_code ON pay_for_me_links (order_code)",
            user_bio_pages_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_user_bio_pages_username ON user_bio_pages (username)",
            "CREATE INDEX IF NOT EXISTS ix_user_bio_pages_creator_ip ON user_bio_pages (creator_ip)",
            "CREATE INDEX IF NOT EXISTS ix_user_bio_pages_is_active ON user_bio_pages (is_active)",
            telegram_customer_sessions_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_telegram_customer_sessions_chat_id ON telegram_customer_sessions (chat_id)",
            telegram_subscribers_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_telegram_subscribers_chat_id ON telegram_subscribers (chat_id)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_subscribers_zalo_phone ON telegram_subscribers (zalo_phone)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_subscribers_is_subscribed ON telegram_subscribers (is_subscribed)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_subscribers_is_blocked ON telegram_subscribers (is_blocked)",
            telegram_broadcast_campaigns_ddl,
            "CREATE INDEX IF NOT EXISTS ix_telegram_broadcast_campaigns_status ON telegram_broadcast_campaigns (status)",
            telegram_broadcast_logs_ddl,
            "CREATE INDEX IF NOT EXISTS ix_telegram_broadcast_logs_campaign_id ON telegram_broadcast_logs (campaign_id)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_broadcast_logs_chat_id ON telegram_broadcast_logs (chat_id)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_tg_broadcast_campaign_chat_idx ON telegram_broadcast_logs (campaign_id, chat_id)",
            telegram_wallet_users_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_telegram_wallet_users_chat_id ON telegram_wallet_users (chat_id)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_wallet_users_zalo_phone ON telegram_wallet_users (zalo_phone)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_wallet_users_referrer_chat_id ON telegram_wallet_users (referrer_chat_id)",
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_telegram_wallet_users_api_key_hash ON telegram_wallet_users (api_key_hash)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_wallet_users_is_partner ON telegram_wallet_users (is_partner)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_wallet_users_is_banned ON telegram_wallet_users (is_banned)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_wallet_users_created_at ON telegram_wallet_users (created_at)",
            telegram_wallet_txs_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_telegram_wallet_txs_tx_code ON telegram_wallet_txs (tx_code)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_wallet_txs_chat_id ON telegram_wallet_txs (chat_id)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_wallet_txs_tx_type ON telegram_wallet_txs (tx_type)",
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_telegram_wallet_txs_gateway_tx_id ON telegram_wallet_txs (gateway_tx_id)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_wallet_txs_status ON telegram_wallet_txs (status)",
            "CREATE INDEX IF NOT EXISTS ix_telegram_wallet_txs_created_at ON telegram_wallet_txs (created_at)",
            "CREATE INDEX IF NOT EXISTS ix_tg_wallet_txs_chat_created ON telegram_wallet_txs (chat_id, created_at)",
            digital_stock_categories_ddl,
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_categories_sort_order ON digital_stock_categories (sort_order)",
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_categories_is_active ON digital_stock_categories (is_active)",
            digital_stock_products_ddl,
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_products_category_id ON digital_stock_products (category_id)",
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_products_is_active ON digital_stock_products (is_active)",
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_products_sort_order ON digital_stock_products (sort_order)",
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_products_premium_service_key ON digital_stock_products (premium_service_key)",
            digital_stock_items_ddl,
            *(
                ["ALTER TABLE digital_stock_items DROP CONSTRAINT IF EXISTS uq_digital_stock_items_prod_hash"]
                if is_postgres
                else []
            ),
            "DROP INDEX IF EXISTS uq_digital_stock_items_prod_hash_idx",
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_items_product_id ON digital_stock_items (product_id)",
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_items_payload_hash ON digital_stock_items (payload_hash)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_digital_stock_items_prod_hash_avail ON digital_stock_items (product_id, payload_hash) WHERE status = 'available'",
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_items_status ON digital_stock_items (status)",
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_items_order_code ON digital_stock_items (order_code)",
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_items_buyer_chat_id ON digital_stock_items (buyer_chat_id)",
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_items_created_at ON digital_stock_items (created_at)",
            "CREATE INDEX IF NOT EXISTS ix_digital_stock_items_product_status ON digital_stock_items (product_id, status)",
            digital_pre_orders_ddl,
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_digital_pre_orders_preorder_code ON digital_pre_orders (preorder_code)",
            "CREATE INDEX IF NOT EXISTS ix_digital_pre_orders_chat_id ON digital_pre_orders (chat_id)",
            "CREATE INDEX IF NOT EXISTS ix_digital_pre_orders_product_id ON digital_pre_orders (product_id)",
            "CREATE INDEX IF NOT EXISTS ix_digital_pre_orders_status ON digital_pre_orders (status)",
            "CREATE INDEX IF NOT EXISTS ix_digital_pre_orders_created_at ON digital_pre_orders (created_at)",
            "CREATE INDEX IF NOT EXISTS ix_digital_pre_orders_prod_status_created ON digital_pre_orders (product_id, status, created_at)",
            maintenance_alerts_ddl,
            "CREATE INDEX IF NOT EXISTS ix_maintenance_alerts_service_key ON maintenance_alerts (service_key)",
            "CREATE INDEX IF NOT EXISTS ix_maintenance_alerts_zalo_phone ON maintenance_alerts (zalo_phone)",
            "CREATE INDEX IF NOT EXISTS ix_maintenance_alerts_telegram_chat_id ON maintenance_alerts (telegram_chat_id)",
            "CREATE INDEX IF NOT EXISTS ix_maintenance_alerts_status ON maintenance_alerts (status)",
            "CREATE INDEX IF NOT EXISTS ix_maintenance_alerts_created_at ON maintenance_alerts (created_at)",
            "CREATE INDEX IF NOT EXISTS ix_maintenance_alerts_service_status ON maintenance_alerts (service_key, status)",
            "ALTER TABLE services_config ADD COLUMN reopen_at TIMESTAMP",
            f"ALTER TABLE orders ADD COLUMN start_count {amt_def}",
            "ALTER TABLE orders ADD COLUMN partner_order_id VARCHAR(64)",
            "ALTER TABLE orders ADD COLUMN idempotency_key VARCHAR(64)",
            "ALTER TABLE orders ADD COLUMN expires_at TIMESTAMP",
            "ALTER TABLE orders ADD COLUMN cancel_reason TEXT",
            "ALTER TABLE orders ADD COLUMN updated_at TIMESTAMP",
            "ALTER TABLE orders ADD COLUMN cost_amount INTEGER DEFAULT 0",
            "ALTER TABLE orders ADD COLUMN discount_pct INTEGER DEFAULT 0",
            "ALTER TABLE orders ADD COLUMN vip_tier VARCHAR(32)",
            "ALTER TABLE orders ADD COLUMN telegram_chat_id VARCHAR(64)",
            "ALTER TABLE orders ADD COLUMN batch_code VARCHAR(64)",
            "ALTER TABLE orders ADD COLUMN ip_address VARCHAR(64)",
            "ALTER TABLE orders ADD COLUMN user_id VARCHAR(64)",
            "CREATE INDEX IF NOT EXISTS ix_orders_user_id ON orders (user_id)",
            "CREATE INDEX IF NOT EXISTS ix_orders_batch_code ON orders (batch_code)",
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_idempotency_key "
                "ON orders(idempotency_key) WHERE idempotency_key IS NOT NULL"
            ),
            "ALTER TABLE refund_vouchers ADD COLUMN order_code VARCHAR(32)",
            "ALTER TABLE refund_vouchers ADD COLUMN bound_target VARCHAR(128)",
            "ALTER TABLE refund_vouchers ADD COLUMN used_order_code VARCHAR(32)",
            "ALTER TABLE refund_vouchers ADD COLUMN note TEXT",
            "ALTER TABLE refund_vouchers ADD COLUMN initial_amount INTEGER",
            "ALTER TABLE refund_vouchers ADD COLUMN remaining_amount INTEGER",
            "ALTER TABLE refund_vouchers ADD COLUMN used_amount INTEGER DEFAULT 0",
            "ALTER TABLE refund_vouchers ADD COLUMN usage_history TEXT",
            "ALTER TABLE hotlike_maintenance_state ADD COLUMN chung_suc_maintenance BOOLEAN DEFAULT 0",
            "ALTER TABLE hotlike_maintenance_state ADD COLUMN chung_suc_status VARCHAR(32) DEFAULT 'UNKNOWN'",
            "ALTER TABLE unmatched_transactions ADD COLUMN reason_code VARCHAR(48)",
            "ALTER TABLE unmatched_transactions ADD COLUMN mismatch_reason TEXT",
            "ALTER TABLE push_subscriptions ADD COLUMN order_contact VARCHAR(128)",
            "ALTER TABLE push_subscriptions ADD COLUMN order_id VARCHAR(32)",
            "ALTER TABLE push_subscriptions ADD COLUMN last_seen TIMESTAMP",
            "CREATE INDEX IF NOT EXISTS ix_push_subscriptions_order_contact ON push_subscriptions (order_contact)",
            "CREATE INDEX IF NOT EXISTS ix_push_subscriptions_order_id ON push_subscriptions (order_id)",
            "CREATE INDEX IF NOT EXISTS ix_refund_vouchers_order_code ON refund_vouchers (order_code)",
            "CREATE INDEX IF NOT EXISTS ix_monthly_visitor_dedup_last_date ON monthly_visitor_dedup (last_visit_date)",
            "CREATE INDEX IF NOT EXISTS ix_visitor_presences_last_seen ON visitor_presences (last_seen_at)",
            "CREATE INDEX IF NOT EXISTS ix_gift_codes_code ON gift_codes (code)",
            "CREATE INDEX IF NOT EXISTS ix_gift_code_redemptions_gc_ip ON gift_code_redemptions (gift_code_id, client_ip)",
            "CREATE INDEX IF NOT EXISTS ix_affiliate_accounts_ref_code ON affiliate_accounts (ref_code)",
            "CREATE INDEX IF NOT EXISTS ix_affiliate_accounts_zalo_phone ON affiliate_accounts (zalo_phone)",
            "CREATE INDEX IF NOT EXISTS ix_affiliate_commission_logs_ref_code ON affiliate_commission_logs (ref_code)",
            "ALTER TABLE maintenance_alerts ADD COLUMN email VARCHAR(255)",
            "CREATE INDEX IF NOT EXISTS ix_maintenance_alerts_email ON maintenance_alerts (email)",
        ]

        should_run_seed = True
        conn = None
        got_pg_lock = False
        try:
            conn = engine.connect()
            if is_postgres:
                try:
                    got_pg_lock = bool(
                        conn.execute(
                            text(f"SELECT pg_try_advisory_lock({_PG_INIT_ADVISORY_LOCK_KEY})")
                        ).scalar()
                    )
                    conn.commit()
                except Exception as lock_exc:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    _db_logger.debug("[init_db] pg_try_advisory_lock fallback: %s", lock_exc)
                    got_pg_lock = False

                if not got_pg_lock:
                    # Another serverless container currently holds the init lock and is running DDL.
                    _DB_INITIALIZED = True
                    _DB_INITIALIZED_ENGINE_ID = cur_eng_id
                    return

            try:
                Base.metadata.create_all(bind=conn, checkfirst=True)
                conn.commit()
            except (ProgrammingError, IntegrityError, OperationalError) as ddl_exc:
                try:
                    conn.rollback()
                except Exception:
                    pass
                if _is_concurrent_ddl_error(ddl_exc):
                    _db_logger.debug("[init_db] Benign concurrent DDL race ignored: %s", ddl_exc)
                else:
                    raise

            _safe_migrate_sql(conn, dth_schema_meta_ddl, is_postgres=is_postgres)
            for sql in migrations:
                _safe_migrate_sql(conn, sql, is_postgres=is_postgres)

            ensure_hot_indexes(conn, is_postgres=is_postgres)
            _ensure_schema_columns(conn, is_postgres=is_postgres)

            # Stamp schema version so subsequent serverless cold starts hit fast-path
            try:
                stamp_ts = now_gmt7() if is_postgres else now_gmt7().isoformat()
                conn.execute(
                    text(
                        "INSERT INTO dth_schema_meta (meta_key, meta_value, updated_at) "
                        "VALUES (:k, :v, :ts) "
                        "ON CONFLICT (meta_key) DO UPDATE SET meta_value = excluded.meta_value, updated_at = excluded.updated_at"
                    ),
                    {"k": "schema_version", "v": CURRENT_SCHEMA_VERSION, "ts": stamp_ts},
                )
                conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
        except (ProgrammingError, IntegrityError, OperationalError) as exc:
            if conn is not None:
                try:
                    conn.rollback()
                except Exception:
                    pass
            if _is_concurrent_ddl_error(exc):
                _db_logger.debug("[init_db] Concurrent cold-start schema error handled gracefully: %s", exc)
                _DB_INITIALIZED = True
                _DB_INITIALIZED_ENGINE_ID = cur_eng_id
                return
            raise
        finally:
            if conn is not None:
                if is_postgres and got_pg_lock:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    try:
                        conn.execute(
                            text(f"SELECT pg_advisory_unlock({_PG_INIT_ADVISORY_LOCK_KEY})")
                        )
                        conn.commit()
                    except Exception:
                        try:
                            conn.rollback()
                        except Exception:
                            pass
                try:
                    conn.close()
                except Exception:
                    pass

        if should_run_seed:
            factory = getattr(SessionLocal, "session_factory", None)
            db = factory() if callable(factory) else SessionLocal()
            try:
                defaults = [
                    ("chungsuc", True, "OPERATIONAL", "Sự kiện Chung Sức hoạt động 24/7"),
                    ("hotlike", True, "OPERATIONAL", "Hệ thống Tăng Hot Liên Quân hoạt động 24/7"),
                    ("locket", True, "OPERATIONAL", "Kích hoạt Locket Gold giữ vĩnh viễn"),
                    ("mxh", True, "OPERATIONAL", "Hệ thống tăng tương tác MXH tự động"),
                    ("premium", False, "MAINTENANCE", "Chợ Premium tạm đóng để cập nhật bảng giá mới"),
                ]
                for key, active, state, msg in defaults:
                    cfg = db.query(ServiceConfig).filter_by(service_key=key).first()
                    if not cfg:
                        db.add(ServiceConfig(
                            service_key=key,
                            is_active=active,
                            status_state=state,
                            maintenance_msg=msg
                        ))

                # Seed danh sách giao dịch đã xử lý vào database
                for tid in KNOWN_PROCESSED_TRANSACTIONS:
                    existing_pt = db.query(ProcessedTransaction.transaction_id).filter_by(transaction_id=tid).first()
                    if not existing_pt:
                        db.add(ProcessedTransaction(
                            transaction_id=tid,
                            amount=30000,
                            description="Seed giao dịch đã xử lý",
                            bank_name="BVBank - ZaloPay"
                        ))

                # Idempotently seed default website popup keys in app_config (NEVER overwrites existing rows).
                # Use SAVEPOINT (`begin_nested`) so any non-fatal error never poisons outer PostgreSQL tx.
                try:
                    with db.begin_nested():
                        seed_default_popup_settings(db=db)
                except Exception as _popup_seed_exc:
                    _db_logger.debug("[init_db] Popup seed warning (non-fatal): %s", _popup_seed_exc)

                # Idempotently seed the 5 default digital stock categories ONLY if empty.
                try:
                    with db.begin_nested():
                        seed_default_digital_stock_categories(db)
                except Exception as _stock_cat_seed_exc:
                    _db_logger.debug("[init_db] Digital stock categories seed warning (non-fatal): %s", _stock_cat_seed_exc)

                db.commit()
            except (IntegrityError, ProgrammingError, OperationalError) as e:
                db.rollback()
                if not _is_concurrent_ddl_error(e):
                    print(f"[init_db Seed Warning] {e}")
            except Exception as e:
                db.rollback()
                print(f"[init_db Error] {e}")
            finally:
                db.close()

        try:
            purge_noise_unmatched_transactions(include_ignored=False)
        except Exception:
            pass

        _DB_INITIALIZED = True
        _DB_INITIALIZED_ENGINE_ID = cur_eng_id


def _fallback_classify_unmatched_desc(description: str) -> str:
    """Fallback classifier if services.bank cannot be imported during early bootstrap."""
    import unicodedata
    s = str(description or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    norm = re.sub(r"\s+", " ", s.lower()).strip()
    if any(p in norm for p in (
        "so du sinh loi", "tui than tai", "nhan tien tu dong vao",
        "rut tien tu so du sinh loi", "nap tien vao so du sinh loi",
        "tien loi tu so du sinh loi", "tien loi tu", "so du tich luy", "lai suat so du",
    )):
        return "INTERNAL_SWEEP"
    if any(p in norm for p in (
        "dung zalopay chuyen tien", "dung zalopay thanh toan", "chuyen tien den",
        "thanh toan cho", "rut tien ve", "nap tien dien thoai",
        "thanh toan hoa don", "chuyen khoan den", "mua the dien thoai",
    )):
        return "OUTGOING_TRANSFER"
    return "INCOMING_CUSTOMER_PAYMENT"


def purge_noise_unmatched_transactions(conn=None, include_ignored: bool = False) -> dict:
    """
    Xóa sạch các dòng UnmatchedTransaction chưa MATCHED thuộc loại INTERNAL_SWEEP
    hoặc OUTGOING_TRANSFER (và nếu include_ignored=True thì xóa thêm dòng IGNORED).
    Tuyệt đối giữ nguyên mọi dòng MATCHED và mọi giao dịch khách hàng thật.
    """
    try:
        from services.bank import classify_bank_transaction as _classify
    except Exception:
        def _classify(tx_dict=None, description=None):
            return _fallback_classify_unmatched_desc(description or "")

    own_session = conn is None
    db = SessionLocal() if own_session else conn
    result = {
        "deleted": 0,
        "internal_sweep": 0,
        "outgoing_transfer": 0,
        "ignored_deleted": 0,
    }
    try:
        rows = db.query(UnmatchedTransaction).filter(
            UnmatchedTransaction.status != "MATCHED"
        ).all()
        for row in rows:
            st_up = str(row.status or "PENDING").strip().upper()
            if st_up == "MATCHED":
                continue
            kind = _classify({}, row.description)
            if kind == "INTERNAL_SWEEP":
                db.delete(row)
                result["internal_sweep"] += 1
                result["deleted"] += 1
            elif kind == "OUTGOING_TRANSFER":
                db.delete(row)
                result["outgoing_transfer"] += 1
                result["deleted"] += 1
            elif include_ignored and st_up == "IGNORED":
                db.delete(row)
                result["ignored_deleted"] += 1
                result["deleted"] += 1
        if result["deleted"] > 0:
            db.commit()
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        _db_logger.debug("[purge_noise_unmatched_transactions Warning] %s", exc)
    finally:
        if own_session and db is not None:
            db.close()
    return result


def try_acquire_global_bank_scan_slot(
    cooldown_seconds: float = GLOBAL_BANK_SCAN_COOLDOWN_SECONDS,
    force: bool = False,
) -> bool:
    """
    Global cross-container Bank Scan Cooldown gate (default 12s).
    - Layer 1: O(1) in-process monotonic timestamp check (< 0.1ms).
    - Layer 2: Shared `app_config` timestamp (`global_last_bank_scan_ts`) so concurrent
      Vercel Serverless containers never hammer upstream bank API on every poll.
    """
    global _last_global_bank_scan_mono
    cd = max(1.0, float(cooldown_seconds or GLOBAL_BANK_SCAN_COOLDOWN_SECONDS))
    now_mono = time.monotonic()
    now_unix = time.time()

    with _global_bank_scan_lock:
        if not force and _last_global_bank_scan_mono > 0.0 and (now_mono - _last_global_bank_scan_mono) < cd:
            return False

        factory = getattr(SessionLocal, "session_factory", None)
        db = factory() if callable(factory) else SessionLocal()
        try:
            row = db.get(AppConfig, _GLOBAL_BANK_SCAN_KEY)
            last_unix = 0.0
            if row and row.value:
                try:
                    last_unix = float(str(row.value).strip())
                except (TypeError, ValueError):
                    last_unix = 0.0

            if not force and last_unix > 0.0 and (now_unix - last_unix) < cd:
                remaining = cd - (now_unix - last_unix)
                _last_global_bank_scan_mono = max(_last_global_bank_scan_mono, now_mono - (cd - remaining))
                return False

            if row is None:
                db.add(AppConfig(key=_GLOBAL_BANK_SCAN_KEY, value=f"{now_unix:.3f}", updated_at=now_gmt7()))
            else:
                row.value = f"{now_unix:.3f}"
                row.updated_at = now_gmt7()
            db.commit()
            _last_global_bank_scan_mono = now_mono
            return True
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
            if not force:
                return False
            return True
        finally:
            db.close()


def reset_global_bank_scan_cooldown(clear_db: bool = False):
    """Reset in-process (and optionally persisted DB) bank scan cooldown timestamp."""
    global _last_global_bank_scan_mono
    with _global_bank_scan_lock:
        _last_global_bank_scan_mono = 0.0
        if clear_db:
            factory = getattr(SessionLocal, "session_factory", None)
            db = factory() if callable(factory) else SessionLocal()
            try:
                row = db.get(AppConfig, _GLOBAL_BANK_SCAN_KEY)
                if row is not None:
                    db.delete(row)
                    db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
            finally:
                db.close()


# ==============================================================================
# CANONICAL DB-BACKED SETTINGS: WEBSITE POPUP & PERSISTENT FLASK SECRET_KEY
# Table: `app_config` (`AppConfig` / `Setting`) — PostgreSQL + SQLite compatible
# ==============================================================================


def _parse_bool_setting(raw_val, default: bool = True) -> bool:
    """Parse boolean strings ('true'/'false'/'1'/'0'/'yes'/'no'/'on'/'off') cleanly into bool."""
    if isinstance(raw_val, bool):
        return raw_val
    if raw_val is None:
        return bool(default)
    if isinstance(raw_val, (int, float)):
        return bool(raw_val)
    s = str(raw_val).strip().lower()
    if s in ("true", "1", "yes", "on"):
        return True
    if s in ("false", "0", "no", "off", ""):
        return False
    return bool(default)


def _generate_unique_popup_updated_at(previous_val=None) -> str:
    """Generate a strictly advancing ISO-8601 GMT+7 timestamp with microsecond precision."""
    dt = now_gmt7()
    prev_str = str(previous_val or "").strip()
    if prev_str:
        try:
            prev_iso = prev_str[:-1] + "+00:00" if prev_str.endswith("Z") else prev_str
            prev_dt = datetime.fromisoformat(prev_iso)
            if prev_dt.tzinfo is None:
                prev_dt = prev_dt.replace(tzinfo=VN_TZ)
            else:
                prev_dt = prev_dt.astimezone(VN_TZ)
            if dt <= prev_dt:
                dt = prev_dt + timedelta(microseconds=1)
        except ValueError:
            pass
    iso = dt.isoformat(timespec="microseconds")
    if prev_str and iso == prev_str:
        dt = dt + timedelta(microseconds=1)
        iso = dt.isoformat(timespec="microseconds")
    return iso


def _is_postgres_bind(bind) -> bool:
    dialect_name = str(getattr(getattr(bind, "dialect", None), "name", "") or "").lower()
    return dialect_name in ("postgresql", "postgres")


def _is_missing_table_error(exc: Exception) -> bool:
    msg = str(exc or "").lower()
    return (
        "no such table" in msg
        or "does not exist" in msg
        or "undefinedtable" in msg
        or "42p01" in msg
    )


def _resolve_active_engine(target_engine=None):
    """Resolve the active SQLAlchemy engine, honoring test monkeypatches on SessionLocal or engine."""
    if target_engine is not None:
        return target_engine
    if SessionLocal is not _DEFAULT_SESSION_LOCAL:
        try:
            probe = SessionLocal()
            try:
                bind = probe.get_bind()
                if bind is not None:
                    return bind
            finally:
                probe.close()
        except Exception:
            pass
    return engine


def _open_app_config_session(db=None, *, target_engine=None):
    """Return `(session, own_session, bind_engine)` supporting explicit db, target_engine, and monkeypatched globals."""
    if db is not None:
        try:
            bind = db.get_bind()
        except Exception:
            bind = target_engine or engine
        return db, False, bind
    if target_engine is not None:
        sess = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=target_engine)()
        return sess, True, target_engine
    if SessionLocal is not _DEFAULT_SESSION_LOCAL:
        sess = SessionLocal()
        try:
            bind = sess.get_bind()
        except Exception:
            bind = engine
        return sess, True, bind
    if engine is not _DEFAULT_ENGINE:
        sess = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine)()
        return sess, True, engine
    sess = SessionLocal()
    return sess, True, engine


def ensure_app_config_table(target_engine=None) -> bool:
    """Safely ensure the `app_config` table exists on PostgreSQL or SQLite (race-safe)."""
    eng = _resolve_active_engine(target_engine)
    try:
        AppConfig.__table__.create(bind=eng, checkfirst=True)
        return True
    except (ProgrammingError, IntegrityError, OperationalError) as exc:
        if _is_concurrent_ddl_error(exc):
            return True
        raise


def seed_default_popup_settings(db=None, *, target_engine=None) -> bool:
    """
    Idempotently seed the 4 website popup keys in `app_config` ONLY when missing.
    NEVER overwrites existing rows; race-safe across concurrent PostgreSQL/SQLite cold starts.
    """
    seed_ts_iso = now_gmt7().isoformat(timespec="microseconds")
    defaults = (
        (POPUP_KEY_ENABLED, "true" if DEFAULT_POPUP_ENABLED else "false"),
        (POPUP_KEY_TITLE, DEFAULT_POPUP_TITLE),
        (POPUP_KEY_CONTENT, DEFAULT_POPUP_CONTENT),
        (POPUP_KEY_UPDATED_AT, seed_ts_iso),
    )

    def _run():
        sess, own_session, bind = _open_app_config_session(db=db, target_engine=target_engine)
        try:
            if own_session:
                ensure_app_config_table(bind)
            ts_col = now_gmt7() if _is_postgres_bind(bind) else now_gmt7().isoformat()
            insert_sql = text(
                "INSERT INTO app_config (key, value, updated_at) "
                "VALUES (:k, :v, :ts) "
                "ON CONFLICT (key) DO NOTHING"
            )
            for key_name, default_val in defaults:
                sess.execute(insert_sql, {"k": key_name, "v": default_val, "ts": ts_col})
            if own_session:
                sess.commit()
            return True
        except Exception:
            if own_session:
                try:
                    sess.rollback()
                except Exception:
                    pass
            raise
        finally:
            if own_session:
                sess.close()

    if db is not None:
        return _run()
    return run_with_db_retry(_run, target_engine=target_engine)


def get_popup_announcement(db=None, *, target_engine=None) -> dict:
    """
    Canonical 100% DB-backed website popup reader (`app_config` table).
    Reads `popup_enabled`, `popup_title`, `popup_content`, `popup_updated_at` directly from DB.
    Never reads local JSON files, `/tmp/...`, or RAM-only state.
    """

    def _read():
        sess, own_session, bind = _open_app_config_session(db=db, target_engine=target_engine)
        try:
            try:
                rows = (
                    sess.query(AppConfig.key, AppConfig.value)
                    .filter(AppConfig.key.in_(POPUP_CONFIG_KEYS))
                    .all()
                )
            except (OperationalError, ProgrammingError) as exc:
                if not _is_missing_table_error(exc):
                    raise
                try:
                    sess.rollback()
                except Exception:
                    pass
                ensure_app_config_table(bind)
                rows = (
                    sess.query(AppConfig.key, AppConfig.value)
                    .filter(AppConfig.key.in_(POPUP_CONFIG_KEYS))
                    .all()
                )
            kv = {str(k): (str(v) if v is not None else "") for k, v in rows}
            enabled = (
                _parse_bool_setting(kv[POPUP_KEY_ENABLED], DEFAULT_POPUP_ENABLED)
                if POPUP_KEY_ENABLED in kv
                else DEFAULT_POPUP_ENABLED
            )
            title = kv[POPUP_KEY_TITLE] if POPUP_KEY_TITLE in kv else DEFAULT_POPUP_TITLE
            content = kv[POPUP_KEY_CONTENT] if POPUP_KEY_CONTENT in kv else DEFAULT_POPUP_CONTENT
            if not str(content or "").strip():
                enabled = False
            updated_at = kv.get(POPUP_KEY_UPDATED_AT, "").strip() or DEFAULT_POPUP_UPDATED_AT
            return {
                "enabled": bool(enabled),
                "title": str(title),
                "content": str(content),
                "updated_at": str(updated_at),
            }
        finally:
            if own_session:
                sess.close()

    try:
        if db is not None:
            return _read()
        return run_with_db_retry(_read, target_engine=target_engine)
    except Exception as exc:
        _db_logger.warning("[get_popup_announcement] DB read fallback to defaults: %s", exc)
        return {
            "enabled": bool(DEFAULT_POPUP_ENABLED),
            "title": DEFAULT_POPUP_TITLE,
            "content": DEFAULT_POPUP_CONTENT,
            "updated_at": DEFAULT_POPUP_UPDATED_AT,
        }


def save_popup_announcement(
    enabled=None,
    title=None,
    content=None,
    action=None,
    db=None,
    *,
    target_engine=None,
) -> dict:
    """
    Canonical 100% DB-backed atomic website popup writer (`app_config` table).
    Persists `popup_enabled`, `popup_title`, `popup_content`, `popup_updated_at` in ONE transaction,
    always advancing `popup_updated_at` (ISO-8601 with microseconds) on every save/toggle/clear.
    """
    act = str(action or "save").strip().lower()

    def _write():
        sess, own_session, bind = _open_app_config_session(db=db, target_engine=target_engine)
        try:
            try:
                rows = (
                    sess.query(AppConfig.key, AppConfig.value)
                    .filter(AppConfig.key.in_(POPUP_CONFIG_KEYS))
                    .all()
                )
            except (OperationalError, ProgrammingError) as exc:
                if not _is_missing_table_error(exc):
                    raise
                try:
                    sess.rollback()
                except Exception:
                    pass
                ensure_app_config_table(bind)
                rows = (
                    sess.query(AppConfig.key, AppConfig.value)
                    .filter(AppConfig.key.in_(POPUP_CONFIG_KEYS))
                    .all()
                )

            kv = {str(k): (str(v) if v is not None else "") for k, v in rows}
            cur_enabled = (
                _parse_bool_setting(kv[POPUP_KEY_ENABLED], DEFAULT_POPUP_ENABLED)
                if POPUP_KEY_ENABLED in kv
                else DEFAULT_POPUP_ENABLED
            )
            cur_title = kv[POPUP_KEY_TITLE] if POPUP_KEY_TITLE in kv else DEFAULT_POPUP_TITLE
            cur_content = kv[POPUP_KEY_CONTENT] if POPUP_KEY_CONTENT in kv else DEFAULT_POPUP_CONTENT
            prev_updated_at = kv.get(POPUP_KEY_UPDATED_AT, "").strip() or None

            if act == "clear":
                new_enabled = False
                new_title = cur_title
                new_content = ""
            elif act == "toggle":
                new_enabled = not cur_enabled
                new_title = cur_title
                new_content = cur_content
            else:
                new_enabled = (
                    _parse_bool_setting(enabled, cur_enabled)
                    if enabled is not None
                    else cur_enabled
                )
                new_title = str(title).strip() if title is not None else cur_title
                new_content = str(content).strip() if content is not None else cur_content

            # Không bao giờ cho phép trạng thái Bật (enabled=True) khi nội dung thông báo trống 0 ký tự
            if not str(new_content or "").strip():
                new_enabled = False

            new_updated_at = _generate_unique_popup_updated_at(prev_updated_at)
            ts_col = now_gmt7() if _is_postgres_bind(bind) else now_gmt7().isoformat()
            upsert_sql = text(
                "INSERT INTO app_config (key, value, updated_at) "
                "VALUES (:k, :v, :ts) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at"
            )
            updates = (
                (POPUP_KEY_ENABLED, "true" if new_enabled else "false"),
                (POPUP_KEY_TITLE, new_title),
                (POPUP_KEY_CONTENT, new_content),
                (POPUP_KEY_UPDATED_AT, new_updated_at),
            )
            for key_name, val_str in updates:
                sess.execute(upsert_sql, {"k": key_name, "v": val_str, "ts": ts_col})
            sess.commit()
            if not own_session:
                sess.expire_all()
            return {
                "enabled": bool(new_enabled),
                "title": str(new_title),
                "content": str(new_content),
                "updated_at": str(new_updated_at),
            }
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            raise
        finally:
            if own_session:
                sess.close()

    result = _write() if db is not None else run_with_db_retry(_write, target_engine=target_engine)

    # Flush any in-process app caches (defensive; popup reads bypass RAM cache)
    try:
        import sys as _sys
        app_mod = _sys.modules.get("app")
        inv_fn = getattr(app_mod, "invalidate_runtime_caches", None) if app_mod is not None else None
        if callable(inv_fn):
            inv_fn()
    except Exception:
        pass

    return result


update_popup_announcement = save_popup_announcement


def get_or_create_persistent_secret_key(db=None, *, target_engine=None) -> str:
    """
    Load `persistent_flask_secret_key` from `app_config`, or atomically generate & persist
    `secrets.token_hex(32)` ONCE (race-safe via conditional `ON CONFLICT (key) DO UPDATE` + re-read).
    All concurrent serverless containers converge on the exact same persisted key, and an empty/
    whitespace corrupted row is atomically healed without ever overwriting a valid existing key.
    """
    select_sql = text("SELECT value FROM app_config WHERE key = :k")
    insert_sql = text(
        "INSERT INTO app_config (key, value, updated_at) "
        "VALUES (:k, :v, :ts) "
        "ON CONFLICT (key) DO UPDATE "
        "SET value = excluded.value, updated_at = excluded.updated_at "
        "WHERE app_config.value IS NULL OR TRIM(app_config.value) = ''"
    )

    def _run():
        sess, own_session, bind = _open_app_config_session(db=db, target_engine=target_engine)
        try:
            try:
                existing = sess.execute(select_sql, {"k": PERSISTENT_SECRET_KEY_NAME}).scalar()
            except (OperationalError, ProgrammingError) as exc:
                if not _is_missing_table_error(exc):
                    raise
                try:
                    sess.rollback()
                except Exception:
                    pass
                ensure_app_config_table(bind)
                existing = sess.execute(select_sql, {"k": PERSISTENT_SECRET_KEY_NAME}).scalar()

            if existing and str(existing).strip():
                return str(existing).strip()

            candidate = secrets.token_hex(32)
            ts_col = now_gmt7() if _is_postgres_bind(bind) else now_gmt7().isoformat()
            try:
                sess.execute(
                    insert_sql,
                    {"k": PERSISTENT_SECRET_KEY_NAME, "v": candidate, "ts": ts_col},
                )
                sess.commit()
                if not own_session:
                    sess.expire_all()
            except IntegrityError:
                sess.rollback()

            # Re-read in a fresh statement/tx so concurrent cold starts converge on the winning row
            persisted = sess.execute(select_sql, {"k": PERSISTENT_SECRET_KEY_NAME}).scalar()
            if persisted and str(persisted).strip():
                return str(persisted).strip()
            return candidate
        except Exception:
            try:
                sess.rollback()
            except Exception:
                pass
            raise
        finally:
            if own_session:
                sess.close()

    if db is not None:
        return _run()
    return run_with_db_retry(_run, target_engine=target_engine)

# Migration helper: Synchronize orders from orders.json into DB
def migrate_legacy_json_to_db():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    orders_json_path = os.path.join(base_dir, "orders.json")
    if not os.path.exists(orders_json_path):
        return

    # Lay danh sach don hang da bi xoa (chong hoi sinh)
    deleted_ids = set()
    deleted_file = os.path.join(base_dir, "deleted_orders.json")
    if os.path.exists(deleted_file):
        try:
            with open(deleted_file, "r", encoding="utf-8") as df:
                d_list = json.load(df)
                if isinstance(d_list, list):
                    for item in d_list:
                        s_item = str(item).strip().upper()
                        if "ORDER_ID" in s_item:
                            for part in s_item.replace("'", '"').split(","):
                                if "ORDER_ID" in part:
                                    val = part.split(":")[-1].replace('"', '').strip()
                                    deleted_ids.add(val)
                        else:
                            deleted_ids.add(s_item)
        except Exception:
            pass

    db = SessionLocal()
    try:
        with open(orders_json_path, "r", encoding="utf-8") as f:
            legacy_orders = json.load(f)

        existing_orders = {r[0] for r in db.query(Order.order_id).all()}
        used_tokens = {r[0] for r in db.query(Order.token).all() if r[0]}
        synced_count = 0

        for oid, o in legacy_orders.items():
            if not isinstance(o, dict):
                continue
            oid_upper = str(oid).upper()
            if oid_upper in deleted_ids:
                continue
            if not isinstance(o, dict):
                continue
            oid_upper = str(oid).upper()

            amt = o.get("amount", 0)
            try:
                amt = int(abs(float(str(amt).replace(",", "").replace(".", "").replace("đ", "") or 0)))
            except Exception:
                amt = 0
            
            created_str = o.get("created_time") or ""
            dt_created = now_gmt7()
            if created_str:
                try:
                    dt_created = datetime.strptime(created_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=VN_TZ)
                except Exception:
                    pass

            paid_str = o.get("paid_at") or ""
            dt_paid = None
            if paid_str:
                try:
                    dt_paid = datetime.strptime(paid_str.split()[0] + " " + paid_str.split()[1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=VN_TZ)
                except Exception:
                    pass

            completed_str = o.get("completed_at") or ""
            dt_completed = None
            if completed_str:
                try:
                    dt_completed = datetime.strptime(completed_str.split()[0] + " " + completed_str.split()[1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=VN_TZ)
                except Exception:
                    pass

            qty = int(o.get("quantity") or o.get("turns") or 0)
            deliv = int(o.get("delivered") or o.get("buff_count") or 0)
            rem = int(o.get("remains") if o.get("remains") is not None else max(0, qty - deliv))
            sc = int(o.get("start_count") or 0) if o.get("start_count") is not None else None
            p_order_id = str(o.get("partner_order_id") or o.get("tangtim_order_id") or "")

            raw_st = str(o.get("status", "")).strip().upper()
            st = "COMPLETED" if (raw_st in ("COMPLETED", "HOÀN THÀNH") or (qty > 0 and rem <= 0 and deliv >= qty)) else (raw_st or "PENDING")

            if oid_upper in existing_orders:
                existing = db.query(Order).filter_by(order_id=oid_upper).first()
                if existing:
                    if st == "COMPLETED" and existing.status != "COMPLETED":
                        existing.status = "COMPLETED"
                        existing.partner_status = "SUCCESS"
                        existing.delivered = deliv or qty
                        existing.remains = 0
                        existing.completed_at = dt_completed or now_gmt7()
                    if sc is not None and (not existing.start_count or existing.start_count == 0):
                        existing.start_count = sc
                        existing.set_extra("start_count", sc)
                    if p_order_id and not existing.partner_order_id:
                        existing.partner_order_id = p_order_id
                    if o.get("tangtim_order_id"):
                        existing.set_extra("tangtim_order_id", o.get("tangtim_order_id"))
                    synced_count += 1
                continue

            # `orders.token` is UNIQUE; a single duplicate in the legacy JSON aborted the whole batch.
            legacy_token = str(o.get("token") or "").strip()
            while not legacy_token or legacy_token in used_tokens:
                legacy_token = secrets.token_hex(16)
            used_tokens.add(legacy_token)

            db_order = Order(
                order_id=oid_upper,
                service_type=o.get("service_type") or ("chungsuc" if oid_upper.startswith("CS") else ("locket" if oid_upper.startswith("LK") else ("premium" if oid_upper.startswith("PR") else "mxh"))),
                package_id=o.get("package_id"),
                package_type=o.get("package_type"),
                package_name=o.get("package_name"),
                amount=amt,
                amount_formatted=o.get("amount_formatted") or f"{amt:,}đ",
                status=st,
                partner_status="SUCCESS" if st == "COMPLETED" else (o.get("partner_status") or "WAITING"),
                is_notified=bool(o.get("is_notified") or o.get("telegram_paid_notified") or o.get("notified_paid") or st in ("PAID", "COMPLETED", "PROCESSING")),
                telegram_gold_notified=bool(o.get("telegram_gold_notified")),
                bank_trans_id=o.get("bank_trans_id") or o.get("transaction_id"),
                zalo=o.get("zalo"),
                username=o.get("username"),
                uid=o.get("uid"),
                avatar_url=o.get("avatar_url"),
                code=o.get("code"),
                raw_code=o.get("raw_code"),
                link=o.get("link"),
                target=o.get("target"),
                token=legacy_token,
                qr_url=o.get("qr_url"),
                dns_link=o.get("dns_link"),
                module_link=o.get("module_link"),
                quantity=qty,
                delivered=deliv,
                remains=rem,
                start_count=sc,
                partner_order_id=p_order_id,
                created_at=dt_created,
                expires_at=dt_created + timedelta(minutes=15),
                paid_at=dt_paid,
                completed_at=dt_completed
            )
            extra_d = {}
            if o.get("tangtim_order_id"):
                extra_d["tangtim_order_id"] = o.get("tangtim_order_id")
            if sc is not None:
                extra_d["start_count"] = sc
            if extra_d:
                db_order.extra_data = json.dumps(extra_d)

            
            if db_order.bank_trans_id:
                record_processed_transaction(db_order.bank_trans_id, amount=amt, matched_order_id=oid_upper)
            # One row per SAVEPOINT: a concurrent worker (or a duplicate legacy row) must not
            # roll back every already-migrated order in the batch.
            try:
                with db.begin_nested():
                    db.add(db_order)
                    db.flush()
            except Exception as row_err:
                emsg = str(row_err).lower()
                if "locked" in emsg or "deadlock" in emsg or "could not serialize" in emsg:
                    # Another worker is migrating right now: stop instead of waiting on every row.
                    print("[migrate_legacy_json_to_db] DB busy (concurrent migration); skipping this run.")
                    return
                print(f"[migrate_legacy_json_to_db Skip] {oid_upper}: {row_err}")
                existing_orders.add(oid_upper)
                continue
            existing_orders.add(oid_upper)
            synced_count += 1

        db.commit()
        print(f"[migrate_legacy_json_to_db] Successfully synced {synced_count} orders into DB.")
    except Exception as e:
        db.rollback()
        print(f"[migrate_legacy_json_to_db Warning] {e}")
    finally:
        db.close()


def dt_to_unix_ms(dt):
    """Convert GMT+7 naive or tz-aware datetime/ISO/number to UTC Unix milliseconds."""
    return to_unix_ms(dt, assume_vn_if_naive=True)


def expire_stale_qr_orders():
    """Atomically expire PENDING VietQR orders past expires_at (or created_at + 15m) on SQLite & Postgres.
    Loại trừ tuyệt đối các đơn GiftCode 0đ (#GC... hoặc is_giftcode=True) đang chờ duyệt thủ công.
    """
    db = SessionLocal()
    try:
        now = now_gmt7()
        cutoff = now - timedelta(minutes=15)
        from sqlalchemy import or_, and_
        stale_cond = and_(
            Order.status == "PENDING",
            ~Order.order_id.like("GC%"),
            or_(
                and_(Order.expires_at.isnot(None), Order.expires_at < now),
                and_(Order.expires_at.is_(None), Order.created_at < cutoff),
            ),
        )
        candidate_rows = db.query(Order.order_id, Order.batch_code, Order.amount, Order.extra_data).filter(stale_cond).all()
        stale_ids = []
        stale_rows = []
        for oid, bcode, amt, extra_raw in candidate_rows:
            if str(oid or "").strip().upper().startswith("GC"):
                continue
            is_gc = False
            if extra_raw:
                try:
                    ex = json.loads(extra_raw)
                    if isinstance(ex, dict) and ex.get("is_giftcode"):
                        is_gc = True
                except Exception:
                    pass
            if is_gc and int(amt or 0) == 0:
                continue
            stale_ids.append(oid)
            stale_rows.append((oid, bcode))

        if not stale_ids:
            return 0
        affected = (
            db.query(Order)
            .filter(Order.order_id.in_(stale_ids), Order.status == "PENDING")
            .update({"status": "EXPIRED"}, synchronize_session=False)
        )
        released_keys = set()
        touched_batches = set()
        for oid, bcode in stale_rows:
            if oid and oid not in released_keys:
                release_refund_voucher_for_order(db, oid)
                released_keys.add(oid)
            if bcode:
                touched_batches.add(bcode)
                if bcode not in released_keys:
                    release_refund_voucher_for_order(db, bcode)
                    released_keys.add(bcode)
        db.commit()
        for bcode in touched_batches:
            cleanup_or_sync_cart_batch(db, bcode)
        return int(affected or 0)
    except Exception as e:
        db.rollback()
        print(f"[expire_stale_qr_orders Error] {e}")
        return 0
    finally:
        db.close()


def mask_phone_public(phone) -> str:
    """Mask phone number for public lookup (e.g. 0899195660 -> 0899***660)."""
    s = str(phone or "").strip()
    if not s:
        return ""
    if "***" in s:
        return s
    digits = re.sub(r"\D+", "", s)
    if digits.startswith("84") and len(digits) in (11, 12):
        digits = "0" + digits[2:]
    if len(digits) >= 10:
        return f"{digits[:4]}***{digits[-3:]}"
    if len(digits) >= 7:
        return f"{digits[:3]}***{digits[-3:]}"
    if len(s) >= 6:
        return f"{s[:2]}***{s[-2:]}"
    return "***"


def mask_voucher_code_public(code) -> str | None:
    """Mask refund/discount voucher code for public lookup (e.g. RF1234PF -> RF****PF) so strangers cannot steal balance."""
    s = str(code or "").strip().upper()
    if not s:
        return None
    if "****" in s:
        return s
    if len(s) >= 5:
        return f"{s[:2]}****{s[-2:]}"
    if len(s) >= 3:
        return f"{s[0]}***{s[-1]}"
    return "****"


def mask_public_lookup_payload(payload: dict) -> dict:
    """
    Strictly mask customer Zalo phone (0899***660) and Voucher code (RF****PF) across public
    GET /api/orders/lookup responses (including every child item of Cart Batches).
    For anonymous gift orders (is_gift=True), completely strip buyer's Zalo phone so
    gift recipients can never see even a partial prefix/suffix.
    """
    if not isinstance(payload, dict):
        return payload
    d = dict(payload)
    is_gift_item = bool(
        d.get("is_gift")
        or d.get("is_gift_waiting_claim")
        or d.get("gift_token")
        or d.get("gift_claim_status")
    )
    if is_gift_item:
        d["zalo"] = None
        d["zalo_masked"] = None
        if "status" in d:
            st_m = str(d.get("status") or "").strip().upper()
            paid_m = st_m in ("PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS") or (
                bool(d.get("paid_at"))
                and st_m not in ("", "PENDING", "WAITING_PAYMENT", "PARTIAL_PAID", "EXPIRED", "CANCELLED", "CANCELED")
            )
            if not paid_m:
                d["gift_url"] = None
                d.pop("gift_token", None)
    else:
        raw_zalo = d.get("zalo")
        if raw_zalo:
            masked_z = mask_phone_public(raw_zalo)
            d["zalo"] = masked_z
            d["zalo_masked"] = masked_z
        elif d.get("zalo_masked"):
            d["zalo_masked"] = mask_phone_public(d["zalo_masked"])

    raw_vc = d.get("voucher_code")
    if raw_vc:
        d["voucher_code"] = mask_voucher_code_public(raw_vc)
        d["voucher_code_masked"] = True
    d["is_public_lookup"] = True

    for list_key in ("items", "orders", "sub_orders"):
        if isinstance(d.get(list_key), list):
            d[list_key] = [
                mask_public_lookup_payload(it) if isinstance(it, dict) else it
                for it in d[list_key]
            ]
    # If a cart batch consists exclusively of anonymous gifts, never expose buyer's Zalo at batch level either
    if d.get("is_cart_batch"):
        child_items = d.get("items") or d.get("orders") or []
        if isinstance(child_items, list) and child_items and all(
            isinstance(it, dict) and (it.get("is_gift") or it.get("is_gift_waiting_claim") or it.get("gift_token"))
            for it in child_items
        ):
            d["zalo"] = None
            d["zalo_masked"] = None
    return d


def mask_sensitive_target(value, is_phone=False):
    """Mask sensitive customer target/phone while keeping enough prefix/suffix for recognition."""
    s = str(value or "").strip()
    if not s:
        return ""
    digits = re.sub(r"\D", "", s)
    if is_phone or re.match(r"^0\d{8,10}$", digits):
        if len(digits) >= 7:
            return f"{digits[:3]}****{digits[-3:]}"
        return "***"
    if len(s) <= 4:
        return s[0] + "***"
    if len(s) <= 10:
        return f"{s[:2]}***{s[-2:]}"
    return f"{s[:4]}****{s[-4:]}"


def is_locket_vip_order(order_obj, db=None) -> bool:
    """
    Chỉ trả True khi đơn là Locket Gold (loại trừ hoàn toàn hotlike/chungsuc/mxh/premium),
    đã thanh toán (PAID/PROCESSING/COMPLETED/DONE/SUCCESS), đúng gói Giữ Gold (Vĩnh Viễn),
    và KHÔNG phải đơn quà tặng chưa được nhận. Tuyệt đối không phán đoán theo tiền tố 'LK'.
    """
    if not order_obj:
        return False

    def _get(field, default=""):
        if isinstance(order_obj, dict):
            return order_obj.get(field, default)
        if hasattr(order_obj, "_safe_attr"):
            return order_obj._safe_attr(field, default)
        return getattr(order_obj, field, default)

    svc = str(_get("service_type", "") or "").strip().lower()
    if svc != "locket":
        return False

    pkg_name = str(_get("package_name", "") or "").strip().lower()
    pkg_type = str(_get("package_type", "") or "").strip().lower()
    pkg_id = str(_get("package_id", "") or "").strip().lower()

    # Loại trừ tuyệt đối mọi đơn Tăng Hot / Chung Sức dù có bị gán sai
    for non_locket_kw in ("tăng hot", "tang hot", "hot like", "hot lửa", "hot lua", "hot tim", "chung sức", "chung suc", "liên quân", "lien quan"):
        if non_locket_kw in pkg_name:
            return False

    status = str(_get("status", "") or "").strip().upper()
    if status not in ("PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS"):
        return False

    # Loại trừ gói Không Giữ Gold
    if (
        pkg_type == "no_dns"
        or pkg_id == "no_dns"
        or "không giữ gold" in pkg_name
        or "khong giu gold" in pkg_name
        or "no_dns" in pkg_name
    ):
        return False

    has_dns_flag = False
    if isinstance(order_obj, dict):
        has_dns_flag = bool(order_obj.get("has_dns"))
    elif hasattr(order_obj, "get_extra"):
        has_dns_flag = bool(order_obj.get_extra("has_dns"))

    # Chỉ chấp nhận gói Giữ Gold (Vĩnh Viễn)
    vip_pkg_ids = ("with_dns", "locket_gold_lifetime", "gold_vip", "vip", "giu_gold", "lifetime")
    is_keep_gold = (
        pkg_type in vip_pkg_ids
        or pkg_id in vip_pkg_ids
        or has_dns_flag
        or "giữ gold" in pkg_name
        or "giu gold" in pkg_name
        or "vĩnh viễn" in pkg_name
        or "vinh vien" in pkg_name
        or "with_dns" in pkg_name
    )
    if not is_keep_gold:
        return False

    # Không hiển thị cấu hình VIP nếu đơn quà tặng chưa được nhận
    for fld in ("username", "target"):
        if str(_get(fld, "") or "").strip().upper() == "GIFT_PENDING":
            return False
    if str(_get("partner_status", "") or "").strip().upper() == "GIFT_READY":
        return False
    if not isinstance(order_obj, dict) and is_gift_order(db, order_obj):
        return False

    return True


PUBLIC_DISPATCHING_STATUS_TEXT = "⏳ Đang Điều Phối Xử Lý"
PUBLIC_DISPATCHING_NOTE = (
    "Đang chờ hệ thống đối tác xử lý tự động — hệ thống đã tiếp nhận thanh toán và đang điều phối xử lý ưu tiên cho đơn hàng của bạn."
)

_SENSITIVE_UPSTREAM_RE = re.compile(
    r"(?:"
    r"autonhanh|autonanh|tangtim|tikwm|"
    r"web\s*mẹ|web\s*me|nguồn\s*sỉ|nguon\s*si|"
    r"https?://[^\s'\"<>]+|"
    r"/api/batches|/api/v2|api/hotlike|"
    r"httpsconnectionpool|httpconnectionpool|urllib3|"
    r"read\s+timed\s+out|connect\s*timeout|connection\s*error|connection\s+refused|"
    r"jsondecodeerror|max\s+retries\s+exceeded|traceback|sslerror|"
    r"\bhttp\s*(?:[45]\d\d|n/a)\b|"
    r"not\s+enough\s+balance|insufficient(?:\s+balance|\s+funds)?|low\s+balance|"
    r"không\s+đủ\s+số\s+dư|khong\s+du\s+so\s+du|hết\s+xu|het\s+xu|"
    r"thiếu\s+[\d.,]+\s*xu|thieu\s+[\d.,]+\s*xu|"
    r"x-api-token|idempotency-key|bearer\s+[a-z0-9._-]+|"
    r"\bfollowhot\b|\bpostlike\b|"
    r"\burl:\s*\S+|\bresponse:\s*"
    r")",
    re.IGNORECASE,
)

_CLIENT_FORBIDDEN_EXACT_KEYS = {
    "autonhanh",
    "autonanh",
    "autonhanh_error",
    "autonanh_error",
    "autonhanh_status",
    "autonanh_status",
    "autonhanh_response",
    "autonanh_response",
    "autonhanh_batch_id",
    "tangtim",
    "tangtim_status",
    "tangtim_order_id",
    "tikwm",
    "partner_order_id",
    "provider_service_id",
    "batch",
    "token",
    "password",
    "secret",
    "upstream",
    "cancel_reason",
    "cost_amount",
    "base_price",
    "rate_usd_per_1k",
    "ip_address",
    "creator_ip",
    "pin_hash",
    "riddle_answer_hash",
    "allowed_targets",
    "allowed_targets_json",
    "ip_lock_key",
    "partner_cost_amount",
    "admin_note",
    "vip_override_tier",
    "vip_override_discount_pct",
    "fail_alert_sent",
    "dispatch_started_at",
    "needs_sync_verify",
    "api_key",
}

_CLIENT_FORBIDDEN_KEY_SUBSTRINGS = (
    "autonhanh",
    "autonanh",
    "tangtim",
    "tikwm",
    "upstream",
    "secret",
    "password",
    "api_key",
    "pin_hash",
    "creator_ip",
    "riddle_answer_hash",
)

_CLIENT_SAFE_URL_KEYS = {
    "link",
    "target",
    "raw_code",
    "qr_url",
    "dns_link",
    "module_link",
    "dns_url",
    "module_url",
    "shadowrocket_url",
    "video_url",
    "track_url",
    "signed_module_url",
    "signed_config_url",
    "shadowrocket_install_url",
    "shadowrocket_add_url",
    "video_guide_shadowrocket_url",
    "video_guide_module_url",
    "gift_url",
    "avatar_url",
}

_SENSITIVE_VENDOR_HOST_RE = re.compile(r"(?:autonhanh|autonanh|tangtim|tikwm)", re.IGNORECASE)


def contains_internal_upstream_leak(text) -> bool:
    """Return True if text contains any supplier name, internal API URL, traceback, or balance error."""
    if text is None:
        return False
    s = str(text).strip()
    if not s:
        return False
    return bool(_SENSITIVE_UPSTREAM_RE.search(s))


def sanitize_public_text(text, fallback: str = "") -> str:
    """Scrub internal/supplier/technical text before sending to customers."""
    if text is None:
        return fallback
    s = str(text).strip()
    if not s:
        return fallback
    if contains_internal_upstream_leak(s):
        return fallback
    return s


sanitize_public_error = sanitize_public_text


def is_internal_partner_error(order_dict: dict) -> bool:
    """Return True when an order is in active dispatching/manual-review (excludes FAILED & terminal states)."""
    if not isinstance(order_dict, dict):
        return False
    if bool(order_dict.get("needs_customer_update")):
        return False
    st = str(order_dict.get("status") or "").strip().upper()
    if st in ("CANCELLED", "CANCELED", "REFUNDED", "EXPIRED", "FAILED", "COMPLETED", "DONE", "SUCCESS"):
        return False
    pst = str(order_dict.get("partner_status") or "").strip().upper()
    return (
        st in ("DISPATCHING", "COORDINATING", "PAID_PENDING", "MANUAL_REVIEW")
        or pst in ("DISPATCHING", "COORDINATING", "FAILED", "ERROR", "MANUAL_REVIEW")
    )


def compute_public_order_tracking_state(
    order_obj_or_dict,
    *,
    is_gift_waiting_claim: bool = False,
    gift_claim_status: str | None = None,
    is_gift_waiting: bool = False,
    log_unknown: bool = True,
) -> dict:
    """Canonical public progress, buff % and pipeline step mapping shared by `/track/` & `?tab=lookup`.

    Table:
    - cancelled / refunded / failed / expired -> 0%, step 0, is_terminal_negative=True (never green bar)
    - completed / done / success (not gift-waiting) -> 100%, step 4 (ONLY case reaching 100% / Step 4)
    - pending / unpaid / waiting_payment / partial_paid -> 25%, step 1
    - waiting_gift_claim (or paid gift awaiting claim) -> 50%, step 3
    - coordinating / paid_pending / processing / in_progress / running / partial / dispatching -> step 3
      * buff order (`mxh`, `hotlike`, `chungsuc`): actual % from `remains`/`quantity` (0% if no metrics, cap 99%)
      * other order (`locket`, `premium`, ...): 75%
    - paid -> 50%, step 2
    - unknown -> 50%, step 2 + warning log
    """
    def _val(key, default=None):
        if isinstance(order_obj_or_dict, dict):
            return order_obj_or_dict.get(key, default)
        if hasattr(order_obj_or_dict, "_safe_attr"):
            return order_obj_or_dict._safe_attr(key, default)
        return getattr(order_obj_or_dict, key, default)

    oid = str(_val("order_id", "") or _val("order_code", "") or "").strip().upper()
    st_up = str(_val("status", "") or "PENDING").strip().upper()
    pst_up = str(_val("partner_status", "") or "").strip().upper()
    stype = str(_val("service_type", "") or "").strip().lower()
    is_buff_order = bool(
        stype in ("mxh", "hotlike", "chungsuc")
        or (not stype and oid.startswith(("TT", "HL", "CS")))
    )

    try:
        qty_int = max(0, int(_val("quantity", 0) or 0))
    except (TypeError, ValueError):
        qty_int = 0
    try:
        delivered_raw = max(0, int(_val("delivered", 0) or 0))
    except (TypeError, ValueError):
        delivered_raw = 0
    rem_raw = _val("remains", None)

    claim_up = str(gift_claim_status or "").strip().upper()
    is_gift_waiting_state = bool(
        st_up == "WAITING_GIFT_CLAIM"
        or is_gift_waiting_claim
        or (is_gift_waiting and claim_up in ("", "READY", "WAITING_PAYMENT"))
    )

    is_completed = st_up in ("COMPLETED", "DONE", "SUCCESS") and not is_gift_waiting_state
    is_term_neg = st_up in ("CANCELLED", "CANCELED", "REFUNDED", "EXPIRED", "FAILED")

    if st_up in ("PENDING", "UNPAID", "WAITING_PAYMENT", "PARTIAL_PAID"):
        actual_delivered, actual_remains, buff_pct = 0, qty_int, 0
    elif is_completed and qty_int > 0:
        actual_delivered = max(delivered_raw, qty_int)
        actual_remains = 0
        buff_pct = 100
    elif is_completed:
        actual_delivered = delivered_raw
        actual_remains = 0
        buff_pct = 100
    elif qty_int > 0:
        if rem_raw is not None:
            try:
                actual_remains = max(0, min(qty_int, int(rem_raw or 0)))
            except (TypeError, ValueError):
                actual_remains = qty_int
            actual_delivered = max(delivered_raw, qty_int - actual_remains)
        else:
            actual_delivered = min(qty_int, delivered_raw)
            actual_remains = max(0, qty_int - actual_delivered)
        buff_pct = 0 if is_term_neg else max(0, min(99, int(round(actual_delivered * 100 / qty_int))))
    else:
        actual_delivered = delivered_raw
        try:
            actual_remains = max(0, int(rem_raw or 0)) if rem_raw is not None else 0
        except (TypeError, ValueError):
            actual_remains = 0
        buff_pct = 0

    is_sys_dispatching = False
    is_unknown = False
    step_3_statuses = (
        "COORDINATING",
        "PAID_PENDING",
        "PROCESSING",
        "IN_PROGRESS",
        "RUNNING",
        "PARTIAL",
        "DISPATCHING",
        "MANUAL_REVIEW",
    )
    step_3_partner_statuses = (
        "COORDINATING",
        "DISPATCHING",
        "PROCESSING",
        "IN_PROGRESS",
        "RUNNING",
        "PARTIAL",
        "FAILED",
        "ERROR",
        "MANUAL_REVIEW",
    )

    if is_completed:
        pct = 100
        step = 4
    elif is_term_neg:
        pct = 0
        step = 0
    elif st_up in ("PENDING", "UNPAID", "WAITING_PAYMENT", "PARTIAL_PAID"):
        pct = 25
        step = 1
    elif is_gift_waiting_state or claim_up == "READY":
        pct = 50
        step = 3
    elif st_up in step_3_statuses or pst_up in step_3_partner_statuses:
        step = 3
        pct = buff_pct if is_buff_order else 75
        is_sys_dispatching = bool(
            st_up in ("COORDINATING", "PAID_PENDING", "DISPATCHING", "MANUAL_REVIEW")
            or pst_up in ("COORDINATING", "DISPATCHING", "FAILED", "ERROR", "MANUAL_REVIEW")
        )
    elif st_up == "PAID":
        pct = 50
        step = 2
    else:
        pct = 50
        step = 2
        is_unknown = True
        if log_unknown:
            _db_logger.warning(
                "[OrderTrackUnknownStatus] order_id=%s status=%r partner_status=%r service_type=%r -> fallback 50%%",
                oid or "<unknown>",
                st_up,
                pst_up,
                stype,
            )

    return {
        "progress_percent": pct,
        "buff_percent": buff_pct,
        "actual_delivered": actual_delivered,
        "actual_remains": actual_remains,
        "pipeline_step": step,
        "is_terminal_negative": is_term_neg,
        "is_buff_order": is_buff_order,
        "is_system_dispatching": is_sys_dispatching,
        "is_unknown_status": is_unknown,
    }


def _sanitize_hotlike_progress_for_client(hp):
    if not isinstance(hp, dict) or not hp:
        return hp
    forbidden_hp = {
        "unitprice", "amount", "reservedamount", "chargedamount", "refundedamount",
        "pricingrole", "paymentmethod", "orderid", "grouporderids", "shopmanaged", "payment_status",
    }
    clean_hp = {}
    for k, v in hp.items():
        kl = str(k).lower()
        if kl in forbidden_hp or any(sub in kl for sub in _CLIENT_FORBIDDEN_KEY_SUBSTRINGS):
            continue
        if isinstance(v, str):
            clean_hp[k] = sanitize_public_text(v, fallback="")
        elif isinstance(v, list):
            clean_list = []
            for entry in v:
                if isinstance(entry, str):
                    cleaned_entry = sanitize_public_text(entry, fallback="")
                    if cleaned_entry:
                        clean_list.append(cleaned_entry)
                elif isinstance(entry, dict):
                    e_clean = {}
                    for ek, ev in entry.items():
                        if any(sub in str(ek).lower() for sub in _CLIENT_FORBIDDEN_KEY_SUBSTRINGS):
                            continue
                        e_clean[ek] = sanitize_public_text(ev, fallback="") if isinstance(ev, str) else ev
                    clean_list.append(e_clean)
                else:
                    clean_list.append(entry)
            clean_hp[k] = clean_list
        else:
            clean_hp[k] = v
    return clean_hp


def sanitize_client_payload_dict(payload: dict, preserve_vip_links: bool = False) -> dict:
    """Final defense-in-depth sanitizer ensuring zero supplier names or internal errors leak to customers."""
    if not isinstance(payload, dict):
        return payload
    d = dict(payload)

    # 1. Strip internal/forbidden keys
    st_up_guard = str(d.get("status") or "").strip().upper()
    is_paid_guard = st_up_guard in ("PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS") or (
        bool(d.get("paid_at"))
        and st_up_guard not in ("", "PENDING", "WAITING_PAYMENT", "PARTIAL_PAID", "EXPIRED", "CANCELLED", "CANCELED")
    )
    for key in list(d.keys()):
        kl = str(key).lower()
        if preserve_vip_links and kl == "token":
            continue
        if not is_paid_guard and kl == "gift_token":
            d.pop(key, None)
            continue
        if kl in _CLIENT_FORBIDDEN_EXACT_KEYS or any(sub in kl for sub in _CLIENT_FORBIDDEN_KEY_SUBSTRINGS):
            d.pop(key, None)
    if not is_paid_guard and "status" in d and "gift_url" in d:
        d["gift_url"] = None

    # 2. Convert internal partner/system errors into calm customer-friendly dispatching status
    dispatching = is_internal_partner_error(d)
    d["is_system_dispatching"] = dispatching
    st_up = str(d.get("status") or "PENDING").strip().upper()
    d["is_terminal_negative"] = st_up in ("CANCELLED", "CANCELED", "REFUNDED", "EXPIRED", "FAILED")
    if dispatching:
        d["display_status"] = "DISPATCHING"
        d["status_text"] = PUBLIC_DISPATCHING_STATUS_TEXT
        d["note"] = PUBLIC_DISPATCHING_NOTE
        d["error_msg"] = None
    else:
        d.setdefault("display_status", st_up)
        if st_up == "FAILED" and not d.get("status_text"):
            d["status_text"] = "Thất bại"

    if "status" in d and "progress_percent" not in d and not d.get("is_cart_batch"):
        _st_calc = compute_public_order_tracking_state(
            d,
            is_gift_waiting_claim=bool(d.get("is_gift_waiting_claim")),
            gift_claim_status=d.get("gift_claim_status"),
            log_unknown=False,
        )
        d["progress_percent"] = _st_calc["progress_percent"]
        d["buff_percent"] = _st_calc["buff_percent"]
        d["actual_delivered"] = _st_calc["actual_delivered"]
        d["actual_remains"] = _st_calc["actual_remains"]
        d["pipeline_step"] = _st_calc["pipeline_step"]
        d["is_terminal_negative"] = _st_calc["is_terminal_negative"]
        d["is_buff_order"] = _st_calc["is_buff_order"]
        d["progress"] = _st_calc["progress_percent"]

    # 3. Scrub every remaining string value against upstream/supplier/technical leakage
    for key, val in list(d.items()):
        kl = str(key).lower()
        if kl == "hotlike_progress" and isinstance(val, dict):
            d[key] = _sanitize_hotlike_progress_for_client(val)
            continue
        if kl in ("items", "orders", "sub_orders") and isinstance(val, list):
            d[key] = [
                sanitize_client_payload_dict(it, preserve_vip_links=bool(it.get("show_locket_vip_config")))
                if isinstance(it, dict) else it
                for it in val
            ]
            continue
        if isinstance(val, str):
            if kl in _CLIENT_SAFE_URL_KEYS:
                if _SENSITIVE_VENDOR_HOST_RE.search(val):
                    d[key] = None
            elif contains_internal_upstream_leak(val):
                if kl == "note":
                    d[key] = PUBLIC_DISPATCHING_NOTE
                elif kl in ("error_msg", "log", "message", "partner_msg", "customer_error_msg"):
                    d[key] = PUBLIC_DISPATCHING_NOTE if dispatching else None
                else:
                    d[key] = sanitize_public_text(val, fallback="")

    if not preserve_vip_links and not bool(d.get("show_locket_vip_config")):
        d["dns_link"] = None
        d["module_link"] = None

    return d


def resolve_gift_public_base_url(explicit_base_url=None) -> str:
    """Resolve the public base URL for Gift 3D links (explicit -> trusted env -> request root -> default)."""
    explicit = str(explicit_base_url or "").strip().rstrip("/")
    if explicit:
        return explicit
    try:
        from validation import resolve_trusted_public_base_url
        trusted = str(resolve_trusted_public_base_url() or "").strip().rstrip("/")
        if trusted:
            return trusted
    except Exception:
        pass
    try:
        import flask
        if flask.has_request_context():
            root = str(flask.request.url_root or "").strip().rstrip("/")
            if root:
                return root
    except Exception:
        pass
    return "https://dth206.vercel.app"


def compute_batch_aggregate_status(batch_orders) -> str:
    aliases = {"CANCELED": "CANCELLED", "SUCCESS": "COMPLETED", "DONE": "COMPLETED"}
    states = {str(o.status or "PENDING").strip().upper() for o in batch_orders}
    states = {aliases.get(s, s) for s in states}
    if not states:
        return "PENDING"
    if states == {"COMPLETED"}:
        return "COMPLETED"
    if states <= {"EXPIRED", "CANCELLED", "REFUNDED"}:
        if "REFUNDED" in states:
            return "REFUNDED"
        return "CANCELLED" if "CANCELLED" in states else "EXPIRED"
    if states & {"PENDING", "WAITING_PAYMENT", "UNPAID", "PARTIAL_PAID"}:
        if states <= {"PENDING", "WAITING_PAYMENT", "UNPAID"}:
            return "PENDING"
        return "PARTIAL_PAID" if "PARTIAL_PAID" in states else "PARTIAL"
    if states & {"PROCESSING", "DISPATCHING"}:
        return "PROCESSING"
    if states & {"FAILED", "MANUAL_REVIEW"}:
        return "FAILED"
    if states == {"PAID"} or states == {"PAID", "COMPLETED"}:
        return "PAID"
    return "PARTIAL" if len(states) > 1 else "PENDING"


def batch_payment_confirmed(children):
    return bool(children) and all(
        _is_order_paid_status(o.status, getattr(o, "paid_at", None))
        for o in children
    )


def _is_order_paid_status(status_val, paid_at_val=None) -> bool:
    """Return True when an order status/paid_at indicates confirmed payment."""
    st = str(status_val or "PENDING").strip().upper()
    if st in ("REFUNDED", "UNPAID"):
        return False
    if st in ("PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS"):
        return True
    if paid_at_val and st not in ("PENDING", "WAITING_PAYMENT", "PARTIAL_PAID", "EXPIRED", "CANCELLED", "CANCELED"):
        return True
    return False


def build_public_lookup_item(order, db=None, public_base_url=None):
    """Build sanitized public lookup payload for /api/orders/lookup (no mother-site prices/IDs, DetachedInstance-safe)."""
    d = order.sanitize_for_client(exact_match=True) if hasattr(order, "sanitize_for_client") else sanitize_client_payload_dict(dict(order))
    show_vip = is_locket_vip_order(d, db=db)
    service_labels = {
        "hotlike": "Tăng Hot Liên Quân",
        "chungsuc": "Chung Sức Liên Quân",
        "locket": "Locket Gold VIP",
        "mxh": "Dịch Vụ MXH",
        "premium": "Tài Khoản Premium",
    }
    status_texts = {
        "PENDING": "Chờ thanh toán",
        "UNPAID": "Chờ thanh toán",
        "WAITING_PAYMENT": "Chờ thanh toán",
        "PARTIAL_PAID": "Thanh toán một phần",
        "PAID": "Đã thanh toán — Chờ xử lý",
        "WAITING_GIFT_CLAIM": "Đã thanh toán — Chờ người nhận mở quà",
        "PROCESSING": "Đang chạy hệ thống",
        "IN_PROGRESS": "Đang chạy hệ thống",
        "RUNNING": "Đang chạy hệ thống",
        "PARTIAL": "Hoàn thành một phần",
        "COORDINATING": PUBLIC_DISPATCHING_STATUS_TEXT,
        "PAID_PENDING": PUBLIC_DISPATCHING_STATUS_TEXT,
        "DISPATCHING": PUBLIC_DISPATCHING_STATUS_TEXT,
        "MANUAL_REVIEW": PUBLIC_DISPATCHING_STATUS_TEXT,
        "COMPLETED": "Hoàn thành",
        "DONE": "Hoàn thành",
        "SUCCESS": "Hoàn thành",
        "EXPIRED": "Đã hết hạn",
        "FAILED": "Thất bại",
        "CANCELLED": "Đã hủy",
        "CANCELED": "Đã hủy",
        "REFUNDED": "Đã hoàn tiền",
    }
    oid_val = str(d.get("order_id") or "").strip()
    stype_val = d.get("service_type") or ""
    uid_val = d.get("uid")
    zalo_val = d.get("zalo") or ""
    st = str(d.get("status") or "PENDING").strip().upper()
    raw_paid_at = (
        order._safe_attr("paid_at", None)
        if hasattr(order, "_safe_attr")
        else (getattr(order, "paid_at", None) if not isinstance(order, dict) else order.get("paid_at"))
    )
    if raw_paid_at is None:
        raw_paid_at = d.get("paid_at")
    is_paid = _is_order_paid_status(st, raw_paid_at)

    gift_info = get_gift_link_summary_by_order(db, oid_val) if oid_val else None
    has_gift_extra = bool(order.get_extra("is_gift")) if hasattr(order, "get_extra") else False
    has_gift_partner = str(d.get("partner_status") or "").strip().upper() == "GIFT_READY"
    has_gift_pending = any(
        str(d.get(fld) or "").strip().upper() == "GIFT_PENDING"
        for fld in ("target", "code", "username", "link", "uid")
    )
    is_gift_flag = bool(
        gift_info is not None
        or d.get("is_gift")
        or has_gift_extra
        or has_gift_partner
        or has_gift_pending
        or (oid_val and is_gift_order(db, order))
    )

    is_gift_waiting_claim = False
    gift_claim_status = None
    gift_status = None
    gift_claimed_at = None
    gift_url_val = None
    if is_gift_flag:
        if gift_info is not None:
            gift_claim_status = str(gift_info.get("claim_status") or "WAITING_PAYMENT").strip().upper()
            if gift_claim_status == "WAITING_PAYMENT" and is_paid:
                try:
                    sync_gift_status_from_order(db, oid_val)
                except Exception:
                    pass
                gift_claim_status = "READY"
        else:
            gift_claim_status = "READY" if is_paid else "WAITING_PAYMENT"

        if gift_claim_status == "CLAIMED":
            gift_status = "claimed"
        elif is_paid or gift_claim_status == "READY":
            gift_status = "waiting_claim"
        else:
            gift_status = "waiting_payment"

        is_gift_waiting_claim = bool(gift_claim_status in ("READY", "WAITING_PAYMENT"))
        if gift_claim_status == "CLAIMED" and gift_info is not None:
            gift_claimed_at = gift_info.get("claimed_at")

        raw_gift_tok = (
            (gift_info.get("gift_token") if gift_info else None)
            or d.get("gift_token")
            or (order.get_extra("gift_token") if hasattr(order, "get_extra") else None)
        )
        tok_str = str(raw_gift_tok or "").strip()
        if is_paid and tok_str:
            gift_url_val = f"{resolve_gift_public_base_url(public_base_url)}/gift/{tok_str}"
            d["gift_token"] = tok_str
        else:
            gift_url_val = None
            d.pop("gift_token", None)

        if is_gift_waiting_claim:
            show_vip = False
    else:
        d.pop("gift_token", None)

    raw_target = (
        d.get("uid")
        or d.get("code")
        or d.get("username")
        or d.get("link")
        or d.get("target")
        or ("" if is_gift_flag else d.get("zalo"))
        or ""
    )
    exp_ms = d.get("expires_at_ms")
    srv_ms = now_utc_ms()

    hp = order.get_extra("hotlike_progress") if hasattr(order, "get_extra") else d.get("hotlike_progress")
    safe_hp = _sanitize_hotlike_progress_for_client(hp) if isinstance(hp, dict) and hp else None

    if d.get("is_system_dispatching"):
        display_status_text = PUBLIC_DISPATCHING_STATUS_TEXT
    else:
        display_status_text = status_texts.get(st, st)
    if is_gift_flag and is_gift_waiting_claim and is_paid:
        display_status_text = "Đã thanh toán — Chờ người nhận mở quà"

    # Đơn Tăng Hot chỉ giữ Mã Liên Quân (UID), không lặp Tài khoản/Email (target)
    if str(stype_val).lower() == "hotlike":
        d["target"] = None
        if not d.get("code") and uid_val:
            d["code"] = uid_val

    if is_gift_flag:
        d["is_gift"] = True
        d["zalo"] = None
        d["zalo_masked"] = None

    tg_start_param = ""
    tg_link_url = ""
    if oid_val:
        try:
            from services.telegram_bot import build_telegram_start_param
            tg_start_param = build_telegram_start_param(oid_val)
        except Exception:
            tg_start_param = f"order_{oid_val}"
        try:
            from services.telegram_customer_service import build_telegram_order_deeplink
            tg_link_url = build_telegram_order_deeplink(oid_val)
        except Exception:
            tg_link_url = "https://t.me/huonglyai_bot?start=web"

    tracking_state = compute_public_order_tracking_state(
        d,
        is_gift_waiting_claim=is_gift_waiting_claim if is_gift_flag else False,
        gift_claim_status=gift_claim_status if is_gift_flag else None,
        is_gift_waiting=bool(is_gift_flag and is_gift_waiting_claim),
        log_unknown=True,
    )
    qty_val = int(d.get("quantity") or 0)
    d.update({
        "order_code": oid_val,
        "track_url": f"/track/{oid_val}" if oid_val else None,
        "telegram_start_param": tg_start_param or None,
        "telegram_link_url": tg_link_url or None,
        "service_label": service_labels.get(stype_val, "Dịch Vụ Số"),
        "target_masked": "" if (is_gift_flag and not raw_target) else mask_sensitive_target(raw_target, is_phone=(not is_gift_flag and raw_target == zalo_val)),
        "status_text": display_status_text,
        "show_locket_vip_config": show_vip,
        "is_gift": is_gift_flag,
        "gift_url": gift_url_val if is_gift_flag else None,
        "gift_status": gift_status if is_gift_flag else None,
        "gift_claim_status": gift_claim_status if is_gift_flag else None,
        "gift_claimed_at": gift_claimed_at if is_gift_flag else None,
        "is_gift_waiting_claim": is_gift_waiting_claim if is_gift_flag else False,
        "expires_at_ms": exp_ms,
        "server_time_ms": srv_ms,
        "hotlike_progress": None if is_gift_waiting_claim else safe_hp,
        "progress_percent": tracking_state["progress_percent"],
        "buff_percent": tracking_state["buff_percent"],
        "actual_delivered": tracking_state["actual_delivered"],
        "actual_remains": tracking_state["actual_remains"],
        "delivered": tracking_state["actual_delivered"] if qty_val > 0 else d.get("delivered"),
        "remains": tracking_state["actual_remains"] if qty_val > 0 else d.get("remains"),
        "progress": tracking_state["progress_percent"],
        "pipeline_step": tracking_state["pipeline_step"],
        "is_terminal_negative": tracking_state["is_terminal_negative"],
        "is_buff_order": tracking_state["is_buff_order"],
    })
    if not is_gift_flag or not is_paid:
        d["gift_url"] = None
        d.pop("gift_token", None)
    if not show_vip:
        d["dns_link"] = None
        d["module_link"] = None
        for _vip_k in (
            "signed_module_url",
            "signed_config_url",
            "shadowrocket_install_url",
            "shadowrocket_add_url",
            "video_guide_shadowrocket_url",
            "video_guide_module_url",
        ):
            d.pop(_vip_k, None)
    return sanitize_client_payload_dict(d, preserve_vip_links=show_vip)


def get_order_by_idempotency_key(conn, idempotency_key):
    """Return serialized order dict if an order with `idempotency_key` already exists."""
    key = str(idempotency_key or "").strip()[:64]
    if not key:
        return None
    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        order = db.query(Order).filter(Order.idempotency_key == key).first()
        return order.to_dict() if order else None
    finally:
        if own_session:
            db.close()


def find_reusable_pending_qr_order(conn, service_code, target, quantity, min_remaining_sec=45):
    """
    Find the latest PENDING order matching (service_code, target, quantity)
    with at least `min_remaining_sec` seconds left before expiry.
    Works across SQLite (naive datetimes) and Postgres/Supabase (tz-aware).
    """
    from sqlalchemy import or_

    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        sc = str(service_code or "").strip()
        tgt = str(target or "").strip()
        q_filters = [Order.status == "PENDING"]
        if sc:
            q_filters.append(or_(Order.service_type == sc, Order.package_id == sc))
        if tgt:
            q_filters.append(
                or_(
                    Order.uid == tgt,
                    Order.code == tgt,
                    Order.target == tgt,
                    Order.link == tgt,
                    Order.username == tgt,
                )
            )
        if quantity is not None:
            try:
                qty_int = int(quantity)
                q_filters.append(Order.quantity == qty_int)
            except (TypeError, ValueError):
                pass

        candidates = (
            db.query(Order)
            .filter(*q_filters)
            .order_by(Order.created_at.desc())
            .limit(10)
            .all()
        )
        now_ms = int(time.time() * 1000)
        min_ms = max(0, int(min_remaining_sec)) * 1000

        for order in candidates:
            exp_dt = order.expires_at or (
                order.created_at + timedelta(minutes=15) if order.created_at else None
            )
            exp_ms = dt_to_unix_ms(exp_dt) if exp_dt else None
            if exp_ms is not None and (exp_ms - now_ms) >= min_ms:
                return order
        return None
    finally:
        if own_session:
            db.close()


def _writable_data_dir():
    """data/ locally; /tmp/data on Vercel (read-only bundle). Never raises."""
    base = "/tmp" if os.environ.get("VERCEL") == "1" else os.path.dirname(os.path.abspath(__file__))
    data_dir = os.path.join(base, "data")
    try:
        os.makedirs(data_dir, exist_ok=True)
    except OSError as e:
        print(f"[data dir not writable] {e}")
    return data_dir


def _use_local_json_mirror():
    """Use local data/*.json mirror only in local SQLite dev, never /tmp on Vercel/Postgres."""
    if os.environ.get("VERCEL") == "1":
        return False
    return str(DATABASE_URL or "").startswith("sqlite")


def log_activation(uid, action_type, ip_address=None, user_agent=None, order_id=None, extra_info=None):
    """Ghi nhận log kích hoạt vào Database (Postgres/SQLite); mirror JSON chỉ khi chạy local."""
    if not uid:
        return

    # 1. DB Log (Primary source of truth - persistent across Vercel cold starts)
    db = SessionLocal()
    try:
        log_entry = ActivationLog(
            uid=str(uid).strip(),
            order_id=str(order_id).strip() if order_id else None,
            ip_address=str(ip_address).strip() if ip_address else None,
            user_agent=str(user_agent)[:255] if user_agent else None,
            action_type=str(action_type).strip(),
            timestamp=now_gmt7(),
            extra_info=str(extra_info) if extra_info else None
        )
        db.add(log_entry)
        db.commit()
    except Exception as e:
        db.rollback()
        print(f"[log_activation DB Error] {e}")
    finally:
        db.close()

    if not _use_local_json_mirror():
        return

    # 2. Local File JSON Log backup (dev only)
    json_path = os.path.join(_writable_data_dir(), "activation_logs.json")
    try:
        logs = []
        if os.path.exists(json_path):
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    logs = json.load(f)
                    if not isinstance(logs, list):
                        logs = []
            except Exception:
                logs = []
        logs.append({
            "uid": str(uid).strip(),
            "order_id": str(order_id).strip() if order_id else None,
            "ip_address": str(ip_address).strip() if ip_address else None,
            "user_agent": str(user_agent)[:255] if user_agent else None,
            "action_type": str(action_type).strip(),
            "timestamp": now_gmt7().strftime("%Y-%m-%d %H:%M:%S"),
            "extra_info": str(extra_info) if extra_info else None
        })
        # Keep recent 2000 logs in JSON
        if len(logs) > 2000:
            logs = logs[-2000:]
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(logs, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[log_activation JSON Error] {e}")


def check_uid_activation_limit(uid):
    """
    Rate limit: Giới hạn tối đa 5 lần kích hoạt lại/giờ hoặc 10 lần/ngày trên mỗi UID để chống chia sẻ link/spam.
    """
    if not uid:
        return True, ""
    clean_u = str(uid).strip()
    db = SessionLocal()
    try:
        now = now_gmt7()
        one_hour_ago = now - timedelta(hours=1)
        one_day_ago = now - timedelta(hours=24)

        # Count actions in 1 hour
        hour_count = db.query(ActivationLog).filter(
            ActivationLog.uid == clean_u,
            ActivationLog.timestamp >= one_hour_ago
        ).count()

        if hour_count >= 5:
            return False, f"UID này đã kích hoạt/tải {hour_count} lần trong 1 giờ qua (Tối đa 5 lần/giờ). Vui lòng chờ thêm trước khi thử lại!"

        # Count actions in 24 hours
        day_count = db.query(ActivationLog).filter(
            ActivationLog.uid == clean_u,
            ActivationLog.timestamp >= one_day_ago
        ).count()

        if day_count >= 10:
            return False, f"UID này đã kích hoạt {day_count} lần trong ngày (Tối đa 10 lần/ngày). Vui lòng liên hệ Admin để mở khóa!"

        return True, ""
    except Exception as e:
        try:
            db.rollback()
        except Exception:
            pass
        print(f"[check_uid_activation_limit Error] {e}")
        return True, ""
    finally:
        db.close()


def is_blacklisted(ip=None, phone=None):
    """Kiểm tra IP hoặc Phone có nằm trong Blacklist (ưu tiên DB ngoài trên Serverless)."""
    # 1. DB check (primary source of truth)
    db = SessionLocal()
    try:
        if ip:
            entry = db.query(Blacklist).filter_by(type="ip", value=str(ip).strip()).first()
            if entry:
                return True, entry.reason or "IP bị khóa do vi phạm quy định chống spam."
        if phone:
            entry = db.query(Blacklist).filter_by(type="phone", value=str(phone).strip()).first()
            if entry:
                return True, entry.reason or "Số điện thoại bị khóa do vi phạm quy định chống spam."
    finally:
        db.close()

    # 2. Local JSON fallback (local dev only)
    if _use_local_json_mirror():
        base_dir = os.path.dirname(os.path.abspath(__file__))
        json_path = os.path.join(base_dir, "data", "blacklist.json")
        if os.path.exists(json_path):
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    bl_data = json.load(f)
                    if ip and ip in bl_data.get("ips", []):
                        return True, "Địa chỉ IP nằm trong danh sách hạn chế do vi phạm quy định chống spam."
                    if phone and phone in bl_data.get("phones", []):
                        return True, "Số điện thoại nằm trong danh sách hạn chế do vi phạm quy định chống spam."
            except Exception:
                pass

    return False, ""


def add_to_blacklist(b_type, value, reason="Spam đơn hàng"):
    """Thêm IP hoặc Phone vào Blacklist (DB là chính; JSON chỉ mirror ở local)."""
    if not value:
        return
    clean_val = str(value).strip()
    clean_type = str(b_type).strip().lower()

    db = SessionLocal()
    try:
        existing = db.query(Blacklist).filter_by(type=clean_type, value=clean_val).first()
        if not existing:
            db.add(Blacklist(type=clean_type, value=clean_val, reason=reason, created_at=now_gmt7()))
            db.commit()
    except Exception as e:
        db.rollback()
        print(f"[add_to_blacklist DB Error] {e}")
    finally:
        db.close()

    if not _use_local_json_mirror():
        return

    json_path = os.path.join(_writable_data_dir(), "blacklist.json")

    try:
        bl_data = {"ips": [], "phones": []}
        if os.path.exists(json_path):
            with open(json_path, "r", encoding="utf-8") as f:
                bl_data = json.load(f)
        key = "ips" if clean_type == "ip" else "phones"
        if clean_val not in bl_data.get(key, []):
            bl_data.setdefault(key, []).append(clean_val)
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(bl_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[add_to_blacklist JSON Error] {e}")


DEFAULT_VIP_TIERS = [
    {"min_spent": 100_000, "discount_pct": 5, "tier": "SILVER", "name": "VIP Bạc", "badge_color": "#94a3b8"},
    {"min_spent": 300_000, "discount_pct": 10, "tier": "GOLD", "name": "VIP Vàng", "badge_color": "#f59e0b"},
]

# Every status an order can hold after its money arrived. Revenue, profit and KPI code must all use this
# one tuple, and count an order on its payment day (paid_at, or created_at when paid_at is missing).
PAID_STATUSES = ("PAID", "DISPATCHING", "PROCESSING", "COMPLETED", "DONE", "SUCCESS")

_VIP_PAID_STATUSES = (
    "PAID",
    "DISPATCHING",
    "PROCESSING",
    "WAITING_DELIVERY",
    "COMPLETED",
    "DONE",
    "SUCCESS",
)

_VIP_ACCENT_PALETTE = (
    ("stone", "#78716c"),
    ("bronze", "#b45309"),
    ("silver", "#94a3b8"),
    ("gold", "#c5a059"),
    ("champagne", "#d4af37"),
    ("platinum", "#a8a29e"),
    ("obsidian", "#475569"),
    ("diamond", "#38bdf8"),
    ("sovereign", "#a855f7"),
)

_VIP_ACCENT_LADDERS = {
    1: (3,),
    2: (2, 3),
    3: (1, 2, 3),
    4: (1, 2, 3, 7),
    5: (0, 1, 2, 3, 7),
    6: (0, 1, 2, 3, 5, 7),
    7: (0, 1, 2, 3, 4, 5, 7),
    8: (0, 1, 2, 3, 4, 5, 6, 7),
    9: (0, 1, 2, 3, 4, 5, 6, 7, 8),
}


def _normalize_vip_label_key(text: str) -> str:
    raw = str(text or "").strip().replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", raw)
    no_marks = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", no_marks).strip().lower()


def _derive_vip_tier_code(raw_tier, name: str, tier_index: int) -> str:
    explicit = str(raw_tier or "").strip()
    if explicit:
        return explicit
    folded = _normalize_vip_label_key(name)
    slug = re.sub(r"[^a-z0-9]+", "_", folded).strip("_").upper()
    return slug[:32] if slug else f"VIP_TIER_{tier_index}"


def _resolve_vip_accent_sequence(count: int) -> list[tuple[str, str]]:
    n = max(0, int(count or 0))
    if n == 0:
        return []
    if n in _VIP_ACCENT_LADDERS:
        return [_VIP_ACCENT_PALETTE[idx] for idx in _VIP_ACCENT_LADDERS[n]]
    max_pal = len(_VIP_ACCENT_PALETTE) - 1
    seq = []
    for i in range(n):
        pal_idx = int(round((i * max_pal) / max(1, n - 1)))
        pal_idx = max(0, min(max_pal, pal_idx))
        seq.append(_VIP_ACCENT_PALETTE[pal_idx])
    return seq


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", str(phone or ""))
    if digits.startswith("84") and len(digits) >= 10:
        digits = "0" + digits[2:]
    return digits


def _load_live_vip_config():
    cfg = None
    try:
        import sys
        app_mod = sys.modules.get("app")
        loader = getattr(app_mod, "load_config", None) if app_mod else None
        if callable(loader):
            cfg = loader()
    except Exception:
        cfg = None
    if not isinstance(cfg, dict):
        try:
            from config_manager import config_manager
            cfg = config_manager.load_config()
        except Exception:
            cfg = {}
    return cfg if isinstance(cfg, dict) else {}


def _normalize_vip_tier_list(raw_tiers) -> list[dict]:
    parsed = []
    if isinstance(raw_tiers, list):
        for t in raw_tiers:
            if not isinstance(t, dict):
                continue
            if t.get("min_spent") is None or t.get("discount_pct") is None:
                continue
            try:
                min_spent = max(0, int(t["min_spent"]))
                discount_pct = max(0, min(50, int(t["discount_pct"])))
            except (TypeError, ValueError):
                continue
            parsed.append({
                "min_spent": min_spent,
                "discount_pct": discount_pct,
                "raw_tier": str(t.get("tier") or "").strip(),
                "name": str(t.get("name") or "").strip() or f"VIP {discount_pct}%",
                "raw_badge_color": str(t.get("badge_color") or "").strip(),
                "raw_accent_tier": str(t.get("accent_tier") or "").strip().lower(),
            })
    if not parsed:
        for t in DEFAULT_VIP_TIERS:
            parsed.append({
                "min_spent": int(t["min_spent"]),
                "discount_pct": int(t["discount_pct"]),
                "raw_tier": str(t.get("tier") or "").strip(),
                "name": str(t.get("name") or "VIP").strip(),
                "raw_badge_color": str(t.get("badge_color") or "").strip(),
                "raw_accent_tier": str(t.get("accent_tier") or "").strip().lower(),
            })

    parsed.sort(key=lambda x: (x["min_spent"], x["discount_pct"]))
    accents = _resolve_vip_accent_sequence(len(parsed))
    out = []
    for idx, item in enumerate(parsed, start=1):
        default_accent, default_color = accents[idx - 1]
        accent_tier = item["raw_accent_tier"] or default_accent
        badge_color = item["raw_badge_color"] or default_color
        out.append({
            "tier_index": idx,
            "tier": _derive_vip_tier_code(item["raw_tier"], item["name"], idx),
            "name": item["name"],
            "min_spent": item["min_spent"],
            "discount_pct": item["discount_pct"],
            "accent_tier": accent_tier,
            "badge_color": badge_color,
        })
    return out


def _load_vip_tiers(cfg=None) -> list[dict]:
    """Load 100% dynamic VIP tiers from live config, sorted ascending by min_spent."""
    try:
        live_cfg = cfg if isinstance(cfg, dict) else _load_live_vip_config()
        raw_tiers = live_cfg.get("vip_tiers") if isinstance(live_cfg, dict) else None
        return _normalize_vip_tier_list(raw_tiers)
    except Exception:
        return _normalize_vip_tier_list(DEFAULT_VIP_TIERS)


def get_public_vip_tiers_payload(cfg=None) -> dict:
    """Return public edge-cacheable VIP tiers payload sorted ascending by min_spent."""
    live_cfg = cfg if isinstance(cfg, dict) else _load_live_vip_config()
    vip_enabled = live_cfg.get("vip_enabled", True) is not False
    tiers = _load_vip_tiers(cfg=live_cfg)
    raw_max = max((int(t["discount_pct"]) for t in tiers), default=0)
    max_discount_pct = raw_max if vip_enabled else 0
    public_tiers = [
        {
            "tier_index": int(t["tier_index"]),
            "tier": str(t["tier"]),
            "name": str(t["name"]),
            "min_spent": int(t["min_spent"]),
            "discount_pct": int(t["discount_pct"]),
            "accent_tier": str(t["accent_tier"]),
            "badge_color": str(t["badge_color"]),
        }
        for t in tiers
    ]
    return {
        "ok": True,
        "vip_enabled": vip_enabled,
        "max_discount_pct": max_discount_pct,
        "tiers": public_tiers,
    }


def _compute_vip_progress(total_spent: int, current_min: int, next_tier) -> tuple[int, float | int, bool]:
    if not next_tier:
        return 0, 100, True
    next_min = int(next_tier.get("min_spent") or 0)
    needed = max(0, next_min - total_spent)
    span = next_min - current_min
    if span > 0:
        raw_pct = ((total_spent - current_min) * 100.0) / span
        pct = round(max(0.0, min(100.0, raw_pct)), 1)
    else:
        pct = 100.0 if needed == 0 else 0.0
    if pct == int(pct):
        pct = int(pct)
    return needed, pct, False


def _match_override_tier(ov_tier: str, tiers: list[dict]):
    if not ov_tier:
        return None
    ov_up = ov_tier.upper()
    ov_low = ov_tier.lower()
    ov_folded = _normalize_vip_label_key(ov_tier)
    for t in tiers:
        if (
            str(t.get("tier") or "").strip().upper() == ov_up
            or str(t.get("name") or "").strip().lower() == ov_low
            or _normalize_vip_label_key(t.get("name") or "") == ov_folded
        ):
            return t
    return None


def get_vip_discount(conn=None, phone: str = "", uid: str = "") -> dict:
    """
    Tính chiết khấu VIP tự động từ tổng chi tiêu đơn đã thanh toán theo SĐT Zalo hoặc UID.
    Đọc 100% danh sách hạng VIP động cấu hình tại /admin/settings (sắp xếp tăng dần theo min_spent).
    """
    cfg = _load_live_vip_config()
    vip_enabled = cfg.get("vip_enabled", True) is not False
    norm_phone = normalize_phone(phone)
    norm_uid = str(uid or "").strip()
    tiers = _load_vip_tiers(cfg=cfg)
    lowest_tier = tiers[0] if tiers else _normalize_vip_tier_list(DEFAULT_VIP_TIERS)[0]

    if not vip_enabled:
        return {
            "tier": "STANDARD",
            "tier_label": "Thành viên",
            "tier_name": "Thành viên",
            "current_tier_name": "Thành viên",
            "current_discount_pct": 0,
            "discount_pct": 0,
            "discount_percent": 0,
            "total_spent": 0,
            "next_tier_name": None,
            "next_tier_min_spent": 0,
            "next_tier_discount_pct": 0,
            "next_tier_needed": 0,
            "amount_to_next_tier": 0,
            "progress_pct": 0,
            "is_max_tier": False,
            "current_tier_index": 0,
            "next_tier_index": None,
            "badge_color": "#64748b",
            "accent_tier": "stone",
            "is_vip": False,
            "is_vip_override": False,
            "vip_enabled": False,
        }

    if not norm_phone and not norm_uid:
        return {
            "tier": "STANDARD",
            "tier_label": "Thành viên",
            "tier_name": "Thành viên",
            "current_tier_name": "Thành viên",
            "current_discount_pct": 0,
            "discount_pct": 0,
            "discount_percent": 0,
            "total_spent": 0,
            "next_tier_name": lowest_tier["name"],
            "next_tier_min_spent": lowest_tier["min_spent"],
            "next_tier_discount_pct": lowest_tier["discount_pct"],
            "next_tier_needed": lowest_tier["min_spent"],
            "amount_to_next_tier": lowest_tier["min_spent"],
            "progress_pct": 0,
            "is_max_tier": False,
            "current_tier_index": 0,
            "next_tier_index": lowest_tier["tier_index"],
            "badge_color": "#64748b",
            "accent_tier": "stone",
            "is_vip": False,
            "is_vip_override": False,
            "vip_enabled": True,
        }

    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        from sqlalchemy import or_, func
        match_conds = []
        if norm_phone:
            match_conds.append(Order.zalo == norm_phone)
        if norm_uid:
            match_conds.extend([
                func.trim(Order.uid) == norm_uid,
                func.trim(Order.code) == norm_uid,
                func.trim(Order.target) == norm_uid,
            ])
        paid_orders = db.query(Order).filter(
            Order.status.in_(_VIP_PAID_STATUSES),
            or_(*match_conds),
        ).all()
        total_spent = sum(int(o.amount or 0) for o in paid_orders)
        override_row = None
        if norm_phone:
            try:
                if own_session:
                    override_row = (
                        db.query(CustomerNoteVip)
                        .filter(CustomerNoteVip.zalo_phone == norm_phone)
                        .first()
                    )
                else:
                    with db.begin_nested():
                        override_row = (
                            db.query(CustomerNoteVip)
                            .filter(CustomerNoteVip.zalo_phone == norm_phone)
                            .first()
                        )
            except Exception:
                if own_session:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                override_row = None
    finally:
        if own_session:
            db.close()

    matched_tier = None
    next_tier = None
    for t in tiers:
        if total_spent >= t["min_spent"]:
            matched_tier = t
        elif next_tier is None:
            next_tier = t

    auto_tier_key = matched_tier["tier"] if matched_tier else "STANDARD"
    auto_tier_label = matched_tier["name"] if matched_tier else "Thành viên"
    auto_pct = int(matched_tier["discount_pct"]) if matched_tier else 0
    auto_color = matched_tier["badge_color"] if matched_tier else "#64748b"
    auto_accent = matched_tier["accent_tier"] if matched_tier else "stone"
    auto_index = int(matched_tier["tier_index"]) if matched_tier else 0
    auto_min = int(matched_tier["min_spent"]) if matched_tier else 0

    # Apply CRM VIP Override (if configured for this Zalo phone) — take higher discount!
    ov_tier = str(getattr(override_row, "vip_override_tier", "") or "").strip() if override_row else ""
    ov_pct_raw = getattr(override_row, "vip_override_discount_pct", None) if override_row else None
    has_override = bool(ov_tier or ov_pct_raw is not None)
    if has_override:
        ov_matched = _match_override_tier(ov_tier, tiers)
        ov_pct = 0
        if ov_pct_raw is not None:
            try:
                ov_pct = max(0, min(50, int(ov_pct_raw)))
            except (TypeError, ValueError):
                ov_pct = 0
        elif ov_matched is not None:
            ov_pct = int(ov_matched.get("discount_pct") or 0)

        if ov_pct >= auto_pct and (ov_pct > 0 or ov_tier):
            final_pct = max(auto_pct, ov_pct)
            max_cfg_pct = max((int(t["discount_pct"]) for t in tiers), default=0)
            if ov_matched is not None:
                final_tier_key = str(ov_matched["tier"])
                final_label = str(ov_matched["name"])
                final_color = str(ov_matched["badge_color"])
                final_accent = str(ov_matched["accent_tier"])
                final_index = int(ov_matched["tier_index"])
                ov_next = next(
                    (t for t in tiers if t["tier_index"] > final_index and t["discount_pct"] > final_pct),
                    None,
                )
            else:
                final_tier_key = "CUSTOM_VIP"
                final_label = ov_tier or f"VIP Đặc Cách ({final_pct}%)"
                final_color = "#c5a059" if final_pct >= max_cfg_pct else "#38bdf8"
                final_accent = "sovereign" if final_pct >= max_cfg_pct else "champagne"
                final_index = len(tiers) if (tiers and final_pct >= max_cfg_pct) else auto_index
                ov_next = next(
                    (t for t in tiers if t["discount_pct"] > final_pct and t["min_spent"] > total_spent),
                    None,
                )

            base_min = int(ov_matched["min_spent"]) if ov_matched is not None else auto_min
            if total_spent < base_min:
                base_min = 0
            needed, progress_pct, is_max_tier = _compute_vip_progress(total_spent, base_min, ov_next)
            return {
                "tier": final_tier_key,
                "tier_label": final_label,
                "tier_name": final_label,
                "current_tier_name": final_label,
                "current_discount_pct": final_pct,
                "discount_pct": final_pct,
                "discount_percent": final_pct,
                "total_spent": total_spent,
                "next_tier_name": ov_next["name"] if ov_next else None,
                "next_tier_min_spent": int(ov_next["min_spent"]) if ov_next else 0,
                "next_tier_discount_pct": int(ov_next["discount_pct"]) if ov_next else 0,
                "next_tier_needed": needed,
                "amount_to_next_tier": needed,
                "progress_pct": progress_pct,
                "is_max_tier": is_max_tier,
                "current_tier_index": final_index,
                "next_tier_index": int(ov_next["tier_index"]) if ov_next else None,
                "badge_color": final_color,
                "accent_tier": final_accent,
                "is_vip": final_pct > 0,
                "is_vip_override": True,
                "vip_enabled": True,
            }

    if matched_tier:
        needed, progress_pct, is_max_tier = _compute_vip_progress(total_spent, auto_min, next_tier)
        return {
            "tier": auto_tier_key,
            "tier_label": auto_tier_label,
            "tier_name": auto_tier_label,
            "current_tier_name": auto_tier_label,
            "current_discount_pct": auto_pct,
            "discount_pct": auto_pct,
            "discount_percent": auto_pct,
            "total_spent": total_spent,
            "next_tier_name": next_tier["name"] if next_tier else None,
            "next_tier_min_spent": int(next_tier["min_spent"]) if next_tier else 0,
            "next_tier_discount_pct": int(next_tier["discount_pct"]) if next_tier else 0,
            "next_tier_needed": needed,
            "amount_to_next_tier": needed,
            "progress_pct": progress_pct,
            "is_max_tier": is_max_tier,
            "current_tier_index": auto_index,
            "next_tier_index": int(next_tier["tier_index"]) if next_tier else None,
            "badge_color": auto_color,
            "accent_tier": auto_accent,
            "is_vip": auto_pct > 0,
            "is_vip_override": False,
            "vip_enabled": True,
        }

    target_next = next_tier if next_tier else lowest_tier
    needed, progress_pct, _ = _compute_vip_progress(total_spent, 0, target_next)
    return {
        "tier": "STANDARD",
        "tier_label": "Thành viên",
        "tier_name": "Thành viên",
        "current_tier_name": "Thành viên",
        "current_discount_pct": 0,
        "discount_pct": 0,
        "discount_percent": 0,
        "total_spent": total_spent,
        "next_tier_name": target_next["name"] if target_next else None,
        "next_tier_min_spent": int(target_next["min_spent"]) if target_next else 0,
        "next_tier_discount_pct": int(target_next["discount_pct"]) if target_next else 0,
        "next_tier_needed": needed,
        "amount_to_next_tier": needed,
        "progress_pct": progress_pct,
        "is_max_tier": False,
        "current_tier_index": 0,
        "next_tier_index": int(target_next["tier_index"]) if target_next else None,
        "badge_color": "#64748b",
        "accent_tier": "stone",
        "is_vip": False,
        "is_vip_override": False,
        "vip_enabled": True,
    }


def _parse_order_extra_safe(order_obj) -> dict:
    raw = getattr(order_obj, "extra_data", None)
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {}


def estimate_order_partner_cost(order_obj, cfg: dict = None, extra: dict = None) -> int:
    """Resolve explicit partner_cost_amount/cost_amount or interpolate accurately from live config."""
    ex = extra if isinstance(extra, dict) else _parse_order_extra_safe(order_obj)
    explicit_extra = ex.get("partner_cost_amount")
    if explicit_extra is not None:
        try:
            v = int(round(float(explicit_extra)))
            if v > 0 or (v == 0 and ex.get("stock_cost_verified") is True):
                return v
        except (TypeError, ValueError):
            pass

    direct_cost = int(getattr(order_obj, "cost_amount", 0) or 0)
    if direct_cost > 0:
        return direct_cost

    cfg_map = cfg if isinstance(cfg, dict) else {}
    stype = str(getattr(order_obj, "service_type", "") or "").strip().lower()
    pkg_id = str(getattr(order_obj, "package_id", "") or "").strip()
    pkg_type = str(getattr(order_obj, "package_type", "") or "").strip().lower()
    qty = max(0, int(getattr(order_obj, "quantity", 0) or 0))

    if stype == "chungsuc":
        an_cfg = cfg_map.get("autonhanh") if isinstance(cfg_map.get("autonhanh"), dict) else {}
        xu_per_pack = max(0, int(an_cfg.get("price_per_pack_xu") or 760))
        pack_map = {
            "ruong_1": 1,
            "ruong_2": 4,
            "ruong_ss": 4,
            "full_3_ruong": 9,
            "san_sss_700": 27,
            "goi_1k2_sss": 32,
        }
        packs = pack_map.get(pkg_id.lower()) or pack_map.get(pkg_type)
        if not packs:
            explicit_packs = int(ex.get("packs") or ex.get("custom_packs") or 0)
            if explicit_packs > 0:
                packs = explicit_packs
            elif 0 < qty <= 50:
                packs = qty
            elif qty > 50:
                packs = max(1, (qty + 37) // 38)
            else:
                packs = 1
        return packs * xu_per_pack

    if stype == "hotlike":
        hl_cfg = cfg_map.get("hotlike_services") if isinstance(cfg_map.get("hotlike_services"), dict) else {}
        hl_key = str(ex.get("hotlike_type") or pkg_id or pkg_type or "fire").strip().lower()
        svc_cfg = hl_cfg.get(hl_key) if isinstance(hl_cfg.get(hl_key), dict) else {}
        mother_per_1k = int(svc_cfg.get("mother_price_per_thousand") or 0)
        if mother_per_1k <= 0:
            tiers = svc_cfg.get("price_tiers") if isinstance(svc_cfg.get("price_tiers"), list) else []
            for t in tiers:
                if isinstance(t, dict) and int(t.get("quantity") or 0) > 0 and int(t.get("provider_cost") or 0) > 0:
                    mother_per_1k = int(round((int(t["provider_cost"]) * 1000) / int(t["quantity"])))
                    break
        if mother_per_1k <= 0:
            mother_per_1k = 1000
        eff_qty = qty or int(ex.get("quantity") or 0)
        return int(round((eff_qty * mother_per_1k) / 1000.0)) if eff_qty > 0 else 0

    if stype == "mxh":
        tt_cfg = cfg_map.get("tangtim") if isinstance(cfg_map.get("tangtim"), dict) else {}
        margin_pct = float(tt_cfg.get("margin_percent") if tt_cfg.get("margin_percent") is not None else 50.0)
        sid = str(ex.get("service_id") or pkg_id or "").strip()
        mxh_list = []
        for list_key in ("services", "mxh_services", "featured_packages"):
            if isinstance(cfg_map.get(list_key), list):
                mxh_list.extend(cfg_map[list_key])
        rate_cost_1k = 0.0
        for s in mxh_list:
            if not isinstance(s, dict):
                continue
            from services.tangtim_client import resolve_tangtim_service_id
            if sid in {str(s.get("id") or "").strip(), str(s.get("service_id") or "").strip(), str(resolve_tangtim_service_id(s) or "")}:
                if s.get("base_price") or s.get("cost_price"):
                    # TangTim sync stores VND per unit, not per thousand.
                    rate_cost_1k = float(s.get("base_price") or s.get("cost_price")) * 1000
                elif s.get("cost_vnd_per_1k") or s.get("provider_rate_vnd") or s.get("rate_vnd"):
                    rate_cost_1k = float(s.get("cost_vnd_per_1k") or s.get("provider_rate_vnd") or s.get("rate_vnd") or 0)
                elif s.get("price_per_1k") or s.get("sale_price_per_1k"):
                    sale_1k = float(s.get("price_per_1k") or s.get("sale_price_per_1k") or 0)
                    rate_cost_1k = sale_1k / (1.0 + max(0.0, margin_pct) / 100.0)
                break
        if rate_cost_1k > 0 and qty > 0:
            return int(round((rate_cost_1k * qty) / 1000.0))
        gross_est = int(getattr(order_obj, "amount", 0) or 0) + int(ex.get("voucher_discount") or 0)
        if gross_est > 0 and margin_pct > 0:
            return int(round(gross_est / (1.0 + margin_pct / 100.0)))
        return 0

    if stype == "locket":
        lk_pkgs = cfg_map.get("locket_packages") if isinstance(cfg_map.get("locket_packages"), dict) else {}
        p_cfg = lk_pkgs.get(pkg_type or pkg_id) if isinstance(lk_pkgs.get(pkg_type or pkg_id), dict) else {}
        return max(0, int(p_cfg.get("cost_price") or p_cfg.get("provider_cost") or p_cfg.get("cost") or 0)) * max(1, qty)

    if stype == "premium":
        prem_svcs = cfg_map.get("premium_services") if isinstance(cfg_map.get("premium_services"), dict) else {}
        plat = str(ex.get("platform") or "").strip().lower()
        p_svc = prem_svcs.get(plat) if isinstance(prem_svcs.get(plat), dict) else {}
        p_pkgs = p_svc.get("packages") if isinstance(p_svc.get("packages"), dict) else {}
        p_pkg = p_pkgs.get(pkg_id) if isinstance(p_pkgs.get(pkg_id), dict) else {}
        return max(0, int(p_pkg.get("cost_price") or p_pkg.get("provider_cost") or p_pkg.get("cost") or 0)) * max(1, qty)

    return 0


def extract_order_financials(order_obj, cfg: dict = None) -> dict:
    """Decompose an order into gross_amount, voucher_used_amount, cash_paid_amount, partner_cost_amount, real_net_profit."""
    ex = _parse_order_extra_safe(order_obj)
    is_gc = bool(ex.get("is_giftcode")) or str(getattr(order_obj, "order_id", "") or "").upper().startswith("GC")
    if is_gc:
        cash_paid = 0
        voucher_used = 0
        gross = 0
        partner_cost = estimate_order_partner_cost(order_obj, cfg=cfg, extra=ex)
        return {
            "gross_amount": 0,
            "voucher_used_amount": 0,
            "cash_paid_amount": 0,
            "partner_cost_amount": partner_cost,
            "real_net_profit": -partner_cost,
            "is_giftcode": True,
        }
    raw_cash = ex.get("cash_paid_amount")
    cash_paid = max(0, int(raw_cash if raw_cash is not None else (getattr(order_obj, "amount", 0) or 0)))

    raw_vouch = ex.get("voucher_used_amount")
    if raw_vouch is None:
        raw_vouch = ex.get("voucher_discount")
    voucher_used = max(0, int(raw_vouch or 0))

    raw_gross = ex.get("gross_amount")
    if raw_gross is None:
        raw_gross = ex.get("item_amount")
    gross = max(cash_paid + voucher_used, int(raw_gross or 0))

    partner_cost = estimate_order_partner_cost(order_obj, cfg=cfg, extra=ex)
    net_profit = cash_paid - partner_cost
    return {
        "gross_amount": gross,
        "voucher_used_amount": voucher_used,
        "cash_paid_amount": cash_paid,
        "partner_cost_amount": partner_cost,
        "real_net_profit": net_profit,
        "cost_verified": bool(ex.get("stock_cost_verified")),
    }


def _make_empty_profit_bucket():
    svcs = ("chungsuc", "hotlike", "locket", "mxh", "premium", "digital_stock")
    return {
        "cash_revenue": 0,
        "voucher_revenue": 0,
        "gross_revenue": 0,
        "cost": 0,
        "paid_orders": 0,
        "unknown_cost_orders": 0,
        "unknown_cost_cash": 0,
        "voucher_orders_count": 0,
        "by_service": {
            s: {
                "service": s,
                "orders": 0,
                "cash_revenue": 0,
                "voucher_revenue": 0,
                "gross_revenue": 0,
                "cost": 0,
                "unknown_cost_orders": 0,
                "unknown_cost_cash": 0,
            }
            for s in svcs
        },
    }


def _finalize_profit_bucket(bucket: dict) -> dict:
    cash_rev = int(bucket["cash_revenue"])
    vouch_rev = int(bucket["voucher_revenue"])
    gross_rev = int(bucket["gross_revenue"])
    cost = int(bucket["cost"])
    # An order without a recorded cost is not pure profit: leave its revenue out of the known profit, and
    # report no net profit at all until every cost is known.
    unknown = int(bucket["unknown_cost_orders"])
    known_profit = cash_rev - int(bucket["unknown_cost_cash"]) - cost
    # Profit is cash only, so the margin is measured against cash revenue as well.
    margin_pct = round((known_profit * 100.0) / cash_rev, 1) if cash_rev > 0 else 0.0

    svc_out = {}
    top_svc = None
    top_profit = 0
    for sk, sb in bucket["by_service"].items():
        s_cash = int(sb["cash_revenue"])
        s_vouch = int(sb["voucher_revenue"])
        s_gross = int(sb["gross_revenue"])
        s_cost = int(sb["cost"])
        s_unknown = int(sb["unknown_cost_orders"])
        s_profit = s_cash - int(sb["unknown_cost_cash"]) - s_cost
        s_margin = round((s_profit * 100.0) / s_cash, 1) if s_cash > 0 else 0.0
        if s_profit > top_profit and sb["orders"] > 0:
            top_profit = s_profit
            top_svc = sk
        svc_out[sk] = {
            "service": sk,
            "orders": int(sb["orders"]),
            "cash_revenue": s_cash,
            "voucher_revenue": s_vouch,
            "gross_revenue": s_gross,
            "cost": s_cost,
            "real_net_profit": None if s_unknown else s_profit,
            "known_cost_net_profit": s_profit,
            "profit_margin_pct": None if s_unknown else s_margin,
            "unknown_cost_orders": s_unknown,
            "cash_revenue_formatted": format_currency_vnd(s_cash),
            "cost_formatted": format_currency_vnd(s_cost),
            "profit_formatted": format_currency_vnd(s_profit),
            "is_top_profit": False,
        }
    if top_svc and top_svc in svc_out:
        svc_out[top_svc]["is_top_profit"] = True

    return {
        "revenue": cash_rev,
        "cash_revenue": cash_rev,
        "voucher_revenue": vouch_rev,
        "gross_revenue": gross_rev,
        "cost": cost,
        "profit": known_profit,
        "real_net_profit": None if unknown else known_profit,
        "known_cost_net_profit": known_profit,
        "profit_margin_pct": None if unknown else margin_pct,
        "unknown_cost_orders": unknown,
        "paid_orders": int(bucket["paid_orders"]),
        "voucher_orders_count": int(bucket["voucher_orders_count"]),
        "cash_revenue_formatted": format_currency_vnd(cash_rev),
        "voucher_revenue_formatted": format_currency_vnd(vouch_rev),
        "gross_revenue_formatted": format_currency_vnd(gross_rev),
        "cost_formatted": format_currency_vnd(cost),
        "profit_formatted": format_currency_vnd(known_profit),
        "top_service_key": top_svc,
        "by_service": svc_out,
    }


PROFIT_PAID_STATUSES = PAID_STATUSES


def _is_order_cost_unknown(stype: str, fin: dict) -> bool:
    """Paid order whose partner cost nobody entered, so its profit cannot be computed."""
    return (
        stype in ("chungsuc", "hotlike", "locket", "mxh", "premium", "digital_stock")
        and fin["partner_cost_amount"] <= 0
        and not fin.get("cost_verified")
    )


def _order_profit_periods(order, now_vn) -> tuple:
    """Profit periods an order is counted in, by payment time (creation time as a fallback)."""
    dt = getattr(order, "paid_at", None) or getattr(order, "created_at", None)
    if not dt:
        return ("all_time",)
    dt_vn = dt.astimezone(VN_TZ) if dt.tzinfo is not None else dt.replace(tzinfo=VN_TZ)
    if (dt_vn.year, dt_vn.month) != (now_vn.year, now_vn.month):
        return ("all_time",)
    return ("all_time", "month", "today") if dt_vn.date() == now_vn.date() else ("all_time", "month")


def list_unknown_cost_order_ids(db, period: str = "all_time", service: str = "", cfg: dict = None, limit: int = 500) -> list:
    """Newest orders behind ``unknown_cost_orders`` of get_profit_summary for the same period."""
    if cfg is None:
        try:
            from config_manager import config_manager
            cfg = config_manager.load_config() or {}
        except Exception:
            cfg = {}
    query = db.query(Order).filter(Order.status.in_(PROFIT_PAID_STATUSES))
    if service:
        query = query.filter(Order.service_type == service)
    now_vn = now_gmt7()
    found = []
    for order in query.order_by(Order.created_at.desc()):
        if period not in _order_profit_periods(order, now_vn):
            continue
        stype = str(order.service_type or "").strip().lower()
        if _is_order_cost_unknown(stype, extract_order_financials(order, cfg=cfg)):
            found.append(order.order_id)
            if len(found) >= limit:
                break
    return found


def _refunded_partner_costs(db, now_vn, cfg: dict) -> dict:
    """{period: (orders, cost)} of refunded orders already placed with a partner that did not cancel them.

    Reported next to the profit rather than subtracted from it: the shop may still get this money back.
    """
    totals = {}
    rows = db.query(Order).filter(
        Order.status == "REFUNDED", Order.partner_order_id.isnot(None), Order.partner_order_id != ""
    )
    for order in rows:
        if str(order.partner_status or "").upper() in ("REFUNDED", "CANCELLED", "CANCELED", "FAILED"):
            continue
        cost = estimate_order_partner_cost(order, cfg=cfg)
        for period in _order_profit_periods(order, now_vn):
            count, total = totals.get(period, (0, 0))
            totals[period] = (count + 1, total + cost)
    return totals


def get_profit_summary(conn=None, orders=None, cfg: dict = None) -> dict:
    """Tính đầy đủ 3 dòng tiền (Thực thu VietQR, Voucher, Lãi ròng thực sau giá vốn) cho Hôm nay / Tháng này / Toàn thời gian & 5 mảng dịch vụ."""
    own_session = conn is None and orders is None
    db = SessionLocal() if own_session else conn
    try:
        if cfg is None:
            try:
                from config_manager import config_manager
                cfg = config_manager.load_config() or {}
            except Exception:
                cfg = {}

        now_vn = now_gmt7()
        paid_statuses = set(PROFIT_PAID_STATUSES)

        if orders is not None:
            paid_orders = [
                o for o in orders
                if str(getattr(o, "status", "") or "").strip().upper() in paid_statuses
            ]
        else:
            paid_orders = db.query(Order).filter(
                Order.status.in_(list(paid_statuses))
            ).all()

        b_today = _make_empty_profit_bucket()
        b_month = _make_empty_profit_bucket()
        b_all = _make_empty_profit_bucket()

        def _add_to_bucket(bucket: dict, stype: str, fin: dict):
            is_gc = bool(fin.get("is_giftcode"))
            bucket["cash_revenue"] += fin["cash_paid_amount"]
            bucket["voucher_revenue"] += fin["voucher_used_amount"]
            bucket["gross_revenue"] += fin["gross_amount"]
            bucket["cost"] += fin["partner_cost_amount"]
            unknown = _is_order_cost_unknown(stype, fin)
            if unknown:
                bucket["unknown_cost_orders"] += 1
                bucket["unknown_cost_cash"] += fin["cash_paid_amount"]
            if not is_gc:
                bucket["paid_orders"] += 1
            if fin["voucher_used_amount"] > 0:
                bucket["voucher_orders_count"] += 1
            if stype in bucket["by_service"]:
                sb = bucket["by_service"][stype]
                if not is_gc:
                    sb["orders"] += 1
                sb["cash_revenue"] += fin["cash_paid_amount"]
                sb["voucher_revenue"] += fin["voucher_used_amount"]
                sb["gross_revenue"] += fin["gross_amount"]
                sb["cost"] += fin["partner_cost_amount"]
                if unknown:
                    sb["unknown_cost_orders"] += 1
                    sb["unknown_cost_cash"] += fin["cash_paid_amount"]

        for o in paid_orders:
            stype = str(getattr(o, "service_type", "") or "").strip().lower()
            fin = extract_order_financials(o, cfg=cfg)
            for period in _order_profit_periods(o, now_vn):
                _add_to_bucket({"all_time": b_all, "month": b_month, "today": b_today}[period], stype, fin)

        out = {
            "today": _finalize_profit_bucket(b_today),
            "month": _finalize_profit_bucket(b_month),
            "all_time": _finalize_profit_bucket(b_all),
        }
        refunded = _refunded_partner_costs(db, now_vn, cfg) if db is not None else {}
        for period, block in out.items():
            count, cost = refunded.get(period, (0, 0))
            block["refunded_partner_orders"] = count
            block["refunded_partner_cost"] = cost
            block["refunded_partner_cost_formatted"] = format_currency_vnd(cost)
        return out
    finally:
        if own_session and db is not None:
            db.close()


def get_vip_tier(phone, uid=""):
    """Backward-compatible wrapper delegating to get_vip_discount."""
    return get_vip_discount(None, phone=phone, uid=uid)


def _is_sa_session(conn) -> bool:
    """Return True if conn is a SQLAlchemy Session/scoped_session rather than a raw DBAPI connection."""
    return hasattr(conn, "query")


def _db_ph(conn) -> str:
    """Return parameter placeholder for raw DBAPI connection."""
    if getattr(conn, "is_postgres", False):
        return "%s"

    dialect = getattr(getattr(conn, "dialect", None), "name", "")
    driver_module = type(conn).__module__.lower()
    if dialect in ("postgres", "postgresql") or any(
        name in driver_module for name in ("pg8000", "psycopg")
    ):
        return "%s"
    return "?"


def _row_val(row, idx, key):
    """Extract column value from either tuple/sqlite3.Row or dict-like cursor row."""
    if row is None:
        return None
    if isinstance(row, dict):
        return row.get(key)
    try:
        return row[idx]
    except (KeyError, IndexError, TypeError):
        return getattr(row, key, None)


def _parse_dt_vn(dt_val):
    """Parse datetime or ISO/SQL timestamp string into VN_TZ (UTC+7)."""
    if dt_val is None:
        return None
    if isinstance(dt_val, str):
        s = dt_val.strip()
        if not s:
            return None
        try:
            dt_val = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            try:
                dt_val = datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                return None
    if not isinstance(dt_val, datetime):
        return None
    if dt_val.tzinfo is not None:
        return dt_val.astimezone(VN_TZ)
    return dt_val.replace(tzinfo=VN_TZ)


def _dt_to_iso(dt_val):
    """Format a datetime or timestamp string into an ISO 8601 string."""
    if dt_val is None:
        return None
    if isinstance(dt_val, datetime):
        return dt_val.isoformat()
    parsed = _parse_dt_vn(dt_val)
    if parsed is not None:
        return parsed.isoformat()
    s = str(dt_val).strip()
    return s or None


def _generate_unique_refund_code(exists_fn) -> str:
    """Generate a unique RF + 8 uppercase hex characters code."""
    for _ in range(10):
        candidate = "RF" + secrets.token_hex(4).upper()
        if not exists_fn(candidate):
            return candidate
    return "RF" + secrets.token_hex(4).upper()


def _parse_voucher_usage_history(raw) -> list:
    """Safely parse refund voucher usage_history JSON into a list of dicts."""
    if not raw:
        return []
    if isinstance(raw, list):
        return [dict(item) for item in raw if isinstance(item, dict)]
    try:
        parsed = json.loads(str(raw))
        if isinstance(parsed, list):
            return [dict(item) for item in parsed if isinstance(item, dict)]
    except Exception:
        pass
    return []


def _resolve_voucher_balances(amount, initial_amount, remaining_amount, used_amount, status, usage_history):
    """Normalize legacy and multi-use voucher balances into (init_amt, rem_amt, used_amt, history)."""
    st = str(status or "ACTIVE").strip().upper()
    hist = _parse_voucher_usage_history(usage_history)
    hist_used = sum(
        max(0, int(h.get("deducted_amount") or 0))
        for h in hist
        if not h.get("released") and str(h.get("type") or "").strip().upper() not in ("TOPUP", "REFUND")
    )
    if initial_amount is None or int(initial_amount or 0) <= 0:
        if st == "USED":
            init_amt = max(int(amount or 0), hist_used, int(used_amount or 0))
            rem_amt = 0
            used_amt = init_amt
        else:
            rem_val = int(remaining_amount) if remaining_amount is not None else int(amount or 0)
            rem_amt = max(0, rem_val)
            used_val = max(int(used_amount or 0), hist_used)
            init_amt = max(rem_amt + used_val, int(amount or 0))
            used_amt = max(0, init_amt - rem_amt)
    else:
        init_amt = max(0, int(initial_amount))
        if st == "USED" and remaining_amount is None:
            rem_amt = 0
        else:
            rem_raw = int(remaining_amount) if remaining_amount is not None else int(amount or 0)
            rem_amt = max(0, min(init_amt, rem_raw))
        used_amt = max(0, init_amt - rem_amt)
    return init_amt, rem_amt, used_amt, hist


def _refund_voucher_row_to_dict(row) -> dict:
    """Convert a raw DBAPI refund_vouchers row into the canonical dict representation."""
    order_id = _row_val(row, 2, "order_id")
    order_code = _row_val(row, 3, "order_code")
    used_order_id = _row_val(row, 7, "used_order_id")
    used_order_code = _row_val(row, 8, "used_order_code")
    status = _row_val(row, 6, "status")
    init_amt, rem_amt, used_amt, hist = _resolve_voucher_balances(
        _row_val(row, 4, "amount"),
        _row_val(row, 12, "initial_amount"),
        _row_val(row, 13, "remaining_amount"),
        _row_val(row, 14, "used_amount"),
        status,
        _row_val(row, 15, "usage_history"),
    )
    active_hist = [h for h in hist if not h.get("released")]
    return {
        "id": _row_val(row, 0, "id"),
        "code": _row_val(row, 1, "code"),
        "amount": rem_amt,
        "initial_amount": init_amt,
        "remaining_amount": rem_amt,
        "used_amount": used_amt,
        "usage_history": active_hist,
        "order_code": order_code or order_id,
        "order_id": order_id or order_code,
        "bound_target": _row_val(row, 5, "bound_target"),
        "status": status,
        "used_order_code": used_order_code or used_order_id,
        "note": _row_val(row, 9, "note"),
        "created_at": _dt_to_iso(_row_val(row, 10, "created_at")),
        "used_at": _dt_to_iso(_row_val(row, 11, "used_at")),
    }


def issue_refund_voucher_internal(conn, order_code) -> dict:
    """Issue (or return existing ACTIVE) refund voucher RF... for an order."""
    oc = str(order_code or "").strip()[:32]
    note_val = f"Hoàn tiền từ đơn {oc}" if oc else "Hoàn tiền đơn hàng"
    own_session = conn is None
    db = SessionLocal() if own_session else conn

    try:
        if _is_sa_session(db):
            if oc:
                existing = (
                    db.query(RefundVoucher)
                    .filter(
                        or_(RefundVoucher.order_id == oc, RefundVoucher.order_code == oc),
                        RefundVoucher.status == "ACTIVE",
                    )
                    .first()
                )
                if existing:
                    _, rem_amt, _, _ = _resolve_voucher_balances(
                        existing.amount,
                        getattr(existing, "initial_amount", None),
                        getattr(existing, "remaining_amount", None),
                        getattr(existing, "used_amount", 0),
                        existing.status,
                        getattr(existing, "usage_history", None),
                    )
                    return {"code": existing.code, "amount": rem_amt}
            order = db.query(Order).filter(Order.order_id == oc).first() if oc else None
            amount = int(order.amount or 0) if order else 0

            voucher_code = _generate_unique_refund_code(
                lambda c: db.query(RefundVoucher.id).filter(RefundVoucher.code == c).first() is not None
            )

            voucher = RefundVoucher(
                code=voucher_code,
                order_id=oc or None,
                order_code=oc or None,
                amount=amount,
                initial_amount=amount,
                remaining_amount=amount,
                used_amount=0,
                usage_history="[]",
                status="ACTIVE",
                note=note_val,
                created_at=now_gmt7(),
            )
            db.add(voucher)
            db.commit()
            return {"code": voucher_code, "amount": amount}

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            if oc:
                cur.execute(
                    f"SELECT code, amount, initial_amount, remaining_amount, used_amount, status, usage_history "
                    f"FROM refund_vouchers WHERE (order_id = {ph} OR order_code = {ph}) AND status = {ph} LIMIT 1",
                    (oc, oc, "ACTIVE"),
                )
                existing_row = cur.fetchone()
                if existing_row:
                    _, rem_amt, _, _ = _resolve_voucher_balances(
                        _row_val(existing_row, 1, "amount"),
                        _row_val(existing_row, 2, "initial_amount"),
                        _row_val(existing_row, 3, "remaining_amount"),
                        _row_val(existing_row, 4, "used_amount"),
                        _row_val(existing_row, 5, "status"),
                        _row_val(existing_row, 6, "usage_history"),
                    )
                    return {
                        "code": _row_val(existing_row, 0, "code"),
                        "amount": rem_amt,
                    }

            amount = 0
            if oc:
                cur.execute(f"SELECT amount FROM orders WHERE order_id = {ph} LIMIT 1", (oc,))
                order_row = cur.fetchone()
                if order_row:
                    amount = int(_row_val(order_row, 0, "amount") or 0)

            def _raw_exists(c):
                cur.execute(f"SELECT id FROM refund_vouchers WHERE code = {ph} LIMIT 1", (c,))
                return cur.fetchone() is not None

            voucher_code = _generate_unique_refund_code(_raw_exists)

            cur.execute(
                f"INSERT INTO refund_vouchers "
                f"(code, order_id, order_code, amount, initial_amount, remaining_amount, used_amount, usage_history, status, note, created_at) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                (voucher_code, oc or None, oc or None, amount, amount, amount, 0, "[]", "ACTIVE", note_val, now_gmt7()),
            )
            db.commit()
            return {"code": voucher_code, "amount": amount}
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_session:
            db.close()


def _compute_refund_voucher_stats(status_amount_rows) -> dict:
    """Aggregate global refund_vouchers statistics from voucher balance rows."""
    active_count = 0
    active_total_amount = 0
    active_initial_amount = 0
    total_issued_amount = 0
    used_count = 0
    revoked_count = 0
    total_count = 0

    for row in status_amount_rows:
        total_count += 1
        if len(row) >= 6:
            status_val, amount_val, init_val, rem_val, used_val, hist_val = row[:6]
            init_amt, rem_amt, _, _ = _resolve_voucher_balances(
                amount_val, init_val, rem_val, used_val, status_val, hist_val
            )
        else:
            status_val, amount_val = row[0], row[1]
            rem_amt = max(0, int(amount_val or 0))
            init_amt = rem_amt
        total_issued_amount += init_amt
        st = str(status_val or "").strip().upper()
        if st == "ACTIVE":
            active_count += 1
            active_total_amount += rem_amt
            active_initial_amount += init_amt
        elif st == "USED":
            used_count += 1
        elif st == "REVOKED":
            revoked_count += 1

    return {
        "active_count": active_count,
        "active_total_amount": active_total_amount,
        "active_amount": active_total_amount,
        "active_initial_amount": active_initial_amount,
        "total_issued_amount": total_issued_amount,
        "used_count": used_count,
        "revoked_count": revoked_count,
        "total_count": total_count,
    }


def list_refund_vouchers(conn=None, status="ALL", query_str="") -> dict:
    """List refund vouchers with optional status/search filtering and global stats."""
    status_filter = str(status or "ALL").strip().upper()
    if status_filter not in ("ALL", "ACTIVE", "USED", "REVOKED"):
        status_filter = "ALL"
    q_clean = str(query_str or "").strip().lower()

    own_session = conn is None
    db = SessionLocal() if own_session else conn

    try:
        if _is_sa_session(db):
            stat_rows = db.query(
                RefundVoucher.status,
                RefundVoucher.amount,
                RefundVoucher.initial_amount,
                RefundVoucher.remaining_amount,
                RefundVoucher.used_amount,
                RefundVoucher.usage_history,
            ).all()
            stats = _compute_refund_voucher_stats(stat_rows)

            q = db.query(RefundVoucher)
            if status_filter != "ALL":
                q = q.filter(func.upper(RefundVoucher.status) == status_filter)
            if q_clean:
                like_pat = f"%{q_clean}%"
                q = q.filter(
                    or_(
                        func.lower(func.coalesce(RefundVoucher.code, "")).like(like_pat),
                        func.lower(func.coalesce(RefundVoucher.order_code, "")).like(like_pat),
                        func.lower(func.coalesce(RefundVoucher.order_id, "")).like(like_pat),
                        func.lower(func.coalesce(RefundVoucher.used_order_code, "")).like(like_pat),
                        func.lower(func.coalesce(RefundVoucher.usage_history, "")).like(like_pat),
                        func.lower(func.coalesce(RefundVoucher.bound_target, "")).like(like_pat),
                        func.lower(func.coalesce(RefundVoucher.note, "")).like(like_pat),
                    )
                )
            rows = q.order_by(desc(RefundVoucher.created_at), desc(RefundVoucher.id)).all()
            return {
                "vouchers": [v.to_dict() for v in rows],
                "stats": stats,
            }

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute("SELECT status, amount, initial_amount, remaining_amount, used_amount, usage_history FROM refund_vouchers")
            raw_stat_rows = cur.fetchall()
            stats = _compute_refund_voucher_stats(
                (
                    _row_val(r, 0, "status"),
                    _row_val(r, 1, "amount"),
                    _row_val(r, 2, "initial_amount"),
                    _row_val(r, 3, "remaining_amount"),
                    _row_val(r, 4, "used_amount"),
                    _row_val(r, 5, "usage_history"),
                )
                for r in raw_stat_rows
            )

            sql = (
                "SELECT id, code, order_id, order_code, amount, bound_target, status, "
                "used_order_id, used_order_code, note, created_at, used_at, "
                "initial_amount, remaining_amount, used_amount, usage_history "
                "FROM refund_vouchers"
            )
            where_clauses = []
            params = []
            if status_filter != "ALL":
                where_clauses.append(f"UPPER(status) = {ph}")
                params.append(status_filter)
            if q_clean:
                like_pat = f"%{q_clean}%"
                where_clauses.append(
                    f"(LOWER(COALESCE(code, '')) LIKE {ph} "
                    f"OR LOWER(COALESCE(order_code, '')) LIKE {ph} "
                    f"OR LOWER(COALESCE(order_id, '')) LIKE {ph} "
                    f"OR LOWER(COALESCE(used_order_code, '')) LIKE {ph} "
                    f"OR LOWER(COALESCE(usage_history, '')) LIKE {ph} "
                    f"OR LOWER(COALESCE(bound_target, '')) LIKE {ph} "
                    f"OR LOWER(COALESCE(note, '')) LIKE {ph})"
                )
                params.extend([like_pat, like_pat, like_pat, like_pat, like_pat, like_pat, like_pat])

            if where_clauses:
                sql += " WHERE " + " AND ".join(where_clauses)
            sql += " ORDER BY created_at DESC, id DESC"

            cur.execute(sql, tuple(params))
            rows = cur.fetchall()
            return {
                "vouchers": [_refund_voucher_row_to_dict(r) for r in rows],
                "stats": stats,
            }
        finally:
            try:
                cur.close()
            except Exception:
                pass
    finally:
        if own_session:
            db.close()


def create_refund_voucher_manual(
    conn,
    amount: int,
    code: str = None,
    order_code: str = None,
    bound_target: str = None,
    note: str = None,
) -> dict:
    """Manually create an ACTIVE refund voucher and return its dict representation."""
    try:
        amt = int(amount)
    except (TypeError, ValueError):
        raise ValueError("Số tiền voucher không hợp lệ.")
    if amt <= 0:
        raise ValueError("Số tiền voucher phải lớn hơn 0.")

    clean_code = str(code or "").strip().upper()[:32]
    oc = str(order_code or "").strip()[:32] or None
    target_val = str(bound_target or "").strip()[:128] or None
    note_val = str(note or "").strip() or None

    own_session = conn is None
    db = SessionLocal() if own_session else conn

    try:
        if _is_sa_session(db):
            if clean_code:
                dup = (
                    db.query(RefundVoucher.id)
                    .filter(func.upper(RefundVoucher.code) == clean_code)
                    .first()
                )
                if dup:
                    raise ValueError("Mã voucher đã tồn tại.")
                final_code = clean_code
            else:
                final_code = _generate_unique_refund_code(
                    lambda c: db.query(RefundVoucher.id).filter(RefundVoucher.code == c).first() is not None
                )

            voucher = RefundVoucher(
                code=final_code,
                order_id=oc,
                order_code=oc,
                amount=amt,
                initial_amount=amt,
                remaining_amount=amt,
                used_amount=0,
                usage_history="[]",
                bound_target=target_val,
                status="ACTIVE",
                note=note_val,
                created_at=now_gmt7(),
            )
            db.add(voucher)
            db.commit()
            db.refresh(voucher)
            return voucher.to_dict()

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            def _raw_exists(c):
                cur.execute(f"SELECT id FROM refund_vouchers WHERE UPPER(code) = {ph} LIMIT 1", (c.upper(),))
                return cur.fetchone() is not None

            if clean_code:
                if _raw_exists(clean_code):
                    raise ValueError("Mã voucher đã tồn tại.")
                final_code = clean_code
            else:
                final_code = _generate_unique_refund_code(_raw_exists)

            created_ts = now_gmt7()
            cur.execute(
                f"INSERT INTO refund_vouchers "
                f"(code, order_id, order_code, amount, initial_amount, remaining_amount, used_amount, usage_history, bound_target, status, note, created_at) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                (final_code, oc, oc, amt, amt, amt, 0, "[]", target_val, "ACTIVE", note_val, created_ts),
            )
            db.commit()

            cur.execute(
                f"SELECT id, code, order_id, order_code, amount, bound_target, status, "
                f"used_order_id, used_order_code, note, created_at, used_at, "
                f"initial_amount, remaining_amount, used_amount, usage_history "
                f"FROM refund_vouchers WHERE code = {ph} LIMIT 1",
                (final_code,),
            )
            row = cur.fetchone()
            return _refund_voucher_row_to_dict(row)
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_session:
            db.close()


def _parse_strict_voucher_int(raw_amount, min_val: int = 1000) -> tuple:
    """Strictly parse integer VND amount; rejects bool, NaN, inf, floats with decimals, negatives, 0, and non-numeric strings."""
    if isinstance(raw_amount, bool) or raw_amount is None:
        return False, 0, "Số tiền không hợp lệ."
    if isinstance(raw_amount, float):
        if not math.isfinite(raw_amount) or not raw_amount.is_integer():
            return False, 0, "Số tiền phải là số nguyên VNĐ."
        val = int(raw_amount)
    elif isinstance(raw_amount, int):
        val = int(raw_amount)
    elif isinstance(raw_amount, str):
        s = raw_amount.strip()
        if not s or not re.fullmatch(r"\+?\d+", s):
            return False, 0, "Số tiền phải là số nguyên dương hợp lệ."
        val = int(s)
    else:
        return False, 0, "Số tiền không hợp lệ."

    if val <= 0:
        return False, 0, "Số tiền phải lớn hơn 0."
    if val < min_val:
        min_fmt = f"{int(min_val):,}đ".replace(",", ".")
        return False, 0, f"Số tiền cộng thêm tối thiểu là {min_fmt}."
    return True, val, ""


def get_refund_voucher_by_code(conn, code: str):
    """Fetch a single refund voucher dict by code (case-insensitive) or None."""
    clean_code = str(code or "").strip().upper()[:32]
    if not clean_code:
        return None
    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        if _is_sa_session(db):
            v = (
                db.query(RefundVoucher)
                .filter(func.upper(RefundVoucher.code) == clean_code)
                .first()
            )
            return v.to_dict() if v else None

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(
                f"SELECT id, code, order_id, order_code, amount, bound_target, status, "
                f"used_order_id, used_order_code, note, created_at, used_at, "
                f"initial_amount, remaining_amount, used_amount, usage_history "
                f"FROM refund_vouchers WHERE UPPER(code) = {ph} LIMIT 1",
                (clean_code,),
            )
            row = cur.fetchone()
            return _refund_voucher_row_to_dict(row) if row else None
        finally:
            try:
                cur.close()
            except Exception:
                pass
    finally:
        if own_session:
            db.close()


def topup_refund_voucher(conn, code: str, amount, note: str = None) -> dict:
    """Atomically top up an existing refund voucher balance, auto-reactivating USED/REVOKED codes."""
    clean_code = str(code or "").strip().upper()[:32]
    if not clean_code:
        return {"ok": False, "status_code": 400, "error": "Thiếu mã voucher."}

    ok_amt, added, amt_err = _parse_strict_voucher_int(amount, min_val=1000)
    if not ok_amt:
        return {"ok": False, "status_code": 400, "error": amt_err}

    clean_note = str(note or "").strip()[:255]
    added_fmt = f"{added:,}đ".replace(",", ".")

    own_session = conn is None
    db = SessionLocal() if own_session else conn

    try:
        if _is_sa_session(db):
            for _attempt in range(3):
                voucher = (
                    db.query(RefundVoucher)
                    .filter(func.upper(RefundVoucher.code) == clean_code)
                    .first()
                )
                if not voucher:
                    return {
                        "ok": False,
                        "status_code": 404,
                        "error": f"Không tìm thấy mã voucher {clean_code}.",
                    }

                old_status = str(voucher.status or "ACTIVE").strip().upper()
                old_init, old_rem, old_used, raw_hist = _resolve_voucher_balances(
                    voucher.amount,
                    getattr(voucher, "initial_amount", None),
                    getattr(voucher, "remaining_amount", None),
                    getattr(voucher, "used_amount", 0),
                    voucher.status,
                    getattr(voucher, "usage_history", None),
                )

                new_rem = old_rem + added
                new_init = old_init + added
                new_used = max(0, new_init - new_rem)
                new_status = "ACTIVE"
                reactivated = old_status != "ACTIVE"

                now_dt = now_gmt7()
                now_ts = int(now_dt.timestamp())
                now_iso = _dt_to_iso(now_dt)

                topup_entry = {
                    "type": "TOPUP",
                    "amount": added,
                    "remaining_after": new_rem,
                    "initial_after": new_init,
                    "note": clean_note,
                    "at": now_ts,
                    "at_iso": now_iso,
                }
                new_hist = raw_hist + [topup_entry]

                existing_note = str(voucher.note or "").strip()
                if clean_note:
                    note_piece = f"+{added_fmt}: {clean_note}"
                    updated_note = f"{existing_note} | {note_piece}" if existing_note else note_piece
                else:
                    updated_note = existing_note or None

                cas_filters = [
                    RefundVoucher.id == voucher.id,
                    RefundVoucher.amount == voucher.amount,
                    RefundVoucher.status == voucher.status,
                ]
                if voucher.remaining_amount is None:
                    cas_filters.append(RefundVoucher.remaining_amount.is_(None))
                else:
                    cas_filters.append(RefundVoucher.remaining_amount == voucher.remaining_amount)

                updated = (
                    db.query(RefundVoucher)
                    .filter(*cas_filters)
                    .update(
                        {
                            "amount": new_rem,
                            "initial_amount": new_init,
                            "remaining_amount": new_rem,
                            "used_amount": new_used,
                            "status": new_status,
                            "usage_history": json.dumps(new_hist, ensure_ascii=False),
                            "note": updated_note,
                        },
                        synchronize_session=False,
                    )
                )
                if updated == 1:
                    if own_session:
                        db.commit()
                    else:
                        db.flush()
                    db.expire_all()
                    fresh = (
                        db.query(RefundVoucher)
                        .filter(RefundVoucher.id == voucher.id)
                        .first()
                    )
                    v_dict = fresh.to_dict() if fresh else {
                        "id": voucher.id,
                        "code": clean_code,
                        "amount": new_rem,
                        "initial_amount": new_init,
                        "remaining_amount": new_rem,
                        "used_amount": new_used,
                        "status": new_status,
                        "usage_history": [h for h in new_hist if not h.get("released")],
                        "note": updated_note,
                    }
                    return {
                        "ok": True,
                        "success": True,
                        "code": v_dict["code"],
                        "added_amount": added,
                        "previous_remaining": old_rem,
                        "previous_initial": old_init,
                        "previous_status": old_status,
                        "reactivated": reactivated,
                        "voucher": v_dict,
                    }

                try:
                    db.expire(voucher)
                except Exception:
                    pass

            if own_session:
                db.rollback()
            return {
                "ok": False,
                "status_code": 409,
                "error": "Voucher vừa thay đổi số dư đồng thời, vui lòng thử cộng lại.",
            }

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(
                f"SELECT id, code, order_id, order_code, amount, bound_target, status, "
                f"used_order_id, used_order_code, note, created_at, used_at, "
                f"initial_amount, remaining_amount, used_amount, usage_history "
                f"FROM refund_vouchers WHERE UPPER(code) = {ph} LIMIT 1",
                (clean_code,),
            )
            row = cur.fetchone()
            if not row:
                return {
                    "ok": False,
                    "status_code": 404,
                    "error": f"Không tìm thấy mã voucher {clean_code}.",
                }

            v_old = _refund_voucher_row_to_dict(row)
            old_status = str(v_old.get("status") or "ACTIVE").strip().upper()
            old_init, old_rem, _old_used, raw_hist = _resolve_voucher_balances(
                _row_val(row, 4, "amount"),
                _row_val(row, 12, "initial_amount"),
                _row_val(row, 13, "remaining_amount"),
                _row_val(row, 14, "used_amount"),
                old_status,
                _row_val(row, 15, "usage_history"),
            )
            new_rem = old_rem + added
            new_init = old_init + added
            new_used = max(0, new_init - new_rem)
            new_status = "ACTIVE"
            reactivated = old_status != "ACTIVE"

            now_dt = now_gmt7()
            now_ts = int(now_dt.timestamp())
            now_iso = _dt_to_iso(now_dt)
            topup_entry = {
                "type": "TOPUP",
                "amount": added,
                "remaining_after": new_rem,
                "initial_after": new_init,
                "note": clean_note,
                "at": now_ts,
                "at_iso": now_iso,
            }
            new_hist = raw_hist + [topup_entry]

            existing_note = str(v_old.get("note") or "").strip()
            if clean_note:
                note_piece = f"+{added_fmt}: {clean_note}"
                updated_note = f"{existing_note} | {note_piece}" if existing_note else note_piece
            else:
                updated_note = existing_note or None

            cur.execute(
                f"UPDATE refund_vouchers "
                f"SET amount = {ph}, initial_amount = {ph}, remaining_amount = {ph}, "
                f"used_amount = {ph}, status = {ph}, usage_history = {ph}, note = {ph} "
                f"WHERE id = {ph}",
                (
                    new_rem,
                    new_init,
                    new_rem,
                    new_used,
                    new_status,
                    json.dumps(new_hist, ensure_ascii=False),
                    updated_note,
                    v_old["id"],
                ),
            )
            db.commit()

            cur.execute(
                f"SELECT id, code, order_id, order_code, amount, bound_target, status, "
                f"used_order_id, used_order_code, note, created_at, used_at, "
                f"initial_amount, remaining_amount, used_amount, usage_history "
                f"FROM refund_vouchers WHERE id = {ph} LIMIT 1",
                (v_old["id"],),
            )
            fresh_row = cur.fetchone()
            v_dict = _refund_voucher_row_to_dict(fresh_row) if fresh_row else v_old
            return {
                "ok": True,
                "success": True,
                "code": v_dict["code"],
                "added_amount": added,
                "previous_remaining": old_rem,
                "previous_initial": old_init,
                "previous_status": old_status,
                "reactivated": reactivated,
                "voucher": v_dict,
            }
        finally:
            try:
                cur.close()
            except Exception:
                pass
    finally:
        if own_session:
            db.close()


def revoke_refund_voucher(conn, code: str) -> dict:
    """Revoke an ACTIVE refund voucher by code."""
    clean_code = str(code or "").strip().upper()[:32]
    if not clean_code:
        return {"ok": False, "status_code": 404, "error": "Không tìm thấy mã voucher."}

    own_session = conn is None
    db = SessionLocal() if own_session else conn

    try:
        if _is_sa_session(db):
            voucher = (
                db.query(RefundVoucher)
                .filter(func.upper(RefundVoucher.code) == clean_code)
                .first()
            )
            if not voucher:
                return {"ok": False, "status_code": 404, "error": "Không tìm thấy mã voucher."}

            st = str(voucher.status or "").strip().upper()
            if st == "USED":
                return {
                    "ok": False,
                    "status_code": 409,
                    "error": "Mã voucher đã được sử dụng, không thể thu hồi.",
                }
            if st == "REVOKED":
                return {
                    "ok": True,
                    "voucher": voucher.to_dict(),
                    "msg": "Mã voucher đã ở trạng thái thu hồi.",
                }

            voucher.status = "REVOKED"
            db.commit()
            db.refresh(voucher)
            return {"ok": True, "voucher": voucher.to_dict()}

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(
                f"SELECT id, code, order_id, order_code, amount, bound_target, status, "
                f"used_order_id, used_order_code, note, created_at, used_at "
                f"FROM refund_vouchers WHERE UPPER(code) = {ph} LIMIT 1",
                (clean_code,),
            )
            row = cur.fetchone()
            if not row:
                return {"ok": False, "status_code": 404, "error": "Không tìm thấy mã voucher."}

            voucher_dict = _refund_voucher_row_to_dict(row)
            st = str(voucher_dict.get("status") or "").strip().upper()
            if st == "USED":
                return {
                    "ok": False,
                    "status_code": 409,
                    "error": "Mã voucher đã được sử dụng, không thể thu hồi.",
                }
            if st == "REVOKED":
                return {
                    "ok": True,
                    "voucher": voucher_dict,
                    "msg": "Mã voucher đã ở trạng thái thu hồi.",
                }

            cur.execute(
                f"UPDATE refund_vouchers SET status = {ph} WHERE id = {ph}",
                ("REVOKED", voucher_dict["id"]),
            )
            db.commit()
            voucher_dict["status"] = "REVOKED"
            return {"ok": True, "voucher": voucher_dict}
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_session:
            db.close()


def delete_refund_voucher(conn, code: str, force: bool = False) -> dict:
    """Permanently delete a single refund voucher without affecting historical orders.

    If the voucher is ACTIVE with remaining_amount > 0 and force is False, returns
    409 with need_force=True so the caller must explicitly confirm permanent deletion.
    """
    clean_code = str(code or "").strip().upper()[:32]
    if not clean_code:
        return {"ok": False, "status_code": 404, "error": "Không tìm thấy mã hoàn tiền."}

    own_session = conn is None
    db = SessionLocal() if own_session else conn

    try:
        if _is_sa_session(db):
            voucher = (
                db.query(RefundVoucher)
                .filter(func.upper(RefundVoucher.code) == clean_code)
                .first()
            )
            if not voucher:
                return {"ok": False, "status_code": 404, "error": "Không tìm thấy mã hoàn tiền."}

            voucher_dict = voucher.to_dict()
            st = str(voucher_dict.get("status") or "").strip().upper()
            rem_amt = max(0, int(voucher_dict.get("remaining_amount") or 0))
            init_amt = max(rem_amt, int(voucher_dict.get("initial_amount") or rem_amt))

            if st == "ACTIVE" and rem_amt > 0 and not force:
                return {
                    "ok": False,
                    "status_code": 409,
                    "need_force": True,
                    "code": voucher_dict["code"],
                    "status": st,
                    "remaining_amount": rem_amt,
                    "initial_amount": init_amt,
                    "voucher": voucher_dict,
                    "error": (
                        f"Mã {voucher_dict['code']} đang còn số dư khả dụng "
                        f"({format_currency_vnd(rem_amt)}), cần xác nhận xóa vĩnh viễn."
                    ),
                }

            db.delete(voucher)
            db.commit()
            return {
                "ok": True,
                "status_code": 200,
                "code": voucher_dict["code"],
                "deleted_voucher": voucher_dict,
                "msg": f"Đã xóa vĩnh viễn mã hoàn tiền {voucher_dict['code']}.",
            }

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(
                f"SELECT id, code, order_id, order_code, amount, bound_target, status, "
                f"used_order_id, used_order_code, note, created_at, used_at, "
                f"initial_amount, remaining_amount, used_amount, usage_history "
                f"FROM refund_vouchers WHERE UPPER(code) = {ph} LIMIT 1",
                (clean_code,),
            )
            row = cur.fetchone()
            if not row:
                return {"ok": False, "status_code": 404, "error": "Không tìm thấy mã hoàn tiền."}

            voucher_dict = _refund_voucher_row_to_dict(row)
            st = str(voucher_dict.get("status") or "").strip().upper()
            rem_amt = max(0, int(voucher_dict.get("remaining_amount") or 0))
            init_amt = max(rem_amt, int(voucher_dict.get("initial_amount") or rem_amt))

            if st == "ACTIVE" and rem_amt > 0 and not force:
                return {
                    "ok": False,
                    "status_code": 409,
                    "need_force": True,
                    "code": voucher_dict["code"],
                    "status": st,
                    "remaining_amount": rem_amt,
                    "initial_amount": init_amt,
                    "voucher": voucher_dict,
                    "error": (
                        f"Mã {voucher_dict['code']} đang còn số dư khả dụng "
                        f"({format_currency_vnd(rem_amt)}), cần xác nhận xóa vĩnh viễn."
                    ),
                }

            cur.execute(f"DELETE FROM refund_vouchers WHERE id = {ph}", (voucher_dict["id"],))
            db.commit()
            return {
                "ok": True,
                "status_code": 200,
                "code": voucher_dict["code"],
                "deleted_voucher": voucher_dict,
                "msg": f"Đã xóa vĩnh viễn mã hoàn tiền {voucher_dict['code']}.",
            }
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_session:
            db.close()


def batch_delete_refund_vouchers(conn, codes=None, force: bool = False, mode: str = "") -> dict:
    """Batch delete vouchers by explicit codes list or cleanup_inactive mode in one transaction."""
    clean_mode = str(mode or "").strip().lower()
    own_session = conn is None
    db = SessionLocal() if own_session else conn

    try:
        if _is_sa_session(db):
            if clean_mode == "cleanup_inactive":
                all_rows = db.query(RefundVoucher).all()
                targets = []
                for row in all_rows:
                    vdict = row.to_dict()
                    st = str(vdict.get("status") or "").strip().upper()
                    rem_amt = max(0, int(vdict.get("remaining_amount") or 0))
                    # Strictly protect ACTIVE vouchers with positive remaining balance
                    if st in ("USED", "REVOKED") or rem_amt <= 0:
                        targets.append((row, vdict))

                deleted_codes = []
                for row, vdict in targets:
                    deleted_codes.append(str(vdict.get("code") or row.code))
                    db.delete(row)
                db.commit()
                cnt = len(deleted_codes)
                msg = (
                    f"Đã dọn sạch {cnt} mã hoàn tiền đã dùng / thu hồi."
                    if cnt > 0
                    else "Không có mã hoàn tiền hết hiệu lực nào cần dọn."
                )
                return {
                    "ok": True,
                    "status_code": 200,
                    "mode": "cleanup_inactive",
                    "deleted_count": cnt,
                    "deleted_codes": deleted_codes,
                    "msg": msg,
                }

            if not isinstance(codes, (list, tuple, set)):
                return {
                    "ok": False,
                    "status_code": 400,
                    "error": "Danh sách mã cần xóa không hợp lệ.",
                }
            clean_codes = list(
                dict.fromkeys(
                    str(c).strip().upper()[:32]
                    for c in codes
                    if c is not None and str(c).strip()
                )
            )
            if not clean_codes:
                return {
                    "ok": False,
                    "status_code": 400,
                    "error": "Vui lòng chọn ít nhất 1 mã hoàn tiền để xóa.",
                }
            if len(clean_codes) > 200:
                return {
                    "ok": False,
                    "status_code": 400,
                    "error": "Chỉ hỗ trợ xóa tối đa 200 mã hoàn tiền mỗi lần.",
                }

            rows = (
                db.query(RefundVoucher)
                .filter(func.upper(RefundVoucher.code).in_(clean_codes))
                .all()
            )
            found_map = {}
            active_with_bal = []
            for row in rows:
                vdict = row.to_dict()
                vcode = str(vdict.get("code") or row.code).strip().upper()
                found_map[vcode] = (row, vdict)
                st = str(vdict.get("status") or "").strip().upper()
                rem_amt = max(0, int(vdict.get("remaining_amount") or 0))
                if st == "ACTIVE" and rem_amt > 0:
                    active_with_bal.append((vcode, rem_amt))

            if active_with_bal and not force:
                total_rem = sum(a for _, a in active_with_bal)
                return {
                    "ok": False,
                    "status_code": 409,
                    "need_force": True,
                    "active_with_balance_count": len(active_with_bal),
                    "active_total_remaining": total_rem,
                    "active_codes": [c for c, _ in active_with_bal],
                    "error": (
                        f"Có {len(active_with_bal)} mã đang hoạt động với tổng số dư "
                        f"{format_currency_vnd(total_rem)}, cần xác nhận xóa vĩnh viễn."
                    ),
                }

            deleted_codes = []
            not_found_codes = []
            for req_code in clean_codes:
                hit = found_map.get(req_code)
                if not hit:
                    not_found_codes.append(req_code)
                    continue
                row, vdict = hit
                deleted_codes.append(str(vdict.get("code") or row.code))
                db.delete(row)

            db.commit()
            cnt = len(deleted_codes)
            return {
                "ok": True,
                "status_code": 200,
                "mode": "codes",
                "deleted_count": cnt,
                "deleted_codes": deleted_codes,
                "not_found_codes": not_found_codes,
                "msg": f"Đã xóa vĩnh viễn {cnt} mã hoàn tiền.",
            }

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(
                "SELECT id, code, order_id, order_code, amount, bound_target, status, "
                "used_order_id, used_order_code, note, created_at, used_at, "
                "initial_amount, remaining_amount, used_amount, usage_history "
                "FROM refund_vouchers"
            )
            all_dicts = [_refund_voucher_row_to_dict(r) for r in cur.fetchall()]
            if clean_mode == "cleanup_inactive":
                targets = [
                    v for v in all_dicts
                    if str(v.get("status") or "").strip().upper() in ("USED", "REVOKED")
                    or max(0, int(v.get("remaining_amount") or 0)) <= 0
                ]
                deleted_codes = []
                for v in targets:
                    cur.execute(f"DELETE FROM refund_vouchers WHERE id = {ph}", (v["id"],))
                    deleted_codes.append(str(v.get("code") or ""))
                db.commit()
                cnt = len(deleted_codes)
                return {
                    "ok": True,
                    "status_code": 200,
                    "mode": "cleanup_inactive",
                    "deleted_count": cnt,
                    "deleted_codes": deleted_codes,
                    "msg": (
                        f"Đã dọn sạch {cnt} mã hoàn tiền đã dùng / thu hồi."
                        if cnt > 0
                        else "Không có mã hoàn tiền hết hiệu lực nào cần dọn."
                    ),
                }

            clean_codes = list(
                dict.fromkeys(
                    str(c).strip().upper()[:32]
                    for c in (codes or [])
                    if c is not None and str(c).strip()
                )
            )
            if not clean_codes:
                return {"ok": False, "status_code": 400, "error": "Vui lòng chọn ít nhất 1 mã hoàn tiền để xóa."}

            by_code = {str(v.get("code") or "").strip().upper(): v for v in all_dicts}
            matched = [by_code[c] for c in clean_codes if c in by_code]
            active_with_bal = [
                (str(v.get("code") or ""), max(0, int(v.get("remaining_amount") or 0)))
                for v in matched
                if str(v.get("status") or "").strip().upper() == "ACTIVE"
                and max(0, int(v.get("remaining_amount") or 0)) > 0
            ]
            if active_with_bal and not force:
                total_rem = sum(a for _, a in active_with_bal)
                return {
                    "ok": False,
                    "status_code": 409,
                    "need_force": True,
                    "active_with_balance_count": len(active_with_bal),
                    "active_total_remaining": total_rem,
                    "active_codes": [c for c, _ in active_with_bal],
                    "error": (
                        f"Có {len(active_with_bal)} mã đang hoạt động với tổng số dư "
                        f"{format_currency_vnd(total_rem)}, cần xác nhận xóa vĩnh viễn."
                    ),
                }
            deleted_codes = []
            for v in matched:
                cur.execute(f"DELETE FROM refund_vouchers WHERE id = {ph}", (v["id"],))
                deleted_codes.append(str(v.get("code") or ""))
            db.commit()
            cnt = len(deleted_codes)
            return {
                "ok": True,
                "status_code": 200,
                "mode": "codes",
                "deleted_count": cnt,
                "deleted_codes": deleted_codes,
                "not_found_codes": [c for c in clean_codes if c not in by_code],
                "msg": f"Đã xóa vĩnh viễn {cnt} mã hoàn tiền.",
            }
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_session:
            db.close()


def _normalize_voucher_target(val) -> str:
    """Normalize phone/username/link target for refund voucher matching."""
    s = str(val or "").strip().lower().lstrip("@").strip()
    if not s:
        return ""
    compact = re.sub(r"[\s\-\.]+", "", s)
    if compact.startswith("+84") and compact[1:].isdigit() and 10 <= len(compact[1:]) <= 12:
        return "0" + compact[3:]
    if compact.isdigit():
        if compact.startswith("84") and 10 <= len(compact) <= 12:
            return "0" + compact[2:]
        return compact
    return s


def _voucher_target_matches(bound_target: str, candidates=None) -> bool:
    """Check if bound_target matches at least one non-empty candidate."""
    bound_norm = _normalize_voucher_target(bound_target)
    if not bound_norm:
        return True
    for cand in (candidates or []):
        raw = str(cand or "").strip()
        if not raw or raw.upper() == "GIFT_PENDING":
            continue
        c_norm = _normalize_voucher_target(raw)
        if not c_norm:
            continue
        if c_norm == bound_norm:
            return True
        if len(bound_norm) >= 6 and not bound_norm.isdigit() and bound_norm in c_norm:
            return True
    return False


def validate_refund_voucher(conn=None, code: str = "", order_amount: int = 0, candidates=None) -> dict:
    """Validate an ACTIVE refund voucher and compute discount/final amounts."""
    clean_code = str(code or "").strip().upper()
    if not clean_code:
        return {"ok": False, "error": "Vui lòng nhập mã giảm giá / voucher."}

    owns_db = not (conn is not None and hasattr(conn, "query"))
    db = conn if not owns_db else SessionLocal()
    try:
        v = (
            db.query(RefundVoucher)
            .filter(func.upper(RefundVoucher.code) == clean_code)
            .first()
        )
        if not v:
            return {"ok": False, "error": "Mã giảm giá / voucher không tồn tại."}

        st = str(v.status or "").upper()
        init_amt, rem_amt, used_amt, hist = _resolve_voucher_balances(
            v.amount,
            getattr(v, "initial_amount", None),
            getattr(v, "remaining_amount", None),
            getattr(v, "used_amount", 0),
            v.status,
            getattr(v, "usage_history", None),
        )
        if st == "REVOKED":
            return {"ok": False, "error": "Mã voucher này đã bị thu hồi."}
        if st == "USED" or rem_amt <= 0:
            return {"ok": False, "error": "Mã voucher này đã được sử dụng hết số dư."}
        if st != "ACTIVE":
            return {"ok": False, "error": f"Mã voucher không khả dụng ({st})."}

        if str(v.bound_target or "").strip():
            cands = [
                str(c or "").strip()
                for c in (candidates or [])
                if str(c or "").strip() and str(c or "").strip().upper() != "GIFT_PENDING"
            ]
            if not cands:
                return {
                    "ok": False,
                    "error": "Mã này áp dụng riêng cho SĐT/UID nhất định — vui lòng nhập SĐT Zalo hoặc UID trước khi áp dụng.",
                }
            if not _voucher_target_matches(v.bound_target, cands):
                return {
                    "ok": False,
                    "error": "Mã voucher này không áp dụng cho SĐT Zalo hoặc tài khoản hiện tại.",
                }

        amt = max(0, int(order_amount or 0))
        if amt > 0:
            deducted = min(amt, rem_amt)
            final_amount = amt - deducted
            if amt >= 2000 and 0 < final_amount < 2000:
                deducted = max(0, amt - 2000)
                final_amount = amt - deducted
            remaining_after = max(0, rem_amt - deducted)
            covers_full = (final_amount == 0)
            deducted_preview = deducted
        else:
            deducted = 0
            deducted_preview = 0
            remaining_after = rem_amt
            final_amount = 0
            covers_full = False

        active_hist = [h for h in hist if not h.get("released")]
        return {
            "ok": True,
            "code": v.code,
            "initial_amount": init_amt,
            "remaining_amount": rem_amt,
            "used_amount": used_amt,
            "voucher_amount": rem_amt,
            "discount_amount": deducted,
            "deducted_preview": deducted_preview,
            "remaining_after_preview": remaining_after,
            "final_amount": final_amount,
            "covers_full": covers_full,
            "usage_history": active_hist,
            "voucher": v.to_dict(),
        }
    finally:
        if owns_db:
            db.close()


def consume_refund_voucher(conn=None, code: str = "", order_id: str = "", order_amount: int = 0, candidates=None) -> dict:
    """Validate and atomically deduct balance from a refund voucher (multi-use partial-balance CAS)."""
    owns_db = not (conn is not None and hasattr(conn, "query"))
    db = conn if not owns_db else SessionLocal()
    try:
        oc = str(order_id or "").strip().upper()[:32] or None
        for _attempt in range(3):
            val = validate_refund_voucher(db, code=code, order_amount=order_amount, candidates=candidates)
            if not val.get("ok"):
                return val

            clean_code = str(val["code"]).upper()
            init_amt = int(val["initial_amount"])
            rem_amt = int(val["remaining_amount"])
            deducted = int(val["discount_amount"])
            if deducted <= 0 or deducted > rem_amt:
                return {"ok": False, "error": "Số tiền khấu trừ voucher không hợp lệ."}

            new_remaining = rem_amt - deducted
            new_used = max(0, init_amt - new_remaining)
            new_status = "USED" if new_remaining <= 0 else "ACTIVE"
            now_ts = now_gmt7()

            v_row = db.query(RefundVoucher).filter(func.upper(RefundVoucher.code) == clean_code).first()
            raw_hist = _parse_voucher_usage_history(getattr(v_row, "usage_history", None) if v_row else None)
            new_entry = {
                "order_id": oc or "",
                "deducted_amount": deducted,
                "remaining_after": new_remaining,
                "used_at": _dt_to_iso(now_ts),
            }
            new_hist_all = raw_hist + [new_entry]
            active_hist = [h for h in new_hist_all if not h.get("released")]

            effective_rem = func.coalesce(RefundVoucher.remaining_amount, RefundVoucher.amount)
            updated = (
                db.query(RefundVoucher)
                .filter(
                    func.upper(RefundVoucher.code) == clean_code,
                    RefundVoucher.status == "ACTIVE",
                    effective_rem == rem_amt,
                    effective_rem >= deducted,
                )
                .update(
                    {
                        "initial_amount": init_amt,
                        "remaining_amount": new_remaining,
                        "amount": new_remaining,
                        "used_amount": new_used,
                        "status": new_status,
                        "used_order_id": oc,
                        "used_order_code": oc,
                        "used_at": now_ts,
                        "usage_history": json.dumps(new_hist_all, ensure_ascii=False),
                    },
                    synchronize_session=False,
                )
            )
            if updated == 1:
                if owns_db:
                    db.commit()
                else:
                    db.flush()
                val["remaining_amount"] = new_remaining
                val["remaining_after"] = new_remaining
                val["voucher_amount"] = new_remaining
                val["used_amount"] = new_used
                val["deducted_amount"] = deducted
                val["discount_amount"] = deducted
                val["status"] = new_status
                val["usage_history"] = active_hist
                if isinstance(val.get("voucher"), dict):
                    val["voucher"]["amount"] = new_remaining
                    val["voucher"]["initial_amount"] = init_amt
                    val["voucher"]["remaining_amount"] = new_remaining
                    val["voucher"]["used_amount"] = new_used
                    val["voucher"]["status"] = new_status
                    val["voucher"]["used_order_code"] = oc
                    val["voucher"]["used_at"] = _dt_to_iso(now_ts)
                    val["voucher"]["usage_history"] = active_hist
                return val

            if v_row is not None:
                try:
                    db.expire(v_row)
                except Exception:
                    pass

        if owns_db:
            db.rollback()
        return {"ok": False, "error": "Mã voucher vừa được sử dụng hoặc không còn khả dụng."}
    finally:
        if owns_db:
            db.close()


def release_refund_voucher_for_order(conn=None, order_id: str = "") -> bool:
    """Release deducted refund voucher balance back to ACTIVE if an order expires/cancels/rolls back."""
    oc = str(order_id or "").strip().upper()[:32]
    if not oc:
        return False

    owns_db = not (conn is not None and hasattr(conn, "query"))
    db = conn if not owns_db else SessionLocal()
    try:
        candidates = (
            db.query(RefundVoucher)
            .filter(
                RefundVoucher.status != "REVOKED",
                or_(
                    func.upper(func.coalesce(RefundVoucher.used_order_code, "")) == oc,
                    func.upper(func.coalesce(RefundVoucher.used_order_id, "")) == oc,
                    func.upper(func.coalesce(RefundVoucher.usage_history, "")).like(f"%{oc}%"),
                ),
            )
            .all()
        )
        changed = False
        now_iso = _dt_to_iso(now_gmt7())
        for v in candidates:
            st = str(v.status or "").strip().upper()
            if st == "REVOKED":
                continue
            init_amt, rem_amt, _used_amt, hist = _resolve_voucher_balances(
                v.amount,
                getattr(v, "initial_amount", None),
                getattr(v, "remaining_amount", None),
                getattr(v, "used_amount", 0),
                v.status,
                getattr(v, "usage_history", None),
            )
            matching_active = [
                h for h in hist
                if not h.get("released") and str(h.get("order_id") or "").strip().upper() == oc
            ]
            if matching_active:
                refund_amt = sum(max(0, int(h.get("deducted_amount") or 0)) for h in matching_active)
                new_hist = []
                for h in hist:
                    if not h.get("released") and str(h.get("order_id") or "").strip().upper() == oc:
                        h_copy = dict(h)
                        h_copy["released"] = True
                        h_copy["released_at"] = now_iso
                        new_hist.append(h_copy)
                    else:
                        new_hist.append(h)
                active_usage_hist = [
                    h for h in new_hist
                    if not h.get("released")
                    and str(h.get("type") or "").strip().upper() not in ("TOPUP", "REFUND")
                    and str(h.get("order_id") or "").strip()
                ]
                new_rem = min(init_amt, rem_amt + refund_amt)
                new_used = max(0, init_amt - new_rem)
                last_active = active_usage_hist[-1] if active_usage_hist else None
                last_order_id = (
                    str(last_active.get("order_id") or "").strip().upper()[:32] or None
                    if last_active else None
                )
                last_dt = _parse_dt_vn(last_active.get("used_at")) if last_active else None

                v.initial_amount = init_amt
                v.remaining_amount = new_rem
                v.amount = new_rem
                v.used_amount = new_used
                v.status = "ACTIVE" if new_rem > 0 else "USED"
                v.used_order_code = last_order_id
                v.used_order_id = last_order_id
                v.used_at = last_dt
                v.usage_history = json.dumps(new_hist, ensure_ascii=False)
                changed = True
            else:
                already_released = any(
                    h.get("released") and str(h.get("order_id") or "").strip().upper() == oc
                    for h in hist
                )
                if (
                    not already_released
                    and not hist
                    and st == "USED"
                    and (
                        str(v.used_order_code or "").strip().upper() == oc
                        or str(v.used_order_id or "").strip().upper() == oc
                    )
                ):
                    v.initial_amount = init_amt
                    v.remaining_amount = init_amt
                    v.amount = init_amt
                    v.used_amount = 0
                    v.status = "ACTIVE"
                    v.used_order_id = None
                    v.used_order_code = None
                    v.used_at = None
                    changed = True

        if changed:
            if owns_db:
                db.commit()
            else:
                db.flush()
        return changed
    except Exception:
        if owns_db:
            try:
                db.rollback()
            except Exception:
                pass
        raise
    finally:
        if owns_db:
            db.close()


def refund_voucher_for_order_item(conn=None, order_obj_or_id=None, reason: str = "") -> dict:
    """
    Atomically restore the exact `voucher_discount` consumed by a single order OR an individual
    child item inside a multi-item Cart Batch back into its original `RefundVoucher`.
    - Idempotent: guarded by both `order.extra_data["voucher_refunded"]` and `usage_history` entry.
    - Auto-reactivates `USED` vouchers back to `ACTIVE` when `remaining_amount > 0`.
    """
    owns_db = not (conn is not None and hasattr(conn, "query"))
    db = conn if not owns_db else SessionLocal()
    try:
        order_obj = None
        if isinstance(order_obj_or_id, str):
            oid = str(order_obj_or_id).strip().upper()[:32]
            if not oid:
                return {"ok": False, "refunded": False, "amount": 0}
            order_obj = db.query(Order).filter(func.upper(Order.order_id) == oid).first()
        elif order_obj_or_id is not None:
            order_obj = order_obj_or_id
            oid = str(getattr(order_obj, "order_id", "") or "").strip().upper()[:32]
        else:
            return {"ok": False, "refunded": False, "amount": 0}

        if not order_obj:
            released = release_refund_voucher_for_order(db, oid)
            return {"ok": True, "refunded": bool(released), "amount": 0, "via_release": bool(released)}

        if order_obj.get_extra("voucher_refunded"):
            return {
                "ok": True,
                "refunded": False,
                "already_refunded": True,
                "code": order_obj.get_extra("voucher_code"),
                "amount": 0,
            }

        v_code = str(order_obj.get_extra("voucher_code") or "").strip().upper()[:32]
        try:
            v_disc = max(0, int(order_obj.get_extra("voucher_discount") or 0))
        except (TypeError, ValueError):
            v_disc = 0
        bcode = str(
            getattr(order_obj, "batch_code", None)
            or order_obj.get_extra("batch_code")
            or ""
        ).strip().upper()[:32]

        # If order has no explicit voucher metadata, attempt legacy release by exact order_id
        if not v_code or v_disc <= 0:
            if not bcode:
                released = release_refund_voucher_for_order(db, oid)
                if released:
                    order_obj.set_extra("voucher_refunded", True)
                    if owns_db:
                        db.commit()
                    else:
                        db.flush()
                return {"ok": True, "refunded": bool(released), "amount": 0, "via_release": bool(released)}
            return {"ok": True, "refunded": False, "amount": 0}

        v_row = (
            db.query(RefundVoucher)
            .filter(func.upper(RefundVoucher.code) == v_code)
            .first()
        )
        if not v_row or str(v_row.status or "").strip().upper() == "REVOKED":
            return {"ok": True, "refunded": False, "code": v_code, "amount": 0}

        init_amt, rem_amt, _used_amt, hist = _resolve_voucher_balances(
            v_row.amount,
            getattr(v_row, "initial_amount", None),
            getattr(v_row, "remaining_amount", None),
            getattr(v_row, "used_amount", 0),
            v_row.status,
            getattr(v_row, "usage_history", None),
        )

        # Idempotency check in voucher usage_history (survives even after Order row is deleted)
        already_logged = any(
            (
                str(h.get("type") or "").strip().upper() == "REFUND"
                and str(h.get("order_id") or "").strip().upper() == oid
            )
            or (
                bool(h.get("released"))
                and str(h.get("order_id") or "").strip().upper() == oid
            )
            for h in hist
        )
        if already_logged:
            order_obj.set_extra("voucher_refunded", True)
            if owns_db:
                db.commit()
            else:
                db.flush()
            return {
                "ok": True,
                "refunded": False,
                "already_refunded": True,
                "code": v_row.code,
                "amount": 0,
                "remaining_after": rem_amt,
            }

        max_refundable = max(0, init_amt - rem_amt)
        refund_amt = min(v_disc, max_refundable)
        if refund_amt <= 0:
            return {
                "ok": True,
                "refunded": False,
                "code": v_row.code,
                "amount": 0,
                "remaining_after": rem_amt,
            }

        was_used = str(v_row.status or "").strip().upper() == "USED"
        new_rem = min(init_amt, rem_amt + refund_amt)
        new_used = max(0, init_amt - new_rem)
        now_iso = _dt_to_iso(now_gmt7())
        new_hist = list(hist)
        new_hist.append({
            "type": "REFUND",
            "order_id": oid,
            "batch_code": bcode,
            "amount": refund_amt,
            "remaining_after": new_rem,
            "note": str(reason or f"Hoàn số dư voucher từ đơn #{oid}").strip()[:200],
            "at": now_iso,
        })

        v_row.initial_amount = init_amt
        v_row.remaining_amount = new_rem
        v_row.amount = new_rem
        v_row.used_amount = new_used
        v_row.status = "ACTIVE" if new_rem > 0 else "USED"
        v_row.usage_history = json.dumps(new_hist, ensure_ascii=False)

        order_obj.set_extra("voucher_refunded", True)
        order_obj.set_extra("voucher_refunded_amount", refund_amt)

        if owns_db:
            db.commit()
        else:
            db.flush()

        return {
            "ok": True,
            "refunded": True,
            "code": v_row.code,
            "amount": refund_amt,
            "remaining_after": new_rem,
            "initial_amount": init_amt,
            "status": v_row.status,
            "reactivated": bool(was_used and v_row.status == "ACTIVE"),
        }
    except Exception:
        if owns_db:
            try:
                db.rollback()
            except Exception:
                pass
        raise
    finally:
        if owns_db:
            db.close()


def create_gift_record(
    conn,
    order_code,
    service_code,
    quantity,
    sender_name,
    wish_message,
    package_name=None,
    card_theme="birthday",
    music_box_enabled=True,
    riddle_question="",
    riddle_answer=None,
    riddle_answer_hash=None,
    unlock_at=None,
) -> str:
    """Create a GiftLink row for an order and return its generated gift_token."""
    oc = str(order_code or "").strip()[:32]
    sc = str(service_code or "").strip()[:32]
    pkg = str(package_name).strip()[:128] if package_name else None
    qty = int(quantity or 1)
    sender = str(sender_name or "").strip()[:80]
    wish = str(wish_message or "")
    theme_val = str(card_theme or "birthday").strip().lower()[:32] or "birthday"
    music_val = True if music_box_enabled is None else bool(music_box_enabled)
    riddle_q = str(riddle_question or "").strip()[:200]
    if riddle_answer_hash is not None and str(riddle_answer_hash).strip():
        riddle_hash = str(riddle_answer_hash).strip().lower()[:128]
    elif riddle_answer is not None and str(riddle_answer).strip():
        riddle_hash = hash_gift_riddle_answer(riddle_answer)
    else:
        riddle_hash = ""
    unlock_dt = _parse_dt_vn(unlock_at) if unlock_at is not None else None
    token = secrets.token_urlsafe(18)
    paid_statuses = ("PAID", "COMPLETED", "DONE", "PROCESSING")

    own_session = conn is None
    db = SessionLocal() if own_session else conn

    try:
        if _is_sa_session(db):
            order = db.query(Order).filter(Order.order_id == oc).first() if oc else None
            is_paid = bool(order and str(order.status or "").upper() in paid_statuses)
            claim_status = "READY" if is_paid else "WAITING_PAYMENT"

            gift = GiftLink(
                gift_token=token,
                order_code=oc,
                service_code=sc,
                package_name=pkg,
                quantity=qty,
                sender_name=sender,
                wish_message=wish,
                card_theme=theme_val,
                music_box_enabled=music_val,
                riddle_question=riddle_q,
                riddle_answer_hash=riddle_hash,
                unlock_at=unlock_dt,
                claim_status=claim_status,
                created_at=now_gmt7(),
            )
            db.add(gift)
            db.commit()
            return token

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            is_paid = False
            if oc:
                cur.execute(f"SELECT status FROM orders WHERE order_id = {ph} LIMIT 1", (oc,))
                order_row = cur.fetchone()
                if order_row:
                    st = str(_row_val(order_row, 0, "status") or "").upper()
                    is_paid = st in paid_statuses

            claim_status = "READY" if is_paid else "WAITING_PAYMENT"
            cur.execute(
                f"INSERT INTO gift_links "
                f"(gift_token, order_code, service_code, package_name, quantity, sender_name, wish_message, "
                f"card_theme, music_box_enabled, riddle_question, riddle_answer_hash, unlock_at, claim_status, created_at) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                (
                    token, oc, sc, pkg, qty, sender, wish,
                    theme_val, music_val, riddle_q, riddle_hash, unlock_dt, claim_status, now_gmt7(),
                ),
            )
            db.commit()
            return token
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_session:
            db.close()


def is_gift_order(conn, order_obj) -> bool:
    """Return True if an order is an unclaimed gift waiting for recipient claim."""
    if not order_obj:
        return False
    if str(getattr(order_obj, "partner_status", "") or "").strip().upper() == "GIFT_READY":
        return True
    for attr in ("target", "code", "username", "link", "uid"):
        if str(getattr(order_obj, attr, "") or "").strip().upper() == "GIFT_PENDING":
            return True
    oid = str(getattr(order_obj, "order_id", "") or "").strip()
    if not oid:
        return False
    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        if _is_sa_session(db):
            if own_session:
                gift = db.query(GiftLink).filter(GiftLink.order_code == oid).first()
            else:
                with db.begin_nested():
                    gift = db.query(GiftLink).filter(GiftLink.order_code == oid).first()
            return bool(gift and str(gift.claim_status or "").upper() != "CLAIMED")
        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(f"SELECT claim_status FROM gift_links WHERE order_code = {ph} LIMIT 1", (oid,))
            row = cur.fetchone()
            return bool(row and str(_row_val(row, 0, "claim_status") or "").upper() != "CLAIMED")
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        if own_session:
            try:
                db.rollback()
            except Exception:
                pass
        return False
    finally:
        if own_session:
            db.close()


def get_gift_link_summary_by_order(conn, order_code) -> dict | None:
    """Return a plain dict summary of the GiftLink row matching `order_code` (case-insensitive), or None."""
    oc = str(order_code or "").strip()
    if not oc:
        return None
    oc_upper = oc.upper()

    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        if _is_sa_session(db):
            if own_session:
                gift = (
                    db.query(GiftLink)
                    .filter(func.upper(GiftLink.order_code) == oc_upper)
                    .first()
                )
            else:
                with db.begin_nested():
                    gift = (
                        db.query(GiftLink)
                        .filter(func.upper(GiftLink.order_code) == oc_upper)
                        .first()
                    )
            if not gift:
                return None
            return {
                "gift_token": gift.gift_token,
                "order_code": gift.order_code,
                "claim_status": str(gift.claim_status or "WAITING_PAYMENT").strip().upper(),
                "claimed_at": format_datetime_vn(gift.claimed_at) if gift.claimed_at else None,
                "claimed_at_iso": _dt_to_iso(gift.claimed_at) if gift.claimed_at else None,
                "claimed_target": gift.claimed_target,
                "sender_name": gift.sender_name or "",
                "wish_message": gift.wish_message or "",
            }

        ph = _db_ph(getattr(db, "connection", db))
        close_cur = hasattr(db, "cursor")
        cur = db.cursor() if close_cur else db
        try:
            cur.execute(
                f"SELECT gift_token, order_code, claim_status, claimed_at, claimed_target, sender_name, wish_message "
                f"FROM gift_links WHERE UPPER(order_code) = {ph} LIMIT 1",
                (oc_upper,),
            )
            row = cur.fetchone()
            if not row:
                return None
            claimed_raw = _row_val(row, 3, "claimed_at")
            return {
                "gift_token": _row_val(row, 0, "gift_token"),
                "order_code": _row_val(row, 1, "order_code"),
                "claim_status": str(_row_val(row, 2, "claim_status") or "WAITING_PAYMENT").strip().upper(),
                "claimed_at": format_datetime_vn(claimed_raw) if claimed_raw else None,
                "claimed_at_iso": _dt_to_iso(claimed_raw) if claimed_raw else None,
                "claimed_target": _row_val(row, 4, "claimed_target"),
                "sender_name": _row_val(row, 5, "sender_name") or "",
                "wish_message": _row_val(row, 6, "wish_message") or "",
            }
        finally:
            if close_cur:
                try:
                    cur.close()
                except Exception:
                    pass
    except Exception:
        if own_session:
            try:
                db.rollback()
            except Exception:
                pass
        return None
    finally:
        if own_session:
            db.close()


def sync_gift_status_from_order(conn, gift_token_or_order_code) -> str | None:
    """Sync gift_links.claim_status from WAITING_PAYMENT -> READY when parent order is paid."""
    key = str(gift_token_or_order_code or "").strip()
    if not key:
        return None

    paid_statuses = ("PAID", "PROCESSING", "COMPLETED", "DONE", "SUCCESS")
    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        if _is_sa_session(db):
            from sqlalchemy import or_
            gift = (
                db.query(GiftLink)
                .filter(or_(GiftLink.gift_token == key, func.upper(GiftLink.order_code) == key.upper()))
                .first()
            )
            if not gift:
                return None
            cur_claim = str(gift.claim_status or "WAITING_PAYMENT").upper()
            if cur_claim == "WAITING_PAYMENT":
                order = db.query(Order).filter(func.upper(Order.order_id) == str(gift.order_code or "").upper()).first()
                if order and (
                    order.paid_at is not None
                    or str(order.status or "").strip().upper() in paid_statuses
                ):
                    gift.claim_status = "READY"
                    db.commit()
                    return "READY"
            return cur_claim

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(
                f"SELECT gift_token, order_code, claim_status FROM gift_links "
                f"WHERE gift_token = {ph} OR UPPER(order_code) = {ph} LIMIT 1",
                (key, key.upper()),
            )
            row = cur.fetchone()
            if not row:
                return None
            tok_val = _row_val(row, 0, "gift_token")
            oc_val = _row_val(row, 1, "order_code")
            cur_claim = str(_row_val(row, 2, "claim_status") or "WAITING_PAYMENT").upper()
            if cur_claim == "WAITING_PAYMENT" and oc_val:
                cur.execute(
                    f"SELECT status, paid_at FROM orders WHERE order_id = {ph} LIMIT 1",
                    (oc_val,),
                )
                orow = cur.fetchone()
                if orow:
                    ost = str(_row_val(orow, 0, "status") or "").strip().upper()
                    opaid = _row_val(orow, 1, "paid_at")
                    if opaid is not None or ost in paid_statuses:
                        cur.execute(
                            f"UPDATE gift_links SET claim_status = {ph} WHERE gift_token = {ph} AND claim_status = {ph}",
                            ("READY", tok_val, "WAITING_PAYMENT"),
                        )
                        db.commit()
                        return "READY"
            return cur_claim
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_session:
            db.close()


def mark_gift_ready_by_order(conn, order_code) -> bool:
    """Transition gift_links rows from WAITING_PAYMENT to READY for a given order_code."""
    oc = str(order_code or "").strip()[:32]
    if not oc:
        return False

    own_session = conn is None
    db = SessionLocal() if own_session else conn

    try:
        if _is_sa_session(db):
            updated = (
                db.query(GiftLink)
                .filter(GiftLink.order_code == oc, GiftLink.claim_status == "WAITING_PAYMENT")
                .update({GiftLink.claim_status: "READY"}, synchronize_session=False)
            )
            db.commit()
            return bool(updated and updated > 0)

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(
                f"UPDATE gift_links SET claim_status = {ph} WHERE order_code = {ph} AND claim_status = {ph}",
                ("READY", oc, "WAITING_PAYMENT"),
            )
            db.commit()
            return bool(cur.rowcount and cur.rowcount > 0)
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_session:
            db.close()


def is_claimed_locket_vip_gift(gift_obj, parent_order=None) -> bool:
    """Return True if a CLAIMED Locket gift belongs to a paid Giữ Gold (with_dns/VIP) package."""
    if not gift_obj:
        return False

    def _g(obj, field, default=""):
        if obj is None:
            return default
        if isinstance(obj, dict):
            return obj.get(field, default)
        return getattr(obj, field, default)

    if str(_g(gift_obj, "claim_status", "") or "").strip().upper() != "CLAIMED":
        return False
    svc = str(_g(gift_obj, "service_code", "") or _g(parent_order, "service_type", "") or "").strip().lower()
    if svc != "locket":
        return False

    gift_pkg = str(_g(gift_obj, "package_name", "") or "").strip().lower()
    ord_pkg = str(_g(parent_order, "package_name", "") or "").strip().lower()
    ord_type = str(_g(parent_order, "package_type", "") or _g(parent_order, "package_id", "") or "").strip().lower()
    combined_pkg = f"{gift_pkg} {ord_pkg} {ord_type}".strip()

    for non_locket_kw in ("tăng hot", "tang hot", "hot like", "hot lửa", "hot lua", "hot tim", "chung sức", "chung suc", "liên quân", "lien quan"):
        if non_locket_kw in combined_pkg:
            return False

    if ord_type == "no_dns" or "không giữ gold" in combined_pkg or "khong giu gold" in combined_pkg or "no_dns" in combined_pkg:
        return False

    if parent_order is not None:
        st = str(_g(parent_order, "status", "") or "").strip().upper()
        if st in ("CANCELLED", "EXPIRED", "FAILED", "PENDING", "WAITING_PAYMENT") and not _g(parent_order, "paid_at", None):
            return False

    has_dns_link = bool(_g(parent_order, "dns_link", None) or _g(parent_order, "module_link", None))
    is_keep_gold = (
        ord_type == "with_dns"
        or "with_dns" in combined_pkg
        or "giữ gold" in combined_pkg
        or "giu gold" in combined_pkg
        or "vĩnh viễn" in combined_pkg
        or "vinh vien" in combined_pkg
        or "dns" in combined_pkg
        or has_dns_link
    )
    return bool(is_keep_gold)


def _build_claimed_locket_vip_gift_assets(tok: str, claimed_target: str = "", parent_order=None) -> dict:
    """Build VIP DNS/Module/2-Video URLs for a claimed Locket Giữ Gold gift with HMAC-free fallback."""
    username_src = claimed_target or (
        (parent_order.get("username") if isinstance(parent_order, dict) else getattr(parent_order, "username", ""))
        if parent_order is not None else ""
    )
    clean_u = re.sub(r"[^a-zA-Z0-9_.-]", "", str(username_src or "").lstrip("@")) or "VIP"
    dns_url = f"/download-config?u={clean_u}&gift_token={tok}"
    existing_mod = (
        (parent_order.get("module_link") if isinstance(parent_order, dict) else getattr(parent_order, "module_link", None))
        if parent_order is not None else None
    )
    mod_url = existing_mod or f"/api/download/sgmodule?gift_token={tok}"

    v_token = ""
    if parent_order is not None:
        oid = parent_order.get("order_id") if isinstance(parent_order, dict) else getattr(parent_order, "order_id", None)
        if oid:
            try:
                from utils import generate_hmac_video_token
                v_token = generate_hmac_video_token(oid)
            except Exception:
                v_token = str(
                    (parent_order.get("token") if isinstance(parent_order, dict) else getattr(parent_order, "token", ""))
                    or ""
                ).strip()

    token_suffix = f"&token={v_token}" if v_token else ""
    vid_sr = f"/api/video/guide?type=shadowrocket&gift_token={tok}{token_suffix}"
    vid_mod = f"/api/video/guide?type=module&gift_token={tok}{token_suffix}"
    return {
        "show_locket_vip_config": True,
        "has_dns_assets": True,
        "dns_url": dns_url,
        "dns_link": dns_url,
        "module_link": mod_url,
        "video_shadowrocket_url": vid_sr,
        "video_module_url": vid_mod,
        "video_guide_shadowrocket_url": vid_sr,
        "video_guide_module_url": vid_mod,
    }


def get_public_gift_info(conn, token) -> dict | None:
    """Return non-sensitive public gift details for a gift_token (NEVER order_code, amount, or buyer's zalo)."""
    tok = str(token or "").strip()
    if not tok:
        return None

    own_session = conn is None
    db = SessionLocal() if own_session else conn

    try:
        sync_gift_status_from_order(db, tok)
        if _is_sa_session(db):
            gift = db.query(GiftLink).filter(GiftLink.gift_token == tok).first()
            if not gift:
                return None
            info = gift.to_public_dict()
            if str(gift.claim_status or "").upper() == "CLAIMED" and str(gift.service_code or "").lower() == "locket":
                parent_order = db.query(Order).filter(Order.order_id == gift.order_code).first() if gift.order_code else None
                if is_claimed_locket_vip_gift(gift, parent_order):
                    info.update(_build_claimed_locket_vip_gift_assets(tok, gift.claimed_target or "", parent_order))
            return info

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(
                f"SELECT service_code, package_name, quantity, sender_name, wish_message, claim_status, "
                f"order_code, claimed_target, card_theme, music_box_enabled, riddle_question, "
                f"riddle_answer_hash, unlock_at "
                f"FROM gift_links WHERE gift_token = {ph} LIMIT 1",
                (tok,),
            )
            row = cur.fetchone()
            if not row:
                return None
            music_raw = _row_val(row, 9, "music_box_enabled")
            riddle_hash = str(_row_val(row, 11, "riddle_answer_hash") or "").strip()
            unlock_dt = _parse_dt_vn(_row_val(row, 12, "unlock_at"))
            info = {
                "service_code": _row_val(row, 0, "service_code"),
                "package_name": _row_val(row, 1, "package_name"),
                "quantity": int(_row_val(row, 2, "quantity") or 1),
                "sender_name": _row_val(row, 3, "sender_name") or "",
                "wish_message": _row_val(row, 4, "wish_message") or "",
                "claim_status": _row_val(row, 5, "claim_status"),
                "card_theme": str(_row_val(row, 8, "card_theme") or "birthday").strip() or "birthday",
                "music_box_enabled": True if music_raw is None else bool(music_raw),
                "has_riddle": bool(riddle_hash),
                "riddle_question": str(_row_val(row, 10, "riddle_question") or "").strip(),
                "unlock_at": format_datetime_vn(unlock_dt) if unlock_dt else None,
                "unlock_at_iso": _dt_to_iso(unlock_dt) if unlock_dt else None,
                "is_locked_by_time": bool(unlock_dt is not None and unlock_dt > now_gmt7()),
            }
            order_code_val = _row_val(row, 6, "order_code")
            claimed_target_val = _row_val(row, 7, "claimed_target") or ""
            if str(info["claim_status"] or "").upper() == "CLAIMED" and str(info["service_code"] or "").lower() == "locket":
                parent_dict = None
                if order_code_val:
                    cur.execute(
                        f"SELECT order_id, service_type, package_type, package_id, package_name, status, paid_at, username, token, dns_link, module_link "
                        f"FROM orders WHERE order_id = {ph} LIMIT 1",
                        (order_code_val,),
                    )
                    orow = cur.fetchone()
                    if orow:
                        parent_dict = {
                            "order_id": _row_val(orow, 0, "order_id"),
                            "service_type": _row_val(orow, 1, "service_type"),
                            "package_type": _row_val(orow, 2, "package_type"),
                            "package_id": _row_val(orow, 3, "package_id"),
                            "package_name": _row_val(orow, 4, "package_name"),
                            "status": _row_val(orow, 5, "status"),
                            "paid_at": _row_val(orow, 6, "paid_at"),
                            "username": _row_val(orow, 7, "username"),
                            "token": _row_val(orow, 8, "token"),
                            "dns_link": _row_val(orow, 9, "dns_link"),
                            "module_link": _row_val(orow, 10, "module_link"),
                        }
                if is_claimed_locket_vip_gift(info, parent_dict):
                    info.update(_build_claimed_locket_vip_gift_assets(tok, claimed_target_val, parent_dict))
            return info
        finally:
            try:
                cur.close()
            except Exception:
                pass
    finally:
        if own_session:
            db.close()


def claim_gift_record(conn, token, claimed_target) -> dict:
    """Atomically claim a READY gift link once and record claimed_target."""
    tok = str(token or "").strip()
    target_str = str(claimed_target or "").strip()[:255]
    if not tok:
        return {"ok": False, "error": "Thiếu mã quà tặng"}
    if not target_str:
        return {"ok": False, "error": "Thiếu thông tin người nhận"}

    now_dt = now_gmt7()
    own_session = conn is None
    db = SessionLocal() if own_session else conn

    try:
        sync_gift_status_from_order(db, tok)
        if _is_sa_session(db):
            updated = (
                db.query(GiftLink)
                .filter(GiftLink.gift_token == tok, GiftLink.claim_status == "READY")
                .update(
                    {
                        GiftLink.claim_status: "CLAIMED",
                        GiftLink.claimed_target: target_str,
                        GiftLink.claimed_at: now_dt,
                    },
                    synchronize_session=False,
                )
            )
            db.commit()
            db.expire_all()
            gift = db.query(GiftLink).filter(GiftLink.gift_token == tok).first()
            if updated and updated > 0 and gift:
                return {
                    "ok": True,
                    "order_code": gift.order_code,
                    "service_code": gift.service_code,
                    "quantity": int(gift.quantity or 1),
                }
            if not gift:
                return {"ok": False, "error": "Link quà tặng không tồn tại"}
            if gift.claim_status == "CLAIMED":
                return {"ok": False, "error": "Quà tặng đã được nhận trước đó"}
            if gift.claim_status == "WAITING_PAYMENT":
                return {"ok": False, "error": "Đơn quà tặng chưa thanh toán"}
            return {"ok": False, "error": f"Không thể nhận quà (trạng thái: {gift.claim_status})"}

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(
                f"UPDATE gift_links SET claim_status = {ph}, claimed_target = {ph}, claimed_at = {ph} "
                f"WHERE gift_token = {ph} AND claim_status = {ph}",
                ("CLAIMED", target_str, now_dt, tok, "READY"),
            )
            affected = cur.rowcount or 0
            db.commit()
            if affected > 0:
                cur.execute(
                    f"SELECT order_code, service_code, quantity FROM gift_links WHERE gift_token = {ph} LIMIT 1",
                    (tok,),
                )
                row = cur.fetchone()
                if row:
                    return {
                        "ok": True,
                        "order_code": _row_val(row, 0, "order_code"),
                        "service_code": _row_val(row, 1, "service_code"),
                        "quantity": int(_row_val(row, 2, "quantity") or 1),
                    }
            cur.execute(f"SELECT claim_status FROM gift_links WHERE gift_token = {ph} LIMIT 1", (tok,))
            row = cur.fetchone()
            if not row:
                return {"ok": False, "error": "Link quà tặng không tồn tại"}
            st = _row_val(row, 0, "claim_status")
            if st == "CLAIMED":
                return {"ok": False, "error": "Quà tặng đã được nhận trước đó"}
            if st == "WAITING_PAYMENT":
                return {"ok": False, "error": "Đơn quà tặng chưa thanh toán"}
            return {"ok": False, "error": f"Không thể nhận quà (trạng thái: {st})"}
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_session:
            db.close()


def get_daily_digest_summary(conn=None) -> dict:
    """Thống kê đơn hàng hôm nay theo giờ VN (UTC+7)."""
    now_vn = now_gmt7()
    today_date = now_vn.date()
    date_vn = today_date.strftime("%Y-%m-%d")

    own_session = conn is None
    db = SessionLocal() if own_session else conn

    done_count = 0
    failed_count = 0
    revenue = 0
    cost = 0
    service_counts = {}

    try:
        if _is_sa_session(db):
            rows = db.query(
                Order.status,
                Order.service_type,
                Order.amount,
                Order.cost_amount,
                Order.created_at,
            ).all()
            iter_rows = [
                (r[0], r[1], r[2], r[3], r[4]) for r in rows
            ]
        else:
            cur = db.cursor()
            try:
                cur.execute("SELECT status, service_type, amount, cost_amount, created_at FROM orders")
                raw_rows = cur.fetchall()
                iter_rows = [
                    (
                        _row_val(r, 0, "status"),
                        _row_val(r, 1, "service_type"),
                        _row_val(r, 2, "amount"),
                        _row_val(r, 3, "cost_amount"),
                        _row_val(r, 4, "created_at"),
                    )
                    for r in raw_rows
                ]
            finally:
                try:
                    cur.close()
                except Exception:
                    pass

        for status_val, service_val, amount_val, cost_val, created_val in iter_rows:
            dt_vn = _parse_dt_vn(created_val)
            if not dt_vn or dt_vn.date() != today_date:
                continue
            st = str(status_val or "").upper()
            if st in ("COMPLETED", "DONE"):
                done_count += 1
            elif st in ("FAILED", "CANCELLED"):
                failed_count += 1

            if st in PAID_STATUSES:
                revenue += int(amount_val or 0)
                cost += int(cost_val or 0)
                svc = str(service_val or "").strip() or "unknown"
                service_counts[svc] = service_counts.get(svc, 0) + 1

        top_service = ""
        top_count = 0
        if service_counts:
            top_service, top_count = max(service_counts.items(), key=lambda kv: kv[1])

        return {
            "date_vn": date_vn,
            "done_count": done_count,
            "failed_count": failed_count,
            "revenue": revenue,
            "cost": cost,
            "profit": revenue - cost,
            "top_service": top_service,
            "top_count": top_count,
        }
    finally:
        if own_session:
            db.close()


def _coerce_db_bool(val, default=False):
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        return val.strip().lower() not in ("", "0", "false", "no", "off")
    return bool(val)


def get_hotlike_maintenance_state(conn=None) -> dict:
    """Read persistent AutoNhanh (Chung Sức / Fire / Moment) maintenance state (SQLite/Postgres/SA)."""
    default_state = {
        "chung_suc_maintenance": False,
        "fire_maintenance": False,
        "moment_maintenance": False,
        "chung_suc_status": "UNKNOWN",
        "fire_status": "UNKNOWN",
        "moment_status": "UNKNOWN",
        "checked_at": None,
        "raw_reason": "",
        "detail": "",
    }
    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        if _is_sa_session(db):
            row = db.query(HotlikeMaintenanceState).filter_by(id=1).first()
            return row.to_dict() if row else dict(default_state)

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(
                f"SELECT fire_maintenance, moment_maintenance, fire_status, moment_status, "
                f"checked_at, raw_reason, chung_suc_maintenance, chung_suc_status "
                f"FROM hotlike_maintenance_state WHERE id = {ph}",
                (1,),
            )
            row = cur.fetchone()
            if not row:
                return dict(default_state)
            reason_txt = str(_row_val(row, 5, "raw_reason") or "")
            return {
                "fire_maintenance": _coerce_db_bool(_row_val(row, 0, "fire_maintenance"), False),
                "moment_maintenance": _coerce_db_bool(_row_val(row, 1, "moment_maintenance"), False),
                "fire_status": str(_row_val(row, 2, "fire_status") or "UNKNOWN"),
                "moment_status": str(_row_val(row, 3, "moment_status") or "UNKNOWN"),
                "checked_at": _dt_to_iso(_row_val(row, 4, "checked_at")),
                "raw_reason": reason_txt,
                "detail": reason_txt,
                "chung_suc_maintenance": _coerce_db_bool(_row_val(row, 6, "chung_suc_maintenance"), False),
                "chung_suc_status": str(_row_val(row, 7, "chung_suc_status") or "UNKNOWN"),
            }
        finally:
            try:
                cur.close()
            except Exception:
                pass
    finally:
        if own_session:
            db.close()


_HOTLIKE_MAINT_REOPEN_SEQ = 0


def _dispatch_hotlike_maintenance_reopen_safe(
    prev_cm: bool,
    prev_fm: bool,
    prev_mm: bool,
    next_cm: bool,
    next_fm: bool,
    next_mm: bool,
) -> None:
    """Trigger MaintenanceAlert reopen alerts when upstream Hotlike/Chung Sức maintenance flips True -> False."""
    global _HOTLIKE_MAINT_REOPEN_SEQ
    _HOTLIKE_MAINT_REOPEN_SEQ += 1

    reopened: list[tuple[str, str]] = []
    if prev_fm and not next_fm:
        reopened.append(("fire", "Tăng Hot Lửa Liên Quân"))
    if prev_mm and not next_mm:
        reopened.append(("moment", "Tăng Tim Khoảnh Khắc Liên Quân"))
    if (prev_fm or prev_mm) and (not next_fm and not next_mm):
        reopened.append(("hotlike", "Tăng Hot Liên Quân"))
    if prev_cm and not next_cm:
        reopened.append(("chungsuc", "Chung Sức Liên Quân"))
    if not reopened:
        return

    try:
        from services.telegram_customer_service import notify_maintenance_reopen_for_service
    except Exception:
        return

    for svc_key, svc_label in reopened:
        try:
            notify_maintenance_reopen_for_service(svc_key, svc_label)
        except Exception:
            pass


def save_hotlike_maintenance_state(
    conn=None,
    fire_maintenance=None,
    moment_maintenance=None,
    fire_status=None,
    moment_status=None,
    raw_reason=None,
    chung_suc_maintenance=None,
    chung_suc_status=None,
    detail=None,
) -> dict:
    """Upsert row id=1 in hotlike_maintenance_state, preserving booleans when status is UNKNOWN."""
    own_session = conn is None
    db = SessionLocal() if own_session else conn
    now_dt = now_gmt7()
    effective_reason = detail if raw_reason is None and detail is not None else raw_reason

    def _compute_next(
        existing_cs_m, existing_fire_m, existing_moment_m,
        existing_cs_st, existing_fire_st, existing_moment_st, existing_reason
    ):
        next_cs_st = (
            str(chung_suc_status).strip().upper() if chung_suc_status is not None else existing_cs_st
        ) or existing_cs_st or "UNKNOWN"
        if chung_suc_status is not None and next_cs_st == "UNKNOWN":
            next_cs_m = existing_cs_m
        elif chung_suc_maintenance is not None:
            next_cs_m = bool(chung_suc_maintenance)
        else:
            next_cs_m = existing_cs_m

        next_fire_st = (
            str(fire_status).strip().upper() if fire_status is not None else existing_fire_st
        ) or existing_fire_st or "UNKNOWN"
        if fire_status is not None and next_fire_st == "UNKNOWN":
            next_fire_m = existing_fire_m
        elif fire_maintenance is not None:
            next_fire_m = bool(fire_maintenance)
        else:
            next_fire_m = existing_fire_m

        next_moment_st = (
            str(moment_status).strip().upper() if moment_status is not None else existing_moment_st
        ) or existing_moment_st or "UNKNOWN"
        if moment_status is not None and next_moment_st == "UNKNOWN":
            next_moment_m = existing_moment_m
        elif moment_maintenance is not None:
            next_moment_m = bool(moment_maintenance)
        else:
            next_moment_m = existing_moment_m

        next_reason = str(effective_reason) if effective_reason is not None else existing_reason
        return next_cs_m, next_fire_m, next_moment_m, next_cs_st, next_fire_st, next_moment_st, next_reason

    try:
        if _is_sa_session(db):
            row = db.query(HotlikeMaintenanceState).filter_by(id=1).first()
            if row:
                prev_cm = bool(getattr(row, "chung_suc_maintenance", False))
                prev_fm = bool(row.fire_maintenance)
                prev_mm = bool(row.moment_maintenance)
                next_cm, next_fm, next_mm, next_cs, next_fs, next_ms, next_rr = _compute_next(
                    prev_cm,
                    prev_fm,
                    prev_mm,
                    str(getattr(row, "chung_suc_status", None) or "UNKNOWN"),
                    str(row.fire_status or "UNKNOWN"),
                    str(row.moment_status or "UNKNOWN"),
                    row.raw_reason,
                )
                row.chung_suc_maintenance = next_cm
                row.fire_maintenance = next_fm
                row.moment_maintenance = next_mm
                row.chung_suc_status = next_cs
                row.fire_status = next_fs
                row.moment_status = next_ms
                row.checked_at = now_dt
                row.raw_reason = next_rr
            else:
                prev_cm, prev_fm, prev_mm = False, False, False
                next_cm, next_fm, next_mm, next_cs, next_fs, next_ms, next_rr = _compute_next(
                    False, False, False, "UNKNOWN", "UNKNOWN", "UNKNOWN", None
                )
                row = HotlikeMaintenanceState(
                    id=1,
                    chung_suc_maintenance=next_cm,
                    fire_maintenance=next_fm,
                    moment_maintenance=next_mm,
                    chung_suc_status=next_cs,
                    fire_status=next_fs,
                    moment_status=next_ms,
                    checked_at=now_dt,
                    raw_reason=next_rr,
                )
                db.add(row)
            db.commit()
            result_dict = row.to_dict()
            _dispatch_hotlike_maintenance_reopen_safe(
                prev_cm, prev_fm, prev_mm, bool(next_cm), bool(next_fm), bool(next_mm)
            )
            return result_dict

        ph = _db_ph(db)
        cur = db.cursor()
        try:
            cur.execute(
                f"SELECT chung_suc_maintenance, fire_maintenance, moment_maintenance, "
                f"chung_suc_status, fire_status, moment_status, raw_reason "
                f"FROM hotlike_maintenance_state WHERE id = {ph}",
                (1,),
            )
            existing = cur.fetchone()
            if existing:
                prev_cm = _coerce_db_bool(_row_val(existing, 0, "chung_suc_maintenance"), False)
                prev_fm = _coerce_db_bool(_row_val(existing, 1, "fire_maintenance"), False)
                prev_mm = _coerce_db_bool(_row_val(existing, 2, "moment_maintenance"), False)
                next_cm, next_fm, next_mm, next_cs, next_fs, next_ms, next_rr = _compute_next(
                    prev_cm,
                    prev_fm,
                    prev_mm,
                    str(_row_val(existing, 3, "chung_suc_status") or "UNKNOWN"),
                    str(_row_val(existing, 4, "fire_status") or "UNKNOWN"),
                    str(_row_val(existing, 5, "moment_status") or "UNKNOWN"),
                    _row_val(existing, 6, "raw_reason"),
                )
                cur.execute(
                    f"UPDATE hotlike_maintenance_state "
                    f"SET chung_suc_maintenance = {ph}, fire_maintenance = {ph}, moment_maintenance = {ph}, "
                    f"chung_suc_status = {ph}, fire_status = {ph}, moment_status = {ph}, "
                    f"checked_at = {ph}, raw_reason = {ph} "
                    f"WHERE id = {ph}",
                    (next_cm, next_fm, next_mm, next_cs, next_fs, next_ms, now_dt, next_rr, 1),
                )
            else:
                prev_cm, prev_fm, prev_mm = False, False, False
                next_cm, next_fm, next_mm, next_cs, next_fs, next_ms, next_rr = _compute_next(
                    False, False, False, "UNKNOWN", "UNKNOWN", "UNKNOWN", None
                )
                cur.execute(
                    f"INSERT INTO hotlike_maintenance_state "
                    f"(id, chung_suc_maintenance, fire_maintenance, moment_maintenance, "
                    f"chung_suc_status, fire_status, moment_status, checked_at, raw_reason) "
                    f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                    (1, next_cm, next_fm, next_mm, next_cs, next_fs, next_ms, now_dt, next_rr),
                )
            db.commit()
            result_dict = {
                "chung_suc_maintenance": bool(next_cm),
                "fire_maintenance": bool(next_fm),
                "moment_maintenance": bool(next_mm),
                "chung_suc_status": str(next_cs),
                "fire_status": str(next_fs),
                "moment_status": str(next_ms),
                "checked_at": _dt_to_iso(now_dt),
                "raw_reason": str(next_rr or ""),
                "detail": str(next_rr or ""),
            }
            _dispatch_hotlike_maintenance_reopen_safe(
                prev_cm, prev_fm, prev_mm, bool(next_cm), bool(next_fm), bool(next_mm)
            )
            return result_dict
        finally:
            try:
                cur.close()
            except Exception:
                pass
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        if own_session:
            db.close()



# ==============================================================================
# WEB TRAFFIC ANALYTICS (NO-COOKIE MONTHLY UNIQUE, 30D TREND, ONLINE NOW & SOURCES)
# ==============================================================================

TRAFFIC_SOURCES_ORDER = (
    "Facebook",
    "Zalo",
    "TikTok",
    "Telegram",
    "Tìm kiếm",
    "Trực tiếp",
)

TRAFFIC_SOURCE_META = {
    "Facebook": {"key": "facebook", "label": "Facebook", "emoji": "📘"},
    "Zalo": {"key": "zalo", "label": "Zalo", "emoji": "💬"},
    "TikTok": {"key": "tiktok", "label": "TikTok", "emoji": "🎵"},
    "Telegram": {"key": "telegram", "label": "Telegram", "emoji": "✈️"},
    "Tìm kiếm": {"key": "search", "label": "Tìm kiếm", "emoji": "🔍"},
    "Trực tiếp": {"key": "direct", "label": "Trực tiếp", "emoji": "🌐"},
}

TRAFFIC_TAB_LABELS = {
    "hotlike": "Tăng Hot LQ",
    "chungsuc": "Chung Sức LQ",
    "locket": "Locket Gold",
    "mxh": "Mạng Xã Hội",
    "premium": "Chợ Premium",
    "giftcode": "GiftCode",
    "top": "Top Đại Gia",
    "tools": "Tiện Ích Free",
    "lookup": "Tra Cứu Đơn",
    "guide": "Hướng dẫn sử dụng",
}

_VALID_VID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_VALID_YM_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def classify_traffic_source(ref: str = "", qs: str = "", ua: str = "") -> str:
    """Bóc tách nguồn khách từ referrer, query string và User-Agent."""
    q_low = str(qs or "").strip().lower()
    r_low = str(ref or "").strip().lower()
    u_low = str(ua or "").strip().lower()

    if (
        "fbclid=" in q_low
        or "utm_source=fb" in q_low
        or "utm_source=facebook" in q_low
        or "facebook.com" in r_low
        or "fb.com" in r_low
        or "fb.me" in r_low
        or "fban/" in u_low
        or "fbav/" in u_low
    ):
        return "Facebook"

    if (
        "zarsrc=" in q_low
        or "utm_source=zalo" in q_low
        or "zalo.me" in r_low
        or "zaloapp.com" in r_low
        or "chat.zalo" in r_low
        or "zalo" in u_low
    ):
        return "Zalo"

    if (
        "ttclid=" in q_low
        or "utm_source=tiktok" in q_low
        or "tiktok.com" in r_low
        or "tiktok" in u_low
        or "bytedance" in u_low
        or "musical_ly" in u_low
    ):
        return "TikTok"

    if (
        "tgwebapp" in q_low
        or "utm_source=telegram" in q_low
        or "t.me" in r_low
        or "telegram.me" in r_low
        or "telegram.org" in r_low
    ):
        return "Telegram"

    if (
        "gclid=" in q_low
        or "google." in r_low
        or "coccoc.com" in r_low
        or "bing.com" in r_low
        or "yahoo.com" in r_low
        or "duckduckgo.com" in r_low
    ):
        return "Tìm kiếm"

    return "Trực tiếp"


def _normalize_traffic_tab(raw_tab: str) -> str:
    t = str(raw_tab or "").strip().lower()
    aliases = {
        "hot": "hotlike",
        "followhot": "hotlike",
        "cs": "chungsuc",
        "lk": "locket",
        "smm": "mxh",
        "pr": "premium",
        "leaderboard": "top",
        "tool": "tools",
        "track": "lookup",
        "gc": "giftcode",
        "qua": "giftcode",
        "huongdan": "guide",
        "huong-dan": "guide",
        "hd": "guide",
        "help": "guide",
        "faq": "guide",
    }
    t = aliases.get(t, t)
    return t if t in TRAFFIC_TAB_LABELS else "hotlike"


def _safe_json_dict(raw_text) -> dict:
    if isinstance(raw_text, dict):
        return dict(raw_text)
    if not raw_text:
        return {}
    try:
        parsed = json.loads(raw_text)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def record_public_visit(
    vid: str,
    *,
    is_new_session: bool = False,
    tab: str = "hotlike",
    ref: str = "",
    qs: str = "",
    device: str = "desktop",
    ua: str = "",
    visit_dt: datetime = None,
) -> dict:
    """
    Ghi nhận 1 lượt truy cập hợp lệ (không Cookie):
    - Khử trùng lặp khách duy nhất theo tháng (monthly_visitor_dedup) & theo ngày (last_visit_date).
    - Tăng số ngày quay lại trong tháng (visit_days_count) nếu khách quay lại vào ngày khác.
    - Cập nhật DailyTrafficStat + VisitorPresence (đếm Online Now 5 phút gần nhất).
    """
    clean_vid = str(vid or "").strip()[:64]
    if not clean_vid or not _VALID_VID_RE.match(clean_vid):
        return {"ok": False, "skipped": True, "reason": "invalid_vid"}

    now_vn = visit_dt if visit_dt is not None else now_gmt7()
    if now_vn.tzinfo is None:
        now_vn = now_vn.replace(tzinfo=VN_TZ)
    else:
        now_vn = now_vn.astimezone(VN_TZ)

    today_str = now_vn.strftime("%Y-%m-%d")
    ym_str = now_vn.strftime("%Y-%m")
    norm_tab = _normalize_traffic_tab(tab)
    dev_str = "mobile" if str(device or "").strip().lower() == "mobile" else "desktop"
    source = classify_traffic_source(ref=ref, qs=qs, ua=ua)

    db = SessionLocal()
    try:
        is_new_monthly = False
        is_new_daily = False

        dedup = (
            db.query(MonthlyVisitorDedup)
            .filter(
                MonthlyVisitorDedup.visitor_id == clean_vid,
                MonthlyVisitorDedup.year_month == ym_str,
            )
            .first()
        )
        if dedup is None:
            try:
                with db.begin_nested():
                    dedup = MonthlyVisitorDedup(
                        visitor_id=clean_vid,
                        year_month=ym_str,
                        first_visit_date=today_str,
                        last_visit_date=today_str,
                        visit_days_count=1,
                        last_source=source,
                        created_at=now_vn,
                        updated_at=now_vn,
                    )
                    db.add(dedup)
                    db.flush()
                is_new_monthly = True
                is_new_daily = True
            except IntegrityError:
                dedup = (
                    db.query(MonthlyVisitorDedup)
                    .filter(
                        MonthlyVisitorDedup.visitor_id == clean_vid,
                        MonthlyVisitorDedup.year_month == ym_str,
                    )
                    .first()
                )
                if dedup is not None and dedup.last_visit_date != today_str:
                    dedup.last_visit_date = today_str
                    dedup.visit_days_count = int(dedup.visit_days_count or 1) + 1
                    dedup.last_source = source
                    dedup.updated_at = now_vn
                    is_new_daily = True
        else:
            if dedup.last_visit_date != today_str:
                dedup.last_visit_date = today_str
                dedup.visit_days_count = int(dedup.visit_days_count or 1) + 1
                is_new_daily = True
            if source != "Trực tiếp" or not dedup.last_source:
                dedup.last_source = source
            dedup.updated_at = now_vn

        daily = db.get(DailyTrafficStat, today_str)
        if daily is None:
            try:
                with db.begin_nested():
                    daily = DailyTrafficStat(
                        stat_date=today_str,
                        unique_visitors=0,
                        total_pageviews=0,
                        mobile_views=0,
                        desktop_views=0,
                        sources_json="{}",
                        tabs_json="{}",
                        updated_at=now_vn,
                    )
                    db.add(daily)
                    db.flush()
            except IntegrityError:
                daily = db.get(DailyTrafficStat, today_str)
                if daily is None:
                    daily = DailyTrafficStat(
                        stat_date=today_str,
                        unique_visitors=0,
                        total_pageviews=0,
                        mobile_views=0,
                        desktop_views=0,
                        sources_json="{}",
                        tabs_json="{}",
                        updated_at=now_vn,
                    )
                    db.add(daily)
                    db.flush()

        if is_new_daily:
            daily.unique_visitors = int(daily.unique_visitors or 0) + 1
        daily.total_pageviews = int(daily.total_pageviews or 0) + 1
        if dev_str == "mobile":
            daily.mobile_views = int(daily.mobile_views or 0) + 1
        else:
            daily.desktop_views = int(daily.desktop_views or 0) + 1

        if is_new_daily or is_new_session:
            src_map = _safe_json_dict(daily.sources_json)
            src_map[source] = int(src_map.get(source) or 0) + 1
            daily.sources_json = json.dumps(src_map, ensure_ascii=False)

        tab_map = _safe_json_dict(daily.tabs_json)
        tab_map[norm_tab] = int(tab_map.get(norm_tab) or 0) + 1
        daily.tabs_json = json.dumps(tab_map, ensure_ascii=False)
        daily.updated_at = now_vn

        pres = db.get(VisitorPresence, clean_vid)
        if pres is None:
            try:
                with db.begin_nested():
                    db.add(
                        VisitorPresence(
                            visitor_id=clean_vid,
                            last_seen_at=now_vn,
                            last_tab=norm_tab,
                            last_source=source,
                            device=dev_str,
                        )
                    )
                    db.flush()
            except IntegrityError:
                pres = db.get(VisitorPresence, clean_vid)
                if pres is not None:
                    pres.last_seen_at = now_vn
                    pres.last_tab = norm_tab
                    pres.last_source = source
                    pres.device = dev_str
        else:
            pres.last_seen_at = now_vn
            pres.last_tab = norm_tab
            pres.last_source = source
            pres.device = dev_str

        db.commit()
        return {
            "ok": True,
            "date": today_str,
            "year_month": ym_str,
            "source": source,
            "tab": norm_tab,
            "device": dev_str,
            "is_new_daily": is_new_daily,
            "is_new_monthly": is_new_monthly,
        }
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        _db_logger.debug("[record_public_visit warning] %s", exc)
        return {"ok": False, "error": str(exc)}
    finally:
        db.close()


def _prev_year_month(ym: str) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    if m == 1:
        return f"{y - 1:04d}-12"
    return f"{y:04d}-{m - 1:02d}"


def _format_sources_breakdown(src_counts: dict) -> list:
    total = sum(max(0, int(src_counts.get(s) or 0)) for s in TRAFFIC_SOURCES_ORDER)
    items = []
    for s in TRAFFIC_SOURCES_ORDER:
        cnt = max(0, int(src_counts.get(s) or 0))
        meta = TRAFFIC_SOURCE_META[s]
        pct = round((cnt * 100.0) / total, 1) if total > 0 else 0.0
        items.append({
            "name": s,
            "key": meta["key"],
            "label": meta["label"],
            "emoji": meta["emoji"],
            "count": cnt,
            "pct": pct,
        })
    items.sort(key=lambda x: (-x["count"], TRAFFIC_SOURCES_ORDER.index(x["name"])))
    return items


def _format_top_tabs(tab_counts: dict) -> list:
    total = sum(max(0, int(v or 0)) for v in tab_counts.values())
    rows = []
    for k, label in TRAFFIC_TAB_LABELS.items():
        cnt = max(0, int(tab_counts.get(k) or 0))
        if cnt <= 0:
            continue
        pct = round((cnt * 100.0) / total, 1) if total > 0 else 0.0
        rows.append({
            "key": k,
            "label": label,
            "views": cnt,
            "pct": pct,
        })
    rows.sort(key=lambda x: (-x["views"], x["label"]))
    return rows


def get_traffic_analytics_summary(conn=None, orders=None, traffic_month: str = None) -> dict:
    """
    Tổng hợp toàn bộ thống kê lưu lượng truy cập 1 Tháng (Tháng lịch & 30 ngày trượt),
    Online Now (5 phút gần nhất), Tỷ lệ quay lại, Tỷ lệ chốt đơn & Nguồn khách.
    Tái sử dụng danh sách `orders` từ admin_get_stats (0 extra query vào bảng orders!).
    """
    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        now_vn = now_gmt7()
        today_date = now_vn.date()
        today_str = today_date.strftime("%Y-%m-%d")
        current_ym = today_date.strftime("%Y-%m")

        selected_ym = str(traffic_month or "").strip()
        if not _VALID_YM_RE.match(selected_ym):
            selected_ym = current_ym

        prev_ym = _prev_year_month(selected_ym)
        sel_year, sel_month = int(selected_ym[:4]), int(selected_ym[5:7])
        sel_days_in_month = calendar.monthrange(sel_year, sel_month)[1]
        month_label = f"Tháng {sel_month:02d}/{sel_year}"

        # 1. Online now (active within last 5 minutes)
        online_cutoff = now_vn - timedelta(minutes=5)
        online_now = 0
        try:
            if own_session:
                pres_rows = db.query(VisitorPresence).all()
            else:
                with db.begin_nested():
                    pres_rows = db.query(VisitorPresence).all()
            for pr in pres_rows:
                ls = pr.last_seen_at
                if not ls:
                    continue
                ls_vn = ls.replace(tzinfo=VN_TZ) if ls.tzinfo is None else ls.astimezone(VN_TZ)
                if ls_vn >= online_cutoff:
                    online_now += 1
        except Exception:
            if own_session:
                try:
                    db.rollback()
                except Exception:
                    pass
            online_now = 0

        # 2. Load daily_traffic_stats rows (small table: ~365 rows/year)
        daily_by_date = {}
        available_ym_set = {current_ym, _prev_year_month(current_ym)}
        try:
            if own_session:
                daily_rows = db.query(DailyTrafficStat).all()
            else:
                with db.begin_nested():
                    daily_rows = db.query(DailyTrafficStat).all()
            for row in daily_rows:
                d_str = str(row.stat_date or "").strip()
                if len(d_str) == 10:
                    daily_by_date[d_str] = row
                    available_ym_set.add(d_str[:7])
        except Exception:
            if own_session:
                try:
                    db.rollback()
                except Exception:
                    pass
            daily_by_date = {}

        # 3. Load paid order counts grouped by YYYY-MM-DD (GMT+7) from existing orders list
        paid_statuses = set(PAID_STATUSES)
        if orders is None:
            try:
                if own_session:
                    orders_list = db.query(Order).filter(Order.status.in_(list(paid_statuses))).all()
                else:
                    with db.begin_nested():
                        orders_list = db.query(Order).filter(Order.status.in_(list(paid_statuses))).all()
            except Exception:
                if own_session:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                orders_list = []
        else:
            orders_list = orders

        paid_orders_by_date = {}
        for o in orders_list:
            st = str(getattr(o, "status", "") or "").strip().upper()
            if st not in paid_statuses:
                continue
            oid_up = str(getattr(o, "order_id", "") or "").strip().upper()
            ex_o = _parse_order_extra_safe(o)
            if oid_up.startswith("GC") or bool(ex_o.get("is_giftcode")):
                continue
            dt = getattr(o, "paid_at", None) or getattr(o, "created_at", None)
            if not dt:
                continue
            dt_vn = dt.replace(tzinfo=VN_TZ) if dt.tzinfo is None else dt.astimezone(VN_TZ)
            d_key = dt_vn.strftime("%Y-%m-%d")
            paid_orders_by_date[d_key] = paid_orders_by_date.get(d_key, 0) + 1

        # 4. Monthly dedup rows for selected_ym, prev_ym, and rolling 30d
        start_30d_date = today_date - timedelta(days=29)
        start_30d_str = start_30d_date.strftime("%Y-%m-%d")

        month_true_unique = 0
        returning_visitors_count = 0
        prev_month_unique = 0
        rolling_30d_vids = set()

        try:
            if own_session:
                dedup_rows = db.query(MonthlyVisitorDedup).all()
            else:
                with db.begin_nested():
                    dedup_rows = db.query(MonthlyVisitorDedup).all()
            for r in dedup_rows:
                r_ym = str(r.year_month or "").strip()
                if _VALID_YM_RE.match(r_ym):
                    available_ym_set.add(r_ym)
                if r_ym == selected_ym:
                    month_true_unique += 1
                    if int(r.visit_days_count or 1) >= 2:
                        returning_visitors_count += 1
                elif r_ym == prev_ym:
                    prev_month_unique += 1

                if str(r.last_visit_date or "") >= start_30d_str:
                    rolling_30d_vids.add(str(r.visitor_id or ""))
        except Exception:
            if own_session:
                try:
                    db.rollback()
                except Exception:
                    pass

        # 5. Build 30-day rolling series + aggregations
        last_30_days = []
        rolling_30d_views = 0
        rolling_30d_daily_unique_sum = 0
        rolling_30d_paid_orders = 0
        sources_30d_raw = {s: 0 for s in TRAFFIC_SOURCES_ORDER}
        tabs_30d_raw = {}
        mobile_30d = 0
        desktop_30d = 0

        peak_30d_idx = -1
        peak_30d_val = 0

        for idx in range(30):
            cur_d = start_30d_date + timedelta(days=idx)
            d_str = cur_d.strftime("%Y-%m-%d")
            d_row = daily_by_date.get(d_str)
            u_cnt = int(d_row.unique_visitors or 0) if d_row else 0
            v_cnt = int(d_row.total_pageviews or 0) if d_row else 0
            p_cnt = int(paid_orders_by_date.get(d_str, 0))

            rolling_30d_daily_unique_sum += u_cnt
            rolling_30d_views += v_cnt
            rolling_30d_paid_orders += p_cnt

            if d_row:
                mobile_30d += int(d_row.mobile_views or 0)
                desktop_30d += int(d_row.desktop_views or 0)
                for sk, sv in _safe_json_dict(d_row.sources_json).items():
                    if sk in sources_30d_raw:
                        sources_30d_raw[sk] += int(sv or 0)
                for tk, tv in _safe_json_dict(d_row.tabs_json).items():
                    tabs_30d_raw[tk] = int(tabs_30d_raw.get(tk) or 0) + int(tv or 0)

            if u_cnt > peak_30d_val:
                peak_30d_val = u_cnt
                peak_30d_idx = idx

            last_30_days.append({
                "date": d_str,
                "label": cur_d.strftime("%d/%m"),
                "unique": u_cnt,
                "views": v_cnt,
                "paid_orders": p_cnt,
                "is_today": d_str == today_str,
                "is_peak": False,
            })

        if peak_30d_idx >= 0 and peak_30d_val > 0:
            last_30_days[peak_30d_idx]["is_peak"] = True
            peak_day_30d = dict(last_30_days[peak_30d_idx])
        else:
            peak_day_30d = {"date": today_str, "label": today_date.strftime("%d/%m"), "unique": 0, "views": 0, "paid_orders": 0}

        rolling_30d_unique = len(rolling_30d_vids)
        if rolling_30d_unique == 0 and rolling_30d_daily_unique_sum > 0:
            rolling_30d_unique = rolling_30d_daily_unique_sum

        # 6. Build selected calendar month series + aggregations
        selected_month_days = []
        month_views = 0
        month_daily_unique_sum = 0
        month_paid_orders = 0
        sources_month_raw = {s: 0 for s in TRAFFIC_SOURCES_ORDER}
        tabs_month_raw = {}
        mobile_month = 0
        desktop_month = 0
        peak_m_idx = -1
        peak_m_val = 0

        for day_num in range(1, sel_days_in_month + 1):
            cur_d = date(sel_year, sel_month, day_num)
            d_str = cur_d.strftime("%Y-%m-%d")
            d_row = daily_by_date.get(d_str)
            u_cnt = int(d_row.unique_visitors or 0) if d_row else 0
            v_cnt = int(d_row.total_pageviews or 0) if d_row else 0
            p_cnt = int(paid_orders_by_date.get(d_str, 0))

            month_daily_unique_sum += u_cnt
            month_views += v_cnt
            month_paid_orders += p_cnt

            if d_row:
                mobile_month += int(d_row.mobile_views or 0)
                desktop_month += int(d_row.desktop_views or 0)
                for sk, sv in _safe_json_dict(d_row.sources_json).items():
                    if sk in sources_month_raw:
                        sources_month_raw[sk] += int(sv or 0)
                for tk, tv in _safe_json_dict(d_row.tabs_json).items():
                    tabs_month_raw[tk] = int(tabs_month_raw.get(tk) or 0) + int(tv or 0)

            if u_cnt > peak_m_val:
                peak_m_val = u_cnt
                peak_m_idx = day_num - 1

            selected_month_days.append({
                "date": d_str,
                "label": cur_d.strftime("%d/%m"),
                "unique": u_cnt,
                "views": v_cnt,
                "paid_orders": p_cnt,
                "is_today": d_str == today_str,
                "is_peak": False,
                "is_future": cur_d > today_date,
            })

        if peak_m_idx >= 0 and peak_m_val > 0:
            selected_month_days[peak_m_idx]["is_peak"] = True
            peak_day_month = dict(selected_month_days[peak_m_idx])
        else:
            peak_day_month = {"date": today_str, "label": today_date.strftime("%d/%m"), "unique": 0, "views": 0, "paid_orders": 0}

        # Fallback for historical months (> 65d) where dedup rows were pruned
        if month_true_unique == 0 and month_daily_unique_sum > 0:
            month_true_unique = month_daily_unique_sum
        if prev_month_unique == 0:
            prev_daily_sum = sum(
                int(r.unique_visitors or 0)
                for ds, r in daily_by_date.items()
                if ds.startswith(prev_ym)
            )
            if prev_daily_sum > 0:
                prev_month_unique = prev_daily_sum

        elapsed_days_in_month = (
            max(1, today_date.day)
            if selected_ym == current_ym
            else sel_days_in_month
        )
        avg_daily_visitors = round(month_daily_unique_sum / float(elapsed_days_in_month), 1)
        avg_daily_30d = round(rolling_30d_daily_unique_sum / 30.0, 1)

        returning_visitors_pct = (
            round((returning_visitors_count * 100.0) / month_true_unique, 1)
            if month_true_unique > 0
            else 0.0
        )

        if prev_month_unique > 0:
            prev_month_growth_pct = round(((month_true_unique - prev_month_unique) * 100.0) / prev_month_unique, 1)
        elif month_true_unique > 0:
            prev_month_growth_pct = 100.0
        else:
            prev_month_growth_pct = 0.0

        month_conversion_rate = (
            round((month_paid_orders * 100.0) / max(1, month_true_unique), 1)
            if (month_true_unique > 0 or month_paid_orders > 0)
            else 0.0
        )
        rolling_30d_conversion_rate = (
            round((rolling_30d_paid_orders * 100.0) / max(1, rolling_30d_unique), 1)
            if (rolling_30d_unique > 0 or rolling_30d_paid_orders > 0)
            else 0.0
        )

        # 7. Today stats
        today_row = daily_by_date.get(today_str)
        today_unique = int(today_row.unique_visitors or 0) if today_row else 0
        today_views = int(today_row.total_pageviews or 0) if today_row else 0
        today_paid = int(paid_orders_by_date.get(today_str, 0))
        today_sources_raw = {s: 0 for s in TRAFFIC_SOURCES_ORDER}
        if today_row:
            for sk, sv in _safe_json_dict(today_row.sources_json).items():
                if sk in today_sources_raw:
                    today_sources_raw[sk] += int(sv or 0)

        dev_30d_total = mobile_30d + desktop_30d
        device_split_30d = {
            "mobile": mobile_30d,
            "desktop": desktop_30d,
            "mobile_pct": round((mobile_30d * 100.0) / dev_30d_total, 1) if dev_30d_total > 0 else 0.0,
            "desktop_pct": round((desktop_30d * 100.0) / dev_30d_total, 1) if dev_30d_total > 0 else 0.0,
        }
        dev_m_total = mobile_month + desktop_month
        device_split_month = {
            "mobile": mobile_month,
            "desktop": desktop_month,
            "mobile_pct": round((mobile_month * 100.0) / dev_m_total, 1) if dev_m_total > 0 else 0.0,
            "desktop_pct": round((desktop_month * 100.0) / dev_m_total, 1) if dev_m_total > 0 else 0.0,
        }

        available_months = sorted(
            [m for m in available_ym_set if _VALID_YM_RE.match(m)],
            reverse=True,
        )

        return {
            "online_now": online_now,
            "today": {
                "date": today_str,
                "label": today_date.strftime("%d/%m"),
                "unique": today_unique,
                "views": today_views,
                "paid_orders": today_paid,
            },
            "monthly": {
                "selected_month": selected_ym,
                "month_label": month_label,
                "available_months": available_months,
                "month_true_unique": month_true_unique,
                "rolling_30d_unique": rolling_30d_unique,
                "rolling_30d_views": rolling_30d_views,
                "rolling_30d_paid_orders": rolling_30d_paid_orders,
                "month_views": month_views,
                "month_paid_orders": month_paid_orders,
                "avg_daily_visitors": avg_daily_visitors,
                "avg_daily_30d": avg_daily_30d,
                "peak_day": peak_day_month,
                "peak_day_30d": peak_day_30d,
                "returning_visitors_count": returning_visitors_count,
                "returning_visitors_pct": returning_visitors_pct,
                "prev_month": prev_ym,
                "prev_month_unique": prev_month_unique,
                "prev_month_growth_pct": prev_month_growth_pct,
                "month_conversion_rate": month_conversion_rate,
                "rolling_30d_conversion_rate": rolling_30d_conversion_rate,
                "last_30_days": last_30_days,
                "selected_month_days": selected_month_days,
                "sources_30d": _format_sources_breakdown(sources_30d_raw),
                "sources_month": _format_sources_breakdown(sources_month_raw),
                "sources_today": _format_sources_breakdown(today_sources_raw),
                "top_tabs_30d": _format_top_tabs(tabs_30d_raw),
                "top_tabs_month": _format_top_tabs(tabs_month_raw),
                "device_split_30d": device_split_30d,
                "device_split_month": device_split_month,
            },
        }
    finally:
        if own_session and db is not None:
            db.close()


def cleanup_old_traffic_records(conn=None, dedup_days: int = 65, presence_days: int = 3) -> dict:
    """
    Tự động dọn bản ghi monthly_visitor_dedup cũ quá 65 ngày & visitor_presences cũ quá 3 ngày
    để DB luôn gọn nhẹ dưới 2 MB trên Vercel Serverless.
    """
    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        now_vn = now_gmt7()
        dedup_cutoff_str = (now_vn.date() - timedelta(days=max(31, int(dedup_days)))).strftime("%Y-%m-%d")
        presence_cutoff_dt = now_vn - timedelta(days=max(1, int(presence_days)))

        deleted_dedup = (
            db.query(MonthlyVisitorDedup)
            .filter(MonthlyVisitorDedup.last_visit_date < dedup_cutoff_str)
            .delete(synchronize_session=False)
        )
        deleted_presence = (
            db.query(VisitorPresence)
            .filter(VisitorPresence.last_seen_at < presence_cutoff_dt)
            .delete(synchronize_session=False)
        )
        db.commit()
        return {
            "ok": True,
            "deleted_dedup": int(deleted_dedup or 0),
            "deleted_presence": int(deleted_presence or 0),
            "dedup_cutoff_date": dedup_cutoff_str,
        }
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        _db_logger.debug("[cleanup_old_traffic_records warning] %s", exc)
        return {"ok": False, "error": str(exc), "deleted_dedup": 0, "deleted_presence": 0}
    finally:
        if own_session and db is not None:
            db.close()


# ==============================================================================
# GIFTCODE CAMPAIGN HELPERS (IP NORMALIZATION, VALIDATION & ATOMIC ADJUSTMENT)
# ==============================================================================

GIFTCODE_VALID_SERVICES = ("hotlike", "chungsuc", "locket", "mxh", "premium")
_GIFTCODE_CODE_RE = re.compile(r"^[A-Z0-9_-]{3,40}$")


def normalize_giftcode_ip(raw_ip: str) -> str:
    """
    Chuẩn hóa IP thật từ X-Forwarded-For / X-Real-IP / remote_addr:
    - Lấy địa chỉ IP đầu tiên nếu là chuỗi phân cách dấu phẩy.
    - IPv4 -> dạng chuẩn (gỡ IPv4-mapped IPv6 ::ffff:x.x.x.x).
    - IPv6 -> chuẩn hóa về tiền tố mạng /64 để chống vượt rào đổi privacy address trên 4G/5G.
    """
    raw = str(raw_ip or "").strip()
    if "," in raw:
        raw = raw.split(",")[0].strip()
    if raw.startswith("[") and "]" in raw:
        raw = raw[1:raw.index("]")].strip()
    elif raw.count(":") == 1 and "." in raw:
        # IPv4:port
        raw = raw.split(":", 1)[0].strip()
    if not raw:
        return "0.0.0.0"
    try:
        addr = ipaddress.ip_address(raw)
        if isinstance(addr, ipaddress.IPv6Address):
            if addr.ipv4_mapped is not None:
                return str(addr.ipv4_mapped)
            net64 = ipaddress.IPv6Network(f"{addr}/64", strict=False)
            return str(net64)
        return str(addr)
    except ValueError:
        cleaned = re.sub(r"[^0-9A-Fa-f.:/_-]", "", raw)[:64]
        return cleaned or "0.0.0.0"


def normalize_giftcode_code(raw_code: str) -> str:
    cleaned = re.sub(r"\s+", "", str(raw_code or "").strip().lstrip("#")).upper()
    return cleaned if _GIFTCODE_CODE_RE.match(cleaned) else ""


def normalize_giftcode_rewards(raw_rewards) -> list:
    """Chuẩn hóa danh sách nhiều dịch vụ được tặng trong 1 GiftCode."""
    if not isinstance(raw_rewards, list):
        return []
    out = []
    for idx, item in enumerate(raw_rewards):
        if not isinstance(item, dict):
            continue
        stype = str(item.get("service_type") or "").strip().lower()
        if stype not in GIFTCODE_VALID_SERVICES:
            continue
        pkg_id = str(item.get("package_id") or "").strip()[:80]
        pkg_name = str(item.get("package_name") or "").strip()[:160]
        custom_label = str(item.get("custom_label") or "").strip()[:160]
        try:
            qty = max(1, int(item.get("quantity") or 1))
        except (TypeError, ValueError):
            qty = 1
        item_id = str(item.get("item_id") or f"rw_{idx + 1}_{secrets.token_hex(3)}").strip()[:40]
        out.append({
            "item_id": item_id,
            "service_type": stype,
            "package_id": pkg_id,
            "package_name": pkg_name or custom_label or stype.upper(),
            "quantity": qty,
            "custom_label": custom_label or pkg_name or f"Quà {stype.upper()}",
        })
    return out


def normalize_giftcode_allowed_targets(raw_targets) -> list:
    """Chuẩn hóa danh sách người nhận chỉ định (SĐT Zalo / UID / @username), bỏ trùng lặp."""
    tokens = []
    if isinstance(raw_targets, str):
        tokens = [t.strip() for t in re.split(r"[\r\n,;]+", raw_targets) if t.strip()]
    elif isinstance(raw_targets, (list, tuple, set)):
        for t in raw_targets:
            s = str(t or "").strip()
            if s:
                tokens.append(s)

    seen = set()
    cleaned = []
    for tok in tokens:
        norm = tok.strip()
        if not norm:
            continue
        # Chuẩn hóa SĐT Việt Nam CHỈ KHI khớp đúng đầu số di động VN 11 chữ số ^84[35789]\d{8}$
        # (giữ nguyên các UID Liên Quân bắt đầu bằng 84...)
        digits = re.sub(r"\D+", "", norm)
        if re.fullmatch(r"[\d\s.+()-]+", norm) and 9 <= len(digits) <= 12:
            if re.fullmatch(r"84[35789]\d{8}", digits):
                norm = "0" + digits[2:]
            else:
                norm = digits
        else:
            norm = norm.lstrip("@").lower()
        key = norm.lower()
        if key and key not in seen:
            seen.add(key)
            cleaned.append(norm[:128])
    return cleaned


def normalize_giftcode_target_key(service_type: str, raw_target: str) -> str:
    """Chuẩn hóa mục tiêu theo dịch vụ để khóa 1 mục tiêu / 1 GiftCode (chống đổi 4G nhận lặp)."""
    st = str(service_type or "").strip().lower()
    val = str(raw_target or "").strip()
    if not val:
        return ""
    if st == "locket":
        val = val.lstrip("@").strip().lower()
        val = re.sub(r"^https?://(www\.)?locket\.camera/", "", val).split("?")[0].strip("/")
    elif st in ("hotlike", "chungsuc"):
        val = re.sub(r"\s+", "", val).upper()
    elif st == "mxh":
        val = val.strip().lower().rstrip("/")
        val = re.sub(r"^https?://(www\.|m\.)?", "", val)
    else:
        val = val.strip().lower()
    return f"{st}:{val}" if val else ""


def check_giftcode_allowed_target(allowed_list: list, zalo_phone: str = "", raw_targets: list = None) -> bool:
    """Trả True nếu không giới hạn hoặc ít nhất 1 trong SĐT Zalo / mục tiêu nằm trong allowed_targets."""
    if not allowed_list:
        return True
    allowed_set = {str(x or "").strip().lstrip("@").lower() for x in allowed_list if str(x or "").strip()}
    if not allowed_set:
        return True

    candidates = []
    if zalo_phone:
        z_digits = re.sub(r"\D+", "", str(zalo_phone))
        if re.fullmatch(r"84[35789]\d{8}", z_digits):
            z_digits = "0" + z_digits[2:]
        if z_digits:
            candidates.append(z_digits.lower())
        candidates.append(str(zalo_phone).strip().lower())

    for rt in (raw_targets or []):
        s = str(rt or "").strip()
        if not s:
            continue
        candidates.append(s.lstrip("@").lower())
        digits = re.sub(r"\D+", "", s)
        if digits:
            candidates.append(digits)

    return any(c in allowed_set for c in candidates if c)


def check_giftcode_blacklist(ip: str = "", zalo_phone: str = "", raw_targets: list = None) -> tuple[bool, str]:
    """Kiểm tra IP, SĐT Zalo hoặc mục tiêu (UID/Link/Username) trong bảng Blacklist."""
    norm_ip = normalize_giftcode_ip(ip) if ip else ""
    blocked, reason = is_blacklisted(ip=norm_ip or None, phone=zalo_phone or None)
    if blocked:
        return True, reason

    clean_targets = [str(t or "").strip() for t in (raw_targets or []) if str(t or "").strip()]
    if not clean_targets:
        return False, ""

    db = SessionLocal()
    try:
        rows = db.query(Blacklist).all()
        low_targets = {t.lstrip("@").lower() for t in clean_targets}
        for entry in rows:
            ev = str(entry.value or "").strip().lstrip("@").lower()
            if ev and ev in low_targets:
                return True, entry.reason or "Tài khoản / mục tiêu nằm trong danh sách hạn chế."
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()
    return False, ""


def adjust_giftcode_max_uses(
    conn=None,
    *,
    giftcode_id: int = None,
    code: str = None,
    delta: int = None,
    set_max_uses: int = None,
    close_remaining: bool = False,
) -> tuple[bool, str, dict | None]:
    """
    Cộng / trừ số lượng khách được dùng của GiftCode một cách nguyên tử.
    - Hỗ trợ delta (+10, -5), set_max_uses, hoặc close_remaining=True (đưa remaining về 0 ngay).
    - Luôn đảm bảo max_uses >= used_count (không bao giờ âm lượt còn lại).
    """
    own_session = conn is None
    db = SessionLocal() if own_session else conn
    try:
        gc = None
        if giftcode_id is not None:
            gc = db.get(GiftCodeCampaign, int(giftcode_id))
        elif code:
            norm_c = normalize_giftcode_code(code)
            if norm_c:
                gc = db.query(GiftCodeCampaign).filter(GiftCodeCampaign.code == norm_c).first()
        if not gc:
            return False, "Không tìm thấy mã GiftCode.", None

        old_max = max(0, int(gc.max_uses or 0))
        used = max(0, int(gc.used_count or 0))

        if close_remaining:
            new_max = used
        elif set_max_uses is not None:
            new_max = max(used, int(set_max_uses))
        elif delta is not None:
            new_max = max(used, old_max + int(delta))
        else:
            return False, "Thiếu tham số điều chỉnh số lượt dùng.", None

        gc.max_uses = new_max
        gc.updated_at = now_gmt7()
        db.commit()
        db.refresh(gc)
        data = gc.to_admin_dict()
        diff = new_max - old_max
        sign = "+" if diff >= 0 else ""
        msg = (
            f"Đã cập nhật lượt dùng mã {gc.code}: {old_max} → {new_max} "
            f"({sign}{diff} lượt, còn lại {data['remaining_uses']} suất)."
        )
        return True, msg, data
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        return False, f"Lỗi cập nhật lượt dùng: {exc}", None
    finally:
        if own_session and db is not None:
            db.close()


def ensure_crm_customer_profile(db, zalo_phone: str) -> None:
    """
    Ensure a CustomerNoteVip CRM profile row exists for a verified 10-digit VN Zalo phone
    (savepoint-isolated so race conditions never roll back an outer order/redemption commit).
    """
    clean_phone = normalize_phone(zalo_phone)
    digits = re.sub(r"\D+", "", str(clean_phone or ""))
    if digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    if not re.fullmatch(r"0[35789]\d{8}", digits):
        return
    if not hasattr(CustomerNoteVip, "zalo_phone"):
        return
    owns_db = db is None
    sess = SessionLocal() if owns_db else db
    try:
        exists = sess.query(CustomerNoteVip.zalo_phone).filter(CustomerNoteVip.zalo_phone == digits).first()
        if exists is None:
            if owns_db:
                sess.add(CustomerNoteVip(zalo_phone=digits, updated_at=now_gmt7()))
                sess.commit()
            else:
                with sess.begin_nested():
                    sess.add(CustomerNoteVip(zalo_phone=digits, updated_at=now_gmt7()))
                    sess.flush()
    except Exception:
        if owns_db:
            try:
                sess.rollback()
            except Exception:
                pass
    finally:
        if owns_db:
            sess.close()


# ==============================================================================
# AFFILIATE REFERRAL HELPERS (DETERMINISTIC HMAC CODES, CONFIG & CASH CALC)
# ==============================================================================
DEFAULT_AFFILIATE_CONFIG = {
    "enabled": True,
    "default_commission_pct": 5.0,
    "min_order_cash_amount": 10000,
}

_AFFILIATE_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_AFFILIATE_REF_CODE_RE = re.compile(r"^[A-Z0-9]{4,16}$")


def _affiliate_hmac_secret() -> bytes:
    seed = (
        os.environ.get("HMAC_SECRET_KEY")
        or os.environ.get("SECRET_KEY")
        or os.environ.get("FLASK_SECRET_KEY")
        or os.environ.get("DATABASE_URL")
        or os.environ.get("ADMIN_PASSWORD")
        or "dth_portal_affiliate_default_salt_v1"
    )
    return hashlib.sha256(f"dth_affiliate_hmac_v1:{seed}".encode("utf-8")).digest()


def _hmac_code_chars(domain: str, payload: str, length: int) -> str:
    digest = hmac.new(
        _affiliate_hmac_secret(),
        f"{domain}:{payload}".encode("utf-8"),
        hashlib.sha256,
    ).digest()
    chars = []
    alpha_len = len(_AFFILIATE_CODE_ALPHABET)
    for i in range(length):
        chars.append(_AFFILIATE_CODE_ALPHABET[digest[i] % alpha_len])
    return "".join(chars)


def _normalize_affiliate_phone(zalo_phone: str) -> str:
    raw = str(zalo_phone or "").strip()
    digits = re.sub(r"\D+", "", raw)
    if digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    return digits


def normalize_affiliate_ref_code(raw_val) -> str:
    """Sanitize a referral code to uppercase ^[A-Z0-9]{4,16}$ or return ''."""
    if not isinstance(raw_val, str):
        return ""
    cleaned = raw_val.strip().upper()
    if not cleaned or not _AFFILIATE_REF_CODE_RE.fullmatch(cleaned):
        return ""
    return cleaned


def generate_affiliate_ref_code(zalo_phone: str, salt: int = 0) -> str:
    """
    Deterministically derive an 8-character referral code (e.g. 'DTH8F2K9') via HMAC-SHA256
    of the normalized Zalo phone — NEVER exposes raw phone digits.
    """
    norm = _normalize_affiliate_phone(zalo_phone)
    suffix_payload = norm if salt == 0 else f"{norm}#{salt}"
    return "DTH" + _hmac_code_chars("aff_ref_v1", suffix_payload, 5)


def generate_affiliate_voucher_code(zalo_phone: str, salt: int = 0) -> str:
    """Deterministically derive the referrer's dedicated voucher code (e.g. 'AFF9K2M4X')."""
    norm = _normalize_affiliate_phone(zalo_phone)
    suffix_payload = norm if salt == 0 else f"{norm}#{salt}"
    return "AFF" + _hmac_code_chars("aff_voucher_v1", suffix_payload, 6)


def get_affiliate_config(cfg: dict = None) -> dict:
    """Read affiliate config from cfg or ConfigManager with safe clamping (rate 1..30%, min cash >= 0)."""
    loaded = cfg
    if not isinstance(loaded, dict):
        try:
            from config_manager import config_manager
            loaded = config_manager.load_config() or {}
        except Exception:
            loaded = {}
    raw_aff = loaded.get("affiliate") if isinstance(loaded.get("affiliate"), dict) else {}

    enabled = raw_aff.get("enabled", DEFAULT_AFFILIATE_CONFIG["enabled"])
    if isinstance(enabled, str):
        enabled = enabled.strip().lower() not in ("0", "false", "no", "off", "")
    else:
        enabled = bool(enabled)

    try:
        pct = float(raw_aff.get("default_commission_pct", DEFAULT_AFFILIATE_CONFIG["default_commission_pct"]))
        if not math.isfinite(pct):
            pct = DEFAULT_AFFILIATE_CONFIG["default_commission_pct"]
    except (TypeError, ValueError):
        pct = DEFAULT_AFFILIATE_CONFIG["default_commission_pct"]
    pct = round(max(1.0, min(30.0, pct)), 2)

    try:
        min_cash = int(raw_aff.get("min_order_cash_amount", DEFAULT_AFFILIATE_CONFIG["min_order_cash_amount"]))
    except (TypeError, ValueError):
        min_cash = DEFAULT_AFFILIATE_CONFIG["min_order_cash_amount"]
    min_cash = max(0, min(500_000_000, min_cash))

    return {
        "enabled": enabled,
        "default_commission_pct": pct,
        "min_order_cash_amount": min_cash,
    }


def get_or_create_affiliate_account(db, zalo_phone: str):
    """Load or atomically create an AffiliateAccount for a normalized 10-digit VN Zalo phone."""
    init_db()
    norm_phone = _normalize_affiliate_phone(zalo_phone)
    if not re.fullmatch(r"0[35789]\d{8}", norm_phone):
        raise ValueError("Số điện thoại Zalo không hợp lệ.")

    owns_db = db is None
    sess = SessionLocal() if owns_db else db
    try:
        existing = sess.query(AffiliateAccount).filter(AffiliateAccount.zalo_phone == norm_phone).first()
        if existing is not None:
            return existing

        for salt in range(0, 8):
            cand_ref = generate_affiliate_ref_code(norm_phone, salt=salt)
            cand_vouch = generate_affiliate_voucher_code(norm_phone, salt=salt)
            ref_taken = sess.query(AffiliateAccount.id).filter(AffiliateAccount.ref_code == cand_ref).first()
            if ref_taken is not None:
                continue
            acc = AffiliateAccount(
                zalo_phone=norm_phone,
                ref_code=cand_ref,
                reward_voucher_code=cand_vouch,
                clicks_count=0,
                referred_orders_count=0,
                total_commission_earned=0,
                created_at=now_gmt7(),
            )
            try:
                with sess.begin_nested():
                    sess.add(acc)
                    sess.flush()
                if owns_db:
                    sess.commit()
                    sess.refresh(acc)
                return acc
            except IntegrityError:
                again = sess.query(AffiliateAccount).filter(AffiliateAccount.zalo_phone == norm_phone).first()
                if again is not None:
                    return again
                continue

        # Fallback random unique code if all deterministic salts collided
        acc = AffiliateAccount(
            zalo_phone=norm_phone,
            ref_code="DTH" + secrets.token_hex(3).upper()[:5],
            reward_voucher_code="AFF" + secrets.token_hex(3).upper()[:6],
            clicks_count=0,
            referred_orders_count=0,
            total_commission_earned=0,
            created_at=now_gmt7(),
        )
        sess.add(acc)
        if owns_db:
            sess.commit()
            sess.refresh(acc)
        else:
            sess.flush()
        return acc
    except Exception:
        if owns_db:
            try:
                sess.rollback()
            except Exception:
                pass
        raise
    finally:
        if owns_db:
            sess.close()


def get_order_ref_code(order) -> str:
    """Extract sanitized uppercase ref_code from Order.extra_data['ref_code'] or dict."""
    if not order:
        return ""
    raw = ""
    if isinstance(order, dict):
        raw = order.get("ref_code") or ""
        if not raw and isinstance(order.get("extra_data"), str):
            try:
                ex = json.loads(order["extra_data"] or "{}")
                if isinstance(ex, dict):
                    raw = ex.get("ref_code") or ""
            except Exception:
                pass
    else:
        if hasattr(order, "get_extra"):
            raw = order.get_extra("ref_code") or ""
        if not raw:
            ex = _parse_order_extra_safe(order)
            raw = ex.get("ref_code") or ""
    return normalize_affiliate_ref_code(str(raw or ""))


def get_order_cash_paid_amount(order) -> int:
    """
    Compute real cash paid on an order for affiliate commission eligibility.
    Strictly returns 0 for #GC... GiftCode orders, paid_by_voucher orders, or 0đ orders,
    and excludes any voucher-paid discount portion.
    """
    if not order:
        return 0
    oid = str((order.get("order_id") if isinstance(order, dict) else getattr(order, "order_id", "")) or "").strip().upper()
    ex = order if isinstance(order, dict) else _parse_order_extra_safe(order)
    if bool(ex.get("is_giftcode")) or oid.startswith("GC"):
        return 0
    if bool(ex.get("paid_by_voucher")):
        return 0

    raw_amt = order.get("amount") if isinstance(order, dict) else getattr(order, "amount", 0)
    try:
        ord_amount = int(raw_amt or 0)
    except (TypeError, ValueError):
        ord_amount = 0
    if ord_amount <= 0:
        return 0

    raw_cash = ex.get("cash_paid_amount")
    if raw_cash is not None:
        try:
            cash_val = int(raw_cash)
            return max(0, min(cash_val, ord_amount))
        except (TypeError, ValueError):
            pass

    fin = extract_order_financials(order) if not isinstance(order, dict) else {"cash_paid_amount": ord_amount}
    return max(0, int(fin.get("cash_paid_amount") or 0))
