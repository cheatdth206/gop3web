"""Browser-bound, one-time Telegram wallet login (no phone-based ownership)."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets

from itsdangerous import BadData, URLSafeTimedSerializer

from services.auth_session import get_session_secret

LINK_TTL_SECONDS = 600
CHALLENGE_COOKIE = "dth_wallet_link"
_CHALLENGE_RE = re.compile(r"[a-f0-9]{32}")
_CHAT_RE = re.compile(r"[1-9][0-9]{0,18}")


def wallet_auth_configured() -> bool:
    # Never sign a financial-session credential with the development fallback.
    raw = os.environ.get("SESSION_SECRET") or os.environ.get("HMAC_SECRET_KEY") or os.environ.get("SECRET_KEY") or ""
    return len(raw.encode("utf-8")) >= 32 and get_session_secret() != b"dev-only-ephemeral-session-secret-change-in-env"


def new_challenge() -> str:
    return secrets.token_urlsafe(32)


def challenge_id(raw: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", str(raw or "")):
        return ""
    return hashlib.sha256(raw.encode("ascii")).hexdigest()[:32]


def _serializer():
    if not wallet_auth_configured():
        raise RuntimeError("Wallet session signing is not configured")
    return URLSafeTimedSerializer(get_session_secret(), salt="dth-browser-wallet-link-v1")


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
