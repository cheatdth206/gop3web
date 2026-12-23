import json
import sys
import uuid
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod
import models
import routes.orders as orders_routes
import services.partners as partners


def _reset_uid_cache_and_rates():
    orders_routes._UID_CHECK_CACHE.clear()
    orders_routes._UID_CHECK_RATE.clear()
    orders_routes._order_ip_tracker.clear()


def test_cart_checkout_hotlike_when_chungsuc_disabled_and_voucher_partial_plus_zero(monkeypatch):
    _reset_uid_cache_and_rates()
    monkeypatch.setattr("services.fulfillment.fulfill_cart_batch", lambda *a, **k: {"ok": True})
    test_zalo = f"09{str(uuid.uuid4().int)[-8:]}"

    # Simulate production PostgreSQL config where chungsuc is OFF, hotlike is ON,
    # and hotlike_services has NO price_tiers (exact production bug that previously caused 400!)
    prod_cfg = {
        "services_enabled": {
            "chungsuc": False,
            "hotlike": True,
            "locket": True,
            "mxh": True,
            "premium": True,
        },
        "hotlike_services": {
            "balance_alert_threshold": 2000,
            "fire": {"enabled": True, "min_quantity": 2000, "markup_percent": 200},
            "moment": {"enabled": True, "min_quantity": 2000, "markup_percent": 200},
        },
        "payment": {
            "bank_id": "970454",
            "bank_name": "BVBank",
            "account_number": "99ZP123",
            "account_name": "DTH",
        },
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: prod_cfg)
    monkeypatch.setattr(orders_routes, "_get_resolved_services_enabled", lambda cfg: prod_cfg["services_enabled"])

    client = app_mod.app.test_client()

    # 1) Partial voucher discount (leaves VietQR balance) + alias `voucher` field
    v_partial = "RFHP" + uuid.uuid4().hex[:6].upper()
    models.create_refund_voucher_manual(None, amount=2000, code=v_partial)
    item_hl = {
        "id": "it1",
        "service_type": "hotlike",
        "title": "Hot lửa (2.000 like)",
        "target": "4300808049198193",
        "uid": "4300808049198193",
        "service_key": "fire",
        "quantity": 2000,
        "amount": 4000,
        "is_gift": False,
    }
    r1 = client.post(
        "/api/cart/checkout",
        json={
            "privacy_consent": True,
            "zalo": test_zalo,
            "items": [item_hl],
            "voucher": v_partial,
            "idempotency_key": uuid.uuid4().hex,
        },
        environ_base={"REMOTE_ADDR": "10.10.10.1"},
    )
    assert r1.status_code == 200, r1.get_data(as_text=True)
    d1 = r1.get_json()
    assert d1["ok"] is True
    assert d1["voucher_code"] == v_partial
    assert d1["voucher_discount"] == 2000
    assert d1["amount"] == 2000
    assert d1["qr_url"]

    # 2) 100% Voucher payment (payable == 0) using a voucher that was USED then TOPPED UP!
    v_zero = "RFHZ" + uuid.uuid4().hex[:6].upper()
    models.create_refund_voucher_manual(None, amount=2000, code=v_zero)
    models.consume_refund_voucher(None, code=v_zero, order_id="CSOLD1", order_amount=2000)
    tp = models.topup_refund_voucher(None, v_zero, 50000, note="Topup test cart")
    assert tp["ok"] is True and tp["reactivated"] is True

    # Two identical hotlike items in cart -> processed sequentially without 400!
    r2 = client.post(
        "/api/cart/checkout",
        json={
            "privacy_consent": True,
            "zalo": test_zalo,
            "items": [item_hl, dict(item_hl, id="it2")],
            "voucher_code": v_zero,
            "idempotency_key": uuid.uuid4().hex,
        },
        environ_base={"REMOTE_ADDR": "10.10.10.2"},
    )
    assert r2.status_code == 200, r2.get_data(as_text=True)
    d2 = r2.get_json()
    assert d2["ok"] is True
    assert d2["paid_by_voucher"] is True
    assert d2["amount"] == 0
    assert len(d2["orders"]) == 2
    assert d2["voucher_discount"] == 8000

    # 3) Meanwhile, a chungsuc item IS cleanly blocked because chungsuc=False (400 with clear msg & error)
    r3 = client.post(
        "/api/cart/checkout",
        json={
            "privacy_consent": True,
            "zalo": test_zalo,
            "items": [{"service_type": "chungsuc", "code": "ABCD1234", "package_id": "full_3_ruong"}],
            "idempotency_key": uuid.uuid4().hex,
        },
        environ_base={"REMOTE_ADDR": "10.10.10.3"},
    )
    assert r3.status_code == 400
    d3 = r3.get_json()
    assert "Chung Sức" in (d3.get("msg") or "")
    assert d3.get("error") == d3.get("msg")


def test_check_uid_multi_source_fallback_no_502(monkeypatch):
    _reset_uid_cache_and_rates()
    uid = "4300808049198193"

    # Case A: Upstream check-uid returns 404 ROUTE_NOT_FOUND + no history -> graceful 200 OK (NEVER 502)
    class RouteNotFoundResp:
        status_code = 404

        @staticmethod
        def json():
            return {"error": "ROUTE_NOT_FOUND", "message": "Không tìm thấy chức năng."}

    monkeypatch.setattr(partners.config_manager, "load_config", lambda: {"autonhanh": {}})
    monkeypatch.setattr(partners, "_autonanh_headers", lambda cfg: (None, None, "no creds"))
    monkeypatch.setattr(partners.requests, "get", lambda *a, **k: RouteNotFoundResp())

    client = app_mod.app.test_client()
    r_fb = client.get(f"/api/hotlike/check-uid?uid={uid}&mode=fire")
    assert r_fb.status_code == 200
    d_fb = r_fb.get_json()
    assert d_fb["ok"] is True
    assert d_fb["verified"] is False
    assert d_fb["uid"] == uid

    # Case B: Mode=fire fails 404, auto-fallback to mode=moment succeeds with special-char nickname
    _reset_uid_cache_and_rates()
    called_modes = []

    class ModeFallbackResp:
        def __init__(self, sc, body):
            self.status_code = sc
            self._body = body

        def json(self):
            return self._body

    def fake_get(url, params=None, **kw):
        m = (params or {}).get("mode")
        called_modes.append(m)
        if m == "fire":
            return ModeFallbackResp(500, {"error": "MODE_UNSUPPORTED"})
        return ModeFallbackResp(200, {"data": {"nickname": "<Pro>&꧁༺DTH༻꧂", "currentHot": 54321, "isOnline": False, "momentsCount": 3}})

    monkeypatch.setattr(
        partners.config_manager,
        "load_config",
        lambda: {"autonhanh": {"check_uid_url": "https://internal-check.example/uid"}},
    )
    monkeypatch.setattr(partners, "_autonanh_headers", lambda cfg: ({"x-api-token": "t"}, "api_token", None))
    monkeypatch.setattr(partners.requests, "get", fake_get)

    r_mom = client.get(f"/api/hotlike/check-uid?uid={uid}&mode=fire")
    assert r_mom.status_code == 200
    d_mom = r_mom.get_json()
    assert d_mom["ok"] is True
    assert d_mom["verified"] is True
    assert d_mom["player_name"] == "<Pro>&꧁༺DTH༻꧂"
    assert d_mom["current_hot"] == 54321
    assert d_mom["post_count"] == 3
    assert called_modes == ["fire", "moment"]
    assert "internal-check.example" not in r_mom.get_data(as_text=True)

    # Case C: AutoNhanh /batches history fallback resolves player_name when check-uid route is missing
    _reset_uid_cache_and_rates()

    def fake_batches_get(url, params=None, **kw):
        if "/batches" in url:
            return ModeFallbackResp(200, {
                "batches": [
                    {"targetUid": uid, "followHotPlayerName": "TulenVN_2026", "followHotCurrentHot": 8888, "hotTargetIsOnline": True}
                ]
            })
        return RouteNotFoundResp()

    monkeypatch.setattr(partners.config_manager, "load_config", lambda: {"autonhanh": {}})
    monkeypatch.setattr(partners, "_autonanh_headers", lambda cfg: ({"x-api-token": "t"}, "api_token", None))
    monkeypatch.setattr(partners.requests, "get", fake_batches_get)

    r_bat = client.get(f"/api/hotlike/check-uid?uid={uid}&mode=fire")
    assert r_bat.status_code == 200
    d_bat = r_bat.get_json()
    assert d_bat["ok"] is True
    assert d_bat["verified"] is True
    assert d_bat["source"] == "partner_history"
    assert d_bat["player_name"] == "TulenVN_2026"
    assert d_bat["current_hot"] == 8888
    assert d_bat["is_online"] is True

    # Case D: Authoritative Not Found returns 404 with clear message
    _reset_uid_cache_and_rates()
    monkeypatch.setattr(
        partners.config_manager,
        "load_config",
        lambda: {"autonhanh": {"check_uid_url": "https://internal-check.example/uid"}},
    )
    monkeypatch.setattr(
        partners.requests,
        "get",
        lambda *a, **k: ModeFallbackResp(200, {"ok": False, "not_found": True, "error": "Không tìm thấy nhân vật"}),
    )
    r_nf = client.get(f"/api/hotlike/check-uid?uid={uid}&mode=fire")
    assert r_nf.status_code == 404
    assert "Không tìm thấy nhân vật với UID này" in r_nf.get_json()["error"]


def test_frontend_hotlike_uid_card_xss_safety_vip_removed_and_cart_split():
    html = (ROOT_DIR / "templates" / "index.html").read_text(encoding="utf-8")
    js = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    css = (ROOT_DIR / "static" / "css" / "style.css").read_text(encoding="utf-8")

    assert 'id="hotLikeVipBadge" hidden' in html
    assert 'id="hotLikeUidResult" class="hotlike-uid-result"' in html

    # VIP badge under #hotLikeUid is permanently suppressed
    assert 'if (badgeId === "hotLikeVipBadge")' in js
    # XSS escaping + 60s cache + Enter + 600ms debounce
    assert "function escapeHtmlSafe(" in js
    assert "escapeHtmlSafe(rawName)" in js
    assert "UID_CACHE_TTL_MS = 60000" in js
    assert 'dth_uid_check:${cacheKey}' in js
    assert "}, 600);" in js
    # addToCart strictly splits hotlike, chungsuc, premium
    assert 'if (type === "hotlike")' in js
    assert '} else if (type === "chungsuc")' in js
    assert '} else if (type === "premium")' in js
    assert 'if (type === "hotlike" || type === "chungsuc")' not in js
    assert "data.msg || data.error" in js

    for cls in (".hotlike-uid-result", ".hotlike-uid-hero", ".hotlike-uid-name", ".hotlike-uid-warning"):
        assert cls in css
