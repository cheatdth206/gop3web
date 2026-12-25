# -*- coding: utf-8 -*-
"""
Phase 17A — Track 1A Tests:
  - services/firewall_service.py (IP/CIDR, VN phone, Target normalization, 24h vs permanent, 15s RAM cache & invalidation)
  - services/pricing_advisor.py (lower_hook, raise_margin, traffic fallback, zero internal partner leakage)
  - routes/firewall.py (/admin/firewall, /api/admin/firewall/*, /api/admin/pricing-advisor, auth 401 & CSRF 403)
All tests run against an isolated temp SQLite database (zero writes to dth_services.db, zero ResourceWarning).
"""

import json
import re
import secrets
from datetime import timedelta
from pathlib import Path

import pytest
from admin_helpers import arm_admin_csrf
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
from app import app
from services.firewall_service import (
    add_firewall_rule,
    check_firewall_block,
    delete_firewall_rule,
    invalidate_firewall_cache,
    list_firewall_rules,
    normalize_firewall_value,
    toggle_firewall_rule,
)
from services.pricing_advisor import generate_pricing_advice

ROOT_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "phase17a_track1a.db"
    tmp_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    tmp_session_factory = sessionmaker(autocommit=False, autoflush=False, bind=tmp_engine)

    monkeypatch.setattr(models, "engine", tmp_engine)
    monkeypatch.setattr(models, "SessionLocal", tmp_session_factory)
    models.init_db(force=True)
    invalidate_firewall_cache()

    try:
        yield tmp_session_factory
    finally:
        invalidate_firewall_cache()
        tmp_engine.dispose()


def _login_admin(client, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "track1a-secret-pass")
    res = client.post(
        "/api/admin/login",
        json={"password": "track1a-secret-pass"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert res.status_code == 200
    arm_admin_csrf(client)
    return res.get_json()


def test_firewall_normalization_and_blocking_ip_phone_target(isolated_db):
    assert normalize_firewall_value("ip", "  ::ffff:203.0.113.10  ") == "203.0.113.10"
    assert normalize_firewall_value("ip", "198.51.100.42/24") == "198.51.100.0/24"
    assert normalize_firewall_value("phone", "+84 912-345-678") == "0912345678"
    assert normalize_firewall_value("phone", "84912345678") == "0912345678"
    assert normalize_firewall_value("phone", "0912.345.678") == "0912345678"
    assert normalize_firewall_value("target", "  HTTPS://WWW.TikTok.com/@SpamUser/// ") == "tiktok.com/@spamuser"
    assert normalize_firewall_value("target", " @LocketVip ") == "locketvip"

    # Add rules for IP, CIDR, phone, and target
    add_firewall_rule("ip", "203.0.113.10", reason="IP spam flood", duration_hours=None)
    add_firewall_rule("ip", "198.51.100.0/24", reason="Subnet botnet", duration_hours=24)
    add_firewall_rule("phone", "+84 912 345 678", reason="Bom thanh toán", duration_hours=None)
    add_firewall_rule("target", "https://www.tiktok.com/@SpamUser/", reason="Target lạm dụng", duration_hours=24)
    add_firewall_rule("target", "@locket_bad", reason="Locket spam", duration_hours=None)

    # IP exact & IPv4-mapped IPv6
    blocked, reason, matched = check_firewall_block(ip="::ffff:203.0.113.10")
    assert blocked is True
    assert "IP spam flood" in reason
    assert matched["rule_type"] == "ip"
    assert matched["is_permanent"] is True

    # IP CIDR subnet match
    blocked_cidr, reason_cidr, matched_cidr = check_firewall_block(ip="198.51.100.77")
    assert blocked_cidr is True
    assert "Subnet botnet" in reason_cidr
    assert matched_cidr["is_permanent"] is False

    # Phone variations all blocked
    for raw_phone in ("0912345678", "+84 912-345-678", "84912345678", "0912.345.678"):
        b_p, r_p, m_p = check_firewall_block(phone=raw_phone)
        assert b_p is True, f"Expected phone {raw_phone} to be blocked"
        assert "Bom thanh toán" in r_p
        assert m_p["value"] == "0912345678"

    # Target variations (including query-string bypass attempt) all blocked
    for raw_t in (
        "https://www.tiktok.com/@SpamUser/",
        "http://tiktok.com/@spamuser",
        "tiktok.com/@spamuser?utm_source=bypass",
        "TIKTOK.COM/@SPAMUSER/",
    ):
        b_t, r_t, m_t = check_firewall_block(target=raw_t)
        assert b_t is True, f"Expected target {raw_t} to be blocked"
        assert "Target lạm dụng" in r_t
        assert m_t["rule_type"] == "target"

    b_lk, _, _ = check_firewall_block(target="locket_bad")
    assert b_lk is True

    # Clean traffic passes
    b_clean, r_clean, m_clean = check_firewall_block(
        ip="192.0.2.5",
        phone="0988777666",
        target="https://tiktok.com/@legit_buyer",
    )
    assert (b_clean, r_clean, m_clean) == (False, "", None)


def test_firewall_expiry_24h_vs_permanent_upsert_and_cache_invalidation(isolated_db):
    r_24h = add_firewall_rule("ip", "192.0.2.88", reason="Temp 24h", duration_hours=24)
    assert r_24h["is_permanent"] is False
    assert r_24h["is_expired"] is False
    assert r_24h["expires_at"] is not None

    r_perm = add_firewall_rule("phone", "0905111222", reason="Ban permanent", duration_hours=0)
    assert r_perm["is_permanent"] is True
    assert r_perm["is_expired"] is False
    assert r_perm["expires_at"] is None

    # Warm RAM cache
    assert check_firewall_block(ip="192.0.2.88")[0] is True
    assert check_firewall_block(phone="0905111222")[0] is True

    # Direct DB mutation WITHOUT cache invalidation -> cache serves previous state within 15s
    db = isolated_db()
    try:
        row_perm = db.query(models.FirewallRule).filter_by(id=r_perm["id"]).first()
        row_perm.is_active = False
        db.commit()
    finally:
        db.close()

    assert check_firewall_block(phone="0905111222")[0] is True  # still in 15s RAM cache
    invalidate_firewall_cache()
    assert check_firewall_block(phone="0905111222")[0] is False  # refreshed immediately

    # Upsert same (phone, 0905111222) reactivates without creating duplicate rows
    r_upserted = add_firewall_rule("phone", "0905111222", reason="Re-banned", duration_hours=None)
    assert r_upserted["id"] == r_perm["id"]
    assert r_upserted["is_active"] is True
    assert r_upserted["reason"] == "Re-banned"
    assert check_firewall_block(phone="0905111222")[0] is True

    # Expire the 24h rule in DB -> once loaded or expired, check_firewall_block skips it
    db = isolated_db()
    try:
        row_24h = db.query(models.FirewallRule).filter_by(id=r_24h["id"]).first()
        row_24h.expires_at = models.now_gmt7() - timedelta(minutes=5)
        db.commit()
    finally:
        db.close()
    invalidate_firewall_cache()
    assert check_firewall_block(ip="192.0.2.88")[0] is False

    # Toggle & Delete auto-invalidate cache
    toggled = toggle_firewall_rule(r_perm["id"])
    assert toggled is not None and toggled["is_active"] is False
    assert check_firewall_block(phone="0905111222")[0] is False

    toggled_back = toggle_firewall_rule(r_perm["id"])
    assert toggled_back is not None and toggled_back["is_active"] is True
    assert check_firewall_block(phone="0905111222")[0] is True

    assert delete_firewall_rule(r_perm["id"]) is True
    assert check_firewall_block(phone="0905111222")[0] is False

    listing = list_firewall_rules()
    assert listing["counts"]["total"] == 1
    assert listing["counts"]["expired"] == 1


def test_firewall_routes_auth_401_csrf_403_and_admin_crud(isolated_db, monkeypatch):
    client = app.test_client()

    # 1) Unauthenticated requests blocked with 401 (API) and 302 (HTML page)
    assert client.get("/admin/firewall").status_code == 302
    assert client.get("/api/admin/firewall").status_code == 401
    assert client.post("/api/admin/firewall", json={"rule_type": "ip", "value": "1.2.3.4"}).status_code == 401
    assert client.post("/api/admin/firewall/quick-block", json={"rule_type": "ip", "value": "1.2.3.4"}).status_code == 401
    assert client.post("/api/admin/firewall/1/toggle").status_code == 401
    assert client.delete("/api/admin/firewall/1").status_code == 401
    assert client.get("/api/admin/pricing-advisor").status_code == 401

    # 2) Login as admin
    _login_admin(client, monkeypatch)

    # 3) CSRF 403 enforcement for browser-like cookie requests missing X-Requested-With or foreign Origin
    r_csrf_missing = client.post(
        "/api/admin/firewall",
        json={"rule_type": "ip", "value": "10.0.0.5", "duration": "24h"},
        headers={"User-Agent": "Mozilla/5.0 Chrome/126.0", "X-Requested-With": "", "X-Admin-CSRF": ""},
    )
    assert r_csrf_missing.status_code == 403

    r_csrf_origin = client.post(
        "/api/admin/firewall/quick-block",
        json={"rule_type": "ip", "value": "10.0.0.5", "duration": "24h"},
        headers={
            "Origin": "https://evil-attacker.example",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    assert r_csrf_origin.status_code == 403

    r_csrf_sec_fetch = client.delete(
        "/api/admin/firewall/1",
        headers={
            "Sec-Fetch-Site": "cross-site",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    assert r_csrf_sec_fetch.status_code == 403

    # 4) GET /admin/firewall HTML renders cleanly with merged Blacklist, data-label, and zero raw Unicode emojis
    r_page = client.get("/admin/firewall")
    assert r_page.status_code == 200
    html = r_page.get_data(as_text=True)
    for marker in (
        "panel-firewall",
        "firewallCreateForm",
        "firewallRulesTable",
        "admin_firewall_advisor.js",
        'data-label="Giá trị chặn"',
    ):
        assert marker in html, f"Missing expected marker {marker} in /admin/firewall"
    assert "blacklistForm" not in html
    assert "firewallPricingAdvisorMount" not in html

    # Pricing Advisor lives exclusively on /admin (Tab 2: Phân tích & Tối ưu)
    r_dash = client.get("/admin")
    assert r_dash.status_code == 200
    assert "dashPricingAdvisorMount" in r_dash.get_data(as_text=True)

    tpl_src = (ROOT_DIR / "templates" / "admin" / "firewall.html").read_text(encoding="utf-8")
    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    assert not emoji_re.search(tpl_src), "Raw Unicode emoji found in templates/admin/firewall.html"

    # 5) Full CRUD API with X-Requested-With
    xhr = {"X-Requested-With": "XMLHttpRequest"}

    r_bad = client.post(
        "/api/admin/firewall",
        json={"rule_type": "invalid_type", "value": "abc"},
        headers=xhr,
    )
    assert r_bad.status_code == 400

    r_add = client.post(
        "/api/admin/firewall",
        json={"rule_type": "phone", "value": "+84 933 222 111", "duration": "24h", "reason": "Spam tạo đơn"},
        headers=xhr,
    )
    assert r_add.status_code == 200
    d_add = r_add.get_json()
    assert d_add["ok"] is True
    rule_id_1 = d_add["rule"]["id"]
    assert d_add["rule"]["value"] == "0933222111"
    assert d_add["rule"]["is_permanent"] is False

    r_qb = client.post(
        "/api/admin/firewall/quick-block",
        json={"rule_type": "target", "value": "https://www.tiktok.com/@BadActor/", "duration": "permanent", "reason": "Lạm dụng"},
        headers=xhr,
    )
    assert r_qb.status_code == 200
    d_qb = r_qb.get_json()
    assert d_qb["ok"] is True
    assert d_qb["rule"]["value"] == "tiktok.com/@badactor"
    assert d_qb["rule"]["is_permanent"] is True

    # List + counts + filters
    r_list = client.get("/api/admin/firewall?status=active")
    assert r_list.status_code == 200
    d_list = r_list.get_json()
    assert d_list["ok"] is True
    assert d_list["counts"]["total"] == 2
    assert d_list["counts"]["active"] == 2
    assert d_list["counts"]["permanent"] == 1
    assert d_list["counts"]["temp_24h"] == 1
    assert d_list["counts"]["by_type"] == {"ip": 0, "phone": 1, "target": 1}

    r_search = client.get("/api/admin/firewall?rule_type=phone&q=0933")
    assert r_search.status_code == 200
    assert len(r_search.get_json()["rules"]) == 1

    # Toggle off -> status=inactive matches
    r_tog = client.post(f"/api/admin/firewall/{rule_id_1}/toggle", headers=xhr)
    assert r_tog.status_code == 200
    assert r_tog.get_json()["rule"]["is_active"] is False
    assert check_firewall_block(phone="0933222111")[0] is False

    r_inact = client.get("/api/admin/firewall?status=inactive")
    assert len(r_inact.get_json()["rules"]) == 1

    # Delete rule + 404 on second delete
    r_del = client.delete(f"/api/admin/firewall/{rule_id_1}", headers=xhr)
    assert r_del.status_code == 200
    assert r_del.get_json()["deleted_id"] == rule_id_1
    assert client.delete(f"/api/admin/firewall/{rule_id_1}", headers=xhr).status_code == 404


def test_pricing_advisor_lower_hook_raise_margin_and_partner_sanitization(isolated_db, monkeypatch):
    # Empty DB graceful fallback
    empty_advice = generate_pricing_advice(days=7)
    assert empty_advice["window_days"] == 7
    assert empty_advice["analyzed_packages"] == 0
    assert empty_advice["recommendations"] == []
    assert empty_advice["generated_at"]

    now = models.now_gmt7()
    db = isolated_db()
    try:
        # Traffic stats with high views on hotlike & premium
        db.add(
            models.DailyTrafficStat(
                stat_date=now.strftime("%Y-%m-%d"),
                unique_visitors=180,
                total_pageviews=520,
                mobile_views=400,
                desktop_views=120,
                tabs_json=json.dumps({"hotlike": 240, "locket": 160, "mxh": 120}),
            )
        )

        # Package 1 (lower_hook): 8 initiated orders, only 1 paid (12.5% conversion)
        # Also include internal partner strings in package_name to verify strict sanitization!
        for idx in range(8):
            db.add(
                models.Order(
                    order_id=f"HLADV{idx:03d}",
                    service_type="hotlike",
                    package_id="hot_fire_vip",
                    package_name="AutoNhanh TangTim TikWM Hot Lửa 5000",
                    amount=60000,
                    cost_amount=25000,
                    status="COMPLETED" if idx == 0 else "EXPIRED",
                    token=f"tok_{secrets.token_hex(8)}",
                    created_at=now - timedelta(days=1, hours=idx),
                )
            )

        # Package 2 (raise_margin): 8 initiated orders, 7 paid (87.5% conversion, 44% margin)
        for idx in range(8):
            db.add(
                models.Order(
                    order_id=f"LKADV{idx:03d}",
                    service_type="locket",
                    package_id="with_dns",
                    package_name="Locket Gold Vĩnh Viễn",
                    amount=50000,
                    cost_amount=28000,
                    status="PAID" if idx < 7 else "PENDING",
                    token=f"tok_{secrets.token_hex(8)}",
                    created_at=now - timedelta(days=2, hours=idx),
                )
            )

        # Free 0đ GiftCode orders must NOT distort conversion/revenue
        for idx in range(5):
            db.add(
                models.Order(
                    order_id=f"GCADV{idx:03d}",
                    service_type="locket",
                    package_id="with_dns",
                    package_name="Locket Gold GiftCode",
                    amount=0,
                    cost_amount=0,
                    status="COMPLETED",
                    token=f"tok_{secrets.token_hex(8)}",
                    created_at=now - timedelta(hours=idx),
                )
            )

        db.commit()
    finally:
        db.close()

    advice = generate_pricing_advice(days=7)
    assert advice["window_days"] == 7
    assert advice["analyzed_packages"] == 2
    assert advice["summary_metrics"]["total_orders_initiated"] == 16
    assert advice["summary_metrics"]["total_orders_paid"] == 8
    assert advice["summary_metrics"]["lower_hook_count"] >= 1
    assert advice["summary_metrics"]["raise_margin_count"] >= 1

    lower_recs = [r for r in advice["recommendations"] if r["action_type"] == "lower_hook"]
    raise_recs = [r for r in advice["recommendations"] if r["action_type"] == "raise_margin"]
    assert len(lower_recs) == 2
    assert len(raise_recs) == 1

    lower_by_pkg = {r["package_id"]: r for r in lower_recs}
    assert "hot_fire_vip" in lower_by_pkg
    assert "mxh_starter" in lower_by_pkg

    lh = lower_by_pkg["hot_fire_vip"]
    assert lh["priority"] == "high"
    assert -10 <= lh["suggested_change_pct"] <= -5
    assert lh["suggested_price"] < lh["current_avg_price"]
    assert lh["tab_views"] == 240

    mxh_fb = lower_by_pkg["mxh_starter"]
    assert mxh_fb["tab_views"] == 120
    assert mxh_fb["paid_orders"] == 0

    rm = raise_recs[0]
    assert rm["package_id"] == "with_dns"
    assert 5 <= rm["suggested_change_pct"] <= 8
    assert rm["suggested_price"] > rm["current_avg_price"]
    assert rm["estimated_profit_delta"] > 0

    # Verify API endpoint + ZERO internal partner names anywhere in payload
    client = app.test_client()
    _login_admin(client, monkeypatch)
    r_api = client.get("/api/admin/pricing-advisor?days=7")
    assert r_api.status_code == 200
    body_text = r_api.get_data(as_text=True).lower()
    for forbidden in ("autonhanh", "tangtim", "tikwm"):
        assert forbidden not in body_text, f"Internal partner name '{forbidden}' leaked in pricing advisor API!"

    data = r_api.get_json()
    assert data["ok"] is True
    assert data["success"] is True
    assert data["analyzed_packages"] == 2
    assert len(data["recommendations"]) == 3
