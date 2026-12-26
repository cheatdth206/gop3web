"""The pet's collection book and the board of the best pets.

Everything is derived from the inventory: a row stays when a consumable is used up, so "ever had it" is known.
The board shows other people only as a masked first name.
"""
from __future__ import annotations

from sqlalchemy import func

import models
from models_lumi import LumiInventory, LumiPet, LumiPetExtra
from services.lumi import catalog, pets, quests, rules
from services.lumi.referral import mask

BOARD_SIZE = 10
CANDIDATES = 200


def book(db, pet, conf: dict) -> dict:
    owned = {row.item_code for row in db.query(LumiInventory.item_code).filter(LumiInventory.user_id == pet.user_id)}
    skins = pets.skins(db, pet.user_id, conf)
    items = [{"code": item.code, "name": item.name, "kind": item.kind, "found": item.code in owned or item.daily}
             for item in catalog.ITEMS.values() if item.kind in ("food", "care", "tool", "aura", "accessory")]
    milestones = [entry for entry in quests.board(db, pet, conf)["achievement"] if entry["code"].startswith("a_codex")]
    return {
        "skins": [{key: skin[key] for key in ("code", "name", "theme_name", "rarity", "rarity_name", "owned")}
                  for skin in skins],
        "items": items,
        "owned_skins": sum(1 for skin in skins if skin["owned"]),
        "total_skins": len(skins),
        "owned_items": sum(1 for item in items if item["found"]),
        "total_items": len(items),
        "milestones": milestones,
    }


def score(exp: int, skins: int, bond: int, stage: int) -> int:
    return rules.level_of(exp) * 100 + skins * 30 + stage * 200 + bond // 5


def leaderboard(db, user_id: str) -> dict:
    """The pets with the best mix of level, collection, evolution and bond."""
    skin_codes = [code for code, item in catalog.ITEMS.items() if item.kind == "skin"]
    collected = dict(db.query(LumiInventory.user_id, func.count(LumiInventory.item_code)).filter(
        LumiInventory.item_code.in_(skin_codes)).group_by(LumiInventory.user_id).all())
    rows = db.query(LumiPet, LumiPetExtra, models.AuthUser.display_name, models.AuthUser.telegram_id)\
        .outerjoin(LumiPetExtra, LumiPetExtra.user_id == LumiPet.user_id)\
        .join(models.AuthUser, models.AuthUser.id == LumiPet.user_id)\
        .filter(LumiPet.exp > 0).order_by(LumiPet.exp.desc()).limit(CANDIDATES).all()
    banned = {chat_id for (chat_id,) in db.query(models.TelegramWalletUser.chat_id).filter(
        models.TelegramWalletUser.is_banned.is_(True))}
    ranked = sorted(
        ({"user_id": pet.user_id, "name": mask(name), "level": rules.level_of(pet.exp),
          "skins": collected.get(pet.user_id, 0), "stage": extra.stage if extra else 1, "skin": pet.skin,
          "skin_name": catalog.skin_name(pet.skin) if pet.skin in catalog.ALL_SKINS else "",
          "rarity": catalog.skin_meta(pet.skin)[1],
          "score": score(pet.exp, collected.get(pet.user_id, 0), extra.bond if extra else 0, extra.stage if extra else 1)}
         for pet, extra, name, telegram_id in rows if telegram_id not in banned),
        key=lambda row: (-row["score"], row["user_id"]))
    mine = next((index for index, row in enumerate(ranked) if row["user_id"] == user_id), None)
    top = []
    for index, row in enumerate(ranked[:BOARD_SIZE]):
        top.append({**{key: value for key, value in row.items() if key != "user_id"}, "rank": index + 1,
                    "me": row["user_id"] == user_id})
    return {"top": top, "my_rank": mine + 1 if mine is not None else None}
