"""What a pet is good at: the sum of its skin, its evolution stage, its room and its upgrades.

Pure functions. Decay percents ("fullness", "energy", "happiness", "cleanliness") slow that stat down; "exp",
"quest" and "loot" add to what is earned; "daily_exp" is EXP paid on the first visit of a day.
"""
from __future__ import annotations

import json

from services.lumi import catalog, rules

KINDS = ("exp", "fullness", "energy", "happiness", "cleanliness", "quest", "loot", "daily_exp")
LABELS = {
    "exp": "+{}% EXP chăm sóc", "fullness": "Chậm đói {}%", "energy": "Chậm mệt {}%", "happiness": "Vui lâu {}%",
    "cleanliness": "Sạch lâu {}%", "quest": "+{}% điểm nhiệm vụ", "loot": "+{}% quà thám hiểm",
    "daily_exp": "+{} EXP mỗi ngày",
}
STAGE_PERKS = {
    1: (),
    2: (("exp", 5),),
    3: (("fullness", 8), ("energy", 8), ("happiness", 8), ("cleanliness", 8)),
    4: (("quest", 15), ("loot", 15)),
    5: (("exp", 15), ("daily_exp", 20)),
}


def label(kind: str, value: int) -> str:
    return LABELS[kind].format(value)


def read_json(text) -> dict:
    try:
        data = json.loads(text or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def of(skin: str, stage: int = 1, room: int = 1, upgrades: dict | None = None) -> dict:
    """Every active perk as kind -> total. Evolution perks stay once earned."""
    total = dict.fromkeys(KINDS, 0)
    perk = catalog.skin_meta(skin)[2]
    if perk:
        total[perk[0]] += perk[1]
    for level in range(2, int(stage) + 1):
        for kind, value in STAGE_PERKS.get(level, ()):
            total[kind] += value
    extra_rooms = max(0, int(room) - 1)
    total["exp"] += 2 * extra_rooms
    for kind in ("fullness", "energy", "happiness", "cleanliness"):
        total[kind] += 2 * extra_rooms
    for code, level in (upgrades or {}).items():
        if code in rules.UPGRADES:
            _name, _text, kind, step = rules.UPGRADES[code]
            total[kind] += step * max(0, min(len(rules.UPGRADE_COSTS), int(level)))
    return total


def of_pet(pet, extra) -> dict:
    if extra is None:
        return of(pet.skin)
    return of(pet.skin, extra.stage, extra.room, read_json(extra.upgrades))


def at_pace(bonus: dict, conf: dict) -> dict:
    """The perks together with how fast staff let the stats fall."""
    return {**bonus, "pace": conf["game"]["decay_pct"]}


def active_buffs(extra, now: int) -> dict:
    """Temporary effects that have not ended: {"exp": {...}, "mood": {...}}."""
    if extra is None:
        return {}
    return {name: value for name, value in read_json(extra.buffs).items()
            if isinstance(value, dict) and int(value.get("until") or 0) > now}


def exp_gain(amount: int, pet, extra, now: int) -> int:
    """``amount`` EXP after perks and a running EXP buff, rounded to the nearest whole point."""
    if amount <= 0:
        return 0
    percent = of_pet(pet, extra)["exp"] + int(active_buffs(extra, now).get("exp", {}).get("pct") or 0)
    return (amount * (100 + percent) + 50) // 100
