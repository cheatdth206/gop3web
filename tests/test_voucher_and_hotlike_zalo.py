import secrets

import app as app_mod
import models
from app import app


def _cleanup_test_records(voucher_codes=(), order_ids=()):
    db = models.SessionLocal()
    try:
        for code in voucher_codes:
            db.query(models.RefundVoucher).filter(models.RefundVoucher.code == code).delete()
        for oid in order_ids:
            db.query(models.Order).filter(models.Order.order_id == oid).delete()
            db.query(models.Order).filter(models.Order.order_id.like(f"{oid}-%")).delete()
        db.commit()
    finally:
        db.close()


def test_storefront_renders_voucher_boxes_and_hotlike_zalo(monkeypatch):
    monkeypatch.setattr(
        app_mod,
        "get_services_enabled",
        lambda *_a, **_kw: {"chungsuc": True, "hotlike": True, "locket": True, "mxh": True, "premium": True},
    )
    html = app.test_client().get("/").get_data(as_text=True)
    assert 'id="hotLikeZalo"' in html
    for scope in ("hotlike", "locket", "mxh", "prem", "cart"):
        assert f'id="btnToggleVoucher_{scope}"' in html, scope
        assert f'id="voucherInput_{scope}"' in html, scope
        assert f'id="btnApplyVoucher_{scope}"' in html, scope
        assert f'id="voucherRow_{scope}"' in html, scope


def test_public_voucher_check_partial_full_and_bound_target():
    client = app.test_client()
    code_open = f"RFTEST{secrets.token_hex(3).upper()}"
    code_bound = f"RFBND{secrets.token_hex(3).upper()}"
    code_revoked = f"RFREV{secrets.token_hex(3).upper()}"

    try:
        models.create_refund_voucher_manual(None, amount=15000, code=code_open, note="open test")
        models.create_refund_voucher_manual(
            None, amount=50000, code=code_bound, bound_target="0912345678", note="bound test"
        )
        models.create_refund_voucher_manual(None, amount=20000, code=code_revoked, note="revoked test")
        models.revoke_refund_voucher(None, code_revoked)

        # Partial discount: 30k - 15k = 15k
        r1 = client.post("/api/voucher/check", json={"code": code_open, "amount": 30000})
        assert r1.status_code == 200
        d1 = r1.get_json()
        assert d1["ok"] is True
        assert d1["discount_amount"] == 15000
        assert d1["final_amount"] == 15000
        assert d1["covers_full"] is False

        # Bound voucher rejected on wrong phone
        r_bad = client.post("/api/voucher/check", json={"code": code_bound, "amount": 30000, "zalo": "0999888777"})
        assert r_bad.status_code == 400
        assert r_bad.get_json()["ok"] is False

        # Bound voucher accepted on +84 normalized match & covers 100%
        r_ok = client.post("/api/voucher/check", json={"code": code_bound, "amount": 30000, "zalo": "+84 912-345-678"})
        assert r_ok.status_code == 200
        d_ok = r_ok.get_json()
        assert d_ok["ok"] is True
        assert d_ok["discount_amount"] == 30000
        assert d_ok["final_amount"] == 0
        assert d_ok["covers_full"] is True

        # Revoked & missing rejected
        assert client.post("/api/voucher/check", json={"code": code_revoked, "amount": 30000}).status_code == 400
        assert client.post("/api/voucher/check", json={"code": "RFNOTEXIST999", "amount": 30000}).status_code == 400
    finally:
        _cleanup_test_records(voucher_codes=[code_open, code_bound, code_revoked])


def test_locket_order_applies_partial_voucher_and_blocks_double_spend(monkeypatch):
    client = app.test_client()
    code = f"RFLK{secrets.token_hex(3).upper()}"
    created_oids = []

    monkeypatch.setattr(app_mod, "check_locket_existing_with_phone", lambda *a, **kw: (False, False, None))
    monkeypatch.setattr(app_mod, "notify_new_order", lambda *a, **kw: True)
    monkeypatch.setattr(app_mod, "save_orders", lambda *a, **kw: None)

    try:
        models.create_refund_voucher_manual(None, amount=10000, code=code, note="locket partial")
        r = client.post(
            "/api/locket/order",
            json={
                "username": f"vouchertest_{secrets.token_hex(3)}",
                "package_type": "with_dns",
                "zalo": "0988777666",
                "voucher_code": code,
                "force_new": True,
            },
        )
        assert r.status_code == 200
        data = r.get_json()
        assert data["success"] is True
        oid = data["order_id"]
        created_oids.append(oid)
        assert data["voucher_code"] == code
        assert data["voucher_discount"] == 10000
        assert data["amount"] == 20000
        assert data["status"] == "PENDING"
        assert "amount=20000" in (data.get("qr_url") or "")

        # Verify voucher is marked USED in DB
        db = models.SessionLocal()
        try:
            v = db.query(models.RefundVoucher).filter(models.RefundVoucher.code == code).first()
            assert v is not None
            assert v.status == "USED"
            assert v.used_order_code == oid
        finally:
            db.close()

        # Double-spend attempt MUST fail with 400
        r2 = client.post(
            "/api/locket/order",
            json={
                "username": f"vouchertest2_{secrets.token_hex(3)}",
                "package_type": "with_dns",
                "zalo": "0988777666",
                "voucher_code": code,
                "force_new": True,
            },
        )
        assert r2.status_code == 400
        assert r2.get_json()["success"] is False
    finally:
        _cleanup_test_records(voucher_codes=[code], order_ids=created_oids)


def test_hotlike_order_saves_zalo_and_full_cover_voucher_marks_paid(monkeypatch):
    client = app.test_client()
    code = f"RFHL{secrets.token_hex(3).upper()}"
    created_oids = []

    monkeypatch.setattr(app_mod, "_get_local_hotlike_maintenance_status", lambda cfg: None)
    monkeypatch.setattr(
        app_mod,
        "get_autonanh_service_status",
        lambda *a, **kw: {"is_maintenance": False, "fire_maintenance": False, "moment_maintenance": False},
    )
    monkeypatch.setattr(
        app_mod,
        "build_hotlike_public_services",
        lambda *a, **kw: (
            [
                {
                    "id": "fire",
                    "name": "Hot Lửa",
                    "available": True,
                    "is_maintenance": False,
                    "min_quantity": 2000,
                    "sale_price_per_thousand": 5000,
                    "mother_price_per_thousand": 2000,
                    "provider_service_id": "FOLLOWHOT",
                }
            ],
            None,
        ),
    )
    monkeypatch.setattr(app_mod, "save_orders", lambda *a, **kw: None)
    monkeypatch.setattr(app_mod, "notify_new_order", lambda *a, **kw: True)
    monkeypatch.setattr(app_mod, "_fulfill_paid_voucher_order", lambda *a, **kw: {"ok": True})

    try:
        # 2000 hot * 5000/1000 = 10000 VND; voucher 20000 covers 100% -> amount=0, PAID
        models.create_refund_voucher_manual(None, amount=20000, code=code, note="hotlike full")
        r = client.post(
            "/api/hotlike/create-order",
            json={
                "uid": "1234567890",
                "service_key": "fire",
                "quantity": 2000,
                "zalo": "0911222333",
                "voucher_code": code,
            },
        )
        assert r.status_code == 200
        data = r.get_json()
        assert data["success"] is True
        oid = data["order_id"]
        created_oids.append(oid)
        assert data["paid_by_voucher"] is True
        assert data["amount"] == 0
        assert data["status"] == "PAID"
        assert data["order"]["zalo"] == "0911222333"

        db = models.SessionLocal()
        try:
            o = db.get(models.Order, oid)
            assert o is not None
            assert o.zalo == "0911222333"
            assert o.amount == 0
            assert o.status == "PAID"
            v = db.query(models.RefundVoucher).filter(models.RefundVoucher.code == code).first()
            assert v.status == "USED"
            assert v.used_order_code == oid
        finally:
            db.close()
    finally:
        _cleanup_test_records(voucher_codes=[code], order_ids=created_oids)
