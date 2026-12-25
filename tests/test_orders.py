import pytest
import models
from utils import generate_order_id, clean_locket_username, extract_invite_code, format_currency_vnd


def test_raw_database_placeholders_match_sqlite_and_postgres_drivers():
    import sqlite3

    sqlite_connection = sqlite3.connect(":memory:")
    try:
        assert models._db_ph(sqlite_connection) == "?"
    finally:
        sqlite_connection.close()

    postgres_connection = type("PostgresConnection", (), {"__module__": "pg8000.dbapi"})()
    assert models._db_ph(postgres_connection) == "%s"


def test_order_id_generation():
    oid1 = generate_order_id("LK")
    oid2 = generate_order_id("LK")
    assert oid1.startswith("LK")
    assert oid2.startswith("LK")
    assert oid1 != oid2
    assert oid1.isalnum()

def test_clean_locket_username():
    assert clean_locket_username("@dth206") == "dth206"
    assert clean_locket_username("https://locket.camera/links/user.dth") == "user.dth"
    assert clean_locket_username("  @my_user.123  ") == "my_user.123"

def test_extract_invite_code():
    text1 = "Giúp tôi với -- ABC123DEF -- nhanh lên"
    assert extract_invite_code(text1) == "ABC123DEF"
    text2 = "https://lienquan.garena.vn/?code=XYZ789"
    assert extract_invite_code(text2) == "XYZ789"

def test_format_currency_vnd():
    assert format_currency_vnd(30000) == "30.000đ"
    assert format_currency_vnd(0) == "0đ"


def test_reuse_pending_qr_order_same_service_uid_quantity_and_new_on_diff_or_expired(monkeypatch):
    from copy import deepcopy
    from datetime import timedelta
    import secrets
    import app as app_module
    from app import app

    models.init_db()
    uid = f"9988{secrets.randbelow(900000) + 100000}"
    cfg = {
        "payment": {
            "bank_id": "970454",
            "bank_name": "Ngân Hàng Bản Việt (BVBank - ZaloPay)",
            "account_number": "QA000000000001",
            "account_name": "QA TEST RECIPIENT",
        },
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "mother_price_per_thousand": 1000,
                "markup_percent": 200,
            }
        },
    }
    monkeypatch.setattr(app_module, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(app_module, "save_orders", lambda orders: True)
    monkeypatch.setattr(
        app_module,
        "get_autonanh_service_status",
        lambda service_code, force_refresh=False: {
            "service_code": service_code,
            "is_maintenance": False,
            "reason": "",
        },
    )

    client = app.test_client()
    created_ids = []
    try:
        # 1. First order creates new QR
        r1 = client.post(
            "/api/hotlike/create-order",
            json={"privacy_consent": True, "uid": uid, "service_key": "fire", "quantity": 2000, "zalo": "0901234567"},
        )
        assert r1.status_code == 200
        d1 = r1.get_json()
        assert d1["success"] is True
        assert not d1.get("reused")
        created_ids.append(d1["order_code"])

        # 2. Second identical order while PENDING & >= 45s left -> reuses exact QR & expires_at
        r2 = client.post(
            "/api/hotlike/create-order",
            json={"privacy_consent": True, "uid": uid, "service_key": "fire", "quantity": 2000, "zalo": "0901234567"},
        )
        assert r2.status_code == 200
        d2 = r2.get_json()
        assert d2["reused"] is True
        assert d2["order_code"] == d1["order_code"]
        assert d2["qr_url"] == d1["qr_url"]
        assert d2["amount"] == d1["amount"]
        assert d2["content"] == d1["content"]
        assert d2["expires_at"] == d1["expires_at"]
        assert isinstance(d2["server_time"], int)

        # 3. Different quantity -> creates a brand new order
        r3 = client.post(
            "/api/hotlike/create-order",
            json={"privacy_consent": True, "uid": uid, "service_key": "fire", "quantity": 3000, "zalo": "0901234567"},
        )
        assert r3.status_code == 200
        d3 = r3.get_json()
        assert not d3.get("reused")
        assert d3["order_code"] != d1["order_code"]
        created_ids.append(d3["order_code"])

        # 4. Expire first order (or < 45s remaining) -> creates a brand new order
        db = models.SessionLocal()
        try:
            o1 = db.get(models.Order, d1["order_code"])
            o1.expires_at = models.now_gmt7() + timedelta(seconds=20)
            db.commit()
            assert models.find_reusable_pending_qr_order(db, "hotlike", uid, 2000, min_remaining_sec=45) is None
        finally:
            db.close()

        r4 = client.post(
            "/api/hotlike/create-order",
            json={"privacy_consent": True, "uid": uid, "service_key": "fire", "quantity": 2000, "zalo": "0901234567"},
        )
        assert r4.status_code == 200
        d4 = r4.get_json()
        assert not d4.get("reused")
        assert d4["order_code"] != d1["order_code"]
        created_ids.append(d4["order_code"])
    finally:
        db = models.SessionLocal()
        try:
            for oid in created_ids:
                o = db.get(models.Order, oid)
                if o:
                    db.delete(o)
            db.commit()
        finally:
            db.close()


def test_idempotency_key_prevents_duplicate_orders_and_allows_distinct_keys(monkeypatch):
    from copy import deepcopy
    import secrets
    import app as app_module
    from app import app

    models.init_db()
    uid1 = f"8877{secrets.randbelow(900000) + 100000}"
    uid2 = f"7766{secrets.randbelow(900000) + 100000}"
    idem_key_1 = f"idem-{secrets.token_hex(8)}"
    idem_key_2 = f"idem-{secrets.token_hex(8)}"

    cfg = {
        "payment": {
            "bank_id": "970454",
            "bank_name": "Ngân Hàng Bản Việt (BVBank - ZaloPay)",
            "account_number": "QA000000000001",
            "account_name": "QA TEST RECIPIENT",
        },
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "mother_price_per_thousand": 1000,
                "markup_percent": 200,
            }
        },
    }
    monkeypatch.setattr(app_module, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(app_module, "save_orders", lambda orders: True)
    monkeypatch.setattr(
        app_module,
        "get_autonanh_service_status",
        lambda service_code, force_refresh=False: {
            "service_code": service_code,
            "is_maintenance": False,
            "reason": "",
        },
    )

    client = app.test_client()
    created_ids = []
    try:
        # 1. Two consecutive requests with the SAME X-Idempotency-Key -> same order_code, reused=True, only 1 DB row
        r1 = client.post(
            "/api/hotlike/create-order",
            headers={"X-Idempotency-Key": idem_key_1},
            json={"privacy_consent": True, "uid": uid1, "service_key": "fire", "quantity": 2000, "idempotency_key": idem_key_1, "zalo": "0901234567"},
        )
        assert r1.status_code == 200
        d1 = r1.get_json()
        assert d1["success"] is True
        assert not d1.get("reused")
        created_ids.append(d1["order_code"])

        conflict = client.post(
            "/api/hotlike/create-order",
            headers={"X-Idempotency-Key": idem_key_1},
            json={"privacy_consent": True, "uid": uid1, "service_key": "fire", "quantity": 5000, "idempotency_key": idem_key_1, "zalo": "0901234567"},
        )
        assert conflict.status_code == 409
        r2 = client.post(
            "/api/hotlike/create-order",
            headers={"X-Idempotency-Key": idem_key_1},
            json={"privacy_consent": True, "uid": uid1, "service_key": "fire", "quantity": 2000, "idempotency_key": idem_key_1, "zalo": "0901234567"},
        )
        assert r2.status_code == 200
        d2 = r2.get_json()
        assert d2["reused"] is True
        assert d2["order_code"] == d1["order_code"]
        assert d2["qr_url"] == d1["qr_url"]
        assert d2["expires_at"] == d1["expires_at"]
        assert isinstance(d2["server_time"], int)

        # Verify helper & single row in DB
        db = models.SessionLocal()
        try:
            found = models.get_order_by_idempotency_key(db, idem_key_1)
            assert found is not None
            assert found["order_id"] == d1["order_code"]
            count_rows = db.query(models.Order).filter(models.Order.idempotency_key == idem_key_1).count()
            assert count_rows == 1
        finally:
            db.close()

        # 2. Different idempotency key for a different valid order -> creates a distinct 2nd order
        r3 = client.post(
            "/api/hotlike/create-order",
            headers={"X-Idempotency-Key": idem_key_2},
            json={"privacy_consent": True, "uid": uid2, "service_key": "fire", "quantity": 2000, "idempotency_key": idem_key_2, "zalo": "0901234567"},
        )
        assert r3.status_code == 200
        d3 = r3.get_json()
        assert not d3.get("reused")
        assert d3["order_code"] != d1["order_code"]
        created_ids.append(d3["order_code"])
    finally:
        db = models.SessionLocal()
        try:
            for oid in created_ids:
                o = db.get(models.Order, oid)
                if o:
                    db.delete(o)
            db.commit()
        finally:
            db.close()


def test_qr_countdown_remaining_decreases_by_10s_without_resetting_expires_at(monkeypatch):
    import time as time_mod
    import secrets
    from copy import deepcopy
    import app as app_module
    import routes.orders as orders_routes
    from app import app

    models.init_db()
    uid = f"6655{secrets.randbelow(900000) + 100000}"
    cfg = {
        "payment": {
            "bank_id": "970454",
            "bank_name": "Ngân Hàng Bản Việt (BVBank - ZaloPay)",
            "account_number": "QA000000000001",
            "account_name": "QA TEST RECIPIENT",
        },
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "mother_price_per_thousand": 1000,
                "markup_percent": 200,
            }
        },
    }
    monkeypatch.setattr(app_module, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(app_module, "save_orders", lambda orders: True)
    monkeypatch.setattr(
        app_module,
        "get_autonanh_service_status",
        lambda service_code, force_refresh=False: {
            "service_code": service_code,
            "is_maintenance": False,
            "reason": "",
        },
    )
    monkeypatch.setattr(orders_routes, "fetch_and_sync_zalopay_bank", lambda force=False: {"status": "ok"})

    client = app.test_client()
    r_create = client.post(
        "/api/hotlike/create-order",
        json={"privacy_consent": True, "uid": uid, "service_key": "fire", "quantity": 2000, "zalo": "0901234567"},
    )
    assert r_create.status_code == 200
    d_create = r_create.get_json()
    oid = d_create["order_code"]

    try:
        r_t0 = client.get(f"/api/orders/{oid}/status").get_json()
        exp_t0 = r_t0["expires_at"]
        rem_t0 = (exp_t0 - r_t0["server_time"]) / 1000.0

        # Simulate 10 seconds elapsed on server clock
        real_time = time_mod.time
        monkeypatch.setattr(orders_routes.time, "time", lambda: real_time() + 10.0)

        r_t10 = client.get(f"/api/orders/{oid}/status").get_json()
        assert r_t10["expires_at"] == exp_t0
        rem_t10 = (r_t10["expires_at"] - r_t10["server_time"]) / 1000.0
        elapsed = rem_t0 - rem_t10
        assert 9.0 <= elapsed <= 11.5
        assert rem_t10 < 892.0
    finally:
        db = models.SessionLocal()
        try:
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
                db.commit()
        finally:
            db.close()


def test_public_orders_lookup_by_code_uid_and_masked_phone_plus_track_page():
    import secrets
    from app import app

    models.init_db()
    oid = f"HLTRK{secrets.token_hex(3).upper()}"
    uid = f"5544{secrets.randbelow(900000) + 100000}"
    phone = f"098{secrets.randbelow(9000000) + 1000000}"

    db = models.SessionLocal()
    try:
        db.add(models.Order(
            order_id=oid,
            service_type="hotlike",
            package_id="fire",
            package_name="Hot lửa (2,000 hot)",
            amount=50000,
            amount_formatted="50.000đ",
            status="PENDING",
            zalo=phone,
            uid=uid,
            quantity=2000,
            token=f"tok_{secrets.token_hex(6)}",
            created_at=models.now_gmt7(),
        ))
        db.commit()
    finally:
        db.close()

    client = app.test_client()
    try:
        # 1. Exact order_code lookup
        r_code = client.post("/api/orders/lookup", json={"query": oid, "phone": phone})
        assert r_code.status_code == 200
        d_code = r_code.get_json()
        assert d_code["ok"] is True
        item = d_code["orders"][0]
        assert item["order_code"] == oid
        assert item["service_label"] == "Tăng Hot Liên Quân"
        assert item["status_text"] == "Chờ thanh toán"
        assert isinstance(item["expires_at_ms"], int) and isinstance(item["server_time_ms"], int)

        # 2. Neither an arbitrary UID nor a phone number can reveal order history.
        for value in (uid, phone):
            response = client.get(f"/api/orders/lookup?q={value}")
            assert response.status_code == 200
            assert response.get_json()["orders"] == []
            assert response.get_json()["requires_verification"] is True
        # 3. A guest presenting the correct order code and phone can view one order.
        proof = client.post("/api/orders/lookup", json={"query": phone, "order_code": oid})
        assert proof.status_code == 200
        assert proof.get_json()["orders"][0]["order_code"] == oid

        # 4. /track & /track?q= render recent orders widget
        r_track = client.get(f"/track?q={uid}")
        assert r_track.status_code == 200
        html = r_track.get_data(as_text=True)
        assert "trackRecentOrdersList" in html
        assert "dthRecentOrders.read()" in html
    finally:
        db = models.SessionLocal()
        try:
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
                db.commit()
        finally:
            db.close()


def test_vip_discount_accumulation_api_and_server_side_hotlike_pricing(monkeypatch):
    from copy import deepcopy
    import app as app_module
    from app import app

    phone = "0977889900"
    uid = "8877665544"
    seed_ids = ["DTHVIPSEED01", "DTHVIPSEED02"]
    created_ids = []
    test_cfg = {
        "bank": {"bank_id": "970422", "account_no": "0123456789", "account_name": "TEST"},
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "markup_percent": 200,
                "mother_price_per_thousand": 5000,
            }
        },
    }

    monkeypatch.setattr(app_module, "load_config", lambda: deepcopy(test_cfg))
    monkeypatch.setattr(app_module, "save_orders", lambda orders: True)
    monkeypatch.setattr(
        app_module,
        "get_autonanh_service_status",
        lambda service_code="FOLLOWHOT", force_refresh=False: {
            "ok": True,
            "is_maintenance": False,
            "reason": "",
        },
    )

    db = models.SessionLocal()
    try:
        # 1. Seed 120,000đ paid -> VIP Bạc 5%
        db.add(
            models.Order(
                order_id=seed_ids[0],
                service_type="hotlike",
                package_name="Hot lửa",
                uid=uid,
                zalo=phone,
                token="tok_vip_01",
                quantity=1000,
                amount=120000,
                status="PAID",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        vip1 = models.get_vip_discount(db, phone=phone, uid=uid)
        assert vip1["total_spent"] >= 120000
        assert vip1["discount_pct"] == 5

        client = app.test_client()
        chk1 = client.get(f"/api/vip/check?phone={phone}&uid={uid}")
        assert chk1.status_code == 200
        j1 = chk1.get_json()
        assert j1["discount_pct"] == 5
        assert j1["next_tier_needed"] is None

        # 2. Seed +200,000đ -> total >= 300,000đ -> VIP Vàng 10%
        db.add(
            models.Order(
                order_id=seed_ids[1],
                service_type="hotlike",
                package_name="Hot lửa",
                uid=uid,
                zalo=phone,
                token="tok_vip_02",
                quantity=2000,
                amount=200000,
                status="COMPLETED",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        vip2 = models.get_vip_discount(db, phone=phone, uid=uid)
        assert vip2["total_spent"] >= 320000
        assert vip2["discount_pct"] == 10

        # 3. Server ignores client-spoofed discount/amount and applies 10% VIP discount
        r_order = client.post(
            "/api/hotlike/create-order",
            json={
                "privacy_consent": True,
                "uid": uid,
                "zalo": phone,
                "service_key": "fire",
                "quantity": 2000,
                "discount_pct": 99,
                "amount": 1,
            },
        )
        assert r_order.status_code == 200
        res = r_order.get_json()
        assert res["success"] is True
        created_ids.append(res["order_code"])
        assert res["order"]["discount_pct"] == 10
        assert res["amount"] == 18000

        saved = db.get(models.Order, res["order_code"])
        assert saved is not None
        assert saved.discount_pct == 10
        assert saved.amount == 18000
    finally:
        db.rollback()
        for oid in seed_ids + created_ids:
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        db.commit()
        db.close()
