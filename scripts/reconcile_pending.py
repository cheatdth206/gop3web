"""Read-only review of pending transfers. Never claim or credit a transfer."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import models
from services.bank import extract_order_codes_from_description


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.parse_args()
    count = 0
    with models.SessionLocal() as db:
        tx = models.UnmatchedTransaction
        for row in db.query(tx).filter(tx.status == "PENDING").order_by(tx.id):
            codes = extract_order_codes_from_description(row.description or "")
            candidates = db.query(models.Order.order_id, models.Order.status).filter(
                models.Order.order_id.in_(codes)
            ).order_by(models.Order.order_id).all()
            print(json.dumps(dict(transaction=row.trans_id, before=row.status,
                                  after=row.status, codes=codes, candidates=[list(c) for c in candidates],
                                  reason=row.mismatch_reason or row.reason_code or "unknown",
                                  action="manual_review"), ensure_ascii=False))
            count += 1
    print(f"dry-run pending={count} writes=0")


if __name__ == "__main__":
    main()
