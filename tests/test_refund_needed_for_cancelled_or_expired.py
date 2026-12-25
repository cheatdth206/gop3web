"""Money that arrives for a cancelled or expired order is queued as "needs refund" and the admin is told."""
import secrets
from datetime import timedelta

import pytest

import models
from services import bank, telegram_bot


@pytest.fixture
def alerts(monkeypatch):
    sent = []
    monkeypatch.setattr(bank, "KNOWN_PROCESSED_TRANSACTIONS", set())
    monkeypatch.setattr(telegram_bot, "send_telegram_msg", lambda text, *a, **k: sent.append(text) or True)
    return sent


def _pay(status, *, batch=False, minutes_left=10):
    oid = "HL" + secrets.token_hex(5).upper()
    code = "CART" + secrets.token_hex(4).upper() if batch else oid
    db = models.SessionLocal()
    try:
        db.add(models.Order(
            order_id=oid, token=secrets.token_hex(16), service_type="hotlike", package_name="Hot lửa", amount=12000,
            status=status, batch_code=code if batch else None, expires_at=models.now_gmt7() + timedelta(minutes=minutes_left),
        ))
        db.commit()
        tx = {"transactionID": "QA-" + secrets.token_hex(6), "amount": 12000, "description": f"Thanh toan {code}", "type": "IN"}
        for _ in range(2):  # the bank sends the same transfer again
            matched = bank.match_and_process_transactions([tx])
        db.expire_all()
        rows = db.query(models.UnmatchedTransaction).filter_by(trans_id=tx["transactionID"]).all()
        return code, matched, [row.to_dict() for row in rows], db.get(models.Order, oid).status
    finally:
        db.close()


@pytest.mark.parametrize("batch", [False, True])
def test_cancelled_order(alerts, batch):
    code, matched, rows, status = _pay("CANCELLED", batch=batch)
    assert (matched, status, len(rows)) == ([], "CANCELLED", 1)
    assert rows[0]["needs_refund"] is True
    assert (rows[0]["reason_code"], rows[0]["matched_order_id"], rows[0]["amount"]) == ("CANCELLED_ORDER", code, 12000)
    assert "hoàn tiền" in rows[0]["mismatch_reason"]
    told = [text for text in alerts if "CẦN HOÀN TIỀN" in text]
    assert len(told) == 1 and f"#{code}" in told[0]


def test_expired_order(alerts):
    code, matched, rows, status = _pay("PENDING", minutes_left=-5)
    assert (matched, status, len(rows)) == ([], "EXPIRED", 1)
    assert rows[0]["needs_refund"] is True and rows[0]["matched_order_id"] == code
    assert any("hoàn tiền cho khách" in text and code in text for text in alerts)


def test_paid_order_paid_twice_is_not_marked(alerts):
    _, _, rows, status = _pay("PAID")
    assert status == "PAID"
    assert rows[0]["reason_code"] == "ALREADY_PAID_ORDER" and rows[0]["needs_refund"] is False


@pytest.mark.parametrize("handled", ["IGNORED", "MATCHED", "REFUNDED"])
def test_handled_row_no_longer_needs_a_refund(handled):
    row = models.UnmatchedTransaction(trans_id="QA-X", amount=1, reason_code="CANCELLED_ORDER", status=handled)
    assert row.to_dict()["needs_refund"] is False
