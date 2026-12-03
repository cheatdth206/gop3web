import pytest
import models
from utils import generate_order_id, clean_locket_username, extract_invite_code, format_currency_vnd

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
            "account_number": "99ZP24261M43061759",
            "account_name": "ZALOPAY_DINH TUAN HUNG",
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
            json={"uid": uid, "service_key": "fire", "quantity": 2000},
        )
        assert r1.status_code == 200
        d1 = r1.get_json()
        assert d1["success"] is True
        assert not d1.get("reused")
        created_ids.append(d1["order_code"])

        # 2. Second identical order while PENDING & >= 45s left -> reuses exact QR & expires_at
        r2 = client.post(
            "/api/hotlike/create-order",
            json={"uid": uid, "service_key": "fire", "quantity": 2000},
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
            json={"uid": uid, "service_key": "fire", "quantity": 3000},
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
            json={"uid": uid, "service_key": "fire", "quantity": 2000},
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
            "account_number": "99ZP24261M43061759",
            "account_name": "ZALOPAY_DINH TUAN HUNG",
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
            json={"uid": uid1, "service_key": "fire", "quantity": 2000, "idempotency_key": idem_key_1},
        )
        assert r1.status_code == 200
        d1 = r1.get_json()
        assert d1["success"] is True
        assert not d1.get("reused")
        created_ids.append(d1["order_code"])

        r2 = client.post(
            "/api/hotlike/create-order",
            headers={"X-Idempotency-Key": idem_key_1},
            json={"uid": uid1, "service_key": "fire", "quantity": 5000, "idempotency_key": idem_key_1},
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
            json={"uid": uid2, "service_key": "fire", "quantity": 2000, "idempotency_key": idem_key_2},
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
            "account_number": "99ZP24261M43061759",
            "account_name": "ZALOPAY_DINH TUAN HUNG",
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
        json={"uid": uid, "service_key": "fire", "quantity": 2000},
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
