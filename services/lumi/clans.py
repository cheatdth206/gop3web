"""Clans: a name, a flag that grows, a small bonus for everybody in it and a boss every week."""
from __future__ import annotations

import re
import unicodedata

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError

from models_lumi import LumiBoss, LumiClan, LumiClanMember, LumiHero, LumiPet
from services.lumi import catalog, clock, counters, hero, pets, rules

CREATE_COST, CREATE_LEVEL = 2000, 5
MAX_LEVEL = 10
CHECKIN_EXP, CHECKIN_COINS = 10, 120
DONATE_STEP, DONATE_DAILY = 100, 5000   # coins for one point of contribution; coins a day
EMBLEMS = ("star", "dragon", "phoenix", "crown", "bolt", "moon", "shield", "sword")
COLORS = ("4F46E5", "F0315F", "FAC10A", "16A34A", "0EA5E9", "7C3AED", "EA580C", "111827")
RESERVED = ("admin", "dthub", "dthservice", "hotro", "telegram", "chinhthuc", "official")


def exp_for(level: int) -> int:
    return 150 * (level - 1) * level


def level_of(exp: int) -> int:
    """Also the bonus in percent on attack, health and defence."""
    level = 1
    while level < MAX_LEVEL and exp >= exp_for(level + 1):
        level += 1
    return level


def capacity(level: int) -> int:
    return 20 + 2 * level


def _key(name: str) -> str:
    """Names that look the same are the same."""
    plain = unicodedata.normalize("NFKD", name.casefold().replace("đ", "d"))
    return "".join(ch for ch in plain if ch.isalnum())[:48]


def _clean(value, low: int, high: int, what: str) -> str:
    text = unicodedata.normalize("NFC", re.sub(r"\s+", " ", "".join(
        ch for ch in value if ch.isprintable() and ch not in "<>")).strip()) if isinstance(value, str) else ""
    if not low <= len(text) <= high or re.search(r"\d{6,}|https?:|www\.|t\.me|@", text, re.I):
        raise pets.ActionError("bad_text", f"{what} dài {low} đến {high} ký tự, không chứa liên kết hay số điện thoại.", 400)
    return text


def _look(emblem, color) -> tuple[str, str]:
    if emblem not in EMBLEMS or color not in COLORS:
        raise pets.ActionError("bad_action", "Cờ bang không hợp lệ.", 400)
    return emblem, color


# --- Reading -----------------------------------------------------------------------------------------------------

def card(clan: LumiClan) -> dict:
    level = level_of(clan.exp)
    return {"id": clan.id, "name": clan.name, "notice": clan.notice, "emblem": clan.emblem, "color": clan.color,
            "level": level, "bonus": level, "exp": int(clan.exp), "exp_from": exp_for(level),
            "exp_to": exp_for(level + 1) if level < MAX_LEVEL else None, "members": clan.members, "capacity": capacity(level)}


def board(db, user_id: str, conf: dict, now: int | None = None) -> dict:
    from services.lumi import bosses

    now = clock.now() if now is None else now
    member = db.get(LumiClanMember, user_id)
    rules_ = {"create_cost": CREATE_COST, "create_level": CREATE_LEVEL, "emblems": EMBLEMS, "colors": COLORS,
              "donate_step": DONATE_STEP, "donate_daily": DONATE_DAILY, "checkin_coins": CHECKIN_COINS}
    if member is None:
        return {"clan": None, "list": listing(db), "rules": rules_}
    clan = db.get(LumiClan, member.clan_id)
    rows = db.query(LumiClanMember, LumiHero, LumiPet).join(
        LumiHero, LumiHero.user_id == LumiClanMember.user_id).join(
        LumiPet, LumiPet.user_id == LumiClanMember.user_id).filter(
        LumiClanMember.clan_id == clan.id).order_by(LumiClanMember.contribution.desc(), LumiClanMember.joined_at).all()
    day = counters.day_key(now)
    return {"clan": card(clan), "role": member.role, "contribution": int(member.contribution),
            "checked_in": member.checkin_day == clock.vn_day(now),
            "donated": counters.read(db, user_id, [day]).get((day, "donate"), 0),
            "members": [{**hero.public_card(db, pet, row, friend=True), "role": found.role, "me": found.user_id == user_id,
                         "contribution": int(found.contribution), "active": found.checkin_day == clock.vn_day(now)}
                        for found, row, pet in rows],
            "boss": bosses.clan(db, user_id, clan.id, conf, now),
            "rewards": [entry for entry in bosses.rewards(db, user_id, now) if entry["kind"] == "clan"], "rules": rules_}


def listing(db, search: str = "", limit: int = 30) -> list[dict]:
    query = db.query(LumiClan)
    key = _key(search[:40]) if isinstance(search, str) else ""
    if key:
        query = query.filter(LumiClan.name_key.contains(key, autoescape=True))
    return [card(clan) for clan in query.order_by(LumiClan.exp.desc(), LumiClan.id).limit(limit)]


# --- Joining and leaving ----------------------------------------------------------------------------------------------

def _mine(db, user_id: str) -> LumiClanMember:
    member = db.get(LumiClanMember, user_id, populate_existing=True)
    if member is None:
        raise pets.ActionError("no_clan", "Bạn chưa vào bang hội nào.")
    return member


def _leader(db, user_id: str) -> LumiClanMember:
    member = _mine(db, user_id)
    if member.role != "leader":
        raise pets.ActionError("not_leader", "Chỉ bang chủ làm được việc này.", 403)
    return member


def _add(db, clan_id: int, user_id: str, role: str, now: int) -> None:
    db.add(LumiClanMember(user_id=user_id, clan_id=clan_id, role=role, contribution=0, checkin_day="", joined_at=now))
    db.flush()


def create(user_id: str, op_key: str, name, emblem, color) -> dict:
    name = _clean(name, 3, 20, "Tên bang")
    emblem, color = _look(emblem, color)
    key = _key(name)
    if len(key) < 3 or any(word in key for word in RESERVED):
        raise pets.ActionError("bad_text", "Tên bang này không dùng được. Chọn tên khác nhé.", 400)

    def change(db, pet, conf, now):
        if db.get(LumiClanMember, user_id) is not None:
            raise pets.ActionError("in_clan", "Rời bang hiện tại trước đã nhé.")
        if rules.level_of(pet.exp) < CREATE_LEVEL:
            raise pets.ActionError("level_too_low", f"LUMI cấp {CREATE_LEVEL} mới lập bang được.")
        hero.spend(db, user_id, {catalog.COIN: CREATE_COST})
        clan = LumiClan(name=name, name_key=key, notice="", emblem=emblem, color=color, owner_id=user_id, exp=0, members=1,
                        created_at=now)
        try:
            with db.begin_nested():
                db.add(clan)
                db.flush()
        except IntegrityError:
            raise pets.ActionError("name_taken", "Tên bang này đã có người dùng.") from None
        _add(db, clan.id, user_id, "leader", now)
        return {"clan": clan.id, "name": name, "power": hero.refresh_power(db, pet, hero.ensure(db, user_id, now), conf, now)}

    return pets.act(user_id, "clan_create", op_key, {"name": name, "emblem": emblem, "color": color}, change)


def join(user_id: str, op_key: str, clan_id) -> dict:
    if isinstance(clan_id, bool) or not isinstance(clan_id, int):
        raise pets.ActionError("bad_action", "Không có bang này.", 404)

    def change(db, pet, conf, now):
        if db.get(LumiClanMember, user_id) is not None:
            raise pets.ActionError("in_clan", "Rời bang hiện tại trước đã nhé.")
        clan = db.get(LumiClan, clan_id, populate_existing=True)
        if clan is None:
            raise pets.ActionError("no_clan", "Bang này không còn nữa.", 404)
        seat = db.execute(update(LumiClan).where(
            LumiClan.id == clan_id, LumiClan.members > 0, LumiClan.members < capacity(level_of(clan.exp)),
        ).values(members=LumiClan.members + 1).execution_options(synchronize_session=False)).rowcount
        if not seat:
            raise pets.ActionError("clan_full", "Bang này đã đủ người.")
        _add(db, clan_id, user_id, "member", now)
        return {"clan": clan_id, "name": clan.name,
                "power": hero.refresh_power(db, pet, hero.ensure(db, user_id, now), conf, now)}

    return pets.act(user_id, "clan_join", op_key, {"clan": clan_id}, change)


def _remove(db, member: LumiClanMember) -> None:
    clan_id = member.clan_id
    db.delete(member)
    db.flush()
    db.execute(update(LumiClan).where(LumiClan.id == clan_id, LumiClan.members > 0).values(members=LumiClan.members - 1)
               .execution_options(synchronize_session=False))


def _delete(db, clan_id: int) -> None:
    db.query(LumiBoss).filter(LumiBoss.clan_id == clan_id).update({"clan_id": None}, synchronize_session=False)
    db.query(LumiClanMember).filter(LumiClanMember.clan_id == clan_id).delete(synchronize_session=False)
    db.query(LumiClan).filter(LumiClan.id == clan_id).delete(synchronize_session=False)


def leave(user_id: str, op_key: str) -> dict:
    def change(db, pet, conf, now):
        member = _mine(db, user_id)
        others = db.query(func.count(LumiClanMember.user_id)).filter(
            LumiClanMember.clan_id == member.clan_id, LumiClanMember.user_id != user_id).scalar()
        if member.role == "leader" and others:
            raise pets.ActionError("is_leader", "Chuyển chức bang chủ cho người khác trước khi rời bang.")
        clan_id = member.clan_id
        _remove(db, member)
        if not others:
            _delete(db, clan_id)
        return {"left": True, "power": hero.refresh_power(db, pet, hero.ensure(db, user_id, now), conf, now)}

    return pets.act(user_id, "clan_leave", op_key, {}, change)


def manage(user_id: str, op_key: str, action, code="", notice="", emblem="", color="") -> dict:
    """The leader's tools: ``kick`` or ``transfer`` a member by hero code, ``edit`` the notice and the flag."""
    if action not in ("kick", "transfer", "edit"):
        raise pets.ActionError("bad_action", "Thao tác không hợp lệ.", 400)
    if action == "edit":
        notice = _clean(notice, 1, 140, "Thông báo bang") if notice else ""
        emblem, color = _look(emblem, color)

    def change(db, pet, conf, now):
        me = _leader(db, user_id)
        if action == "edit":
            clan = db.get(LumiClan, me.clan_id)
            clan.notice, clan.emblem, clan.color = notice, emblem, color
            return {"done": "edit"}
        target = db.query(LumiClanMember).join(LumiHero, LumiHero.user_id == LumiClanMember.user_id).filter(
            LumiHero.code == str(code), LumiClanMember.clan_id == me.clan_id).first()
        if target is None or target.user_id == user_id:
            raise pets.ActionError("no_player", "Không tìm thấy thành viên này trong bang.", 404)
        if action == "kick":
            _remove(db, target)
        else:
            target.role, me.role = "leader", "member"
            db.get(LumiClan, me.clan_id).owner_id = target.user_id
        return {"done": action}

    return pets.act(user_id, "clan_manage", op_key,
                    {"action": action, "code": str(code), "notice": notice, "emblem": emblem, "color": color}, change)


# --- Contribution --------------------------------------------------------------------------------------------------------

def _contribute(db, member: LumiClanMember, amount: int) -> None:
    member.contribution += amount
    db.execute(update(LumiClan).where(LumiClan.id == member.clan_id).values(exp=LumiClan.exp + amount)
               .execution_options(synchronize_session=False))


def check_in(user_id: str, op_key: str) -> dict:
    def change(db, pet, conf, now):
        member, today = _mine(db, user_id), clock.vn_day(now)
        if member.checkin_day == today:
            raise pets.ActionError("already_claimed", "Hôm nay bạn đã điểm danh bang rồi.")
        member.checkin_day = today
        _contribute(db, member, CHECKIN_EXP)
        counters.bump(db, user_id, "clan_checkin", now)
        return {"given": hero.pay_out(db, pet, {catalog.COIN: CHECKIN_COINS, catalog.STONE: 3}, now), "contribution": CHECKIN_EXP}

    return pets.act(user_id, "clan_checkin", op_key, {}, change)


def donate(user_id: str, op_key: str, coins) -> dict:
    if isinstance(coins, bool) or not isinstance(coins, int) or not DONATE_STEP <= coins <= DONATE_DAILY or coins % DONATE_STEP:
        raise pets.ActionError("bad_quantity", f"Góp theo bội số {DONATE_STEP} Xu Sao.", 400)

    def change(db, pet, conf, now):
        member, day = _mine(db, user_id), counters.day_key(now)
        if counters.read(db, user_id, [day]).get((day, "donate"), 0) + coins > DONATE_DAILY:
            raise pets.ActionError("limit", f"Mỗi ngày góp tối đa {DONATE_DAILY} Xu Sao.")
        hero.spend(db, user_id, {catalog.COIN: coins})
        counters.bump(db, user_id, "donate", now, coins)
        _contribute(db, member, coins // DONATE_STEP)
        return {"contribution": coins // DONATE_STEP}

    return pets.act(user_id, "clan_donate", op_key, {"coins": coins}, change)


# --- Staff and merging ------------------------------------------------------------------------------------------------------

def disband(db, clan_id: int) -> dict:
    """Staff remove a clan, for example for its name."""
    clan = db.query(LumiClan).filter(LumiClan.id == clan_id).with_for_update().first()
    if clan is None:
        raise pets.ActionError("no_clan", "Không có bang này.", 404)
    before = card(clan)
    _delete(db, clan_id)
    return before


def merge(db, old_id: str, new_id: str) -> None:
    """The account that stays keeps its own clan; otherwise it takes over the seat of the other one."""
    old, new = db.get(LumiClanMember, old_id), db.get(LumiClanMember, new_id)
    if old is None:
        return
    if new is None:
        db.add(LumiClanMember(user_id=new_id, clan_id=old.clan_id, role=old.role, contribution=old.contribution,
                              checkin_day=old.checkin_day, joined_at=old.joined_at))
        if old.role == "leader":
            db.get(LumiClan, old.clan_id).owner_id = new_id
        db.delete(old)
        db.flush()
        return
    if old.role == "leader":
        heir = db.query(LumiClanMember).filter(LumiClanMember.clan_id == old.clan_id, LumiClanMember.user_id != old_id).order_by(
            LumiClanMember.contribution.desc(), LumiClanMember.joined_at).first()
        if heir is not None:
            heir.role = "leader"
            db.get(LumiClan, old.clan_id).owner_id = heir.user_id
        else:
            clan_id = old.clan_id
            _delete(db, clan_id)
            db.expunge(old)
            return
    _remove(db, old)
