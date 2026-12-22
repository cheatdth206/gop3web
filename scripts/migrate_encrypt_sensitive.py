"""#154 Batch migration script to encrypt sensitive DB columns (500 rows/batch, verify + rollback).

Usage:
  python scripts/migrate_encrypt_sensitive.py            # encrypt existing plaintext rows
  python scripts/migrate_encrypt_sensitive.py --rollback # decrypt back to plaintext (requires DATA_ENC_KEY)
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import models
from config.crypto_config import ENCRYPTED_BATCH_SIZE, ENCRYPTION_PREFIX
from models_growth_security import MarketingLead, SensitiveFieldVault, ensure_growth_security_tables
from services.data_crypto import decrypt, encrypt, hmac_lookup_hash, is_encryption_enabled


def migrate_orders_batch(*, rollback: bool = False, batch_size: int = ENCRYPTED_BATCH_SIZE) -> dict[str, int]:
    ensure_growth_security_tables()
    if not is_encryption_enabled():
        raise RuntimeError("DATA_ENC_KEY chưa được cấu hình (32 bytes base64).")

    db = models.SessionLocal()
    processed = 0
    verified = 0
    try:
        offset = 0
        while True:
            rows = (
                db.query(models.Order)
                .order_by(models.Order.order_id.asc())
                .offset(offset)
                .limit(batch_size)
                .all()
            )
            if not rows:
                break
            for od in rows:
                raw_phone = str(od.zalo or "").strip()
                if not raw_phone:
                    continue
                if rollback:
                    if raw_phone.startswith(ENCRYPTION_PREFIX):
                        od.zalo = decrypt(raw_phone)[:120]
                        processed += 1
                        verified += 1
                else:
                    if not raw_phone.startswith(ENCRYPTION_PREFIX):
                        enc_val = encrypt(raw_phone, with_prefix=True)
                        # Verify round-trip before committing
                        if decrypt(enc_val) != raw_phone:
                            raise RuntimeError(f"Round-trip decrypt verification failed for order {od.order_id}")
                        h_val = hmac_lookup_hash(raw_phone, normalizer="phone")
                        od.zalo = enc_val[:120]
                        vault = (
                            db.query(SensitiveFieldVault)
                            .filter(
                                SensitiveFieldVault.table_name == "orders",
                                SensitiveFieldVault.record_id == od.order_id,
                                SensitiveFieldVault.column_name == "zalo",
                            )
                            .first()
                        )
                        if vault is None:
                            db.add(
                                SensitiveFieldVault(
                                    table_name="orders",
                                    record_id=od.order_id,
                                    column_name="zalo",
                                    encrypted_value=enc_val,
                                    lookup_hash=h_val,
                                    key_version=1,
                                    updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
                                )
                            )
                        else:
                            vault.encrypted_value = enc_val
                            vault.lookup_hash = h_val
                        processed += 1
                        verified += 1
            db.commit()
            offset += batch_size

        # Also migrate leads contact column if unencrypted
        for lead in db.query(MarketingLead).all():
            val = str(lead.contact or "").strip()
            if not val:
                continue
            if rollback and val.startswith(ENCRYPTION_PREFIX):
                lead.contact = decrypt(val)[:255]
                processed += 1
                verified += 1
            elif not rollback and not val.startswith(ENCRYPTION_PREFIX):
                enc_val = encrypt(val, with_prefix=True)
                if decrypt(enc_val) != val:
                    raise RuntimeError(f"Round-trip failed for lead {lead.id}")
                lead.contact = enc_val[:255]
                processed += 1
                verified += 1
        db.commit()
        return {"processed": processed, "verified": verified}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate/encrypt sensitive DB fields (#154).")
    parser.add_argument("--rollback", action="store_true", help="Decrypt rows back to plaintext")
    args = parser.parse_args()
    stats = migrate_orders_batch(rollback=args.rollback)
    print(f"Done ({'rollback' if args.rollback else 'encrypt'}): {stats}")


if __name__ == "__main__":
    main()
