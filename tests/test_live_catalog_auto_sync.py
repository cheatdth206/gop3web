import copy
import json
import re
import sys
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from admin_helpers import arm_admin_csrf
import requests
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod
from config_manager import config_manager
import models
import routes.orders as orders_routes
import services.bank as bank_mod
import services.partners as partners


_HEX12_RE = re.compile(r"^[0-9a-f]{12}$")
_HHMMSS_RE = re.compile(r"^\d{2}:\d{2}:\d{2}$")


def _base_wave2_config() -> dict:
    return {
        "site_name": "DTHub",
        "site_title": "DTHub Test",
        "services_enabled": {
            "chungsuc": True,
            "hotlike": True,
            "locket": True,
            "mxh": True,
            "premium": True,
        },
        "payment": {
            "bank_id": "970454",
            "bank_name": "BVBank",
            "account_number": "99ZP123456",
            "account_name": "DTH TEST",
        },
        "locket_packages": {
            "with_dns": {"name": "Giữ Gold (Vĩnh Viễn)", "price": 30000, "enabled": True},
            "no_dns": {"name": "Không Giữ Gold", "price": 10000, "enabled": True},
        },
        "chungsuc_packages": {
            "full_3_ruong": {"name": "Full 3 Rương", "price": 25000, "enabled": True, "turns": 340},
        },
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "markup_percent": 200,
                "price_tiers": [{"quantity": 2000, "provider_cost": 2000}],
            },
            "moment": {
                "enabled": True,
                "min_quantity": 2000,
                "markup_percent": 200,
                "price_tiers": [{"quantity": 2000, "provider_cost": 2000}],
            },
        },
        "sale_campaign": {
            "enabled": False,
            "discount_percent": 0,
            "start_time": None,
            "end_time": None,
        },
        "margin_guard": {
            "enabled": True,
            "min_margin_pct": 25.0,
            "round_step": 500,
            "action_mode": "auto_raise",
        },
        "tangtim": {
            "enabled": True,
            "api_url": "https://tangtim.test/api/v2",
            "api_key": "tt_wave2_test_key",
            "margin_percent": 50.0,
            "usd_rate": 25000.0,
        },
        "autonhanh": {
            "api_token": "an_wave2_test_token",
        },
        "vip_tiers": [
            {"min_spent": 50000, "discount_pct": 4, "tier": "SILVER_C", "name": "Bạc Custom", "badge_color": "#94a3b8"},
            {"min_spent": 150000, "discount_pct": 9, "tier": "GOLD_C", "name": "Vàng Custom", "badge_color": "#f59e0b"},
            {"min_spent": 500000, "discount_pct": 15, "tier": "DIAMOND_C", "name": "Kim Cương Custom", "badge_color": "#38bdf8"},
        ],
        "services": [
            {
                "service_id": "101",
                "name": "Tăng Tim TikTok Việt",
                "category": "TikTok",
                "platform": "tiktok",
                "action": "like",
                "active": True,
                "admin_disabled": False,
                "upstream_available": True,
                "min": 1000,
                "raw_min": 100,
                "max": 50000,
                "rate_usd_per_1k": 0.4,
                "base_price": 10.0,
                "cost_price": 10.0,
                "price_per_unit": 15.0,
                "price_per_1k": 15000,
            },
            {
                "service_id": "102",
                "name": "Sub YouTube VIP",
                "category": "YouTube",
                "platform": "youtube",
                "action": "follow",
                "active": False,
                "admin_disabled": True,
                "upstream_available": True,
                "min": 1000,
                "raw_min": 100,
                "max": 20000,
                "rate_usd_per_1k": 0.8,
                "base_price": 20.0,
                "cost_price": 20.0,
                "price_per_unit": 30.0,
                "price_per_1k": 30000,
            },
            {
                "service_id": "103",
                "name": "Follow Instagram Siêu Nhanh",
                "category": "Instagram",
                "platform": "instagram",
                "action": "follow",
                "active": True,
                "admin_disabled": False,
                "upstream_available": True,
                "min": 1000,
                "raw_min": 100,
                "max": 30000,
                "rate_usd_per_1k": 0.48,
                "base_price": 12.0,
                "cost_price": 12.0,
                "price_per_unit": 18.0,
                "price_per_1k": 18000,
            },
        ],
        "featured_packages": [],
        "premium_services": {
            "youtube": {
                "name": "YouTube Premium",
                "enabled": True,
                "active": True,
                "packages": {
                    "yt_1m": {"name": "YouTube 1 Tháng", "price": 35000, "active": True, "enabled": True},
                },
            }
        },
    }


@pytest.fixture()
def isolated_wave2_env(tmp_path, monkeypatch):
    """Fully isolated SQLite DB + temp config.json preserving app._ORIGINAL_LOAD_CONFIG so RAM caches work like prod."""
    db_file = tmp_path / f"wave2_live_sync_{uuid.uuid4().hex[:8]}.db"
    temp_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(temp_engine, "connect")
    def _pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()

    temp_session = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=temp_engine))
    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))
    models.Base.metadata.create_all(bind=temp_engine)

    cfg_file = tmp_path / "config.json"
    init_cfg = app_mod._apply_config_defaults(_base_wave2_config())
    cfg_file.write_text(json.dumps(init_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    monkeypatch.setattr(app_mod, "CONFIG_FILE", str(cfg_file))
    monkeypatch.setattr(config_manager, "config_path", str(cfg_file))
    if hasattr(app_mod, "sync_file_to_github_now"):
        monkeypatch.setattr(app_mod, "sync_file_to_github_now", lambda *a, **k: True)
    if hasattr(config_manager, "_sync_github_async"):
        monkeypatch.setattr(config_manager, "_sync_github_async", lambda *a, **k: None)

    monkeypatch.setenv("ADMIN_PASSWORD", "wave2-test-admin-pw")
    monkeypatch.delenv("VERCEL", raising=False)

    # Clear all config / RAM / sync caches cleanly before test
    config_manager._data = None
    config_manager._last_load_time = 0
    if hasattr(config_manager, "_last_disk_mtime"):
        config_manager._last_disk_mtime = 0
    app_mod._config_cache_mem = None
    app_mod._config_cache_ts = 0
    app_mod.invalidate_runtime_caches()
    orders_routes.invalidate_leaderboard_cache()
    partners.reset_catalog_sync_state(clear_db=True)
    with partners._autonanh_service_status_lock:
        partners._autonanh_service_status_cache.clear()

    # Seed isolated DB & temp config.json with unified defaults so config_manager & app.load_config match 100%
    config_manager.save_config(copy.deepcopy(init_cfg), sync_github=False)
    unified_cfg = app_mod._apply_config_defaults(copy.deepcopy(config_manager.load_config()))
    config_manager.save_config(copy.deepcopy(unified_cfg), sync_github=False)
    app_mod.save_config(copy.deepcopy(unified_cfg), sync_github=False)
    config_manager._data = copy.deepcopy(unified_cfg)
    app_mod.invalidate_runtime_caches()
    partners.reset_catalog_sync_state(clear_db=True)

    app_mod.app.config["TESTING"] = True
    public_client = app_mod.app.test_client()
    admin_client = app_mod.app.test_client()

    yield {
        "client": public_client,
        "admin_client": admin_client,
        "cfg_file": cfg_file,
        "session_factory": temp_session,
    }

    partners.reset_catalog_sync_state(clear_db=False)
    with partners._autonanh_service_status_lock:
        partners._autonanh_service_status_cache.clear()
    app_mod._config_cache_mem = None
    app_mod._config_cache_ts = 0
    app_mod.invalidate_runtime_caches()
    orders_routes.invalidate_leaderboard_cache()
    config_manager._data = None
    config_manager._last_load_time = 0
    temp_session.remove()
    temp_engine.dispose()


class _FakeResp:
    def __init__(self, status_code=200, payload=None, json_exc=None):
        self.status_code = status_code
        self._payload = payload
        self._json_exc = json_exc
        self.text = json.dumps(payload, ensure_ascii=False) if payload is not None else ""

    def json(self):
        if self._json_exc:
            raise self._json_exc
        return self._payload


# ==============================================================================
# 1. auto_sync_partner_catalog_if_stale (MXH DISAPPEAR / REAPPEAR / ADMIN_DISABLED / MARGIN GUARD / ERROR)
# ==============================================================================


def test_auto_sync_mxh_disappear_reappear_admin_disabled_margin_guard_and_error_safety(
    isolated_wave2_env, monkeypatch
):
    client = isolated_wave2_env["client"]

    # Stub AutoNhanh to healthy no-op so this test isolates TangTim MXH behavior
    monkeypatch.setattr(
        partners,
        "_sync_autonhanh_catalog_maintenance",
        lambda cfg, timeout=4.0: {"ok": True, "skipped": False, "changed": False},
    )

    ver_initial = partners.get_catalog_version()
    assert _HEX12_RE.match(ver_initial)

    # Confirm initial /api/mxh/services exposes 101 and 103, hides admin_disabled 102
    r0 = client.get("/api/mxh/services")
    assert r0.status_code == 200
    ids0 = {str(s["service_id"]) for s in r0.get_json()["services"]}
    assert ids0 == {"101", "103"}
    assert r0.get_json()["catalog_version"] == ver_initial

    # --- PASS A: 102 & 103 disappear upstream; 101 cost spikes above old selling price (15đ -> cost 30đ) ---
    recorded_timeouts = []
    upstream_state = {
        "mode": "pass_a",
        "calls": 0,
    }

    def _fake_pooled_post(url, data=None, requests_mod=None, timeout=None, **kw):
        upstream_state["calls"] += 1
        recorded_timeouts.append(timeout)
        mode = upstream_state["mode"]
        if mode == "pass_a":
            # rate=1.2 USD/1k * 25000 / 1000 = 30.0đ/unit (> old selling price 15.0đ!)
            return _FakeResp(
                200,
                [
                    {"service": "101", "name": "English Upstream Name", "rate": "1.20", "min": "500", "max": "99999"},
                ],
            )
        if mode == "pass_c":
            # 102 and 103 reappear upstream
            return _FakeResp(
                200,
                [
                    {"service": "101", "name": "English Upstream Name", "rate": "1.20", "min": "500", "max": "99999"},
                    {"service": "102", "name": "YT Sub Upstream", "rate": "0.80", "min": "100", "max": "20000"},
                    {"service": "103", "name": "IG Follow Upstream", "rate": "0.48", "min": "100", "max": "35000"},
                ],
            )
        if mode == "timeout_error":
            raise requests.Timeout("Simulated TangTim timeout")
        if mode == "http_502":
            return _FakeResp(502, {"error": "Bad Gateway"})
        return _FakeResp(200, [])

    monkeypatch.setattr(partners, "pooled_post", _fake_pooled_post)

    res_a = partners.auto_sync_partner_catalog_if_stale(max_age_seconds=600, force=True)
    assert res_a["ok"] is True
    assert res_a["ran"] is True
    assert res_a["changed"] is True
    assert res_a["mxh"]["unavailable_count"] >= 1
    assert res_a["mxh"]["margin_guard_raised"] >= 1
    assert recorded_timeouts and all(t is not None and float(t) <= 4.5 for t in recorded_timeouts)

    ver_after_a = res_a["catalog_version"]
    assert _HEX12_RE.match(ver_after_a)
    assert ver_after_a != ver_initial

    cfg_a = config_manager.load_config()
    by_id_a = {str(s["service_id"]): s for s in cfg_a["services"]}
    assert set(by_id_a.keys()) == {"101", "102", "103"}  # Disappeared rows preserved, never deleted!

    # 101: Vietnamese display name preserved, cost updated to 30.0, Margin Guard raised selling price strictly > cost
    s101 = by_id_a["101"]
    assert s101["name"] == "Tăng Tim TikTok Việt"
    assert s101["cost_price"] == pytest.approx(30.0, abs=1e-3)
    assert s101["price_per_unit"] > s101["cost_price"]
    assert s101["price_per_1k"] > int(s101["cost_price"] * 1000)
    assert s101["max"] == 99999

    # 103: disappeared -> upstream_available=False & hidden from customer /api/mxh/services
    assert by_id_a["103"]["upstream_available"] is False
    assert by_id_a["103"]["active"] is False

    # 102: disappeared & still remembers admin_disabled=True
    assert by_id_a["102"]["upstream_available"] is False
    assert by_id_a["102"]["admin_disabled"] is True
    assert by_id_a["102"]["active"] is False

    # Public /api/mxh/services MUST immediately reflect cache invalidation & hide 103 (only 101 visible)
    r_a = client.get("/api/mxh/services")
    assert r_a.status_code == 200
    assert "Set-Cookie" not in r_a.headers
    body_a = r_a.get_json()
    assert {str(s["service_id"]) for s in body_a["services"]} == {"101"}
    assert body_a["catalog_version"] == ver_after_a

    # --- PASS B: Freshness cooldown guard (600s) skips duplicate sync ---
    calls_before_b = upstream_state["calls"]
    res_b = partners.auto_sync_partner_catalog_if_stale(max_age_seconds=600, force=False)
    assert res_b["skipped"] is True
    assert res_b["reason"] == "fresh"
    assert upstream_state["calls"] == calls_before_b

    # --- PASS C: 102 & 103 reappear upstream -> 103 auto-enables, 102 stays disabled due to admin_disabled=True ---
    upstream_state["mode"] = "pass_c"
    res_c = partners.auto_sync_partner_catalog_if_stale(max_age_seconds=600, force=True)
    assert res_c["ok"] is True
    assert res_c["changed"] is True
    assert res_c["mxh"]["reappeared_count"] == 2
    ver_after_c = res_c["catalog_version"]
    assert ver_after_c != ver_after_a

    cfg_c = config_manager.load_config()
    by_id_c = {str(s["service_id"]): s for s in cfg_c["services"]}
    assert by_id_c["103"]["upstream_available"] is True
    assert by_id_c["103"]["active"] is True
    assert by_id_c["103"]["max"] == 35000
    assert by_id_c["102"]["upstream_available"] is True
    assert by_id_c["102"]["admin_disabled"] is True
    assert by_id_c["102"]["active"] is False  # NEVER re-enable admin-disabled service!

    r_c = client.get("/api/mxh/services")
    assert r_c.status_code == 200
    body_c = r_c.get_json()
    assert {str(s["service_id"]) for s in body_c["services"]} == {"101", "103"}
    assert body_c["catalog_version"] == ver_after_c

    # --- PASS D: Network Timeout / HTTP 502 / Empty Payload preserve existing catalog 100% unchanged ---
    snap_before_err = copy.deepcopy(config_manager.load_config()["services"])
    for err_mode in ("timeout_error", "http_502", "empty"):
        upstream_state["mode"] = err_mode
        res_err = partners.auto_sync_partner_catalog_if_stale(max_age_seconds=600, force=True)
        assert res_err["mxh"]["ok"] is False
        assert res_err["mxh"]["changed"] is False
        assert config_manager.load_config()["services"] == snap_before_err
        assert partners.get_catalog_version() == ver_after_c

    # --- PASS E: Atomic in-process lock prevents concurrent duplicate sync ---
    assert partners._catalog_sync_lock.acquire(blocking=False)
    try:
        res_locked = partners.auto_sync_partner_catalog_if_stale(max_age_seconds=600, force=True)
        assert res_locked["skipped"] is True
        assert res_locked["reason"] == "in_progress"
    finally:
        partners._catalog_sync_lock.release()


# ==============================================================================
# 2. AutoNhanh MAINTENANCE SYNC (fire / moment / chung_suc)
# ==============================================================================


def test_auto_sync_autonhanh_maintenance_fire_moment_chung_suc(isolated_wave2_env, monkeypatch):
    # Skip TangTim in this test to focus strictly on AutoNhanh maintenance sync
    monkeypatch.setattr(
        partners,
        "_sync_tangtim_catalog_services",
        lambda cfg, timeout=4.0: {"ok": False, "skipped": True, "changed": False},
    )
    monkeypatch.setattr(
        partners,
        "_autonanh_headers",
        lambda cfg, force_login=False: ({"x-api-token": "an_wave2_test_token"}, "api_token", None),
    )

    an_mode = {"state": "maint"}
    an_timeouts = []

    def _fake_pooled_get(url, headers=None, requests_mod=None, timeout=None, **kw):
        an_timeouts.append(timeout)
        if an_mode["state"] == "maint":
            return _FakeResp(
                200,
                {
                    "services": [
                        {"code": "FOLLOWHOT", "isActive": False, "isMaintenance": True, "maintenanceReason": "Bảo trì Hot Lửa"},
                        {"code": "POSTLIKE", "isActive": True, "isMaintenance": False},
                        {"code": "CHUNGSUC", "isActive": False, "isMaintenance": True, "maintenanceReason": "Bảo trì Chung Sức"},
                    ]
                },
            )
        if an_mode["state"] == "recovered":
            return _FakeResp(
                200,
                {
                    "services": [
                        {"code": "FOLLOWHOT", "isActive": True, "isMaintenance": False},
                        {"code": "POSTLIKE", "isActive": True, "isMaintenance": False},
                        {"code": "CHUNGSUC", "isActive": True, "isMaintenance": False},
                    ]
                },
            )
        raise requests.ConnectionError("Simulated AutoNhanh network error")

    monkeypatch.setattr(partners, "pooled_get", _fake_pooled_get)

    ver_0 = partners.get_catalog_version()

    # 1) Maintenance detected for fire + chung_suc, moment stays active
    res_m = partners.auto_sync_partner_catalog_if_stale(max_age_seconds=600, force=True)
    assert res_m["ok"] is True
    assert res_m["changed"] is True
    assert res_m["autonhanh"]["ok"] is True
    assert res_m["autonhanh"]["changed"] is True
    assert res_m["autonhanh"]["fire_maintenance"] is True
    assert res_m["autonhanh"]["moment_maintenance"] is False
    assert res_m["autonhanh"]["chung_suc_maintenance"] is True
    assert an_timeouts and all(t is not None and float(t) <= 4.5 for t in an_timeouts)

    db_state_m = models.get_hotlike_maintenance_state()
    assert db_state_m["fire_maintenance"] is True
    assert db_state_m["moment_maintenance"] is False
    assert db_state_m["chung_suc_maintenance"] is True
    ver_m = res_m["catalog_version"]
    assert ver_m != ver_0

    # 2) Network error preserves existing maintenance state unchanged
    an_mode["state"] = "error"
    res_e = partners.auto_sync_partner_catalog_if_stale(max_age_seconds=600, force=True)
    db_state_e = models.get_hotlike_maintenance_state()
    assert db_state_e["fire_maintenance"] is True
    assert db_state_e["moment_maintenance"] is False
    assert db_state_e["chung_suc_maintenance"] is True
    assert res_e["catalog_version"] == ver_m

    # 3) Recovery clears maintenance flags cleanly & updates catalog_version
    an_mode["state"] = "recovered"
    res_r = partners.auto_sync_partner_catalog_if_stale(max_age_seconds=600, force=True)
    assert res_r["ok"] is True
    assert res_r["changed"] is True
    assert res_r["autonhanh"]["fire_maintenance"] is False
    assert res_r["autonhanh"]["moment_maintenance"] is False
    assert res_r["autonhanh"]["chung_suc_maintenance"] is False
    assert res_r["catalog_version"] != ver_m


# ==============================================================================
# 3. ADMIN PRICE / VISIBILITY / FLASH SALE -> IMMEDIATE RAM INVALIDATION & catalog_version (0 Set-Cookie)
# ==============================================================================


def test_admin_price_visibility_flash_sale_invalidate_ram_cache_and_zero_set_cookie(isolated_wave2_env):
    pub_client = isolated_wave2_env["client"]
    admin_client = isolated_wave2_env["admin_client"]
    hdr = {"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"}

    assert (
        admin_client.post("/api/admin/login", json={"password": "wave2-test-admin-pw"}, headers=hdr).status_code == 200
    )
    arm_admin_csrf(admin_client)

    public_endpoints = [
        "/api/public/config",
        "/api/public/home-feed",
        "/api/mxh/services",
        "/api/public/services",
    ]

    def _fetch_all_versions():
        versions = {}
        payloads = {}
        for ep in public_endpoints:
            resp = pub_client.get(ep)
            assert resp.status_code == 200, (ep, resp.get_data(as_text=True))
            assert "Set-Cookie" not in resp.headers, f"Public endpoint {ep} emitted Set-Cookie!"
            data = resp.get_json()
            cv = data.get("catalog_version")
            assert isinstance(cv, str) and _HEX12_RE.match(cv), (ep, cv)
            versions[ep] = cv
            payloads[ep] = data
            if ep in ("/api/mxh/services", "/api/public/services"):
                cc = resp.headers.get("Cache-Control", "")
                assert "public" in cc and "max-age=10" in cc and "s-maxage=25" in cc and "stale-while-revalidate=45" in cc, (ep, cc)
        assert len(set(versions.values())) == 1, f"catalog_version mismatch across endpoints: {versions}"
        return next(iter(versions.values())), payloads

    # Warm RAM caches
    v0, _ = _fetch_all_versions()
    assert "public:config" in app_mod._RAM_CACHE
    assert "public:services_catalog" in app_mod._RAM_CACHE
    assert "public:mxh_services" in app_mod._RAM_CACHE

    # 3A. Admin updates Locket selling price -> immediate RAM cache invalidation & new catalog_version
    r_p = admin_client.post(
        "/api/admin/locket/price",
        json={"package_id": "with_dns", "price": 35000},
        headers=hdr,
    )
    assert r_p.status_code == 200, r_p.get_data(as_text=True)

    v1, payloads_1 = _fetch_all_versions()
    assert v1 != v0
    assert payloads_1["/api/public/services"]["catalog"]["locket"]["packages"]["with_dns"]["price"] == 35000

    # 3B. Admin toggles service visibility (chungsuc -> False) -> immediate RAM invalidation & new catalog_version
    r_vis = admin_client.post(
        "/api/admin/services-toggle",
        json={"chungsuc": False},
        headers=hdr,
    )
    assert r_vis.status_code == 200, r_vis.get_data(as_text=True)

    v2, payloads_2 = _fetch_all_versions()
    assert v2 != v1
    assert payloads_2["/api/public/config"]["services_enabled"]["chungsuc"] is False

    # 3C. Admin enables Flash Sale (sale_campaign) -> immediate RAM invalidation & new catalog_version
    r_sale = admin_client.post(
        "/api/admin/sale/save",
        json={
            "enabled": True,
            "discount_percent": 15,
            "duration_days": 5,
        },
        headers=hdr,
    )
    assert r_sale.status_code == 200, r_sale.get_data(as_text=True)

    v3, payloads_3 = _fetch_all_versions()
    assert v3 != v2
    assert payloads_3["/api/public/config"]["is_sale"] is True
    assert int(payloads_3["/api/public/config"]["sale_discount"]) == 15
    assert payloads_3["/api/mxh/services"]["is_sale"] is True


# ==============================================================================
# 4. /api/public/leaderboard REAL-TIME STATUSES, DYNAMIC VIP, ?fresh=1, ZERO Set-Cookie
# ==============================================================================


def test_public_leaderboard_realtime_statuses_dynamic_vip_fresh_bypass_and_zero_cookie(isolated_wave2_env):
    client = isolated_wave2_env["client"]
    now_vn = models.now_gmt7()
    prev_month_dt = now_vn.replace(day=1) - timedelta(days=5)

    def _add_order(db, oid, zalo, amount, status, dt):
        db.add(
            models.Order(
                order_id=oid,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold",
                amount=amount,
                amount_formatted=f"{amount:,}đ",
                status=status,
                partner_status="OK",
                zalo=zalo,
                username=f"u_{oid.lower()}",
                target=f"u_{oid.lower()}",
                token=uuid.uuid4().hex[:16],
                created_at=dt,
                paid_at=dt if status in orders_routes.LEADERBOARD_PAID_STATUSES else None,
            )
        )

    db = models.SessionLocal()
    try:
        # User A (current month): sum across all 6 Wave 2 paid statuses = 170,000đ -> "Vàng Custom" (9%)
        _add_order(db, "LBA1", "0901112221", 60000, "PAID", now_vn)
        _add_order(db, "LBA2", "0901112221", 40000, "DISPATCHING", now_vn)
        _add_order(db, "LBA3", "0901112221", 30000, "PROCESSING", now_vn)
        _add_order(db, "LBA4", "0901112221", 20000, "WAITING_DELIVERY", now_vn)
        _add_order(db, "LBA5", "0901112221", 10000, "COMPLETED", now_vn)
        _add_order(db, "LBA6", "0901112221", 10000, "SUCCESS", now_vn)

        # User B (previous month): 600,000đ -> in all_time ONLY, "Kim Cương Custom" (15%)
        _add_order(db, "LBB1", "0902223332", 600000, "COMPLETED", prev_month_dt)

        # User C: ALL excluded statuses + 0đ -> MUST NEVER appear
        _add_order(db, "LBC1", "0903334443", 999000, "PENDING", now_vn)
        _add_order(db, "LBC2", "0903334443", 999000, "CANCELLED", now_vn)
        _add_order(db, "LBC3", "0903334443", 999000, "EXPIRED", now_vn)
        _add_order(db, "LBC4", "0903334443", 999000, "REFUNDED", now_vn)
        _add_order(db, "LBC5", "0903334443", 0, "COMPLETED", now_vn)
        db.commit()
    finally:
        db.close()

    # 4A. Month leaderboard + Edge Cache-Control + GMT+7 HH:MM:SS + 0 Set-Cookie + phone masking
    r_month = client.get("/api/public/leaderboard?period=month")
    assert r_month.status_code == 200
    assert "Set-Cookie" not in r_month.headers
    cc_m = r_month.headers.get("Cache-Control", "")
    assert "public" in cc_m and "max-age=5" in cc_m and "s-maxage=15" in cc_m and "stale-while-revalidate=30" in cc_m

    raw_m = r_month.get_data(as_text=True)
    assert "0901112221" not in raw_m and "0902223332" not in raw_m and "0903334443" not in raw_m

    dm = r_month.get_json()
    assert _HHMMSS_RE.match(str(dm.get("updated_at") or ""))
    assert len(dm["month"]) == 1
    assert dm["month"][0]["masked_phone"] == "090***221"
    assert dm["month"][0]["total_spent"] == 170000
    assert dm["month"][0]["vip_tier"] == "Vàng Custom"
    assert dm["month"][0]["vip_discount_pct"] == 9

    # 4B. All-time leaderboard: User B (600k, Kim Cương Custom 15%) > User A (170k, Vàng Custom 9%); User C excluded
    r_all = client.get("/api/public/leaderboard?period=all")
    assert r_all.status_code == 200
    assert "Set-Cookie" not in r_all.headers
    da = r_all.get_json()
    assert len(da["items"]) == 2
    assert da["items"][0]["masked_phone"] == "090***332"
    assert da["items"][0]["total_spent"] == 600000
    assert da["items"][0]["vip_tier"] == "Kim Cương Custom"
    assert da["items"][0]["vip_discount_pct"] == 15
    assert da["items"][1]["masked_phone"] == "090***221"
    assert da["items"][1]["total_spent"] == 170000

    # 4C. ?fresh=1 immediately bypasses 10s RAM cache & emits private, no-store, 0 Set-Cookie
    db = models.SessionLocal()
    try:
        _add_order(db, "LBD1", "0904445554", 300000, "PAID", now_vn)
        db.commit()
    finally:
        db.close()

    r_cached = client.get("/api/public/leaderboard?period=month")
    assert r_cached.status_code == 200
    assert len(r_cached.get_json()["month"]) == 1  # Still reading 10s RAM cache

    r_fresh = client.get("/api/public/leaderboard?period=month&fresh=1")
    assert r_fresh.status_code == 200
    assert "Set-Cookie" not in r_fresh.headers
    cc_f = r_fresh.headers.get("Cache-Control", "")
    assert "private" in cc_f and "no-store" in cc_f
    df = r_fresh.get_json()
    assert df["month"][0]["masked_phone"] == "090***554"
    assert df["month"][0]["total_spent"] == 300000
    assert df["month"][0]["vip_tier"] == "Vàng Custom"

    # 4D. Bank payment match invalidation immediately updates cached leaderboard (even without ?fresh=1)
    db = models.SessionLocal()
    try:
        _add_order(db, "LBE1", "0905556665", 520000, "PAID", now_vn)
        db.commit()
    finally:
        db.close()

    bank_mod._invalidate_leaderboard_cache_safe()
    r_after_inv = client.get("/api/public/leaderboard?period=month")
    assert r_after_inv.status_code == 200
    assert "Set-Cookie" not in r_after_inv.headers
    di = r_after_inv.get_json()
    assert di["month"][0]["masked_phone"] == "090***665"
    assert di["month"][0]["total_spent"] == 520000
    assert di["month"][0]["vip_tier"] == "Kim Cương Custom"
    assert di["month"][0]["vip_discount_pct"] == 15


# ==============================================================================
# 5. vercel.json VALID JSON, excludeFiles <= 256 CHARS, EXACT EDGE CACHE HEADERS
# ==============================================================================


def test_vercel_json_valid_exclude_files_and_exact_edge_cache_rules():
    vj_path = ROOT_DIR / "vercel.json"
    data = json.loads(vj_path.read_text(encoding="utf-8"))

    exclude_files = data["functions"]["api/index.py"]["excludeFiles"]
    assert isinstance(exclude_files, str) and 0 < len(exclude_files) <= 256

    headers = data.get("headers") or []

    def _resolve_vercel_cc(path: str, query_keys: set[str] | None = None) -> str:
        qkeys = query_keys or set()
        resolved = ""
        for rule in headers:
            src = rule.get("source") or ""
            if not re.fullmatch(src, path):
                continue
            missing_ok = True
            for cond in rule.get("missing") or []:
                if cond.get("type") == "query" and cond.get("key") in qkeys:
                    missing_ok = False
                    break
            if not missing_ok:
                continue
            for h in rule.get("headers") or []:
                if str(h.get("key") or "").lower() == "cache-control":
                    resolved = str(h.get("value") or "")
        return resolved

    # /api/public/leaderboard: 5/15/30 normally, private no-store when ?fresh=1
    assert (
        _resolve_vercel_cc("/api/public/leaderboard")
        == "public, max-age=5, s-maxage=15, stale-while-revalidate=30"
    )
    assert "private" in _resolve_vercel_cc("/api/public/leaderboard", {"fresh"})
    assert "no-store" in _resolve_vercel_cc("/api/public/leaderboard", {"fresh"})

    # Catalog endpoints: 10/25/45 normally, private no-store when ?fresh=1
    for cat_path in (
        "/api/mxh/services",
        "/api/public/services",
        "/api/packages",
        "/api/chungsuc/packages",
        "/api/premium/services",
    ):
        assert (
            _resolve_vercel_cc(cat_path)
            == "public, max-age=10, s-maxage=25, stale-while-revalidate=45"
        ), cat_path
        cc_fresh = _resolve_vercel_cc(cat_path, {"fresh"})
        assert "private" in cc_fresh and "no-store" in cc_fresh, (cat_path, cc_fresh)

    # Sensitive admin/api routes remain private, no-store
    for priv_path in ("/api/admin/orders", "/api/v1/test", "/admin/settings", "/pay/abc"):
        cc_priv = _resolve_vercel_cc(priv_path)
        assert "private" in cc_priv and "no-store" in cc_priv, (priv_path, cc_priv)
