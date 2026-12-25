import pytest
import secrets
from order_owner import owner_headers
from datetime import timedelta
import models
import routes.orders as orders_routes
import routes.payments as payments_routes
import services.partners as partners
import services.bank as bank_service
from app import app
from utils import now_gmt7, generate_order_id
from services.bank import clean_transaction_description, extract_transaction_details, match_and_process_transactions

def test_clean_transaction_description():
    desc = "MBVCB.IBFT 123456 DTHLK892341 chuyen tien"
    clean = clean_transaction_description(desc)
    assert "DTHLK892341" in clean
    assert " " not in clean
    assert "." not in clean


def test_extract_transaction_details_handles_numeric_decimal_amounts():
    assert extract_transaction_details({
        "transaction_id": "tx-decimal",
        "transferAmount": 30000.0,
        "description": "Order LKABC1234"
    })[1] == 30000
    assert extract_transaction_details({
        "transaction_id": "tx-grouped",
        "transferAmount": "30.000",
        "description": "Order LKABC1234"
    })[1] == 30000


def test_create_zalopay_qr_uses_secret_environment_token(monkeypatch):
    class Response:
        status_code = 200

        def json(self):
            return {
                "qrcode": "aGVsbG8=",
                "bank_name": "ZaloPay",
                "bank_number": "123456",
                "bank_holder_name": "DTH"
            }

    calls = []
    monkeypatch.setenv("THUEAPIBANK_ZALOPAY_TOKEN", "test-token")
    monkeypatch.setattr(bank_service.requests, "post", lambda url, **kwargs: calls.append((url, kwargs)) or Response())

    result = bank_service.create_zalopay_qr(30000, "LKABC1234")

    assert result == {
        "qr_url": "data:image/png;base64,aGVsbG8=",
        "bank_name": "ZaloPay",
        "bank_number": "123456",
        "bank_holder_name": "DTH"
    }
    assert calls[0][0] == "https://thueapibank.vn/zalopay/qrcode"
    assert calls[0][1]["data"] == {
        "token": "test-token",
        "amount": 30000,
        "message": "LKABC1234"
    }


def test_bank_history_sync_keeps_latest_15_and_throttles(monkeypatch):
    now = now_gmt7()
    transactions = [
        {
            "transaction_id": f"tx-{index}",
            "amount": 1000,
            "description": f"order LKABC1234 {index}",
            "trans_time": (now - timedelta(seconds=index)).isoformat()
        }
        for index in range(20)
    ]

    class Response:
        status_code = 200

        def json(self):
            return {"data": transactions}

    sync_batches = []
    request_calls = []
    monkeypatch.setattr(bank_service.config_manager, "load_config", lambda: {
        "payment": {"thueapibank": {"token": "token"}}
    })
    monkeypatch.setattr(bank_service.requests, "get", lambda *args, **kwargs: request_calls.append(args) or Response())
    monkeypatch.setattr(
        bank_service,
        "match_and_process_transactions",
        lambda items, **_kwargs: sync_batches.append(items) or []
    )
    monkeypatch.setattr(bank_service, "_last_bank_fetch", 0)
    monkeypatch.setattr(bank_service, "_rate_limit_until", 0)

    first = bank_service.fetch_and_sync_zalopay_bank()
    second = bank_service.fetch_and_sync_zalopay_bank()

    assert first["count"] == 15
    assert [item["transaction_id"] for item in sync_batches[0]] == [
        f"tx-{index}" for index in range(15)
    ]
    assert second["status"] == "skipped"
    assert len(request_calls) == 1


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
    models.reset_global_bank_scan_cooldown(clear_db=True)

    response = app.test_client().get(f"/api/payment/check/{order_id}", headers=owner_headers(order_id))

    assert response.status_code == 200
    assert response.get_json()["status"] == "PAID"


def test_payment_status_does_not_call_bank_for_paid_order(monkeypatch):
    models.init_db()
    order_id = generate_order_id("LK")
    db = models.SessionLocal()
    db.add(models.Order(
        order_id=order_id,
        service_type="locket",
        amount=30000,
        status="PAID",
        token=f"token_{secrets.token_hex(8)}",
        created_at=now_gmt7(),
        paid_at=now_gmt7()
    ))
    db.commit()
    db.close()
    monkeypatch.setattr(
        orders_routes,
        "fetch_and_sync_zalopay_bank",
        lambda **kwargs: pytest.fail("Paid-order status checks must not call the bank API")
    )

    response = app.test_client().get(f"/api/payment/check/{order_id}", headers=owner_headers(order_id))

    assert response.status_code == 200
    assert response.get_json()["is_paid"] is True


def test_payment_status_reloads_paid_hotlike_order_before_autonanh_push(monkeypatch):
    order_id = f"HL{secrets.token_hex(5).upper()}"
    db = models.SessionLocal()
    db.add(models.Order(
        order_id=order_id,
        service_type="hotlike",
        amount=30000,
        status="PENDING",
        partner_status="WAITING",
        token=f"token_{secrets.token_hex(8)}",
        created_at=now_gmt7()
    ))
    db.commit()
    db.close()
    monkeypatch.setattr(orders_routes, "_last_payment_check_sync_ts", 0)
    models.reset_global_bank_scan_cooldown(clear_db=True)

    def mark_paid_and_close(force=False):
        sync_db = models.SessionLocal()
        sync_db.query(models.Order).filter_by(order_id=order_id).update(
            {"status": "PAID"},
            synchronize_session=False
        )
        sync_db.commit()
        sync_db.close()

    submitted = []

    def submit_and_close(order):
        submitted.append(order)
        partner_db = models.SessionLocal()
        partner_db.query(models.Order).filter_by(order_id=order_id).update(
            {"partner_order_id": "an-order", "partner_status": "PROCESSING"},
            synchronize_session=False
        )
        partner_db.commit()
        partner_db.close()
        return True, {"id": "an-order"}

    monkeypatch.setattr(orders_routes, "fetch_and_sync_zalopay_bank", mark_paid_and_close)
    monkeypatch.setattr(partners, "autonhanh_process_order", submit_and_close)

    response = app.test_client().get(f"/api/payment/check/{order_id}", headers=owner_headers(order_id))

    assert response.status_code == 200
    assert response.get_json()["status"] == "PAID"
    assert len(submitted) == 1
    assert submitted[0]["order_id"] == order_id


def test_zalopay_webhook_requires_secret_and_marks_order_paid_idempotently(monkeypatch):
    order_id = f"HL{secrets.token_hex(5).upper()}"
    transaction_id = f"tx-{secrets.token_hex(8)}"
    db = models.SessionLocal()
    db.add(models.Order(
        order_id=order_id,
        service_type="hotlike",
        amount=30000,
        status="PENDING",
        partner_status="WAITING",
        token=f"token_{secrets.token_hex(8)}",
        created_at=now_gmt7()
    ))
    db.commit()
    db.close()

    monkeypatch.setenv("BANK_WEBHOOK_SECRET", "webhook-test-secret")
    submitted_orders = []
    monkeypatch.setattr(bank_service, "autonhanh_process_order", lambda order: submitted_orders.append(order) or (True, {}))
    monkeypatch.setattr(bank_service, "notify_payment_success", lambda *args: None)
    payload = {
        "transaction_id": transaction_id,
        "transferAmount": 30000.0,
        "description": f"Thanh toan {order_id}"
    }

    client = app.test_client()
    unauthorized = client.post("/api/webhook/zalopay", json=payload)
    accepted = client.post(
        "/api/webhook/zalopay",
        json=payload,
        headers={"X-Bank-Webhook-Secret": "webhook-test-secret"}
    )
    duplicate = client.post(
        "/api/webhook/zalopay",
        json=payload,
        headers={"X-Bank-Webhook-Secret": "webhook-test-secret"}
    )

    assert unauthorized.status_code == 403
    assert accepted.status_code == 200
    assert accepted.get_json()["matched"] == [order_id]
    assert duplicate.status_code == 200
    assert duplicate.get_json()["status"] == "already_processed"
    assert len(submitted_orders) == 1
    assert submitted_orders[0]["order_id"] == order_id

    db = models.SessionLocal()
    try:
        saved = db.get(models.Order, order_id)
        assert saved.status in ("PAID", "PROCESSING")
        assert saved.bank_trans_id == transaction_id
    finally:
        db.close()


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

    response = app.test_client().post(
        "/api/order/confirm-paid", json={"order_id": order_id}, headers=owner_headers(order_id)
    )

    assert response.status_code == 200
    result = response.get_json()
    assert result["success"] is True
    assert result["status"] == "PAID"
    assert result["order"]["partner_status"] == "PROCESSING"
    assert "confirm-paid AutoNhanh warning" not in capsys.readouterr().out


def test_qr_order_returns_fixed_expires_at_and_transitions_to_expired(monkeypatch):
    from datetime import timedelta

    models.init_db()
    order_id = generate_order_id("HL")
    created_dt = now_gmt7()
    expires_dt = created_dt + timedelta(minutes=15)

    db = models.SessionLocal()
    try:
        db.add(models.Order(
            order_id=order_id,
            service_type="hotlike",
            amount=30000,
            status="PENDING",
            token=f"token_{secrets.token_hex(8)}",
            qr_url="https://img.vietqr.io/image/test.png",
            created_at=created_dt,
            expires_at=expires_dt,
        ))
        db.commit()
    finally:
        db.close()

    import routes.orders as orders_routes
    monkeypatch.setattr(orders_routes, "fetch_and_sync_zalopay_bank", lambda force=False: {"status": "ok"})

    client = app.test_client()
    r1 = client.get(f"/api/orders/{order_id}/status", headers=owner_headers(order_id)).get_json()
    r2 = client.get(f"/api/orders/{order_id}/status", headers=owner_headers(order_id)).get_json()

    assert r1["success"] is True
    assert r1["order_code"] == order_id
    assert r1["status"] == "PENDING"
    assert r1["qr_url"] == "https://img.vietqr.io/image/test.png"
    assert r1["amount"] == 30000
    assert r1["content"] == order_id
    assert isinstance(r1["expires_at"], int) and isinstance(r1["server_time"], int)
    assert r1["expires_at"] == r2["expires_at"]

    # Simulate past 15 minutes
    db = models.SessionLocal()
    try:
        o = db.get(models.Order, order_id)
        o.created_at = now_gmt7() - timedelta(minutes=20)
        o.expires_at = now_gmt7() - timedelta(minutes=5)
        db.commit()
    finally:
        db.close()

    r3 = client.get(f"/api/orders/{order_id}/status", headers=owner_headers(order_id)).get_json()
    assert r3["status"] == "EXPIRED"
    assert r3["server_time"] > r3["expires_at"]


def test_cron_expire_orders_secret_and_stale_vs_fresh_and_paid(monkeypatch):
    from datetime import timedelta

    models.init_db()
    oid_stale = generate_order_id("HL")
    oid_fresh = generate_order_id("HL")
    oid_paid = generate_order_id("HL")

    now = now_gmt7()
    db = models.SessionLocal()
    try:
        db.add(models.Order(
            order_id=oid_stale,
            service_type="hotlike",
            amount=30000,
            status="PENDING",
            token=f"tok_{secrets.token_hex(6)}",
            created_at=now - timedelta(minutes=20),
            expires_at=now - timedelta(minutes=5),
        ))
        db.add(models.Order(
            order_id=oid_fresh,
            service_type="hotlike",
            amount=30000,
            status="PENDING",
            token=f"tok_{secrets.token_hex(6)}",
            created_at=now - timedelta(minutes=2),
            expires_at=now + timedelta(minutes=13),
        ))
        db.add(models.Order(
            order_id=oid_paid,
            service_type="hotlike",
            amount=30000,
            status="PAID",
            token=f"tok_{secrets.token_hex(6)}",
            created_at=now - timedelta(minutes=25),
            expires_at=now - timedelta(minutes=10),
        ))
        db.commit()
    finally:
        db.close()

    monkeypatch.setenv("CRON_SECRET", "super-cron-secret")
    client = app.test_client()

    # 1. Reject missing or wrong secret
    assert client.post("/api/cron/expire-orders").status_code == 401
    assert client.post("/api/cron/expire-orders", headers={"X-Cron-Secret": "wrong"}).status_code == 401

    # 2. Valid secret expires only stale PENDING order
    resp = client.post("/api/cron/expire-orders", headers={"X-Cron-Secret": "super-cron-secret"})
    assert resp.status_code == 200
    assert resp.get_json()["success"] is True
    assert resp.get_json()["expired_count"] >= 1

    db = models.SessionLocal()
    try:
        assert db.get(models.Order, oid_stale).status == "EXPIRED"
        assert db.get(models.Order, oid_fresh).status == "PENDING"
        assert db.get(models.Order, oid_paid).status == "PAID"
    finally:
        db.close()


def test_late_payment_on_expired_order_does_not_activate_and_alerts_telegram(monkeypatch):
    from datetime import timedelta
    import services.telegram_bot as tg_bot

    models.init_db()
    order_id = generate_order_id("HL")
    tx_id = f"late-tx-{secrets.token_hex(6)}"
    now = now_gmt7()

    db = models.SessionLocal()
    try:
        db.add(models.Order(
            order_id=order_id,
            service_type="hotlike",
            package_name="Hot lửa",
            amount=30000,
            status="EXPIRED",
            partner_status="WAITING",
            token=f"tok_{secrets.token_hex(6)}",
            created_at=now - timedelta(minutes=25),
            expires_at=now - timedelta(minutes=10),
        ))
        db.commit()
    finally:
        db.close()

    activated = []
    alerts = []
    monkeypatch.setattr(bank_service, "autonhanh_process_order", lambda o: activated.append(o))
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda msg: alerts.append(msg))

    matched = bank_service.match_and_process_transactions([{
        "transaction_id": tx_id,
        "transferAmount": 30000,
        "description": f"Thanh toan {order_id}",
    }])

    assert matched == []
    assert activated == []
    assert len(alerts) == 1
    assert "quá hạn 15 phút" in alerts[0] and order_id in alerts[0]

    db = models.SessionLocal()
    try:
        o = db.get(models.Order, order_id)
        assert o.status == "EXPIRED"
        assert o.partner_status == "LATE_PAYMENT_REVIEW"
    finally:
        db.close()


def test_to_unix_ms_naive_vn_and_offset_utc_never_shift_7_hours():
    from datetime import datetime, timedelta, timezone
    from utils import to_unix_ms, now_utc_ms, VN_TZ

    now_utc = datetime.now(timezone.utc)
    exp_utc = now_utc + timedelta(minutes=15)
    exp_vn = exp_utc.astimezone(VN_TZ)
    exp_naive_vn = exp_vn.replace(tzinfo=None)

    srv_ms = now_utc_ms()

    # 1. Naive datetime (SQLite) & naive ISO string (VN local time)
    ms_naive_dt = to_unix_ms(exp_naive_vn, assume_vn_if_naive=True)
    ms_naive_str = to_unix_ms(exp_naive_vn.strftime("%Y-%m-%d %H:%M:%S"), assume_vn_if_naive=True)

    # 2. Explicit +07:00 datetime & ISO string
    ms_vn_dt = to_unix_ms(exp_vn)
    ms_vn_str = to_unix_ms(exp_vn.isoformat())

    # 3. Explicit +00:00 (UTC) datetime & Z ISO string
    ms_utc_dt = to_unix_ms(exp_utc)
    ms_utc_str = to_unix_ms(exp_utc.strftime("%Y-%m-%dT%H:%M:%SZ"))

    for label, exp_ms in (
        ("naive_dt", ms_naive_dt),
        ("naive_str", ms_naive_str),
        ("vn_dt", ms_vn_dt),
        ("vn_str", ms_vn_str),
        ("utc_dt", ms_utc_dt),
        ("utc_str", ms_utc_str),
    ):
        diff = exp_ms - srv_ms
        # Must be ~900,000 ms (15 min), NEVER +7 hours (26,100,000 ms) or -7 hours
        assert 895_000 <= diff <= 905_000, f"{label} drifted: diff={diff}"
