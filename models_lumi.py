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
SCHEMA_VERSION = "2026_12_26_lumi_v4"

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


class LumiPetExtra(Base):
    """Everything about a pet that came after the first release. A table of its own, so ``lumi_pets`` is never
    altered. It is only written while the pet row is locked."""
    __tablename__ = "lumi_pet_extra"
    __table_args__ = (
        CheckConstraint("bond >= 0", name="ck_lumi_pet_extra_bond"),
        CheckConstraint("stage >= 1 AND room >= 1", name="ck_lumi_pet_extra_growth"),
    )

    user_id = Column(String(64), ForeignKey("auth_users.id"), primary_key=True)
    cleanliness = Column(Integer, nullable=False)  # ticks, like the stats of the pet
    clean_at = Column(BigInteger, nullable=False)  # its decay has been applied up to this moment
    bond = Column(Integer, nullable=False, default=0)
    stage = Column(Integer, nullable=False, default=1)
    room = Column(Integer, nullable=False, default=1)
    upgrades = Column(Text, nullable=False, default="{}")  # code -> level
    buffs = Column(Text, nullable=False, default="{}")  # exp / mood with their end
    streak = Column(Integer, nullable=False, default=0)
    best_streak = Column(Integer, nullable=False, default=0)
    streak_day = Column(String(10), nullable=False, default="")  # Asia/Ho_Chi_Minh
    created_at = Column(BigInteger, nullable=False, default=epoch)


class LumiProfile(Base):
    """How the pet and its owner present themselves. Only written while the pet row is locked."""
    __tablename__ = "lumi_profiles"

    user_id = Column(String(64), ForeignKey("auth_users.id"), primary_key=True)
    pet_name = Column(String(24), nullable=False, default="")  # empty: the persona's name from /admin
    title = Column(String(32), nullable=False, default="")     # code of an earned title
    motto = Column(String(80), nullable=False, default="")
    frame = Column(String(32), nullable=False, default="")     # code of an avatar frame
    is_public = Column(Boolean, nullable=False, default=True)  # friends may open the home
    prefs = Column(Text, nullable=False, default="{}")         # reminders and display choices
    looks = Column(Text, nullable=False, default="{}")         # saved outfits
    updated_at = Column(BigInteger, nullable=False, default=epoch)


class LumiCounter(Base):
    """How often something happened in a day, a week or ever. Quest progress is read from here."""
    __tablename__ = "lumi_counters"

    user_id = Column(String(64), ForeignKey("auth_users.id"), primary_key=True)
    period = Column(String(16), primary_key=True)  # d:2026-12-26 | w:2026-52 | all
    metric = Column(String(24), primary_key=True)
    value = Column(Integer, nullable=False, default=0)


class LumiQuestClaim(Base):
    """A quest reward that was paid. The key is what makes it payable once."""
    __tablename__ = "lumi_quest_claims"

    user_id = Column(String(64), ForeignKey("auth_users.id"), primary_key=True)
    quest = Column(String(32), primary_key=True)
    period = Column(String(16), primary_key=True)
    points = Column(Integer, nullable=False, default=0)
    claimed_at = Column(BigInteger, nullable=False, default=epoch)


class LumiQuizAttempt(Base):
    """One quiz question shown to one account. At most five rows per account and day can exist."""
    __tablename__ = "lumi_quiz_attempts"
    __table_args__ = (
        UniqueConstraint("user_id", "day", "seq", name="uq_lumi_quiz_user_day_seq"),
        CheckConstraint("seq >= 1 AND seq <= 5", name="ck_lumi_quiz_seq"),
        Index("ix_lumi_quiz_created", "created_at"),
    )

    id = Column(_BigId, primary_key=True, autoincrement=True)
    user_id = Column(String(64), ForeignKey("auth_users.id"), nullable=False)
    day = Column(String(10), nullable=False)
    seq = Column(Integer, nullable=False)
    ready = Column(Boolean, nullable=False, default=False)  # False while the AI is still writing the question
    source = Column(String(8), nullable=False, default="bank")  # bank | ai
    ref = Column(String(24), nullable=False, default="")  # bank question id, so it is not asked again soon
    topic = Column(String(40), nullable=False, default="")
    question = Column(String(400), nullable=False)
    options = Column(Text, nullable=False)  # JSON list of four
    answer = Column(Integer, nullable=False)
    explain = Column(String(600), nullable=False, default="")
    chosen = Column(Integer, nullable=True)
    correct = Column(Boolean, nullable=True)
    points = Column(Integer, nullable=False, default=0)
    created_at = Column(BigInteger, nullable=False, default=epoch)
    answered_at = Column(BigInteger, nullable=True)


class LumiTraining(Base):
    """A server-issued rhythm lesson. Its reward can be claimed once."""
    __tablename__ = "lumi_trainings"
    __table_args__ = (Index("ix_lumi_trainings_user_started", "user_id", "started_at"),)

    id = Column(String(32), primary_key=True)
    user_id = Column(String(64), ForeignKey("auth_users.id"), nullable=False)
    sequence = Column(String(16), nullable=False)
    status = Column(String(12), nullable=False, default="open")  # open | done | void
    score = Column(Integer, nullable=False, default=0)
    started_at = Column(BigInteger, nullable=False)
    finished_at = Column(BigInteger, nullable=True)


class LumiExpedition(Base):
    """A timed trip. The loot is drawn when it starts, so asking again cannot draw again."""
    __tablename__ = "lumi_expeditions"
    __table_args__ = (Index("ix_lumi_expeditions_user_status", "user_id", "status"),)

    id = Column(String(32), primary_key=True)
    user_id = Column(String(64), ForeignKey("auth_users.id"), nullable=False)
    zone = Column(String(24), nullable=False)
    status = Column(String(12), nullable=False, default="running")  # running | claimed
    loot = Column(Text, nullable=False)  # JSON, not shown before the trip ends
    started_at = Column(BigInteger, nullable=False)
    ends_at = Column(BigInteger, nullable=False)
    claimed_at = Column(BigInteger, nullable=True)


class LumiReferralCode(Base):
    __tablename__ = "lumi_referral_codes"
    __table_args__ = (UniqueConstraint("code", name="uq_lumi_referral_codes_code"),)

    user_id = Column(String(64), ForeignKey("auth_users.id"), primary_key=True)
    code = Column(String(12), nullable=False)
    created_at = Column(BigInteger, nullable=False, default=epoch)


class LumiReferral(Base):
    """One invitation per Telegram identity, ever. ``invitee_user_id`` is set when that person has a pet."""
    __tablename__ = "lumi_referrals"
    __table_args__ = (
        UniqueConstraint("invitee_telegram_id", name="uq_lumi_referrals_telegram"),
        UniqueConstraint("invitee_user_id", name="uq_lumi_referrals_invitee"),
        Index("ix_lumi_referrals_referrer", "referrer_user_id", "status"),
    )

    id = Column(_BigId, primary_key=True, autoincrement=True)
    code = Column(String(12), nullable=False)
    referrer_user_id = Column(String(64), ForeignKey("auth_users.id"), nullable=False)
    invitee_telegram_id = Column(String(32), nullable=False)
    invitee_user_id = Column(String(64), ForeignKey("auth_users.id"), nullable=True)
    status = Column(String(12), nullable=False, default="pending")  # pending | joined | rewarded | rejected
    reason = Column(String(32), nullable=False, default="")
    referrer_points = Column(Integer, nullable=False, default=0)
    invitee_points = Column(Integer, nullable=False, default=0)
    created_at = Column(BigInteger, nullable=False, default=epoch)
    joined_at = Column(BigInteger, nullable=True)
    rewarded_at = Column(BigInteger, nullable=True)


# --- The adventure (schema v3) -------------------------------------------------------------------------------
# Heroes, gear growth, battles, bosses, clans, friends, vouchers, AI keys and gifts. What a player owns stays in
# ``lumi_inventory``; ``lumi_gear`` only holds how far an owned thing has grown, so giving, buying and taking
# back keep one code path.

def _owner(**options):
    return Column(String(64), ForeignKey("auth_users.id"), **options)


class LumiHero(Base):
    """The fighter a pet becomes. Created on the first look at the adventure."""
    __tablename__ = "lumi_heroes"
    __table_args__ = (CheckConstraint("elo >= 0", name="ck_lumi_heroes_elo"),)

    user_id = _owner(primary_key=True)
    code = Column(String(12), nullable=False, unique=True)  # what a friend link carries
    weapon = Column(String(32), nullable=False, default="")
    mount = Column(String(32), nullable=False, default="")
    skills = Column(Text, nullable=False, default="[]")     # up to three active skills
    talents = Column(Text, nullable=False, default="{}")    # passive -> level
    afk_since = Column(BigInteger, nullable=False)
    pity_epic = Column(Integer, nullable=False, default=0)
    pity_mythic = Column(Integer, nullable=False, default=0)
    eggs_opened = Column(Integer, nullable=False, default=0)
    power = Column(BigInteger, nullable=False, default=0, index=True)
    elo = Column(Integer, nullable=False, default=1000, index=True)
    wins = Column(Integer, nullable=False, default=0)
    losses = Column(Integer, nullable=False, default=0)
    stage_best = Column(Integer, nullable=False, default=0)
    tower_best = Column(Integer, nullable=False, default=0, index=True)
    tower_at = Column(BigInteger)                           # who got there first wins a tie
    soul_id = Column(_BigId)
    reminder_on = Column(Boolean, nullable=False, default=True)
    reminded_day = Column(String(10), nullable=False, default="")
    created_at = Column(BigInteger, nullable=False)
    updated_at = Column(BigInteger, nullable=False)


class LumiGear(Base):
    """Growth of one skin, weapon or mount. A row may exist before the thing itself: then it only has shards."""
    __tablename__ = "lumi_gear"
    __table_args__ = (
        CheckConstraint("shards >= 0", name="ck_lumi_gear_shards"),
        CheckConstraint("star BETWEEN 1 AND 5", name="ck_lumi_gear_star"),
        CheckConstraint("level BETWEEN 0 AND 15", name="ck_lumi_gear_level"),
    )

    user_id = _owner(primary_key=True)
    code = Column(String(32), primary_key=True)
    star = Column(Integer, nullable=False, default=1)
    level = Column(Integer, nullable=False, default=0)
    luck = Column(Integer, nullable=False, default=0)       # percent added after failed forging
    shards = Column(Integer, nullable=False, default=0)
    gems = Column(Text, nullable=False, default="[]")
    updated_at = Column(BigInteger, nullable=False)


class LumiStage(Base):
    __tablename__ = "lumi_stages"

    user_id = _owner(primary_key=True)
    stage = Column(Integer, primary_key=True)
    stars = Column(Integer, nullable=False, default=0)
    clears = Column(Integer, nullable=False, default=0)
    first_at = Column(BigInteger, nullable=False)


class LumiBattle(Base):
    """One fight, computed on the server. ``state`` is what the next part needs, ``result`` what was paid."""
    __tablename__ = "lumi_battles"
    __table_args__ = (Index("ix_lumi_battles_user", "user_id", "status"),
                      Index("ix_lumi_battles_created", "created_at"))

    id = Column(String(32), primary_key=True)
    user_id = _owner(nullable=False)
    mode = Column(String(16), nullable=False)   # stage | tower | arena | duel | world | clan
    ref = Column(String(64), nullable=False, default="")
    status = Column(String(8), nullable=False, default="open")  # open | done | void
    state = Column(Text, nullable=False, default="{}")
    result = Column(Text, nullable=False, default="{}")
    step = Column(Integer, nullable=False, default=0)
    part_at = Column(BigInteger, nullable=False)
    part_ms = Column(Integer, nullable=False, default=0)
    created_at = Column(BigInteger, nullable=False)
    finished_at = Column(BigInteger)


class LumiBoss(Base):
    """A shared enemy. Its health only moves through a conditional UPDATE."""
    __tablename__ = "lumi_bosses"
    __table_args__ = (CheckConstraint("hp >= 0", name="ck_lumi_bosses_hp"),
                      Index("ix_lumi_bosses_kind", "kind", "ends_at"))

    key = Column(String(48), primary_key=True)
    kind = Column(String(8), nullable=False)    # world | clan
    clan_id = Column(_BigId)
    starts_at = Column(BigInteger, nullable=False)
    ends_at = Column(BigInteger, nullable=False)
    max_hp = Column(BigInteger, nullable=False)
    hp = Column(BigInteger, nullable=False)
    killed_at = Column(BigInteger)
    created_at = Column(BigInteger, nullable=False)


class LumiBossDamage(Base):
    __tablename__ = "lumi_boss_damage"
    __table_args__ = (Index("ix_lumi_boss_damage_rank", "boss_key", "damage"),)

    boss_key = Column(String(48), ForeignKey("lumi_bosses.key"), primary_key=True)
    user_id = _owner(primary_key=True)
    damage = Column(BigInteger, nullable=False, default=0)
    attempts = Column(Integer, nullable=False, default=0)
    claimed_at = Column(BigInteger)
    updated_at = Column(BigInteger, nullable=False)


class LumiClan(Base):
    __tablename__ = "lumi_clans"
    __table_args__ = (CheckConstraint("members >= 0", name="ck_lumi_clans_members"),)

    id = Column(_BigId, primary_key=True, autoincrement=True)
    name = Column(String(24), nullable=False)
    name_key = Column(String(48), nullable=False, unique=True)  # same name whatever the case or accents
    notice = Column(String(140), nullable=False, default="")
    emblem = Column(String(16), nullable=False, default="star")
    color = Column(String(6), nullable=False, default="4F46E5")
    owner_id = Column(String(64), nullable=False)
    exp = Column(BigInteger, nullable=False, default=0)
    members = Column(Integer, nullable=False, default=0)
    created_at = Column(BigInteger, nullable=False)


class LumiClanMember(Base):
    __tablename__ = "lumi_clan_members"
    __table_args__ = (Index("ix_lumi_clan_members_clan", "clan_id"),)

    user_id = _owner(primary_key=True)
    clan_id = Column(_BigId, ForeignKey("lumi_clans.id"), nullable=False)
    role = Column(String(8), nullable=False, default="member")  # leader | member
    contribution = Column(BigInteger, nullable=False, default=0)
    checkin_day = Column(String(10), nullable=False, default="")
    joined_at = Column(BigInteger, nullable=False)


class LumiVisit(Base):
    """A blessing left at a friend's home, once a day for each pair."""
    __tablename__ = "lumi_visits"
    __table_args__ = (UniqueConstraint("visitor_id", "host_id", "day", name="uq_lumi_visits_day"),
                      Index("ix_lumi_visits_host", "host_id", "created_at"))

    id = Column(_BigId, primary_key=True, autoincrement=True)
    visitor_id = _owner(nullable=False)
    host_id = _owner(nullable=False)
    day = Column(String(10), nullable=False)
    created_at = Column(BigInteger, nullable=False)


class LumiSoul(Base):
    """A soul link of two players. ``lumi_heroes.soul_id`` says which one is alive."""
    __tablename__ = "lumi_souls"
    __table_args__ = (Index("ix_lumi_souls_to", "to_id", "status"), Index("ix_lumi_souls_from", "from_id", "status"))

    id = Column(_BigId, primary_key=True, autoincrement=True)
    from_id = _owner(nullable=False)
    to_id = _owner(nullable=False)
    status = Column(String(8), nullable=False, default="asked")  # asked | linked | ended
    created_at = Column(BigInteger, nullable=False)
    linked_at = Column(BigInteger)


class LumiVoucherDay(Base):
    """The daily budget of real vouchers. Reserved with one conditional UPDATE, so it cannot be passed."""
    __tablename__ = "lumi_voucher_days"

    day = Column(String(10), primary_key=True)
    amount = Column(BigInteger, nullable=False, default=0)
    count = Column(Integer, nullable=False, default=0)


class LumiVoucherGrant(Base):
    __tablename__ = "lumi_voucher_grants"
    __table_args__ = (UniqueConstraint("user_id", "source", name="uq_lumi_voucher_source"),
                      Index("ix_lumi_voucher_day", "day"))

    id = Column(_BigId, primary_key=True, autoincrement=True)
    user_id = _owner(nullable=False)
    source = Column(String(48), nullable=False)
    day = Column(String(10), nullable=False)
    amount = Column(Integer, nullable=False)
    code = Column(String(32), nullable=False)
    created_at = Column(BigInteger, nullable=False)


class LumiAiKey(Base):
    """Backup tokens of the pet AI, encrypted together with the address they may be sent to."""
    __tablename__ = "lumi_ai_keys"

    id = Column(_BigId, primary_key=True, autoincrement=True)
    label = Column(String(40), nullable=False, default="")
    secret = Column(Text, nullable=False)
    mask = Column(String(24), nullable=False, default="")
    provider = Column(String(16), nullable=False)
    protocol = Column(String(16), nullable=False)
    base_url = Column(String(255), nullable=False)
    model = Column(String(120), nullable=False)
    position = Column(Integer, nullable=False, default=0)
    enabled = Column(Boolean, nullable=False, default=True)
    cooldown_until = Column(BigInteger, nullable=False, default=0)
    last_code = Column(String(24), nullable=False, default="")
    last_ok_at = Column(BigInteger)
    last_error_at = Column(BigInteger)
    latency_ms = Column(Integer)
    created_at = Column(BigInteger, nullable=False)


class LumiAiUsage(Base):
    """Calls and tokens of one key on one day. Key 0 is the main token."""
    __tablename__ = "lumi_ai_usage"

    day = Column(String(10), primary_key=True)
    key_id = Column(_BigId, primary_key=True, autoincrement=False)
    calls = Column(Integer, nullable=False, default=0)
    failed = Column(Integer, nullable=False, default=0)
    tokens_in = Column(BigInteger, nullable=False, default=0)
    tokens_out = Column(BigInteger, nullable=False, default=0)


class LumiGift(Base):
    """A present in the mailbox: for one player, or for everybody until it expires."""
    __tablename__ = "lumi_gifts"
    __table_args__ = (Index("ix_lumi_gifts_user", "user_id", "expires_at"),)

    id = Column(_BigId, primary_key=True, autoincrement=True)
    op_key = Column(String(64), nullable=False, unique=True)
    user_id = _owner()                          # empty: everybody
    title = Column(String(80), nullable=False)
    text = Column(String(280), nullable=False, default="")
    items = Column(Text, nullable=False, default="[]")
    points = Column(Integer, nullable=False, default=0)
    created_by = Column(String(64), nullable=False, default="")
    created_at = Column(BigInteger, nullable=False)
    expires_at = Column(BigInteger, nullable=False)
    cancelled_at = Column(BigInteger)


class LumiGiftClaim(Base):
    __tablename__ = "lumi_gift_claims"

    gift_id = Column(_BigId, ForeignKey("lumi_gifts.id"), primary_key=True)
    user_id = _owner(primary_key=True)
    claimed_at = Column(BigInteger, nullable=False)


ALL_TABLES = tuple(cls.__table__ for cls in (
    LumiPet, LumiLedger, LumiPointCase, LumiInventory, LumiOperation, LumiGame, LumiChat,
    LumiDailyQuota, LumiHealth, LumiOutbox, LumiPetExtra, LumiProfile, LumiCounter, LumiQuestClaim, LumiQuizAttempt,
    LumiTraining, LumiExpedition, LumiReferralCode, LumiReferral,
    LumiHero, LumiGear, LumiStage, LumiBattle, LumiBoss, LumiBossDamage, LumiClan, LumiClanMember, LumiVisit,
    LumiSoul, LumiVoucherDay, LumiVoucherGrant, LumiAiKey, LumiAiUsage, LumiGift, LumiGiftClaim,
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
