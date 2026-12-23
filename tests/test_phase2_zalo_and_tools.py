import json
import secrets
import socket
import time
from copy import deepcopy
from unittest.mock import patch

import pytest

import app as app_mod
from app import app
import models
import utils
import validation
import routes.orders as orders_routes
import services.telegram_bot as tg_bot


def _admin_client():
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600
    return client


def _base_cfg():
    return {
        "payment": {
            "bank_id": "970454",
            "bank_name": "BVBank",
            "account_number": "99998888",
            "account_name": "DTH SHOP",
        },
        "services_enabled": {
            "hotlike": True,
            "chungsuc": True,
            "locket": True,
            "mxh": True,
            "premium": True,
        },
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "mother_price_per_thousand": 1000,
                "markup_percent": 100,
            }
        },
        "packages": {
            "full_3_ruong": {"name": "Full 3 Rương", "price": 15000, "turns": 342},
        },
        "locket_packages": {
            "no_dns": {"name": "Không Giữ Gold", "price": 10000},
            "with_dns": {"name": "Giữ Gold Vĩnh Viễn", "price": 30000},
        },
        "locket_price": 30000,
        "services": [
            {"service_id": "mxh_test_1", "name": "Like TikTok", "min": 10, "max": 5000, "price_per_unit": 100}
        ],
        "premium_services": [
            {
                "id": "chatgpt",
                "name": "ChatGPT Plus",
                "enabled": True,
                "packages": [{"id": "1m", "name": "1 Tháng", "price": 50000}],
            }
        ],
    }


# ==============================================================================
# 1. STRICT VN ZALO VALIDATOR UNIT CASES
# ==============================================================================
def test_validate_required_vn_zalo_unit_cases():
    valid_cases = [
        ("0899.195.660", "0899195660"),
        ("+84 912-345-678", "0912345678"),
        ("84912345678", "0912345678"),
        ("(038) 123-4567", "0381234567"),
        ("0901234567", "0901234567"),
        ("0561234567", "0561234567"),
        ("0701234567", "0701234567"),
    ]
    for raw, expected in valid_cases:
        norm, err = validation.validate_required_vn_zalo(raw)
        assert norm == expected, (raw, norm, err)
        assert err is None
        # Re-exported in utils.py
        norm2, err2 = utils.validate_required_vn_zalo(raw)
        assert norm2 == expected and err2 is None

    invalid_cases = [
        None,
        "",
        "   ",
        1234567890,
        ["0912345678"],
        {"zalo": "0912345678"},
        "0112345678",
        "0212345678",
        "09123",
        "091234567899",
        "0000000000",
        "0123456789",
        "0987654321",
        "0333333333",
        "0999999999",
        "0888888888",
    ]
    for bad in invalid_cases:
        norm, err = validation.validate_required_vn_zalo(bad)
        assert norm is None, f"Should reject invalid Zalo: {bad!r} -> {norm}"
        assert err and "Zalo" in err


# ==============================================================================
# 2. ALL 8 ORDERING/REDEMPTION ENDPOINTS REJECT MISSING/INVALID/JUNK ZALO -> 400
# ==============================================================================
def test_all_8_endpoints_reject_missing_invalid_and_junk_zalo_with_400(monkeypatch):
    cfg = _base_cfg()
    monkeypatch.setattr(app_mod, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(orders_routes, "verify_turnstile", lambda token, ip: True)
    monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)
    monkeypatch.setattr(app_mod, "get_autonanh_service_status", lambda sc, force_refresh=False: {"service_code": sc, "is_maintenance": False, "reason": ""})
    monkeypatch.setattr(orders_routes, "get_autonanh_service_status", lambda sc, force_refresh=False: {"service_code": sc, "is_maintenance": False, "reason": ""})
    monkeypatch.setattr(models, "get_hotlike_maintenance_state", lambda conn=None: {"fire_maintenance": False, "moment_maintenance": False, "chung_suc_maintenance": False})
    monkeypatch.setattr(orders_routes, "check_service_active", lambda svc, cfg_data=None: (True, None))
    monkeypatch.setattr(app_mod, "get_services_enabled", lambda *a, **kw: {"hotlike": True, "chungsuc": True, "locket": True, "mxh": True, "premium": True})
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    # Create a real active GiftCode for /api/giftcode/redeem testing
    adm = _admin_client()
    gc_code = f"GCZAL{secrets.token_hex(3).upper()}"
    r_mk = adm.post(
        "/api/admin/giftcodes",
        json={
            "mode": "single",
            "code": gc_code,
            "reward_mode": "CHOOSE_ONE",
            "max_uses": 5,
            "rewards": [{"item_id": "rw_hl", "service_type": "hotlike", "package_id": "fire", "quantity": 2000}],
        },
    )
    assert r_mk.status_code == 201

    bad_zalo_values = [
        "__OMIT__",
        "",
        None,
        "0112345678",
        "09123",
        "0000000000",
        "0123456789",
        "0987654321",
        "0999999999",
    ]

    endpoints = [
        ("/api/hotlike/create-order", {"uid": "1234567890", "service_key": "fire", "quantity": 2000}),
        ("/api/chungsuc/order", {"code": "ABCD1234", "package_id": "full_3_ruong"}),
        ("/api/locket/order", {"username": "locket_demo_user", "package_type": "no_dns"}),
        ("/api/mxh/order", {"service_id": "mxh_test_1", "link": "https://tiktok.com/@demo", "quantity": 100}),
        ("/api/premium/order", {"platform": "chatgpt", "package_id": "1m", "target": "user@example.com"}),
        ("/api/order/create", {"service_type": "hotlike", "service_key": "fire", "uid": "1234567890", "quantity": 2000}),
        ("/api/cart/checkout", {"items": [{"service_type": "hotlike", "service_key": "fire", "uid": "1234567890", "quantity": 2000}]}),
        ("/api/giftcode/redeem", {"code": gc_code, "selected_item_ids": ["rw_hl"], "targets": {"rw_hl": "1234567890"}}),
    ]

    client = app.test_client()
    try:
        for ep, base_payload in endpoints:
            for bad_val in bad_zalo_values:
                orders_routes._order_ip_tracker.clear()
                payload = {"privacy_consent": True, **deepcopy(base_payload)}
                if bad_val != "__OMIT__":
                    payload["zalo"] = bad_val
                r = client.post(ep, json=payload)
                assert r.status_code == 400, f"{ep} with zalo={bad_val!r} expected 400, got {r.status_code}: {r.get_data(as_text=True)}"
                body = r.get_json() or {}
                assert body.get("field") == "zalo", f"{ep} with zalo={bad_val!r} missing field=zalo: {body}"
                assert body.get("ok") is False, f"{ep} with zalo={bad_val!r} expected ok=False: {body}"
    finally:
        db = models.SessionLocal()
        try:
            gc = db.query(models.GiftCodeCampaign).filter_by(code=gc_code).first()
            if gc:
                db.delete(gc)
                db.commit()
        finally:
            db.close()


# ==============================================================================
# 3. FORMATTED ZALO NORMALIZATION, CART PROPAGATION & GIFTCODE CRM PERSISTENCE
# ==============================================================================
def test_zalo_normalization_cart_propagation_and_giftcode_crm_persistence(monkeypatch, mock_verified_locket_profiles):
    cfg = _base_cfg()
    monkeypatch.setattr(app_mod, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(orders_routes, "verify_turnstile", lambda token, ip: True)
    monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)
    monkeypatch.setattr(orders_routes, "get_autonanh_service_status", lambda sc, force_refresh=False: {"service_code": sc, "is_maintenance": False, "reason": ""})
    monkeypatch.setattr(models, "get_hotlike_maintenance_state", lambda conn=None: {"fire_maintenance": False, "moment_maintenance": False, "chung_suc_maintenance": False})
    monkeypatch.setattr(orders_routes, "check_service_active", lambda svc, cfg_data=None: (True, None))
    monkeypatch.setattr(app_mod, "get_services_enabled", lambda *a, **kw: {"hotlike": True, "chungsuc": True, "locket": True, "mxh": True, "premium": True})
    monkeypatch.setattr(
        orders_routes,
        "_create_payment_qr_details",
        lambda amount, oid, *a: {"qr_url": f"https://example.test/qr/{oid}", "bank_name": "BVBank", "bank_number": "9999", "bank_holder_name": "DTH"},
    )
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    tag = secrets.token_hex(3).upper()
    gc_code = f"GCNRM{tag}"
    zalo_cart_raw = "0899.195.660"
    zalo_cart_norm = "0899195660"
    # Unique valid VN Zalo for CRM persistence check
    zalo_gc_suffix = str(1000000 + (secrets.randbelow(8000000)))
    zalo_gc_raw = f"+84 91{zalo_gc_suffix[0]}-{zalo_gc_suffix[1:4]}-{zalo_gc_suffix[4:7]}"
    zalo_gc_norm = f"091{zalo_gc_suffix}"

    created_oids = []
    batch_code = None
    client = app.test_client()
    adm = _admin_client()

    try:
        # A. Cart Checkout with formatted Zalo "0899.195.660" propagates "0899195660" to CartBatch & ALL children
        r_cart = client.post(
            "/api/cart/checkout",
            json={
                "privacy_consent": True,
                "zalo": zalo_cart_raw,
                "items": [
                    {"service_type": "locket", "username": f"lk_norm_{tag}", "package_type": "no_dns"},
                    {"service_type": "hotlike", "service_key": "fire", "uid": "4455667788", "quantity": 2000},
                ],
            },
        )
        assert r_cart.status_code == 200, r_cart.get_data(as_text=True)
        d_cart = r_cart.get_json()
        batch_code = d_cart["batch_code"]
        child_ids = [o["order_code"] for o in d_cart["orders"]]
        created_oids.extend(child_ids)

        db = models.SessionLocal()
        try:
            cb = db.get(models.CartBatch, batch_code)
            assert cb is not None and cb.zalo == zalo_cart_norm
            for cid in child_ids:
                row = db.get(models.Order, cid)
                assert row is not None and row.zalo == zalo_cart_norm
        finally:
            db.close()

        # B. GiftCode redeem with formatted "+84 91x-xxx-xxx" persists normalized Zalo to Order, Redemption & CRM
        r_mk = adm.post(
            "/api/admin/giftcodes",
            json={
                "mode": "single",
                "code": gc_code,
                "reward_mode": "CHOOSE_ONE",
                "max_uses": 3,
                "auto_fulfill": False,
                "rewards": [{"item_id": "rw_pr", "service_type": "premium", "package_id": "canva", "package_name": "Canva Pro"}],
            },
        )
        assert r_mk.status_code == 201

        with patch("services.telegram_bot.send_telegram_msg", return_value=True):
            r_red = client.post(
                "/api/giftcode/redeem",
                json={
                    "code": gc_code,
                    "selected_item_ids": ["rw_pr"],
                    "targets": {"rw_pr": f"gc_{tag}@example.com"},
                    "zalo": zalo_gc_raw,
                },
                environ_base={"REMOTE_ADDR": "203.0.113.199"},
            )
        assert r_red.status_code == 200, r_red.get_data(as_text=True)
        d_red = r_red.get_json()
        gc_oids = d_red["order_ids"]
        created_oids.extend(gc_oids)

        db = models.SessionLocal()
        try:
            gc_order = db.get(models.Order, gc_oids[0])
            assert gc_order is not None and gc_order.zalo == zalo_gc_norm
            gc_camp = db.query(models.GiftCodeCampaign).filter_by(code=gc_code).first()
            red_row = db.query(models.GiftCodeRedemption).filter_by(gift_code_id=gc_camp.id).first()
            assert red_row is not None and red_row.zalo_phone == zalo_gc_norm
            crm_row = db.query(models.CustomerNoteVip).filter_by(zalo_phone=zalo_gc_norm).first()
            assert crm_row is not None
        finally:
            db.close()
    finally:
        db = models.SessionLocal()
        try:
            for oid in created_oids:
                o = db.get(models.Order, oid)
                if o:
                    db.delete(o)
            if batch_code:
                cb = db.get(models.CartBatch, batch_code)
                if cb:
                    db.delete(cb)
            gc = db.query(models.GiftCodeCampaign).filter_by(code=gc_code).first()
            if gc:
                db.query(models.GiftCodeRedemption).filter_by(gift_code_id=gc.id).delete(synchronize_session=False)
                db.delete(gc)
            crm = db.query(models.CustomerNoteVip).filter_by(zalo_phone=zalo_gc_norm).first()
            if crm:
                db.delete(crm)
            db.commit()
        finally:
            db.close()


# ==============================================================================
# 4. ANONYMOUS GIFT PRIVACY: BUYER ZALO REQUIRED IN DB, ZERO LEAK TO RECIPIENTS
# ==============================================================================
def test_anonymous_gift_requires_buyer_zalo_and_never_leaks_to_recipients(monkeypatch):
    cfg = _base_cfg()
    monkeypatch.setattr(app_mod, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(orders_routes, "verify_turnstile", lambda token, ip: True)
    monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)
    monkeypatch.setattr(orders_routes, "get_autonanh_service_status", lambda sc, force_refresh=False: {"service_code": sc, "is_maintenance": False, "reason": ""})
    monkeypatch.setattr(models, "get_hotlike_maintenance_state", lambda conn=None: {"fire_maintenance": False, "moment_maintenance": False, "chung_suc_maintenance": False})
    monkeypatch.setattr(orders_routes, "check_service_active", lambda svc, cfg_data=None: (True, None))
    monkeypatch.setattr(app_mod, "get_services_enabled", lambda *a, **kw: {"hotlike": True, "chungsuc": True, "locket": True, "mxh": True, "premium": True})
    monkeypatch.setattr(
        orders_routes,
        "_create_payment_qr_details",
        lambda amount, oid, *a: {"qr_url": f"https://example.test/qr/{oid}", "bank_name": "BVBank", "bank_number": "9999", "bank_holder_name": "DTH"},
    )
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    buyer_zalo = "0937654812"
    client = app.test_client()
    oid = None
    gift_token = None
    batch_code = None

    try:
        # Missing Zalo on anonymous gift MUST fail with 400 field=zalo
        r_no_zalo = client.post(
            "/api/cart/checkout",
            json={"privacy_consent": True, "items": [{"service_type": "locket", "package_type": "no_dns", "is_gift": True}]},
        )
        assert r_no_zalo.status_code == 400
        assert r_no_zalo.get_json().get("field") == "zalo"

        # Valid buyer Zalo succeeds and persists in DB
        r_ok = client.post(
            "/api/cart/checkout",
            json={
                "privacy_consent": True,
                "zalo": "0937.654.812",
                "items": [{"service_type": "locket", "package_type": "no_dns", "is_gift": True, "sender_name": "Secret Friend"}],
            },
        )
        assert r_ok.status_code == 200, r_ok.get_data(as_text=True)
        d_ok = r_ok.get_json()
        batch_code = d_ok["batch_code"]
        order_info = d_ok["orders"][0]
        oid = order_info["order_id"]
        gift_token = order_info["gift_token"]

        db = models.SessionLocal()
        try:
            row = db.get(models.Order, oid)
            assert row is not None and row.zalo == buyer_zalo
        finally:
            db.close()

        # Public gift page, gift JSON API, and order lookup MUST NEVER expose buyer's zalo or masked digits!
        for path in (f"/gift/{gift_token}", f"/api/gift/{gift_token}", f"/api/orders/lookup?q={oid}"):
            resp = client.get(path)
            assert resp.status_code == 200, path
            raw_body = resp.get_data(as_text=True)
            assert buyer_zalo not in raw_body, f"Raw buyer Zalo leaked on {path}"
            assert "0937" not in raw_body, f"Zalo prefix leaked on {path}"
            assert "4812" not in raw_body, f"Zalo suffix leaked on {path}"
            if path.startswith("/api/"):
                js = resp.get_json()
                if "orders" in js and js["orders"]:
                    o_pub = js["orders"][0]
                    assert not o_pub.get("zalo")
                    assert not o_pub.get("zalo_masked")
                else:
                    assert not js.get("zalo")
                    assert not js.get("zalo_masked")
    finally:
        db = models.SessionLocal()
        try:
            if gift_token:
                g = db.query(models.GiftLink).filter_by(gift_token=gift_token).first()
                if g:
                    db.delete(g)
            if oid:
                o = db.get(models.Order, oid)
                if o:
                    db.delete(o)
            if batch_code:
                cb = db.get(models.CartBatch, batch_code)
                if cb:
                    db.delete(cb)
            db.commit()
        finally:
            db.close()


# ==============================================================================
# 5. SAFE AVATAR PROXY: ALLOWLIST, SSRF DNS/IP, MIME/SVG SPOOF, 3MB CAP, HEADERS
# ==============================================================================
def test_avatar_proxy_security_ssrf_mime_size_and_valid_raster_headers(monkeypatch):
    client = app.test_client()

    # A. Direct URL validation blocks http://, unknown domains, suffix tricks, '@' userinfo, IP literals
    blocked_urls = [
        "http://firebasestorage.googleapis.com/a.png",
        "https://evil.com/a.png",
        "https://evil-locketcamera.com/a.png",
        "https://locketcamera.com.evil.com/a.png",
        "https://firebasestorage.googleapis.com@evil.com/a.png",
        "https://127.0.0.1/a.png",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/a.png",
        "https://firebasestorage.googleapis.com:8443/a.png",
    ]
    def _forbid_http(*a, **kw):
        pytest.fail(f"Unsafe URL must be blocked BEFORE outbound HTTP: {a}")

    monkeypatch.setattr(orders_routes.requests, "get", _forbid_http)
    for bad_u in blocked_urls:
        r = client.get("/api/tools/avatar-proxy", query_string={"url": bad_u})
        assert r.status_code == 400, f"Expected 400 for {bad_u}, got {r.status_code}"

    # B. Mocked private-IP DNS resolution for an allowlisted host -> blocked 400 before HTTP
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443))],
    )
    r_priv_dns = client.get(
        "/api/tools/avatar-proxy",
        query_string={"url": "https://firebasestorage.googleapis.com/v0/b/locket/o/avatar.png"},
    )
    assert r_priv_dns.status_code == 400

    # C. Public DNS resolution for allowlisted host
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("142.250.190.46", 443))],
    )

    class _FakeUpstream:
        def __init__(self, status_code=200, headers=None, chunks=None):
            self.status_code = status_code
            self.headers = headers or {}
            self._chunks = chunks if chunks is not None else []
            self.closed = False

        def iter_content(self, chunk_size=65536):
            for c in self._chunks:
                yield c

        def close(self):
            self.closed = True

    # C1. SVG & HTML MIME blocked (400)
    for bad_ct, body in (
        ("image/svg+xml", b"<svg onload=alert(1)></svg>"),
        ("text/html; charset=utf-8", b"<html><body>xss</body></html>"),
        ("image/png", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"),
    ):
        monkeypatch.setattr(
            orders_routes.requests,
            "get",
            lambda url, **kw: _FakeUpstream(200, {"Content-Type": bad_ct}, [body]),
        )
        r_mime = client.get(
            "/api/tools/avatar-proxy",
            query_string={"url": "https://firebasestorage.googleapis.com/v0/b/locket/o/spoof.png"},
        )
        assert r_mime.status_code == 400, f"Expected 400 for MIME={bad_ct}, got {r_mime.status_code}"

    # C2. Oversized > 3MB stream aborted with 413
    big_chunk = b"\x89PNG\r\n\x1a\n" + (b"A" * (1024 * 1024))
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeUpstream(200, {"Content-Type": "image/png"}, [big_chunk, big_chunk, big_chunk, big_chunk]),
    )
    r_big = client.get(
        "/api/tools/avatar-proxy",
        query_string={"url": "https://firebasestorage.googleapis.com/v0/b/locket/o/huge.png"},
    )
    assert r_big.status_code in (400, 413)

    # C3. Valid raster PNG from firebasestorage.googleapis.com -> 200 with CORS, Cache-Control & nosniff
    valid_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeUpstream(200, {"Content-Type": "image/png", "Content-Length": str(len(valid_png))}, [valid_png]),
    )
    r_good = client.get(
        "/api/tools/avatar-proxy",
        query_string={"url": "https://firebasestorage.googleapis.com/v0/b/locket/o/valid.png?alt=media"},
    )
    assert r_good.status_code == 200
    assert r_good.data == valid_png
    assert r_good.headers.get("Access-Control-Allow-Origin") == "*"
    cc = r_good.headers.get("Cache-Control", "")
    assert "public" in cc and "max-age=86400" in cc and "s-maxage=86400" in cc
    assert r_good.headers.get("X-Content-Type-Options") == "nosniff"


# ==============================================================================
# 6. PWA MANIFEST & PUBLIC TEMPLATE METADATA
# ==============================================================================
def test_pwa_manifest_json_valid_and_public_templates_link_it():
    client = app.test_client()
    with client.get("/static/manifest.json") as r_man:
        assert r_man.status_code == 200
        manifest = json.loads(r_man.get_data(as_text=True))
    assert manifest["display"] == "standalone"
    assert manifest["name"] == "DTHub — Dịch Vụ Số Tự Động 24/7"
    assert manifest["short_name"] == "DTHub"
    assert manifest.get("icons") and len(manifest["icons"]) >= 1
    assert any(
        ic.get("src") == "/static/favicon.svg" and ic.get("type") == "image/svg+xml"
        for ic in manifest["icons"]
    )

    for page_path in ("/", "/status"):
        with client.get(page_path) as r_pg:
            assert r_pg.status_code == 200
            html = r_pg.get_data(as_text=True)
            assert 'rel="manifest"' in html
            assert 'apple-mobile-web-app-capable' in html
