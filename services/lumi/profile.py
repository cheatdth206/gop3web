"""The name of the pet and how its owner presents it. One row per pet, made when something is first chosen."""
from __future__ import annotations

import json
import re

from models_lumi import LumiProfile
from services.lumi import clock

DEFAULT_NAME = "LUMI"
RESERVED = ("admin", "dthub", "dthservice", "hotro", "telegram", "chinhthuc", "official", "nhanvien")


def of(db, user_id: str) -> LumiProfile | None:
    return db.get(LumiProfile, user_id)


def ensure(db, user_id: str, now: int | None = None) -> LumiProfile:
    """The caller holds the lock on the pet row, so only one request makes it."""
    row = db.get(LumiProfile, user_id)
    if row is None:
        row = LumiProfile(user_id=user_id, updated_at=clock.now() if now is None else now, pet_name="", title="", motto="",
                          frame="", is_public=True, prefs="{}", looks="{}")
        db.add(row)
        db.flush()
    return row


def name_of(row: LumiProfile | None, conf: dict | None = None) -> str:
    return (row.pet_name if row else "") or (conf["persona"]["name"] if conf else "") or DEFAULT_NAME


def reserved(name: str) -> bool:
    """Names that look like the shop itself. Other players see the pet's name."""
    from services.lumi.lines import plain

    folded = re.sub(r"[^a-z0-9]", "", plain(name))
    return any(word in folded for word in RESERVED)


def merge(db, old_id: str, new_id: str) -> None:
    """Two accounts of one person: the one that stays keeps its own choices and takes over what it never chose."""
    old = db.get(LumiProfile, old_id)
    if old is None:
        return
    kept = ensure(db, new_id)
    for field in ("pet_name", "title", "motto", "frame"):
        setattr(kept, field, getattr(kept, field) or getattr(old, field))
    for field in ("prefs", "looks"):
        setattr(kept, field, json.dumps({**json.loads(getattr(old, field) or "{}"), **json.loads(getattr(kept, field) or "{}")},
                                        ensure_ascii=False, sort_keys=True))
    db.delete(old)
    db.flush()
