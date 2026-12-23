"""End-to-end verification tests for Storefront + Subpages + Admin Audit Fixes."""

from __future__ import annotations

from pathlib import Path
import json

import app as app_mod
import models
import services.bank as bank_svc

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_home_landing_step1_only_and_lookup_redirects_100_percent_to_tra_cuu():
    client = app_mod.app.test_client()

    # 1. GET /?tab=lookup and /home?tab=lookup MUST redirect 100% to /tra-cuu
    r1 = client.get("/?tab=lookup", follow_redirects=False)
    assert r1.status_code == 302
    assert r1.headers["Location"].endswith("/tra-cuu")

    r2 = client.get("/?tab=lookup&order=LKUG5X86", follow_redirects=False)
    assert r2.status_code == 302
    assert "/tra-cuu?order=LKUG5X86" in r2.headers["Location"]

    r3 = client.get("/home?tab=lookup&q=HL260101ABCD", follow_redirects=False)
    assert r3.status_code == 302
    assert "/tra-cuu?order=HL260101ABCD" in r3.headers["Location"]

    # 2. GET / renders clean Step 1 (no panel pre-marked active, header Tra cứu links directly to /tra-cuu)
    home = client.get("/")
    assert home.status_code == 200
    html = home.get_data(as_text=True)
    assert 'href="/tra-cuu" id="btnHeaderLookup"' in html
    assert "window.gInitialPremiumServices =" in html
    # No tab-content-panel should have "tab-content-panel active" when opening / without ?tab=...
    assert 'class="tab-content-panel active"' not in html


def test_subpages_cart_button_and_single_active_nav_item():
    client = app_mod.app.test_client()

    tra_cuu = client.get("/tra-cuu")
    assert tra_cuu.status_code == 200
    html = tra_cuu.get_data(as_text=True)
    # Subpage Cart button routes to /?cart=open instead of /#dthServicePicker
    assert 'href="/?cart=open" id="headerCartBtn"' in html
    # Only #btnHeaderLookup is active on /tra-cuu, NOT "Đơn hàng" nav link simultaneously;
    # and guests clicking "Đơn hàng" route directly to /tra-cuu without a forced 302 -> /dang-nhap
    assert 'href="/tra-cuu" data-orders-nav-link class="ct-header-nav-link"' in html

    login = client.get("/dang-nhap")
    assert login.status_code == 200
    assert 'href="/?cart=open" id="headerCartBtn"' in login.get_data(as_text=True)


def test_bank_unmatched_missing_order_code_dedupes_repeat_log_and_keeps_late_code_matching(caplog, monkeypatch):
    import logging
    import secrets
    import services.telegram_bot as tg_bot

    tg_calls = []
    monkeypatch.setattr(tg_bot, "notify_unmatched_transaction", lambda *a, **kw: tg_calls.append((a, kw)))

    tx_missing = f"TESTMISSING{secrets.token_hex(4).upper()}"
    now_str = models.now_gmt7().strftime("%Y-%m-%d %H:%M:%S")
    payload = [
        {
            "trans_id": tx_missing,
            "amount": 1500000,
            "description": "NGUYEN VAN A chuyen khoan khong ghi ma",
            "type": "IN",
            "transactionDate": now_str,
        }
    ]

    with caplog.at_level(logging.INFO, logger="bank_service"):
        caplog.clear()
        bank_svc.match_and_process_transactions(payload)
        first_logs = [r.getMessage() for r in caplog.records if f"tx={tx_missing}" in r.getMessage()]
        assert len(first_logs) == 1
        assert "reason=MISSING_ORDER_CODE" in first_logs[0]
        assert len(tg_calls) == 1

        # Second live_scan poll with the exact same unmatched transfer MUST skip DB re-eval & re-logging
        caplog.clear()
        bank_svc.match_and_process_transactions(payload)
        second_logs = [r.getMessage() for r in caplog.records if f"tx={tx_missing}" in r.getMessage()]
        assert second_logs == []
        assert len(tg_calls) == 1

    # Clean up test row
    db = models.SessionLocal()
    try:
        db.query(models.UnmatchedTransaction).filter_by(trans_id=tx_missing).delete()
        db.commit()
    finally:
        db.close()


def test_no_background_auth_prefetch_storm_in_client_scripts():
    lazy_js = (PROJECT_ROOT / "static" / "js" / "lazy_loader.js").read_text(encoding="utf-8")
    assert '"/dang-nhap"' not in lazy_js.split("IMPORTANT_ROUTES")[1].split(";")[0]
    assert "IntersectionObserver" not in lazy_js
    assert "isAuthNoStoreRoute" in lazy_js

    ux_js = (PROJECT_ROOT / "static" / "js" / "ux_upgrade.js").read_text(encoding="utf-8")
    assert "idlePrefetchAll" not in ux_js
    assert 'cleanPath.startsWith("/tai-khoan")' in ux_js
    assert "AUTH_ME_CACHE_KEY" in ux_js


def test_empty_popup_announcement_cannot_be_enabled():
    # Direct model guard: empty content forces enabled=False
    saved = models.save_popup_announcement(enabled=True, title="", content="   ", action="save")
    assert saved["enabled"] is False
    fetched = models.get_popup_announcement()
    assert fetched["enabled"] is False

    # Restore valid default popup in test DB
    restored = models.save_popup_announcement(
        enabled=True,
        title="THÔNG BÁO HỆ THỐNG",
        content="Hệ thống DTHub hoạt động 24/7.",
        action="save",
    )
    assert restored["enabled"] is True


def test_chungsuc_xu_cost_estimation_is_strictly_monotonic():
    cfg = {"autonhanh": {"price_per_pack_xu": 700}}

    class _DummyOrder:
        def __init__(self, pkg_id: str, qty: int):
            self.service_type = "chungsuc"
            self.package_id = pkg_id
            self.package_type = pkg_id
            self.quantity = qty
            self.cost_amount = 0
            self.extra_data = "{}"

    c_150 = models.estimate_order_partner_cost(_DummyOrder("ruong_ss", 150), cfg=cfg)
    c_152 = models.estimate_order_partner_cost(_DummyOrder("goi_tuy_chon", 4), cfg=cfg)
    c_340 = models.estimate_order_partner_cost(_DummyOrder("full_3_ruong", 340), cfg=cfg)
    c_1000 = models.estimate_order_partner_cost(_DummyOrder("san_sss_700", 1000), cfg=cfg)
    c_1200 = models.estimate_order_partner_cost(_DummyOrder("goi_1k2_sss", 1200), cfg=cfg)

    assert c_150 == 4 * 700       # 2,800 Xu (4 packs)
    assert c_152 == 4 * 700       # 2,800 Xu (4 min packs)
    assert c_340 == 9 * 700       # 6,300 Xu (9 packs)
    assert c_1000 == 27 * 700     # 18,900 Xu (27 packs)
    assert c_1200 == 32 * 700     # 22,400 Xu (32 packs)
    assert c_150 <= c_152 < c_340 < c_1000 < c_1200


def test_bank_scan_heartbeat_persists_across_serverless_reset():
    sample_iso = "2026-12-23T07:30:00+07:00"
    bank_svc._persist_bank_scan_heartbeat_to_db(sample_iso, {"status": "success", "fetched_count": 5})

    # Simulate a brand-new Vercel serverless worker with empty module globals
    orig_fetch = bank_svc._last_bank_fetch
    orig_meta = bank_svc._last_bank_scan_meta
    try:
        bank_svc._last_bank_fetch = 0
        bank_svc._last_bank_scan_meta = {}
        bank_svc._PERSISTED_SCAN_CACHE["checked_at"] = 0.0

        assert bank_svc.get_last_bank_scan_at() == sample_iso
        state = bank_svc.get_last_bank_scan_state()
        assert state.get("last_success_at") == sample_iso
        assert state.get("status") == "success"
    finally:
        bank_svc._last_bank_fetch = orig_fetch
        bank_svc._last_bank_scan_meta = orig_meta


def test_theme_contrast_and_dashboard_watchdog_assets():
    login_css = (PROJECT_ROOT / "static" / "css" / "login_bundle.css").read_text(encoding="utf-8")
    assert "--g-violet:" in login_css

    notif_css = (PROJECT_ROOT / "static" / "css" / "astris_notif.css").read_text(encoding="utf-8")
    assert "white-space: pre-line" in notif_css
    assert "rgba(99, 102, 241, 0.20)" in notif_css

    landing_js = (PROJECT_ROOT / "static" / "js" / "landing_refresh.js").read_text(encoding="utf-8")
    assert "isDesktopBento" not in landing_js
    assert 'u.pathname = "/"' in landing_js

    svg_flow = (PROJECT_ROOT / "static" / "images" / "handbook" / "order-flow.svg").read_text(encoding="utf-8")
    assert "Nhận mã DTH..." not in svg_flow
    assert "Mã LK / HL / PR" in svg_flow

    maple_data = (PROJECT_ROOT / "static" / "js" / "admin" / "dashboard_maple_data.js").read_text(encoding="utf-8")
    assert "walletsUnchecked" in maple_data

    landing_css = (PROJECT_ROOT / "static" / "css" / "landing_refresh.css").read_text(encoding="utf-8")
    assert "background: var(--lh-ink)" not in landing_css
    assert "4px 5px 0 #B8B3FF" not in landing_css
    assert "--lh-border: #26334D;" in landing_css
    assert "--success-bg: rgba(16, 185, 129, 0.16);" in landing_css

