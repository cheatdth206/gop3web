"""Invite a friend to LUMI.

Flow: a member shares ``t.me/<bot>?start=lumi_<code>`` (or the friend types the code in the Mini App). The
friend gets a starter gift when their pet is created; the inviter is paid once the friend has come back on
enough different days, or has a paid order.

What stops cheating
- only a Telegram identity the bot proved, never a typed name or number;
- one invitation per Telegram identity, ever, and only for someone who never had a pet or a welcome bonus;
- never oneself: same account, Telegram id, phone or e-mail is refused;
- the inviter's pet must be older than the friend's, so invitations can not form a circle;
- locked accounts earn nothing, and one inviter is paid for a limited number of friends a day.
Every reward has a ledger key of its own, so a repeat pays nothing.
"""
from __future__ import annotations

import logging
import re
import secrets

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

import models
from models_lumi import LumiLedger, LumiPet, LumiReferral, LumiReferralCode
from services.lumi import auth, catalog, clock, counters, pets, points, settings as lumi_settings

logger = logging.getLogger("dth.lumi.referral")

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # no 0/O, 1/I/L
CODE_LENGTH = 8
REDEEM_WINDOW = 72 * 3600
STARTER_ITEMS = (("star_mochi", 3), ("scent_soap", 2), ("galaxy_foam", 1))

REASONS = {
    "off": "Chương trình giới thiệu đang tạm dừng.",
    "unknown_code": "Mã giới thiệu không đúng.",
    "self": "Bạn không thể tự giới thiệu chính mình.",
    "already_member": "Mã giới thiệu chỉ dành cho người mới chơi LUMI.",
    "already_invited": "Bạn đã được giới thiệu rồi.",
    "not_newer": "Người giới thiệu phải tham gia LUMI trước bạn.",
    "too_late": "Chỉ nhập mã trong 72 giờ đầu tiên.",
    "no_referrer": "Mã giới thiệu không còn dùng được.",
    "referrer_banned": "Mã giới thiệu không còn dùng được.",
}


def normalize(code) -> str:
    text = str(code or "").strip().upper()
    return text if re.fullmatch(f"[{ALPHABET}]{{{CODE_LENGTH}}}", text) else ""


def code_of(db, user_id: str) -> str:
    """The account's invite code, made on first use. The caller commits."""
    row = db.get(LumiReferralCode, user_id)
    if row is not None:
        return row.code
    for _ in range(6):
        row = LumiReferralCode(user_id=user_id, code="".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH)),
                               created_at=clock.now())
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            return row.code
        except IntegrityError:
            existing = db.get(LumiReferralCode, user_id, populate_existing=True)
            if existing is not None:
                return existing.code
    raise points.Busy()


def link(bot_username: str, code: str) -> str:
    return f"https://t.me/{bot_username}?start=lumi_{code}"


def _owner_of_code(db, code: str) -> str:
    return db.query(LumiReferralCode.user_id).filter(LumiReferralCode.code == code).scalar() or ""


def _was_here(db, telegram_id: str) -> bool:
    """This identity played before, even if its account has changed since."""
    user = auth.find_owner(db, telegram_id)
    if user is not None and db.get(LumiPet, user.id) is not None:
        return True
    key = f"bonus:{points.identity_key(telegram_id)}"
    return db.query(LumiLedger.id).filter(LumiLedger.biz_key == key).first() is not None


def invite(telegram_id: str, raw_code) -> str:
    """The bot saw ``/start lumi_<code>`` from this verified sender. Returns "recorded" or why not."""
    telegram_id = str(telegram_id)
    code = normalize(raw_code)

    def work(db):
        if not lumi_settings.load(db)["referral"]["enabled"]:
            return "off"
        referrer_id = _owner_of_code(db, code) if code else ""
        referrer = db.get(models.AuthUser, referrer_id) if referrer_id else None
        if referrer is None:
            return "unknown_code"
        if referrer.telegram_id == telegram_id:
            return "self"
        if auth.is_banned(db, referrer.telegram_id or ""):
            return "referrer_banned"
        if _was_here(db, telegram_id):
            return "already_member"
        if db.query(LumiReferral.id).filter(LumiReferral.invitee_telegram_id == telegram_id).first():
            return "already_invited"
        db.add(LumiReferral(code=code, referrer_user_id=referrer_id, invitee_telegram_id=telegram_id,
                            status="pending", created_at=clock.now()))
        db.flush()
        return "recorded"

    return points.run(work)


def _phone(value) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    return digits[-9:] if len(digits) >= 9 else ""


def _refusal(db, referrer_id: str, user, pet) -> str:
    referrer = db.get(models.AuthUser, referrer_id)
    referrer_pet = db.get(LumiPet, referrer_id)
    if referrer is None or referrer_pet is None:
        return "no_referrer"
    if (referrer_id == user.id or (referrer.telegram_id and referrer.telegram_id == user.telegram_id)
            or (_phone(referrer.phone) and _phone(referrer.phone) == _phone(user.phone))
            or (referrer.email and str(referrer.email).lower() == str(user.email or "").lower())):
        return "self"
    if (referrer_pet.created_at, referrer_id) >= (pet.created_at, user.id):
        return "not_newer"
    if auth.is_banned(db, referrer.telegram_id or ""):
        return "referrer_banned"
    return ""


def _welcome(db, row: LumiReferral, user, conf: dict) -> int:
    """The friend's starter gift. Returns the points paid."""
    now = clock.now()
    row.invitee_user_id, row.status, row.joined_at = user.id, "joined", now
    for code, quantity in STARTER_ITEMS:
        pets.give(db, user.id, catalog.ITEMS[code], quantity)
    earned = conf["referral"]["invitee_points"] if lumi_settings.points_enabled() else 0
    if earned:
        points.post(db, user.id, earned, kind="referral", source="referral", biz_key=f"ref:{row.id}:invitee",
                    ref=str(row.id), note="Quà người mới được giới thiệu")
    row.invitee_points = earned
    db.flush()
    return earned


def on_pet_created(db, user, pet, conf: dict) -> None:
    """Attach a waiting invitation to a new pet. Runs inside the transaction that created it."""
    if not user.telegram_id:
        return
    row = db.query(LumiReferral).filter(LumiReferral.invitee_telegram_id == str(user.telegram_id),
                                        LumiReferral.status == "pending").first()
    if row is None:
        return
    reason = _refusal(db, row.referrer_user_id, user, pet)
    if reason or not conf["referral"]["enabled"]:
        row.status, row.reason = "rejected", reason or "off"
        db.flush()
        return
    _welcome(db, row, user, conf)


def redeem(user_id: str, op_key: str, raw_code) -> dict:
    """A new player types a friend's code in the Mini App."""
    code = normalize(raw_code)

    def refuse(reason):
        raise pets.ActionError(f"referral_{reason}", REASONS[reason], 409)

    def change(db, pet, conf, now):
        if not conf["referral"]["enabled"]:
            refuse("off")
        user = db.get(models.AuthUser, user_id)
        if now - pet.created_at > REDEEM_WINDOW:
            refuse("too_late")
        if db.query(LumiReferral.id).filter(
                (LumiReferral.invitee_user_id == user_id)
                | (LumiReferral.invitee_telegram_id == str(user.telegram_id))).first():
            refuse("already_invited")
        referrer_id = _owner_of_code(db, code) if code else ""
        if not referrer_id:
            refuse("unknown_code")
        reason = _refusal(db, referrer_id, user, pet)
        if reason:
            refuse(reason)
        row = LumiReferral(code=code, referrer_user_id=referrer_id, invitee_telegram_id=str(user.telegram_id),
                           status="pending", created_at=now)
        db.add(row)
        db.flush()
        earned = _welcome(db, row, user, conf)
        db.refresh(pet)
        return {"earned": earned, "items": [[catalog.ITEMS[item].name, n] for item, n in STARTER_ITEMS]}

    return pets.act(user_id, "redeem", op_key, {"code": code}, change)


# --- Paying the inviter ------------------------------------------------------------------------------------

def _qualified(db, user_id: str, need_days: int) -> bool:
    days = counters.read(db, user_id, [counters.ALL]).get((counters.ALL, "visit"), 0)
    if days >= need_days:
        return True
    return db.query(LumiLedger.id).filter(LumiLedger.user_id == user_id, LumiLedger.kind == "order_base",
                                          LumiLedger.points > 0).first() is not None


def settle(invitee_user_id: str) -> str:
    """Pay the inviter once the friend counts. Returns the inviter's id when it was paid now."""
    with lumi_settings.new_session() as db:
        conf = lumi_settings.load(db)
        row = db.query(LumiReferral).filter(LumiReferral.invitee_user_id == invitee_user_id,
                                            LumiReferral.status == "joined").first()
        if row is None or not conf["referral"]["enabled"]:
            return ""
        invitee = db.get(models.AuthUser, invitee_user_id)
        if (invitee is None or auth.is_banned(db, invitee.telegram_id or "")
                or not _qualified(db, invitee_user_id, conf["referral"]["qualify_days"])):
            return ""
        row_id, referrer_id = row.id, row.referrer_user_id

    def work(db):
        pet = pets._locked(db, referrer_id)
        referrer = db.get(models.AuthUser, referrer_id)
        if auth.is_banned(db, (referrer.telegram_id if referrer else "") or ""):
            return ""
        conf = lumi_settings.load(db)
        now = clock.now()
        midnight = clock.vn_midnight_after(now) - 86400
        paid_today = db.query(LumiReferral.id).filter(
            LumiReferral.referrer_user_id == referrer_id, LumiReferral.status == "rewarded",
            LumiReferral.rewarded_at >= midnight).count()
        if paid_today >= conf["referral"]["daily_cap"]:
            return ""  # Stays "joined" and is paid on a later day.
        earned = conf["referral"]["referrer_points"] if lumi_settings.points_enabled() else 0
        changed = db.execute(
            update(LumiReferral).where(LumiReferral.id == row_id, LumiReferral.status == "joined")
            .values(status="rewarded", rewarded_at=now, referrer_points=earned)
            .execution_options(synchronize_session=False)).rowcount
        if changed != 1:
            return ""
        if earned:
            points.post(db, referrer_id, earned, kind="referral", source="referral",
                        biz_key=f"ref:{row_id}:referrer", ref=str(row_id), note="Bạn mời đã tham gia")
        counters.bump(db, referrer_id, "referral", now)
        db.refresh(pet)
        return referrer_id

    return points.run(work)


def try_settle(invitee_user_id: str) -> None:
    """For request handlers: a problem with a reward must not fail the visit."""
    try:
        settle(invitee_user_id)
    except Exception:
        logger.exception("lumi_referral_settle_failed")


# --- Reading ------------------------------------------------------------------------------------------------

def mask(name: str) -> str:
    name = str(name or "").strip()
    if not name or name.startswith(("@", "Telegram #")) or "@" in name or re.search(r"\d{4,}", name):
        return "Người chơi ***"
    return f"{name.split()[-1][:2]}***"


def summary(db, user_id: str, bot_username: str, conf: dict) -> dict:
    """The invite screen. ``code_of`` writes on first use, so the caller commits."""
    code = code_of(db, user_id)
    rows = db.query(LumiReferral).filter(LumiReferral.referrer_user_id == user_id)\
        .order_by(LumiReferral.id.desc()).limit(100).all()
    names = dict(db.query(models.AuthUser.id, models.AuthUser.display_name).filter(
        models.AuthUser.id.in_([row.invitee_user_id for row in rows if row.invitee_user_id])).all())
    pet = db.get(LumiPet, user_id)
    invited = db.query(LumiReferral.id).filter(LumiReferral.invitee_user_id == user_id).first() is not None
    until = pet.created_at + REDEEM_WINDOW if pet else 0
    reward = conf["referral"]
    return {
        "enabled": bool(reward["enabled"]),
        "code": code,
        "link": link(bot_username, code),
        "rewards": {"referrer_points": reward["referrer_points"] if lumi_settings.points_enabled() else 0,
                    "invitee_points": reward["invitee_points"] if lumi_settings.points_enabled() else 0,
                    "qualify_days": reward["qualify_days"],
                    "starter": [[catalog.ITEMS[item].name, n] for item, n in STARTER_ITEMS]},
        "stats": {
            "invited": len(rows),
            "joined": sum(1 for row in rows if row.status in ("joined", "rewarded")),
            "rewarded": sum(1 for row in rows if row.status == "rewarded"),
            "points": sum(row.referrer_points for row in rows),
        },
        "history": [{"name": mask(names.get(row.invitee_user_id)), "status": row.status, "at": row.created_at,
                     "points": row.referrer_points} for row in rows[:30]],
        "can_redeem": bool(reward["enabled"] and pet and not invited and clock.now() < until),
        "redeem_until": until,
    }
