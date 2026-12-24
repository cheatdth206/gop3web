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
