# -*- coding: utf-8 -*-
"""
Phase 18 — Track B2 Performance, Edge Cache, Privacy Guard & Hot Indexes Tests:
  1. Edge Cache-Control compliance on public routes (/, /blog, /tao-bio-mien-phi, /sitemap.xml,
     /api/public/services) with s-maxage, 0 Set-Cookie, 0 Vary.
  2. Strict private + no-store privacy guards on sensitive routes (/admin, /api/admin/stats,
     /api/order/create, /pay/nonexistent, /gift/nonexistent, /api/giftcode/inspect).
  3. GET /api/public/services: 45s RAM TTL cache, 0 external HTTP calls, 0 internal partner or cost leaks.
  4. Warm latency budget: average of 5 warm requests to GET / and GET /api/public/services < 150ms.
  5. PostgreSQL Serverless pool configuration (QueuePool, 5+5, recycle=240, pre_ping=True),
     dth_schema_meta fast-path, and all 7 Hot Indexes verified via PRAGMA index_list on isolated SQLite.
"""

import sqlite3
import time

import pytest
import requests
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool

import app as app_mod
import models
from app import app


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "phase18_speed.db"
    tmp_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    tmp_session_factory = sessionmaker(autocommit=False, autoflush=False, bind=tmp_engine)

    monkeypatch.setattr(models, "engine", tmp_engine)
    monkeypatch.setattr(models, "SessionLocal", tmp_session_factory)
    monkeypatch.setattr(models, "_DB_INITIALIZED", False)
    monkeypatch.setattr(models, "_DB_INITIALIZED_ENGINE_ID", None)
    models.init_db(force=True)
    app_mod.invalidate_runtime_caches()

    try:
        yield db_file, tmp_engine, tmp_session_factory
    finally:
        app_mod.invalidate_runtime_caches()
        tmp_engine.dispose()


def test_public_edge_cache_and_sensitive_private_no_store_headers(isolated_db):
    client = app.test_client()

    # 1) Public read-only routes MUST emit Edge s-maxage with 0 Set-Cookie & 0 Vary
    public_checks = (
        ("/", "s-maxage=120", "stale-while-revalidate=600"),
        ("/blog", "s-maxage=120", "stale-while-revalidate=600"),
        ("/tao-bio-mien-phi", "s-maxage=120", "stale-while-revalidate=600"),
        ("/sitemap.xml", "s-maxage=120", "stale-while-revalidate=600"),
        ("/api/public/services", "s-maxage=25", "stale-while-revalidate=45"),
    )
    for path, exp_smax, exp_swr in public_checks:
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} returned {resp.status_code}"
        cc = resp.headers.get("Cache-Control", "")
        assert "public" in cc, f"{path} missing public: {cc!r}"
        assert exp_smax in cc, f"{path} missing {exp_smax}: {cc!r}"
        assert exp_swr in cc, f"{path} missing {exp_swr}: {cc!r}"
        assert "no-store" not in cc, f"{path} unexpectedly no-store: {cc!r}"
        assert not resp.headers.getlist("Set-Cookie"), f"{path} leaked Set-Cookie"
        assert "Vary" not in resp.headers, f"{path} leaked Vary header"

    # Bypass query ?fresh=1 on homepage must force no-store
    r_fresh = client.get("/?fresh=1")
    assert r_fresh.status_code == 200
    assert "no-store" in r_fresh.headers.get("Cache-Control", "")

    # 2) Sensitive private routes MUST enforce private + no-store
    sensitive_requests = (
        ("GET", "/admin"),
        ("GET", "/api/admin/stats"),
        ("POST", "/api/order/create"),
        ("GET", "/pay/nonexistent"),
        ("GET", "/gift/nonexistent"),
        ("POST", "/api/giftcode/inspect"),
    )
    for method, path in sensitive_requests:
        resp = client.open(path, method=method, json={} if method == "POST" else None)
        cc = resp.headers.get("Cache-Control", "").lower()
        assert "private" in cc, f"{method} {path} missing 'private' in Cache-Control: {cc!r}"
        assert "no-store" in cc, f"{method} {path} missing 'no-store' in Cache-Control: {cc!r}"


def test_public_services_catalog_ttl_cache_zero_outbound_http_and_zero_leaks(isolated_db, monkeypatch):
    def _forbid_http(*args, **kwargs):
        pytest.fail(f"/api/public/services must NEVER make external HTTP calls: {args}")

    monkeypatch.setattr(requests, "get", _forbid_http)
    monkeypatch.setattr(requests, "post", _forbid_http)
    monkeypatch.setattr(app_mod, "pooled_get", _forbid_http)
    monkeypatch.setattr(app_mod, "pooled_post", _forbid_http)

    app_mod.invalidate_runtime_caches()
    client = app.test_client()

    r1 = client.get("/api/public/services")
    assert r1.status_code == 200
    raw_lower = r1.get_data(as_text=True).lower()
    for forbidden in ("autonhanh", "tangtim", "tikwm", "rate_usd_per_1k", "base_price", "cost_price"):
        assert forbidden not in raw_lower, f"Leaked '{forbidden}' in /api/public/services"

    data = r1.get_json()
    assert data["ok"] is True
    assert data["success"] is True
    catalog = data["catalog"]
    for key in ("hotlike", "chungsuc", "locket", "mxh", "premium", "bundles"):
        assert key in catalog, f"Missing '{key}' in /api/public/services catalog"

    # Second call should serve directly from 45s RAM TTL cache
    assert app_mod.ram_cache_get("public:services_catalog") is not None
    r2 = client.get("/api/public/services")
    assert r2.status_code == 200
    assert r2.get_json() == data


def test_warm_latency_under_150ms_for_home_and_public_services(isolated_db):
    client = app.test_client()

    # Warmup once
    assert client.get("/").status_code == 200
    assert client.get("/api/public/services").status_code == 200

    for path in ("/", "/api/public/services"):
        samples_ms = []
        for _ in range(5):
            t0 = time.perf_counter()
            resp = client.get(path)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            assert resp.status_code == 200
            samples_ms.append(elapsed_ms)
        avg_ms = sum(samples_ms) / len(samples_ms)
        assert avg_ms < 150.0, f"Warm average latency for {path} too high: {avg_ms:.2f}ms (samples={samples_ms})"


def test_pg_serverless_pool_config_schema_meta_fastpath_and_hot_indexes(isolated_db):
    db_file, tmp_engine, _ = isolated_db

    # 1) Verify PostgreSQL Serverless pool parameters
    pg_eng = models.build_db_engine("postgresql+pg8000://qa_user:qa_pass@127.0.0.1:5432/qa_db?sslmode=disable")
    try:
        assert isinstance(pg_eng.pool, QueuePool)
        assert pg_eng.pool.size() == 5
        assert pg_eng.pool._max_overflow == 5
        assert pg_eng.pool._recycle == 240
        assert pg_eng.pool._pre_ping is True
    finally:
        pg_eng.dispose()

    # 2) Verify dth_schema_meta version stamp & fast-path cold-start init_db(force=False)
    with tmp_engine.connect() as conn:
        ver = conn.execute(
            text("SELECT meta_value FROM dth_schema_meta WHERE meta_key = 'schema_version'")
        ).scalar()
        assert ver == models.CURRENT_SCHEMA_VERSION

    # Simulate fresh process cold start against already-migrated DB -> fast-path skips full DDL
    models._DB_INITIALIZED = False
    models._DB_INITIALIZED_ENGINE_ID = None
    t0 = time.perf_counter()
    models.init_db(force=False)
    cold_fast_ms = (time.perf_counter() - t0) * 1000.0
    assert models._DB_INITIALIZED is True
    assert cold_fast_ms < 250.0

    # 3) Verify ALL 7 Hot Indexes exist in SQLite via PRAGMA index_list(...)
    expected_indexes = {
        "orders": {"ix_orders_created_at", "ix_orders_status", "ix_orders_zalo"},
        "unmatched_transactions": {"ix_unmatched_transactions_status"},
        "daily_traffic_stats": {"ix_daily_traffic_stats_date"},
        "services_config": {"ix_services_config_is_active"},
        "service_bundles": {"ix_service_bundles_is_active"},
    }
    raw_conn = sqlite3.connect(str(db_file))
    try:
        for table_name, req_idx_names in expected_indexes.items():
            rows = raw_conn.execute(f"PRAGMA index_list({table_name})").fetchall()
            present = {row[1] for row in rows}
            missing = req_idx_names - present
            assert not missing, f"Missing hot index(es) on {table_name}: {missing} (present={present})"
    finally:
        raw_conn.close()



def test_admin_lightweight_badges_match_full_stats_and_skip_analytics(isolated_db, monkeypatch):
    """All legacy gift markers are counted; no finance/traffic work or private cache exposure."""
    db = models.SessionLocal()
    cases = [
        {},
        {"service_type": "locket", "status": "PAID"},
        {"partner_status": " gift_ready "},
        {"target": " GIFT_PENDING "},
        {"username": "gift_pending"},
        {"uid": "\tGift_pending\n"},
        {"code": "Gift_Pending"},
        {"link": "gift_pending"},
        {"extra_data": '{"is_gift": true}'},
        {"partner_status": "GIFT_READY", "extra_data": '{"is_gift": true}'},
        {"extra_data": "invalid JSON"},
        {"extra_data": '{"is_gift": false}'},
        {"extra_data": r'{"\u0069s_gift":true}'},
    ]
    try:
        for i, case in enumerate(cases):
            data = {"order_id": f"TESTBADGE{i}", "service_type": "mxh", "status": "PENDING",
                    "amount": 10000, "token": f"badge-fixture-token-{i}"}
            data.update(case)
            db.add(models.Order(**data))
        db.add(models.GiftLink(gift_token="fixture-gift-token", order_code=" testbadge1 ", service_code="locket"))
        db.add(models.SupportTicket(ticket_code="BADGEOPEN", status="OPEN"))
        db.add(models.SupportTicket(ticket_code="BADGECLOSED", status="CLOSED"))
        db.commit()
    finally:
        db.close()

    monkeypatch.setenv("ADMIN_PASSWORD", "badge-fixture-password")
    client = app.test_client()
    denied = client.get("/api/admin/stats?view=badges")
    assert denied.status_code == 401
    assert "no-store" in denied.headers.get("Cache-Control", "")
    assert client.post("/api/admin/login", json={"password": "badge-fixture-password"}).status_code == 200

    monkeypatch.setattr(models, "get_profit_summary", lambda *_a, **_kw: {})
    monkeypatch.setattr(models, "get_traffic_analytics_summary", lambda *_a, **_kw: {})
    full = client.get("/api/admin/stats")
    assert full.status_code == 200
    expected = full.get_json()
    assert expected["counts"]["gifts"] == 10
    assert expected["counts"]["inbox_open"] == 1

    def fail_if_called(*_a, **_kw):
        pytest.fail("Badge-only request must not compute profit or traffic")

    monkeypatch.setattr(models, "get_profit_summary", fail_if_called)
    monkeypatch.setattr(models, "get_traffic_analytics_summary", fail_if_called)
    response = client.get("/api/admin/stats?view=badges")
    assert response.status_code == 200
    assert "private" in response.headers.get("Cache-Control", "")
    assert "no-store" in response.headers.get("Cache-Control", "")
    badge = response.get_json()
    assert badge["counts"] == expected["counts"]
    assert badge["status_counts"] == expected["status_counts"]
    assert set(badge) == {"ok", "success", "view", "counts", "status_counts"}
