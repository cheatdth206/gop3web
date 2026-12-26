"""The mailbox: presents from staff to one player or to everybody, collected inside the app.

A present for everybody is one row. Nothing is written for a player until they open it, so it costs the same for ten
players as for ten thousand, and who comes later than its last day gets nothing.
"""
from __future__ import annotations

import json
import re

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

import models
from models_lumi import LumiGift, LumiGiftClaim, LumiPet
from services.lumi import catalog, clock, hero, pets, points, settings as lumi_settings

MAX_ITEMS, MAX_POINTS = 8, 5000
MAX_DAYS = 60
PRESETS = {  # what the staff bot offers with one tap
    "egg": ("Trứng Sao 4D", {catalog.EGG: 3}, 0),
    "energy": ("Điểm Năng Lượng", {}, 50),
    "forge": ("Gói Lò Rèn", {catalog.STONE: 60, catalog.COIN: 2000}, 0),
    "event": ("Quà Sự Kiện", {catalog.EGG: 2, catalog.TICKET: 3, catalog.COIN: 1500}, 20),
}


def _items(raw) -> list[list]:
    """``[[code, quantity], ...]`` with known codes and sane numbers."""
    if not isinstance(raw, (list, tuple)) or len(raw) > MAX_ITEMS:
        raise pets.ActionError("bad_gift", f"Mỗi hộp quà tối đa {MAX_ITEMS} loại vật phẩm.", 400)
    found = []
    for entry in raw:
        code, quantity = entry if isinstance(entry, (list, tuple)) and len(entry) == 2 else (None, None)
        item = catalog.ITEMS.get(code) if isinstance(code, str) else None
        if item is None or isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= 100_000:
            raise pets.ActionError("bad_gift", "Vật phẩm trong quà không hợp lệ.", 400)
        found.append([code, 1 if item.permanent else quantity])
    if len({code for code, _ in found}) != len(found):
        raise pets.ActionError("bad_gift", "Mỗi vật phẩm chỉ khai một lần.", 400)
    return found


def _text(value, low: int, high: int, what: str) -> str:
    text = re.sub(r"\s+", " ", "".join(ch for ch in value if ch.isprintable())).strip() if isinstance(value, str) else ""
    if not low <= len(text) <= high:
        raise pets.ActionError("bad_gift", f"{what} dài {low} đến {high} ký tự.", 400)
    return text


def create(op_key, *, user_id: str | None, title, text="", items=(), amount=0, days=7, actor: str) -> dict:
    """Queue a present. The same ``op_key`` gives the present that already exists."""
    if not isinstance(op_key, str) or not pets.OP_KEY.fullmatch(op_key):
        raise pets.ActionError("bad_operation", "Thiếu mã thao tác hợp lệ.", 400)
    title, text = _text(title, 3, 80, "Tiêu đề"), _text(text or "", 0, 280, "Lời nhắn")
    items = _items(items)
    if isinstance(amount, bool) or not isinstance(amount, int) or not 0 <= amount <= MAX_POINTS:
        raise pets.ActionError("bad_gift", f"Điểm tặng từ 0 đến {MAX_POINTS}.", 400)
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= MAX_DAYS:
        raise pets.ActionError("bad_gift", f"Thời hạn từ 1 đến {MAX_DAYS} ngày.", 400)
    if not items and not amount:
        raise pets.ActionError("bad_gift", "Hộp quà đang trống.", 400)

    def work(db):
        same = db.query(LumiGift).filter(LumiGift.op_key == op_key).first()
        if same is not None:
            return {**card(same), "replayed": True}
        if user_id is not None and db.get(LumiPet, user_id) is None:
            raise pets.ActionError("no_pet", "Khách này chưa nuôi LUMI.", 404)
        now = clock.now()
        row = LumiGift(op_key=op_key, user_id=user_id, title=title, text=text, items=json.dumps(items), points=amount,
                       created_by=str(actor)[:64], created_at=now, expires_at=now + days * 86400)
        db.add(row)
        db.flush()
        return card(row)

    return points.run(work)


def card(row: LumiGift) -> dict:
    return {"id": row.id, "title": row.title, "text": row.text, "points": row.points, "everybody": row.user_id is None,
            "items": [{"code": code, "name": catalog.ITEMS[code].name, "kind": catalog.ITEMS[code].kind, "quantity": quantity}
                      for code, quantity in json.loads(row.items) if code in catalog.ITEMS],
            "created_at": row.created_at, "expires_at": row.expires_at, "cancelled": row.cancelled_at is not None}


def mailbox(db, user_id: str, now: int | None = None) -> list[dict]:
    """Presents that can still be opened. A server-wide one is only for players who were here before it ended."""
    now = clock.now() if now is None else now
    opened = db.query(LumiGiftClaim.gift_id).filter(LumiGiftClaim.user_id == user_id)
    rows = db.query(LumiGift).filter(
        or_(LumiGift.user_id == user_id, LumiGift.user_id.is_(None)), LumiGift.expires_at > now,
        LumiGift.cancelled_at.is_(None), LumiGift.id.notin_(opened)).order_by(LumiGift.id.desc()).limit(30).all()
    return [card(row) for row in rows]


def claim(user_id: str, op_key: str, gift_id) -> dict:
    if isinstance(gift_id, bool) or not isinstance(gift_id, int):
        raise pets.ActionError("bad_action", "Hộp quà không hợp lệ.", 400)

    def change(db, pet, conf, now):
        row = db.get(LumiGift, gift_id)
        if row is None or row.user_id not in (None, user_id) or row.cancelled_at or row.expires_at <= now:
            raise pets.ActionError("no_gift", "Hộp quà này không còn nữa.", 404)
        try:
            with db.begin_nested():
                db.add(LumiGiftClaim(gift_id=gift_id, user_id=user_id, claimed_at=now))
                db.flush()
        except IntegrityError:
            raise pets.ActionError("already_claimed", "Bạn đã mở hộp quà này rồi.") from None
        given = {}
        owned = pets.inventory_of(db, user_id)
        for code, quantity in json.loads(row.items):
            item = catalog.ITEMS.get(code)
            if item is None:
                continue
            if item.permanent and owned.get(code) and (item.form or item.kind in ("weapon", "mount")):
                from services.lumi import arsenal

                hero.gear(db, user_id, code, now).shards += arsenal.DUPLICATE[item.rarity]
                given[code] = 0  # Already owned: it became shards.
                continue
            pets.give(db, user_id, item, quantity)
            given[code] = quantity
        amount = row.points if lumi_settings.points_enabled() else 0
        if amount:
            points.post(db, user_id, amount, kind="gift", source="gift", biz_key=f"gift:{gift_id}:{user_id}",
                        ref=str(gift_id), note=row.title[:80], actor=row.created_by)
        hero.refresh_power(db, pet, hero.ensure(db, user_id, now), conf, now)
        return {"title": row.title, "given": given, "points": amount}

    return pets.act(user_id, "gift", op_key, {"gift": gift_id}, change)


# --- For staff -------------------------------------------------------------------------------------------------------

def listing(db, limit: int = 40) -> list[dict]:
    rows = db.query(LumiGift, models.AuthUser.display_name).outerjoin(
        models.AuthUser, models.AuthUser.id == LumiGift.user_id).order_by(LumiGift.id.desc()).limit(limit).all()
    opened = dict(db.query(LumiGiftClaim.gift_id, func.count(LumiGiftClaim.user_id)).filter(
        LumiGiftClaim.gift_id.in_([row.id for row, _ in rows])).group_by(LumiGiftClaim.gift_id).all()) if rows else {}
    return [{**card(row), "for": "Toàn server" if row.user_id is None else name or "Khách", "opened": opened.get(row.id, 0),
             "by": row.created_by} for row, name in rows]


def cancel(gift_id: int) -> dict:
    def work(db):
        row = db.query(LumiGift).filter(LumiGift.id == gift_id).with_for_update().first()
        if row is None:
            raise pets.ActionError("no_gift", "Không có hộp quà này.", 404)
        if row.cancelled_at is None:
            row.cancelled_at = clock.now()
        db.flush()
        return card(row)

    return points.run(work)
