import datetime
import pathlib
from order_owner import owner_headers
import time
import uuid

import pytest
from admin_helpers import seed_admin_session
import requests
from sqlalchemy.exc import IntegrityError, ProgrammingError

import app as app_module
import models
import routes.admin as admin_routes
import routes.orders as orders_routes
import services.partners as partners
import services.telegram_bot as tg_bot
from app import app


ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent


def _admin_client():
    client = app.test_client()
    seed_admin_session(client)
    return client


def _cleanup_orders(order_ids):
    db = models.SessionLocal()
    try:
        for oid in order_ids:
            row = db.get(models.Order, oid)
            if row:
                db.delete(row)
        db.commit()
    finally:
        db.close()


# ==============================================================================
# 1. POSTGRESQL COLD-START RACE CONDITION PROTECTION
# ==============================================================================


def test_init_db_pg_advisory_lock_and_concurrent_ddl_race_protection(monkeypatch):
    # SQL formatting helper converts ALTER TABLE ADD COLUMN to IF NOT EXISTS on PG
    pg_sql = models._format_migration_sql(
        "ALTER TABLE hotlike_maintenance_state ADD COLUMN chung_suc_maintenance BOOLEAN DEFAULT 0",
        is_postgres=True,
    )
    assert "ADD COLUMN IF NOT EXISTS" in pg_sql
    assert "BOOLEAN DEFAULT FALSE" in pg_sql

    # Concurrent DDL race detector covers 42P07 & 23505 pg_type_typname_nsp_index
    assert models._is_concurrent_ddl_error(Exception('relation "customer_notes_vip" already exists (42P07)'))
    assert models._is_concurrent_ddl_error(Exception('duplicate key value violates unique constraint "pg_type_typname_nsp_index" (23505)'))
    assert not models._is_concurrent_ddl_error(Exception("syntax error near SELECT"))

    # Case A: PostgreSQL advisory lock NOT acquired (another container is initializing) -> instant skip, no crash
    executed_sql = []
    closed = []

    class _FakeScalar:
        def __init__(self, val):
            self._val = val

        def scalar(self):
            return self._val

    class _FakeConnLocked:
        def execute(self, stmt):
            s = str(stmt)
            executed_sql.append(s)
            if "pg_try_advisory_lock" in s:
                return _FakeScalar(False)
            return _FakeScalar(True)

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            closed.append(True)

    class _FakeDialect:
        name = "postgresql"

    class _FakeEngineLocked:
        dialect = _FakeDialect()

        def connect(self):
            return _FakeConnLocked()

    orig_init = models._DB_INITIALIZED
    try:
        monkeypatch.setattr(models, "engine", _FakeEngineLocked())
        monkeypatch.setattr(
            models.Base.metadata,
            "create_all",
            lambda *a, **kw: pytest.fail("create_all must NOT run when pg_try_advisory_lock returns False"),
        )
        models._DB_INITIALIZED = False
        models.init_db(force=True)
        assert models._DB_INITIALIZED is True
        assert any("pg_try_advisory_lock(882062026)" in s for s in executed_sql)
        assert closed == [True]
    finally:
        models._DB_INITIALIZED = orig_init

    # Case B: PostgreSQL lock acquired, create_all throws 23505 pg_type_typname_nsp_index -> rolls back, unlocks, closes cleanly
    executed_sql2 = []
    rolled_back = []
    closed2 = []

    class _FakeConnRace:
        def execute(self, stmt):
            s = str(stmt)
            executed_sql2.append(s)
            if "pg_try_advisory_lock" in s:
                return _FakeScalar(True)
            return _FakeScalar(True)

        def commit(self):
            pass

        def rollback(self):
            rolled_back.append(True)

        def close(self):
            closed2.append(True)

    class _FakeEngineRace:
        dialect = _FakeDialect()

        def connect(self):
            return _FakeConnRace()

    def _raise_23505(*args, **kwargs):
        raise IntegrityError(
            "CREATE TABLE customer_notes_vip",
            {},
            Exception('duplicate key value violates unique constraint "pg_type_typname_nsp_index"'),
        )

    try:
        monkeypatch.setattr(models, "engine", _FakeEngineRace())
        monkeypatch.setattr(models.Base.metadata, "create_all", _raise_23505)
        models._DB_INITIALIZED = False
        models.init_db(force=True)
        assert models._DB_INITIALIZED is True
        assert len(rolled_back) >= 1
        assert any("pg_advisory_unlock(882062026)" in s for s in executed_sql2)
        assert closed2 == [True]
    finally:
        models._DB_INITIALIZED = orig_init


# ==============================================================================
# 2. CART STATUS GLOBAL 12s BANK SCAN COOLDOWN & ZERO PARTNER CALLS ON PENDING
# ==============================================================================


def test_cart_status_global_12s_bank_cooldown_and_zero_partner_calls_when_pending(monkeypatch):
    tag = uuid.uuid4().hex[:6].upper()
    bcode = f"CART{tag}"
    child_ids = [f"{bcode}-{i}" for i in range(1, 5)]
    now_vn = models.now_gmt7()
    exp_vn = now_vn + datetime.timedelta(minutes=15)

    db = models.SessionLocal()
    try:
        for cid in child_ids:
            db.add(
                models.Order(
                    order_id=cid,
                    batch_code=bcode,
                    service_type="hotlike",
                    package_id="fire",
                    package_name="Tăng Hot Lửa",
                    amount=10000,
                    status="PENDING",
                    partner_status="WAITING",
                    zalo="0901234567",
                    uid="123456789",
                    token=uuid.uuid4().hex,
                    quantity=1000,
                    created_at=now_vn,
                    expires_at=exp_vn,
                    extra_data="{}",
                )
            )
        db.commit()
    finally:
        db.close()

    bank_calls = []
    monkeypatch.setattr(
        orders_routes,
        "fetch_and_sync_zalopay_bank",
        lambda force=False: bank_calls.append(force) or {"status": "ok"},
    )
    monkeypatch.setattr(
        partners,
        "autonhanh_process_order",
        lambda *a, **kw: pytest.fail("PENDING cart poll must NEVER call AutoNhanh"),
    )
    monkeypatch.setattr(
        partners,
        "tangtim_process_order",
        lambda *a, **kw: pytest.fail("PENDING cart poll must NEVER call TangTim"),
    )
    monkeypatch.setattr(orders_routes, "_last_payment_check_sync_ts", 0)
    models.reset_global_bank_scan_cooldown(clear_db=True)

    client = app.test_client()
    try:
        # 1st poll triggers bank sync ONCE across the 4-item cart
        r1 = client.get(f"/api/cart/status/{bcode}", headers=owner_headers(bcode))
        assert r1.status_code == 200
        d1 = r1.get_json()
        assert d1["ok"] is True
        assert len(d1["orders"]) == 4
        assert len(bank_calls) == 1

        # 2nd & 3rd immediate polls (even if in-process timer is reset like a new cold container!)
        # are blocked by DB global 12s cooldown -> 0 bank calls!
        monkeypatch.setattr(orders_routes, "_last_payment_check_sync_ts", 0)
        models.reset_global_bank_scan_cooldown(clear_db=False)
        r2 = client.get(f"/api/cart/status/{bcode}", headers=owner_headers(bcode))
        r3 = client.get(f"/api/cart/status/{bcode}", headers=owner_headers(bcode))
        assert r2.status_code == 200
        assert r3.status_code == 200
        assert len(bank_calls) == 1

        # Verify smart client polling schedule (5s -> 10s + visibilitychange)
        app_js = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
        assert "elapsed < 30000 ? 5000 : 10000" in app_js
        assert "visibilitychange" in app_js
        assert "document.hidden" in app_js
    finally:
        _cleanup_orders(child_ids)
        models.reset_global_bank_scan_cooldown(clear_db=True)


# ==============================================================================
# 3. ZERO OUTBOUND HTTP ON GET / & RESILIENT AUTONHANH FOLLOWHOT STATUS
# ==============================================================================


def test_homepage_zero_outbound_http_and_autonhanh_remote_disconnected_fallback(monkeypatch):
    # Ensure GET / makes ZERO outbound HTTP calls even when caches are cold
    partners._autonanh_service_status_cache.clear()

    def _forbid_http(*args, **kwargs):
        pytest.fail(f"GET / must NEVER perform outbound HTTP calls (got args={args})")

    monkeypatch.setattr(requests, "get", _forbid_http)
    monkeypatch.setattr(requests, "post", _forbid_http)
    monkeypatch.setattr(partners, "pooled_get", _forbid_http)
    monkeypatch.setattr(partners, "pooled_post", _forbid_http)
    monkeypatch.setattr(tg_bot, "pooled_get", _forbid_http)
    monkeypatch.setattr(app_module, "get_autonanh_service_status", _forbid_http)

    resp = app.test_client().get("/")
    assert resp.status_code == 200

    # Verify AutoNhanh FOLLOWHOT status cache TTL=180s, short timeout=(2.5, 4.0),
    # and graceful fallback on RemoteDisconnected preserving cached active state
    assert partners.AUTONANH_SERVICE_STATUS_TTL == 180
    assert partners.AUTONHANH_STATUS_TIMEOUT == (2.5, 4.0)

    warm_status = {
        "service_code": "FOLLOWHOT",
        "status": "active",
        "status_label": "Đang hoạt động",
        "is_maintenance": False,
        "fire_maintenance": False,
        "moment_maintenance": False,
        "reason": "",
    }
    partners._autonanh_service_status_cache["FOLLOWHOT"] = {
        "cached_at": time.monotonic() - 500,
        "status": dict(warm_status),
    }

    monkeypatch.setattr(partners.config_manager, "load_config", lambda: {"autonhanh": {}})
    monkeypatch.setattr(partners, "_autonanh_headers", lambda cfg, force_login=False: ({"Authorization": "Bearer x"}, "bearer", None))

    def _raise_remote_disconnected(*args, **kwargs):
        raise requests.exceptions.ConnectionError(
            "('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))"
        )

    monkeypatch.setattr(partners, "pooled_get", _raise_remote_disconnected)

    res_fallback = partners.get_autonanh_service_status("FOLLOWHOT", force_refresh=True)
    assert res_fallback["status"] == "active"
    assert res_fallback["is_maintenance"] is False


# ==============================================================================
# 4. CRON AUTH (GET/POST + VERCEL CRON FALLBACK) & 1-REQUEST ADMIN BATCH ACTION
# ==============================================================================


def test_cron_auth_get_post_secret_and_vercel_cron_when_secret_empty(monkeypatch):
    monkeypatch.setattr(models, "expire_stale_qr_orders", lambda *a, **kw: 0)
    monkeypatch.setattr(partners, "fetch_mother_balance_and_alert", lambda *a, **kw: {"ok": True, "balance": 100000})
    monkeypatch.setattr(models, "get_daily_digest_summary", lambda *a, **kw: {"date_vn": "05/12/2026", "total_orders": 0})
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    client = app.test_client()

    # Case 1: CRON_SECRET unset -> FAIL-CLOSED! Anonymous AND spoofed vercel-cron UA rejected (401)
    monkeypatch.delenv("CRON_SECRET", raising=False)
    monkeypatch.delenv("CRON_SECRET_KEY", raising=False)

    assert client.get("/api/cron/expire-orders").status_code == 401
    assert client.post("/api/cron/daily-digest").status_code == 401

    r_exp_vc = client.get("/api/cron/expire-orders", headers={"User-Agent": "vercel-cron/1.0"})
    assert r_exp_vc.status_code == 401

    r_dig_vc = client.post("/api/cron/daily-digest", headers={"User-Agent": "vercel-cron/1.0"})
    assert r_dig_vc.status_code == 401

    # Authenticated admin session also allowed
    adm = _admin_client()
    assert adm.get("/api/cron/expire-orders").status_code == 200
    assert adm.post("/api/cron/daily-digest").status_code == 200

    # Case 2: CRON_SECRET set -> strictly enforced (vercel-cron UA without secret gets 401; Bearer / X-Cron-Secret / ?secret= get 200)
    monkeypatch.setenv("CRON_SECRET", "sre-top-secret-2026")
    assert client.get("/api/cron/expire-orders", headers={"User-Agent": "vercel-cron/1.0"}).status_code == 401
    assert client.get("/api/cron/expire-orders", headers={"Authorization": "Bearer sre-top-secret-2026"}).status_code == 200
    assert client.get("/api/cron/daily-digest?secret=sre-top-secret-2026").status_code == 200
    assert client.post("/api/cron/daily-digest", headers={"X-Cron-Secret": "sre-top-secret-2026"}).status_code == 200


def test_admin_batch_action_single_request_approve_complete_delete_and_cart_chip(monkeypatch):
    tag = uuid.uuid4().hex[:6].upper()
    bcode = f"CART{tag}"
    child_ids = [f"{bcode}-{i}" for i in range(1, 5)]
    now_vn = models.now_gmt7()

    db = models.SessionLocal()
    try:
        for cid in child_ids:
            db.add(
                models.Order(
                    order_id=cid,
                    batch_code=bcode,
                    service_type="hotlike",
                    package_id="fire",
                    package_name="Tăng Hot Lửa",
                    amount=15000,
                    status="PAID",
                    paid_at=models.now_gmt7(),
                    partner_status="WAITING",
                    zalo="0909888777",
                    uid="987654321",
                    token=uuid.uuid4().hex,
                    quantity=1000,
                    created_at=now_vn,
                    extra_data="{}",
                )
            )
        db.commit()
    finally:
        db.close()

    unauth = app.test_client()
    adm = _admin_client()

    approved_seen = []

    def _fake_approve(code):
        approved_seen.append(code)
        return {"ok": True, "success": True, "order_id": code}, 200

    monkeypatch.setattr(admin_routes, "approve_admin_order_in_db", _fake_approve)

    try:
        # 1. Auth guard
        assert unauth.post("/api/admin/orders/batch-action", json={"action": "approve", "order_ids": child_ids}).status_code == 401

        # 2. Approve entire cart via batch_code in 1 single HTTP request (concurrent ThreadPoolExecutor)
        r_app = adm.post(
            "/api/admin/orders/batch-action",
            json={"action": "approve", "batch_code": bcode},
        )
        assert r_app.status_code == 200
        d_app = r_app.get_json()
        assert d_app["ok"] is True
        assert d_app["success_count"] == 4
        assert d_app["failed_count"] == 0
        assert set(d_app["succeeded"]) == set(child_ids)
        assert set(approved_seen) == set(child_ids)

        # 3. Complete all items in 1 single HTTP request
        r_cmp = adm.post(
            "/api/admin/orders/batch-action",
            json={"action": "complete", "order_ids": child_ids},
        )
        assert r_cmp.status_code == 200
        d_cmp = r_cmp.get_json()
        assert d_cmp["ok"] is True
        assert d_cmp["success_count"] == 4

        db_chk = models.SessionLocal()
        try:
            statuses = [db_chk.get(models.Order, cid).status for cid in child_ids]
            assert all(s == "COMPLETED" for s in statuses)
        finally:
            db_chk.close()

        # 4. Delete all items in 1 single HTTP request
        r_del = adm.post(
            "/api/admin/orders/batch-action",
            json={"action": "delete", "order_ids": child_ids},
        )
        assert r_del.status_code == 200
        assert r_del.get_json()["ok"] is True

        # 5. Frontend admin_core.js uses 1-request /api/admin/orders/batch-action & renders Approve Cart chip
        admin_core_js = (ROOT_DIR / "static" / "js" / "admin_core.js").read_text(encoding="utf-8")
        assert "/api/admin/orders/batch-action" in admin_core_js
        assert "data-approve-cart" in admin_core_js
        assert "Duyệt Cả Giỏ #" in admin_core_js
    finally:
        _cleanup_orders(child_ids)
