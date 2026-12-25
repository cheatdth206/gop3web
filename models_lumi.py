"""Tables of the LUMI-DTH 4D pet (Mini App, purchase points, pet AI).

All of them are new and prefixed ``lumi_``: no existing table is altered, so switching the feature
off (``FEATURE_LUMI_PET=0``) is a complete rollback and the ledger stays readable.

Conventions
- Every ``*_at`` column is UTC epoch seconds (BigInteger). SQLite drops time zones and PostgreSQL keeps
  them, so an integer is the only form that both read back the same way.
- Points and VND are integers. A stat is stored in ticks: 1 displayed point = ``TICKS`` ticks, which makes
  every hourly rate a whole number of ticks per second and leaves no fraction to lose.
- Points are their own unit. They are never money and never touch ``telegram_wallet_*`` or vouchers.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    inspect as sa_inspect,
    text,
)

import models

Base = models.Base
SCHEMA_KEY = "lumi_schema_version"
SCHEMA_VERSION = "2026_12_25_lumi_v1"

# Autoincrement needs plain INTEGER on SQLite.
_BigId = BigInteger().with_variant(Integer, "sqlite")


def epoch() -> int:
    return int(time.time())


class LumiPet(Base):
    """One pet per customer account, with the points balance next to it.

    Both live in one row so that "spend points, change the pet" is a single guarded UPDATE.
    ``points_balance`` always equals the sum of this owner's ledger rows.
    """
    __tablename__ = "lumi_pets"
    __table_args__ = (
        CheckConstraint("points_balance >= 0", name="ck_lumi_pets_balance"),
        CheckConstraint("points_held >= 0 AND points_held <= points_balance", name="ck_lumi_pets_held"),
        CheckConstraint("exp >= 0", name="ck_lumi_pets_exp"),
    )

    user_id = Column(String(64), ForeignKey("auth_users.id"), primary_key=True)
    owner_nickname = Column(String(24), nullable=False, default="")
    points_balance = Column(Integer, nullable=False, default=0)
    points_held = Column(Integer, nullable=False, default=0)  # reserved by a chat turn in progress
    points_spent = Column(Integer, nullable=False, default=0)
    exp = Column(Integer, nullable=False, default=0)
    fullness = Column(Integer, nullable=False)
    energy = Column(Integer, nullable=False)
    happiness = Column(Integer, nullable=False)
    is_sleeping = Column(Boolean, nullable=False, default=False)
    slept_at = Column(BigInteger, nullable=True)
    stats_at = Column(BigInteger, nullable=False)  # decay has been applied up to this moment
    last_interacted_at = Column(BigInteger, nullable=True)
    last_actions = Column(Text, nullable=False, default="{}")  # action -> epoch, for cooldowns
    skin = Column(String(32), nullable=False, default="light")
    aura = Column(String(32), nullable=False, default="")
    accessory = Column(String(32), nullable=False, default="")
    bonus_at = Column(BigInteger, nullable=True)
    first_touch_at = Column(BigInteger, nullable=True)
    seen_ledger_id = Column(BigInteger, nullable=False, default=0)  # "order becomes a star" already shown
    seen_level = Column(Integer, nullable=False, default=1)
    sync_cursor = Column(String(80), nullable=False, default="")  # resumable history sync
    synced_at = Column(BigInteger, nullable=True)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(BigInteger, nullable=False, default=epoch)


class LumiLedger(Base):
    """Append-only points ledger. ``biz_key`` makes one business fact countable once."""
    __tablename__ = "lumi_ledger"
    __table_args__ = (
        UniqueConstraint("biz_key", name="uq_lumi_ledger_biz_key"),
        Index("ix_lumi_ledger_user_id_id", "user_id", "id"),
        Index("ix_lumi_ledger_order", "order_id"),
        CheckConstraint("points <> 0 OR kind = 'order_base'", name="ck_lumi_ledger_points"),
    )

    id = Column(_BigId, primary_key=True, autoincrement=True)
    user_id = Column(String(64), ForeignKey("auth_users.id"), nullable=False)
    points = Column(Integer, nullable=False)
    kind = Column(String(24), nullable=False)
    source = Column(String(24), nullable=False)
    ref = Column(String(80), nullable=False, default="")
    order_id = Column(String(32), nullable=True)
    base_id = Column(_BigId, ForeignKey("lumi_ledger.id"), nullable=True)
    biz_key = Column(String(160), nullable=False)
    balance_after = Column(Integer, nullable=False)
    eligible_vnd = Column(Integer, nullable=True)
    rate = Column(Integer, nullable=True)
    rate_version = Column(Integer, nullable=True)
    actor = Column(String(64), nullable=False, default="system")
    note = Column(String(240), nullable=False, default="")
    created_at = Column(BigInteger, nullable=False, default=epoch)


class LumiPointCase(Base):
    """Points a refund should have taken back but that were already spent.

    Kept apart so that staff decide; it never becomes a money debt or a wallet deduction.
    """
    __tablename__ = "lumi_point_cases"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_lumi_point_cases_order"),
        CheckConstraint("missing >= 0", name="ck_lumi_point_cases_missing"),
        Index("ix_lumi_point_cases_status", "status"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(64), ForeignKey("auth_users.id"), nullable=False, index=True)
    order_id = Column(String(32), nullable=False)
    missing = Column(Integer, nullable=False)
    waived = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="open")  # open | waived | collected
    note = Column(String(240), nullable=False, default="")
    created_at = Column(BigInteger, nullable=False, default=epoch)
    updated_at = Column(BigInteger, nullable=False, default=epoch)


class LumiInventory(Base):
    """Consumables and permanently owned accessories, one row per item and owner."""
    __tablename__ = "lumi_inventory"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="ck_lumi_inventory_quantity"),
    )

    user_id = Column(String(64), ForeignKey("auth_users.id"), primary_key=True)
    item_code = Column(String(32), primary_key=True)
    quantity = Column(Integer, nullable=False, default=0)
    permanent = Column(Boolean, nullable=False, default=False)
    first_owned_at = Column(BigInteger, nullable=False, default=epoch)
    updated_at = Column(BigInteger, nullable=False, default=epoch)


class LumiOperation(Base):
    """Result of a write, stored with it, so that a resend answers instead of acting again."""
    __tablename__ = "lumi_operations"

    user_id = Column(String(64), ForeignKey("auth_users.id"), primary_key=True)
    op_key = Column(String(64), primary_key=True)
    action = Column(String(24), nullable=False)
    content_hash = Column(String(64), nullable=False)
    result = Column(Text, nullable=False, default="")
    created_at = Column(BigInteger, nullable=False, default=epoch, index=True)


class LumiGame(Base):
    """A server-issued satellite challenge. Its reward can be claimed once."""
    __tablename__ = "lumi_games"
    __table_args__ = (Index("ix_lumi_games_user_started", "user_id", "started_at"),)

    id = Column(String(32), primary_key=True)
    user_id = Column(String(64), ForeignKey("auth_users.id"), nullable=False)
    targets = Column(String(64), nullable=False)
    status = Column(String(12), nullable=False, default="open")  # open | done | void
    hits = Column(Integer, nullable=False, default=0)
    started_at = Column(BigInteger, nullable=False)
    finished_at = Column(BigInteger, nullable=True)


class LumiChat(Base):
    """A chat turn and what it cost. The row is also the reservation while the provider answers."""
    __tablename__ = "lumi_chats"
    __table_args__ = (
        UniqueConstraint("user_id", "op_key", name="uq_lumi_chats_user_op"),
        Index("ix_lumi_chats_user_created", "user_id", "created_at"),
        Index("ix_lumi_chats_day_status", "day", "status"),
    )

    id = Column(_BigId, primary_key=True, autoincrement=True)
    user_id = Column(String(64), ForeignKey("auth_users.id"), nullable=False)
    op_key = Column(String(64), nullable=False)
    content_hash = Column(String(64), nullable=False)
    day = Column(String(10), nullable=False)  # Asia/Ho_Chi_Minh
    message = Column(String(600), nullable=False)
    reply = Column(String(1000), nullable=False, default="")
    emotion = Column(String(12), nullable=False, default="")
    status = Column(String(12), nullable=False, default="pending")  # pending | ai | fallback
    charge = Column(String(8), nullable=False, default="none")  # none | free | paid
    fee = Column(Integer, nullable=False, default=0)
    reason = Column(String(32), nullable=False, default="")
    latency_ms = Column(Integer, nullable=True)
    created_at = Column(BigInteger, nullable=False, default=epoch)
    finished_at = Column(BigInteger, nullable=True)


class LumiDailyQuota(Base):
    """Per-account counters. Conditional UPDATEs on one row settle races between devices."""
    __tablename__ = "lumi_daily_quota"

    user_id = Column(String(64), ForeignKey("auth_users.id"), primary_key=True)
    day = Column(String(10), primary_key=True)
    messages = Column(Integer, nullable=False, default=0)
    free_used = Column(Integer, nullable=False, default=0)


class LumiHealth(Base):
    """Last measured state of each part, shared by every serverless instance."""
    __tablename__ = "lumi_health"

    component = Column(String(32), primary_key=True)
    last_ok_at = Column(BigInteger, nullable=True)
    last_error_at = Column(BigInteger, nullable=True)
    error_code = Column(String(32), nullable=False, default="")
    latency_ms = Column(Integer, nullable=True)
    fail_streak = Column(Integer, nullable=False, default=0)
    open_until = Column(BigInteger, nullable=False, default=0)  # circuit breaker
    alerted_code = Column(String(32), nullable=False, default="")
    alerted_at = Column(BigInteger, nullable=True)
    window_at = Column(BigInteger, nullable=False, default=0)  # rate limit of the token test
    window_count = Column(Integer, nullable=False, default=0)
    updated_at = Column(BigInteger, nullable=False, default=epoch)


class LumiOutbox(Base):
    """Telegram messages to send after a commit. Resending one never repeats the business action."""
    __tablename__ = "lumi_outbox"
    __table_args__ = (
        UniqueConstraint("biz_key", name="uq_lumi_outbox_biz_key"),
        Index("ix_lumi_outbox_status_next", "status", "next_try_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    biz_key = Column(String(120), nullable=False)
    user_id = Column(String(64), nullable=False, default="", index=True)
    chat_id = Column(String(32), nullable=False)
    kind = Column(String(24), nullable=False)  # welcome | menu_on | menu_off
    status = Column(String(12), nullable=False, default="pending")  # pending | sending | sent | failed
    attempts = Column(Integer, nullable=False, default=0)
    message_id = Column(BigInteger, nullable=True)
    last_error = Column(String(80), nullable=False, default="")
    next_try_at = Column(BigInteger, nullable=False, default=0)
    created_at = Column(BigInteger, nullable=False, default=epoch)
    updated_at = Column(BigInteger, nullable=False, default=epoch)


ALL_TABLES = tuple(cls.__table__ for cls in (
    LumiPet, LumiLedger, LumiPointCase, LumiInventory, LumiOperation, LumiGame, LumiChat,
    LumiDailyQuota, LumiHealth, LumiOutbox,
))

_lock = threading.Lock()
_ready_engine_id: int | None = None


@contextmanager
def shared_session_set_aside():
    """``models.SessionLocal()`` is one session per thread. A request that has just committed still works with its
    own, while code that runs after the commit may open and close "the" session. Inside this block that code gets
    another one; afterwards the request finds its session as it left it."""
    shared = models.SessionLocal
    registry = getattr(shared, "registry", None)
    if registry is None:  # A plain sessionmaker shares nothing.
        yield
        return
    kept = registry() if registry.has() else None
    registry.clear()
    try:
        yield
    finally:
        shared.remove()
        if kept is not None:
            registry.set(kept)


def ensure_lumi_tables(force: bool = False) -> None:
    """Create the tables once per database. Later cold starts cost a single version lookup."""
    global _ready_engine_id
    engine = models.engine
    if not force and _ready_engine_id == id(engine):
        return
    with _lock:
        if not force and _ready_engine_id == id(engine):
            return
        if not force and _stored_version(engine) == SCHEMA_VERSION:
            _ready_engine_id = id(engine)
            return
        if not _shop_ready(engine):
            with shared_session_set_aside():
                models.init_db()
        try:
            Base.metadata.create_all(bind=engine, tables=list(ALL_TABLES), checkfirst=True)
        except Exception as exc:
            # Two cold starts may create the same table at once; the loser only has to look again.
            if not models._is_concurrent_ddl_error(exc):
                raise
            Base.metadata.create_all(bind=engine, tables=list(ALL_TABLES), checkfirst=True)
        with engine.begin() as conn:
            conn.execute(text(
                "INSERT INTO dth_schema_meta (meta_key, meta_value) VALUES (:k, :v) "
                "ON CONFLICT (meta_key) DO UPDATE SET meta_value = excluded.meta_value"
            ), {"k": SCHEMA_KEY, "v": SCHEMA_VERSION})
        _ready_engine_id = id(engine)


def _shop_ready(engine) -> bool:
    """The foreign keys point at ``auth_users``. The shop's own set-up also tidies old rows, and this code can run
    right after somebody's order was committed, so it is only called for a database that has no shop yet."""
    found = sa_inspect(engine)
    return found.has_table("auth_users") and found.has_table("dth_schema_meta")


def _stored_version(engine) -> str:
    try:
        with engine.connect() as conn:
            return str(conn.execute(
                text("SELECT meta_value FROM dth_schema_meta WHERE meta_key = :k"), {"k": SCHEMA_KEY},
            ).scalar() or "")
    except Exception:
        return ""  # A database without the meta table is simply not migrated yet.


def tables_exist() -> bool:
    """Whether this database ever used the feature, even if it is switched off now."""
    return _ready_engine_id == id(models.engine) or _stored_version(models.engine) != ""


def new_session():
    """A private session. ``models.SessionLocal()`` is shared by the whole thread."""
    ensure_lumi_tables()
    factory = getattr(models.SessionLocal, "session_factory", models.SessionLocal)
    return factory()
