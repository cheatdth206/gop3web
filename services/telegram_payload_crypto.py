"""Environment-keyed encryption for short-lived Telegram workflow data."""
import base64
import hashlib
import hmac
import os
from cryptography.fernet import Fernet


def telegram_cipher(purpose: bytes):
    raw = str(os.getenv("SESSION_SECRET") or os.getenv("HMAC_SECRET_KEY") or os.getenv("SECRET_KEY") or "").encode()
    if len(raw) < 32:
        raise RuntimeError("Telegram workflow encryption key not configured")
    return Fernet(base64.urlsafe_b64encode(hmac.new(raw, purpose, hashlib.sha256).digest()))


def admin_conversation_cipher(purpose: bytes):
    """Admin chat only: preserve the existing key order, but skip unusably short keys.

    Other Telegram workflows retain telegram_cipher()'s exact existing behavior.
    A long primary key still derives the identical conversation key as before.
    """
    for name in ("SESSION_SECRET", "HMAC_SECRET_KEY", "SECRET_KEY"):
        raw = str(os.environ.get(name) or "").encode()
        if len(raw) >= 32:
            return Fernet(base64.urlsafe_b64encode(hmac.new(raw, purpose, hashlib.sha256).digest()))
    raise RuntimeError("Admin conversation encryption key not configured")
