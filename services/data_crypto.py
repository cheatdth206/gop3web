"""AES-256-GCM field-level encryption, HMAC lookup hashing & masking (#154).

Format:
  - Raw payload: base64(iv[12] | tag[16] | ciphertext)
  - Optional DB prefix `enc:v1:` supported transparently on decrypt so encrypted
    values can be distinguished cleanly from legacy plaintext rows.
  - Missing/invalid `DATA_ENC_KEY` disables encryption gracefully (no 500 error).
  - Supports key rotation via `DATA_ENC_KEY_OLD`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
from typing import Mapping

from config.crypto_config import (
    ENCRYPTION_ENV_KEY,
    ENCRYPTION_OLD_ENV_KEY,
    ENCRYPTION_PREFIX,
)

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except Exception:  # pragma: no cover
    AESGCM = None  # type: ignore[assignment]

_IV_LEN = 12
_TAG_LEN = 16


def normalize_phone_canonical(raw: str | None) -> str:
    """Normalize Vietnamese phone numbers to a single canonical form (0xxxxxxxxx)."""
    cleaned = re.sub(r"[\s.\-()]+", "", str(raw or "").strip())
    if not cleaned:
        return ""
    if cleaned.startswith("+84"):
        cleaned = "0" + cleaned[3:]
    elif cleaned.startswith("84") and len(cleaned) >= 10 and cleaned.isdigit():
        cleaned = "0" + cleaned[2:]
    elif cleaned.isdigit() and len(cleaned) == 9 and cleaned[0] in "35789":
        cleaned = "0" + cleaned
    return cleaned


def normalize_value_for_hash(value: str | None, normalizer: str = "raw") -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    mode = str(normalizer or "raw").strip().lower()
    if mode == "phone":
        return normalize_phone_canonical(text)
    if mode == "email":
        return text.lower()
    return text.lower()


def _decode_key(raw_key: str | None) -> bytes | None:
    val = str(raw_key or "").strip()
    if not val:
        return None
    try:
        key_bytes = base64.b64decode(val, validate=True)
    except Exception:
        try:
            key_bytes = bytes.fromhex(val)
        except Exception:
            return None
    if len(key_bytes) != 32:
        return None
    return key_bytes


def get_encryption_keys(environ: Mapping[str, str] | None = None) -> tuple[bytes | None, bytes | None]:
    """Return (primary_key, old_key) as 32-byte values or None if unset/invalid."""
    env = os.environ if environ is None else environ
    primary = _decode_key(env.get(ENCRYPTION_ENV_KEY))
    old = _decode_key(env.get(ENCRYPTION_OLD_ENV_KEY))
    return primary, old


def is_encryption_enabled(environ: Mapping[str, str] | None = None) -> bool:
    if AESGCM is None:
        return False
    primary, _ = get_encryption_keys(environ=environ)
    return primary is not None


def _encrypt_with_key(plaintext: str, key: bytes) -> str:
    if AESGCM is None:
        return plaintext
    iv = secrets.token_bytes(_IV_LEN)
    aes = AESGCM(key)
    ct_and_tag = aes.encrypt(iv, plaintext.encode("utf-8"), None)
    ciphertext = ct_and_tag[:-_TAG_LEN]
    tag = ct_and_tag[-_TAG_LEN:]
    packed = iv + tag + ciphertext
    return base64.b64encode(packed).decode("ascii")


def _decrypt_with_key(token_b64: str, key: bytes) -> str:
    if AESGCM is None:
        raise RuntimeError("cryptography AESGCM unavailable")
    raw = base64.b64decode(token_b64.encode("ascii"), validate=True)
    if len(raw) < _IV_LEN + _TAG_LEN:
        raise ValueError("Invalid ciphertext length")
    iv = raw[:_IV_LEN]
    tag = raw[_IV_LEN : _IV_LEN + _TAG_LEN]
    ciphertext = raw[_IV_LEN + _TAG_LEN :]
    aes = AESGCM(key)
    plain_bytes = aes.decrypt(iv, ciphertext + tag, None)
    return plain_bytes.decode("utf-8")


def encrypt(text: str | None, *, with_prefix: bool = False, environ: Mapping[str, str] | None = None) -> str:
    """Encrypt text to base64(iv | tag | ciphertext). Fails safe to plaintext if DATA_ENC_KEY missing."""
    raw_text = "" if text is None else str(text)
    if not raw_text:
        return ""
    if raw_text.startswith(ENCRYPTION_PREFIX):
        return raw_text if with_prefix else raw_text[len(ENCRYPTION_PREFIX) :]
    primary, _ = get_encryption_keys(environ=environ)
    if primary is None or AESGCM is None:
        return raw_text
    encoded = _encrypt_with_key(raw_text, primary)
    return f"{ENCRYPTION_PREFIX}{encoded}" if with_prefix else encoded


def decrypt(cipher_text: str | None, *, environ: Mapping[str, str] | None = None) -> str:
    """Decrypt base64(iv | tag | ciphertext) using primary key, falling back to DATA_ENC_KEY_OLD."""
    raw = "" if cipher_text is None else str(cipher_text)
    if not raw:
        return ""
    has_prefix = raw.startswith(ENCRYPTION_PREFIX)
    payload = raw[len(ENCRYPTION_PREFIX) :] if has_prefix else raw
    primary, old = get_encryption_keys(environ=environ)
    if primary is None and old is None:
        return raw

    for key in (primary, old):
        if key is None:
            continue
        try:
            return _decrypt_with_key(payload, key)
        except Exception:
            continue

    # If the value was unprefixed legacy plaintext, return safely rather than crashing reads.
    if not has_prefix:
        return raw
    raise ValueError("Không thể giải mã dữ liệu với khoá hiện tại.")


def rotate_encrypted_value(value: str | None, *, with_prefix: bool = False, environ: Mapping[str, str] | None = None) -> str:
    """Decrypt with old/current key and re-encrypt with current DATA_ENC_KEY."""
    primary, _ = get_encryption_keys(environ=environ)
    if primary is None or not value:
        return str(value or "")
    plain = decrypt(value, environ=environ)
    encoded = _encrypt_with_key(plain, primary)
    return f"{ENCRYPTION_PREFIX}{encoded}" if with_prefix else encoded


def hmac_lookup_hash(
    value: str | None,
    *,
    normalizer: str = "raw",
    environ: Mapping[str, str] | None = None,
) -> str:
    """Compute deterministic HMAC-SHA256 hex digest for indexed exact-match queries."""
    norm = normalize_value_for_hash(value, normalizer=normalizer)
    if not norm:
        return ""
    primary, _ = get_encryption_keys(environ=environ)
    if primary is not None:
        key = primary
    else:
        fallback_secret = (
            (os.environ if environ is None else environ).get("HMAC_SECRET_KEY")
            or (os.environ if environ is None else environ).get("SECRET_KEY")
            or "dthub-lookup-hash-fallback"
        )
        key = str(fallback_secret).encode("utf-8")
    return hmac.new(key, norm.encode("utf-8"), hashlib.sha256).hexdigest()


def mask_sensitive(value: str | None, style: str = "phone") -> str:
    """Return UI-safe masked representation (e.g. 0912***678 or a***@domain.com)."""
    text = str(value or "").strip()
    if not text:
        return ""
    mode = str(style or "phone").strip().lower()
    if mode == "email" and "@" in text:
        local, domain = text.split("@", 1)
        head = local[:2] if len(local) >= 2 else local[:1]
        return f"{head}***@{domain}"
    if mode == "phone":
        digits = re.sub(r"\s+", "", text)
        if len(digits) >= 7:
            return f"{digits[:4]}***{digits[-3:]}"
        if len(digits) >= 4:
            return f"{digits[:2]}***{digits[-1:]}"
    if len(text) <= 4:
        return "***"
    return f"{text[:2]}***{text[-2:]}"


def generate_data_enc_key() -> str:
    """Generate a fresh 32-byte base64 key suitable for DATA_ENC_KEY."""
    return base64.b64encode(secrets.token_bytes(32)).decode("ascii")
