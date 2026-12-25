# -*- coding: utf-8 -*-
"""
Comprehensive QA regression suite covering all 21 audit fixes across:
- Group A (A.1 - A.5): Hotlike balance guard, Cart Locket+MXH formula parity,
  Locket completion helper & status updates, #headerCartBadge hidden.
- Group B (B.6, B.9, B.10, B.12): Shadowban >10M follower count, SEO TOC prefix stripping,
  Smart Clipboard filtering, viewport zoom & 14 Free Studio tools.
- Group C (C.13, C.15, C.17): Admin Inbox loading/empty states, Locket DNS count excluding no_dns,
  GET /admin 302 redirect to /admin/login?next=/admin.
- Group D (D.18 - D.21): Fail-closed customer Telegram webhook, Pay-For-Me owner auth,
  Admin logout token revocation & DB brute-force persistence, Telegram set-webhook CSRF/method,
  Gift claim firewall/blacklist, anti-abuse 10 unpaid auto-blacklist, Stock Vault export path,
  and 11s batch time-budget (`has_more=True`).

All tests use isolated temp SQLite DBs & mocked outbound HTTP/Telegram transports.
"""

from __future__ import annotations

import gc
import json
import re
import secrets
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from admin_helpers import arm_admin_csrf
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod  # noqa: E402
import models  # noqa: E402
import routes.admin as admin_routes  # noqa: E402
import routes.orders as orders_routes  # noqa: E402
import routes.pay_for_me as pfm_routes  # noqa: E402
import routes.seo as seo_routes  # noqa: E402
import services.firewall_service as fw_svc  # noqa: E402
import services.fulfillment as fulfillment_svc  # noqa: E402
import services.telegram_bot as tg_bot  # noqa: E402
import services.telegram_customer_service as tg_cust  # noqa: E402
from services.anti_abuse import reset_anti_abuse_state  # noqa: E402


NODE_BIN = shutil.which("node")


def _base_test_cfg() -> dict:
    return {
        "site_name": "DTHub",
        "services_enabled": {
            "chungsuc": True,
            "hotlike": True,
            "locket": True,
            "mxh": True,
            "premium": False,
        },
        "payment": {
            "bank_id": "970454",
            "bank_name": "BVBank",
            "account_number": "99ZP123456",
            "account_name": "DTH TEST",
        },
        "autonhanh": {
            "token": "test-an-token",
            "last_balance": 500000,
        },
        "tangtim": {
            "api_key": "test-tt-key",
            "last_balance_vnd": 500000,
            "usd_rate": 25500,
            "margin_percent": 50,
        },
        "hotlike_services": {
            "balance_alert_threshold": 2000,
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "markup_percent": 200,
                "mother_price_per_thousand": 1000,
                "price_tiers": [{"quantity": 2000, "provider_cost": 2000}],
            },
            "moment": {
                "enabled": True,
                "min_quantity": 2000,
                "markup_percent": 200,
                "mother_price_per_thousand": 800,
                "price_tiers": [{"quantity": 2000, "provider_cost": 1600}],
            },
        },
        "locket_packages": {
            "with_dns": {"name": "Giữ Gold (Vĩnh Viễn)", "price": 30000, "enabled": True},
            "no_dns": {"name": "Không Giữ Gold", "price": 10000, "enabled": True},
        },
        "services": [
            {
                "service_id": "S1",
                "name": "[1.06đ/lượt] Tăng Tym TikTok S1",
                "platform": "tiktok",
                "action": "like",
                "price_per_unit": 1.06,
                "unit_price": 1.06,
                "base_price": 0.6,
                "min": 100,
                "max": 100000,
                "active": True,
                "is_maintenance": False,
            }
        ],
        "featured_packages": [],
        "chungsuc_packages": {
            "full_3_ruong": {"name": "Full 3 Rương", "price": 20000, "turns": 340, "cost_price": 5000}
        },
        "premium_services": {},
        "shop_info": {
            "support_zalo": "https://zalo.me/0899195660",
            "support_phone": "0899195660",
            "support_telegram": "https://t.me/dth260106",
            "processing_time": "1 - 3 Phút",
            "announcement": "Hệ thống nạp tự động 24/7!",
            "guarantee_policy": "Cam kết uy tín 100%, hỗ trợ tận tâm 24/7.",
        },
        "telegram": {"chat_id": "999000111", "bot_token": "123456:TEST_ADMIN_BOT"},
    }


@pytest.fixture()
def audit_env(tmp_path, monkeypatch):
    """Isolated WAL SQLite DB + stubbed outbound HTTP/Telegram + clean caches."""
    db_file = tmp_path / f"audit_21_{uuid.uuid4().hex[:8]}.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=DELETE")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()

    session_factory = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine))
    monkeypatch.setattr(models, "engine", engine)
    monkeypatch.setattr(models, "SessionLocal", session_factory)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))
    if hasattr(models, "migrate_legacy_json_to_db"):
        monkeypatch.setattr(models, "migrate_legacy_json_to_db", lambda *a, **kw: None)
    models.Base.metadata.create_all(bind=engine)

    # Seed baseline ServiceConfig entries
    sess = session_factory()
    try:
        for skey, is_act in (
            ("chungsuc", True),
            ("hotlike", True),
            ("locket", True),
            ("mxh", True),
            ("premium", False),
        ):
            sess.add(models.ServiceConfig(service_key=skey, is_active=is_act, status_state="OPERATIONAL" if is_act else "MAINTENANCE"))
        sess.commit()
    finally:
        sess.close()

    cfg = _base_test_cfg()
    monkeypatch.setenv("ADMIN_PASSWORD", "audit-admin-secret")
    monkeypatch.delenv("CF_TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.delenv("CUSTOMER_TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)

    monkeypatch.setattr(app_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: cfg)
    monkeypatch.setattr(admin_routes.config_manager, "load_config", lambda: cfg)
    monkeypatch.setattr(orders_routes, "_get_resolved_services_enabled", lambda _c: cfg["services_enabled"])
    monkeypatch.setattr(
        orders_routes,
        "create_zalopay_qr",
        lambda amount, order_id: {
            "qr_url": f"https://img.vietqr.io/test/{order_id}?amount={amount}",
            "bank_name": "BVBank",
            "bank_number": "99ZP123456",
            "bank_holder_name": "DTH TEST",
        },
    )

    tg_alerts = []
    cust_notifs = []

    monkeypatch.setattr(
        tg_bot,
        "send_telegram_msg",
        lambda text, reply_markup=None, chat_id=None, **kw: tg_alerts.append(
            {"text": text, "reply_markup": reply_markup, "chat_id": chat_id}
        ) or True,
    )
    if hasattr(tg_bot, "send_telegram_message"):
        monkeypatch.setattr(
            tg_bot,
            "send_telegram_message",
            lambda text, reply_markup=None, chat_id=None, **kw: tg_alerts.append(
                {"text": text, "reply_markup": reply_markup, "chat_id": chat_id}
            ) or True,
        )
    monkeypatch.setattr(
        tg_cust,
        "notify_customer_order_status",
        lambda order_info, event_type="PAID", **kw: cust_notifs.append(
            {"order_info": order_info, "event_type": event_type}
        ) or True,
    )

    app_mod.invalidate_runtime_caches()
    fw_svc.invalidate_firewall_cache()
    pfm_routes.reset_pay_for_me_rate_limits()
    reset_anti_abuse_state()
    with admin_routes._ADMIN_LOGIN_FAIL_LOCK:
        admin_routes._ADMIN_LOGIN_FAIL_TRACKER.clear()

    app_mod.app.config["TESTING"] = True
    client = app_mod.app.test_client()

    try:
        yield {
            "client": client,
            "cfg": cfg,
            "session_factory": session_factory,
            "tg_alerts": tg_alerts,
            "cust_notifs": cust_notifs,
            "tmp_path": tmp_path,
        }
    finally:
        app_mod.invalidate_runtime_caches()
        fw_svc.invalidate_firewall_cache()
        pfm_routes.reset_pay_for_me_rate_limits()
        reset_anti_abuse_state()
        try:
            session_factory.close_all()
        except Exception:
            pass
        session_factory.remove()
        engine.dispose()
        gc.collect()


def _login_admin(client) -> dict:
    res = client.post(
        "/api/admin/login",
        json={"password": "audit-admin-secret"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert res.status_code == 200
    arm_admin_csrf(client)
    return res.get_json()


def _run_node(script: str) -> str:
    assert NODE_BIN, "node binary is required for JS verification"
    proc = subprocess.run(
        [NODE_BIN, "-e", script],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert proc.returncode == 0, f"node failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    return proc.stdout.strip()


# ==============================================================================
# A.1 (P0): Hotlike Fire balance guard synced on /, /api/public/*, /api/packages
# ==============================================================================
def test_a1_hotlike_low_balance_marks_fire_maintenance_everywhere(audit_env):
    client = audit_env["client"]
    cfg = audit_env["cfg"]
    tg_alerts = audit_env["tg_alerts"]

    # Warm RAM caches while balance is healthy
    app_mod.ram_cache_set(
        "public:hotlike_service_status",
        {"service_code": "FOLLOWHOT", "is_maintenance": False, "fire_maintenance": False, "moment_maintenance": False},
        ttl=60.0,
    )

    # Drop AutoNhanh balance below Hotlike Fire min_cost (2000 * 1000 / 1000 = 2000)
    # and keep above Moment min_cost (2000 * 800 / 1000 = 1600) to also test partial split
    cfg["autonhanh"]["last_balance"] = 1700
    tg_alerts.clear()

    r_cfg = client.get("/api/public/config")
    assert r_cfg.status_code == 200
    d_cfg = r_cfg.get_json()
    assert d_cfg["hotlike_service_status"]["fire_maintenance"] is True
    assert d_cfg["hotlike_service_status"]["moment_maintenance"] is False

    r_svc = client.get("/api/public/services")
    assert r_svc.status_code == 200
    hl_svcs = {s["id"]: s for s in r_svc.get_json()["catalog"]["hotlike"]["services"]}
    assert hl_svcs["fire"]["is_maintenance"] is True
    assert hl_svcs["fire"]["available"] is False
    assert hl_svcs["moment"]["available"] is True

    r_pkg = client.get("/api/packages")
    assert r_pkg.status_code == 200
    d_pkg = r_pkg.get_json()
    assert d_pkg["hotlike_service_status"]["fire_maintenance"] is True
    pkg_hl = {s["id"]: s for s in d_pkg["hotlike_services"]}
    assert pkg_hl["fire"]["available"] is False

    r_home = client.get("/")
    assert r_home.status_code == 200
    html = r_home.get_data(as_text=True)
    m_fire = re.search(r'<input[^>]*name="hotLikeService"[^>]*value="fire"[^>]*>', html)
    m_moment = re.search(r'<input[^>]*name="hotLikeService"[^>]*value="moment"[^>]*>', html)
    assert m_fire and m_moment
    assert 'data-maintenance="true"' in m_fire.group(0)
    assert re.search(r"\bdisabled\b", m_fire.group(0))
    assert 'data-maintenance="false"' in m_moment.group(0)
    assert "autonhanh" not in html.lower()

    # Browsing public endpoints must NOT spam Telegram Admin
    assert len(tg_alerts) == 0


# ==============================================================================
# A.2 (P1): Cart Locket no_dns (10,000đ) + MXH S1 (1,060đ) == 11,060đ (server & JS)
# ==============================================================================
def test_a2_cart_locket_no_dns_plus_mxh_s1_equals_11060(audit_env, mock_verified_locket_profiles):
    client = audit_env["client"]
    res = client.post(
        "/api/cart/checkout",
        json={
            "privacy_consent": True,
            "zalo": "0899195660",
            "items": [
                {
                    "service_type": "locket",
                    "username": "testuser01",
                    "package_type": "no_dns",
                    "package_id": "no_dns",
                    "quantity": 1,
                },
                {
                    "service_type": "mxh",
                    "service_id": "S1",
                    "platform": "tiktok",
                    "link": "https://www.tiktok.com/@testcreator/video/1234567890",
                    "quantity": 1000,
                },
            ],
        },
    )
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body["ok"] is True
    assert body["total_amount"] == 11060
    assert body["amount"] == 11060

    # Verify JS client formula extracted from static/js/app.js matches 11060
    app_js = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    m_round = re.search(r"function pyBankerRound[\s\S]*?window\.applyVipDiscountVnd = applyVipDiscountVnd;", app_js)
    assert m_round, "Could not locate applyVipDiscountVnd block in static/js/app.js"
    js_check = f"""
    const window = {{}};
    {m_round.group(0)}
    const mxhAfterSale = Math.max(1000, Math.round(1000 * 1.06));
    const mxhRaw = window.applyVipDiscountVnd(mxhAfterSale, 0, 1000, 1000);
    const locketRaw = 10000;
    const sumRaw = locketRaw + mxhRaw;
    const payable = sumRaw > 0 ? Math.max(2000, sumRaw) : 0;
    console.log(JSON.stringify({{ mxhRaw, sumRaw, payable }}));
    """
    parsed = json.loads(_run_node(js_check))
    assert parsed["mxhRaw"] == 1060
    assert parsed["sumRaw"] == 11060
    assert parsed["payable"] == 11060


# ==============================================================================
# A.3 (P1) & A.4 (P2): Locket completion helper + update-status + push
# ==============================================================================
def test_a3_a4_locket_push_and_update_status_gift_and_paywall(audit_env):
    client = audit_env["client"]
    sf = audit_env["session_factory"]
    cust_notifs = audit_env["cust_notifs"]
    _login_admin(client)

    sess = sf()
    try:
        # Affiliate referrer
        sess.add(models.AffiliateAccount(zalo_phone="0911111111", ref_code="REF888", custom_rate_pct=10.0))

        # 1) Unclaimed Locket gift order (tested via _admin_push_order_db_core)
        o_gift_push = models.Order(
            order_id="LK_GIFT_PUSH",
            service_type="locket",
            package_id="with_dns",
            package_type="with_dns",
            package_name="Locket Gold Quà Tặng",
            amount=30000,
            status="PAID",
                    paid_at=models.now_gmt7(),
            partner_status="WAITING",
            zalo="0899195660",
            username="GIFT_PENDING",
            target="GIFT_PENDING",
            token=secrets.token_hex(16),
            extra_data=json.dumps({"is_gift": True, "ref_code": "REF888"}),
        )
        sess.add(o_gift_push)
        sess.add(
            models.GiftLink(
                gift_token="gift_tok_push_1",
                order_code="LK_GIFT_PUSH",
                service_code="locket",
                package_name="Locket Gold Quà Tặng",
                quantity=1,
                claim_status="WAITING_PAYMENT",
            )
        )

        # 2) Unclaimed Locket gift order (tested via /api/admin/order/update-status -> COMPLETED)
        o_gift_upd = models.Order(
            order_id="LK_GIFT_UPD",
            service_type="locket",
            package_id="with_dns",
            package_type="with_dns",
            package_name="Locket Gold Quà Tặng 2",
            amount=30000,
            status="PAID",
                    paid_at=models.now_gmt7(),
            partner_status="WAITING",
            zalo="0899195661",
            username="GIFT_PENDING",
            target="GIFT_PENDING",
            token=secrets.token_hex(16),
            extra_data=json.dumps({"is_gift": True}),
        )
        sess.add(o_gift_upd)
        sess.add(
            models.GiftLink(
                gift_token="gift_tok_upd_2",
                order_code="LK_GIFT_UPD",
                service_code="locket",
                package_name="Locket Gold Quà Tặng 2",
                quantity=1,
                claim_status="WAITING_PAYMENT",
            )
        )

        # 3) Regular Locket with_dns order (push) - starts with empty token
        o_reg_push = models.Order(
            order_id="LK_REG_PUSH",
            service_type="locket",
            package_id="with_dns",
            package_type="with_dns",
            package_name="Giữ Gold (Vĩnh Viễn)",
            amount=30000,
            status="PAID",
                    paid_at=models.now_gmt7(),
            partner_status="WAITING",
            zalo="0899195662",
            username="locketvip01",
            target="locketvip01",
            token="",
            extra_data=json.dumps({"ref_code": "REF888"}),
        )
        sess.add(o_reg_push)
        sess.commit()
    finally:
        sess.close()

    # Push unclaimed gift -> stays PAID / GIFT_READY
    with app_mod.app.app_context():
        payload_gp, sc_gp = app_mod._admin_push_order_db_core("LK_GIFT_PUSH")
    assert sc_gp == 200 and payload_gp["ok"] is True

    # Update-status COMPLETED on unclaimed gift -> stays PAID / GIFT_READY
    r_gu = client.post(
        "/api/admin/order/update-status",
        json={"order_id": "LK_GIFT_UPD", "status": "COMPLETED"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert r_gu.status_code == 200
    assert r_gu.get_json()["status"] == "PAID"

    # Push regular with_dns Locket -> generates token, paywall links, affiliate & notify
    cust_notifs.clear()
    with app_mod.app.app_context():
        payload_rp, sc_rp = app_mod._admin_push_order_db_core("LK_REG_PUSH")
    assert sc_rp == 200 and payload_rp["ok"] is True
    assert len(cust_notifs) >= 1

    # 4) Regular Locket with_dns order (update-status) - created after push replaced "" token
    sess = sf()
    try:
        o_reg_upd = models.Order(
            order_id="LK_REG_UPD",
            service_type="locket",
            package_id="with_dns",
            package_type="with_dns",
            package_name="Giữ Gold (Vĩnh Viễn)",
            amount=30000,
            status="PAID",
                    paid_at=models.now_gmt7(),
            partner_status="WAITING",
            zalo="0899195663",
            username="locketvip02",
            target="locketvip02",
            token="",
            extra_data=json.dumps({"ref_code": "REF888"}),
        )
        sess.add(o_reg_upd)
        sess.commit()
    finally:
        sess.close()

    # Update-status COMPLETED on regular with_dns Locket
    cust_notifs.clear()
    r_ru = client.post(
        "/api/admin/order/update-status",
        json={"order_id": "LK_REG_UPD", "status": "COMPLETED"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert r_ru.status_code == 200
    assert r_ru.get_json()["status"] == "COMPLETED"
    assert len(cust_notifs) >= 1

    sess = sf()
    try:
        gp = sess.get(models.Order, "LK_GIFT_PUSH")
        gu = sess.get(models.Order, "LK_GIFT_UPD")
        gl_p = sess.query(models.GiftLink).filter_by(order_code="LK_GIFT_PUSH").first()
        gl_u = sess.query(models.GiftLink).filter_by(order_code="LK_GIFT_UPD").first()
        assert gp.status == "PAID" and gp.partner_status == "GIFT_READY"
        assert gu.status == "PAID" and gu.partner_status == "GIFT_READY"
        assert gl_p.claim_status == "READY"
        assert gl_u.claim_status == "READY"

        for oid in ("LK_REG_PUSH", "LK_REG_UPD"):
            row = sess.get(models.Order, oid)
            assert row.status == "COMPLETED"
            assert row.token and len(row.token) >= 16
            assert row.module_link == f"/api/download/sgmodule?order_id={oid}&token={row.token}"
            assert app_mod.LOCKET_SHADOW_MODULE_URL not in (row.module_link or "")
            assert f"&token={row.token}" in (row.dns_link or "")
            assert row.dns_link.startswith("/download-config?")
            comm = sess.query(models.AffiliateCommissionLog).filter_by(order_id=oid).first()
            assert comm is not None and comm.commission_amount == 3000
    finally:
        sess.close()


# ==============================================================================
# A.5 (P2), B.6 (P1), B.9, B.10, B.12 (P2)
# ==============================================================================
def test_a5_b12_home_cart_badge_viewport_and_14_studio_tools(audit_env):
    client = audit_env["client"]
    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)

    # A.5: #headerCartBadge has hidden attribute
    m_badge = re.search(r'<span[^>]*id="headerCartBadge"[^>]*>', html)
    assert m_badge, "#headerCartBadge missing in GET /"
    assert re.search(r"\bhidden\b", m_badge.group(0)), f"#headerCartBadge missing hidden attr: {m_badge.group(0)}"

    # B.12: viewport unlocked & Free Tools studio has exactly 15 tabs & count 15
    m_vp = re.search(r'<meta[^>]*name="viewport"[^>]*content="([^"]*)"', html)
    assert m_vp, "viewport meta missing"
    vp_content = m_vp.group(1).lower()
    assert "user-scalable=no" not in vp_content
    assert "maximum-scale=1.0" not in vp_content

    m_tabs = re.search(r'<div[^>]*id="toolsStudioTabs"[^>]*>([\s\S]*?)</div>', html)
    assert m_tabs, "#toolsStudioTabs missing"
    assert 'data-tools-count="17"' in m_tabs.group(0)
    studio_links = re.findall(r'<a\b[^>]*class="[^"]*\btool-tab-pill\b[^"]*"', m_tabs.group(1))
    assert len(studio_links) == 17, f"Expected 17 studio tool buttons, got {len(studio_links)}"


def test_b6_shadowban_over_10m_followers_preserved(audit_env):
    client = audit_env["client"]
    report = seo_routes._evaluate_shadowban_metrics(
        profile={"username": "megastar", "follower_count": 25_000_000, "video_count": 500, "heart_count": 1_000_000_000},
        metrics={"avg_views": 500_000, "avg_likes": 50_000, "total_views": 5_000_000, "like_rate_pct": 10.0, "engagement_rate_pct": 12.0},
        videos=[],
        health_score=95,
        recommended_boost={},
        manual_mode=True,
    )
    assert report["profile"]["follower_count"] == 25_000_000

    res = client.post(
        "/api/tools/shadowban-check",
        json={"manual_mode": True, "follower_count": 25_000_000, "avg_views": 100_000, "avg_likes": 5_000},
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["ok"] is True
    assert body["profile"]["follower_count"] == 25_000_000


def test_b9_seo_page_toc_strips_numeric_prefix():
    seo_html = (ROOT_DIR / "templates" / "seo_page.html").read_text(encoding="utf-8")
    assert r"replace(/^\s*\d+[\.\)]\s*/, " in seo_html
    js = r"""
    const samples = ["1. Giới thiệu dịch vụ", "2) Bảng giá chi tiết", "10. Câu hỏi thường gặp"];
    const stripped = samples.map(s => s.trim().replace(/^\s*\d+[\.\)]\s*/, ""));
    console.log(JSON.stringify(stripped));
    """
    out = json.loads(_run_node(js))
    assert out == ["Giới thiệu dịch vụ", "Bảng giá chi tiết", "Câu hỏi thường gặp"]


def test_b10_smart_clipboard_ignores_common_words_and_detects_locket():
    js = r"""
    const fs = require("fs");
    const code = fs.readFileSync("static/js/smart_clipboard.js", "utf8");
    const window = {};
    let locketActive = false;
    const document = {
      getElementById(id) {
        if (id === "panel-locket") {
          return { classList: { contains: (c) => locketActive && c === "active" } };
        }
        return null;
      },
      addEventListener() {}
    };
    const navigator = {};
    eval(code);
    const d = window.DthSmartClipboard.detectTarget;
    locketActive = false;
    const outside = {
      gold: d("Gold"),
      vip: d("VIP"),
      tiktok: d("TikTok"),
      atUser: d("@user"),
      locketCam: d("https://locket.cam/user"),
      locketCom: d("https://locket.com/user")
    };
    locketActive = true;
    const inside = {
      gold: d("Gold"),
      vip: d("VIP"),
      tiktok: d("TikTok"),
      atUser: d("@user"),
      bareUser: d("minhan04")
    };
    console.log(JSON.stringify({ outside, inside }));
    """
    res = json.loads(_run_node(js))
    for k in ("gold", "vip", "tiktok"):
        assert res["outside"][k] is None
        assert res["inside"][k] is None
    assert res["outside"]["atUser"]["tab"] == "locket" and res["outside"]["atUser"]["target"] == "user"
    assert res["outside"]["locketCam"]["tab"] == "locket" and res["outside"]["locketCam"]["target"] == "user"
    assert res["outside"]["locketCom"]["tab"] == "locket" and res["outside"]["locketCom"]["target"] == "user"
    assert res["inside"]["atUser"]["target"] == "user"
    assert res["inside"]["bareUser"]["target"] == "minhan04"


# ==============================================================================
# C.13 (P1), C.15 (P2), C.17 (P3)
# ==============================================================================
def test_c13_c15_admin_inbox_and_locket_dns_exclude_no_dns(audit_env):
    client = audit_env["client"]

    # C.13: /admin/inbox uses .inbox-loading-state, not .inbox-empty-state for loading placeholder
    _login_admin(client)
    r_inbox = client.get("/admin/inbox")
    assert r_inbox.status_code == 200
    inbox_html = r_inbox.get_data(as_text=True)
    assert 'class="inbox-loading-state"' in inbox_html
    assert 'class="inbox-empty-state">Đang tải' not in inbox_html

    # C.15: locket.js excludes no_dns / không giữ from DNS counter
    locket_js = (ROOT_DIR / "static" / "js" / "admin" / "locket.js").read_text(encoding="utf-8")
    m_sum = re.search(r"function updateFilteredSummary\(filtered, statusVal, q\)\s*\{[\s\S]*?\n  \}", locket_js)
    assert m_sum, "updateFilteredSummary not found in static/js/admin/locket.js"
    js_dns = f"""
    const counts = {{}};
    const C = {{ formatVND: (n) => String(n) }};
    const document = {{
      getElementById(id) {{
        if (!counts[id]) counts[id] = {{ textContent: "", style: {{}} }};
        return counts[id];
      }}
    }};
    {m_sum.group(0)}
    updateFilteredSummary([
      {{ amount: 10000, package_type: "no_dns", package_name: "Locket Gold Cơ Bản (Không giữ Gold)" }},
      {{ amount: 10000, package_type: "", package_name: "Không giữ Gold" }},
      {{ amount: 30000, package_type: "with_dns", package_name: "Locket Gold Giữ Vĩnh Viễn" }}
    ], "ALL", "");
    console.log(JSON.stringify({{
      total: counts.lkFilteredCount.textContent,
      dns: counts.lkFilteredDnsCount.textContent
    }}));
    """
    dns_res = json.loads(_run_node(js_dns))
    assert dns_res["total"] == "3"
    assert dns_res["dns"] == "1"


def test_c17_unauthenticated_admin_redirects_302(audit_env):
    client = audit_env["client"]
    # C.17: Unauthenticated GET /admin must return 302 redirect to /admin/login?next=/admin
    r_unauth = client.get("/admin", follow_redirects=False)
    assert r_unauth.status_code == 302, f"Expected 302 redirect on GET /admin, got {r_unauth.status_code}"
    assert "/admin/login?next=/admin" in (r_unauth.headers.get("Location") or "")


# ==============================================================================
# D.18 (P0): Customer Telegram Webhook fail-closed & sync_customer_bot_webhook
# ==============================================================================
def test_d18_customer_webhook_fail_closed_and_sync_saves_secret(audit_env, monkeypatch):
    client = audit_env["client"]
    sf = audit_env["session_factory"]

    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", "999000:CUST_BOT_TOK")
    monkeypatch.delenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", raising=False)

    # Missing secret -> 503
    r_503 = client.post("/api/telegram/customer-webhook", json={"update_id": 1})
    assert r_503.status_code == 503

    # Sync webhook -> auto-generates secret, saves in DB Setting, passes secret_token to setWebhook
    captured_posts = []
    def _fake_get(url, timeout=10.0):
        if url.endswith("/getMe"):
            return SimpleNamespace(status_code=200, json=lambda: {"ok": True, "result": {"username": "huonglyai_bot"}})
        if url.endswith("/getWebhookInfo"):
            return SimpleNamespace(status_code=200, json=lambda: {"ok": True, "result": {"url": "https://dth206.vercel.app/api/telegram/customer-webhook", "pending_update_count": 0}})
        return SimpleNamespace(status_code=404, json=lambda: {"ok": False})

    def _fake_post(url, json=None, timeout=10.0):
        captured_posts.append((url, json))
        return SimpleNamespace(status_code=200, json=lambda: {"ok": True, "result": True})

    sess = sf()
    try:
        sync_res = tg_cust.sync_customer_bot_webhook(
            bot_token="999000:CUST_BOT_TOK",
            db=sess,
            http_get=_fake_get,
            http_post=_fake_post,
        )
        assert sync_res["ok"] is True
        set_wh_calls = [p for u, p in captured_posts if u.endswith("/setWebhook")]
        assert len(set_wh_calls) == 1
        sent_secret = set_wh_calls[0].get("secret_token")
        assert sent_secret and len(sent_secret) >= 20

        # Saved in DB Setting
        row_sec = sess.query(models.Setting).filter_by(key=tg_cust.SETTING_KEY_WEBHOOK_SECRET).first()
        row_strict = sess.query(models.Setting).filter_by(key=tg_cust.SETTING_KEY_WEBHOOK_STRICT).first()
        assert row_sec is not None and row_sec.value == sent_secret
        assert row_strict is not None and row_strict.value == "1"
    finally:
        sess.close()

    # Missing header -> 403
    r_no_hdr = client.post("/api/telegram/customer-webhook", json={"update_id": 2})
    assert r_no_hdr.status_code == 403

    # Wrong header -> 403
    r_bad_hdr = client.post(
        "/api/telegram/customer-webhook",
        json={"update_id": 3},
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong-secret"},
    )
    assert r_bad_hdr.status_code == 403

    # Matching secret -> 200
    monkeypatch.setattr(tg_cust, "process_customer_telegram_update", lambda upd: {"handled": True})
    r_ok = client.post(
        "/api/telegram/customer-webhook",
        json={"update_id": 4, "message": {"text": "/start", "chat": {"id": 123}}},
        headers={"X-Telegram-Bot-Api-Secret-Token": sent_secret},
    )
    assert r_ok.status_code == 200
    assert r_ok.get_json()["ok"] is True


# ==============================================================================
# D.19 (P1): Pay-For-Me owner auth & anti-overwrite
# ==============================================================================
def test_d19_pay_for_me_requires_owner_and_blocks_overwrite(audit_env):
    client = audit_env["client"]
    sf = audit_env["session_factory"]

    order_token = secrets.token_hex(16)
    sess = sf()
    try:
        sess.add(
            models.Order(
                order_id="LK_PFM_01",
                service_type="locket",
                package_id="with_dns",
                package_name="Giữ Gold",
                amount=30000,
                status="PENDING",
                partner_status="WAITING",
                zalo="0899195660",
                username="pfmuser",
                target="pfmuser",
                token=order_token,
            )
        )
        sess.commit()
    finally:
        sess.close()

    # Valid owner by zalo -> 200 creates initial link
    r_ok = client.post(
        "/api/pay-for-me/create",
        json={
            "order_code": "LK_PFM_01",
            "zalo": "0899195660",
            "sender_alias": "Minh An",
            "message": "Thanh toan giup minh nha",
        },
    )
    assert r_ok.status_code == 200
    assert r_ok.get_json()["sender_alias"] == "Minh An"

    # Missing auth -> 403, alias/message intact
    r_no_auth = client.post(
        "/api/pay-for-me/create",
        json={"order_code": "LK_PFM_01", "sender_alias": "Attacker", "message": "Scam"},
    )
    assert r_no_auth.status_code == 403

    # Wrong zalo & wrong token -> 403, alias/message intact
    r_bad_auth = client.post(
        "/api/pay-for-me/create",
        json={
            "order_code": "LK_PFM_01",
            "zalo": "0900000000",
            "token": "wrong-token",
            "sender_alias": "Attacker",
            "message": "Scam",
        },
    )
    assert r_bad_auth.status_code == 403

    sess = sf()
    try:
        row = sess.query(models.PayForMeLink).filter_by(order_code="LK_PFM_01").first()
        assert row is not None
        assert row.sender_alias == "Minh An"
        assert row.message == "Thanh toan giup minh nha"
    finally:
        sess.close()

    # Valid owner by order token -> 200
    r_tok_ok = client.post(
        "/api/pay-for-me/create",
        json={"order_code": "LK_PFM_01", "token": order_token, "sender_alias": "Minh An Updated"},
    )
    assert r_tok_ok.status_code == 200
    assert r_tok_ok.get_json()["sender_alias"] == "Minh An Updated"


# ==============================================================================
# D.20 (P1): Admin token revocation on logout, clean login URL, persistent 429
# ==============================================================================
def test_d20_admin_logout_revokes_token_clean_url_and_db_bruteforce(audit_env):
    client = audit_env["client"]

    # admin_login.html must not append ?at=
    login_html = (ROOT_DIR / "templates" / "admin_login.html").read_text(encoding="utf-8")
    assert "?at=" not in login_html and "&at=" not in login_html

    # Login returns JSON admin_token
    login_data = _login_admin(client)
    old_token = login_data.get("admin_token")
    assert old_token

    # Token works before logout
    r_pre = client.get("/api/admin/stats", headers={"X-Admin-Token": old_token})
    assert r_pre.status_code == 200

    # Logout revokes old_token immediately
    r_out = client.post(
        "/api/admin/logout",
        headers={"X-Admin-Token": old_token, "X-Requested-With": "XMLHttpRequest"},
    )
    assert r_out.status_code == 200

    # New anonymous client holding old_token must get 401
    client2 = app_mod.app.test_client()
    r_revoked = client2.get("/api/admin/stats", headers={"X-Admin-Token": old_token})
    assert r_revoked.status_code == 401

    # Immediate re-login succeeds and issues working new token
    relogin = _login_admin(client2)
    new_token = relogin.get("admin_token")
    assert new_token and new_token != old_token
    r_new = client2.get("/api/admin/stats", headers={"X-Admin-Token": new_token})
    assert r_new.status_code == 200

    # Brute-force 429 persists even after RAM _ADMIN_LOGIN_FAIL_TRACKER is wiped (cold-start)
    client_bf = app_mod.app.test_client()
    for _ in range(admin_routes._ADMIN_LOGIN_MAX_FAILS):
        r_fail = client_bf.post(
            "/api/admin/login",
            json={"password": "wrong-password"},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert r_fail.status_code == 401

    with admin_routes._ADMIN_LOGIN_FAIL_LOCK:
        admin_routes._ADMIN_LOGIN_FAIL_TRACKER.clear()

    r_locked = client_bf.post(
        "/api/admin/login",
        json={"password": "audit-admin-secret"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert r_locked.status_code == 429


# ==============================================================================
# D.21 (P1): set-webhook method/CSRF, gift claim firewall, 10-order auto-blacklist,
#            admin_core stock-vault export recognition, 11s batch time-budget
# ==============================================================================
def test_d21_set_webhook_csrf_gift_firewall_auto_blacklist_stock_export_and_11s_budget(audit_env, monkeypatch):
    client = audit_env["client"]
    sf = audit_env["session_factory"]

    # 1) GET /api/telegram/set-webhook -> 405; cross-origin POST -> 403
    _login_admin(client)
    r_get_wh = client.get("/api/telegram/set-webhook")
    assert r_get_wh.status_code == 405

    r_xorig = client.post(
        "/api/telegram/set-webhook",
        headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site", "X-Requested-With": "XMLHttpRequest"},
        json={},
    )
    assert r_xorig.status_code == 403

    # 2) Gift claim blocked by Firewall / Blacklist -> 403
    sess = sf()
    try:
        sess.add(
            models.Order(
                order_id="LK_GIFT_FW",
                service_type="locket",
                package_id="with_dns",
                package_name="Giữ Gold",
                amount=30000,
                status="PAID",
                partner_status="GIFT_READY",
                zalo="0899195660",
                username="GIFT_PENDING",
                target="GIFT_PENDING",
                token=secrets.token_hex(16),
                extra_data=json.dumps({"is_gift": True}),
            )
        )
        sess.add(
            models.GiftLink(
                gift_token="gift_fw_tok_1",
                order_code="LK_GIFT_FW",
                service_code="locket",
                package_name="Giữ Gold",
                quantity=1,
                claim_status="READY",
            )
        )
        sess.commit()
    finally:
        sess.close()

    fw_svc.add_firewall_rule("target", "@blocked_receiver", reason="Target banned", duration_hours=None)
    r_claim = client.post("/api/gift/gift_fw_tok_1/claim", json={"target": "@blocked_receiver"})
    assert r_claim.status_code == 403

    # 3) _enforce_public_order_guards triggers auto-blacklist on >= 10 unpaid orders & 0 paid
    spam_ip = "203.0.113.55"
    sess = sf()
    try:
        for i in range(10):
            sess.add(
                models.Order(
                    order_id=f"HL_SPAM_{i}",
                    service_type="hotlike",
                    package_id="fire",
                    package_name="Hot lửa",
                    amount=6000,
                    status="PENDING" if i % 2 == 0 else "EXPIRED",
                    partner_status="WAITING",
                    zalo="0912345678",
                    uid="1234567890",
                    target="1234567890",
                    token=secrets.token_hex(16),
                    ip_address=spam_ip,
                )
            )
        sess.commit()
    finally:
        sess.close()

    with app_mod.app.test_request_context("/api/order/create", method="POST", environ_base={"REMOTE_ADDR": spam_ip}):
        _ip, guard_resp = app_mod._enforce_public_order_guards({"privacy_consent": True, "zalo": "0912345678", "uid": "1234567890"}, "hotlike", zalo="0912345678", check_rate=False)
    assert guard_resp is not None and guard_resp[1] == 403
    bl_hit, _bl_reason = models.is_blacklisted(ip=spam_ip)
    assert bl_hit is True

    # 4) admin_core.js recognizes /api/admin/stock-vault/products/1/export
    admin_core_js = (ROOT_DIR / "static" / "js" / "admin_core.js").read_text(encoding="utf-8")
    m_adm = re.search(r"function isInternalAdminPath\(pathname\)[\s\S]*?function inferAdminDownloadFilename\(pathname\)[\s\S]*?\n  \}", admin_core_js)
    assert m_adm, "isInternalAdminPath/inferAdminDownloadFilename missing in admin_core.js"
    js_adm = f"""
    {m_adm.group(0)}
    console.log(JSON.stringify({{
      recognized: isInternalAdminPath("/api/admin/stock-vault/products/1/export"),
      filename: inferAdminDownloadFilename("/api/admin/stock-vault/products/1/export")
    }}));
    """
    adm_res = json.loads(_run_node(js_adm))
    assert adm_res["recognized"] is True
    assert adm_res["filename"] == "stock_product_1.txt"

    # 5) 11s batch time-budget returns has_more=True on sync-all and bulk
    assert admin_routes._BATCH_TIME_BUDGET_SEC == 11.0
    sess = sf()
    try:
        for i in range(3):
            sess.add(
                models.Order(
                    order_id=f"TT_BUDGET_{i}",
                    service_type="mxh",
                    package_id="S1",
                    package_name="MXH",
                    amount=5000,
                    status="PROCESSING",
                    partner_status="PROCESSING",
                    zalo="0899195660",
                    link="https://www.tiktok.com/@a/video/1",
                    target="https://www.tiktok.com/@a/video/1",
                    token=secrets.token_hex(16),
                )
            )
        sess.commit()
    finally:
        sess.close()

    # Force monotonic() to jump >= 12s after first call inside endpoint
    mono_calls = {"n": 0}
    def _fake_monotonic():
        mono_calls["n"] += 1
        return 100.0 if mono_calls["n"] == 1 else 120.0

    monkeypatch.setattr(admin_routes.time, "monotonic", _fake_monotonic)
    r_sync = client.post("/api/admin/orders/sync-all", headers={"X-Requested-With": "XMLHttpRequest"})
    assert r_sync.status_code == 200
    d_sync = r_sync.get_json()
    assert d_sync["has_more"] is True
    assert d_sync["remaining_count"] == 3
    assert len(d_sync["remaining_codes"]) == 3

    mono_calls["n"] = 0
    r_bulk = client.post(
        "/api/admin/orders/bulk",
        json={"action": "complete", "order_codes": ["TT_BUDGET_0", "TT_BUDGET_1", "TT_BUDGET_2"]},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert r_bulk.status_code == 200
    d_bulk = r_bulk.get_json()
    assert d_bulk["has_more"] is True
    assert d_bulk["remaining_count"] == 3
    assert d_bulk["remaining_codes"] == ["TT_BUDGET_0", "TT_BUDGET_1", "TT_BUDGET_2"]
