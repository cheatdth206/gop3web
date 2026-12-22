"""#154 Encryption key rotation script (DATA_ENC_KEY_OLD -> DATA_ENC_KEY)."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import models
from config.crypto_config import ENCRYPTED_BATCH_SIZE, ENCRYPTION_PREFIX
from models_growth_security import MarketingLead, SensitiveFieldVault, ensure_growth_security_tables
from services.data_crypto import decrypt, get_encryption_keys, hmac_lookup_hash, rotate_encrypted_value


def rotate_all_encrypted_fields(batch_size: int = ENCRYPTED_BATCH_SIZE) -> dict[str, int]:
    ensure_growth_security_tables()
    primary, old = get_encryption_keys()
    if primary is None or old is None:
        raise RuntimeError("Cần cả DATA_ENC_KEY và DATA_ENC_KEY_OLD (32 bytes base64) để xoay khoá.")

    db = models.SessionLocal()
    rotated = 0
    try:
        offset = 0
        while True:
            rows = (
                db.query(SensitiveFieldVault)
                .order_by(SensitiveFieldVault.id.asc())
                .offset(offset)
                .limit(batch_size)
                .all()
            )
            if not rows:
                break
            for v in rows:
                plain = decrypt(v.encrypted_value)
                new_enc = rotate_encrypted_value(v.encrypted_value, with_prefix=True)
                v.encrypted_value = new_enc
                normalizer = "phone" if "phone" in v.column_name or v.column_name == "zalo" else "raw"
                v.lookup_hash = hmac_lookup_hash(plain, normalizer=normalizer)
                v.key_version = int(v.key_version or 1) + 1
                v.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
                rotated += 1
            db.commit()
            offset += batch_size

        for od in db.query(models.Order).all():
            if od.zalo and str(od.zalo).startswith(ENCRYPTION_PREFIX):
                od.zalo = rotate_encrypted_value(od.zalo, with_prefix=True)[:120]
                rotated += 1
        for lead in db.query(MarketingLead).all():
            if lead.contact and str(lead.contact).startswith(ENCRYPTION_PREFIX):
                lead.contact = rotate_encrypted_value(lead.contact, with_prefix=True)[:255]
                rotated += 1
        db.commit()
        return {"rotated": rotated}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    print(rotate_all_encrypted_fields())
