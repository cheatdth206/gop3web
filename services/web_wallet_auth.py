"""Browser-bound, one-time Telegram wallet login (no phone-based ownership)."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from itsdangerous import BadData, URLSafeTimedSerializer

import models
from services.auth_session import get_session_secret, is_secure_request

LINK_TTL_SECONDS = 600
CHALLENGE_COOKIE = "dth_wallet_link"
WALLET_COOKIE = "dth_wallet_session"
WALLET_SESSION_TTL = 8 * 3600
_CHALLENGE_RE = re.compile(r"[a-f0-9]{32}")
_CHAT_RE = re.compile(r"[1-9][0-9]{0,18}")


def wallet_secret() -> bytes:
    # Production wallet credentials are independent of the existing storefront login secret.
    dedicated = str(os.environ.get("DTH_WEB_WALLET_SECRET") or "").encode("utf-8")
    if len(dedicated) >= 32:
        return dedicated
    shared = get_session_secret()
    raw = os.environ.get("SESSION_SECRET") or os.environ.get("HMAC_SECRET_KEY") or os.environ.get("SECRET_KEY") or ""
    if len(raw.encode("utf-8")) >= 32 and shared != b"dev-only-ephemeral-session-secret-change-in-env":
        return shared
    raise RuntimeError("Wallet session signing is not configured")


def wallet_auth_configured() -> bool:
    try:
        wallet_secret()
        return True
    except RuntimeError:
        return False


def new_challenge() -> str:
    return secrets.token_urlsafe(32)


def challenge_id(raw: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", str(raw or "")):
        return ""
    return hashlib.sha256(raw.encode("ascii")).hexdigest()[:32]


def _serializer():
    if not wallet_auth_configured():
        raise RuntimeError("Wallet session signing is not configured")
    return URLSafeTimedSerializer(wallet_secret(), salt="dth-browser-wallet-link-v1")


def issue_wallet_link_code(chat_id: str, challenge: str) -> str:
    if not _CHAT_RE.fullmatch(str(chat_id)) or not _CHALLENGE_RE.fullmatch(str(challenge)):
        raise ValueError("Invalid wallet link identity")
    return _serializer().dumps({"cid": str(chat_id), "challenge": challenge, "nonce": secrets.token_hex(16)})


def verify_wallet_link_code(code: str, raw_challenge: str) -> str | None:
    expected = challenge_id(raw_challenge)
    if not expected or not isinstance(code, str) or not 20 <= len(code) <= 1024:
        return None
    try:
        payload = _serializer().loads(code, max_age=LINK_TTL_SECONDS)
    except (BadData, RuntimeError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    linked_challenge = payload.get("challenge")
    cid = payload.get("cid")
    nonce = payload.get("nonce")
    if not isinstance(linked_challenge, str) or not hmac.compare_digest(linked_challenge, expected):
        return None
    if not isinstance(cid, str) or not _CHAT_RE.fullmatch(cid) or not isinstance(nonce, str) or not re.fullmatch(r"[a-f0-9]{32}", nonce):
        return None
    return cid


def _session_signer():
    return URLSafeTimedSerializer(wallet_secret(), salt="dth-browser-wallet-session-v1")


def _session_row(db, req, now):
    cookie = str(req.cookies.get(WALLET_COOKIE) or "")
    if not cookie or len(cookie) > 512:
        return None
    try:
        raw = _session_signer().loads(cookie, max_age=WALLET_SESSION_TTL)
    except (BadData, RuntimeError, ValueError, TypeError):
        return None
    if not isinstance(raw, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", raw):
        return None
    row = db.get(models.AuthSession, hashlib.sha256(("wallet:" + raw).encode("ascii")).hexdigest())
    if row is None or row.provider != "wallet_web" or row.revoked_at is not None:
        return None
    expiry = row.expires_at
    if expiry is None:
        return None
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    return row if expiry > now else None


def get_wallet_session_user(db, req):
    row = _session_row(db, req, datetime.now(timezone.utc))
    return db.get(models.AuthUser, row.user_id) if row is not None else None


def clear_wallet_session(db, resp, req):
    now = datetime.now(timezone.utc)
    row = _session_row(db, req, now)
    if row is not None:
        row.revoked_at = now
    resp.delete_cookie(WALLET_COOKIE, path="/", samesite="Lax")


def issue_wallet_session(db, resp, user, req):
    clear_wallet_session(db, resp, req)
    now = datetime.now(timezone.utc)
    raw = secrets.token_urlsafe(32)
    row = models.AuthSession(
        session_hash=hashlib.sha256(("wallet:" + raw).encode("ascii")).hexdigest(),
        user_id=user.id, provider="wallet_web", created_at=now,
        expires_at=now + timedelta(seconds=WALLET_SESSION_TTL), revoked_at=None,
        user_agent=str(req.headers.get("User-Agent") or "")[:255],
    )
    db.add(row)
    db.flush()
    resp.set_cookie(WALLET_COOKIE, _session_signer().dumps(raw), max_age=WALLET_SESSION_TTL,
                    httponly=True, secure=is_secure_request(req), samesite="Lax", path="/")
