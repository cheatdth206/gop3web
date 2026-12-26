"""The pet part of /admin: numbers, the list, one pet in full, and corrections made by hand.

Reading here never writes. Every correction locks the pet, carries an operation key so a resend is not a second
correction, and is recorded by the caller in the admin audit log together with its reason.
"""
from __future__ import annotations

import json
import re
import time

from sqlalchemy import func, or_, update

import models
from models_lumi import (LumiExpedition, LumiHero, LumiInventory, LumiLedger, LumiOperation, LumiPet, LumiPetExtra,
                         LumiProfile, LumiQuizAttempt, LumiReferral, LumiReferralCode, LumiTraining)
from services.lumi import (ai_client, arsenal, care, catalog, clock, counters, hero, liveops, perks, pets, points, profile,
                           quests, rules, settings as lumi_settings, staff)
from services.lumi.staff import StaffError

PAGE_SIZE = 20
BULK_BATCH = 200
BULK_SECONDS = 6
STATUSES = ("hungry", "dirty", "healthy")
ISSUED_KINDS = ("quest", "quiz", "referral", "expedition", "training", "order_base", "welcome_bonus", "staff_adjust",
                "adventure", "gift")
LEVEL_BANDS = ((1, 1, "1"), (2, 4, "2–4"), (5, 9, "5–9"), (10, 19, "10–19"), (20, 39, "20–39"),
               (40, rules.MAX_LEVEL, f"40–{rules.MAX_LEVEL}"))
MAX_POINTS = 1_000_000
MAX_EXP = rules.exp_for_level(rules.MAX_LEVEL) + 100_000


# --- Shared ---------------------------------------------------------------------------------------------

def _condition(pet, extra, now: int, conf: dict) -> dict:
    """Stats as they are now, and what the pet is short of."""
    bonus = perks.at_pace(perks.of_pet(pet, extra), conf)
    progress = rules.advance(pets.stats_of(pet), pet.is_sleeping, pet.stats_at, now, bonus)
    clean = care.cleanliness_of(extra, now, bonus.get("cleanliness", 0), bonus["pace"])
    flags = [name for name, short in (("hungry", progress.fullness < rules.LOW), ("dirty", clean < rules.LOW)) if short]
    ticks = {name: getattr(progress, name) for name in rules.STATS}
    return {"stats": {**{name: rules.shown(value) for name, value in ticks.items()}, "cleanliness": rules.shown(clean)},
            "mood": rules.mood_of(ticks, progress.is_sleeping, clean), "flags": flags or ["healthy"]}


def _skins_of_rarity(rarity: str) -> list[str]:
    return [code for code in catalog.ALL_SKINS if catalog.skin_meta(code)[1] == rarity]


def _filtered(db, filters: dict):
    """The query behind the list and behind bulk gifts. ``status`` is applied by the caller: it depends on time."""
    pet, extra, user, named = LumiPet, LumiPetExtra, models.AuthUser, LumiProfile
    query = db.query(pet, extra, user).join(user, user.id == pet.user_id).outerjoin(extra, extra.user_id == pet.user_id)\
        .outerjoin(named, named.user_id == pet.user_id)
    text = str(filters.get("q") or "").strip()[:80]
    if text:
        like = f"%{text.lower()}%"
        query = query.filter(or_(func.lower(user.display_name).like(like), func.lower(pet.owner_nickname).like(like),
                                 func.lower(named.pet_name).like(like),
                                 func.lower(pet.user_id).like(like), user.telegram_id == text))
    rarity = filters.get("rarity")
    if rarity:
        if rarity not in catalog.RARITIES:
            raise StaffError("Độ hiếm không hợp lệ.")
        query = query.filter(pet.skin.in_(_skins_of_rarity(rarity)))
    stage = str(filters.get("stage") or "")
    if stage:
        if stage not in {str(entry[0]) for entry in rules.STAGES}:
            raise StaffError("Hình thái không hợp lệ.")
        if stage == "1":
            query = query.filter(or_(extra.stage.is_(None), extra.stage == 1))
        else:
            query = query.filter(extra.stage == int(stage))
    status = filters.get("status")
    if status and status not in STATUSES:
        raise StaffError("Trạng thái không hợp lệ.")
    return query


def _rows(db, found: list, now: int, conf: dict) -> list[dict]:
    ids = [pet.user_id for pet, _, _ in found]
    named = {row.user_id: row for row in db.query(LumiProfile).filter(LumiProfile.user_id.in_(ids))} if ids else {}
    return [{**_row(*entry, now, conf), "pet_name": profile.name_of(named.get(entry[0].user_id), conf)} for entry in found]


def _row(pet, extra, user, now: int, conf: dict) -> dict:
    condition = _condition(pet, extra, now, conf)
    level = rules.level_of(pet.exp)
    rarity = catalog.skin_meta(pet.skin)[1]
    stage = extra.stage if extra else 1
    return {"user_id": pet.user_id, "name": user.display_name, "telegram_id": user.telegram_id or "",
            "nickname": pet.owner_nickname, "level": level, "stage": stage, "stage_name": rules.STAGES[stage - 1][1],
            "skin": pet.skin, "skin_name": catalog.skin_name(pet.skin), "rarity": rarity,
            "rarity_name": catalog.RARITY_NAMES[rarity], "points": pet.points_balance - pet.points_held,
            "flags": condition["flags"], "stats": condition["stats"], "last_interacted_at": pet.last_interacted_at}


# --- Numbers --------------------------------------------------------------------------------------------

def analytics(db) -> dict:
    now, conf = clock.now(), lumi_settings.load(db)
    rows = _filtered(db, {}).all()
    levels = {label: 0 for _, _, label in LEVEL_BANDS}
    stages = {name: 0 for _, name, *_ in rules.STAGES}
    status = {name: 0 for name in STATUSES}
    worn: dict[str, int] = {}
    for pet, extra, _ in rows:
        level = rules.level_of(pet.exp)
        levels[next(label for low, high, label in LEVEL_BANDS if low <= level <= high)] += 1
        stages[rules.STAGES[(extra.stage if extra else 1) - 1][1]] += 1
        for flag in _condition(pet, extra, now, conf)["flags"]:
            status[flag] += 1
        worn[pet.skin] = worn.get(pet.skin, 0) + 1

    skin_codes = [code for code, item in catalog.ITEMS.items() if item.kind == "skin"]
    owned = dict(db.query(LumiInventory.item_code, func.count(LumiInventory.user_id)).filter(
        LumiInventory.item_code.in_(skin_codes), LumiInventory.quantity > 0).group_by(LumiInventory.item_code).all())

    def issued(since: int = 0) -> dict:
        query = db.query(LumiLedger.kind, func.coalesce(func.sum(LumiLedger.points), 0)).filter(
            LumiLedger.points > 0, LumiLedger.kind.in_(ISSUED_KINDS))
        if since:
            query = query.filter(LumiLedger.created_at >= since)
        found = dict(query.group_by(LumiLedger.kind).all())
        return {kind: int(found.get(kind, 0)) for kind in ISSUED_KINDS}

    total, week = issued(), issued(now - 7 * 86400)
    quiz = db.query(LumiQuizAttempt).filter(LumiQuizAttempt.day == clock.vn_day(now), LumiQuizAttempt.ready.is_(True))
    referrals = dict(db.query(LumiReferral.status, func.count(LumiReferral.id)).group_by(LumiReferral.status).all())

    def top(counts: dict) -> list[dict]:
        return [{"label": catalog.skin_name(code), "value": count}
                for code, count in sorted(counts.items(), key=lambda entry: (-entry[1], entry[0]))[:8]]

    return {
        "pets": len(rows),
        "active_24h": sum(1 for pet, _, _ in rows if (pet.last_interacted_at or 0) >= now - 86400),
        "active_7d": sum(1 for pet, _, _ in rows if (pet.last_interacted_at or 0) >= now - 7 * 86400),
        "status": status,
        "levels": [{"label": f"Cấp {label}", "value": value} for label, value in levels.items()],
        "stages": [{"label": name, "value": value} for name, value in stages.items()],
        "skins_worn": top(worn),
        "skins_owned": top(owned),
        "issued": [{"label": pets.KIND_LABELS[kind], "kind": kind, "value": total[kind], "week": week[kind]}
                   for kind in ISSUED_KINDS],
        "quiz_today": {"questions": quiz.count(), "answered": quiz.filter(LumiQuizAttempt.chosen.isnot(None)).count(),
                       "correct": quiz.filter(LumiQuizAttempt.correct.is_(True)).count(),
                       "ai": quiz.filter(LumiQuizAttempt.source == "ai").count()},
        "referrals": {name: int(referrals.get(name, 0)) for name in ("pending", "joined", "rewarded", "rejected")},
    }


# --- The list and one pet -------------------------------------------------------------------------------

def list_pets(db, filters: dict) -> dict:
    now, conf = clock.now(), lumi_settings.load(db)
    try:
        page = max(1, int(filters.get("page") or 1))
    except (TypeError, ValueError):
        page = 1
    query = _filtered(db, filters).order_by(func.coalesce(LumiPet.last_interacted_at, 0).desc(), LumiPet.user_id)
    status = filters.get("status")
    if status:
        matching = [found for found in query.all() if status in _condition(found[0], found[1], now, conf)["flags"]]
        total, rows = len(matching), _rows(db, matching[(page - 1) * PAGE_SIZE:page * PAGE_SIZE], now, conf)
    else:
        total = query.count()
        rows = _rows(db, query.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE).all(), now, conf)
    return {"pets": rows, "total": total, "page": page, "pages": max(1, -(-total // PAGE_SIZE))}


def choices() -> dict:
    """Everything the forms offer."""
    return {
        "items": [{"code": item.code, "name": item.name, "kind": item.kind, "rarity": item.rarity,
                   "permanent": item.permanent} for item in catalog.ITEMS.values()],
        "rarities": [{"code": code, "name": catalog.RARITY_NAMES[code]} for code in catalog.RARITIES],
        "stages": [{"code": stage, "name": name} for stage, name, *_ in rules.STAGES],
        "rooms": [{"code": level, "name": name} for level, name, *_ in rules.ROOMS],
        "moods": list(ai_client.EMOTIONS),
        "max_level": rules.MAX_LEVEL,
    }


def detail(db, user_id: str) -> dict:
    pet = db.get(LumiPet, user_id)
    if pet is None:
        raise StaffError("Không tìm thấy thú cưng này.")
    user = db.get(models.AuthUser, user_id)
    conf = lumi_settings.load(db)
    now = clock.now()
    owned = db.query(LumiInventory).filter(LumiInventory.user_id == user_id, LumiInventory.quantity > 0).all()
    inventory = []
    for row in owned:
        item = catalog.ITEMS.get(row.item_code)
        inventory.append({"code": row.item_code, "name": item.name if item else row.item_code,
                          "kind": item.kind if item else "", "quantity": row.quantity, "permanent": row.permanent})
    code = db.query(LumiReferralCode.code).filter(LumiReferralCode.user_id == user_id).scalar() or ""
    invited = db.query(LumiReferral).filter(LumiReferral.referrer_user_id == user_id)\
        .order_by(LumiReferral.id.desc()).limit(20).all()
    mine = db.query(LumiReferral).filter(LumiReferral.invitee_user_id == user_id).first()
    totals = counters.read(db, user_id, [counters.ALL])
    return {
        "card": {**_row(pet, db.get(LumiPetExtra, user_id), user, now, conf), "created_at": pet.created_at,
                 "spent": pet.points_spent, "exp": pet.exp,
                 "pet_name": getattr(profile.of(db, user_id), "pet_name", "")},
        "state": pets.snapshot(db, pet, conf, now), "adventure": liveops.player(db, user_id),
        "inventory": sorted(inventory, key=lambda entry: (entry["kind"], entry["name"])),
        "quests": quests.board(db, pet, conf, now),
        "quiz": quiz_logs(db, {"user": user_id})["rows"],
        "expeditions": [{"zone": row.zone, "status": row.status, "started_at": row.started_at, "ends_at": row.ends_at}
                        for row in db.query(LumiExpedition).filter(LumiExpedition.user_id == user_id)
                        .order_by(LumiExpedition.started_at.desc()).limit(10)],
        "trainings": db.query(LumiTraining).filter(LumiTraining.user_id == user_id,
                                                  LumiTraining.status == "done").count(),
        "referral": {"code": code, "invited": [_referral_row(db, row) for row in invited],
                     "invited_by": _referral_row(db, mine) if mine else None},
        "counters": {metric: value for (_, metric), value in sorted(totals.items())},
        "ledger": staff.ledger(db, user_id=user_id, limit=30),
        "activity": [{"action": row.action, "at": row.created_at} for row in
                     db.query(LumiOperation).filter(LumiOperation.user_id == user_id)
                     .order_by(LumiOperation.created_at.desc()).limit(30)],
    }


# --- Corrections ----------------------------------------------------------------------------------------

def clean_reason(value) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if not 5 <= len(text) <= 200:
        raise StaffError("Nhập lý do từ 5 đến 200 ký tự.")
    return text


def _whole(value, low: int, high: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise StaffError(f"{label} phải là số nguyên từ {low} đến {high}.")
    return value


def _once(user_id: str, op_key, action: str, content: dict, change) -> dict:
    """Like ``pets.act``, for staff: it does not count as the customer having been there."""
    if not isinstance(op_key, str) or not pets.OP_KEY.fullmatch(op_key):
        raise StaffError("Thiếu mã thao tác. Tải lại trang rồi thử lại.")
    digest = pets.content_hash(action, content)

    def work(db):
        if db.get(LumiPet, str(user_id or "")) is None:
            raise StaffError("Khách này chưa mở LUMI.")
        pet = pets._locked(db, user_id)
        earlier = db.get(LumiOperation, (user_id, op_key))
        if earlier is not None:
            if earlier.content_hash != digest:
                raise StaffError("Mã thao tác đã dùng cho việc khác.")
            return {**json.loads(earlier.result), "replayed": True}
        now = clock.now()
        extra = care.ensure_extra(db, user_id, now)
        slow = perks.at_pace(perks.of_pet(pet, extra), lumi_settings.load(db))
        pets.settle_time(pet, now, slow)
        care.settle_clean(extra, now, slow["cleanliness"], slow["pace"])
        db.flush()
        result = change(db, pet, extra, now)
        db.flush()
        db.execute(update(LumiPet).where(LumiPet.user_id == user_id).values(version=LumiPet.version + 1)
                   .execution_options(synchronize_session=False))
        db.add(LumiOperation(user_id=user_id, op_key=op_key, action=action, content_hash=digest,
                             result=json.dumps(result, ensure_ascii=False), created_at=now))
        db.flush()
        return {**result, "replayed": False}

    return points.run(work)


def _pay_points(db, user_id: str, amount: int, op_key: str, actor: str, note: str) -> None:
    if not amount:
        return
    try:
        points.post(db, user_id, amount, kind="staff_adjust", source="admin", biz_key=f"staff:{op_key}:{user_id}",
                    actor=actor[:64], note=note)
    except points.NotEnoughPoints:
        raise StaffError("Khách không còn đủ điểm khả dụng để trừ.") from None


_STAT_LABELS = {"fullness": "Độ no", "energy": "Năng lượng", "happiness": "Vui vẻ", "cleanliness": "Sạch sẽ"}
_EDITABLE = ("level", "exp", "fullness", "energy", "happiness", "cleanliness", "bond", "points", "stage", "room",
             "nickname", "pet_name", "mood")


def _clean_changes(changes) -> dict:
    if not isinstance(changes, dict) or not changes or any(name not in (*_EDITABLE, "mood_hours") for name in changes):
        raise StaffError("Chưa có thay đổi nào hợp lệ.")
    if "level" in changes and "exp" in changes:
        raise StaffError("Chỉ sửa cấp hoặc EXP, không sửa cả hai cùng lúc.")
    out = {}
    limits = {"level": (1, rules.MAX_LEVEL, "Cấp"), "exp": (0, MAX_EXP, "EXP"), "bond": (0, 100_000, "Thân mật"),
              "points": (0, MAX_POINTS, "Điểm"), "stage": (1, len(rules.STAGES), "Hình thái"),
              "room": (1, len(rules.ROOMS), "Phòng"),
              **{name: (0, 100, label) for name, label in _STAT_LABELS.items()}}
    for name, (low, high, label) in limits.items():
        if name in changes:
            out[name] = _whole(changes[name], low, high, label)
    if "nickname" in changes:
        try:
            out["nickname"] = pets.clean_nickname(changes["nickname"])
        except pets.ActionError as exc:
            raise StaffError(exc.message) from None
    if "pet_name" in changes:
        try:  # Empty: back to the name every LUMI starts with.
            out["pet_name"] = pets.clean_nickname(changes["pet_name"], "Tên thú cưng") if changes["pet_name"] else ""
        except pets.ActionError as exc:
            raise StaffError(exc.message) from None
    if "mood" in changes:
        mood = changes["mood"]
        if mood not in ("", *ai_client.EMOTIONS):
            raise StaffError("Tâm trạng không hợp lệ.")
        out["mood"] = mood
        out["mood_hours"] = _whole(changes.get("mood_hours", 1), 1, 72, "Số giờ giữ tâm trạng")
    if not out:
        raise StaffError("Chưa có thay đổi nào hợp lệ.")
    return out


def edit(user_id: str, changes, reason, op_key, actor: str) -> dict:
    changes = _clean_changes(changes)
    reason = clean_reason(reason)

    def change(db, pet, extra, now):
        def read():
            return {"level": rules.level_of(pet.exp), "exp": pet.exp, "bond": extra.bond, "stage": extra.stage,
                    "room": extra.room, "nickname": pet.owner_nickname,
                    "pet_name": getattr(profile.of(db, pet.user_id), "pet_name", ""),
                    "points": pet.points_balance - pet.points_held, "cleanliness": rules.shown(extra.cleanliness),
                    **{name: rules.shown(getattr(pet, name)) for name in rules.STATS},
                    "mood": perks.active_buffs(extra, now).get("mood", {}).get("name", "")}

        before = read()
        for name in rules.STATS:
            if name in changes:
                setattr(pet, name, changes[name] * rules.TICKS)
        if "cleanliness" in changes:
            extra.cleanliness = changes["cleanliness"] * rules.TICKS
        if "level" in changes or "exp" in changes:
            pet.exp = changes["exp"] if "exp" in changes else rules.exp_for_level(changes["level"])
            pet.seen_level = min(pet.seen_level, rules.level_of(pet.exp))
        for name in ("bond", "stage", "room"):
            if name in changes:
                setattr(extra, name, changes[name])
        if "nickname" in changes:
            pet.owner_nickname = changes["nickname"]
        if "pet_name" in changes:
            named = profile.ensure(db, pet.user_id, now)
            named.pet_name, named.updated_at = changes["pet_name"], now
        if "mood" in changes:
            buffs = perks.active_buffs(extra, now)
            buffs.pop("mood", None)
            if changes["mood"]:
                buffs["mood"] = {"name": changes["mood"], "until": now + changes["mood_hours"] * 3600}
            extra.buffs = json.dumps(buffs, sort_keys=True)
        db.flush()
        if "points" in changes:
            _pay_points(db, pet.user_id, changes["points"] - before["points"], op_key, actor, reason)
            db.refresh(pet)
        _stronger(db, pet, now)
        after = read()
        touched = [name for name in changes if name in after]
        return {"before": {name: before[name] for name in touched}, "after": {name: after[name] for name in touched}}

    return _once(user_id, op_key, "admin_edit", {"changes": changes, "reason": reason}, change)


def _gift(items, amount) -> tuple[list[tuple[str, int]], int]:
    """A validated gift: [(code, quantity)] and points."""
    if items in (None, ""):
        items = []
    if not isinstance(items, list) or len(items) > 20:
        raise StaffError("Danh sách quà không hợp lệ (tối đa 20 món).")
    found: dict[str, int] = {}
    for entry in items:
        item = catalog.ITEMS.get(entry.get("code")) if isinstance(entry, dict) else None
        if item is None:
            raise StaffError("Có món quà không tồn tại.")
        top = 100_000 if item.kind == "material" else 999
        quantity = 1 if item.permanent else _whole(entry.get("quantity"), 1, top, f"Số lượng {item.name}")
        found[item.code] = 1 if item.permanent else found.get(item.code, 0) + quantity
    amount = _whole(amount or 0, 0, 100_000, "Điểm tặng")
    if not found and not amount:
        raise StaffError("Chọn ít nhất một món quà hoặc số điểm.")
    return sorted(found.items()), amount


def grant(user_id: str, items, amount, reason, op_key, actor: str) -> dict:
    gift, amount = _gift(items, amount)
    reason = clean_reason(reason)

    def change(db, pet, extra, now):
        for code, quantity in gift:
            pets.give(db, pet.user_id, catalog.ITEMS[code], quantity)
        _pay_points(db, pet.user_id, amount, op_key, actor, reason)
        _stronger(db, pet, now)
        return {"given": [{"code": code, "name": catalog.ITEMS[code].name, "quantity": quantity}
                          for code, quantity in gift], "points": amount}

    return _once(user_id, op_key, "admin_grant", {"items": gift, "points": amount, "reason": reason}, change)


def _stronger(db, pet, now: int) -> None:
    """The ranking's number follows what staff gave or took."""
    row = db.get(LumiHero, pet.user_id)
    if row is not None:
        db.flush()
        db.refresh(pet)
        hero.refresh_power(db, pet, row, lumi_settings.load(db), now)


def _put_down(db, user_id: str, item) -> None:
    """What was taken away cannot stay in the hands of the hero."""
    row = db.get(LumiHero, user_id)
    if row is None:
        return
    if item.kind == "weapon" and row.weapon == item.code:
        left = pets.inventory_of(db, user_id)
        row.weapon = next((code for code in arsenal.WEAPONS if left.get(code) and code != item.code), arsenal.STARTER)
    elif item.kind == "mount" and row.mount == item.code:
        row.mount = ""


def revoke(user_id: str, code, quantity, reason, op_key) -> dict:
    item = catalog.ITEMS.get(code) if isinstance(code, str) else None
    if item is None:
        raise StaffError("Món này không tồn tại.")
    if item.code == arsenal.STARTER:
        raise StaffError("Kiếm khởi đầu không thu hồi được, LUMI cần ít nhất một vũ khí.")
    quantity = 1 if item.permanent else _whole(quantity, 1, 999_999, "Số lượng thu hồi")
    reason = clean_reason(reason)

    def change(db, pet, extra, now):
        row = db.query(LumiInventory).filter(LumiInventory.user_id == pet.user_id,
                                             LumiInventory.item_code == item.code).populate_existing().first()
        owned = row.quantity if row is not None else 0
        if not owned:
            raise StaffError("Khách không có món này.")
        taken = owned if item.permanent else min(quantity, owned)
        if item.permanent:
            db.delete(row)
            if item.kind == "skin" and pet.skin == item.code:
                pet.skin = "light"
            elif item.kind in ("aura", "accessory") and getattr(pet, item.kind) == item.code:
                setattr(pet, item.kind, "")
            _put_down(db, pet.user_id, item)
        elif not pets.take(db, pet.user_id, item.code, taken):
            raise StaffError("Số lượng vừa thay đổi. Tải lại rồi thử lại.")
        _stronger(db, pet, now)
        return {"code": item.code, "name": item.name, "taken": taken, "left": owned - taken}

    return _once(user_id, op_key, "admin_revoke", {"code": item.code, "quantity": quantity, "reason": reason}, change)


# --- Gifts for many -------------------------------------------------------------------------------------

def _targets(db, filters: dict, cursor: str = "") -> list[str]:
    """Pet owners matching the filters, in a stable order, after ``cursor``."""
    now, conf = clock.now(), lumi_settings.load(db)
    query = _filtered(db, filters).filter(LumiPet.user_id > cursor).order_by(LumiPet.user_id)
    status = filters.get("status")
    if not status:
        return [pet.user_id for pet, _, _ in query.limit(BULK_BATCH).all()]
    found = []
    for pet, extra, _ in query.all():
        if status in _condition(pet, extra, now, conf)["flags"]:
            found.append(pet.user_id)
            if len(found) == BULK_BATCH:
                break
    return found


def bulk_preview(db, filters, items, amount) -> dict:
    filters = filters if isinstance(filters, dict) else {}
    gift, amount = _gift(items, amount)
    total = list_pets(db, filters)["total"]
    return {"accounts": total, "points_total": total * amount,
            "items": [{"name": catalog.ITEMS[code].name, "quantity": quantity} for code, quantity in gift],
            "points": amount}


def bulk_grant(filters, items, amount, reason, op_key, actor: str, cursor: str = "") -> dict:
    """One slice of a gift to every matching pet. Sending the same slice again gives nothing twice."""
    filters = filters if isinstance(filters, dict) else {}
    _gift(items, amount)
    clean_reason(reason)
    with lumi_settings.new_session() as db:
        accounts = _targets(db, filters, str(cursor or ""))
    started, done = time.monotonic(), 0
    for user_id in accounts:
        grant(user_id, items, amount, reason, op_key, actor)
        done += 1
        cursor = user_id
        if time.monotonic() - started > BULK_SECONDS:
            break
    finished = done == len(accounts) and len(accounts) < BULK_BATCH
    return {"accounts": done, "cursor": cursor, "finished": finished}


# --- Quests, quiz and invitations -----------------------------------------------------------------------

def quest_config(db) -> dict:
    conf = lumi_settings.load(db)
    rows = []
    for quest in quests.QUESTS.values():
        enabled, target, reward = quests.settings_of(conf, quest)
        rows.append({"code": quest.code, "group": quest.group, "group_name": quests.GROUPS[quest.group],
                     "title": quest.title, "enabled": enabled, "target": target, "points": reward,
                     "default_target": quest.target, "default_points": quest.points, "exp": quest.exp,
                     "shards": quest.shards})
    return {"version": conf["version"], "quests": rows, "referral": conf["referral"], "quiz": conf["quiz"]}


def _page_of(filters: dict) -> int:
    try:
        return max(1, min(10_000, int(filters.get("page") or 1)))
    except (TypeError, ValueError):
        return 1


def quiz_logs(db, filters: dict) -> dict:
    row, user = LumiQuizAttempt, models.AuthUser
    query = db.query(row, user.display_name).join(user, user.id == row.user_id).filter(row.ready.is_(True))
    if filters.get("user"):
        query = query.filter(row.user_id == str(filters["user"])[:64])
    total, page = query.count(), _page_of(filters)
    found = query.order_by(row.id.desc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE).all()
    rows = []
    for attempt, name in found:
        options = json.loads(attempt.options)
        rows.append({"id": attempt.id, "user_id": attempt.user_id, "name": name, "day": attempt.day,
                     "seq": attempt.seq, "topic": attempt.topic, "source": attempt.source,
                     "question": attempt.question, "options": options, "answer": attempt.answer,
                     "chosen": attempt.chosen, "correct": attempt.correct, "points": attempt.points,
                     "at": attempt.answered_at or attempt.created_at})
    return {"rows": rows, "total": total, "page": page, "pages": max(1, -(-total // PAGE_SIZE))}


def _referral_row(db, row: LumiReferral) -> dict:
    referrer = db.get(models.AuthUser, row.referrer_user_id)
    invitee = db.get(models.AuthUser, row.invitee_user_id) if row.invitee_user_id else None
    return {"id": row.id, "code": row.code, "status": row.status, "reason": row.reason or "",
            "referrer_id": row.referrer_user_id, "referrer": referrer.display_name if referrer else "",
            "invitee_id": row.invitee_user_id or "", "invitee": invitee.display_name if invitee else "",
            "invitee_telegram_id": row.invitee_telegram_id, "referrer_points": row.referrer_points,
            "invitee_points": row.invitee_points, "created_at": row.created_at, "rewarded_at": row.rewarded_at}


def referrals(db, filters: dict) -> dict:
    query = db.query(LumiReferral)
    status = filters.get("status")
    if status:
        if status not in ("pending", "joined", "rewarded", "rejected"):
            raise StaffError("Trạng thái không hợp lệ.")
        query = query.filter(LumiReferral.status == status)
    total, page = query.count(), _page_of(filters)
    rows = query.order_by(LumiReferral.id.desc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE).all()
    return {"rows": [_referral_row(db, row) for row in rows], "total": total, "page": page,
            "pages": max(1, -(-total // PAGE_SIZE))}


def reject_referral(referral_id: int, reason) -> dict:
    """Stop an invitation that looks dishonest before it pays. A paid one is corrected in the points book."""
    reason = clean_reason(reason)

    def work(db):
        changed = db.execute(
            update(LumiReferral).where(LumiReferral.id == referral_id, LumiReferral.status.in_(("pending", "joined")))
            .values(status="rejected", reason="staff").execution_options(synchronize_session=False)).rowcount
        if changed != 1:
            raise StaffError("Lời mời này không còn ở trạng thái chờ nên không thể hủy.")
        return {"id": referral_id, "reason": reason}

    return points.run(work)
