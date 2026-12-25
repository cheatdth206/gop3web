import copy
from admin_helpers import seed_admin_session
import datetime
import json
import pathlib
import time
import uuid

import jinja2

import config_manager
import models
import services.partners as partners
import services.telegram_admin_bot as tg_admin_bot
import services.telegram_bot as tg_bot
from app import app


ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent


def _admin_client():
    client = app.test_client()
    seed_admin_session(client)
    return client


def _cleanup_test_records(order_ids=None, voucher_codes=None, crm_phones=None):
    db = models.SessionLocal()
    try:
        for oid in (order_ids or []):
            row = db.get(models.Order, oid)
            if row:
                db.delete(row)
        for code in (voucher_codes or []):
            row = db.query(models.RefundVoucher).filter(models.RefundVoucher.code == code).first()
            if row:
                db.delete(row)
        for phone in (crm_phones or []):
            row = db.query(models.CustomerNoteVip).filter(models.CustomerNoteVip.zalo_phone == phone).first()
            if row:
                db.delete(row)
        db.commit()
    finally:
        db.close()


# ==============================================================================
# PART 1: SMART TARGET MEMORY, 1-CLICK REORDER & FREE TOOLS CTA
# ==============================================================================


def test_part1_smart_target_memory_reorder_and_free_tools_assets():
    index_html = (ROOT_DIR / "templates" / "index.html").read_text(encoding="utf-8")
    app_js = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    style_css = (ROOT_DIR / "static" / "css" / "style.css").read_text(encoding="utf-8")

    # Free Tools -> MXH CTA button exists in #toolUidResult
    assert 'id="btnToolUidGoMxh"' in index_html
    assert "Chuyển sang Buff Tim / Follow cho ID này" in index_html

    # SmartTargetMemory & 4 localStorage buckets (0 API cost)
    assert "dth_smart_targets_v1" in app_js
    assert "SmartTargetMemory" in app_js
    for bucket in ("lq_uids", "locket_users", "mxh_links", "zalo_phones"):
        assert bucket in app_js
    assert "Xóa lịch sử lưu" in app_js
    assert 'setAttribute("aria-label", "Xóa gợi ý")' in app_js

    # 1-Click Reorder for single orders, batch child items, and full batch
    for symbol in (
        "reorderLookupItem",
        "reorderLookupBatch",
        "buildCartItemFromLookupOrder",
        "redirectReorderFallback",
        "Đặt Lại Đơn Này",
        "Đặt Lại Cả Giỏ",
        "transferToolUidToMxh",
    ):
        assert symbol in app_js

    # Theme-aware CSS & balanced braces
    assert style_css.count("{") == style_css.count("}")
    for cls in (".smart-target-chips", ".smart-target-chip", ".btn-reorder-order", ".btn-tool-to-mxh"):
        assert cls in style_css


# ==============================================================================
# PART 2: REAL NET PROFIT ANALYTICS & 5-SERVICE PROFITABILITY MATRIX
# ==============================================================================


def test_part2_extract_financials_profit_summary_and_public_leak_guard():
    now_vn = models.now_gmt7()
    old_dt = now_vn - datetime.timedelta(days=45)

    # 1. Explicit cash + voucher + partner cost order (today, hotlike)
    o1 = models.Order(
        order_id="HLTEST1",
        service_type="hotlike",
        package_id="fire",
        package_name="Tăng Hot Lửa",
        amount=30000,
        cost_amount=20000,
        status="COMPLETED",
        zalo="0901111111",
        quantity=1000,
        created_at=now_vn,
        paid_at=now_vn,
        extra_data=json.dumps({
            "gross_amount": 50000,
            "voucher_used_amount": 20000,
            "cash_paid_amount": 30000,
            "partner_cost_amount": 20000,
        }),
    )

    # 2. 100% Voucher-paid order (today, chungsuc) -> cash=0, voucher=45k, cost=25k => net profit = -25k
    o2 = models.Order(
        order_id="CSTEST2",
        service_type="chungsuc",
        package_id="full_3_ruong",
        package_name="Full 3 Rương",
        amount=0,
        cost_amount=25000,
        status="COMPLETED",
        zalo="0902222222",
        quantity=9,
        created_at=now_vn,
        paid_at=now_vn,
        extra_data=json.dumps({
            "voucher_discount": 45000,
            "partner_cost_amount": 25000,
        }),
    )

    # 3. High-margin Locket order (today, locket) -> cash=15000, cost=0 => net profit = +15000 (top service today!)
    o3 = models.Order(
        order_id="LKTEST3",
        service_type="locket",
        package_id="locket_gold_lifetime",
        package_name="Locket Gold",
        amount=15000,
        cost_amount=0,
        status="PAID",
        zalo="0903333333",
        created_at=now_vn,
        paid_at=now_vn,
        extra_data=json.dumps({"cash_paid_amount": 15000, "partner_cost_amount": 0}),
    )

    # 4. Old order (45 days ago, premium) -> only counted in all_time, NOT in today or month
    o4 = models.Order(
        order_id="PRTEST4",
        service_type="premium",
        package_id="canva_pro",
        package_name="Canva Pro",
        amount=90000,
        cost_amount=30000,
        status="COMPLETED",
        zalo="0904444444",
        created_at=old_dt,
        paid_at=old_dt,
        extra_data=json.dumps({"cash_paid_amount": 90000, "partner_cost_amount": 30000}),
    )

    # 5. Unpaid PENDING order -> must be ignored
    o5 = models.Order(
        order_id="MXHPEND5",
        service_type="mxh",
        package_id="tt_like",
        package_name="Tim TikTok",
        amount=50000,
        cost_amount=10000,
        status="PENDING",
        zalo="0905555555",
        created_at=now_vn,
        extra_data="{}",
    )

    fin1 = models.extract_order_financials(o1, cfg={})
    assert fin1["gross_amount"] == 50000
    assert fin1["voucher_used_amount"] == 20000
    assert fin1["cash_paid_amount"] == 30000
    assert fin1["partner_cost_amount"] == 20000

    fin2 = models.extract_order_financials(o2, cfg={})
    assert fin2["cash_paid_amount"] == 0
    assert fin2["voucher_used_amount"] == 45000
    assert fin2["gross_amount"] == 45000
    assert fin2["partner_cost_amount"] == 25000

    summary = models.get_profit_summary(None, orders=[o1, o2, o3, o4, o5], cfg={})
    assert set(summary.keys()) >= {"today", "month", "all_time"}
    today_p = summary["today"]
    all_p = summary["all_time"]

    # Today totals: o1 + o2 + o3 (o4 too old, o5 pending)
    assert today_p["paid_orders"] == 3
    assert today_p["cash_revenue"] == 30000 + 0 + 15000
    assert today_p["voucher_revenue"] == 20000 + 45000 + 0
    assert today_p["gross_revenue"] == 50000 + 45000 + 15000
    assert today_p["cost"] == 20000 + 25000 + 0
    # o3 is paid but has no cost price: the period has no final net profit, only the known part.
    assert today_p["unknown_cost_orders"] == 1
    assert today_p["real_net_profit"] is None
    assert today_p["known_cost_net_profit"] == (30000 + 0) - (20000 + 25000)
    assert today_p["top_service_key"] == "hotlike"
    assert today_p["by_service"]["hotlike"]["is_top_profit"] is True
    assert set(today_p["by_service"].keys()) == {"chungsuc", "hotlike", "locket", "mxh", "premium", "digital_stock"}

    # All-time totals include o4 (premium +60k net profit -> becomes top service)
    assert all_p["paid_orders"] == 4
    assert all_p["cash_revenue"] == 45000 + 90000
    assert all_p["cost"] == 45000 + 30000
    assert all_p["real_net_profit"] is None
    assert all_p["known_cost_net_profit"] == (135000 - 15000) - 75000
    assert all_p["top_service_key"] == "premium"
    assert all_p["by_service"]["premium"]["is_top_profit"] is True

    # Security leak check: internal cost & CRM fields stripped from public payloads
    sanitized = models.sanitize_client_payload_dict({
        "order_id": "HLTEST1",
        "partner_cost_amount": 20000,
        "cost_amount": 20000,
        "admin_note": "Khách ruột",
        "vip_override_tier": "VIP Đặc Cách",
        "vip_override_discount_pct": 15,
    })
    for forbidden in ("partner_cost_amount", "cost_amount", "admin_note", "vip_override_tier", "vip_override_discount_pct"):
        assert forbidden not in sanitized


def test_part2_admin_stats_piggybacks_profit_and_dual_watchdog():
    client = _admin_client()
    r = client.get("/api/admin/stats")
    assert r.status_code == 200
    d = r.get_json()
    assert d["ok"] is True
    assert "profit_summary" in d
    ps = d["profit_summary"]
    assert set(ps.keys()) >= {"today", "month", "all_time"}
    assert "by_service" in ps["today"]
    assert "tangtim_balance" in d
    assert "threshold" in d["tangtim_balance"]
    assert "low_balance" in d["tangtim_balance"]
    assert "mother_balance" in d
    assert "low_balance" in d["mother_balance"]
    assert "low_balance_alert_enabled" in d


# ==============================================================================
# PART 3: DUAL PARTNER LOW-BALANCE WATCHDOG (AUTONHANH & TANGTIM)
# ==============================================================================


def test_part3_dual_watchdog_thresholds_cooldown_and_batch_retry(monkeypatch):
    # 20-minute cooldown verification
    assert tg_bot._LOW_BALANCE_QR_COOLDOWN == 1200
    assert partners._MOTHER_BALANCE_ALERT_COOLDOWN == 1200

    # Test fetch_tangtim_balance_and_alert + cooldown + force bypass
    saved_cfg = copy.deepcopy(config_manager.config_manager.load_config() or {})
    test_cfg = copy.deepcopy(saved_cfg)
    test_cfg.setdefault("tangtim", {})
    test_cfg["tangtim"]["api_key"] = "test-tt-key"
    test_cfg["tangtim"]["api_url"] = "https://tangtim.vn/api/v2"
    test_cfg["tangtim"]["usd_rate"] = 25000
    test_cfg["tangtim"]["balance_alert_threshold"] = 60000
    test_cfg["min_tangtim_balance"] = 60000
    test_cfg["low_balance_alert_enabled"] = True

    monkeypatch.setattr(config_manager.config_manager, "load_config", lambda *a, **kw: copy.deepcopy(test_cfg))
    monkeypatch.setattr(config_manager.config_manager, "save_config", lambda c, *a, **kw: test_cfg.update(c) or True)

    class _FakeResp:
        status_code = 200

        def json(self):
            return {"balance": "1.50", "currency": "USD"}  # 37,500 VND < 60,000 threshold

    monkeypatch.setattr(partners, "pooled_post", lambda *a, **kw: _FakeResp())
    partners._last_tangtim_balance_alert_ts = 0.0

    sent_alerts = []

    def _fake_send_qr(**kwargs):
        sent_alerts.append(kwargs)
        return {"ok": True, "method": "photo"}

    monkeypatch.setattr(tg_bot, "send_low_balance_alert_with_qr", _fake_send_qr)

    # 1st call -> below threshold -> alert sent
    res1 = partners.fetch_tangtim_balance_and_alert(force=False, order_id="MXH111")
    assert res1["ok"] is True
    assert res1["balance_vnd"] == 37500
    assert res1["low_balance"] is True
    assert res1["alert_sent"] is True
    assert len(sent_alerts) == 1
    assert sent_alerts[0]["partner"] == "tangtim"

    # 2nd immediate non-forced call -> blocked by 20m cooldown
    res2 = partners.fetch_tangtim_balance_and_alert(force=False, order_id="MXH112")
    assert res2["ok"] is True
    assert res2["low_balance"] is True
    assert res2["alert_sent"] is False
    assert len(sent_alerts) == 1

    # Forced watchdog on "Not enough balance" error bypasses cooldown AND disabled toggle
    test_cfg["low_balance_alert_enabled"] = False
    res_skip = partners.post_dispatch_balance_watchdog(partner="tangtim", is_low_balance_error=False)
    assert res_skip.get("skipped_disabled") is True

    partners.post_dispatch_balance_watchdog(
        partner="tangtim",
        order_id="MXH999",
        is_low_balance_error=True,
        error_text="Not enough balance",
    )
    assert len(sent_alerts) == 2
    assert sent_alerts[1]["force"] is True
    assert sent_alerts[1]["order_id"] == "MXH999"

    # Admin endpoint persists thresholds and refreshes tangtim partner
    client = _admin_client()
    r_ref = client.post(
        "/api/admin/mother-balance/refresh",
        json={
            "partner": "tangtim",
            "min_mother_balance": 75000,
            "min_tangtim_balance": 65000,
            "low_balance_alert_enabled": True,
        },
    )
    assert r_ref.status_code == 200
    d_ref = r_ref.get_json()
    assert d_ref["ok"] is True
    assert d_ref["min_mother_balance"] == 75000
    assert d_ref["min_tangtim_balance"] == 65000
    assert d_ref["low_balance_alert_enabled"] is True
    assert d_ref["partner"] == "tangtim"

    # Telegram inline keyboard includes batch retry button
    kb = tg_admin_bot.build_low_balance_keyboard(partner="tangtim", order_id="MXH999")
    all_callbacks = [btn["callback_data"] for row in kb["inline_keyboard"] for btn in row]
    assert "d:rall:tangtim" in all_callbacks
    assert "d:bal:tangtim" in all_callbacks

    # Batch retry action scans stuck orders without partner_order_id and dispatches them
    tag = uuid.uuid4().hex[:6].upper()
    oid_stuck = f"MXHWAIT{tag}"
    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid_stuck,
                service_type="mxh",
                package_id="tt_like",
                package_name="Tim TikTok",
                amount=12000,
                paid_at=models.now_gmt7(),
                status="FAILED",
                partner_status="FAILED",
                partner_order_id=None,
                zalo="0912345678",
                uid="https://tiktok.com/@test/video/1",
                token=uuid.uuid4().hex,
                quantity=100,
                extra_data="{}",
            )
        )
        db.commit()
    finally:
        db.close()

    dispatched = []

    def _fake_tt_process(od):
        dispatched.append(od.get("order_id"))
        return True, "Dispatched OK"

    monkeypatch.setattr(partners, "tangtim_process_order", _fake_tt_process)

    try:
        ok_b, text_b, kb_b = tg_admin_bot._action_retry_pending_partner_orders("tangtim")
        assert ok_b is True
        assert oid_stuck in dispatched
        assert f"Thành công: <b>{len(dispatched)}</b>" in text_b
        assert "KẾT QUẢ ĐẨY BÙ ĐƠN CHỜ VỐN" in text_b
    finally:
        _cleanup_test_records(order_ids=[oid_stuck])


# ==============================================================================
# PART 4: ZALO CUSTOMER CRM (/admin/customers) & LIVE VIP OVERRIDE SYNC
# ==============================================================================


def test_part4_zalo_customer_crm_end_to_end_and_vip_override_sync():
    tag = uuid.uuid4().hex[:6].upper()
    phone = f"0988{int(time.time()) % 1000000:06d}"
    oid1 = f"HLCRM1{tag}"
    oid2 = f"LKCRM2{tag}"
    vcode = f"RFCRM{tag}"

    db = models.SessionLocal()
    try:
        now_vn = models.now_gmt7()
        db.add(
            models.Order(
                order_id=oid1,
                service_type="hotlike",
                package_id="fire",
                package_name="Tăng Hot Lửa",
                amount=35000,
                cost_amount=18000,
                status="COMPLETED",
                partner_status="SUCCESS",
                zalo=phone,
                uid="123456789",
                token=uuid.uuid4().hex,
                quantity=1000,
                created_at=now_vn,
                paid_at=now_vn,
                extra_data=json.dumps({"cash_paid_amount": 35000, "voucher_used_amount": 5000, "ign": "KhachTest"}),
            )
        )
        db.add(
            models.Order(
                order_id=oid2,
                service_type="locket",
                package_id="locket_gold",
                package_name="Locket Gold",
                amount=15000,
                cost_amount=0,
                status="COMPLETED",
                partner_status="SUCCESS",
                zalo=phone,
                uid="locket_user_crm",
                token=uuid.uuid4().hex,
                quantity=1,
                created_at=now_vn,
                paid_at=now_vn,
                extra_data=json.dumps({"cash_paid_amount": 15000, "locket_username": "locket_user_crm"}),
            )
        )
        db.add(
            models.RefundVoucher(
                code=vcode,
                amount=20000,
                initial_amount=20000,
                remaining_amount=20000,
                used_amount=0,
                status="ACTIVE",
                bound_target=phone,
                note="Tri ân CRM",
                usage_history="[]",
            )
        )
        db.commit()
    finally:
        db.close()

    unauth = app.test_client()
    client = _admin_client()

    try:
        # 1. Auth guards
        assert unauth.get("/admin/customers").status_code in (302, 401)
        assert unauth.get("/api/admin/customers").status_code == 401
        assert unauth.get(f"/api/admin/customers/{phone}/detail").status_code == 401
        assert unauth.post(f"/api/admin/customers/{phone}/vip-override", json={}).status_code == 401

        # 2. CRM HTML page renders 200
        r_page = client.get("/admin/customers")
        assert r_page.status_code == 200
        html_body = r_page.get_data(as_text=True)
        for elem in (
            'id="crmCustomersTableBody"',
            'id="crmSearchInput"',
            'id="modalCustomerDetail"',
            'id="modalCustomerVipOverride"',
            'id="modalCustomerGiftVoucher"',
        ):
            assert elem in html_body

        # 3. CRM list aggregates cash, voucher, orders, active voucher & targets
        r_list = client.get("/api/admin/customers")
        assert r_list.status_code == 200
        d_list = r_list.get_json()
        assert d_list["ok"] is True
        assert "summary" in d_list
        found = next((c for c in d_list["customers"] if c["zalo_phone"] == phone), None)
        assert found is not None
        assert found["total_cash_paid"] == 50000
        assert found["total_voucher_used"] == 5000
        assert found["total_orders"] == 2
        assert found["success_orders"] == 2
        assert found["active_voucher_balance"] == 20000
        assert any(t["value"] == "123456789" for t in found["targets"])
        assert any(t["value"] == "locket_user_crm" for t in found["targets"])

        # 4. 360° Customer Detail
        r_det = client.get(f"/api/admin/customers/{phone}/detail")
        assert r_det.status_code == 200
        d_det = r_det.get_json()
        assert d_det["ok"] is True
        assert d_det["customer"]["zalo_phone"] == phone
        assert len(d_det["orders"]) == 2
        assert any(v["code"] == vcode for v in d_det["vouchers"])

        # 5. VIP Override validation
        r_bad = client.post(
            f"/api/admin/customers/{phone}/vip-override",
            json={"vip_override_discount_pct": 80},
        )
        assert r_bad.status_code == 400

        # 6. Set VIP Override 12% + Alias + Note -> syncs live into /api/vip/check WITHOUT leaking admin_note!
        r_set = client.post(
            f"/api/admin/customers/{phone}/vip-override",
            json={
                "display_alias": "Anh Tuấn Đại Lý",
                "admin_note": "Mối ruột không cần cọc",
                "vip_override_tier": "Đối Tác Kim Cương",
                "vip_override_discount_pct": 12,
            },
        )
        assert r_set.status_code == 200
        d_set = r_set.get_json()
        assert d_set["ok"] is True
        assert d_set["vip_info"]["discount_pct"] == 12
        assert d_set["vip_info"]["is_vip_override"] is True

        # Public /api/vip/check reflects 12% immediately and never leaks admin_note
        r_pub = unauth.get(f"/api/vip/check?phone={phone}")
        assert r_pub.status_code == 200
        d_pub = r_pub.get_json()
        assert d_pub["ok"] is True
        assert d_pub["discount_pct"] == 12
        assert d_pub["is_vip"] is True
        assert "Đối Tác Kim Cương" in d_pub["tier_label"]
        assert "admin_note" not in d_pub
        assert "vip_override_tier" not in d_pub

        # 7. Clear override -> reverts back to auto tier (50k < 100k => 0%) while keeping alias & note
        r_clr = client.post(
            f"/api/admin/customers/{phone}/vip-override",
            json={"clear_override": True},
        )
        assert r_clr.status_code == 200
        d_clr = r_clr.get_json()
        assert d_clr["ok"] is True
        assert d_clr["profile"]["display_alias"] == "Anh Tuấn Đại Lý"
        assert d_clr["profile"]["admin_note"] == "Mối ruột không cần cọc"
        assert d_clr["vip_info"]["is_vip_override"] is False

        r_pub2 = unauth.get(f"/api/vip/check?phone={phone}")
        assert r_pub2.status_code == 200
        assert r_pub2.get_json()["discount_pct"] == 0
    finally:
        _cleanup_test_records(order_ids=[oid1, oid2], voucher_codes=[vcode], crm_phones=[phone])


def test_navigation_templates_and_css_integrity():
    base_html = (ROOT_DIR / "templates" / "admin" / "base.html").read_text(encoding="utf-8")
    dash_html = (ROOT_DIR / "templates" / "admin" / "dashboard.html").read_text(encoding="utf-8")
    settings_html = (ROOT_DIR / "templates" / "admin" / "settings.html").read_text(encoding="utf-8")
    admin_core_js = (ROOT_DIR / "static" / "js" / "admin_core.js").read_text(encoding="utf-8")
    admin_css = (ROOT_DIR / "static" / "css" / "admin.css").read_text(encoding="utf-8")

    assert "/admin/customers" in base_html
    assert "/admin/customers" in admin_core_js
    assert 'id="dashLowBalanceBanner"' in dash_html
    assert 'id="dashProfitPeriodTabs"' in dash_html
    assert 'id="serviceProfitMatrix"' in dash_html
    assert 'id="dashTangTimMinBalance"' in dash_html
    assert 'id="dashTangTimMinBalance"' in settings_html
    assert 'id="toggleLowBalanceAlerts"' in settings_html

    assert admin_css.count("{") == admin_css.count("}")

    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROOT_DIR / "templates")))
    for tpl in sorted((ROOT_DIR / "templates").rglob("*.html")):
        env.parse(tpl.read_text(encoding="utf-8"))
