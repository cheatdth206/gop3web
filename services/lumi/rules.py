"""Every number that decides how LUMI lives: rates, rewards, cooldowns, levels.

| Per hour      | Awake | Asleep | From full to empty            |
|---------------|-------|--------|-------------------------------|
| Fullness      | -4.0  | -2.0   | 25 h awake                    |
| Energy        | -3.0  | +12.5  | 33 h awake, full after 8 h asleep |
| Happiness     | -2.5  | -1.0   | 40 h awake                    |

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

LOW = 25 * TICKS   # below this LUMI is hungry, sleepy or lonely
HIGH = 75 * TICKS  # all three above this: full of energy

PET_COOLDOWN = 60
POKE_COOLDOWN = 30
BATHE_COOLDOWN = 4 * 3600
PLAY_COOLDOWN = 5 * 60
SLEEP_MAX_ENERGY = 95 * TICKS  # above this LUMI is not sleepy

PET_REWARD = {"happiness": 3 * TICKS, "exp": 1}
POKE_REWARD = {"happiness": 1 * TICKS, "exp": 0}
BATHE_REWARD = {"happiness": 12 * TICKS, "energy": 6 * TICKS, "exp": 6}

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


def advance(stats: dict, is_sleeping: bool, since: int, until: int) -> Progress:
    """Move the stats from ``since`` to ``until``. A clock that went backwards changes nothing."""
    values = {name: _clamp(int(stats[name])) for name in STATS}
    elapsed = max(0, until - since)
    woke_at = None
    if is_sleeping:
        missing = FULL - values["energy"]
        to_full = -(-missing // ASLEEP["energy"])
        asleep = min(elapsed, to_full)
        values = {name: _clamp(values[name] + ASLEEP[name] * asleep) for name in STATS}
        elapsed -= asleep
        if asleep == to_full:
            is_sleeping = False
            woke_at = since + asleep
    if elapsed and not is_sleeping:
        values = {name: _clamp(values[name] + AWAKE[name] * elapsed) for name in STATS}
    return Progress(values["fullness"], values["energy"], values["happiness"], is_sleeping, woke_at)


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


def mood_of(stats: dict, is_sleeping: bool) -> str:
    """One mood at a time. The first need that applies wins."""
    if is_sleeping:
        return "asleep"
    if stats["fullness"] < LOW:
        return "hungry"
    if stats["energy"] < LOW:
        return "sleepy"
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
