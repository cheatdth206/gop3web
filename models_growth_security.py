"""SQLAlchemy models for Marketing & Content (Group D: #133-#144) and Security & Anti-Fraud (Group E: #145-#154).

All models attach to `models.Base` so both SQLite and PostgreSQL (pg8000) work seamlessly.
Tables are lazily ensured via `ensure_growth_security_tables()` with process-level caching
so Vercel Hobby cold starts on `/` remain unaffected.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    Float,
    ForeignKey,
    Index,
    LargeBinary,
    Integer,
    String,
    Text,
    UniqueConstraint,
    DateTime,
)

import models

Base = models.Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# #133 — AI SEO Blog Posts
# ---------------------------------------------------------------------------
class BlogPost(Base):
    __tablename__ = "blog_posts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    service_slug = Column(String(120), nullable=False, index=True)
    title = Column(String(160), nullable=False)
    slug = Column(String(160), nullable=False, unique=True, index=True)
    meta_description = Column(String(240), nullable=False, default="")
    outline_json = Column(Text, nullable=False, default="[]")
    content_md = Column(Text, nullable=False, default="")
    status = Column(String(24), nullable=False, default="draft", index=True)  # draft | published
    ai_provider = Column(String(40), nullable=False, default="gemini")
    created_at = Column(DateTime, nullable=False, default=_utc_now)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)


# ---------------------------------------------------------------------------
# #134 — Campaign Landing Pages + A/B Analytics Events
# ---------------------------------------------------------------------------
class LandingPage(Base):
    __tablename__ = "landing_pages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    slug = Column(String(120), nullable=False, unique=True, index=True)
    service_slug = Column(String(120), nullable=False, index=True)
    headline = Column(String(220), nullable=False)
    subheadline = Column(String(360), nullable=False, default="")
    bullets_json = Column(Text, nullable=False, default="[]")
    faq_json = Column(Text, nullable=False, default="[]")
    cta_text = Column(String(120), nullable=False, default="Đặt ngay")
    theme = Column(String(32), nullable=False, default="brand")
    status = Column(String(24), nullable=False, default="active", index=True)  # active | draft | archived
    utm_default = Column(String(240), nullable=False, default="")
    variants_json = Column(Text, nullable=False, default="[]")  # up to 2 headlines for 50/50 A/B
    created_at = Column(DateTime, nullable=False, default=_utc_now)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)


class LandingEvent(Base):
    __tablename__ = "landing_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    landing_slug = Column(String(120), nullable=False, index=True)
    event_type = Column(String(24), nullable=False, index=True)  # view | cta_click | order
    variant_key = Column(String(16), nullable=False, default="A")  # A | B
    order_id = Column(String(64), nullable=True)
    utm_source = Column(String(120), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)


# ---------------------------------------------------------------------------
# #135 — 2-Tier Affiliate Tree, Commission Rules & Commission Ledger
# ---------------------------------------------------------------------------
class ReferralTree(Base):
    __tablename__ = "referrals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(80), nullable=False, unique=True, index=True)
    ref_code = Column(String(32), nullable=False, unique=True, index=True)
    parent_user_id = Column(String(80), nullable=True, index=True)
    level = Column(Integer, nullable=False, default=1)
    phone_normalized = Column(String(32), nullable=False, default="", index=True)
    device_ip_hash = Column(String(64), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now)


class CommissionRule(Base):
    __tablename__ = "commission_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    level1_pct = Column(Float, nullable=False, default=10.0)
    level2_pct = Column(Float, nullable=False, default=3.0)
    max_per_order = Column(Integer, nullable=False, default=500000)  # VND cap per order
    effective_from = Column(DateTime, nullable=False, default=_utc_now, index=True)
    note = Column(String(240), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now)


class CommissionRecord(Base):
    __tablename__ = "commissions"
    __table_args__ = (
        UniqueConstraint("order_id", "user_id", "level", name="uq_commissions_order_user_level"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(80), nullable=False, index=True)
    level = Column(Integer, nullable=False, default=1)  # 1 or 2
    rate = Column(Float, nullable=False, default=0.0)
    order_amount = Column(Integer, nullable=False, default=0)
    amount = Column(Integer, nullable=False, default=0)
    status = Column(String(24), nullable=False, default="pending", index=True)  # pending|approved|paid|cancelled|suspect
    fraud_flag = Column(Boolean, nullable=False, default=False)
    fraud_reason = Column(String(160), nullable=False, default="")
    ctv_code = Column(String(32), nullable=False, default="", index=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)
    paid_at = Column(DateTime, nullable=True)


# ---------------------------------------------------------------------------
# #136 — CTV Codes & Anti-Self-Click Daily Tracking
# ---------------------------------------------------------------------------
class CtvCode(Base):
    __tablename__ = "ctv_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(16), nullable=False, unique=True, index=True)
    owner_name = Column(String(120), nullable=False)
    owner_user_id = Column(String(80), nullable=True, index=True)
    owner_ip_hash = Column(String(64), nullable=False, default="")
    note = Column(String(240), nullable=False, default="")
    active = Column(Boolean, nullable=False, default=True, index=True)
    clicks_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=_utc_now)


class CtvClickLog(Base):
    __tablename__ = "ctv_click_logs"
    __table_args__ = (
        UniqueConstraint("code", "ip_hash", "click_date", name="uq_ctv_click_ip_day"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(16), nullable=False, index=True)
    ip_hash = Column(String(64), nullable=False)
    click_date = Column(String(10), nullable=False, index=True)  # YYYY-MM-DD (VN)
    created_at = Column(DateTime, nullable=False, default=_utc_now)


class CtvOrderAttribution(Base):
    __tablename__ = "ctv_order_attributions"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_ctv_order_attribution"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(64), nullable=False, index=True)
    code = Column(String(16), nullable=False, index=True)
    order_amount = Column(Integer, nullable=False, default=0)
    commission_amount = Column(Integer, nullable=False, default=0)
    order_date = Column(String(10), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now)


# ---------------------------------------------------------------------------
# #138 — Short Links + Daily Scan Stats
# ---------------------------------------------------------------------------
class ShortLink(Base):
    __tablename__ = "short_links"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(16), nullable=False, unique=True, index=True)
    service_slug = Column(String(120), nullable=False, default="", index=True)
    target_path = Column(String(360), nullable=False)
    utm_json = Column(Text, nullable=False, default="{}")
    clicks = Column(Integer, nullable=False, default=0)
    active = Column(Boolean, nullable=False, default=True, index=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now)


class ShortLinkDailyStat(Base):
    __tablename__ = "short_link_daily_stats"
    __table_args__ = (
        UniqueConstraint("short_link_id", "stat_date", name="uq_short_link_daily"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    short_link_id = Column(Integer, nullable=False, index=True)
    stat_date = Column(String(10), nullable=False, index=True)  # YYYY-MM-DD
    count = Column(Integer, nullable=False, default=0)


# ---------------------------------------------------------------------------
# #139 — Marketing Leads Popup
# ---------------------------------------------------------------------------
class MarketingLead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, autoincrement=True)
    contact_type = Column(String(16), nullable=False, index=True)  # zalo | telegram | email
    contact = Column(String(255), nullable=False)
    contact_hash = Column(String(64), nullable=False, default="", index=True)
    name = Column(String(120), nullable=False, default="")
    source_page = Column(String(240), nullable=False, default="/")
    utm = Column(String(240), nullable=False, default="")
    status = Column(String(24), nullable=False, default="new", index=True)  # new | contacted | closed
    note = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)


# ---------------------------------------------------------------------------
# #140 — Onboarding Welcome Drip Queue
# ---------------------------------------------------------------------------
class OnboardingQueue(Base):
    __tablename__ = "onboarding_queue"
    __table_args__ = (
        UniqueConstraint("recipient_key", "step", name="uq_onboarding_recipient_step"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    recipient_key = Column(String(120), nullable=False, index=True)  # user_id or tg:<chat_id>
    user_id = Column(String(80), nullable=True, index=True)
    chat_id = Column(String(64), nullable=True, index=True)
    step = Column(Integer, nullable=False, default=0)  # 0..3
    send_at = Column(DateTime, nullable=False, index=True)
    sent_at = Column(DateTime, nullable=True)
    status = Column(String(24), nullable=False, default="pending", index=True)  # pending | sent | skipped
    payload_preview = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now)


# ---------------------------------------------------------------------------
# #142 — Real Service Stock Slots & Daily Reset Countdown
# ---------------------------------------------------------------------------
class ServiceStock(Base):
    __tablename__ = "service_stock"

    slug = Column(String(120), primary_key=True)
    total_slots = Column(Integer, nullable=False, default=0)
    sold_slots = Column(Integer, nullable=False, default=0)
    reset_at = Column(DateTime, nullable=True)
    auto_from_orders = Column(Boolean, nullable=False, default=True)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)


# ---------------------------------------------------------------------------
# #143 — Social Share Click Events
# ---------------------------------------------------------------------------
class ShareEvent(Base):
    __tablename__ = "share_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    slug = Column(String(140), nullable=False, index=True)
    channel = Column(String(32), nullable=False, index=True)  # facebook | zalo | telegram | copy | native
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)


# ---------------------------------------------------------------------------
# #144 — Verified Order Reviews + Reward Coupons
# ---------------------------------------------------------------------------
class ServiceOrderReview(Base):
    __tablename__ = "service_reviews"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_service_reviews_order_id"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(80), nullable=False, index=True)
    service_slug = Column(String(120), nullable=False, index=True)
    rating = Column(Integer, nullable=False)  # 1..5
    content = Column(Text, nullable=False)
    status = Column(String(24), nullable=False, default="pending", index=True)  # pending | approved | hidden
    coupon_code = Column(String(32), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)


class RewardCoupon(Base):
    __tablename__ = "coupons"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(40), nullable=False, unique=True, index=True)
    discount_type = Column(String(16), nullable=False, default="percent")  # percent | fixed
    value = Column(Integer, nullable=False, default=5)
    min_order = Column(Integer, nullable=False, default=20000)
    max_uses = Column(Integer, nullable=False, default=1)
    used_count = Column(Integer, nullable=False, default=0)
    owner_user_id = Column(String(80), nullable=True, index=True)
    source_order_id = Column(String(64), nullable=True)
    expires_at = Column(DateTime, nullable=True, index=True)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now)


# ---------------------------------------------------------------------------
# #145 — Login Activity Logs + User Session Version (Logout All Devices)
# ---------------------------------------------------------------------------
class LoginLog(Base):
    __tablename__ = "login_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(80), nullable=False, index=True)  # "admin" or AuthUser.id
    ip = Column(String(64), nullable=False, default="")  # truncated IPv4 /24
    ip_hash = Column(String(64), nullable=False, default="", index=True)
    user_agent = Column(String(280), nullable=False, default="")
    method = Column(String(24), nullable=False, default="password")  # password | telegram | otp | magic_link | zalo
    success = Column(Boolean, nullable=False, default=True)
    is_anomaly = Column(Boolean, nullable=False, default=False, index=True)
    acknowledged = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)


class UserSecurityState(Base):
    __tablename__ = "user_security_states"

    user_id = Column(String(80), primary_key=True)
    session_version = Column(Integer, nullable=False, default=1)
    anomaly_banner = Column(Boolean, nullable=False, default=False)
    anomaly_message = Column(String(240), nullable=False, default="")
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)


# ---------------------------------------------------------------------------
# #146 — Admin 2FA (Telegram OTP + Backup Codes)
# ---------------------------------------------------------------------------
class AdminTwoFactor(Base):
    __tablename__ = "admin_2fa"

    admin_id = Column(String(64), primary_key=True, default="admin")
    enabled = Column(Boolean, nullable=False, default=False)
    chat_id = Column(String(160), nullable=False, default="")
    backup_codes_hash = Column(Text, nullable=False, default="[]")  # JSON array of sha256 hex
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)


class AdminOtpCode(Base):
    __tablename__ = "otp_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    admin_id = Column(String(64), nullable=False, index=True)
    purpose = Column(String(24), nullable=False, default="login")  # login | setup
    code_hash = Column(String(128), nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
    attempts = Column(Integer, nullable=False, default=0)
    consumed = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=_utc_now)



class AdminTwoFactorChange(Base):
    """One durable, session-bound pending credential change; no active config writes."""
    __tablename__ = "admin_2fa_change"

    admin_id = Column(String(64), primary_key=True)
    challenge_hash = Column(String(64), nullable=False)
    session_hash = Column(String(64), nullable=False)
    action = Column(String(24), nullable=False)
    target_chat_id = Column(String(160), nullable=False, default="")
    config_revision = Column(String(64), nullable=False)
    current_code_hash = Column(String(128), nullable=False, default="")
    target_code_hash = Column(String(128), nullable=False, default="")
    delivered = Column(Boolean, nullable=False, default=False)
    consumed = Column(Boolean, nullable=False, default=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, default=_utc_now)


# ---------------------------------------------------------------------------
# #147 & #150 — Order Security Metadata & Rate Tracking
# ---------------------------------------------------------------------------
class OrderSecurityMeta(Base):
    __tablename__ = "order_security_meta"
    __table_args__ = (
        Index("ix_order_sec_phone_created", "phone_hash", "created_at"),
        Index("ix_order_sec_ip_created", "ip_hash", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(64), nullable=False, unique=True, index=True)
    phone_hash = Column(String(64), nullable=False, default="")
    ip_hash = Column(String(64), nullable=False, default="")
    risk_score = Column(Integer, nullable=False, default=0)
    review_reason = Column(String(160), nullable=False, default="")
    review_status = Column(String(24), nullable=False, default="clear", index=True)  # clear|pending_review|approved|cancelled
    source_tag = Column(String(160), nullable=False, default="")
    utm_json = Column(Text, nullable=False, default="{}")
    signals_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)


# ---------------------------------------------------------------------------
# #148 — Signed Invoices (Tamper-Evident)
# ---------------------------------------------------------------------------
class InvoiceSignature(Base):
    __tablename__ = "invoice_signatures"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(64), nullable=False, unique=True, index=True)
    public_code = Column(String(32), nullable=False, unique=True, index=True)
    sig = Column(String(64), nullable=False)
    secret_version = Column(Integer, nullable=False, default=1)
    amount_snapshot = Column(Integer, nullable=False, default=0)
    service_slug_snapshot = Column(String(120), nullable=False, default="")
    created_at_snapshot = Column(String(40), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now)


# ---------------------------------------------------------------------------
# #149 — Pre-Processing Order Confirmations
# ---------------------------------------------------------------------------
class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(64), nullable=False, unique=True, index=True)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    confirmed_at = Column(DateTime, nullable=True)
    reminded_at = Column(DateTime, nullable=True)
    cancelled_at = Column(DateTime, nullable=True)
    cancel_reason = Column(String(120), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now)


# ---------------------------------------------------------------------------
# #151 — Unified Temporary Lockout / Attempt Limits
# ---------------------------------------------------------------------------
class AttemptLimit(Base):
    __tablename__ = "attempt_limits"

    key = Column(String(160), primary_key=True)
    count = Column(Integer, nullable=False, default=0)
    lock_strikes = Column(Integer, nullable=False, default=0)
    first_at = Column(DateTime, nullable=False, default=_utc_now)
    locked_until = Column(DateTime, nullable=True, index=True)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)


# ---------------------------------------------------------------------------
# #152 — Backup History Records
# ---------------------------------------------------------------------------
class BackupRecord(Base):
    __tablename__ = "backup_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    filename = Column(String(180), nullable=False, unique=True)
    storage_path = Column(String(360), nullable=False)
    tier = Column(String(16), nullable=False, default="daily")  # daily | weekly | manual
    size_bytes = Column(Integer, nullable=False, default=0)
    status = Column(String(24), nullable=False, default="ok")  # ok | failed | verified
    checksum_sha256 = Column(String(64), nullable=False, default="")
    note = Column(String(240), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)


class BackupPayload(Base):
    """Compressed backup data, stored separately so listing metadata stays cheap."""
    __tablename__ = "backup_payloads"

    backup_id = Column(Integer, ForeignKey("backup_records.id", ondelete="CASCADE"), primary_key=True)
    gzip_data = Column(LargeBinary, nullable=False)


# ---------------------------------------------------------------------------
# #153 — Append-Only Admin Audit Logs
# ---------------------------------------------------------------------------
class AdminAuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    admin_id = Column(String(64), nullable=False, default="admin", index=True)
    admin_name = Column(String(120), nullable=False, default="Admin")
    action = Column(String(32), nullable=False, index=True)  # create|update|delete|approve|login|export|backup
    entity = Column(String(64), nullable=False, index=True)
    entity_id = Column(String(120), nullable=False, default="")
    before_json = Column(Text, nullable=True)
    after_json = Column(Text, nullable=True)
    ip = Column(String(64), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)


# ---------------------------------------------------------------------------
# Staff bot: one row per order, basket, ticket, voucher... that staff handled from Telegram
# ---------------------------------------------------------------------------
class TelegramAdminResource(Base):
    """Lets only one staff action run on a thing at a time, and makes older confirmation cards of it stale."""
    __tablename__ = "telegram_admin_resources"

    resource = Column(String(96), primary_key=True)        # "order:CS12AB34"
    revision = Column(Integer, nullable=False, default=0)  # +1 whenever a confirmed action ended
    busy_until = Column(Integer, nullable=False, default=0)  # epoch seconds; an abandoned action expires
    busy_token = Column(String(32), nullable=False, default="")
    holder_id = Column(String(64), nullable=False, default="")   # who took the ticket
    holder_name = Column(String(120), nullable=False, default="")
    held_at = Column(Integer, nullable=True)
    last_action = Column(String(120), nullable=False, default="")
    last_actor = Column(String(120), nullable=False, default="")
    last_ok = Column(Boolean, nullable=True)
    last_at = Column(Integer, nullable=True)


# ---------------------------------------------------------------------------
# #154 — Encrypted Lookup Index Companion Table (zero-alter migration safety)
# ---------------------------------------------------------------------------
class SensitiveFieldVault(Base):
    """Stores encrypted values + HMAC lookup hashes for legacy tables without forcing ALTER TABLE locks."""
    __tablename__ = "sensitive_field_vault"
    __table_args__ = (
        UniqueConstraint("table_name", "record_id", "column_name", name="uq_vault_table_rec_col"),
        Index("ix_vault_lookup_hash", "table_name", "column_name", "lookup_hash"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    table_name = Column(String(64), nullable=False)
    record_id = Column(String(80), nullable=False)
    column_name = Column(String(64), nullable=False)
    encrypted_value = Column(Text, nullable=False, default="")
    lookup_hash = Column(String(64), nullable=False, default="")
    key_version = Column(Integer, nullable=False, default=1)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)


_ALL_NEW_TABLES = (
    BlogPost.__table__,
    LandingPage.__table__,
    LandingEvent.__table__,
    ReferralTree.__table__,
    CommissionRule.__table__,
    CommissionRecord.__table__,
    CtvCode.__table__,
    CtvClickLog.__table__,
    CtvOrderAttribution.__table__,
    ShortLink.__table__,
    ShortLinkDailyStat.__table__,
    MarketingLead.__table__,
    OnboardingQueue.__table__,
    ServiceStock.__table__,
    ShareEvent.__table__,
    ServiceOrderReview.__table__,
    RewardCoupon.__table__,
    LoginLog.__table__,
    UserSecurityState.__table__,
    AdminTwoFactor.__table__,
    AdminOtpCode.__table__,
    AdminTwoFactorChange.__table__,
    OrderSecurityMeta.__table__,
    InvoiceSignature.__table__,
    OrderConfirmation.__table__,
    AttemptLimit.__table__,
    BackupRecord.__table__,
    BackupPayload.__table__,
    AdminAuditLog.__table__,
    SensitiveFieldVault.__table__,
    TelegramAdminResource.__table__,
)

_ENSURE_LOCK = threading.Lock()
_ENSURED_ENGINE_ID: int | None = None


def ensure_growth_security_tables(bind_engine=None, force: bool = False) -> None:
    """Create all Group D & E tables safely (idempotent, guarded by engine identity)."""
    global _ENSURED_ENGINE_ID
    eng = bind_engine if bind_engine is not None else models.engine
    cur_id = id(eng)
    if not force and _ENSURED_ENGINE_ID == cur_id:
        return
    with _ENSURE_LOCK:
        if not force and _ENSURED_ENGINE_ID == cur_id:
            return
        Base.metadata.create_all(bind=eng, tables=list(_ALL_NEW_TABLES), checkfirst=True)
        _ENSURED_ENGINE_ID = cur_id


def reset_growth_security_tables_cache() -> None:
    global _ENSURED_ENGINE_ID
    with _ENSURE_LOCK:
        _ENSURED_ENGINE_ID = None
