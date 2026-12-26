"""Every number that decides how LUMI lives: rates, rewards, cooldowns, levels.

| Per hour      | Awake | Asleep | From full to empty            |
|---------------|-------|--------|-------------------------------|
| Fullness      | -4.0  | -2.0   | 25 h awake                    |
| Energy        | -3.0  | +12.5  | 33 h awake, full after 8 h asleep |
| Happiness     | -2.5  | -1.0   | 40 h awake                    |
| Cleanliness   | -2.0  | -2.0   | 50 h                          |

Cleanliness lives apart from the other three (``lumi_pet_extra``) and has its own clock. Skins, the room and
upgrades can slow a decay, never speed it up or stop it (see ``services.lumi.perks``).

- Stats stay within 0-100 and stop at 0: LUMI gets hungry, never sick, and EXP is never lost.
- LUMI wakes by itself at the moment energy is full. The rest of the absence counts as awake.
- 1 displayed point is 36,000 ticks, so a rate with one decimal is a whole number of ticks per second.
  Opening the app a thousand times gives the same result as opening it once.
- Displayed values are rounded down, except that anything above 0 shows at least 1.
"""
from __future__ import annotations

from dataclasses import dataclass

TICKS = 36_000
FULL = 100 * TICKS
STATS = ("fullness", "energy", "happiness")

# Tenths of a point per hour, which is also ticks per second.
AWAKE = {"fullness": -40, "energy": -30, "happiness": -25}
ASLEEP = {"fullness": -20, "energy": 125, "happiness": -10}

START = {"fullness": 70 * TICKS, "energy": 80 * TICKS, "happiness": 70 * TICKS}

CLEAN_START = 80 * TICKS
CLEAN_RATE = -20
MAX_SLOW = 60  # percent: however much is stacked, a stat still falls

LOW = 25 * TICKS   # below this LUMI is hungry, sleepy or lonely
HIGH = 75 * TICKS  # all three above this: full of energy

PET_COOLDOWN = 60
POKE_COOLDOWN = 30
BATHE_COOLDOWN = 4 * 3600
PLAY_COOLDOWN = 5 * 60
SLEEP_MAX_ENERGY = 95 * TICKS  # above this LUMI is not sleepy

PET_REWARD = {"happiness": 3 * TICKS, "exp": 1}
POKE_REWARD = {"happiness": 1 * TICKS, "exp": 0}
BATHE_REWARD = {"happiness": 12 * TICKS, "energy": 6 * TICKS, "exp": 6, "cleanliness": 40 * TICKS}
GROOM_COOLDOWN = 30 * 60
TRAIN_COOLDOWN = 2 * 60

PLAY_MIN_ENERGY = 15 * TICKS
PLAY_ENERGY_COST = 10 * TICKS
PLAY_TARGETS = 12
PLAY_SECONDS = 25        # shown to the player
PLAY_GRACE_SECONDS = 20  # intro and network delay
PLAY_MIN_SECONDS = 4     # nobody taps twelve satellites faster
PLAY_REWARD = {"happiness": 15 * TICKS, "exp": 15}

MAX_LEVEL = 60
TITLES = (
    (1, "Mầm Sao Nhỏ"),
    (3, "Sao Tập Sự"),
    (5, "Sao Tinh Nghịch"),
    (8, "Sao Hộ Mệnh"),
    (12, "Tinh Linh 4D"),
    (18, "Hiệp Sĩ Tesseract"),
    (25, "Chúa Tể Quỹ Đạo"),
    (40, "Huyền Thoại DTHub"),
)


@dataclass(frozen=True)
class Progress:
    fullness: int
    energy: int
    happiness: int
    is_sleeping: bool
    woke_at: int | None  # set when LUMI woke by itself inside this span


def _clamp(value: int) -> int:
    return max(0, min(FULL, value))


def slowed(rate: int, percent: int, pace: int = 100) -> int:
    """A falling rate made slower by ``percent``. Rising rates (sleep) are left alone. ``pace`` is how fast staff
    let time run, in percent."""
    if rate >= 0:
        return rate
    percent = max(0, min(MAX_SLOW, int(percent)))
    return -max(1, -rate * (100 - percent) * int(pace) // 10_000)


def advance(stats: dict, is_sleeping: bool, since: int, until: int, slow: dict | None = None) -> Progress:
    """Move the stats from ``since`` to ``until``. A clock that went backwards changes nothing."""
    slow = slow or {}
    pace = slow.get("pace", 100)
    awake = {name: slowed(rate, slow.get(name, 0), pace) for name, rate in AWAKE.items()}
    resting = {name: slowed(rate, slow.get(name, 0), pace) for name, rate in ASLEEP.items()}
    values = {name: _clamp(int(stats[name])) for name in STATS}
    elapsed = max(0, until - since)
    woke_at = None
    if is_sleeping:
        missing = FULL - values["energy"]
        to_full = -(-missing // resting["energy"])
        asleep = min(elapsed, to_full)
        values = {name: _clamp(values[name] + resting[name] * asleep) for name in STATS}
        elapsed -= asleep
        if asleep == to_full:
            is_sleeping = False
            woke_at = since + asleep
    if elapsed and not is_sleeping:
        values = {name: _clamp(values[name] + awake[name] * elapsed) for name in STATS}
    return Progress(values["fullness"], values["energy"], values["happiness"], is_sleeping, woke_at)


def decayed(cleanliness: int, since: int, until: int, slow: int = 0, pace: int = 100) -> int:
    return _clamp(int(cleanliness) + slowed(CLEAN_RATE, slow, pace) * max(0, until - since))


def shown(ticks: int) -> int:
    return 0 if ticks <= 0 else max(1, min(100, ticks // TICKS))


def add(ticks: int, delta: int) -> int:
    return _clamp(ticks + delta)


def exp_for_level(level: int) -> int:
    """Total EXP at which ``level`` starts: 0, 50, 150, 300, 500, ..."""
    return 25 * (level - 1) * level


def level_of(exp: int) -> int:
    level = 1
    while level < MAX_LEVEL and exp >= exp_for_level(level + 1):
        level += 1
    return level


def title_of(level: int) -> str:
    return next(name for start, name in reversed(TITLES) if level >= start)


def level_info(exp: int) -> dict:
    level = level_of(exp)
    start = exp_for_level(level)
    end = exp_for_level(level + 1) if level < MAX_LEVEL else exp
    return {"level": level, "title": title_of(level), "exp": exp,
            "exp_in_level": exp - start, "exp_to_next": max(0, end - start), "max_level": level >= MAX_LEVEL}


def mood_of(stats: dict, is_sleeping: bool, cleanliness: int = FULL) -> str:
    """One mood at a time. The first need that applies wins."""
    if is_sleeping:
        return "asleep"
    if stats["fullness"] < LOW:
        return "hungry"
    if stats["energy"] < LOW:
        return "sleepy"
    if cleanliness < LOW:
        return "dirty"
    if stats["happiness"] < LOW:
        return "lonely"
    if all(stats[name] >= HIGH for name in STATS):
        return "energetic"
    return "calm"


def play_reward(hits: int) -> dict:
    hits = max(0, min(PLAY_TARGETS, hits))
    return {"happiness": PLAY_REWARD["happiness"] * hits // PLAY_TARGETS,
            "exp": PLAY_REWARD["exp"] * hits // PLAY_TARGETS}


def order_points(eligible_vnd: int, rate: int) -> int:
    """floor(eligible VND / 1,000) x rate, for one order."""
    return max(0, int(eligible_vnd)) // 1000 * max(0, int(rate))


# --- Growing up -------------------------------------------------------------------------------------------

STAGES = (  # stage, name, level, bond, skins owned, points
    (1, "Mầm Sao Mochi", 1, 0, 0, 0),
    (2, "Chiến Binh Bento", 5, 30, 0, 60),
    (3, "Hộ Vệ Locket Gold", 10, 100, 0, 200),
    (4, "Sứ Giả Tesseract 4D", 20, 300, 5, 500),
    (5, "Đế Vương Thần Thoại DTH", 35, 700, 15, 1200),
)

ROOMS = (  # level, name, points to reach it, expedition slots
    (1, "Tổ Sao", 0, 1),
    (2, "Phòng Tinh Vân", 80, 1),
    (3, "Biệt Thự Ngân Hà", 200, 2),
    (4, "Cung Điện Thiên Hà", 450, 2),
    (5, "Thiên Đường Tesseract", 900, 3),
)

UPGRADES = {  # code: name, what it does, perk kind, percent per level
    "appetite": ("Dạ Dày Sao", "Chậm đói hơn", "fullness", 4),
    "stamina": ("Lõi Năng Lượng", "Chậm mệt hơn", "energy", 4),
    "heart": ("Trái Tim Ấm", "Vui lâu hơn", "happiness", 4),
    "shine": ("Lớp Sáng Bóng", "Sạch lâu hơn", "cleanliness", 4),
    "talent": ("Khéo Léo", "Thêm EXP từ mọi việc chăm", "exp", 3),
}
UPGRADE_COSTS = (30, 60, 120, 220, 360)  # to level 1, 2, 3, 4, 5
