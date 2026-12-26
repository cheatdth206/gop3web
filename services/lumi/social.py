"""Friends: visiting a home by its code, blessings that reward both sides and the soul link of two players.

Everybody here has a verified Telegram account, because only those have a hero.
"""
from __future__ import annotations

from sqlalchemy import func, or_, update
from sqlalchemy.exc import IntegrityError

from models_lumi import LumiHero, LumiPet, LumiQuestClaim, LumiSoul, LumiVisit
from services.lumi import catalog, clock, counters, hero, pets
from services.lumi.battles import find_by_code

BLESS_PAID = 5          # blessings a day that reward the visitor
HOST_PAID = 20          # visitors a day that reward the host
BLESS_LOOT = {catalog.COIN: 60, "exp": 3}
HOST_COINS = 60
MAX_ASKS = 3
DUO = (  # the weekly chain: code, title, metric, target, how the two are counted, reward
    ("duo_1", "Cả hai cùng ghé thăm 3 ngày", "visit", 3, min, {catalog.COIN: 500, catalog.STONE: 15}),
    ("duo_2", "Cùng nhau thắng 20 trận", "win", 20, sum, {catalog.EGG: 1, catalog.COIN: 800}),
    ("duo_3", "Cả hai cùng cho ăn 6 lần", "feed", 6, min, {catalog.ESSENCE: 30, catalog.STONE: 20}),
    ("duo_4", "Cùng nhau thắng 60 trận", "win", 60, sum, {catalog.EGG: 2, catalog.ESSENCE: 40}),
)


# --- Visiting ------------------------------------------------------------------------------------------------

def home(db, user_id: str, code) -> dict:
    """A friend's pet as it can be seen by whoever has the link."""
    from services.lumi import quests

    row, pet = find_by_code(db, code)
    now = clock.now()
    today = clock.vn_day(now)
    mine = db.get(LumiHero, user_id)
    return {**hero.public_card(db, pet, row, friend=True), "me": row.user_id == user_id,
            "forms": len(hero.owned_forms(db, row.user_id)), "collected": quests.collected_skins(db, row.user_id),
            "stage_best": row.stage_best, "wins": row.wins, "losses": row.losses,
            "blessed": db.query(LumiVisit.id).filter(LumiVisit.visitor_id == user_id, LumiVisit.host_id == row.user_id,
                                                     LumiVisit.day == today).first() is not None,
            "bless_left": max(0, BLESS_PAID - _blessed(db, user_id, now)),
            "blessings": db.query(func.count(LumiVisit.id)).filter(LumiVisit.host_id == row.user_id).scalar(),
            "linked": bool(mine and mine.soul_id and mine.soul_id == row.soul_id),
            "can_link": bool(mine and not mine.soul_id and not row.soul_id and row.user_id != user_id)}


def _blessed(db, user_id: str, now: int) -> int:
    day = counters.day_key(now)
    return counters.read(db, user_id, [day]).get((day, "bless"), 0)


def bless(user_id: str, op_key: str, code) -> dict:
    """Stroke a friend's pet, once a day. Both sides get coins."""
    def change(db, pet, conf, now):
        row, _their_pet = find_by_code(db, code)
        if row.user_id == user_id:
            raise pets.ActionError("self", "Hãy gửi link cho bạn bè để họ xoa đầu LUMI nhé.")
        today = clock.vn_day(now)
        try:
            with db.begin_nested():
                db.add(LumiVisit(visitor_id=user_id, host_id=row.user_id, day=today, created_at=now))
                db.flush()
        except IntegrityError:
            raise pets.ActionError("already_claimed", "Hôm nay bạn đã chúc phúc cho bé này rồi.") from None
        paid = _blessed(db, user_id, now) < BLESS_PAID
        counters.bump(db, user_id, "bless", now)
        given = hero.pay_out(db, pet, BLESS_LOOT, now) if paid else {}
        pets._reward(db, pet, {"bond": 1}, now)
        visitors = db.query(func.count(LumiVisit.id)).filter(LumiVisit.host_id == row.user_id, LumiVisit.day == today).scalar()
        if visitors <= HOST_PAID:
            pets.give(db, row.user_id, catalog.ITEMS[catalog.COIN], HOST_COINS)
        return {"given": given, "host": HOST_COINS if visitors <= HOST_PAID else 0}

    return pets.act(user_id, "bless", op_key, {"code": str(code)[:16]}, change)


def visitors(db, user_id: str, limit: int = 20) -> list[dict]:
    rows = db.query(LumiVisit, LumiHero, LumiPet).join(LumiHero, LumiHero.user_id == LumiVisit.visitor_id).join(
        LumiPet, LumiPet.user_id == LumiVisit.visitor_id).filter(LumiVisit.host_id == user_id).order_by(
        LumiVisit.id.desc()).limit(limit).all()
    banned = hero.banned_ids(db)
    return [{**hero.public_card(db, pet, row, friend=True), "at": visit.created_at} for visit, row, pet in rows
            if row.user_id not in banned]


# --- The soul link ----------------------------------------------------------------------------------------------------

def _card(db, user_id: str) -> dict | None:
    row, pet = db.get(LumiHero, user_id), db.get(LumiPet, user_id)
    return hero.public_card(db, pet, row, friend=True) if row and pet else None


def partner_of(db, user_id: str) -> tuple[LumiSoul, str] | None:
    row = db.get(LumiHero, user_id)
    soul = db.get(LumiSoul, row.soul_id) if row and row.soul_id else None
    return (soul, soul.to_id if soul.from_id == user_id else soul.from_id) if soul else None


def soul(db, user_id: str, now: int | None = None) -> dict:
    now = clock.now() if now is None else now
    found = partner_of(db, user_id)
    asks = [{"id": row.id, "from": _card(db, row.from_id), "at": row.created_at} for row in db.query(LumiSoul).filter(
        LumiSoul.to_id == user_id, LumiSoul.status == "asked").order_by(LumiSoul.id.desc()).limit(10)]
    sent = [{"id": row.id, "to": _card(db, row.to_id), "at": row.created_at} for row in db.query(LumiSoul).filter(
        LumiSoul.from_id == user_id, LumiSoul.status == "asked").order_by(LumiSoul.id.desc()).limit(MAX_ASKS)]
    if found is None:
        return {"partner": None, "asks": asks, "sent": sent, "quests": [], "power": hero.SOUL_POWER}
    link, partner = found
    return {"partner": _card(db, partner), "since": link.linked_at, "asks": [], "sent": [], "power": hero.SOUL_POWER,
            "quests": _duo_board(db, user_id, partner, now)}


def _duo_board(db, user_id: str, partner: str, now: int) -> list[dict]:
    week = counters.week_key(now)
    counts = [counters.read(db, who, [week]) for who in (user_id, partner)]
    claimed = {quest for (quest,) in db.query(LumiQuestClaim.quest).filter(
        LumiQuestClaim.user_id == user_id, LumiQuestClaim.period == week, LumiQuestClaim.quest.like("duo_%"))}
    board, open_ = [], True
    for code, title, metric, target, together, loot in DUO:
        both = [found.get((week, metric), 0) for found in counts]
        progress = min(target, together(both))
        done = code in claimed
        board.append({"code": code, "title": title, "progress": progress, "target": target, "claimed": done,
                      "open": open_, "claimable": open_ and progress >= target and not done, "loot": loot,
                      "both": both})
        open_ = open_ and done
    return board


def ask(user_id: str, op_key: str, code) -> dict:
    def change(db, pet, conf, now):
        mine = hero.ensure(db, user_id, now)
        row, _their_pet = find_by_code(db, code)
        if row.user_id == user_id:
            raise pets.ActionError("self", "Không thể kết duyên với chính mình.")
        if mine.soul_id or row.soul_id:
            raise pets.ActionError("linked", "Một trong hai LUMI đã có tri kỷ rồi.")
        waiting = db.query(LumiSoul).filter(LumiSoul.from_id == user_id, LumiSoul.status == "asked").all()
        if any(entry.to_id == row.user_id for entry in waiting):
            raise pets.ActionError("already_asked", "Bạn đã gửi lời mời cho bé này rồi.")
        if len(waiting) >= MAX_ASKS:
            raise pets.ActionError("limit", f"Chỉ gửi tối đa {MAX_ASKS} lời mời cùng lúc.")
        db.add(LumiSoul(from_id=user_id, to_id=row.user_id, status="asked", created_at=now))
        db.flush()
        return {"asked": row.code}

    return pets.act(user_id, "soul_ask", op_key, {"code": str(code)[:16]}, change)


def answer(user_id: str, op_key: str, ask_id, accept) -> dict:
    """The invited one says yes or no; the one who asked can take the invitation back with a no."""
    if isinstance(ask_id, bool) or not isinstance(ask_id, int) or not isinstance(accept, bool):
        raise pets.ActionError("bad_action", "Lời mời không hợp lệ.", 400)

    def change(db, pet, conf, now):
        row = db.get(LumiSoul, ask_id, populate_existing=True)
        if row is None or row.status != "asked" or user_id not in ((row.to_id,) if accept else (row.to_id, row.from_id)):
            raise pets.ActionError("no_ask", "Lời mời này không còn nữa.", 404)
        if not accept:
            row.status = "ended"
            return {"linked": False}
        hero.ensure(db, user_id, now)
        table = LumiHero
        linked = db.execute(update(table).where(
            table.user_id.in_((row.from_id, row.to_id)), table.soul_id.is_(None)).values(soul_id=row.id)
            .execution_options(synchronize_session=False)).rowcount
        if linked != 2:  # The transaction is given up, so a single half is undone as well.
            raise pets.ActionError("linked", "Một trong hai LUMI đã có tri kỷ rồi.")
        row.status, row.linked_at = "linked", now
        db.query(LumiSoul).filter(LumiSoul.status == "asked", or_(
            LumiSoul.from_id.in_((row.from_id, row.to_id)), LumiSoul.to_id.in_((row.from_id, row.to_id)))).update(
            {"status": "ended"}, synchronize_session=False)
        db.flush()
        mine = db.get(LumiHero, user_id, populate_existing=True)
        return {"linked": True, "power": hero.refresh_power(db, pet, mine, conf, now)}

    return pets.act(user_id, "soul_answer", op_key, {"id": ask_id, "accept": accept}, change)


def part(user_id: str, op_key: str) -> dict:
    def change(db, pet, conf, now):
        found = partner_of(db, user_id)
        if found is None:
            raise pets.ActionError("no_soul", "LUMI chưa có tri kỷ.")
        link, _partner = found
        link.status = "ended"
        db.flush()
        db.query(LumiHero).filter(LumiHero.soul_id == link.id).update({"soul_id": None}, synchronize_session=False)
        mine = db.get(LumiHero, user_id, populate_existing=True)
        return {"linked": False, "power": hero.refresh_power(db, pet, mine, conf, now)}

    return pets.act(user_id, "soul_part", op_key, {}, change)


def claim_duo(user_id: str, op_key: str, code) -> dict:
    if code not in {entry[0] for entry in DUO}:
        raise pets.ActionError("unknown_quest", "Không tìm thấy nhiệm vụ này.", 404)

    def change(db, pet, conf, now):
        found = partner_of(db, user_id)
        if found is None:
            raise pets.ActionError("no_soul", "LUMI chưa có tri kỷ.")
        entry = next(row for row in _duo_board(db, user_id, found[1], now) if row["code"] == code)
        if entry["claimed"]:
            raise pets.ActionError("already_claimed", "Bạn đã nhận thưởng này rồi.")
        if not entry["claimable"]:
            raise pets.ActionError("not_done", "Nhiệm vụ đôi chưa hoàn thành.")
        db.add(LumiQuestClaim(user_id=user_id, quest=code, period=counters.week_key(now), points=0, claimed_at=now))
        db.flush()
        return {"quest": code, "given": hero.pay_out(db, pet, entry["loot"], now)}

    return pets.act(user_id, "duo", op_key, {"quest": code}, change)
