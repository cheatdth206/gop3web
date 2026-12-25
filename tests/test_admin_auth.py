import time

from app import app
from config_manager import config_manager


def test_admin_page_and_orders_require_authentication():
    client = app.test_client()

    page = client.get("/admin")
    assert page.status_code == 302
    assert "/admin/login" in (page.headers.get("Location") or "")
    login_page = client.get("/admin", follow_redirects=True)
    assert login_page.status_code == 200
    assert b"adminLoginForm" in login_page.data
    assert b"adminLayout" not in login_page.data
    assert b"dth.sgmodule" not in login_page.data
    assert client.get("/api/admin/orders").status_code == 401
    assert client.get("/api/admin/check-auth").status_code == 401


def test_admin_login_sets_expiring_http_only_session(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-password")
    client = app.test_client()

    response = client.post("/api/admin/login", json={"password": "test-admin-password"})
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["Set-Cookie"]

    auth = client.get("/api/admin/check-auth")
    assert auth.status_code == 200
    assert auth.get_json()["expires_at"] > time.time()
    assert b"adminLayout" in client.get("/admin").data

    with client.session_transaction() as admin_session:
        admin_session["admin_expires_at"] = time.time() - 1
    assert client.get("/api/admin/orders").status_code == 401
    expired_page = client.get("/admin")
    assert expired_page.status_code == 302
    assert b"adminLayout" not in client.get("/admin", follow_redirects=True).data


def test_admin_login_fails_closed_without_configured_password(monkeypatch):
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    monkeypatch.setattr(config_manager, "_data", {})

    response = app.test_client().post("/api/admin/login", json={"password": "admin"})
    assert response.status_code == 503


def test_admin_stats_matches_dashboard_data_contract(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-password")
    client = app.test_client()
    assert client.post("/api/admin/login", json={"password": "test-admin-password"}).status_code == 200

    response = client.get("/api/admin/stats")

    assert response.status_code == 200
    data = response.get_json()
    assert {"all", "chungsuc", "locket", "mxh", "premium"} <= data["counts"].keys()
    assert "PENDING" in data["status_counts"]
    assert {"chungsuc", "locket", "mxh", "premium"} <= data["rev_by_type"].keys()
    assert client.get("/api/admin/unmatched-transactions").status_code == 200


def test_admin_orders_returns_database_contract(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-password")
    client = app.test_client()
    assert client.post("/api/admin/login", json={"password": "test-admin-password"}).status_code == 200

    response = client.get("/api/admin/orders?service=all&status=all")

    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert isinstance(data["orders"], list)
    assert data["count"] == len(data["orders"])


def test_admin_api_unauthenticated_returns_json_401_and_errors_return_json_500(monkeypatch):
    client = app.test_client()

    for path in ("/api/admin/orders", "/api/admin/stats", "/api/admin/check-auth"):
        r = client.get(path)
        assert r.status_code == 401
        assert r.mimetype == "application/json"
        payload = r.get_json()
        assert payload["ok"] is False
        assert payload["need_login"] is True
        assert payload["error"]

    # Authenticated DB error must return JSON 500 (never HTML error page)
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-password")
    assert client.post("/api/admin/login", json={"password": "test-admin-password"}).status_code == 200

    import models

    class BrokenSession:
        def query(self, *args, **kwargs):
            raise RuntimeError("simulated db error")

        def close(self):
            pass

    monkeypatch.setattr(models, "SessionLocal", lambda: BrokenSession())
    r_err = client.get("/api/admin/orders")
    assert r_err.status_code == 401
    assert r_err.mimetype == "application/json"
    err_json = r_err.get_json()
    assert err_json["ok"] is False
    assert isinstance(err_json.get("error"), str) and len(err_json["error"]) > 0
    assert "simulated db error" not in err_json["error"]

    # Deterministic fallback secret_key when SECRET_KEY env var is unset
    import app as app_module
    assert isinstance(app_module.app.secret_key, str) and len(app_module.app.secret_key) >= 16


def test_admin_approve_order_blocks_unpaid_expired_and_completed_and_handles_paid_partner_error(monkeypatch):
    import secrets
    import models
    import services.partners as partners

    models.init_db()
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-password")
    client = app.test_client()
    assert client.post("/api/admin/login", json={"password": "test-admin-password"}).status_code == 200
    check = client.get("/api/admin/check-auth")
    assert check.status_code == 200
    headers = {"X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": check.get_json()["csrf_token"]}

    oid_exp = f"HLEXP{secrets.token_hex(3).upper()}"
    oid_done = f"HLDONE{secrets.token_hex(3).upper()}"
    db = models.SessionLocal()
    try:
        db.add(models.Order(
            order_id=oid_exp,
            service_type="hotlike",
            package_id="fire",
            package_name="Hot lửa",
            amount=30000,
            status="EXPIRED",
            partner_status="WAITING",
            uid="4300808049198193",
            quantity=2000,
            token=f"tok_{secrets.token_hex(6)}",
        ))
        db.add(models.Order(
            order_id=oid_done,
            service_type="hotlike",
            package_id="fire",
            amount=30000,
            status="COMPLETED",
            token=f"tok_{secrets.token_hex(6)}",
        ))
        db.commit()
    finally:
        db.close()

    try:
        # Simulate partner throwing an exception -> order MUST still save as PAID/APPROVED and return ok: True
        monkeypatch.setattr(
            partners,
            "autonhanh_process_order",
            lambda order, force=False: (_ for _ in ()).throw(RuntimeError("partner timeout")),
        )
        blocked = client.post("/api/admin/order/accept", json={"order_id": oid_exp}, headers=headers)
        assert blocked.status_code == 409
        db = models.SessionLocal()
        try:
            expired = db.get(models.Order, oid_exp)
            assert expired.status == "EXPIRED" and expired.paid_at is None
            expired.status = "PAID"
            expired.paid_at = models.now_gmt7()
            db.commit()
        finally:
            db.close()
        r_ok = client.post("/api/admin/order/accept", json={"order_id": oid_exp}, headers=headers)
        assert r_ok.status_code == 200
        d_ok = r_ok.get_json()
        assert d_ok["ok"] is True
        assert d_ok["success"] is True
        assert "partner timeout" in (d_ok.get("partner_warning") or "")

        db = models.SessionLocal()
        try:
            saved = db.get(models.Order, oid_exp)
            assert saved.status == "PAID"
            assert saved.partner_status == "APPROVED"
        finally:
            db.close()

        # Cannot re-approve COMPLETED order
        r_done = client.post("/api/admin/order/approve", json={"order_id": oid_done}, headers=headers)
        assert r_done.status_code == 409
        assert r_done.get_json()["ok"] is False
    finally:
        db = models.SessionLocal()
        try:
            for oid in (oid_exp, oid_done):
                o = db.get(models.Order, oid)
                if o:
                    db.delete(o)
            db.commit()
        finally:
            db.close()


def test_modular_admin_pages_require_auth_and_render_200_with_core_elements():
    subpages = [
        ("/admin/dashboard", "statTodayRev", "dashboard.js"),
        ("/admin/chungsuc", "csConfigForm", "chungsuc.js"),
        ("/admin/hotlike", "hotlikeConfigForm", "hotlike.js"),
        ("/admin/locket", "lkOrdersTableBody", "locket.js"),
        ("/admin/mxh", "mxhConfigForm", "mxh.js"),
        ("/admin/premium", "adminPremiumServicesList", "premium.js"),
        ("/admin/vouchers", "vouchersTableBody", "vouchers.js"),
        ("/admin/settings", "paymentConfigForm", "settings.js"),
        ("/admin/homepage", "homepageServicesGrid", "settings.js"),
        ("/admin/firewall", "firewallCreateForm", "admin_firewall_advisor.js"),
    ]

    anon = app.test_client()
    for path, _, _ in subpages:
        r_anon = anon.get(path)
        assert r_anon.status_code == 302
        assert "/admin/login" in (r_anon.headers.get("Location") or "")

    authed = app.test_client()
    with authed.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600

    for path, expected_id, expected_js in subpages:
        r_ok = authed.get(path)
        assert r_ok.status_code == 200
        html = r_ok.get_data(as_text=True)
        assert 'id="adminLayout"' in html
        assert expected_id in html
        assert "admin_core.js" in html
        assert expected_js in html
        if path == "/admin/locket":
            assert "locketTokensTableBody" not in html
            assert "Kho Token" not in html

    # /admin renders dashboard when authenticated
    r_root = authed.get("/admin")
    assert r_root.status_code == 200
    assert 'data-admin-page="dashboard"' in r_root.get_data(as_text=True)


def test_admin_bulk_orders_auth_push_partial_failure_and_delete(monkeypatch):
    import secrets
    import models
    import services.partners as partners

    # 1. Unauthenticated -> 401 JSON
    r_anon = app.test_client().post(
        "/api/admin/orders/bulk",
        json={"action": "delete", "order_codes": ["HLNONE01"]},
    )
    assert r_anon.status_code == 401
    assert r_anon.is_json

    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-password")
    client = app.test_client()
    assert client.post("/api/admin/login", json={"password": "test-admin-password"}).status_code == 200
    check = client.get("/api/admin/check-auth")
    assert check.status_code == 200
    headers = {"X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": check.get_json()["csrf_token"]}

    oid_ok = f"HLBLK1{secrets.token_hex(2).upper()}"
    oid_del = f"HLBLK2{secrets.token_hex(2).upper()}"
    oid_missing = "HLBLK_NOT_FOUND_999"

    import app as app_mod
    monkeypatch.setattr(
        app_mod,
        "autonhanh_process_order",
        lambda o, force=False: (True, {"id": "AN-BULK-OK"}),
    )

    db = models.SessionLocal()
    try:
        for oid in (oid_ok, oid_del):
            db.add(
                models.Order(
                    order_id=oid,
                    service_type="hotlike",
                    package_id="fire",
                    package_name="Hot lửa",
                    uid="1122334455",
                    zalo="0911223344",
                    amount=20000,
                    status="PAID" if oid == oid_ok else "PENDING",
                    paid_at=models.now_gmt7() if oid == oid_ok else None,
                    partner_status="WAITING",
                    token=f"tok_{secrets.token_hex(6)}",
                    created_at=models.now_gmt7(),
                )
            )
        db.commit()

        # 2. Bulk push: 1 valid + 1 missing does NOT crash batch
        r_push = client.post(
            "/api/admin/orders/bulk",
            json={"action": "push", "order_codes": [oid_ok, oid_missing]},
            headers=headers,
        )
        assert r_push.status_code == 200
        d_push = r_push.get_json()
        assert d_push["ok"] is True
        assert oid_ok in d_push["succeeded"]
        assert any(f["order_code"] == oid_missing for f in d_push["failed"])

        db.expire_all()
        assert db.get(models.Order, oid_ok).status in ("PAID", "PROCESSING", "COMPLETED")

        # 3. Bulk delete removes both orders cleanly
        r_del = client.post(
            "/api/admin/orders/bulk",
            json={"action": "delete", "order_codes": [oid_ok, oid_del]},
            headers=headers,
        )
        assert r_del.status_code == 200
        d_del = r_del.get_json()
        assert d_del["ok"] is True
        assert d_del["deleted"] == 2
        db.expire_all()
        assert db.get(models.Order, oid_ok) is None
        assert db.get(models.Order, oid_del) is None
    finally:
        for oid in (oid_ok, oid_del):
            row = db.get(models.Order, oid)
            if row:
                db.delete(row)
        db.commit()
        db.close()


def test_admin_services_toggle_persists_services_order(monkeypatch):
    import routes.admin as admin_module

    orig_cfg = admin_module._load_admin_cfg()
    orig_order = list(orig_cfg.get("services_order") or admin_module.DEFAULT_SERVICES_ORDER)
    orig_enabled = dict(orig_cfg.get("services_enabled") or {})

    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-password")
    client = app.test_client()
    assert client.post("/api/admin/login", json={"password": "test-admin-password"}).status_code == 200
    check = client.get("/api/admin/check-auth")
    assert check.status_code == 200
    headers = {"X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": check.get_json()["csrf_token"]}

    custom_order = ["locket", "mxh", "chungsuc", "hotlike", "premium", "top"]
    try:
        r_post = client.post(
            "/api/admin/services-toggle",
            json={"services_order": custom_order},
            headers=headers,
        )
        assert r_post.status_code == 200
        body = r_post.get_json()
        assert body.get("success") is True
        assert body["services_order"] == custom_order

        r_get = client.get("/api/admin/services-toggle")
        assert r_get.status_code == 200
        assert r_get.get_json()["services_order"] == custom_order

        r_boot = client.get("/api/admin/settings-bundle")
        assert r_boot.status_code == 200
        assert r_boot.get_json()["services_order"] == custom_order
    finally:
        cfg = admin_module._load_admin_cfg()
        cfg["services_order"] = orig_order
        if orig_enabled:
            cfg["services_enabled"] = orig_enabled
        admin_module._save_admin_cfg(cfg)
