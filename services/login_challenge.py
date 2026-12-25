"""Browser-bound one-time codes for customer login and email <-> Telegram linking.

One mechanism serves both channels:
- The browser that asked holds a random secret in an httpOnly cookie. Only its SHA-256 is stored.
- The code travels by email or by the customer bot, and must be typed into that same browser. A
  forwarded bot link therefore never signs anyone in, nor links an account, on another device.
- A code is stored as a keyed hash, expires after 10 minutes, works once and allows 5 attempts.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_

import models
from services.auth_session import _sign_value, _verify_signed_value, get_session_secret, is_secure_request

CHALLENGE_COOKIE = "dth_login_challenge"
CODE_TTL_SECONDS = 600
MAX_ATTEMPTS = 5
MAX_BOT_SENDS = 3
RESEND_COOLDOWN_SECONDS = 60
MAX_CODES_PER_HOUR = 6
MAX_CODES_PER_DAY = 20

_TOKEN_RE = re.compile(r"[a-f0-9]{32}")
_CHAT_RE = re.compile(r"[1-9][0-9]{0,18}")


class ChallengeLimited(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _keyed(label: str, value: str) -> str:
    return hmac.new(get_session_secret(), f"{label}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def _challenge_hash(raw: str) -> str:
    return _sha("login-challenge:" + raw)


def _code_hash(challenge_hash: str, code: str) -> str:
    return _keyed("login-code-v1", f"{challenge_hash}:{code}")


def _new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def deeplink_token(raw: str) -> str:
    """Public id for the bot link. Derived, so the page can show it again after a reload."""
    return _keyed("login-deeplink-v1", raw)[:32]


def mask_email(email: str) -> str:
    name, _, domain = str(email or "").partition("@")
    return f"{name[:2]}***@{domain}" if domain else ""


def read_cookie(req) -> str:
    return _verify_signed_value(req.cookies.get(CHALLENGE_COOKIE)) or ""


def set_cookie(resp, raw: str, req) -> None:
    resp.set_cookie(CHALLENGE_COOKIE, _sign_value(raw), max_age=CODE_TTL_SECONDS, httponly=True,
                    secure=is_secure_request(req), samesite="Lax", path="/")


def clear_cookie(resp) -> None:
    resp.delete_cookie(CHALLENGE_COOKIE, path="/", samesite="Lax")


def _enforce_send_limits(db, column, value: str, now: datetime) -> None:
    """Database-backed, because serverless instances do not share memory."""
    model = models.AuthLoginChallenge

    def sent_since(seconds: int) -> int:
        return db.query(model.challenge_hash).filter(
            column == value, model.created_at > now - timedelta(seconds=seconds)).count()

    if sent_since(3600) >= MAX_CODES_PER_HOUR or sent_since(86400) >= MAX_CODES_PER_DAY:
        raise ChallengeLimited("Bạn đã yêu cầu quá nhiều mã. Vui lòng thử lại sau ít nhất 1 giờ.")


def _create(db, *, purpose: str, channel: str, now: datetime, previous_raw: str = "", **fields) -> str:
    model = models.AuthLoginChallenge
    # Rows are only needed for the daily limit.
    db.query(model).filter(model.created_at < now - timedelta(days=2)).delete(synchronize_session=False)
    if previous_raw:
        db.query(model).filter(
            model.challenge_hash == _challenge_hash(previous_raw), model.consumed_at.is_(None),
        ).update({"consumed_at": now}, synchronize_session=False)
    raw = secrets.token_urlsafe(32)
    db.add(model(challenge_hash=_challenge_hash(raw), purpose=purpose, channel=channel, attempts=0, sends=0,
                 created_at=now, expires_at=now + timedelta(seconds=CODE_TTL_SECONDS), **fields))
    db.flush()
    return raw


def create_email_challenge(db, email: str, *, purpose: str = "login", user_id: str | None = None,
                           next_path: str = "/tai-khoan", previous_raw: str = "") -> tuple[str, str]:
    """Return (browser secret, code). The caller mails the code."""
    model = models.AuthLoginChallenge
    now = _now()
    latest = db.query(model.created_at).filter(model.email == email).order_by(model.created_at.desc()).first()
    if latest and _aware(latest[0]) > now - timedelta(seconds=RESEND_COOLDOWN_SECONDS):
        raise ChallengeLimited("Mã vừa được gửi. Vui lòng chờ 1 phút rồi yêu cầu lại.")
    _enforce_send_limits(db, model.email, email, now)
    code = _new_code()
    raw = _create(db, purpose=purpose, channel="email", now=now, previous_raw=previous_raw,
                  email=email, user_id=user_id, next_path=next_path)
    row = db.get(model, _challenge_hash(raw))
    row.code_hash = _code_hash(row.challenge_hash, code)
    row.sends = 1
    db.flush()
    return raw, code


def discard(db, raw: str) -> None:
    """Forget a challenge whose code never left, so it does not count against the customer."""
    db.query(models.AuthLoginChallenge).filter(
        models.AuthLoginChallenge.challenge_hash == _challenge_hash(raw)).delete(synchronize_session=False)


def create_telegram_challenge(db, *, purpose: str = "login", user_id: str | None = None,
                              next_path: str = "/tai-khoan", previous_raw: str = "") -> str:
    """Return the browser secret. The bot issues the code once the customer presses Start."""
    raw = _create(db, purpose=purpose, channel="telegram", now=_now(), previous_raw=previous_raw,
                  user_id=user_id, next_path=next_path)
    db.get(models.AuthLoginChallenge, _challenge_hash(raw)).deeplink_hash = _sha(deeplink_token(raw))
    db.flush()
    return raw


def issue_telegram_code(db, token: str, chat_id: str, display_name: str = "") -> tuple[str, str] | None:
    """Bind the pending challenge to this private chat and return (code, purpose)."""
    chat = str(chat_id or "")
    if not _TOKEN_RE.fullmatch(str(token or "")) or not _CHAT_RE.fullmatch(chat):
        return None
    model = models.AuthLoginChallenge
    now = _now()
    row = db.query(model).filter(model.deeplink_hash == _sha(token)).first()
    if row is None:
        return None
    if not row.telegram_id:
        try:
            _enforce_send_limits(db, model.telegram_id, chat, now)
        except ChallengeLimited:
            return None
    code = _new_code()
    # The first Telegram account to open the link keeps it.
    claimed = db.query(model).filter(
        model.challenge_hash == row.challenge_hash,
        model.consumed_at.is_(None),
        model.expires_at > now,
        model.sends < MAX_BOT_SENDS,
        or_(model.telegram_id.is_(None), model.telegram_id == chat),
    ).update({
        "telegram_id": chat,
        "display_name": str(display_name or "")[:160],
        "code_hash": _code_hash(row.challenge_hash, code),
        "sends": model.sends + 1,
    }, synchronize_session=False)
    purpose = row.purpose
    if claimed != 1:
        db.rollback()
        return None
    db.commit()
    return code, purpose


def load_pending(db, raw: str, purpose: str):
    """The live challenge held by this browser, or None."""
    if not raw:
        return None
    row = db.get(models.AuthLoginChallenge, _challenge_hash(raw))
    if (row is None or row.purpose != purpose or row.consumed_at is not None
            or row.attempts >= MAX_ATTEMPTS or _aware(row.expires_at) <= _now()):
        return None
    return row


def verify_code(db, raw: str, code: str, *, purpose: str, user_id: str | None = None):
    """Return (status, row, attempts_left). On "ok" the challenge is consumed in the open transaction."""
    row = load_pending(db, raw, purpose)
    if row is None or (purpose == "link" and (not user_id or row.user_id != user_id)):
        return "expired", None, 0
    if not row.code_hash:
        return "not_sent", None, MAX_ATTEMPTS - row.attempts
    model = models.AuthLoginChallenge
    key = row.challenge_hash
    # Spend the attempt first and commit it, so parallel guesses cannot share one attempt.
    spent = db.query(model).filter(
        model.challenge_hash == key, model.consumed_at.is_(None), model.attempts < MAX_ATTEMPTS,
    ).update({"attempts": model.attempts + 1}, synchronize_session=False)
    db.commit()
    if spent != 1:
        return "expired", None, 0
    db.refresh(row)
    if not hmac.compare_digest(row.code_hash, _code_hash(key, code)):
        left = max(0, MAX_ATTEMPTS - row.attempts)
        return ("wrong" if left else "expired"), None, left
    consumed = db.query(model).filter(
        model.challenge_hash == key, model.consumed_at.is_(None),
    ).update({"consumed_at": _now()}, synchronize_session=False)
    if consumed != 1:
        db.rollback()
        return "expired", None, 0
    return "ok", row, 0
