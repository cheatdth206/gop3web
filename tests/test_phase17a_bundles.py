"""
Phase 17A — Track 1B Regression & Concurrency Suite for Dynamic Bundle Builder:
1. Slug normalization, item validation, provider/partner scrubbing, and exact
   Hamilton proportional promo-price allocation (`sum(child.amount) == promo_price`).
2. Admin Auth (`401`), CSRF (`403`), `/admin/bundles` HTML studio render, and full
   Admin CRUD lifecycle (`POST` / `GET` / `PUT` / `POST /toggle` / `DELETE`).
3. Public Combo checkout (`POST /api/bundles/order`): strict Zalo validation (`^0[35789]\\d{8}$`),
   per-item target validation, optional firewall hook, 1 single VietQR (`CARTB...`
   compatible with bank auto-reconciliation), 1 `CartBatch`, N child `Order`s,
   N `BundleOrderMap` records, zero raw phone / provider leakage.
4. Strictly idempotent `dispatch_bundle_children()`: 2nd call dispatches 0 times,
   5x concurrent race dispatches each child strictly once, partial failure + `force=True`
   retries only failed children.

All tests run against an isolated WAL SQLite DB in `tmp_path` (0 production DB touches,
0 `gop3web/data/*` mirror writes, 0 ResourceWarnings).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import sys
import types

import pytest
from admin_helpers import arm_admin_csrf
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_module  # noqa: E402
import models  # noqa: E402
import routes.orders as orders_routes  # noqa: E402
import services.bank as bank_svc  # noqa: E402
from services import bundle_service  # noqa: E402
import services.fulfillment as fulfill_svc  # noqa: E402
import services.telegram_bot as tg_svc  # noqa: E402


ADMIN_HDR = {
    "Origin": "http://localhost",
    "X-Requested-With": "XMLHttpRequest",
}


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    """Isolated WAL SQLite DB + authenticated Flask admin client + public client."""
    db_file = tmp_path / "phase17a_bundles.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    temp_engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(temp_engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    temp_session_local = scoped_session(
        sessionmaker(autocommit=False, autoflush=False, bind=temp_engine)
    )

    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session_local)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))

    models.Base.metadata.create_all(bind=temp_engine)

    # Reset per-IP rate limit tracker across tests
    monkeypatch.setattr(orders_routes, "_order_ip_tracker", {})
    monkeypatch.setenv("ADMIN_PASSWORD", "phase17a-bundle-admin-pw")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")
    monkeypatch.setenv("CF_TURNSTILE_SECRET_KEY", "")

    app_module.app.config["TESTING"] = True

    def _make_admin_client():
        c = app_module.app.test_client()
        resp = c.post(
            "/api/admin/login",
            json={"password": "phase17a-bundle-admin-pw"},
            headers=ADMIN_HDR,
        )
        assert resp.status_code == 200, f"Admin login failed: {resp.get_data(as_text=True)}"
        arm_admin_csrf(c)
        return c

    admin_client = _make_admin_client()
    public_client = app_module.app.test_client()
    try:
        yield {
            "admin_client": admin_client,
            "public_client": public_client,
            "make_admin_client": _make_admin_client,
            "session_factory": temp_session_local,
            "engine": temp_engine,
            "tmp_path": tmp_path,
        }
    finally:
        temp_session_local.remove()
        temp_engine.dispose()


def _sample_three_items():
    return [
        {
            "service_type": "hotlike",
            "package_id": "fire",
            "package_name": "Tăng Hot Lửa 2.000",
            "quantity": 2000,
            "unit_price": 10000,
            "uid_required": True,
            "link_required": False,
            "username_required": False,
            "provider": "autonhanh",
            "cost_price": 4000,
        },
        {
            "service_type": "locket",
            "package_id": "with_dns",
            "package_name": "Locket Gold VIP (Có DNS)",
            "quantity": 1,
            "unit_price": 30000,
            "uid_required": False,
            "link_required": False,
            "username_required": True,
        },
        {
            "service_type": "mxh",
            "package_id": "901",
            "package_name": "1.000 Tim TikTok Siêu Nhanh",
            "quantity": 1000,
            "unit_price": 15000,
            "uid_required": False,
            "link_required": True,
            "username_required": False,
            "partner_id": "tangtim_secret",
        },
    ]


# ==============================================================================
# 1. UNIT TESTS — SLUG, SAVINGS, PROVIDER SCRUBBING & EXACT PRICE ALLOCATION
# ==============================================================================


def test_slug_normalization_and_savings():
    assert bundle_service.normalize_bundle_slug("Combo Tăng Hot & Locket Đỉnh Cao!") == "combo-tang-hot-locket-dinh-cao"
    assert bundle_service.normalize_bundle_slug("", fallback_title="Gói Ưu Đãi 24h") == "goi-uu-dai-24h"
    assert bundle_service.calculate_bundle_savings(55000, 39000) == (16000, 29)
    assert bundle_service.calculate_bundle_savings(30000, 35000) == (0, 0)


@pytest.mark.parametrize(
    "unit_prices,promo_price",
    [
        ([10000, 10000, 10000], 25000),
        ([10000, 30000, 15000], 37000),
        ([17000, 23000, 11000, 9000], 41111),
        ([0, 0, 0], 19999),
        ([50000, 0], 29000),
    ],
)
def test_allocate_bundle_promo_price_zero_drift(unit_prices, promo_price):
    items = [{"unit_price": p} for p in unit_prices]
    alloc = bundle_service.allocate_bundle_promo_price(items, promo_price)
    assert len(alloc) == len(unit_prices)
    assert all(isinstance(v, int) and v > 0 for v in alloc)
    assert sum(alloc) == promo_price


def test_item_validation_scrubs_provider_fields_and_brands():
    raw = [
        {
            "service_type": "hotlike",
            "package_id": "fire",
            "package_name": "Hot Lửa AutoNhanh + TangTim + TikWM",
            "quantity": 2000,
            "unit_price": 12000,
            "provider": "autonhanh",
            "partner_service_id": "999",
            "cost_price": 3000,
        }
    ]
    cleaned = bundle_service.validate_and_normalize_bundle_items(raw)
    assert len(cleaned) == 1
    item = cleaned[0]
    blob = json.dumps(item, ensure_ascii=False).lower()
    for forbidden in ("autonhanh", "tangtim", "tikwm", "provider", "partner", "cost_price"):
        assert forbidden not in blob


# ==============================================================================
# 2. ADMIN AUTH, CSRF, PAGE RENDER & CRUD LIFECYCLE
# ==============================================================================


def test_admin_auth_csrf_and_page_render(isolated_env):
    pub = isolated_env["public_client"]
    adm = isolated_env["admin_client"]

    # Unauthenticated API -> 401
    assert pub.get("/api/admin/bundles").status_code == 401
    assert pub.post("/api/admin/bundles", json={}, headers=ADMIN_HDR).status_code == 401
    assert pub.put("/api/admin/bundles/1", json={}, headers=ADMIN_HDR).status_code == 401
    assert pub.delete("/api/admin/bundles/1", headers=ADMIN_HDR).status_code == 401
    assert pub.post("/api/admin/bundles/1/toggle", json={}, headers=ADMIN_HDR).status_code == 401

    # Unauthenticated HTML page -> 302 login redirect
    r_redir = pub.get("/admin/bundles")
    assert r_redir.status_code == 302
    assert "/admin/login" in (r_redir.headers.get("Location") or "")

    # Authenticated HTML page -> 200 studio page
    r_page = adm.get("/admin/bundles")
    assert r_page.status_code == 200
    html_text = r_page.get_data(as_text=True)
    assert "bundleBuilderForm" in html_text
    assert "bundlesTable" in html_text
    assert "admin_bundles.js" in html_text

    # CSRF guard: browser request missing X-Requested-With -> 403
    r_csrf_missing = adm.post(
        "/api/admin/bundles",
        json={"title": "Test"},
        headers={"Origin": "http://localhost", "X-Requested-With": "", "X-Admin-CSRF": ""},
    )
    assert r_csrf_missing.status_code == 403

    # CSRF guard: cross-site Origin -> 403
    r_csrf_cross = adm.post(
        "/api/admin/bundles",
        json={"title": "Test"},
        headers={"Origin": "https://evil.example.com", "X-Requested-With": "XMLHttpRequest"},
    )
    assert r_csrf_cross.status_code == 403


def test_admin_bundle_crud_and_validation_fuzz(isolated_env):
    adm = isolated_env["admin_client"]

    # Fuzz invalid payloads -> clean 400 (never 500)
    for bad_body in ([], "str", 123, {"title": "No items", "items": [], "promo_price": 10000},
                     {"title": "Zero price", "items": _sample_three_items(), "promo_price": 0},
                     {"title": "Bad svc", "items": [{"service_type": "unknown", "package_id": "x"}], "promo_price": 10000}):
        r_bad = adm.post("/api/admin/bundles", json=bad_body, headers=ADMIN_HDR)
        assert r_bad.status_code == 400, f"Expected 400 for {bad_body!r}, got {r_bad.status_code}"

    # Create valid bundle
    r_create = adm.post(
        "/api/admin/bundles",
        json={
            "title": "Combo Siêu Tiết Kiệm 3 Trong 1",
            "slug": "Combo Siêu Tiết Kiệm!",
            "description": "Gồm Tăng Hot + Locket Gold + Tim TikTok",
            "items": _sample_three_items(),
            "promo_price": 37000,
            "sort_order": 5,
        },
        headers=ADMIN_HDR,
    )
    assert r_create.status_code == 201
    created = r_create.get_json()
    assert created["ok"] is True
    b = created["bundle"]
    bid = b["id"]
    assert b["slug"] == "combo-sieu-tiet-kiem"
    assert b["original_price"] == 55000
    assert b["promo_price"] == 37000
    assert b["savings_amount"] == 18000
    assert b["savings_pct"] == 33
    assert b["is_active"] is True
    assert len(b["items"]) == 3

    # Provider keywords stripped
    raw_create_str = json.dumps(created, ensure_ascii=False).lower()
    assert "autonhanh" not in raw_create_str
    assert "tangtim" not in raw_create_str
    assert "cost_price" not in raw_create_str

    # Duplicate slug -> 409
    r_dup = adm.post(
        "/api/admin/bundles",
        json={
            "title": "Combo Trùng Slug",
            "slug": "combo-sieu-tiet-kiem",
            "items": _sample_three_items()[:2],
            "promo_price": 25000,
        },
        headers=ADMIN_HDR,
    )
    assert r_dup.status_code == 409
    assert r_dup.get_json()["code"] == "DUPLICATE_SLUG"

    # List & search
    r_list = adm.get("/api/admin/bundles?status=active&q=locket")
    assert r_list.status_code == 200
    lj = r_list.get_json()
    assert len(lj["bundles"]) == 1
    assert lj["stats"]["total"] == 1
    assert lj["stats"]["active"] == 1

    # Update via PUT
    r_upd = adm.put(
        f"/api/admin/bundles/{bid}",
        json={"title": "Combo 3in1 Bản Nâng Cấp", "promo_price": 35000},
        headers=ADMIN_HDR,
    )
    assert r_upd.status_code == 200
    ub = r_upd.get_json()["bundle"]
    assert ub["title"] == "Combo 3in1 Bản Nâng Cấp"
    assert ub["promo_price"] == 35000
    assert ub["savings_amount"] == 20000

    # Toggle inactive -> active
    r_tog1 = adm.post(f"/api/admin/bundles/{bid}/toggle", json={}, headers=ADMIN_HDR)
    assert r_tog1.status_code == 200
    assert r_tog1.get_json()["bundle"]["is_active"] is False

    r_list_inact = adm.get("/api/admin/bundles?status=inactive")
    assert len(r_list_inact.get_json()["bundles"]) == 1

    r_tog2 = adm.post(f"/api/admin/bundles/{bid}/toggle", json={"is_active": True}, headers=ADMIN_HDR)
    assert r_tog2.status_code == 200
    assert r_tog2.get_json()["bundle"]["is_active"] is True

    # Delete -> 200, second delete -> 404
    r_del = adm.delete(f"/api/admin/bundles/{bid}", headers=ADMIN_HDR)
    assert r_del.status_code == 200
    assert r_del.get_json()["deleted_id"] == bid
    assert adm.delete(f"/api/admin/bundles/{bid}", headers=ADMIN_HDR).status_code == 404


# ==============================================================================
# 3. PUBLIC COMBO ORDER CREATION (1 VIETQR, EXACT ALLOCATION, VALIDATION, FIREWALL)
# ==============================================================================


def test_public_bundle_order_creation_single_qr_exact_sum_and_privacy(isolated_env, monkeypatch):
    # These pre-v2 scenarios deliberately exercise arbitrary legacy promo amounts.
    from services import partner_tiers
    monkeypatch.setattr(partner_tiers, "enabled", lambda cfg: False)
    adm = isolated_env["admin_client"]
    pub = isolated_env["public_client"]

    # Seed 3-item Combo with odd promo_price (37,001đ) to verify exact 0đ allocation drift
    r_c = adm.post(
        "/api/admin/bundles",
        json={
            "title": "Combo Pro 3 Món",
            "slug": "combo-pro-3-mon",
            "items": _sample_three_items(),
            "promo_price": 37001,
        },
        headers=ADMIN_HDR,
    )
    assert r_c.status_code == 201

    qr_calls = []

    def _fake_qr(amount, order_code):
        qr_calls.append((amount, order_code))
        return {
            "qr_url": f"data:image/png;base64,FAKEQR_{order_code}_{amount}",
            "bank_name": "BVBank - ZaloPay",
            "bank_number": "QA000000000001",
            "bank_holder_name": "QA TEST RECIPIENT",
        }

    tg_messages = []
    monkeypatch.setattr(bank_svc, "create_zalopay_qr", _fake_qr)
    monkeypatch.setattr(tg_svc, "send_telegram_msg", lambda msg, **kw: (tg_messages.append(msg), (True, "ok"))[1])

    # Invalid Zalo phone -> 400
    for bad_zalo in ("", "0123456789", "09123", "not-a-phone"):
        r_bad_z = pub.post(
            "/api/bundles/order",
            json={"privacy_consent": True,
                "bundle_slug": "combo-pro-3-mon",
                "zalo": bad_zalo,
                "targets_map": {
                    "0": "123456789",
                    "1": "dth.locket",
                    "2": "https://www.tiktok.com/@user/video/123456",
                },
            },
        )
        assert r_bad_z.status_code == 400, f"Expected 400 for Zalo {bad_zalo!r}"
    assert len(qr_calls) == 0

    # Reset IP rate limit tracker before testing target validation & valid checkout
    orders_routes._order_ip_tracker.clear()

    # Invalid Hotlike UID -> 400
    r_bad_uid = pub.post(
        "/api/bundles/order",
        json={"privacy_consent": True,
            "bundle_slug": "combo-pro-3-mon",
            "zalo": "0912345678",
            "targets_map": {
                "0": "abc_not_uid",
                "1": "dth.locket",
                "2": "https://www.tiktok.com/@user/video/123456",
            },
        },
    )
    assert r_bad_uid.status_code == 400
    assert r_bad_uid.get_json()["invalid_item_index"] == 0

    # Valid Combo checkout
    r_ok = pub.post(
        "/api/bundles/order",
        json={"privacy_consent": True,
            "bundle_slug": "combo-pro-3-mon",
            "zalo": "0912345678",
            "targets_map": {
                "hotlike": "84123456789",
                "locket": "@dth.locket",
                "mxh": "https://www.tiktok.com/@creator/video/7321987654321",
            },
        },
    )
    assert r_ok.status_code == 200, r_ok.get_data(as_text=True)
    body = r_ok.get_json()
    assert body["ok"] is True
    assert body["success"] is True
    assert body["is_bundle"] is True
    parent_code = body["order_id"]
    assert body["batch_code"] == parent_code
    assert re.fullmatch(r"CART[A-Z0-9]{4,10}", parent_code), f"Parent code {parent_code} must match bank CART regex"
    assert body["amount"] == 37001
    assert body["qr_url"] == f"data:image/png;base64,FAKEQR_{parent_code}_37001"
    assert body["bank_info"]["content"] == parent_code
    assert body["bank_info"]["amount"] == 37001
    assert len(body["children"]) == 3

    # Exactly ONE VietQR call was made
    assert qr_calls == [(37001, parent_code)]

    # Privacy & zero internal provider leak in public response
    raw_resp = json.dumps(body, ensure_ascii=False)
    assert "0912345678" not in raw_resp
    for forbidden in ("autonhanh", "tangtim", "tikwm"):
        assert forbidden not in raw_resp.lower()

    # Verify DB invariants: 1 CartBatch, 3 child Orders summing to EXACT promo_price, 3 BundleOrderMaps
    db = isolated_env["session_factory"]()
    try:
        cb = db.get(models.CartBatch, parent_code)
        assert cb is not None
        assert cb.total_amount == 37001
        assert cb.item_count == 3
        assert cb.status == "PENDING"

        children = (
            db.query(models.Order)
            .filter(models.Order.batch_code == parent_code)
            .order_by(models.Order.order_id.asc())
            .all()
        )
        assert len(children) == 3
        assert all(c.status == "PENDING" for c in children)
        assert sum(int(c.amount) for c in children) == 37001

        maps = (
            db.query(models.BundleOrderMap)
            .filter(models.BundleOrderMap.parent_order_code == parent_code)
            .order_by(models.BundleOrderMap.id.asc())
            .all()
        )
        assert len(maps) == 3
        assert [m.child_order_code for m in maps] == [c.order_id for c in children]
        assert all(m.status == "PENDING" for m in maps)
    finally:
        db.close()


def test_public_bundle_order_rejects_inactive_and_respects_optional_firewall(isolated_env, monkeypatch):
    adm = isolated_env["admin_client"]
    pub = isolated_env["public_client"]

    r_c = adm.post(
        "/api/admin/bundles",
        json={
            "title": "Combo Kiểm Tra Firewall",
            "slug": "combo-fw-test",
            "items": _sample_three_items()[:2],
            "promo_price": 29000,
            "is_active": False,
        },
        headers=ADMIN_HDR,
    )
    bid = r_c.get_json()["bundle"]["id"]

    # Inactive bundle rejected with 400
    r_inact = pub.post(
        "/api/bundles/order",
        json={"privacy_consent": True, "bundle_slug": "combo-fw-test", "zalo": "0918273645", "targets_map": {"0": "123456789", "1": "myuser"}},
    )
    assert r_inact.status_code == 400
    assert "tạm ngưng" in (r_inact.get_json().get("msg") or "").lower()

    # Nonexistent bundle -> 404
    r_nf = pub.post(
        "/api/bundles/order",
        json={"privacy_consent": True, "bundle_slug": "khong-ton-tai", "zalo": "0918273645", "targets_map": {}},
    )
    assert r_nf.status_code == 404

    # Activate bundle, then inject a mock `services.firewall_service` blocking the phone
    adm.post(f"/api/admin/bundles/{bid}/toggle", json={"is_active": True}, headers=ADMIN_HDR)
    fake_fw = types.ModuleType("services.firewall_service")
    fake_fw.check_firewall_block = lambda ip="", phone="", target="", db=None: (
        (True, "SĐT đang bị tường lửa chặn 24h.", {"rule_type": "phone", "value": phone})
        if phone == "0918273645"
        else (False, "", None)
    )
    monkeypatch.setitem(sys.modules, "services.firewall_service", fake_fw)

    r_fw = pub.post(
        "/api/bundles/order",
        json={"privacy_consent": True, "bundle_slug": "combo-fw-test", "zalo": "0918273645", "targets_map": {"0": "123456789", "1": "myuser"}},
    )
    assert r_fw.status_code == 403
    assert r_fw.get_json()["code"] == "FIREWALL_BLOCKED"


# ==============================================================================
# 4. IDEMPOTENT DISPATCH, CONCURRENCY RACE & PARTIAL RETRY
# ==============================================================================


def test_dispatch_bundle_children_idempotent_and_concurrent_safe(isolated_env, monkeypatch):
    # These pre-v2 scenarios deliberately exercise arbitrary legacy promo amounts.
    from services import partner_tiers
    monkeypatch.setattr(partner_tiers, "enabled", lambda cfg: False)
    adm = isolated_env["admin_client"]
    pub = isolated_env["public_client"]

    r_c = adm.post(
        "/api/admin/bundles",
        json={
            "title": "Combo Dispatch Test",
            "slug": "combo-dispatch-test",
            "items": _sample_three_items(),
            "promo_price": 39000,
        },
        headers=ADMIN_HDR,
    )
    assert r_c.status_code == 201

    monkeypatch.setattr(
        bank_svc,
        "create_zalopay_qr",
        lambda amount, code: {"qr_url": f"data:image/png;base64,QR_{code}", "bank_name": "BVBank"},
    )

    r_ord = pub.post(
        "/api/bundles/order",
        json={"privacy_consent": True,
            "bundle_slug": "combo-dispatch-test",
            "zalo": "0933445566",
            "targets_map": {
                "0": "987654321",
                "1": "vip_locket_user",
                "2": "https://www.tiktok.com/@test/video/99887766",
            },
        },
    )
    assert r_ord.status_code == 200
    parent_code = r_ord.get_json()["order_id"]

    fulfill_calls = []
    tg_alerts = []

    def _fake_fulfill(order_id, *, force=False, resolve_uid_remote=True, uid_cache=None, notify_fail=True, **kw):
        # Verify child order was already promoted to PAID before partner dispatch
        db_check = isolated_env["session_factory"]()
        try:
            ord_obj = db_check.get(models.Order, order_id)
            assert ord_obj is not None
            assert ord_obj.status == "PAID"
            stype = ord_obj.service_type
            ord_obj.status = "COMPLETED" if stype == "locket" else "PROCESSING"
            ord_obj.partner_status = "SUCCESS" if stype == "locket" else "PROCESSING"
            db_check.commit()
            final_st = ord_obj.status
        finally:
            db_check.close()
        fulfill_calls.append(order_id)
        return {"ok": True, "skipped": False, "order_id": order_id, "status": final_st}

    monkeypatch.setattr(fulfill_svc, "fulfill_single_order", _fake_fulfill)
    monkeypatch.setattr(tg_svc, "send_telegram_msg", lambda msg, **kw: (tg_alerts.append(msg), (True, "ok"))[1])

    # First dispatch -> dispatches all 3 children once + 1 summary Telegram
    res1 = bundle_service.dispatch_bundle_children(parent_code)
    assert res1["ok"] is True
    assert res1["dispatched_count"] == 3
    assert res1["skipped_count"] == 0
    assert res1["failed_count"] == 0
    assert len(fulfill_calls) == 3
    assert len(tg_alerts) == 1

    # Second dispatch (idempotency check) -> 0 new partner calls, 0 duplicate Telegrams!
    res2 = bundle_service.dispatch_bundle_children(parent_code)
    assert res2["ok"] is True
    assert res2["dispatched_count"] == 0
    assert res2["skipped_count"] == 3
    assert res2["failed_count"] == 0
    assert len(fulfill_calls) == 3
    assert len(tg_alerts) == 1

    # Verify DB BundleOrderMap statuses
    db = isolated_env["session_factory"]()
    try:
        maps = (
            db.query(models.BundleOrderMap)
            .filter(models.BundleOrderMap.parent_order_code == parent_code)
            .all()
        )
        status_by_svc = {m.service_type: m.status for m in maps}
        assert status_by_svc["locket"] == "COMPLETED"
        assert status_by_svc["hotlike"] == "DISPATCHED"
        assert status_by_svc["mxh"] == "DISPATCHED"
    finally:
        db.close()

    # Concurrency race test (5 parallel threads on a fresh Combo order)
    orders_routes._order_ip_tracker.clear()
    r_ord2 = pub.post(
        "/api/bundles/order",
        json={"privacy_consent": True,
            "bundle_slug": "combo-dispatch-test",
            "zalo": "0933445577",
            "targets_map": {
                "0": "112233445",
                "1": "race_locket_user",
                "2": "https://www.tiktok.com/@race/video/11223344",
            },
        },
    )
    assert r_ord2.status_code == 200
    parent_code_2 = r_ord2.get_json()["order_id"]

    fulfill_calls.clear()
    with ThreadPoolExecutor(max_workers=5) as pool:
        futs = [pool.submit(bundle_service.dispatch_bundle_children, parent_code_2) for _ in range(5)]
        race_results = [f.result() for f in futs]

    # Exactly 3 dispatches total across all 5 threads (each child dispatched ONCE)
    assert sum(r["dispatched_count"] for r in race_results) == 3
    assert len(fulfill_calls) == 3
    assert len(set(fulfill_calls)) == 3


def test_dispatch_bundle_partial_failure_and_force_retry(isolated_env, monkeypatch):
    # These pre-v2 scenarios deliberately exercise arbitrary legacy promo amounts.
    from services import partner_tiers
    monkeypatch.setattr(partner_tiers, "enabled", lambda cfg: False)
    adm = isolated_env["admin_client"]
    pub = isolated_env["public_client"]

    adm.post(
        "/api/admin/bundles",
        json={
            "title": "Combo Retry Test",
            "slug": "combo-retry-test",
            "items": _sample_three_items()[:2],
            "promo_price": 28000,
        },
        headers=ADMIN_HDR,
    )
    monkeypatch.setattr(
        bank_svc,
        "create_zalopay_qr",
        lambda amount, code: {"qr_url": f"data:image/png;base64,QR_{code}", "bank_name": "BVBank"},
    )
    monkeypatch.setattr(tg_svc, "send_telegram_msg", lambda msg, **kw: (True, "ok"))

    r_ord = pub.post(
        "/api/bundles/order",
        json={"privacy_consent": True,
            "bundle_slug": "combo-retry-test",
            "zalo": "0966778899",
            "targets_map": {"0": "556677889", "1": "retry_user"},
        },
    )
    assert r_ord.status_code == 200
    parent_code = r_ord.get_json()["order_id"]

    attempt_log = []
    fail_second = {"flag": True}

    def _flaky_fulfill(order_id, **kw):
        attempt_log.append(order_id)
        if order_id.endswith("-2") and fail_second["flag"]:
            return {"ok": False, "order_id": order_id, "status": "FAILED", "error": "Temporary autonhanh timeout"}
        return {"ok": True, "order_id": order_id, "status": "COMPLETED"}

    monkeypatch.setattr(fulfill_svc, "fulfill_single_order", _flaky_fulfill)

    res1 = bundle_service.dispatch_bundle_children(parent_code)
    assert res1["ok"] is False
    assert res1["dispatched_count"] == 1
    assert res1["failed_count"] == 1
    # Error message scrubbed of provider brand
    failed_entry = next(r for r in res1["results"] if not r["ok"])
    assert "autonhanh" not in str(failed_entry.get("error") or "").lower()

    # Now recover child #2 with force=True -> child #1 MUST be skipped, only child #2 retried!
    fail_second["flag"] = False
    res_retry = bundle_service.dispatch_bundle_children(parent_code, force=True)
    assert res_retry["ok"] is True
    assert res_retry["dispatched_count"] == 1
    assert res_retry["skipped_count"] == 1
    assert res_retry["failed_count"] == 0
    assert attempt_log == [f"{parent_code}-1", f"{parent_code}-2", f"{parent_code}-2"]


# ==============================================================================
# 5. UNIFIED 4-CATEGORY CATALOG API (`GET /api/admin/bundles/catalog`)
# ==============================================================================


def test_admin_bundles_catalog_auth_and_no_store_headers(isolated_env):
    pub = isolated_env["public_client"]
    adm = isolated_env["admin_client"]

    # Unauthenticated -> 401
    r_unauth = pub.get("/api/admin/bundles/catalog")
    assert r_unauth.status_code == 401

    # Authenticated -> 200 with strict private no-store header
    r_ok = adm.get("/api/admin/bundles/catalog")
    assert r_ok.status_code == 200
    cc = r_ok.headers.get("Cache-Control", "")
    assert "private" in cc and "no-store" in cc and "no-cache" in cc
    body = r_ok.get_json()
    assert body["ok"] is True
    assert body["success"] is True
    assert set(body["categories"].keys()) == {"hot", "locket", "premium", "mxh"}


def test_admin_bundles_catalog_unified_four_categories_no_limit_and_zero_leaks(isolated_env, monkeypatch):
    adm = isolated_env["admin_client"]

    # Build 145 active MXH packages across 6 platforms (> 120 to prove zero truncation)
    # plus 15 inactive/maintenance MXH packages that must be excluded.
    platforms_cycle = [
        ("tiktok", "TikTok - Tăng Follow", "follow", "Follow TikTok Việt Nam"),
        ("facebook", "Facebook - Cảm Xúc", "like", "Like Bài Viết Nhanh"),
        ("instagram", "Instagram - Tăng Tim", "like", "Tim Ảnh Instagram"),
        ("youtube", "YouTube - Tăng View", "view", "View Video YouTube Ổn Định"),
        ("threads", "Threads - Tăng Follow", "follow", "Follow Threads Siêu Tốc"),
        ("shopee", "Shopee - Tăng Follow", "follow", "Follow Shop Shopee"),
    ]
    mxh_services = [
        {
            "service_id": 124,
            "platform": "facebook",
            "category": "Facebook - Cảm Xúc",
            "action": "like",
            "name": "[19.403999999999996đ/lượt] Like TangTim VIP",
            "price_per_unit": 27.88,
            "base_price": 12.5,
            "rate_usd_per_1k": 0.45,
            "provider_service_id": "tt_secret_124",
            "cost_price": 12500,
            "min": 100,
            "max": 50000,
            "active": True,
        }
    ]
    for i in range(1, 145):
        plat, cat, act, title = platforms_cycle[i % len(platforms_cycle)]
        mxh_services.append({
            "service_id": 2000 + i,
            "platform": plat,
            "category": cat,
            "action": act,
            "name": f"{title} Gói #{i} (tikwm.com)",
            "price_per_unit": round(10.0 + (i % 25) * 0.5, 2),
            "base_price": 5.0,
            "min": 100,
            "max": 100000,
            "active": True,
            "is_active": True,
        })
    # Add 15 inactive / maintenance MXH items (must NOT appear)
    for j in range(1, 16):
        item = {
            "service_id": 9000 + j,
            "platform": "tiktok",
            "category": "TikTok - Tăng View",
            "name": f"Gói MXH Tắt #{j}",
            "price_per_unit": 5.0,
            "min": 100,
            "max": 10000,
        }
        if j <= 5:
            item["active"] = False
        elif j <= 10:
            item["is_active"] = False
        else:
            item["is_maintenance"] = True
        mxh_services.append(item)

    fake_cfg = {
        "services_enabled": {"hotlike": True, "chungsuc": True, "locket": True, "premium": True, "mxh": True},
        "hotlike_services": {
            "balance_alert_threshold": 2000,
            "fire": {
                "enabled": True,
                "name": "Hot Lửa Liên Quân AutoNhanh",
                "min_quantity": 2000,
                "mother_price_per_thousand": 8000,
                "markup_percent": 125,
                "sale_price_per_thousand": 10000,
            },
            "moment": {
                "enabled": True,
                "min_quantity": 2000,
                "mother_price_per_thousand": 800,
                "markup_percent": 200,
            },
            "flower": {
                "enabled": True,
                "name": "Tăng Hot Hoa Liên Quân",
                "min_quantity": 2000,
                "sale_price_per_thousand": 12000,
            },
            "chicken": {
                "enabled": True,
                "name": "Tăng Hot Gà Liên Quân",
                "min_quantity": 2000,
                "sale_price_per_thousand": 15000,
            },
            "gold": {
                "enabled": True,
                "name": "Tăng Hot Vàng Liên Quân",
                "min_quantity": 2000,
                "sale_price_per_thousand": 18000,
            },
            "hidden_hl": {
                "enabled": False,
                "name": "Gói Ẩn",
                "sale_price_per_thousand": 9999,
            },
        },
        "chungsuc_packages": {
            "goi_340": {"name": "Full 3 Rương 340 Lượt", "price": 20000, "turns": 340, "active": True},
            "goi_off": {"name": "Gói Chung Sức Đã Tắt", "price": 15000, "active": False},
        },
        "locket_packages": {
            "with_dns": {"name": "Locket Gold Vĩnh Viễn (Có DNS)", "price": 30000, "has_dns": True, "active": True},
            "no_dns": {"name": "Locket Gold 1 Lần (Không DNS)", "price": 15000, "has_dns": False, "active": True},
            "archived": {"name": "Gói Locket Cũ", "price": 50000, "active": False},
        },
        "services": mxh_services,
        "tangtim": {"margin_percent": 50, "usd_rate": 25500},
    }

    # Seed Premium services directly into isolated DB `AppConfig(key="premium_services")`
    db = isolated_env["session_factory"]()
    try:
        db.add(models.AppConfig(
            key="premium_services",
            value=json.dumps({
                "netflix": {
                    "name": "Netflix Premium 4K",
                    "active": True,
                    "packages": {
                        "1_thang": {"name": "1 Tháng Riêng Tư", "price": 69000, "active": True},
                        "3_thang": {"name": "3 Tháng Riêng Tư", "price": 190000, "active": True},
                        "old_pkg": {"name": "Gói Ngừng Bán", "price": 50000, "active": False},
                    },
                },
                "spotify": {
                    "name": "Spotify TangTim Premium",
                    "active": True,
                    "packages": {
                        "1_thang": {"name": "1 Tháng Chính Chủ", "price": 29000, "active": True},
                    },
                },
                "closed_app": {
                    "name": "Ứng Dụng Đã Đóng",
                    "active": False,
                    "packages": {
                        "1_thang": {"name": "1 Tháng", "price": 19000, "active": True},
                    },
                },
            }, ensure_ascii=False),
        ))
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(bundle_service.config_manager, "load_config", lambda: fake_cfg)

    resp = adm.get("/api/admin/bundles/catalog")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert data["success"] is True

    cats = data["categories"]
    assert set(cats.keys()) == {"hot", "locket", "premium", "mxh"}

    # Backward-compatible top-level keys preserved
    for legacy_key in ("hot", "hotlike", "chungsuc", "locket", "premium", "mxh"):
        assert isinstance(data.get(legacy_key), list), legacy_key

    # Exact counts: 145 active MXH (> 120, ZERO truncation!), 6 hot (5 hotlike + 1 chungsuc), 2 locket, 3 premium
    assert len(cats["mxh"]) == 145
    assert len(cats["hot"]) == 6
    assert len(data["hotlike"]) == 5
    assert len(data["chungsuc"]) == 1
    assert len(cats["locket"]) == 2
    assert len(cats["premium"]) == 3
    assert data["counts"]["mxh"] == 145
    assert data["counts"]["total"] == 156

    # Verify required fields & input types across EVERY item in ALL 4 categories
    required_fields = {
        "platform",
        "category",
        "package_id",
        "name",
        "full_label",
        "unit_price",
        "price_per",
        "min_qty",
        "max_qty",
        "default_input_type",
    }
    for cat_key, expected_input in (
        ("hot", "uid"),
        ("locket", "username"),
        ("premium", "username"),
        ("mxh", "link"),
    ):
        assert len(cats[cat_key]) > 0
        for item in cats[cat_key]:
            missing = required_fields - set(item.keys())
            assert not missing, f"Missing {missing} in {cat_key} item {item}"
            assert item["default_input_type"] == expected_input
            assert isinstance(item["unit_price"], int) and item["unit_price"] > 0
            assert item["price_per"] in (1, 1000)
            assert item["min_qty"] >= 1
            assert item["max_qty"] >= item["min_qty"]
            assert item["full_label"]

    # Verify MXH #124 formatting, IEEE-754 prefix cleanup, and per-1k pricing
    item_124 = next(it for it in cats["mxh"] if it["package_id"] == "124")
    assert item_124["platform"] == "Facebook"
    assert item_124["category"] == "Cảm Xúc"
    assert item_124["unit_price"] == 27880
    assert item_124["price_per"] == 1000
    assert item_124["min_qty"] == 100
    assert item_124["max_qty"] == 50000
    assert "19.403999" not in item_124["name"]
    assert "[Facebook • Cảm Xúc #124]" in item_124["full_label"]
    assert "27.880đ / 1.000" in item_124["full_label"]

    # Verify Hotlike `moment` dynamically calculated from mother_price * markup (800 * 200% = 1.600đ / 1.000)
    moment_item = next(it for it in cats["hot"] if it["package_id"] == "moment")
    assert moment_item["unit_price"] == 1600
    assert moment_item["price_per"] == 1000
    assert moment_item["min_qty"] == 2000

    # Verify ZERO internal partner brands or cost keys leaked anywhere in response
    blob = json.dumps(data, ensure_ascii=False).lower()
    for forbidden in (
        "autonhanh",
        "tangtim",
        "tikwm",
        "mother_price",
        "provider_cost",
        "provider_service_id",
        "cost_price",
        "base_price",
        "rate_usd_per_1k",
    ):
        assert forbidden not in blob, f"Forbidden internal term leaked: {forbidden}"


def test_admin_bundles_catalog_excludes_chungsuc_when_disabled(isolated_env, monkeypatch):
    adm = isolated_env["admin_client"]

    # Case 1: Disabled via config services_enabled
    fake_cfg = {
        "services_enabled": {"hotlike": True, "chungsuc": False},
        "hotlike_services": {
            "fire": {"enabled": True, "min_quantity": 2000, "sale_price_per_thousand": 10000},
        },
        "chungsuc_packages": {
            "goi_340": {"name": "Gói 340 Lượt", "price": 20000, "active": True},
        },
    }
    monkeypatch.setattr(bundle_service.config_manager, "load_config", lambda: fake_cfg)

    r1 = adm.get("/api/admin/bundles/catalog")
    assert r1.status_code == 200
    hot1 = r1.get_json()["categories"]["hot"]
    assert len(hot1) == 1
    assert all(it["service_type"] == "hotlike" for it in hot1)

    # Case 2: Enabled in config, but disabled in DB `ServiceConfig(service_key="chungsuc", is_active=False)`
    fake_cfg["services_enabled"]["chungsuc"] = True
    db = isolated_env["session_factory"]()
    try:
        db.add(models.ServiceConfig(service_key="chungsuc", is_active=False, status_state="MAINTENANCE"))
        db.commit()
    finally:
        db.close()

    r2 = adm.get("/api/admin/bundles/catalog")
    assert r2.status_code == 200
    hot2 = r2.get_json()["categories"]["hot"]
    assert len(hot2) == 1
    assert all(it["service_type"] == "hotlike" for it in hot2)
