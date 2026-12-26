"""The fight itself: a pure function of two fighters and a seed.

``advance`` plays on until the player has to do something (the ring of the ultimate) or somebody has lost, and
returns what happened as a list of events. It draws every number from the seed, so the same state always gives
the same events: the server stores only the state before a part and can show it again after a lost answer.

The browser gets the events and shows them. The one thing it sends back is when the ring was tapped; the server
grades that tap, and the grade can change an ultimate by at most a third.
"""
from __future__ import annotations

import random

from services.lumi.arsenal import SKILLS, SYSTEMS
from services.lumi.skin_registry import COUNTERS

SPEED_BASE = 1250          # ms between two attacks at speed 100
RAGE_ATTACK, RAGE_HIT, RAGE_SKILL = 13, 7, 8
COUNTER_BONUS = 25
GRADES = {"perfect": 130, "good": 112, "miss": 84}
RING_MS = 1300
ULT_MS = {"blade": 2600, "cannon": 2400, "reaper": 1800, "staff": 2600, "bow": 4000, "aegis": 2400}
IMMORTAL_MS = 3000
DOME_MS = 5000
FRENZY_AT, FRENZY_STEP = 22_000, 12   # from here on every second makes both sides hit this many percent harder
MAX_ACTIONS = 400


def fighter(*, name, skin, weapon, system, element, hp, atk, defence, speed, crit, crit_damage, life=0, reflect=0,
            rage=0, immortal=False, skills=(), boss=False, mount="", stage=1, level=1) -> dict:
    return {"name": name, "skin": skin, "weapon": weapon, "system": system, "element": element, "hp": max(1, int(hp)),
            "atk": max(1, int(atk)), "def": max(0, int(defence)), "spd": max(30, min(260, int(speed))),
            "crit": max(0, min(75, int(crit))), "cdmg": max(120, int(crit_damage)), "life": int(life),
            "reflect": int(reflect), "rage": int(rage), "immortal": bool(immortal), "skills": list(skills)[:3],
            "boss": bool(boss), "mount": mount, "stage": stage, "level": level}


def begin(a: dict, b: dict, seed: int, limit_ms: int) -> dict:
    def fresh(who, delay):
        return {"hp": who.get("left", who["hp"]), "sh": 0, "rg": 0, "at": delay, "cd": {code: 2500 + 1500 * index
                for index, code in enumerate(who["skills"])}, "fx": {}, "imm": 0}

    start = random.Random(f"{seed}:start")
    first, second = (start.randrange(500, 1300) * 100 // who["spd"] for who in (a, b))
    return {"seed": int(seed), "part": 0, "t": 0, "limit": int(limit_ms), "f": [a, b],
            "v": [fresh(a, first), fresh(b, second)], "ring": None, "over": "", "dealt": [0, 0], "grades": []}


def _active(live: dict, name: str, t: int) -> int:
    effect = live["fx"].get(name)
    return effect[1] if effect and effect[0] > t else 0


class _Play:
    def __init__(self, state: dict):
        self.s = state
        self.rng = random.Random(f"{state['seed']}:{state['part']}")
        self.events: list[dict] = []

    # --- Small steps ---

    def event(self, kind: str, side: int, **more) -> dict:
        v = self.s["v"]
        entry = {"t": self.s["t"], "k": kind, "s": side, **more, "hp": [v[0]["hp"], v[1]["hp"]],
                 "sh": [v[0]["sh"], v[1]["sh"]], "rg": [v[0]["rg"], v[1]["rg"]]}
        self.events.append(entry)
        return entry

    def interval(self, side: int) -> int:
        slow = _active(self.s["v"][side], "slow", self.s["t"])
        return SPEED_BASE * 100 * (100 + slow) // (self.s["f"][side]["spd"] * 100)

    def gain(self, side: int, amount: int) -> None:
        live = self.s["v"][side]
        live["rg"] = min(100, live["rg"] + amount * (100 + self.s["f"][side]["rage"]) // 100)

    def heal(self, side: int, amount: int) -> int:
        live, top = self.s["v"][side], self.s["f"][side]["hp"]
        real = max(0, min(int(amount), top - live["hp"]))
        live["hp"] += real
        return real

    def blow(self, side: int, percent: int, *, pierce=0, through_shield=False, crit=0) -> tuple[int, bool]:
        """One hit from ``side``. Returns the damage and whether it was critical."""
        t, me, other = self.s["t"], self.s["f"][side], 1 - side
        foe, live, target = self.s["f"][other], self.s["v"][side], self.s["v"][other]
        attack = me["atk"] * (100 + _active(live, "atk", t)) // 100
        guard = foe["def"] * (100 - min(90, pierce + _active(target, "def", t))) // 100
        amount = attack * attack / (attack + guard) * percent / 100 * self.rng.uniform(0.85, 1.15)
        critical = self.rng.random() * 100 < min(90, me["crit"] + crit)
        if critical:
            amount *= me["cdmg"] / 100
        if COUNTERS.get(me["element"]) == foe["element"]:
            amount *= 1 + COUNTER_BONUS / 100
        if t > FRENZY_AT:  # Two careful fighters must come to an end as well.
            amount *= 1 + FRENZY_STEP * (t - FRENZY_AT) / 100_000
        return self.hurt(other, max(1, int(amount)), through_shield), critical

    def hurt(self, side: int, amount: int, through_shield=False) -> int:
        live, t = self.s["v"][side], self.s["t"]
        if _active(live, "dome", t) or _active(live, "immortal", t):
            return 0
        left = amount
        if live["sh"] and not through_shield:
            used = min(live["sh"], left)
            live["sh"] -= used
            left -= used
        real = min(left, live["hp"])
        live["hp"] -= real
        self.s["dealt"][1 - side] += real
        if live["hp"] <= 0 and self.s["f"][side]["immortal"] and not live["imm"]:
            live["hp"], live["imm"] = 1, 1
            live["fx"]["immortal"] = [t + IMMORTAL_MS, 1]
            self.event("immortal", side)
        return amount

    def volley(self, side: int, percents, **how) -> tuple[list, list]:
        amounts, criticals = [], []
        for percent in percents:
            amount, critical = self.blow(side, percent, **how)
            amounts.append(amount)
            criticals.append(1 if critical else 0)
        return amounts, criticals

    def after_damage(self, side: int, amounts: list, life: int) -> dict:
        """Lifesteal for the attacker, reflection and rage for the one who was hit."""
        total, other, more = sum(amounts), 1 - side, {}
        healed = self.heal(side, total * life // 100) if life and total else 0
        if healed:
            more["heal"] = healed
        reflect = self.s["f"][other]["reflect"]
        if reflect and total and self.s["v"][other]["hp"] > 0:
            back = min(total * reflect // 100, self.s["f"][side]["hp"] // 12)
            if back:
                more["back"] = self.hurt(side, back)
        self.gain(other, RAGE_HIT)
        return more

    # --- Actions ---

    def attack(self, side: int) -> None:
        me, live = self.s["f"][side], self.s["v"][side]
        system = SYSTEMS[me["system"]]
        amounts, criticals = self.volley(side, system.hits, pierce=system.pierce, crit=system.crit,
                                         through_shield=system.code == "cannon")
        more = self.after_damage(side, amounts, me["life"] + system.life)
        if system.slow:
            self.s["v"][1 - side]["fx"]["slow"] = [self.s["t"] + 2000, system.slow]
        if system.shield:
            live["sh"] = min(me["hp"] // 3, live["sh"] + me["atk"] * system.shield // 100)
        self.gain(side, RAGE_ATTACK)
        self.event("hit", side, n=amounts, c=criticals, **more)

    def skill(self, side: int, code: str) -> None:
        skill, me, live, t = SKILLS[code], self.s["f"][side], self.s["v"][side], self.s["t"]
        effect, other = skill.effect, self.s["v"][1 - side]
        amounts, criticals = self.volley(side, skill.hits)
        more = self.after_damage(side, amounts, me["life"] + effect.get("life", 0)) if amounts else {}
        if "heal" in effect:
            more["heal"] = more.get("heal", 0) + self.heal(side, me["hp"] * effect["heal"] // 100)
        if "shield" in effect:
            live["sh"] = min(me["hp"] // 2, live["sh"] + me["hp"] * effect["shield"] // 100)
        if "stun" in effect and not self.s["f"][1 - side]["boss"]:
            other["at"] = max(other["at"], t + effect["stun"])
        for name, target in (("atk", live), ("slow", other), ("def", other)):
            if name in effect:
                target["fx"][name] = [t + effect[name][1], effect[name][0]]
        live["cd"][code] = t + skill.cooldown * 1000
        self.gain(side, RAGE_SKILL + effect.get("rage", 0))
        self.event("skill", side, code=code, n=amounts, c=criticals, **more)

    def ultimate(self, side: int, grade: str) -> None:
        me, live, other = self.s["f"][side], self.s["v"][side], 1 - side
        system, foe, bonus = SYSTEMS[me["system"]], self.s["f"][other], GRADES[grade]
        live["rg"] = 0
        percents = [hit * bonus // 100 for hit in system.ult_hits]
        how = {"pierce": 60 if system.code in ("blade", "cannon") else 20, "crit": 10,
               "through_shield": system.code in ("cannon", "blade")}
        amounts, criticals = self.volley(side, percents, **how)
        if system.code == "reaper":  # Cuts through everything, but a boss is too large to lose a share of itself.
            share = foe["hp"] * 16 // 100 if not foe["boss"] else 0
            amounts.append(self.hurt(other, max(share, me["atk"] * 2) * bonus // 100, True))
            criticals.append(0)
        more = self.after_damage(side, amounts, me["life"] + (25 if system.code == "reaper" else 0))
        if system.code == "staff" and not foe["boss"]:
            self.s["v"][other]["at"] = max(self.s["v"][other]["at"], self.s["t"] + 2200)
        if system.code == "aegis":
            live["fx"]["dome"] = [self.s["t"] + DOME_MS * bonus // 100, 1]
            more["heal"] = more.get("heal", 0) + self.heal(side, me["hp"] * 24 * bonus // 10_000)
        self.event("ult", side, sys=system.code, grade=grade, n=amounts, c=criticals, ms=ULT_MS[system.code], **more)

    # --- The loop ---

    def finished(self) -> bool:
        if self.s["over"]:
            return True
        hp = [live["hp"] for live in self.s["v"]]
        if hp[1] <= 0:
            self.s["over"] = "a"
        elif hp[0] <= 0:
            self.s["over"] = "b"
        return bool(self.s["over"])

    def ring(self) -> None:
        """Ask the player to tap when the closing ring meets the still one."""
        best = 620 + self.rng.randrange(0, 420)
        self.s["ring"] = {"ms": RING_MS, "best": best, "perfect": 70, "good": 190}
        self.event("ring", 0, ring=self.s["ring"])

    def run(self, grade: str | None) -> None:
        state = self.s
        if state["ring"] is not None:
            state["ring"] = None
            chosen = grade if grade in GRADES else "miss"
            state["grades"].append(chosen)
            self.ultimate(0, chosen)
            pause = ULT_MS[state["f"][0]["system"]]
            for live in state["v"]:  # Everybody watches an ultimate; time stands still for the others.
                live["at"] += pause
            state["v"][0]["at"] = max(state["v"][0]["at"], state["t"] + pause + 300)
        for _ in range(MAX_ACTIONS):
            if self.finished():
                break
            side = 0 if state["v"][0]["at"] <= state["v"][1]["at"] else 1
            live = state["v"][side]
            if live["at"] >= state["limit"]:
                state["t"], state["over"] = state["limit"], "time"
                break
            state["t"] = max(state["t"], live["at"])
            if live["rg"] >= 100:
                if side == 0:
                    self.ring()
                    break
                self.ultimate(side, "good")
                pause = ULT_MS[state["f"][side]["system"]]
                state["v"][0]["at"] += pause
                live["at"] = state["t"] + pause + 300
                continue
            ready = next((code for code in state["f"][side]["skills"] if live["cd"].get(code, 0) <= state["t"]
                          and not self.useless(side, code)), None)
            if ready:
                self.skill(side, ready)
            else:
                self.attack(side)
            live["at"] = max(live["at"], state["t"]) + self.interval(side)
        else:
            state["over"] = "time"
        if state["over"]:
            self.event("end", {"a": 0, "b": 1}.get(state["over"], -1), over=state["over"])

    def useless(self, side: int, code: str) -> bool:
        """A healing skill waits until there is something to heal."""
        live, top = self.s["v"][side], self.s["f"][side]["hp"]
        return SKILLS[code].effect.get("heal", 0) > 0 and live["hp"] * 100 > top * 82


def copy_state(state: dict) -> dict:
    return {**state, "v": [{**live, "cd": dict(live["cd"]), "fx": {k: list(e) for k, e in live["fx"].items()}}
                           for live in state["v"]],
            "ring": dict(state["ring"]) if state["ring"] else None, "dealt": list(state["dealt"]),
            "grades": list(state["grades"])}


def advance(state: dict, grade: str | None = None) -> tuple[dict, list[dict]]:
    """The state after the next part and its events. ``state`` itself is left alone."""
    play = _Play(copy_state(state))
    play.s["part"] = state["part"] + 1
    play.run(grade)
    return play.s, play.events


def duration(before: dict, after: dict, events: list[dict]) -> int:
    """Milliseconds the browser needs to show a part at normal speed."""
    tail = sum(event.get("ms", 0) for event in events[-2:] if event["k"] == "ult")
    return max(0, after["t"] - before["t"]) + tail


def grade_of(ring: dict | None, tap) -> str:
    """How well the ring was met. Anything that is not a time on the ring is a miss."""
    if ring is None or isinstance(tap, bool) or not isinstance(tap, (int, float)) or not 0 <= tap <= ring["ms"]:
        return "miss"
    off = abs(tap - ring["best"])
    return "perfect" if off <= ring["perfect"] else "good" if off <= ring["good"] else "miss"


def play_out(state: dict, grade: str = "good") -> dict:
    """The whole fight at once, for tests, simulations and fights nobody watches."""
    while not state["over"]:
        state, _ = advance(state, grade)
    return state
