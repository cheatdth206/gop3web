"""Regression cases for order ownership, public affiliate wallet and checkout bounds.
Tests seed an isolated local SQLite database and never call payment gateways.
"""
import hashlib
import secrets

import pytest

import app as app_mod
import models
from routes import orders
from validation import validate_premium_target


def _scope(client):
    value = secrets.token_hex(32)
    with client.session_transaction() as s:
        s["order_client_scope"] = value
    return value


def _order(db, scope, status="PENDING", **kwargs):
    code = f"PR{secrets.token_hex(4).upper()}"
    obj = models.Order(
        order_id=code, service_type="premium", status=status, token=secrets.token_hex(16),
        amount=12000, zalo=kwargs.pop("zalo", "0912345678"),
        **kwargs
    )
    obj.set_extra("order_client_scope_hash", hashlib.sha256(scope.encode()).hexdigest())
    db.add(obj)
    db.flush()
    return obj


@pytest.mark.parametrize("raw", ["1000.5", "1.2.3", "1,000.000", "1_000", "1 00", -2, True, None, ""])
def test_cart_integer_validation(raw):
    with pytest.raises(ValueError):
        orders._parse_cart_int(raw)


@pytest.mark.parametrize("raw", [1000, "1000", "1.000", "1,000"])
def test_cart_integer_valid(raw):
    assert orders._parse_cart_int(raw) == 1000


def test_premium_target_per_product():
    assert validate_premium_target("", "canva")
    assert validate_premium_target("abc@", "canva")
    assert validate_premium_target("not-email", "canva")
    assert not validate_premium_target("person@example.test", "canva")
    assert not validate_premium_target("username-123", "netflix")
    assert not validate_premium_target("", "canva", is_gift=True)


def test_replay_scope_and_payload_guard():
    payload = {"privacy_consent": True, "zalo": "0912345678", "quantity": 1000}
    app = app_mod.app
    with app.test_request_context("/api/order/create"):
        f1 = orders.idempotency_fingerprint(payload)
        order = models.Order(order_id="PRTEST", service_type="premium", token="token")
        orders.stamp_order_replay_metadata(order, f1)
        assert orders.idempotency_replay_matches(order, orders.idempotency_fingerprint(payload))
        assert orders.order_owned_by_current_browser(order)
        assert not orders.idempotency_replay_matches(order, orders.idempotency_fingerprint({**payload, "quantity": 5000}))
        assert f1 == orders.idempotency_fingerprint({**payload, "turnstile_token": "new"})
    with app.test_request_context("/api/order/create"):
        assert not orders.idempotency_replay_matches(order, orders.idempotency_fingerprint(payload))
        assert not orders.order_owned_by_current_browser(order)


def test_affiliate_wallet_public_locked_and_original_owner_only(monkeypatch):
    app = app_mod.app
    owner, anonymous = app.test_client(), app.test_client()
    scope = _scope(owner)
    models.init_db()
    db = models.SessionLocal()
    try:
        phone = "091" + str(secrets.randbelow(9000000) + 1000000)
        order = _order(db, scope, status="PAID", zalo=phone)
        oid, token = order.order_id, order.token
        acc = models.get_or_create_affiliate_account(db, phone)
        voucher_code = f"AFF{secrets.token_hex(4).upper()}"
        acc.reward_voucher_code = voucher_code
        acc.total_commission_earned = 4000
        db.commit()
        result = anonymous.post("/api/public/affiliate/my-link", json={"zalo": phone})
        assert result.status_code == 200
        data = result.get_json()
        assert data["wallet_locked"] is True
        assert "reward_voucher_code" not in data and "voucher_balance" not in data and "recent_logs" not in data
        assert voucher_code not in result.get_data(as_text=True)
        assert anonymous.post("/api/public/affiliate/my-link", json={"zalo": phone, "order_id": oid, "order_token": token}).status_code == 403
        verified = owner.post("/api/public/affiliate/my-link", json={"zalo": phone, "order_id": oid, "order_token": token})
        assert verified.status_code == 200, verified.get_data(as_text=True)
        assert verified.get_json()["wallet_locked"] is False
        assert verified.get_json()["reward_voucher_code"] == voucher_code
    finally:
        db.close()


def test_customer_cancel_pending_only_and_denies_other_browser():
    app = app_mod.app
    owner, anonymous = app.test_client(), app.test_client()
    scope = _scope(owner)
    db = models.SessionLocal()
    try:
        pending = _order(db, scope)
        paid = _order(db, scope, status="COMPLETED")
        batch = _order(db, scope, batch_code="CARTQA")
        pending_data = {"order_id": pending.order_id, "token": pending.token}
        paid_data = {"order_id": paid.order_id, "token": paid.token}
        batch_data = {"order_id": batch.order_id, "token": batch.token}
        db.commit()
        assert anonymous.post("/api/order/cancel", json=pending_data).status_code == 403
        assert owner.post("/api/order/cancel", json=paid_data).status_code == 409
        assert owner.post("/api/order/cancel", json=batch_data).status_code == 409
        first = owner.post("/api/order/cancel", json=pending_data)
        assert first.status_code == 200, first.get_data(as_text=True)
        assert first.get_json()["status"] == "CANCELLED"
        assert owner.post("/api/order/cancel", json=pending_data).status_code == 200
        db.expire_all()
        assert db.get(models.Order, pending_data["order_id"]).status == "CANCELLED"
        assert db.get(models.Order, paid_data["order_id"]).status == "COMPLETED"
    finally:
        db.close()


def test_checkout_session_bootstrap_is_stable_and_private():
    client = app_mod.app.test_client()
    first = client.get("/api/order/session")
    assert first.status_code == 200
    assert "no-store" in first.headers["Cache-Control"]
    assert first.get_json() == {"ok": True}
    with client.session_transaction() as sess:
        scope = sess["order_client_scope"]
    second = client.get("/api/order/session")
    with client.session_transaction() as sess:
        assert sess["order_client_scope"] == scope
    assert second.status_code == 200


def test_cancel_via_signed_lookup_session_and_cross_site_denied(monkeypatch):
    from services.order_lookup_service import set_lookup_session_cookie, LOOKUP_COOKIE_NAME
    from flask import make_response, request
    app = app_mod.app
    owner = app.test_client()
    scope = _scope(owner)
    db = models.SessionLocal()
    try:
        order = _order(db, scope)
        oid = order.order_id
        db.commit()
        with app.test_request_context("/tra-cuu"):
            resp = make_response()
            set_lookup_session_cookie(resp, oid, request)
            raw_cookie = resp.headers["Set-Cookie"].split(";", 1)[0]
            cookie_value = raw_cookie.split("=", 1)[1]
        owner.set_cookie(LOOKUP_COOKIE_NAME, cookie_value)
        assert owner.post("/api/order/cancel", json={"order_id": oid}, headers={"Origin": "https://other.example.test"}).status_code == 403
        assert owner.post("/api/order/cancel", json={"order_id": oid}).status_code == 200
    finally:
        db.close()


def test_late_payment_for_cancelled_order_manual_queue(monkeypatch):
    from services import bank
    monkeypatch.setattr(bank, "KNOWN_PROCESSED_TRANSACTIONS", set())
    db = models.SessionLocal()
    try:
        order = _order(db, secrets.token_hex(32), status="CANCELLED")
        oid = order.order_id
        db.commit()
        trans_id = "QA-BANK-" + secrets.token_hex(6)
        tx = {"transactionID": trans_id, "amount": 12000, "description": oid, "type": "IN"}
        bank.match_and_process_transactions([tx])
        db.expire_all()
        row = db.query(models.UnmatchedTransaction).filter_by(trans_id=trans_id).first()
        assert row is not None
        assert row.reason_code == "CANCELLED_ORDER"
        assert row.matched_order_id == oid
        assert db.get(models.Order, oid).status == "CANCELLED"
    finally:
        db.close()
