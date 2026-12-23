# -*- coding: utf-8 -*-
"""Regression tests for DTHub Full System Repair & Upgrade."""

from __future__ import annotations

import os
import sys

import pytest
from werkzeug.security import generate_password_hash

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod
import models
from routes import orders as orders_mod
from routes import vip_public as vip_public_mod
from services import customer_handbook as handbook_mod


def test_fold_vi_lower_no_name_error():
    assert vip_public_mod._fold_vi_lower("Đặt Đơn Liên Quân") == "dat don lien quan"
    assert vip_public_mod._fold_vi_lower("stock_product:123") == "stock_product:123"


def test_handbook_vip_copy_synced_with_live_config(monkeypatch):
    monkeypatch.setattr(
        models,
        "get_public_vip_tiers_payload",
        lambda cfg=None: {"ok": True, "vip_enabled": True, "max_discount_pct": 40, "tiers": []},
    )
    hb = handbook_mod.load_customer_handbook()
    dat_don = next(s for s in hb["sections"] if s["slug"] == "dat-don")
    combined = " ".join(step.get("detail", "") for step in dat_don.get("steps", []))
    assert "40%" in combined
    assert "tới 25%" not in combined


def test_new_guest_never_gets_max_tier():
    res = models.get_vip_discount(None, phone="0999888777")
    assert res["is_vip"] is False
    assert res["is_max_tier"] is False
    assert res["current_discount_pct"] == 0


def test_leaderboard_handles_db_error_gracefully(monkeypatch):
    orders_mod.invalidate_leaderboard_cache()

    class _BrokenSession:
        def query(self, *args, **kwargs):
            raise RuntimeError("TEST_SIMULATED_DB_TIMEOUT")

        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(models, "SessionLocal", lambda: _BrokenSession())
    client = app_mod.app.test_client()
    resp = client.get("/api/public/leaderboard?fresh=1")
    assert resp.status_code == 503
    data = resp.get_json()
    assert data["ok"] is False
    assert "TEST_SIMULATED_DB_TIMEOUT" not in str(data)


def test_track_endpoint_rate_limited_and_validates_id(monkeypatch):
    client = app_mod.app.test_client()
    bad_resp = client.get("/track/../../etc/passwd")
    assert bad_resp.status_code in (400, 404)

    monkeypatch.setattr(orders_mod, "_consume_lookup_rate_limit", lambda _ip: False)
    rl_resp = client.get("/track/TEST_ORD_001")
    assert rl_resp.status_code == 429
    assert rl_resp.headers.get("Retry-After") == "60"


def test_maintenance_blocks_legacy_order_endpoints(monkeypatch):
    monkeypatch.setattr(
        orders_mod,
        "check_service_active",
        lambda service_key: (False, f"TEST_MAINTENANCE_{service_key.upper()}"),
    )
    client = app_mod.app.test_client()
    for path, payload in [
        ("/api/hotlike/create-order", {"uid": "123456789", "quantity": 100, "zalo": "0912345678"}),
        ("/api/chungsuc/order", {"code": "TEST_CODE_1234", "package_id": "full_3_ruong", "zalo": "0912345678"}),
        ("/api/locket/order", {"username": "test_locket_u", "zalo": "0912345678"}),
        ("/api/mxh/order", {"service_id": "1", "link": "https://tiktok.com/@test", "quantity": 100, "zalo": "0912345678"}),
        ("/api/premium/order", {"platform": "netflix", "package_id": "1m", "target": "test@example.com", "zalo": "0912345678"}),
    ]:
        r = client.post(path, json={"privacy_consent": True, **payload})
        assert r.status_code == 503, f"{path} returned {r.status_code}"
        body = r.get_json()
        assert body["success"] is False
        assert body.get("is_maintenance") is True


def test_order_state_machine_blocks_illegal_transitions(monkeypatch):
    oid = "TEST_SM_ORDER_001"
    db = models.SessionLocal()
    try:
        db.query(models.Order).filter_by(order_id=oid).delete()
        db.add(
            models.Order(
                order_id=oid,
                service_type="locket",
                package_name="TEST_PKG",
                amount=50000,
                status="COMPLETED",
                zalo="0912345678",
                target="test_user",
                token="test_sm_tok_001",
            )
        )
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(app_mod, "is_admin_authenticated", lambda: True)
    monkeypatch.setattr(app_mod, "_check_admin_csrf", lambda: (True, ""))
    client = app_mod.app.test_client()
    try:
        # COMPLETED -> PENDING must be rejected with 409
        r1 = client.post("/api/admin/order/update-status", json={"order_id": oid, "status": "PENDING"})
        assert r1.status_code == 409

        # COMPLETED -> PROCESSING must be rejected with 409
        r2 = client.post("/api/admin/order/update-status", json={"order_id": oid, "status": "PROCESSING"})
        assert r2.status_code == 409

        # Set to PENDING directly, then PENDING -> REFUNDED must be rejected even with force=True
        db = models.SessionLocal()
        try:
            row = db.query(models.Order).filter_by(order_id=oid).first()
            row.status = "PENDING"
            db.commit()
        finally:
            db.close()

        r3 = client.post(
            "/api/admin/order/update-status",
            json={"order_id": oid, "status": "REFUNDED", "force": True, "reason": "TEST_ATTEMPT"},
        )
        assert r3.status_code == 409
    finally:
        db = models.SessionLocal()
        try:
            db.query(models.Order).filter_by(order_id=oid).delete()
            db.commit()
        finally:
            db.close()


def test_admin_login_supports_hashed_password_and_headers(monkeypatch):
    from routes import admin as admin_mod

    hashed = generate_password_hash("TEST_StrongPass#2026")
    monkeypatch.setattr(admin_mod, "get_admin_password", lambda: hashed)
    monkeypatch.setattr(admin_mod, "_get_admin_login_fails_db", lambda *a, **kw: [])
    monkeypatch.setattr(admin_mod, "_clear_admin_login_fail_db", lambda *a, **kw: None)
    monkeypatch.setattr(admin_mod, "_record_admin_login_fail_db", lambda *a, **kw: [])

    client = app_mod.app.test_client()
    bad = client.post("/api/admin/login", json={"password": "wrong"})
    assert bad.status_code == 401

    good = client.post("/api/admin/login", json={"password": "TEST_StrongPass#2026"})
    assert good.status_code in (200, 202)
    assert good.headers.get("Permissions-Policy")
    assert good.headers.get("X-Content-Type-Options") == "nosniff"
