"""End-to-end control eligibility using the application's test client and isolated DB."""
import hashlib
import secrets

import app as app_mod
import models
from services.order_lookup_service import reset_lookup_rate_limits


def test_verified_lookup_only_offers_cancel_to_original_checkout_browser():
    reset_lookup_rate_limits()
    owner = app_mod.app.test_client()
    stranger = app_mod.app.test_client()
    scope = secrets.token_hex(32)
    oid = "QATEST" + secrets.token_hex(4).upper()
    with owner.session_transaction() as session:
        session["order_client_scope"] = scope
    db = models.SessionLocal()
    try:
        order = models.Order(
            order_id=oid, service_type="mxh", package_name="QA", amount=12000,
            status="PENDING", zalo="0912345678", token=secrets.token_hex(16),
        )
        order.set_extra("order_client_scope_hash", hashlib.sha256(scope.encode()).hexdigest())
        db.add(order)
        db.commit()

        assert stranger.post("/api/tra-cuu", json={"order_code": oid, "phone": "0912345678"}).get_json()["can_cancel"] is False
        assert stranger.post("/api/order/cancel", json={"order_id": oid}).status_code == 403
        lookup = owner.post("/api/tra-cuu", json={"order_code": oid, "phone": "0912345678"})
        assert lookup.status_code == 200
        assert lookup.get_json()["can_cancel"] is True
        assert "token" not in lookup.get_json()["order"]
        ssr = owner.get("/tra-cuu?order=" + oid).get_data(as_text=True)
        assert f'data-cancel-order="{oid}"' in ssr

        cancelled = owner.post("/api/order/cancel", json={"order_id": oid, "reason": "QA no payment"})
        assert cancelled.status_code == 200, cancelled.get_data(as_text=True)
        db.expire_all()
        assert db.get(models.Order, oid).status == "CANCELLED"
        ssr = owner.get("/tra-cuu?order=" + oid).get_data(as_text=True)
        assert f'data-cancel-order="{oid}"' not in ssr
        assert f'data-open-bank-picker="1" data-order-id="{oid}"' not in ssr
    finally:
        try:
            db.query(models.Order).filter_by(order_id=oid).delete()
            db.commit()
        finally:
            db.close()
