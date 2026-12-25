"""QA report 2026-12-25, BUG-02.

Every state-changing request made by an authenticated admin must leave a row in the
append-only audit log (/admin/audit), not only login/logout. Covered here with the
exact actions listed in the report: voucher create/delete, order status change and
delete, service maintenance toggle, and the site announcement.

All data is a fake QA fixture created and removed inside the test.
"""
import secrets

import pytest

import models
from app import app
from models_growth_security import AdminAuditLog, ensure_growth_security_tables
from tests.admin_helpers import seed_admin_session
from utils import now_gmt7


@pytest.fixture()
def admin():
    models.init_db()
    ensure_growth_security_tables()
    return seed_admin_session(app.test_client())


def _max_id() -> int:
    db = models.SessionLocal()
    try:
        row = db.query(AdminAuditLog).order_by(AdminAuditLog.id.desc()).first()
        return int(row.id) if row else 0
    finally:
        db.close()


def _rows_since(mark: int):
    db = models.SessionLocal()
    try:
        rows = db.query(AdminAuditLog).filter(AdminAuditLog.id > mark).order_by(AdminAuditLog.id.asc()).all()
        return [
            {
                "action": r.action,
                "entity": r.entity,
                "entity_id": r.entity_id,
                "before": r.before_json or "",
                "after": r.after_json or "",
            }
            for r in rows
        ]
    finally:
        db.close()


def _make_order(status="PENDING"):
    oid = ("QA" + secrets.token_hex(4)).upper()
    db = models.SessionLocal()
    db.add(models.Order(
        order_id=oid, service_type="premium", package_name="QA TEST", amount=1000, status=status,
        token="qa-" + secrets.token_hex(8), created_at=now_gmt7(),
    ))
    db.commit()
    db.close()
    return oid


def test_voucher_create_then_force_delete_are_audited(admin):
    code = "QAT" + secrets.token_hex(3).upper()
    mark = _max_id()
    r = admin.post("/api/admin/refund-vouchers", json={"amount": 1000, "code": code, "note": "QA TEST"})
    assert r.status_code < 400, r.get_data(as_text=True)
    rows = _rows_since(mark)
    assert [(x["entity"], x["entity_id"]) for x in rows] == [("refund-vouchers", code)] or any(
        x["entity_id"] == code for x in rows
    ), rows
    assert any(x["action"] == "create" for x in rows), rows

    mark = _max_id()
    r = admin.post(f"/api/admin/refund-vouchers/{code}/delete", json={"force": True})
    assert r.status_code < 400, r.get_data(as_text=True)
    rows = _rows_since(mark)
    assert any(x["entity_id"] == code and x["action"] == "delete" for x in rows), rows


def test_order_status_change_and_delete_are_audited(admin):
    oid = _make_order()
    mark = _max_id()
    r = admin.post("/api/admin/order/update-status", json={"order_id": oid, "status": "CANCELLED"})
    assert r.status_code < 400, r.get_data(as_text=True)
    rows = _rows_since(mark)
    assert any(x["entity_id"] == oid for x in rows), rows
    # An endpoint that already audits itself must not be logged twice.
    assert len([x for x in rows if x["entity_id"] == oid]) == 1, rows

    mark = _max_id()
    r = admin.post(f"/api/admin/order/{oid}/delete")
    assert r.status_code < 400, r.get_data(as_text=True)
    rows = _rows_since(mark)
    assert any(x["entity_id"] == oid and x["action"] == "delete" for x in rows), rows


def test_service_maintenance_toggle_is_audited_and_restored(admin):
    before = admin.get("/api/admin/feature-flags").get_json()["flags"]
    key = "chungsuc"
    snap = before.get(key) or {}
    was_active = snap.get("is_active", snap.get("enabled", True))
    mark = _max_id()
    try:
        r = admin.post("/api/admin/feature-flags", json={"service": key, "is_active": (not bool(was_active))})
        assert r.status_code < 400, r.get_data(as_text=True)
        rows = _rows_since(mark)
        assert any(x["entity"] == "feature-flags" for x in rows), rows
    finally:
        admin.post("/api/admin/feature-flags", json={"service": key, "is_active": bool(was_active)})


def test_announcement_edit_is_audited_without_storing_its_text(admin):
    sentinel = "QA-SENTINEL-" + secrets.token_hex(6)
    cur = admin.get("/api/admin/announcement").get_json()
    mark = _max_id()
    try:
        r = admin.post("/api/admin/announcement", json={
            "action": "save", "enabled": False, "title": sentinel, "content": sentinel,
        })
        assert r.status_code < 400, r.get_data(as_text=True)
        rows = _rows_since(mark)
        assert any(x["entity"] == "announcement" for x in rows), rows
        # Field NAMES are recorded, never free-text values (they may hold secrets).
        assert all(sentinel not in (x["before"] + x["after"]) for x in rows), rows
    finally:
        admin.post("/api/admin/announcement", json={
            "action": "save", "enabled": bool(cur.get("enabled")),
            "title": cur.get("title", ""), "content": cur.get("content", ""),
        })


def test_failed_unauthenticated_and_read_requests_are_not_audited(admin):
    mark = _max_id()
    assert admin.post("/api/admin/order/update-status", json={"order_id": "NOPE", "status": "BAD"}).status_code >= 400
    assert app.test_client().post("/api/admin/announcement", json={"title": "x"}).status_code in (401, 403)
    assert admin.get("/api/admin/feature-flags").status_code == 200
    assert admin.get("/api/admin/announcement").status_code == 200
    assert _rows_since(mark) == []


def test_secret_looking_field_values_never_reach_the_log(admin):
    secret = "QA-NOT-A-REAL-SECRET-" + secrets.token_hex(6)
    mark = _max_id()
    admin.post("/api/admin/announcement", json={
        "action": "save", "enabled": False, "title": "QA TEST", "content": "QA TEST",
        "password": secret, "api_key": secret, "token": secret,
    })
    blob = " ".join(x["before"] + x["after"] for x in _rows_since(mark))
    assert secret not in blob
