"""Milestone chests, and the few real vouchers inside them.

A voucher is money, so it exists only after its amount has been taken from the day's budget with one conditional
UPDATE. When the budget is used up, switched off or the player had enough this month, the same chest gives points
and forge stones instead.
"""
from __future__ import annotations

import secrets

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError

import models
from models_lumi import LumiHero, LumiPetExtra, LumiQuestClaim, LumiVoucherDay, LumiVoucherGrant
from services.lumi import catalog, clock, counters, hero, pets, points, settings as lumi_settings

STAGE_EVERY = 10
STREAKS = (7, 14, 30, 60, 100, 200, 365)
NOTE = "[LUMI_CHEST]"
CODE_PREFIX = "LUMI"
_CODE = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def budget(db, conf: dict, now: int) -> dict:
    row = db.get(LumiVoucherDay, clock.vn_day(now))
    spent, count = (int(row.amount), row.count) if row else (0, 0)
    rules = conf["voucher"]
    return {"enabled": rules["enabled"], "amount": spent, "count": count, "daily_amount": rules["daily_amount"],
            "daily_count": rules["daily_count"],
            "open": rules["enabled"] and count < rules["daily_count"] and spent + rules["min_amount"] <= rules["daily_amount"]}


def _reserve(db, conf: dict, amount: int, now: int) -> bool:
    """Take ``amount`` from today's budget, or nothing at all."""
    day, rules, row = clock.vn_day(now), conf["voucher"], LumiVoucherDay
    if db.get(row, day) is None:
        try:
            with db.begin_nested():
                db.add(row(day=day, amount=0, count=0))
                db.flush()
        except IntegrityError:
            pass  # Somebody else opened the day.
    return db.execute(update(row).where(
        row.day == day, row.amount + amount <= rules["daily_amount"], row.count + 1 <= rules["daily_count"],
    ).values(amount=row.amount + amount, count=row.count + 1).execution_options(synchronize_session=False)).rowcount == 1


def _issue(db, user_id: str, amount: int, source: str, now: int) -> str:
    for _ in range(4):
        code = CODE_PREFIX + "".join(secrets.choice(_CODE) for _ in range(10))
        try:
            with db.begin_nested():
                db.add(models.RefundVoucher(
                    code=code, order_id=None, order_code=None, amount=amount, initial_amount=amount,
                    remaining_amount=amount, used_amount=0, usage_history="[]", bound_target=None, status="ACTIVE",
                    note=f"{NOTE} Quà rương LUMI-DTH ({source})", created_at=models.now_gmt7()))
                db.add(LumiVoucherGrant(user_id=user_id, source=source, day=clock.vn_day(now), amount=amount, code=code,
                                        created_at=now))
                db.flush()
            return code
        except IntegrityError:
            continue
    raise points.Retry()


def try_voucher(db, user_id: str, conf: dict, source: str, now: int) -> dict | None:
    """A real voucher when luck and budget allow it."""
    rules = conf["voucher"]
    if not rules["enabled"] or secrets.randbelow(100) >= rules["chance_pct"]:
        return None
    recent = db.query(func.count(LumiVoucherGrant.id)).filter(
        LumiVoucherGrant.user_id == user_id, LumiVoucherGrant.created_at > now - 30 * 86400).scalar()
    if recent >= rules["per_user_30d"]:
        return None
    steps = (rules["max_amount"] - rules["min_amount"]) // 1000
    amount = rules["min_amount"] + 1000 * secrets.randbelow(steps + 1)
    if not _reserve(db, conf, amount, now):
        amount = rules["min_amount"]
        if not _reserve(db, conf, amount, now):
            return None
    return {"code": _issue(db, user_id, amount, source, now), "amount": amount}


# --- Chests -------------------------------------------------------------------------------------------------------

def _reached(db, user_id: str) -> tuple[int, int]:
    best = db.query(LumiHero.stage_best).filter(LumiHero.user_id == user_id).scalar() or 0
    streak = db.query(LumiPetExtra.best_streak).filter(LumiPetExtra.user_id == user_id).scalar() or 0
    return best, streak


def chests(db, user_id: str) -> list[dict]:
    """Every milestone with its state: ``done``, ``ready`` or still ``locked``."""
    from services.lumi.battles import STAGES

    best, streak = _reached(db, user_id)
    opened = {quest for (quest,) in db.query(LumiQuestClaim.quest).filter(
        LumiQuestClaim.user_id == user_id, LumiQuestClaim.period == counters.ALL, LumiQuestClaim.quest.like("chest_%"))}
    rows = [("stage", number, best, f"Vượt ải {number}") for number in range(STAGE_EVERY, STAGES + 1, STAGE_EVERY)]
    rows += [("streak", days, streak, f"Chuỗi {days} ngày") for days in STREAKS]
    return [{"kind": kind, "at": at, "have": min(have, at), "title": title,
             "state": "done" if f"chest_{kind}_{at}" in opened else "ready" if have >= at else "locked"}
            for kind, at, have, title in rows]


def open_chest(user_id: str, op_key: str, kind, at) -> dict:
    from services.lumi.battles import STAGES

    valid = {"stage": range(STAGE_EVERY, STAGES + 1, STAGE_EVERY), "streak": STREAKS}
    if kind not in valid or isinstance(at, bool) or not isinstance(at, int) or at not in valid[kind]:
        raise pets.ActionError("bad_action", "Không có rương này.", 404)
    quest = f"chest_{kind}_{at}"

    def change(db, pet, conf, now):
        best, streak = _reached(db, user_id)
        if (best if kind == "stage" else streak) < at:
            raise pets.ActionError("locked", "Bạn chưa đạt mốc của rương này.")
        if db.get(LumiQuestClaim, (user_id, quest, counters.ALL)) is not None:
            raise pets.ActionError("already_claimed", "Rương này đã mở rồi.")
        voucher = try_voucher(db, user_id, conf, quest, now)
        tier = at // STAGE_EVERY if kind == "stage" else STREAKS.index(at) + 1
        loot = {catalog.STONE: 10 + 5 * tier, catalog.COIN: 200 * tier, catalog.EGG: 1 + tier // 5}
        earned = 0 if voucher or not lumi_settings.points_enabled() else 4 + 2 * tier
        if not voucher:  # The consolation is also what everybody gets once the day's budget is gone.
            loot[catalog.STONE] += 10 * tier
        db.add(LumiQuestClaim(user_id=user_id, quest=quest, period=counters.ALL, points=earned, claimed_at=now))
        db.flush()
        given = hero.pay_out(db, pet, loot, now)
        if earned:
            points.post(db, user_id, earned, kind="adventure", source="chest", biz_key=f"{quest}:{user_id}", ref=quest,
                        note="Rương cột mốc")
        return {"chest": quest, "given": given, "points": earned, "voucher": voucher}

    return pets.act(user_id, "chest", op_key, {"kind": kind, "at": at}, change)


def mine(db, user_id: str) -> list[dict]:
    """Vouchers won so far, with what is left on them."""
    rows = db.query(LumiVoucherGrant, models.RefundVoucher).outerjoin(
        models.RefundVoucher, models.RefundVoucher.code == LumiVoucherGrant.code).filter(
        LumiVoucherGrant.user_id == user_id).order_by(LumiVoucherGrant.id.desc()).limit(20).all()
    return [{"code": grant.code, "amount": grant.amount, "at": grant.created_at,
             "left": int(voucher.remaining_amount if voucher.remaining_amount is not None else voucher.amount)
             if voucher is not None and voucher.status == "ACTIVE" else 0} for grant, voucher in rows]


def log(db, limit: int = 50) -> list[dict]:
    """For /admin: the latest vouchers given out by chests."""
    rows = db.query(LumiVoucherGrant, models.AuthUser.display_name, models.RefundVoucher.status).outerjoin(
        models.AuthUser, models.AuthUser.id == LumiVoucherGrant.user_id).outerjoin(
        models.RefundVoucher, models.RefundVoucher.code == LumiVoucherGrant.code).order_by(
        LumiVoucherGrant.id.desc()).limit(limit).all()
    return [{"id": grant.id, "user_id": grant.user_id, "name": name or "", "amount": grant.amount, "code": grant.code,
             "status": status or "", "source": grant.source, "day": grant.day, "at": grant.created_at}
            for grant, name, status in rows]
