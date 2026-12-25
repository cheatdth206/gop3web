import json
import pathlib
import time
import uuid

import pytest
import requests

import app as app_module
import models
import routes.admin as admin_module
import routes.orders as orders_module
import services.partners as partners_module
from app import app


ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent


def _admin_client(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-enterprise-owner")
    client = app.test_client()
    assert client.post("/api/admin/login", json={"password": "qa-enterprise-owner"}).status_code == 200
    check = client.get("/api/admin/check-auth")
    assert check.status_code == 200
    return client, {"X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": check.get_json()["csrf_token"]}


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


def test_part_a_admin_css_table_cells_mobile_grid_and_locket_wcag():
    admin_css = (ROOT_DIR / "static" / "css" / "admin.css").read_text(encoding="utf-8")
    style_css = (ROOT_DIR / "static" / "css" / "style.css").read_text(encoding="utf-8")

    # Brace balance check on both stylesheets
    assert admin_css.count("{") == admin_css.count("}")
    assert style_css.count("{") == style_css.count("}")

    # Desktop table-cell alignment & mobile clean single-layer grid
    assert "td.action-buttons-cell {\n  display: table-cell;\n  vertical-align: middle;" in admin_css
    assert "td > div.action-buttons-cell,\n.action-btn-group,\n.voucher-action-group" in admin_css
    assert ".admin-table tbody td.action-buttons-cell > div.action-buttons-cell" in admin_css
    assert "grid-template-columns: repeat(auto-fit, minmax(96px, 1fr));" in admin_css
    assert "max-width: 220px;" in admin_css
    assert ".cart-batch-chip" in admin_css
    assert ".order-voucher-sub" in admin_css
    assert ".diag-badge-danger" in admin_css
    assert ".bulk-progress-fill" in admin_css

    # Locket WCAG fix (no hardcoded neon pink #f472b6)
    locket_js = (ROOT_DIR / "static" / "js" / "admin" / "locket.js").read_text(encoding="utf-8")
    assert "#f472b6" not in locket_js
    assert "text-pink font-semibold" in locket_js

    # All 6 service order modules use upgraded orderIdCellHtml(oid, o), orderAmountCellHtml(o), and search batch/voucher
    for fname in ("chungsuc.js", "hotlike.js", "locket.js", "mxh.js", "premium.js", "gifts.js"):
        src = (ROOT_DIR / "static" / "js" / "admin" / fname).read_text(encoding="utf-8")
        assert "C.orderIdCellHtml(oid, o)" in src, f"{fname} missing C.orderIdCellHtml(oid, o)"
        assert "C.orderAmountCellHtml(o)" in src, f"{fname} missing C.orderAmountCellHtml(o)"
        assert "o.batch_code" in src, f"{fname} missing o.batch_code in search haystack"
        assert "o.voucher_code" in src, f"{fname} missing o.voucher_code in search haystack"

    gifts_js = (ROOT_DIR / "static" / "js" / "admin" / "gifts.js").read_text(encoding="utf-8")
    assert 'class="col-nowrap action-buttons-cell" data-label="Hành Động"' in gifts_js

    # admin_core.js enterprise upgrades + no duplicate bulk push/delete handlers
    core_js = (ROOT_DIR / "static" / "js" / "admin_core.js").read_text(encoding="utf-8")
    assert 'fetchOpts.credentials = "include"' in core_js
    assert "fetchAdminStatsShared" in core_js
    assert "diagnosePartnerErrorHtml" in core_js
    assert "orderAmountCellHtml" in core_js
    assert "extractCartBatchId" in core_js
    assert 'data-action="issue-order-voucher"' in core_js
    assert "/?tab=lookup&q=" in core_js
    assert 'document.getElementById("btnBulkPush")?.addEventListener' not in core_js
    assert 'document.getElementById("btnBulkDelete")?.addEventListener' not in core_js


def test_part_a_bulk_approve_and_complete_api(monkeypatch):
    tag = uuid.uuid4().hex[:6].upper()
    oid1 = f"HLBLK{tag}1"
    oid2 = f"HLBLK{tag}2"

    db = models.SessionLocal()
    try:
        for oid in (oid1, oid2):
            db.add(
                models.Order(
                    order_id=oid,
                    service_type="hotlike",
                    package_id="fire",
                    package_name="Tăng Hot Lửa",
                    amount=15000,
                    amount_formatted="15.000đ",
                    status="PAID",
                    paid_at=models.now_gmt7(),
                    partner_status="WAITING",
                    zalo="0901234567",
                    uid="123456789",
                    token=uuid.uuid4().hex,
                    quantity=2000,
                    extra_data=json.dumps({}),
                )
            )
        db.commit()
    finally:
        db.close()

    client, headers = _admin_client(monkeypatch)
    try:
        # Bulk approve
        monkeypatch.setattr(
            admin_module,
            "approve_admin_order_in_db",
            lambda code: ({"ok": True, "order_id": code}, 200),
        )
        res_app = client.post("/api/admin/orders/bulk", json={"action": "approve", "order_codes": [oid1, oid2]}, headers=headers)
        assert res_app.status_code == 200
        d_app = res_app.get_json()
        assert d_app["ok"] is True
        assert d_app["action"] == "approve"
        assert set(d_app["succeeded"]) == {oid1, oid2}

        # Bulk complete
        res_cmp = client.post("/api/admin/orders/bulk", json={"action": "complete", "order_codes": [oid1, oid2]}, headers=headers)
        assert res_cmp.status_code == 200
        d_cmp = res_cmp.get_json()
        assert d_cmp["ok"] is True
        assert d_cmp["action"] == "complete"
        assert set(d_cmp["succeeded"]) == {oid1, oid2}

        db = models.SessionLocal()
        try:
            for oid in (oid1, oid2):
                row = db.get(models.Order, oid)
                assert row.status == "COMPLETED"
                assert row.partner_status == "SUCCESS"
                assert row.completed_at is not None
        finally:
            db.close()
    finally:
        _cleanup_orders([oid1, oid2])


def test_part_b_vouchers_stats_remaining_and_history_ui():
    vouchers_html = (ROOT_DIR / "templates" / "admin" / "vouchers.html").read_text(encoding="utf-8")
    vouchers_js = (ROOT_DIR / "static" / "js" / "admin" / "vouchers.js").read_text(encoding="utf-8")

    assert 'id="voucherStatIssuedAmount"' in vouchers_html
    assert 'id="modalVoucherHistory"' in vouchers_html
    assert 'data-action="history-voucher"' in vouchers_js
    assert "function openVoucherHistoryModal(" in vouchers_js
    assert "pct >= 50" in vouchers_js
    assert 'hType === "REFUND"' in vouchers_js

    # Verify _compute_refund_voucher_stats uses remaining_amount for active_total_amount & tracks total_issued_amount
    stats = models._compute_refund_voucher_stats([
        ("ACTIVE", 100000, 100000, 60000, 40000, "[]"),
        ("USED", 50000, 50000, 0, 50000, "[]"),
    ])
    assert stats["active_count"] == 1
    assert stats["active_total_amount"] == 60000
    assert stats["total_issued_amount"] == 150000
    assert stats["used_count"] == 1


def test_part_b_settings_top_toggle_and_excluded_phones(monkeypatch):
    settings_html = (ROOT_DIR / "templates" / "admin" / "settings.html").read_text(encoding="utf-8")
    homepage_html = (ROOT_DIR / "templates" / "admin" / "homepage.html").read_text(encoding="utf-8")
    tg_broadcast_html = (ROOT_DIR / "templates" / "admin" / "telegram_broadcast.html").read_text(encoding="utf-8")
    settings_js = (ROOT_DIR / "static" / "js" / "admin" / "settings.js").read_text(encoding="utf-8")
    index_html = (ROOT_DIR / "templates" / "index.html").read_text(encoding="utf-8")

    assert 'id="toggleServiceTop"' in homepage_html
    assert 'id="toggleServiceTop"' not in settings_html
    assert 'id="leaderboardExcludedPhones"' in settings_html
    assert 'id="btnSetupTgWebhook"' in tg_broadcast_html
    assert "Đồng Bộ Webhook Ngay" in tg_broadcast_html
    assert 'id="btnSetupTgWebhook"' not in settings_html
    for cmd in ("/menu", "/don", "/duyet", "/sodu", "/voucher", "/baocao", "/giadichvu"):
        assert cmd in tg_broadcast_html
    assert "toggleServiceTop" in settings_js
    assert "leaderboardExcludedPhones" in settings_js
    assert "{% set en_top = services_enabled.get('top', True) %}" in index_html

    client, headers = _admin_client(monkeypatch)
    tag = uuid.uuid4().hex[:6].upper()
    oid_shop = f"LBSHOP{tag}"
    oid_excl = f"LBEXCL{tag}"
    oid_cust = f"LBCUST{tag}"
    excl_phone = f"0977{int(tag[:4], 16) % 900000 + 100000}"[:10]
    cust_phone = f"0911{int(tag[2:], 16) % 900000 + 100000}"[:10]

    orig_cfg = admin_module._load_admin_cfg()
    orig_excluded = list(orig_cfg.get("leaderboard_excluded_phones") or [])
    orig_tiers = list(orig_cfg.get("vip_tiers") or models.DEFAULT_VIP_TIERS)
    orig_vip_enabled = orig_cfg.get("vip_enabled", True)

    try:
        # 1. Disable 'top' toggle -> hidden on homepage & feature-flags
        r_off = client.post("/api/admin/services-toggle", json={"top": False}, headers=headers)
        assert r_off.status_code == 200
        assert r_off.get_json()["services_enabled"]["top"] is False

        r_flags = client.get("/api/public/feature-flags")
        assert r_flags.status_code == 200
        assert r_flags.get_json()["flags"]["top"]["is_active"] is False

        home_off = client.get("/").get_data(as_text=True)
        assert 'id="tab-top"' not in home_off
        assert 'id="mobile-tab-top"' not in home_off
        assert 'id="panel-top"' not in home_off

        # Re-enable 'top' toggle -> visible again
        r_on = client.post("/api/admin/services-toggle", json={"top": True}, headers=headers)
        assert r_on.status_code == 200
        assert r_on.get_json()["services_enabled"]["top"] is True
        home_on = client.get("/").get_data(as_text=True)
        assert 'id="tab-top"' in home_on
        assert 'id="mobile-tab-top"' in home_on
        assert 'id="panel-top"' in home_on

        # 2. Save leaderboard_excluded_phones via /api/admin/vip-tiers
        r_vip = client.post(
            "/api/admin/vip-tiers",
            headers=headers,
            json={
                "vip_enabled": True,
                "vip_tiers": orig_tiers,
                "leaderboard_excluded_phones": [excl_phone],
            },
        )
        assert r_vip.status_code == 200
        assert excl_phone in r_vip.get_json()["leaderboard_excluded_phones"]

        # 3. Single settings-bundle request returns leaderboard_excluded_phones & top toggle
        r_bundle = client.get("/api/admin/settings-bundle")
        assert r_bundle.status_code == 200
        bundle = r_bundle.get_json()
        assert excl_phone in bundle["leaderboard_excluded_phones"]
        assert "top" in bundle["services_enabled"]

        # 4. Verify GET /api/public/leaderboard excludes Shop phone (0899195660) & excl_phone while keeping real customer
        now_dt = models.now_gmt7()
        db = models.SessionLocal()
        try:
            db.add_all([
                models.Order(
                    order_id=oid_shop,
                    service_type="hotlike",
                    package_id="fire",
                    package_name="Shop Test",
                    amount=99999000,
                    amount_formatted="99.999.000đ",
                    status="COMPLETED",
                    partner_status="SUCCESS",
                    zalo="0899195660",
                    token=uuid.uuid4().hex,
                    created_at=now_dt,
                    paid_at=now_dt,
                    extra_data=json.dumps({}),
                ),
                models.Order(
                    order_id=oid_excl,
                    service_type="hotlike",
                    package_id="fire",
                    package_name="Admin Test",
                    amount=88888000,
                    amount_formatted="88.888.000đ",
                    status="COMPLETED",
                    partner_status="SUCCESS",
                    zalo=excl_phone,
                    token=uuid.uuid4().hex,
                    created_at=now_dt,
                    paid_at=now_dt,
                    extra_data=json.dumps({}),
                ),
                models.Order(
                    order_id=oid_cust,
                    service_type="hotlike",
                    package_id="fire",
                    package_name="Customer Order",
                    amount=77777000,
                    amount_formatted="77.777.000đ",
                    status="COMPLETED",
                    partner_status="SUCCESS",
                    zalo=cust_phone,
                    token=uuid.uuid4().hex,
                    created_at=now_dt,
                    paid_at=now_dt,
                    extra_data=json.dumps({}),
                ),
            ])
            db.commit()
        finally:
            db.close()

        app_module.invalidate_runtime_caches()
        r_lb = client.get("/api/public/leaderboard?period=month")
        assert r_lb.status_code == 200
        lb_data = r_lb.get_json()
        masked_list = [row["masked_phone"] for row in lb_data["items"]]
        assert "089***660" not in masked_list
        assert f"{excl_phone[:3]}***{excl_phone[-3:]}" not in masked_list
        assert f"{cust_phone[:3]}***{cust_phone[-3:]}" in masked_list
    finally:
        _cleanup_orders([oid_shop, oid_excl, oid_cust])
        client.post("/api/admin/services-toggle", json={"top": True}, headers=headers)
        client.post(
            "/api/admin/vip-tiers",
            headers=headers,
            json={
                "vip_enabled": orig_vip_enabled,
                "vip_tiers": orig_tiers,
                "leaderboard_excluded_phones": orig_excluded,
            },
        )
        app_module.invalidate_runtime_caches()


def test_part_c_admin_login_and_quota_efficiency():
    login_html = (ROOT_DIR / "templates" / "admin_login.html").read_text(encoding="utf-8")
    assert 'credentials: "include"' in login_html
    assert 'credentials: "same-origin"' not in login_html
    assert "getModifierState(\"CapsLock\")" in login_html
    assert "/api/admin/telegram/webapp-login" in login_html

    dash_js = (ROOT_DIR / "static" / "js" / "admin" / "dashboard.js").read_text(encoding="utf-8")
    assert "C.getSharedStats" in dash_js

    settings_js = (ROOT_DIR / "static" / "js" / "admin" / "settings.js").read_text(encoding="utf-8")
    assert "/api/admin/settings-bundle" in settings_js


def test_part_d_cart_checkout_per_item_400_and_autonhanh_retry(monkeypatch, mock_verified_locket_profiles):
    # 1. Public sanitization alias & safe note
    assert callable(models.sanitize_public_error)
    assert models.sanitize_public_error("AutoNhanh not enough balance", fallback="Đang xử lý") == "Đang xử lý"
    assert "Đang chờ hệ thống đối tác xử lý tự động" in models.PUBLIC_DISPATCHING_NOTE

    # 2. Per-item detailed 400 validation in POST /api/cart/checkout
    monkeypatch.setattr(orders_module, "verify_turnstile", lambda token, ip: True)
    monkeypatch.setattr(orders_module, "check_order_rate_limit", lambda ip: True)
    client = app.test_client()
    r_bad = client.post(
        "/api/cart/checkout",
        json={
            "privacy_consent": True,
            "zalo": "0909123456",
            "items": [
                {
                    "service_type": "locket",
                    "package_type": "no_dns",
                    "username": "valid_user_99",
                    "title": "Locket Gold",
                },
                {
                    "service_type": "hotlike",
                    "hotlike_type": "fire",
                    "uid": "1234567890",
                    "quantity": 50,  # Below minimum -> invalid Item #2!
                    "title": "Tăng Hot Lửa",
                },
            ],
        },
    )
    assert r_bad.status_code == 400
    bad_json = r_bad.get_json()
    assert bad_json["success"] is False
    assert "Món #2" in bad_json["msg"]
    assert bad_json["invalid_item_index"] == 1
    assert bad_json["invalid_item_number"] == 2
    assert isinstance(bad_json["invalid_items"], list) and bad_json["invalid_items"][0]["index"] == 1

    # 3. AutoNhanh 1x ReadTimeout automatic retry with exact same Idempotency-Key
    tag = uuid.uuid4().hex[:6].upper()
    oid = f"HLRT{tag}"
    uid = "555666777"
    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="hotlike",
                package_id="fire",
                package_name="Tăng Hot Lửa",
                amount=15000,
                amount_formatted="15.000đ",
                status="PAID",
                partner_status="WAITING",
                zalo="0909123456",
                uid=uid,
                token=uuid.uuid4().hex,
                quantity=2000,
                extra_data=json.dumps({}),
            )
        )
        db.commit()
    finally:
        db.close()

    attempts = []

    class DummyResp:
        status_code = 201
        text = '{"id": "an_retry_ok_999"}'
        headers = {}

        def json(self):
            return {"id": "an_retry_ok_999", "status": "PENDING"}

    def fake_post(url, *args, **kwargs):
        attempts.append({
            "timeout": kwargs.get("timeout"),
            "idem": (kwargs.get("headers") or {}).get("Idempotency-Key"),
        })
        if len(attempts) == 1:
            raise requests.exceptions.ReadTimeout("Simulated 1st timeout")
        return DummyResp()

    monkeypatch.setattr(partners_module, "_autonanh_headers", lambda cfg, force_login=False: ({"X-Api-Token": "tok"}, "api_token", None))
    monkeypatch.setattr(partners_module, "pooled_post", fake_post)
    try:
        ok, res = partners_module.autonhanh_submit_hotlike_order(
            {"order_id": oid, "service_type": "hotlike", "hotlike_type": "fire", "uid": uid, "quantity": 2000},
            an_cfg={"api_token": "tok"},
        )
        assert ok is True
        assert res["id"] == "an_retry_ok_999"
        assert len(attempts) == 2
        assert attempts[0]["timeout"] == (5, 25)
        assert attempts[1]["timeout"] == (5, 25)
        assert attempts[0]["idem"] and attempts[0]["idem"] == attempts[1]["idem"]
    finally:
        _cleanup_orders([oid])


def test_all_jinja_templates_compile_cleanly():
    tpl_root = ROOT_DIR / "templates"
    tpl_files = sorted(tpl_root.rglob("*.html"))
    assert len(tpl_files) >= 10
    for tpl_path in tpl_files:
        src = tpl_path.read_text(encoding="utf-8")
        app.jinja_env.parse(src)
