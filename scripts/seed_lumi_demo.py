"""Fill a LOCAL database with a few made-up players, so the pet screens and /admin/lumi have something to show.

Skins, food, bath items and quests are part of the code (``services/lumi/catalog.py`` and ``quests.py``) and need
no seeding. This only adds demo accounts, their pets, what they own and some history. Running it twice adds
nothing twice.

    python scripts/seed_lumi_demo.py

It refuses any database that is not SQLite: demo customers must never reach the shop's real data.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import models  # noqa: E402
import models_lumi  # noqa: E402
from models_lumi import LumiPet, LumiReferral  # noqa: E402
from services.lumi import care, catalog, clock, counters, pets, points, referral, rules  # noqa: E402

# (name, level, skin, stage, days visited, food eaten, low stat)
PLAYERS = (
    ("Khách Demo Một", 2, "light", 1, 1, 1, ""),
    ("Khách Demo Hai", 7, "dark", 2, 5, 12, "fullness"),
    ("Khách Demo Ba", 12, "holo", 2, 9, 30, "cleanliness"),
    ("Khách Demo Bốn", 16, "anime-paper", 3, 14, 60, ""),
    ("Khách Demo Năm", 28, "", 4, 31, 110, ""),
)


def _sold(kind: str) -> list:
    return [item for item in catalog.ITEMS.values() if item.kind == kind and item.sold]


def _give_demo_things(db, user_id: str, rank: int) -> str:
    """More for the higher players. Returns the rarest skin given."""
    for item in _sold("food")[: 3 + rank * 2]:
        pets.give(db, user_id, item, 2)
    for item in _sold("care")[: 1 + rank]:
        pets.give(db, user_id, item, 2)
    skins = sorted((item for item in catalog.ITEMS.values() if item.kind == "skin"),
                   key=lambda item: (catalog.RARITIES.index(item.rarity), item.code))
    owned = skins[: rank * 4]
    for item in owned:
        pets.give(db, user_id, item, 1)
    pets.give(db, user_id, catalog.ITEMS[catalog.SHARD], 10 * (rank + 1))
    return owned[-1].code if owned else "light"


def seed() -> int:
    """Returns how many demo players were added."""
    if models.engine.url.get_backend_name() != "sqlite":
        raise SystemExit("Từ chối: chỉ tạo dữ liệu mẫu trên cơ sở dữ liệu SQLite cục bộ.")
    models.init_db()
    models_lumi.ensure_lumi_tables()

    def add(db, index: int, row) -> bool:
        name, level, skin, stage, days, meals, low = row
        user_id = f"demo_lumi_{index:02d}"
        if db.get(models.AuthUser, user_id) is not None:
            return False
        telegram_id = f"90000000{index}"  # not a real Telegram account
        user = models.AuthUser(id=user_id, provider="telegram", external_id=telegram_id, telegram_id=telegram_id,
                               display_name=name)
        db.add(user)
        db.flush()
        pet, _ = pets.ensure_pet(db, user)
        now = clock.now()
        pet.created_at = now - (days + 1) * 86400
        pet.last_interacted_at = now - index * 3600
        pet.exp = rules.exp_for_level(level)
        best_skin = _give_demo_things(db, user_id, index - 1)
        pet.skin = skin or best_skin
        extra = care.ensure_extra(db, user_id, now)
        extra.stage = stage
        extra.room = min(len(rules.ROOMS), index)
        extra.bond = level * 20
        extra.streak = extra.best_streak = days
        extra.streak_day = clock.vn_day(now)
        if low == "cleanliness":
            extra.cleanliness = 10 * rules.TICKS
        elif low:
            setattr(pet, low, 10 * rules.TICKS)
        counters.bump(db, user_id, "visit", now, days)
        counters.bump(db, user_id, "feed", now, meals)
        db.flush()
        points.post(db, user_id, 40 * index, kind="staff_adjust", source="demo", biz_key=f"demo:{user_id}",
                    note="Dữ liệu demo")
        referral.code_of(db, user_id)
        return True

    added = sum(points.run(lambda db, i=index, r=row: add(db, i, r)) for index, row in enumerate(PLAYERS, 1))

    def invite(db):
        if db.query(LumiReferral.id).filter(LumiReferral.invitee_telegram_id == "900000099").first() is None:
            host = db.get(LumiPet, "demo_lumi_02")
            db.add(LumiReferral(code=referral.code_of(db, host.user_id), referrer_user_id=host.user_id,
                                invitee_telegram_id="900000099", status="pending", created_at=clock.now()))

    points.run(invite)
    return added


if __name__ == "__main__":
    print(f"Đã thêm {seed()} người chơi mẫu. Bật FEATURE_LUMI_PET=1 và FEATURE_LUMI_POINTS=1 rồi mở /admin/lumi.")
