import json
import secrets
import socket
import time
from copy import deepcopy
from datetime import timedelta

import pytest
import requests

import app as app_mod
from app import app
import models
import routes.orders as orders_routes
import routes.admin as admin_routes
import services.bank as bank_svc
import services.fulfillment as fulfillment_svc
import services.partners as partners_svc
import services.telegram_bot as tg_bot


def _admin_client():
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600
    return client


def _unique_zalo(prefix="091"):
    return f"{prefix}{1000000 + secrets.randbelow(8000000)}"


# ==============================================================================
# 1. MXH CLEAN PRICING: ROUNDED DECIMALS, PRICE_PER_1K & CLEAN NAMES
# ==============================================================================
def test_mxh_clean_pricing_no_float_tails_and_clean_names(monkeypatch):
    dirty_cfg = {
        "services": [
            {
                "service_id": "sv_dirty_1",
                "name": "[19.403999999999996đ/lượt] Tăng Tim TikTok VIP ~ Lên Nhanh | Bảo Hành 30 ngày",
                "platform": "tiktok",
                "category": "TikTok Like",
                "min": 100,
                "max": 50000,
                "price_per_unit": 19.403999999999996,
                "rate": 19403.999999999996,
                "enabled": True,
                "is_active": True,
            },
            {
                "service_id": "sv_clean_2",
                "name": "[20.000000000000004đ/lượt] Tăng Follow TikTok Bền",
                "platform": "tiktok",
                "category": "TikTok Follow",
                "min": 100,
                "max": 100000,
                "price_per_unit": 20.000000000000004,
                "enabled": True,
                "is_active": True,
            },
        ],
        "services_enabled": {"mxh": True},
        "mxh_markup_percent": 0,
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: deepcopy(dirty_cfg))
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: deepcopy(dirty_cfg))
    monkeypatch.setattr(admin_routes, "_load_admin_cfg", lambda: deepcopy(dirty_cfg))
    monkeypatch.setattr(app_mod, "is_sale_active", lambda: (False, 0))

    pub = app.test_client()
    adm = _admin_client()

    for cl, ep in (
        (pub, "/api/mxh/services?fresh=1"),
        (pub, "/api/services?fresh=1"),
        (adm, "/api/admin/mxh/services"),
    ):
        r = cl.get(ep)
        assert r.status_code == 200, (ep, r.get_data(as_text=True))
        raw_txt = r.get_data(as_text=True)
        assert "19.403999999999996" not in raw_txt, f"Float tail leaked on {ep}"
        assert "20.000000000000004" not in raw_txt, f"Float tail leaked on {ep}"
        data = r.get_json()
        services = data.get("services") if isinstance(data, dict) else data
        assert services and len(services) >= 2

        sv1 = next(s for s in services if str(s.get("service_id")) == "sv_dirty_1")
        assert sv1["price_per_unit"] == 19.4
        assert sv1["price_per_1k"] == 19400
        assert "19.4" in str(sv1.get("price_label") or "")
        assert "19.400" in str(sv1.get("price_1k_label") or "")
        assert "[19.403999999999996" not in sv1["name"]
        assert "Tăng Tim TikTok VIP" in sv1["name"]


# ==============================================================================
# 2. PRE-FLIGHT LINK DOCTOR: MISMATCH, SSRF, OEMBED, CACHE, PRIVATE & TIMEOUT
# ==============================================================================
def test_link_doctor_mismatch_ssrf_oembed_cache_private_and_timeout(monkeypatch):
    orders_routes._LINK_DOCTOR_CACHE.clear()
    client = app.test_client()

    # A. Strict SSRF blocking (protocol, IP literal, metadata, suffix trick, non-social) — zero outbound HTTP!
    def _forbid_net(*a, **kw):
        pytest.fail(f"SSRF guard failed — outbound HTTP attempted: {a}")

    monkeypatch.setattr(orders_routes.requests, "get", _forbid_net)
    for bad_url in (
        "http://127.0.0.1/test",
        "https://169.254.169.254/latest/meta-data/",
        "https://evil-tiktok.com/@user",
        "https://tiktok.com.attacker.com/video/1",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://tiktok.com@evil.com/video/1",
    ):
        r = client.post("/api/smm/link-doctor", json={"url": bad_url, "selected_platform": "tiktok"})
        assert r.status_code != 500
        assert r.status_code == 400, (bad_url, r.status_code, r.get_data(as_text=True))
        assert r.get_json()["status"] == "INVALID"

    # B. Mocked DNS resolving allowlisted host to private/loopback IP -> blocked 400 before HTTP
    for priv_ip in ("10.0.0.1", "127.0.0.1"):
        monkeypatch.setattr(
            socket,
            "getaddrinfo",
            lambda host, port, *a, _ip=priv_ip, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (_ip, 443))],
        )
        r_dns = client.post(
            "/api/smm/link-doctor",
            json={"url": "https://www.tiktok.com/@creator/video/7123456789", "selected_platform": "tiktok"},
        )
        assert r_dns.status_code == 400
        assert r_dns.get_json()["status"] == "INVALID"

    # C. Public DNS mock for safe live probes
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("142.250.190.46", 443))],
    )

    class _FakeResp:
        def __init__(self, status_code=200, body="", ct="application/json", headers=None):
            self.status_code = status_code
            self._body = body.encode("utf-8") if isinstance(body, str) else body
            self.headers = {"Content-Type": ct}
            if headers:
                self.headers.update(headers)

        def iter_content(self, chunk_size=16384):
            yield self._body

        def close(self):
            pass

    # C1. Platform mismatch: Facebook URL while selected_platform="tiktok" -> MISMATCH + suggested_platform="facebook"
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(200, "<html><head><title>FB Watch</title></head></html>", ct="text/html"),
    )
    r_plat = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.facebook.com/watch/?v=123456789", "selected_platform": "tiktok"},
    )
    assert r_plat.status_code == 200
    d_plat = r_plat.get_json()
    assert d_plat["status"] == "MISMATCH"
    assert d_plat["detected_platform"] == "facebook"
    assert d_plat["suggested_platform"] == "facebook"

    # C2. Kind mismatch: post/like package + TikTok profile URL -> MISMATCH; follow package + video URL -> MISMATCH
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(
            200,
            json.dumps({"title": "DTH Creator", "author_name": "dthcreator", "thumbnail_url": "https://p16.tiktokcdn.com/thumb.jpg"}),
        ),
    )
    r_kind1 = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.tiktok.com/@dthcreator",
            "selected_platform": "tiktok",
            "service_name": "Tăng Like / Tim Video TikTok",
        },
    )
    assert r_kind1.status_code == 200
    assert r_kind1.get_json()["status"] == "MISMATCH"

    r_kind2 = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.tiktok.com/@dthcreator/video/7123456789012345678",
            "selected_platform": "tiktok",
            "service_name": "Tăng Follow Tài Khoản TikTok",
        },
    )
    assert r_kind2.status_code == 200
    assert r_kind2.get_json()["status"] == "MISMATCH"

    # C3. Mocked TikTok oEmbed 200 -> PUBLIC + preview fields + 120s cache hit on 2nd request
    orders_routes._LINK_DOCTOR_CACHE.clear()
    fetch_calls = []

    def _mock_oembed_ok(url, **kw):
        fetch_calls.append(url)
        return _FakeResp(
            200,
            json.dumps({
                "type": "video",
                "title": "Highlight Triệu Tim Liên Quân",
                "author_name": "DTH Official",
                "thumbnail_url": "https://p16-sign.tiktokcdn-us.com/video_thumb.jpg",
            }),
        )

    monkeypatch.setattr(orders_routes.requests, "get", _mock_oembed_ok)
    vid_url = "https://www.tiktok.com/@dthofficial/video/7999888777666555444"
    r_ok1 = client.post(
        "/api/smm/link-doctor",
        json={"url": vid_url, "selected_platform": "tiktok", "service_name": "Tăng Like Video TikTok"},
    )
    assert r_ok1.status_code == 200
    d_ok1 = r_ok1.get_json()
    assert d_ok1["status"] == "PUBLIC"
    assert d_ok1["preview"]["title"] == "Highlight Triệu Tim Liên Quân"
    assert d_ok1["preview"]["author"] == "DTH Official"
    assert d_ok1["preview"]["thumbnail"].startswith("https://")
    assert len(fetch_calls) == 1

    # Second call within 120s MUST hit cache (still 1 outbound call)
    r_ok2 = client.post(
        "/api/smm/link-doctor",
        json={"url": vid_url, "selected_platform": "tiktok", "service_name": "Tăng Like Video TikTok"},
    )
    assert r_ok2.status_code == 200
    assert r_ok2.get_json()["status"] == "PUBLIC"
    assert len(fetch_calls) == 1

    # C4. Mocked TikTok oEmbed 404 -> PRIVATE_OR_LOCKED
    orders_routes._LINK_DOCTOR_CACHE.clear()
    monkeypatch.setattr(orders_routes.requests, "get", lambda url, **kw: _FakeResp(404, '{"message":"Not Found"}'))
    r_priv = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.tiktok.com/@privateuser/video/7000000000000000001", "selected_platform": "tiktok", "service_name": "Tăng Tim Video"},
    )
    assert r_priv.status_code == 200
    assert r_priv.get_json()["status"] == "PRIVATE_OR_LOCKED"

    # C5. Mocked timeout degrades gracefully (200 degraded=True, NEVER 500)
    orders_routes._LINK_DOCTOR_CACHE.clear()

    def _raise_timeout(*a, **kw):
        raise requests.exceptions.Timeout("Upstream timed out")

    monkeypatch.setattr(orders_routes.requests, "get", _raise_timeout)
    r_to = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.tiktok.com/@slowuser/video/7000000000000000002", "selected_platform": "tiktok", "service_name": "Tăng Tim Video"},
    )
    assert r_to.status_code == 200
    d_to = r_to.get_json()
    assert d_to["degraded"] is True
    assert d_to["status"] == "UNVERIFIED"


# ==============================================================================
# 3. AFFILIATE MY-LINK, TRACK-CLICK IP DEDUP & ORDER/CART REF_CODE PERSISTENCE
# ==============================================================================
def test_affiliate_my_link_track_click_and_order_ref_code_persistence(monkeypatch, mock_verified_locket_profiles):
    cfg = {
        "payment": {"bank_id": "970454", "bank_name": "BVBank", "account_number": "9999", "account_name": "SHOP"},
        "services_enabled": {"hotlike": True, "locket": True},
        "hotlike_services": {
            "fire": {"enabled": True, "min_quantity": 2000, "mother_price_per_thousand": 1000, "markup_percent": 100}
        },
        "locket_packages": {"no_dns": {"name": "Không Giữ Gold", "price": 10000}},
        "affiliate": {"enabled": True, "default_commission_pct": 10.0, "min_order_cash_amount": 10000},
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(orders_routes, "verify_turnstile", lambda token, ip: True)
    monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)
    monkeypatch.setattr(orders_routes, "check_service_active", lambda svc, cfg_data=None: (True, None))
    monkeypatch.setattr(app_mod, "get_services_enabled", lambda *a, **kw: {"hotlike": True, "locket": True})
    monkeypatch.setattr(app_mod, "get_autonanh_service_status", lambda sc, force_refresh=False: {"service_code": sc, "is_maintenance": False, "reason": ""})
    monkeypatch.setattr(orders_routes, "get_autonanh_service_status", lambda sc, force_refresh=False: {"service_code": sc, "is_maintenance": False, "reason": ""})
    monkeypatch.setattr(models, "get_hotlike_maintenance_state", lambda conn=None: {"fire_maintenance": False, "moment_maintenance": False, "chung_suc_maintenance": False})
    monkeypatch.setattr(
        orders_routes,
        "_create_payment_qr_details",
        lambda amount, oid, *a: {"qr_url": f"https://example.test/qr/{oid}", "bank_name": "BVBank", "bank_number": "9999", "bank_holder_name": "SHOP"},
    )
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    ref_zalo = _unique_zalo("093")
    buyer_zalo = _unique_zalo("097")
    client = app.test_client()
    ref_code = None
    created_oids = []
    batch_code = None

    try:
        # 1. my-link requires valid VN Zalo
        r_bad = client.post("/api/public/affiliate/my-link", json={"zalo": "0987654321"})
        assert r_bad.status_code == 400
        assert r_bad.get_json().get("field") == "zalo"

        r_ok = client.post("/api/public/affiliate/my-link", json={"zalo": ref_zalo})
        assert r_ok.status_code == 200, r_ok.get_data(as_text=True)
        d_aff = r_ok.get_json()
        ref_code = d_aff["ref_code"]
        assert ref_code.startswith("DTH") and len(ref_code) == 8
        # Privacy: ZERO raw phone digits (or 4-digit slices) exposed in ref_code or referral_url
        assert ref_zalo not in ref_code and ref_zalo[-6:] not in ref_code
        assert ref_zalo not in d_aff["referral_url"]
        assert f"?ref={ref_code}" in d_aff["referral_url"]

        # 2. track-click increments clicks_count once and deduplicates repeat F5 from same IP
        ip_click = "198.51.100.88"
        r_c1 = client.post("/api/public/affiliate/track-click", json={"ref_code": ref_code}, environ_base={"REMOTE_ADDR": ip_click})
        assert r_c1.status_code == 200
        assert r_c1.get_json()["clicks_count"] == 1

        r_c2 = client.post("/api/public/affiliate/track-click", json={"ref_code": ref_code}, environ_base={"REMOTE_ADDR": ip_click})
        assert r_c2.status_code == 200
        assert r_c2.get_json()["clicks_count"] == 1

        # Distinct IP increments to 2
        r_c3 = client.post("/api/public/affiliate/track-click", json={"ref_code": ref_code}, environ_base={"REMOTE_ADDR": "198.51.100.89"})
        assert r_c3.status_code == 200
        assert r_c3.get_json()["clicks_count"] == 2

        # 3. Single-order creation persists ref_code in order.extra_data["ref_code"]
        r_hl = client.post(
            "/api/hotlike/create-order",
            json={"privacy_consent": True, "uid": "1234567890", "service_key": "fire", "quantity": 2000, "zalo": buyer_zalo, "ref_code": ref_code},
        )
        assert r_hl.status_code == 200, r_hl.get_data(as_text=True)
        oid_single = r_hl.get_json()["order_code"]
        created_oids.append(oid_single)

        # 4. Cart checkout propagates ref_code to EVERY child order in #CART...
        r_cart = client.post(
            "/api/cart/checkout",
            json={
                "privacy_consent": True,
                "zalo": buyer_zalo,
                "ref_code": ref_code,
                "items": [
                    {"service_type": "locket", "username": f"aff_lk_{ref_code.lower()}", "package_type": "no_dns"},
                    {"service_type": "hotlike", "service_key": "fire", "uid": "2233445566", "quantity": 2000},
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
            assert models.get_order_ref_code(db.get(models.Order, oid_single)) == ref_code
            for cid in child_ids:
                assert models.get_order_ref_code(db.get(models.Order, cid)) == ref_code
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
            if ref_code:
                acc = db.query(models.AffiliateAccount).filter_by(ref_code=ref_code).first()
                if acc:
                    db.delete(acc)
            db.commit()
        finally:
            db.close()


# ==============================================================================
# 4. AFFILIATE VIETQR PAYOUT, TOPUP, IDEMPOTENCY & ANTI-FRAUD GATES
# ==============================================================================
def test_affiliate_vietqr_commission_topup_idempotency_and_antifraud(monkeypatch):
    aff_cfg = {"enabled": True, "default_commission_pct": 10.0, "min_order_cash_amount": 10000}
    monkeypatch.setattr(models, "get_affiliate_config", lambda cfg=None: dict(aff_cfg))
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))
    monkeypatch.setattr(tg_bot, "notify_payment_success", lambda *a, **kw: True)
    monkeypatch.setattr(partners_svc, "autonhanh_process_order", lambda *a, **kw: (True, {"id": "AN-AFF"}))

    tag = secrets.token_hex(3).upper()
    ref_zalo = _unique_zalo("094")
    buyer_zalo = _unique_zalo("096")
    oid_cash1 = f"HLAFF{tag}1"
    oid_cash2 = f"HLAFF{tag}2"
    oid_self1 = f"HLAFF{tag}S1"
    oid_self2 = f"HLAFF{tag}S2"
    oid_vonly = f"HLAFF{tag}V0"
    oid_gc = f"GC{tag}AFF"
    oid_small = f"HLAFF{tag}SM"
    oid_partv = f"HLAFF{tag}PV"
    tx1 = f"TXAFF1_{tag}"
    tx2 = f"TXAFF2_{tag}"
    created_oids = [oid_cash1, oid_cash2, oid_self1, oid_self2, oid_vonly, oid_gc, oid_small, oid_partv]
    vcode = None
    ref_code = None

    db = models.SessionLocal()
    try:
        acc = models.get_or_create_affiliate_account(db, ref_zalo)
        db.commit()
        ref_code = acc.ref_code
        now_dt = models.now_gmt7()

        # 1. Two real-cash PENDING orders from distinct buyer with ref_code
        db.add_all([
            models.Order(
                order_id=oid_cash1, service_type="hotlike", package_id="fire", package_name="Hot",
                uid="1234567890", zalo=buyer_zalo, quantity=2000, amount=100000, status="PENDING",
                token=f"tok_{oid_cash1}", extra_data=json.dumps({"ref_code": ref_code}),
                created_at=now_dt, expires_at=now_dt + timedelta(minutes=15),
            ),
            models.Order(
                order_id=oid_cash2, service_type="hotlike", package_id="fire", package_name="Hot",
                uid="1234567890", zalo=buyer_zalo, quantity=2000, amount=50000, status="PENDING",
                token=f"tok_{oid_cash2}", extra_data=json.dumps({"ref_code": ref_code}),
                created_at=now_dt, expires_at=now_dt + timedelta(minutes=15),
            ),
            # Self-referral variants (0... and +84...)
            models.Order(
                order_id=oid_self1, service_type="hotlike", package_id="fire", package_name="Hot",
                uid="1234567890", zalo=ref_zalo, quantity=2000, amount=100000, status="PAID",
                token=f"tok_{oid_self1}", extra_data=json.dumps({"ref_code": ref_code}), created_at=now_dt,
            ),
            models.Order(
                order_id=oid_self2, service_type="hotlike", package_id="fire", package_name="Hot",
                uid="1234567890", zalo="+84" + ref_zalo[1:], quantity=2000, amount=100000, status="PAID",
                token=f"tok_{oid_self2}", extra_data=json.dumps({"ref_code": ref_code}), created_at=now_dt,
            ),
            # Voucher-only paid_by_voucher 0đ
            models.Order(
                order_id=oid_vonly, service_type="hotlike", package_id="fire", package_name="Hot",
                uid="1234567890", zalo=buyer_zalo, quantity=2000, amount=0, status="PAID",
                token=f"tok_{oid_vonly}", extra_data=json.dumps({"ref_code": ref_code, "paid_by_voucher": True, "voucher_discount": 50000}),
                created_at=now_dt,
            ),
            # GiftCode #GC 0đ
            models.Order(
                order_id=oid_gc, service_type="hotlike", package_id="fire", package_name="Hot",
                uid="1234567890", zalo=buyer_zalo, quantity=2000, amount=0, status="PAID",
                token=f"tok_{oid_gc}", extra_data=json.dumps({"ref_code": ref_code, "is_giftcode": True}),
                created_at=now_dt,
            ),
            # Below min_order_cash_amount (5,000đ < 10,000đ)
            models.Order(
                order_id=oid_small, service_type="hotlike", package_id="fire", package_name="Hot",
                uid="1234567890", zalo=buyer_zalo, quantity=2000, amount=5000, status="PAID",
                token=f"tok_{oid_small}", extra_data=json.dumps({"ref_code": ref_code}), created_at=now_dt,
            ),
            # Partial voucher (30,000đ voucher) + real cash (20,000đ cash) -> 10% of 20,000 = 2,000đ ONLY!
            models.Order(
                order_id=oid_partv, service_type="hotlike", package_id="fire", package_name="Hot",
                uid="1234567890", zalo=buyer_zalo, quantity=2000, amount=20000, status="PAID",
                token=f"tok_{oid_partv}", extra_data=json.dumps({"ref_code": ref_code, "voucher_discount": 30000, "original_amount": 50000}),
                created_at=now_dt,
            ),
        ])
        db.commit()

        # VietQR match #1 (100,000đ -> 10% = 10,000đ) creates AFF... voucher bound to ref_zalo
        bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(tx1)
        matched1 = bank_svc.match_and_process_transactions([
            {"transaction_id": tx1, "transferAmount": 100000, "transferType": "in", "description": f"CK {oid_cash1}"}
        ])
        assert oid_cash1 in matched1

        db.expire_all()
        acc1 = db.query(models.AffiliateAccount).filter_by(ref_code=ref_code).first()
        vcode = acc1.reward_voucher_code
        assert vcode and vcode.startswith("AFF")
        assert acc1.referred_orders_count == 1
        assert acc1.total_commission_earned == 10000

        rv1 = db.query(models.RefundVoucher).filter_by(code=vcode).first()
        assert rv1 is not None
        assert rv1.remaining_amount == 10000
        assert rv1.status == "ACTIVE"
        assert rv1.bound_target == ref_zalo
        assert any(oid_cash1 in str(h) and "10.000đ" in str(h) for h in rv1.to_dict().get("usage_history", []))

        # Idempotency: re-invoking payout on oid_cash1 MUST return None and NEVER double-credit!
        dup_res = fulfillment_svc.award_affiliate_commission_if_eligible(db, db.get(models.Order, oid_cash1))
        assert dup_res is None
        db.expire_all()
        assert db.query(models.RefundVoucher).filter_by(code=vcode).first().remaining_amount == 10000

        # VietQR match #2 (50,000đ -> 10% = 5,000đ) tops up existing AFF... voucher to 15,000đ
        bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(tx2)
        matched2 = bank_svc.match_and_process_transactions([
            {"transaction_id": tx2, "transferAmount": 50000, "transferType": "in", "description": f"CK {oid_cash2}"}
        ])
        assert oid_cash2 in matched2
        db.expire_all()
        rv2 = db.query(models.RefundVoucher).filter_by(code=vcode).first()
        assert rv2.remaining_amount == 15000
        assert rv2.status == "ACTIVE"

        # Anti-fraud gates: self-referral (0..., +84...), voucher-only, GiftCode, below-min -> ALL None!
        for bad_oid in (oid_self1, oid_self2, oid_vonly, oid_gc, oid_small):
            res_bad = fulfillment_svc.award_affiliate_commission_if_eligible(db, db.get(models.Order, bad_oid))
            assert res_bad is None, f"Should reject ineligible order {bad_oid}: {res_bad}"
        db.expire_all()
        assert db.query(models.RefundVoucher).filter_by(code=vcode).first().remaining_amount == 15000

        # Partial voucher + real cash (20,000đ cash, 30,000đ voucher) -> pays 10% of 20,000đ = 2,000đ ONLY (total 17,000đ)
        res_pv = fulfillment_svc.award_affiliate_commission_if_eligible(db, db.get(models.Order, oid_partv))
        assert res_pv is not None and res_pv["commission_amount"] == 2000
        db.commit()
        db.expire_all()
        assert db.query(models.RefundVoucher).filter_by(code=vcode).first().remaining_amount == 17000
    finally:
        bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(tx1)
        bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(tx2)
        db.rollback()
        for oid in created_oids:
            db.query(models.AffiliateCommissionLog).filter_by(order_id=oid).delete(synchronize_session=False)
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        for tid in (tx1, tx2):
            pt = db.query(models.ProcessedTransaction).filter_by(transaction_id=tid).first()
            if pt:
                db.delete(pt)
            ut = db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).first()
            if ut:
                db.delete(ut)
        if vcode:
            rv = db.query(models.RefundVoucher).filter_by(code=vcode).first()
            if rv:
                db.delete(rv)
        if ref_code:
            a = db.query(models.AffiliateAccount).filter_by(ref_code=ref_code).first()
            if a:
                db.delete(a)
        db.commit()
        db.close()


# ==============================================================================
# 5. ADMIN AFFILIATE CONFIG, STATS, SETTINGS-BUNDLE & ADMIN MARK-PAID HOOK
# ==============================================================================
def test_affiliate_admin_settings_bundle_config_stats_and_mark_paid(monkeypatch):
    adm = _admin_client()
    orig_cfg = admin_routes._load_admin_cfg()
    saved_cfgs = []

    def _fake_save(new_cfg):
        saved_cfgs.append(deepcopy(new_cfg))
        return True

    monkeypatch.setattr(admin_routes, "_save_admin_cfg", _fake_save)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))
    monkeypatch.setattr(partners_svc, "autonhanh_process_order", lambda *a, **kw: (True, {"id": "AN-ADM"}))

    # 1. settings-bundle includes affiliate & affiliate_stats
    r_bun = adm.get("/api/admin/settings-bundle")
    assert r_bun.status_code == 200
    d_bun = r_bun.get_json()
    assert "affiliate" in d_bun
    assert "affiliate_stats" in d_bun

    # 2. POST /api/admin/affiliate/config enforces 1..30% clamping validation
    for bad_pct in (0, 0.5, 31, 100, "abc"):
        r_bad = adm.post("/api/admin/affiliate/config", json={"enabled": True, "default_commission_pct": bad_pct})
        assert r_bad.status_code == 400, (bad_pct, r_bad.status_code)

    r_ok = adm.post(
        "/api/admin/affiliate/config",
        json={"enabled": True, "default_commission_pct": 8.5, "min_order_cash_amount": 15000},
    )
    assert r_ok.status_code == 200
    assert r_ok.get_json()["affiliate"]["default_commission_pct"] == 8.5
    assert r_ok.get_json()["affiliate"]["min_order_cash_amount"] == 15000
    assert saved_cfgs and saved_cfgs[-1]["affiliate"]["default_commission_pct"] == 8.5

    # 3. GET /api/admin/affiliate/stats returns 200
    r_st = adm.get("/api/admin/affiliate/stats")
    assert r_st.status_code == 200
    d_st = r_st.get_json()
    assert d_st["ok"] is True
    assert "top_referrers" in d_st

    # 4. Admin approve_admin_order_in_db triggers affiliate commission idempotently
    monkeypatch.setattr(
        models,
        "get_affiliate_config",
        lambda cfg=None: {"enabled": True, "default_commission_pct": 10.0, "min_order_cash_amount": 10000},
    )
    tag = secrets.token_hex(3).upper()
    ref_zalo = _unique_zalo("092")
    buyer_zalo = _unique_zalo("098")
    oid_adm = f"HLADMA{tag}"
    vcode = None
    ref_code = None
    db = models.SessionLocal()
    try:
        acc = models.get_or_create_affiliate_account(db, ref_zalo)
        db.commit()
        ref_code = acc.ref_code
        db.add(
            models.Order(
                order_id=oid_adm, service_type="hotlike", package_id="fire", package_name="Hot",
                uid="1234567890", zalo=buyer_zalo, quantity=2000, amount=40000, status="PAID",
                token=f"tok_{oid_adm}", extra_data=json.dumps({"ref_code": ref_code}),
                paid_at=models.now_gmt7(), bank_trans_id=f"TESTPAID{tag}",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        res_app, sc_app = admin_routes.approve_admin_order_in_db(oid_adm)
        assert sc_app == 200 and res_app.get("ok") is True

        db.expire_all()
        acc_after = db.query(models.AffiliateAccount).filter_by(ref_code=ref_code).first()
        vcode = acc_after.reward_voucher_code
        assert vcode and vcode.startswith("AFF")
        assert acc_after.total_commission_earned == 4000
        assert db.query(models.RefundVoucher).filter_by(code=vcode).first().remaining_amount == 4000
    finally:
        db.rollback()
        db.query(models.AffiliateCommissionLog).filter_by(order_id=oid_adm).delete(synchronize_session=False)
        o = db.get(models.Order, oid_adm)
        if o:
            db.delete(o)
        if vcode:
            rv = db.query(models.RefundVoucher).filter_by(code=vcode).first()
            if rv:
                db.delete(rv)
        if ref_code:
            a = db.query(models.AffiliateAccount).filter_by(ref_code=ref_code).first()
            if a:
                db.delete(a)
        db.commit()
        db.close()
