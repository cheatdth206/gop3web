"""The daily AI quiz: at most five questions per account and Vietnam day, enforced by the database.

    next     returns the open question, or reserves the next one (a bank question) under the pet's row lock;
             ``uq_lumi_quiz_user_day_seq`` and ``ck_lumi_quiz_seq`` keep the limit even if the lock failed
    write    with AI on, the provider writes a new question outside any transaction; it replaces the reserved
             one only while nobody has seen it. Anything wrong with the answer keeps the bank question
    answer   a conditional UPDATE, so a question is scored once; a resend gets the same result back

The right answer never leaves the server before the question is answered.
"""
from __future__ import annotations

import json
import logging
import random
import re
import secrets

from sqlalchemy import update

from models_lumi import LumiQuizAttempt
from services.lumi import ai_client, care, clock, counters, health, pets, points, quiz_bank, settings as lumi_settings

logger = logging.getLogger("dth.lumi.quiz")

MAX_PER_DAY = 5
PREPARE_SECONDS = 20  # longer than a provider call: after that the reserved bank question is shown
RECENT = 40           # bank questions this account saw last are not asked again
AI_TIMEOUT = 7.0

SCHEMA = {
    "type": "object",
    "properties": {
        "question": {"type": "string"},
        "options": {"type": "array", "items": {"type": "string"}},
        "answer": {"type": "integer"},
        "explain": {"type": "string"},
        "topic": {"type": "string"},
    },
    "required": ["question", "options", "answer", "explain", "topic"],
}
SYSTEM_PROMPT = (
    "Bạn soạn một câu đố trắc nghiệm tiếng Việt cho trò chơi thú cưng ảo. Câu hỏi phổ thông, đúng sự thật, "
    "có đúng một đáp án đúng, không về chính trị, tôn giáo, người lớn, bạo lực hay người còn sống cụ thể. "
    "Không đưa liên kết. Chỉ trả về một JSON: "
    '{"question": "...", "options": ["A", "B", "C", "D"], "answer": 0, "explain": "giải thích ngắn", '
    '"topic": "chủ đề"} trong đó answer là vị trí (0-3) của đáp án đúng.'
)


def limit_of(conf: dict) -> int:
    return max(1, min(MAX_PER_DAY, int(conf["quiz"]["per_day"])))


def _rows_today(db, user_id: str, day: str) -> list[LumiQuizAttempt]:
    return db.query(LumiQuizAttempt).filter(LumiQuizAttempt.user_id == user_id, LumiQuizAttempt.day == day)\
        .order_by(LumiQuizAttempt.seq).populate_existing().all()


def public(row: LumiQuizAttempt) -> dict:
    """What the browser may see. The answer only after it was given."""
    view = {"id": row.id, "seq": row.seq, "topic": row.topic, "question": row.question,
            "options": json.loads(row.options), "source": row.source, "chosen": row.chosen}
    if row.chosen is not None:
        view.update(correct=bool(row.correct), answer=row.answer, explain=row.explain, points=row.points)
    return view


def status(db, user_id: str, conf: dict) -> dict:
    day = clock.vn_day()
    rows = _rows_today(db, user_id, day)
    answered = [row for row in rows if row.chosen is not None]
    open_row = next((row for row in rows if row.chosen is None and row.ready), None)
    return {"enabled": bool(conf["quiz"]["enabled"]), "limit": limit_of(conf), "used": len(rows),
            "answered": len(answered), "correct": sum(1 for row in answered if row.correct),
            "points": sum(row.points for row in answered), "open": public(open_row) if open_row else None,
            "history": [public(row) for row in answered], "reset_at": clock.vn_midnight_after(),
            "reward": conf["quiz"]["points"], "perfect_bonus": conf["quiz"]["perfect_bonus"]}


def _bank_pick(db, user_id: str) -> dict:
    seen = [ref for (ref,) in db.query(LumiQuizAttempt.ref).filter(
        LumiQuizAttempt.user_id == user_id, LumiQuizAttempt.ref != "").order_by(
        LumiQuizAttempt.id.desc()).limit(RECENT)]
    fresh = [entry for entry in quiz_bank.BANK if entry[0] not in seen] or list(quiz_bank.BANK)
    ref, topic, question, right, *wrong, explain = secrets.choice(fresh)
    options = [right, *wrong]
    random.SystemRandom().shuffle(options)
    return {"ref": ref, "topic": topic, "question": question, "options": json.dumps(options, ensure_ascii=False),
            "answer": options.index(right), "explain": explain}


def _ai_token(db, conf: dict) -> str:
    """The token when the AI may be asked for a question, else empty."""
    ai = conf["ai"]
    if not (conf["quiz"]["use_ai"] and ai["enabled"] and ai["model"]):
        return ""
    try:
        token = lumi_settings.token_for(db, ai)
    except lumi_settings.SettingsError:
        return ""
    return token if token and health.ai_may_call(db) else ""


def _reserve(user_id: str) -> dict:
    def work(db):
        pets._locked(db, user_id)
        conf = lumi_settings.load(db)
        if not conf["quiz"]["enabled"]:
            raise pets.ActionError("quiz_off", "Quiz đang tạm nghỉ. Bạn quay lại sau nhé.", 409)
        now, day = clock.now(), clock.vn_day()
        rows = _rows_today(db, user_id, day)
        waiting = next((row for row in rows if row.chosen is None), None)
        if waiting is not None:
            if not waiting.ready:
                if now - waiting.created_at < PREPARE_SECONDS:
                    raise pets.ActionError("preparing", "Đang soạn câu hỏi, chờ một chút nhé.", 409, wait=2)
                waiting.ready = True  # Whoever was writing it is gone: the reserved question stands.
            return {"row_id": waiting.id, "token": "", "conf": conf}
        limit = limit_of(conf)
        if len(rows) >= limit:
            raise pets.ActionError("quiz_limit", f"Hôm nay bạn đã làm đủ {limit} câu. Mai có câu mới nhé.", 429,
                                   wait=clock.vn_midnight_after(now) - now)
        token = _ai_token(db, conf)
        row = LumiQuizAttempt(user_id=user_id, day=day, seq=(rows[-1].seq + 1) if rows else 1, ready=not token,
                              source="bank", points=0, created_at=now, **_bank_pick(db, user_id))
        db.add(row)
        db.flush()
        return {"row_id": row.id, "token": token, "conf": conf}

    return points.run(work)


def _clean_text(value, low: int, high: int) -> str:
    if not isinstance(value, str):
        raise ai_client.AIError("bad_format", 200)
    text = "".join(ch for ch in value if ch.isprintable()).strip()
    if not low <= len(text) <= high or re.search(r"https?://|www\.", text, re.I):
        raise ai_client.AIError("bad_format", 200)
    return text


def parse_question(data: dict) -> dict:
    """Accept only one clear question with four different options and the place of the right one."""
    options = data.get("options")
    if not isinstance(options, list) or len(options) != 4:
        raise ai_client.AIError("bad_format", 200)
    options = [_clean_text(option, 1, 100) for option in options]
    if len({option.casefold() for option in options}) != 4:
        raise ai_client.AIError("bad_format", 200)
    answer = data.get("answer")
    if isinstance(answer, bool) or not isinstance(answer, int) or not 0 <= answer <= 3:
        raise ai_client.AIError("bad_format", 200)
    return {"question": _clean_text(data.get("question"), 8, 300), "options": json.dumps(options, ensure_ascii=False),
            "answer": answer, "explain": _clean_text(data.get("explain"), 1, 500),
            "topic": _clean_text(data.get("topic") or "Kiến thức", 1, 40)}


def _write_with_ai(row_id: int, conf: dict, token: str) -> None:
    """Outside any transaction. The reserved bank question stays when anything goes wrong."""
    from services.lumi.chat import _measure

    values, code, latency = {}, "", None
    try:
        topic = secrets.choice(quiz_bank.TOPICS)
        data, latency = ai_client.ask_json(
            conf["ai"], token, SYSTEM_PROMPT,
            [{"role": "user", "content": f"Chủ đề: {topic}. Soạn một câu mới, số ngẫu nhiên {secrets.randbelow(10_000)}."}],
            SCHEMA, timeout=AI_TIMEOUT)
        values = {**parse_question(data), "source": "ai", "ref": ""}
    except ai_client.AIError as exc:
        logger.warning("lumi_quiz_ai_failed code=%s status=%s", exc.code, exc.status)
        code = exc.code
    except Exception:
        logger.exception("lumi_quiz_ai_unexpected")
        code = "network"

    def work(db):
        db.execute(update(LumiQuizAttempt).where(
            LumiQuizAttempt.id == row_id, LumiQuizAttempt.ready.is_(False), LumiQuizAttempt.chosen.is_(None),
        ).values(ready=True, **values).execution_options(synchronize_session=False))

    points.run(work)
    _measure(code, latency)


def next_question(user_id: str) -> dict:
    turn = _reserve(user_id)
    if turn["token"]:
        _write_with_ai(turn["row_id"], turn["conf"], turn["token"])
    with lumi_settings.new_session() as db:
        row = db.get(LumiQuizAttempt, turn["row_id"])
        return {"ok": True, "attempt": public(row), "quiz": status(db, user_id, lumi_settings.load(db))}


def answer(user_id: str, attempt_id, choice) -> dict:
    if isinstance(attempt_id, bool) or not isinstance(attempt_id, int):
        raise pets.ActionError("bad_action", "Câu hỏi không hợp lệ.", 400)
    if isinstance(choice, bool) or not isinstance(choice, int) or not 0 <= choice <= 3:
        raise pets.ActionError("bad_action", "Chọn một trong bốn đáp án nhé.", 400)

    def work(db):
        pet = pets._locked(db, user_id)
        row = db.query(LumiQuizAttempt).filter(LumiQuizAttempt.id == attempt_id,
                                               LumiQuizAttempt.user_id == user_id).populate_existing().first()
        if row is None or not row.ready:
            raise pets.ActionError("unknown_question", "Không tìm thấy câu hỏi này.", 404)
        conf = lumi_settings.load(db)
        replayed = row.chosen is not None
        if not replayed:
            now = clock.now()
            if row.day != clock.vn_day(now):
                raise pets.ActionError("question_expired", "Câu hỏi của hôm qua đã hết hạn. Lấy câu mới nhé.")
            correct = choice == row.answer
            changed = db.execute(update(LumiQuizAttempt).where(
                LumiQuizAttempt.id == row.id, LumiQuizAttempt.chosen.is_(None),
            ).values(chosen=choice, correct=correct, answered_at=now)
                .execution_options(synchronize_session=False)).rowcount
            if changed != 1:
                raise points.Retry()
            db.refresh(row)
            _reward(db, pet, row, conf, now)
        db.flush()
        db.refresh(pet)
        return {"ok": True, "replayed": replayed, "attempt": public(row), "quiz": status(db, user_id, conf),
                "state": pets.snapshot(db, pet, conf)}

    return points.run(work)


def _reward(db, pet, row: LumiQuizAttempt, conf: dict, now: int) -> None:
    extra = care.ensure_extra(db, pet.user_id, now)
    counters.bump(db, pet.user_id, "quiz", now)
    pet.last_interacted_at = now
    if not row.correct:
        return
    counters.bump(db, pet.user_id, "quiz_correct", now)
    pets._reward(db, pet, {"exp": 2}, now)
    care.add_bond(extra, 1)
    if not lumi_settings.points_enabled():
        return
    earned = conf["quiz"]["points"]
    if earned:
        points.post(db, pet.user_id, earned, kind="quiz", source="quiz",
                    biz_key=f"quiz:{pet.user_id}:{row.day}:{row.seq}", ref=str(row.id), note="Trả lời đúng quiz")
    rows = _rows_today(db, pet.user_id, row.day)
    bonus = conf["quiz"]["perfect_bonus"]
    if bonus and len(rows) == limit_of(conf) and all(item.correct for item in rows):
        points.post(db, pet.user_id, bonus, kind="quiz", source="quiz",
                    biz_key=f"quiz:{pet.user_id}:{row.day}:perfect", note="Đúng tất cả câu trong ngày")
        earned += bonus
    db.execute(update(LumiQuizAttempt).where(LumiQuizAttempt.id == row.id).values(points=earned)
               .execution_options(synchronize_session=False))
    db.refresh(row)
