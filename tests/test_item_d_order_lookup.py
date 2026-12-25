"""Comprehensive tests for Item D (Order Lookup: 2-mode auth, rate limit, lockout, SSR, whitelist)."""

from __future__ import annotations

import re
import secrets

import app as app_mod
import models
from services.auth_providers import AuthIdentity
from services.auth_session import issue_session, upsert_auth_user
from services.order_lookup_service import (
    UNIFIED_NOT_FOUND_MSG,
    WHITELIST_KEYS,
    reset_lookup_rate_limits,
)


def _seed_order(order_id: str, phone: str, status: str = "COMPLETED", user_id: str | None = None):
    db = models.SessionLocal()
    try:
        existing = db.get(models.Order, order_id)
        if existing:
            db.delete(existing)
            db.commit()
        order = models.Order(
            order_id=order_id,
            service_type="hotlike",
            package_name="Gói 2.000 Hot Liên Quân",
            amount=35000,
            status=status,
            zalo=phone,
            token=f"tok_{secrets.token_hex(12)}",
            ip_address="198.51.100.77",
            cancel_reason="INTERNAL_ADMIN_NOTE_SECRET",
            user_id=user_id,
        )
        db.add(order)
        db.commit()
    finally:
        db.close()


def test_item_d_all_5_branches_and_strict_whitelist():
    reset_lookup_rate_limits()
    oid = f"DTEST{secrets.token_hex(4).upper()}"
    _seed_order(oid, phone="0900112233", status="COMPLETED", user_id=None)

    try:
        client = app_mod.app.test_client()

        # Branch 1: Unauthenticated WITHOUT phone -> rejected (404 unified message)
        r_no_phone = client.post("/api/tra-cuu", json={"order_code": oid, "phone": ""})
        assert r_no_phone.status_code == 404
        assert r_no_phone.get_json()["error"] == UNIFIED_NOT_FOUND_MSG

        # Branch 2: Known order code with WRONG phone -> rejected (404 unified message, zero leakage)
        r_wrong_phone = client.post("/api/tra-cuu", json={"order_code": oid, "phone": "0999888777"})
        assert r_wrong_phone.status_code == 404
        assert r_wrong_phone.get_json()["error"] == UNIFIED_NOT_FOUND_MSG

        # Branch 3: Wrong order code -> rejected (404 unified message)
        r_wrong_code = client.post("/api/tra-cuu", json={"order_code": "NO_SUCH_ORDER_999", "phone": "0900112233"})
        assert r_wrong_code.status_code == 404
        assert r_wrong_code.get_json()["error"] == UNIFIED_NOT_FOUND_MSG

        # Branch 4: Valid match with +84 & spaces normalized -> 200 + strict whitelist ONLY
        r_ok = client.post("/api/tra-cuu", json={"order_code": oid, "phone": "+84 900 112 233"})
        assert r_ok.status_code == 200
        body = r_ok.get_json()
        assert body["ok"] is True
        order_payload = body["order"]
        assert set(order_payload.keys()) == set(WHITELIST_KEYS)
        assert order_payload["order_id"] == oid
        assert order_payload["can_review"] is True
        # Must NEVER leak internal/admin/sensitive fields
        raw_text = str(body)
        assert "user_id" not in order_payload
        assert "ip_address" not in order_payload
        assert "INTERNAL_ADMIN_NOTE_SECRET" not in raw_text
        assert "198.51.100.77" not in raw_text
        assert "dth_lookup_sess=" in r_ok.headers.get("Set-Cookie", "")

        # SSR deep-link ?order=XXXX renders order details using the 15-min verified lookup cookie
        ssr_ok = client.get(f"/tra-cuu?order={oid}")
        assert ssr_ok.status_code == 200
        html_ok = ssr_ok.get_data(as_text=True)
        assert f"#{oid}" in html_ok
        assert "dth-timeline" in html_ok
        assert 'name="robots" content="noindex, nofollow"' not in html_ok

        # SSR deep-link for non-existent order sets noindex
        ssr_404 = client.get("/tra-cuu?order=NONEXISTENT99999")
        assert ssr_404.status_code == 200
        assert 'name="robots" content="noindex, nofollow"' in ssr_404.get_data(as_text=True)

        # Branch 5: 5 consecutive failures trigger 15-minute IP lockout (HTTP 429)
        reset_lookup_rate_limits()
        for i in range(4):
            rf = client.post("/api/tra-cuu", json={"order_code": oid, "phone": "0900000000"})
            assert rf.status_code == 404
        r5 = client.post("/api/tra-cuu", json={"order_code": oid, "phone": "0900000000"})
        assert r5.status_code == 429
        # Even a valid request from the locked IP is now blocked with 429
        r_after_lock = client.post("/api/tra-cuu", json={"order_code": oid, "phone": "0900112233"})
        assert r_after_lock.status_code == 429
    finally:
        db_c = models.SessionLocal()
        try:
            db_c.query(models.Order).filter(models.Order.order_id == oid).delete(synchronize_session=False)
            db_c.commit()
        finally:
            db_c.close()


def test_logged_in_user_cannot_view_another_users_order():
    reset_lookup_rate_limits()
    db = models.SessionLocal()
    try:
        u1 = upsert_auth_user(db, AuthIdentity(provider="zalo", external_id=f"z1_{secrets.token_hex(4)}", display_name="User One"))
        u2 = upsert_auth_user(db, AuthIdentity(provider="zalo", external_id=f"z2_{secrets.token_hex(4)}", display_name="User Two"))
        u1_id, u2_id = u1.id, u2.id
        db.commit()
    finally:
        db.close()

    oid_u1 = f"DU1{secrets.token_hex(4).upper()}"
    oid_u2 = f"DU2{secrets.token_hex(4).upper()}"
    _seed_order(oid_u1, phone="0911111111", status="PROCESSING", user_id=u1_id)
    _seed_order(oid_u2, phone="0922222222", status="COMPLETED", user_id=u2_id)

    try:
        client = app_mod.app.test_client()
        # Issue real shared session cookie for u1
        with app_mod.app.test_request_context("/"):
            from flask import make_response, request as freq
            db2 = models.SessionLocal()
            try:
                u1_row = db2.get(models.AuthUser, u1_id)
                resp = make_response("ok")
                issue_session(db2, resp, u1_row, provider="zalo", req=freq)
                db2.commit()
                cookie_hdr = resp.headers["Set-Cookie"]
            finally:
                db2.close()

        cname, cval = cookie_hdr.split(";", 1)[0].split("=", 1)
        client.set_cookie(cname, cval)

        # u1 can lookup own order without phone -> 200, can_review=False (status=PROCESSING)
        r_own = client.post("/api/tra-cuu", json={"order_code": oid_u1})
        assert r_own.status_code == 200
        assert r_own.get_json()["order"]["order_id"] == oid_u1
        assert r_own.get_json()["order"]["can_review"] is False

        # u1 CANNOT lookup u2's order even if knowing both order_code AND phone!
        r_other = client.post("/api/tra-cuu", json={"order_code": oid_u2, "phone": "0922222222"})
        assert r_other.status_code == 404
        assert r_other.get_json()["error"] == UNIFIED_NOT_FOUND_MSG
    finally:
        db_c = models.SessionLocal()
        try:
            db_c.query(models.Order).filter(models.Order.order_id.in_([oid_u1, oid_u2])).delete(synchronize_session=False)
            db_c.query(models.AuthSession).filter(models.AuthSession.user_id.in_([u1_id, u2_id])).delete(synchronize_session=False)
            db_c.query(models.AuthUser).filter(models.AuthUser.id.in_([u1_id, u2_id])).delete(synchronize_session=False)
            db_c.commit()
        finally:
            db_c.close()


def test_ssr_order_lookup_has_no_existence_oracle():
    oid_real = f"DNOORCL{secrets.token_hex(3).upper()}"
    oid_fake = f"DNOORCL{secrets.token_hex(3).upper()}"
    _seed_order(oid_real, phone="0900112233", status="COMPLETED", user_id=None)

    try:
        client = app_mod.app.test_client()
        r_real = client.get(f"/tra-cuu?order={oid_real}")
        r_fake = client.get(f"/tra-cuu?order={oid_fake}")
        assert r_real.status_code == 200
        assert r_fake.status_code == 200
        # The CSP nonce is random in every response, whether the order exists or not.
        html_real, html_fake = (
            re.sub(r'nonce="[\w-]{22}"', 'nonce=""', r.get_data(as_text=True)).replace(oid, "ORDER_PLACEHOLDER")
            for r, oid in ((r_real, oid_real), (r_fake, oid_fake))
        )
        assert html_real == html_fake
        assert 'name="robots" content="noindex, nofollow"' in html_real
    finally:
        db = models.SessionLocal()
        try:
            db.query(models.Order).filter(models.Order.order_id == oid_real).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()


def test_order_lookup_wires_real_support_url_from_trust_stats(monkeypatch):
    from services.trust_stats import clear_trust_stats_cache

    clear_trust_stats_cache()
    monkeypatch.setenv("TRUST_SUPPORT_CHANNEL", "Zalo Hỗ Trợ")
    monkeypatch.setenv("TRUST_SUPPORT_URL", "https://zalo.me/0999111222")
    try:
        client = app_mod.app.test_client()
        resp = client.get("/tra-cuu")
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert "https://zalo.me/0999111222" in html
        assert "data-zalo-only" in html
        # Heading order on /tra-cuu must be h1 -> h2 (no skipped h2 -> h3 jump)
        assert '<h2 class="dth-state-title">' in html
    finally:
        clear_trust_stats_cache()


def test_trust_stats_sanitizes_unsafe_support_url_and_deep_link_tags_zalo_cta(monkeypatch):
    from services.trust_stats import clear_trust_stats_cache, get_trust_stats

    clear_trust_stats_cache()
    monkeypatch.setenv("TRUST_SUPPORT_CHANNEL", "Support")
    monkeypatch.setenv("TRUST_SUPPORT_URL", "javascript:alert(1)")
    try:
        stats = get_trust_stats({}, bypass_cache=True)
        assert stats["support_url"] == "/tra-cuu"

        client = app_mod.app.test_client()
        r_deep = client.get("/tra-cuu?order=ORD999")
        assert r_deep.status_code == 200
        deep_html = r_deep.get_data(as_text=True)
        assert 'href="/dang-nhap?next=/tra-cuu%3Forder%3DORD999" data-zalo-only' in deep_html
        assert '<h2 class="dth-state-title">' in deep_html
    finally:
        clear_trust_stats_cache()
