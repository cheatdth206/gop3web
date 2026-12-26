"""Star rhythm: watch the pads light up, then repeat the order. It builds the bond with the pet.

The server draws the order and scores the answer; a lesson is paid once. The order is shown on screen, so a
script could copy it: rewards are therefore small and capped per day.
"""
from __future__ import annotations

import secrets

from sqlalchemy import update

from models_lumi import LumiTraining
from services.lumi import clock, counters, pets, points, rules, settings as lumi_settings

PADS = 4
BASE_LENGTH, MAX_LENGTH = 4, 7
SHOW_MS = 620                  # per step, told to the client
GRACE_SECONDS = 90
ENERGY_COST = 8 * rules.TICKS
REWARDED_PER_DAY = 5           # lessons with bond and EXP
POINT_WINS_PER_DAY = 3         # perfect lessons that also pay points
WIN_POINTS = 2


def _today(db, user_id: str, now: int, metric: str) -> int:
    day = counters.day_key(now)
    return counters.read(db, user_id, [day]).get((day, metric), 0)


def status(db, user_id: str) -> dict:
    now = clock.now()
    return {"rewarded_left": max(0, REWARDED_PER_DAY - _today(db, user_id, now, "train")),
            "point_wins_left": max(0, POINT_WINS_PER_DAY - _today(db, user_id, now, "train_win")),
            "win_points": WIN_POINTS if lumi_settings.points_enabled() else 0, "pads": PADS}


def start(user_id: str, op_key: str) -> dict:
    def change(db, pet, conf, now):
        pets._need_awake(pet, "huấn luyện")
        if pet.energy < ENERGY_COST:
            raise pets.ActionError("too_tired", "LUMI mệt rồi, cho bé ngủ một giấc đã nhé.")
        pets._cooldown(pet, "train", now, "LUMI đang nghỉ giữa giờ. Chờ một chút nhé.")
        db.execute(update(LumiTraining).where(LumiTraining.user_id == user_id, LumiTraining.status == "open")
                   .values(status="void", finished_at=now).execution_options(synchronize_session=False))
        length = min(MAX_LENGTH, BASE_LENGTH + _today(db, user_id, now, "train_win"))
        sequence = [secrets.randbelow(PADS) for _ in range(length)]
        row = LumiTraining(id=secrets.token_hex(16), user_id=user_id, started_at=now,
                           sequence="".join(map(str, sequence)))
        db.add(row)
        db.flush()
        return {"lesson": {"id": row.id, "sequence": sequence, "show_ms": SHOW_MS}}

    return pets.act(user_id, "train_start", op_key, {}, change)


def finish(user_id: str, op_key: str, lesson_id, taps) -> dict:
    if not isinstance(lesson_id, str) or not isinstance(taps, list) or len(taps) > MAX_LENGTH or any(
            isinstance(tap, bool) or tap not in range(PADS) for tap in taps):
        raise pets.ActionError("bad_action", "Kết quả huấn luyện không hợp lệ.", 400)

    def change(db, pet, conf, now):
        lesson = db.query(LumiTraining).filter(LumiTraining.id == lesson_id, LumiTraining.user_id == user_id).first()
        if lesson is None:
            raise pets.ActionError("unknown_lesson", "Không tìm thấy buổi tập này.", 404)
        score = 0
        for target, tap in zip(lesson.sequence, taps):
            if int(target) != tap:
                break
            score += 1
        length = len(lesson.sequence)
        elapsed = now - lesson.started_at
        # Watching the whole order takes time: an answer that fast did not watch it.
        if elapsed > GRACE_SECONDS or (score == length and elapsed < length * SHOW_MS // 1000):
            raise pets.ActionError("lesson_expired", "Buổi tập đã hết giờ. Tập lại buổi mới nhé.")
        claimed = db.execute(
            update(LumiTraining).where(LumiTraining.id == lesson_id, LumiTraining.status == "open")
            .values(status="done", score=score, finished_at=now).execution_options(synchronize_session=False)
        ).rowcount
        if claimed != 1:
            raise pets.ActionError("lesson_claimed", "Buổi tập này đã chấm rồi.")
        pets._need_awake(pet, "huấn luyện")
        perfect = score == length
        rewarded = _today(db, user_id, now, "train") < REWARDED_PER_DAY
        gains = {"energy": -ENERGY_COST}
        if rewarded:
            gains.update(bond=score + (2 if perfect else 0), exp=2 * score, happiness=2 * score * rules.TICKS)
        pets._reward(db, pet, gains, now)
        earned = 0
        wins = _today(db, user_id, now, "train_win")
        if perfect and wins < POINT_WINS_PER_DAY and lumi_settings.points_enabled():
            earned = WIN_POINTS
            points.post(db, user_id, earned, kind="training", source="training", biz_key=f"train:{lesson_id}",
                        ref=lesson_id[:32], note="Huấn luyện hoàn hảo")
        pets._mark(pet, "train", now)
        counters.bump(db, user_id, "train", now)
        if perfect:
            counters.bump(db, user_id, "train_win", now)
        return {"score": score, "total": length, "perfect": perfect, "earned": earned, "rewarded": rewarded}

    return pets.act(user_id, "train_finish", op_key, {"lesson": lesson_id, "taps": taps}, change)
