import pytest
import secrets
import models
import routes.orders as orders_routes
import routes.payments as payments_routes
import services.partners as partners
from app import app
from utils import now_gmt7, generate_order_id
from services.bank import clean_transaction_description, extract_transaction_details, match_and_process_transactions

def test_clean_transaction_description():
    desc = "MBVCB.IBFT 123456 DTHLK892341 chuyen tien"
    clean = clean_transaction_description(desc)
    assert "DTHLK892341" in clean
    assert " " not in clean
    assert "." not in clean

def test_atomic_payment_matching():
    models.init_db()
    db = models.SessionLocal()
    try:
        oid = generate_order_id("LK")
        test_order = models.Order(
            order_id=oid,
            service_type="locket",
            package_name="Test Locket",
            amount=30000,
            status="PENDING",
            token=f"token_{secrets.token_hex(8)}",
            is_notified=False,
            created_at=now_gmt7()
        )
        db.add(test_order)
        db.commit()

        # Simulate bank transaction
        trans_item = {
            "trans_id": f"TX_{oid}",
            "amount": 30000,
            "description": f"Chuyen khoan {oid} thanh toan"
        }
        matched = match_and_process_transactions([trans_item])
        assert oid in matched

        # Verify DB state in fresh query
        saved_order = db.query(models.Order).filter_by(order_id=oid).first()
        assert saved_order.status in ("PAID", "COMPLETED")
        assert saved_order.is_notified == True

        # Second matching attempt with same transaction ID must be idempotent (skipped)
        matched_second = match_and_process_transactions([trans_item])
        assert oid not in matched_second
    finally:
        db.close()


def test_payment_status_reloads_order_after_bank_sync_closes_scoped_session(monkeypatch):
    models.init_db()
    order_id = generate_order_id("LK")
    db = models.SessionLocal()
    db.add(models.Order(
        order_id=order_id,
        service_type="locket",
        amount=30000,
        status="PENDING",
        token=f"token_{secrets.token_hex(8)}",
        created_at=now_gmt7()
    ))
    db.commit()
    db.close()

    def sync_and_close_session(force=False):
        sync_db = models.SessionLocal()
        sync_db.query(models.Order).filter_by(order_id=order_id).update(
            {"status": "PAID"},
            synchronize_session=False
        )
        sync_db.commit()
        sync_db.close()

    monkeypatch.setattr(orders_routes, "fetch_and_sync_zalopay_bank", sync_and_close_session)
    monkeypatch.setattr(orders_routes, "_last_payment_check_sync_ts", 0)

    response = app.test_client().get(f"/api/payment/check/{order_id}")

    assert response.status_code == 200
    assert response.get_json()["status"] == "PAID"


def test_confirm_paid_reloads_order_after_partner_submit_closes_scoped_session(monkeypatch, capsys):
    models.init_db()
    order_id = generate_order_id("HL")
    db = models.SessionLocal()
    db.add(models.Order(
        order_id=order_id,
        service_type="hotlike",
        amount=30000,
        status="PENDING",
        token=f"token_{secrets.token_hex(8)}",
        created_at=now_gmt7()
    ))
    db.commit()
    db.close()

    def sync_and_close_session(force=False):
        sync_db = models.SessionLocal()
        sync_db.query(models.Order).filter_by(order_id=order_id).update(
            {"status": "PAID"},
            synchronize_session=False
        )
        sync_db.commit()
        sync_db.close()

    def submit_and_close_session(order):
        partner_db = models.SessionLocal()
        partner_db.query(models.Order).filter_by(order_id=order_id).update(
            {"partner_order_id": "partner-order-1", "partner_status": "PROCESSING"},
            synchronize_session=False
        )
        partner_db.commit()
        partner_db.close()
        return True, {"id": "partner-order-1"}

    monkeypatch.setattr(payments_routes, "fetch_and_sync_zalopay_bank", sync_and_close_session)
    monkeypatch.setattr(partners, "autonhanh_process_order", submit_and_close_session)

    response = app.test_client().post("/api/order/confirm-paid", json={"order_id": order_id})

    assert response.status_code == 200
    result = response.get_json()
    assert result["success"] is True
    assert result["status"] == "PAID"
    assert result["order"]["partner_status"] == "PROCESSING"
    assert "confirm-paid AutoNhanh warning" not in capsys.readouterr().out
