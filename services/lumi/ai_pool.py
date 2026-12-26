"""The tokens of the pet AI: the main one and its backups, tried in order inside one customer request.

A token that is refused, empty or unreachable rests for a while and the next one answers, so the customer notices
nothing. Staff are told when the main token stops working and when no token is left. Every token is stored encrypted
together with the only address it may be sent to; nothing here returns or logs one.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError

from models_lumi import LumiAiKey, LumiAiUsage
from services.lumi import ai_client, clock, health, points, settings as lumi_settings

logger = logging.getLogger("dth.lumi.ai_pool")

MAX_KEYS = 8
TOTAL_SECONDS = 11.0      # a web request may last fifteen
LEAST_SECONDS = 2.5       # not worth starting a call with less
REST = {"auth": 3600, "quota": 1800, "rate_limited": 60, "blocked_destination": 3600, "bad_request": 600, "redirect": 3600}
REST_DEFAULT = 45
ALL_DOWN = "ai_pool"      # health component for "no token left"


@dataclass(frozen=True)
class Candidate:
    key_id: int           # 0: the main token
    label: str
    ai: dict
    token: str


def _ai_of(row: LumiAiKey, ai: dict) -> dict:
    return {**ai, "provider": row.provider, "protocol": row.protocol, "base_url": row.base_url, "model": row.model}


def candidates(db, ai: dict) -> tuple[list[Candidate], str]:
    """The tokens that may be tried now, and why there is none."""
    found, reason = [], "no_token"
    try:
        token = lumi_settings.token_for(db, ai) if ai["model"] else ""
    except lumi_settings.SettingsError:
        token = ""
    if token:
        if health.ai_may_call(db):
            found.append(Candidate(0, "Token chính", ai, token))
        else:
            reason = "paused"
    for row in db.query(LumiAiKey).filter(LumiAiKey.enabled.is_(True)).order_by(LumiAiKey.position, LumiAiKey.id):
        if row.cooldown_until > clock.now():
            reason = "paused"
            continue
        try:
            secret = lumi_settings.unseal(row.secret)
        except lumi_settings.SettingsError:
            continue
        own = _ai_of(row, ai)
        if secret["destination"] == lumi_settings.destination(own):
            found.append(Candidate(row.id, row.label or f"Token dự phòng {row.id}", own, secret["token"]))
    return found, "" if found else reason


def call(pool: list[Candidate], ask):
    """``ask(ai, token, timeout)`` with one token after another. Returns its answer or raises the last ``AIError``.

    ``ask`` returns ``(answer, latency_ms, (tokens_in, tokens_out))``.
    """
    started, last = time.monotonic(), ai_client.AIError("no_token")
    for index, candidate in enumerate(pool):
        left = TOTAL_SECONDS - (time.monotonic() - started)
        if index and left < LEAST_SECONDS:
            break
        code, latency, tokens = "", None, (0, 0)
        try:
            answer, latency, tokens = ask(candidate.ai, candidate.token, min(ai_client.TIMEOUT_SECONDS, left))
        except ai_client.AIError as exc:
            logger.warning("lumi_ai_failed key=%s code=%s status=%s", candidate.key_id, exc.code, exc.status)
            code, last = exc.code, exc
        except Exception:
            logger.exception("lumi_ai_unexpected key=%s", candidate.key_id)
            code, last = "network", ai_client.AIError("network")
        _measure(candidate, code, latency, tokens, more=index + 1 < len(pool))
        if not code:
            return answer
    _measure_all_down(last.code)
    raise last


def _measure(candidate: Candidate, code: str, latency, tokens, *, more: bool) -> None:
    """Bookkeeping: a problem here must not take the customer's answer away."""
    try:
        points.run(lambda db: _count(db, candidate.key_id, bool(code), tokens))
        if candidate.key_id == 0:
            event = health.record(health.AI, code, latency)
            if event:
                health.alert_staff(event, code, backup=more)
            return
        now = clock.now()
        values = ({"cooldown_until": now + REST.get(code, REST_DEFAULT), "last_error_at": now, "last_code": code} if code
                  else {"cooldown_until": 0, "last_ok_at": now, "last_code": "", "latency_ms": latency})
        points.run(lambda db: db.query(LumiAiKey).filter(LumiAiKey.id == candidate.key_id).update(
            values, synchronize_session=False))
        if not code:
            health.record(ALL_DOWN)
    except Exception:
        logger.exception("lumi_ai_bookkeeping_failed")


def _measure_all_down(code: str) -> None:
    try:
        with lumi_settings.new_session() as db:
            if not db.query(LumiAiKey.id).filter(LumiAiKey.enabled.is_(True)).first():
                return  # Without backups the alert of the main token already says it all.
        if health.record(ALL_DOWN, code) == "failed":
            health.alert_staff("all_down", code)
    except Exception:
        logger.exception("lumi_ai_bookkeeping_failed")


def _count(db, key_id: int, failed: bool, tokens: tuple) -> None:
    row, day = LumiAiUsage, clock.vn_day()
    values = {"calls": row.calls + 1, "failed": row.failed + int(failed), "tokens_in": row.tokens_in + tokens[0],
              "tokens_out": row.tokens_out + tokens[1]}
    change = update(row).where(row.day == day, row.key_id == key_id).values(**values).execution_options(
        synchronize_session=False)
    if db.execute(change).rowcount:
        return
    try:
        with db.begin_nested():
            db.add(row(day=day, key_id=key_id, calls=1, failed=int(failed), tokens_in=tokens[0], tokens_out=tokens[1]))
            db.flush()
    except IntegrityError:
        db.execute(change)


# --- For /admin ------------------------------------------------------------------------------------------------

def public(row: LumiAiKey) -> dict:
    now = clock.now()
    resting = row.cooldown_until > now
    state = "off" if not row.enabled else "resting" if resting else "error" if row.last_code else \
        "ok" if row.last_ok_at else "unchecked"
    return {"id": row.id, "label": row.label, "mask": row.mask, "provider": row.provider,
            "provider_label": lumi_settings.PROVIDERS[row.provider]["label"] if row.provider in lumi_settings.PROVIDERS
            else row.provider, "base_url": row.base_url, "model": row.model, "position": row.position,
            "enabled": row.enabled, "state": state, "resting_until": row.cooldown_until if resting else None,
            "last_code": row.last_code, "message": ai_client.MESSAGES.get(row.last_code, "") if row.last_code else "",
            "last_ok_at": row.last_ok_at, "last_error_at": row.last_error_at, "latency_ms": row.latency_ms}


def listing(db) -> list[dict]:
    return [public(row) for row in db.query(LumiAiKey).order_by(LumiAiKey.position, LumiAiKey.id)]


def _draft(db, data: dict, row: LumiAiKey | None) -> dict:
    """Validated connection of one key: provider, address and model of its own."""
    ai = lumi_settings.load(db)["ai"]
    values = {name: data[name] for name in ("provider", "base_url", "model", "protocol") if data.get(name) not in (None, "")}
    base = _ai_of(row, ai) if row is not None else ai
    own = lumi_settings.normalize_ai({**base, "enabled": False}, values)
    if not own["model"]:
        raise lumi_settings.SettingsError("Điền tên model cho token dự phòng.")
    return own


def save(db, data: dict, key_id: int | None = None) -> dict:
    """Add a backup token or change one. A new address needs the token typed again."""
    row = db.get(LumiAiKey, key_id) if key_id else None
    if key_id and row is None:
        raise lumi_settings.SettingsError("Token dự phòng này không còn nữa.")
    if row is None and db.query(func.count(LumiAiKey.id)).scalar() >= MAX_KEYS:
        raise lumi_settings.SettingsError(f"Tối đa {MAX_KEYS} token dự phòng.")
    own, token = _draft(db, data, row), lumi_settings.clean_token(data.get("token"))
    label = " ".join("".join(ch for ch in str(data.get("label") or (row.label if row else "")) if ch.isprintable()).split())[:40]
    target = lumi_settings.destination(own)
    if not token:
        if row is None:
            raise lumi_settings.SettingsError("Nhập token cho khóa dự phòng mới.")
        kept = lumi_settings.unseal(row.secret)
        if kept["destination"] != target:
            raise lumi_settings.SettingsError("Đổi nhà cung cấp hoặc địa chỉ thì phải nhập lại token.")
    if row is None:
        last = db.query(func.max(LumiAiKey.position)).scalar() or 0
        row = LumiAiKey(position=last + 1, enabled=True, cooldown_until=0, last_code="", created_at=clock.now(), secret="")
        db.add(row)
    if token:
        row.secret, row.mask = lumi_settings.seal(token, target), lumi_settings.mask(token)
        row.cooldown_until, row.last_code = 0, ""
    row.label, row.provider, row.protocol = label, own["provider"], own["protocol"]
    row.base_url, row.model = own["base_url"], own["model"]
    if isinstance(data.get("enabled"), bool):
        row.enabled = data["enabled"]
    db.flush()
    return public(row)


def remove(db, key_id: int) -> dict:
    row = db.get(LumiAiKey, key_id)
    if row is None:
        raise lumi_settings.SettingsError("Token dự phòng này không còn nữa.")
    before = public(row)
    db.delete(row)
    db.flush()
    return before


def move(db, order) -> list[dict]:
    """The whole list in its new order."""
    rows = {row.id: row for row in db.query(LumiAiKey)}
    if not isinstance(order, list) or sorted(rows) != sorted(value for value in order if isinstance(value, int)) \
            or len(order) != len(rows):
        raise lumi_settings.SettingsError("Danh sách token vừa thay đổi. Tải lại rồi sắp xếp nhé.")
    for position, key_id in enumerate(order, 1):
        rows[key_id].position = position
    db.flush()
    return listing(db)


def test(key_id: int) -> dict:
    """One real call with a stored backup token."""
    with lumi_settings.new_session() as db:
        row = db.get(LumiAiKey, key_id)
        if row is None:
            raise lumi_settings.SettingsError("Token dự phòng này không còn nữa.")
        own = _ai_of(row, lumi_settings.load(db)["ai"])
        candidate = Candidate(row.id, row.label, own, lumi_settings.unseal(row.secret)["token"])
    try:
        reply = ai_client.ask(own, candidate.token, "Bạn là LUMI. Trả về JSON {\"reply\": \"...\", \"emotion\": \"joy\"}.",
                              [{"role": "user", "content": "Chào LUMI!"}])
    except ai_client.AIError as exc:
        _measure(candidate, exc.code, None, (0, 0), more=False)
        return {"success": False, "error_code": exc.code, "status": exc.status, "provider_reason": exc.reason,
                "message": ai_client.diagnostic_message(exc, own["provider"])}
    _measure(candidate, "", reply.latency_ms, reply.tokens, more=False)
    return {"success": True, "latency_ms": reply.latency_ms, "status": 200, "model": own["model"], "reply": reply.text}


def usage(db, days: int = 7) -> dict:
    """Calls and tokens per key today, and per day for the chart."""
    today = clock.vn_day()
    since = clock.vn_day(clock.now() - (days - 1) * 86400)
    names = {0: "Token chính", **{row.id: row.label or f"Token dự phòng {row.id}" for row in db.query(LumiAiKey)}}
    rows = db.query(LumiAiUsage).filter(LumiAiUsage.day >= since).all()
    per_day = {}
    for row in rows:
        total = per_day.setdefault(row.day, {"calls": 0, "failed": 0, "tokens": 0})
        total["calls"] += row.calls
        total["failed"] += row.failed
        total["tokens"] += int(row.tokens_in + row.tokens_out)
    empty = {"calls": 0, "failed": 0, "tokens": 0}
    return {"today": [{"key": row.key_id, "name": names.get(row.key_id, "Token đã xóa"), "calls": row.calls,
                       "failed": row.failed, "tokens_in": int(row.tokens_in), "tokens_out": int(row.tokens_out)}
                      for row in sorted(rows, key=lambda row: row.key_id) if row.day == today],
            "total_today": per_day.get(today, empty),
            "days": [{"day": day, **per_day.get(day, empty)} for day in
                     (clock.vn_day(clock.now() - back * 86400) for back in range(days - 1, -1, -1))]}
