"""Telegram Mini App initData cryptographic verification (Item F3).

Spec:
  secret = HMAC_SHA256(key="WebAppData", msg=bot_token)
  hash   = HMAC_SHA256(key=secret, msg=data_check_string)
- Timing-safe comparison via hmac.compare_digest
- Enforces auth_date age <= 86400s (24h)
- Never trusts initDataUnsafe or client-supplied user IDs
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from urllib.parse import parse_qsl

from services.auth_providers import AuthIdentity

TELEGRAM_MAX_AGE_SECONDS = 86400
TELEGRAM_MAX_FUTURE_SKEW_SECONDS = 60


class TelegramAuthError(Exception):
    def __init__(self, code: str, *, status_code: int = 401) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


def verify_telegram_init_data(
    init_data: str,
    bot_token: str,
    *,
    max_age_seconds: int = TELEGRAM_MAX_AGE_SECONDS,
    now_unix: int | None = None,
) -> tuple[AuthIdentity, str]:
    """Verify raw Telegram WebApp initData and return (AuthIdentity, verified_hash)."""
    raw = str(init_data or "").strip()
    token = str(bot_token or "").strip()
    if not raw or len(raw) > 8192:
        raise TelegramAuthError("missing_init_data", status_code=401)

    pairs = parse_qsl(raw, keep_blank_values=True)
    if not pairs:
        raise TelegramAuthError("malformed_init_data", status_code=401)

    data_map: dict[str, str] = {}
    provided_hash = ""
    for k, v in pairs:
        if k == "hash":
            provided_hash = v.strip().lower()
        else:
            data_map[k] = v

    if not provided_hash or not re.fullmatch(r"[0-9a-f]{64}", provided_hash):
        raise TelegramAuthError("invalid_hash_format", status_code=401)

    try:
        auth_date = int(data_map.get("auth_date") or "0")
    except ValueError:
        raise TelegramAuthError("invalid_auth_date", status_code=401)

    now_ts = int(now_unix if now_unix is not None else time.time())
    if auth_date <= 0 or (now_ts - auth_date) > max_age_seconds or (auth_date - now_ts) > TELEGRAM_MAX_FUTURE_SKEW_SECONDS:
        raise TelegramAuthError("auth_date_expired", status_code=401)

    if not token:
        raise TelegramAuthError("bot_token_missing", status_code=503)

    data_check_string = "\n".join(f"{k}={data_map[k]}" for k in sorted(data_map.keys()))
    secret_key = hmac.new(b"WebAppData", token.encode("utf-8"), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest().lower()

    if not hmac.compare_digest(provided_hash.encode("ascii"), expected_hash.encode("ascii")):
        raise TelegramAuthError("hash_mismatch", status_code=401)

    raw_user = data_map.get("user")
    if not raw_user:
        raise TelegramAuthError("missing_user_payload", status_code=401)

    try:
        user_obj = json.loads(raw_user)
    except ValueError:
        raise TelegramAuthError("invalid_user_json", status_code=401)

    if not isinstance(user_obj, dict) or not user_obj.get("id"):
        raise TelegramAuthError("missing_user_id", status_code=401)

    tg_id = str(user_obj["id"]).strip()
    first_name = str(user_obj.get("first_name") or "").strip()
    last_name = str(user_obj.get("last_name") or "").strip()
    username = str(user_obj.get("username") or "").strip()
    display_name = (" ".join(p for p in (first_name, last_name) if p) or (f"@{username}" if username else f"Telegram #{tg_id}"))[:160]
    avatar_url = str(user_obj.get("photo_url") or "").strip()

    identity = AuthIdentity(
        provider="telegram",
        external_id=tg_id,
        display_name=display_name,
        avatar_url=avatar_url,
    )
    return identity, expected_hash
