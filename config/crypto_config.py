"""Configuration of sensitive database columns eligible for AES-256-GCM encryption (#154)."""

from __future__ import annotations

from typing import TypedDict


class EncryptedColumnSpec(TypedDict):
    table: str
    column: str
    hash_column: str | None
    normalizer: str  # "phone" | "email" | "raw"
    mask_style: str  # "phone" | "email" | "secret"


# Canonical list of sensitive columns encrypted when DATA_ENC_KEY is configured.
ENCRYPTED_COLUMNS: tuple[EncryptedColumnSpec, ...] = (
    {
        "table": "orders",
        "column": "zalo",
        "hash_column": "zalo_hash",
        "normalizer": "phone",
        "mask_style": "phone",
    },
    {
        "table": "orders",
        "column": "note",
        "hash_column": None,
        "normalizer": "raw",
        "mask_style": "secret",
    },
    {
        "table": "auth_users",
        "column": "phone",
        "hash_column": "phone_hash",
        "normalizer": "phone",
        "mask_style": "phone",
    },
    {
        "table": "auth_users",
        "column": "email",
        "hash_column": "email_hash",
        "normalizer": "email",
        "mask_style": "email",
    },
    {
        "table": "leads",
        "column": "contact",
        "hash_column": "contact_hash",
        "normalizer": "raw",
        "mask_style": "phone",
    },
    {
        "table": "admin_2fa",
        "column": "chat_id",
        "hash_column": None,
        "normalizer": "raw",
        "mask_style": "secret",
    },
)

ENCRYPTED_BATCH_SIZE: int = 500
ENCRYPTION_ENV_KEY: str = "DATA_ENC_KEY"
ENCRYPTION_OLD_ENV_KEY: str = "DATA_ENC_KEY_OLD"
ENCRYPTION_PREFIX: str = "enc:v1:"
