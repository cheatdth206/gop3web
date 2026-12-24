"""Independent QA audit BUG-004: regression of order, VIP and affiliate privacy."""
from test_phase17b_bio_pages import isolated_db
import models
import app as app_mod
from models_growth_security import CtvCode
import routes.affiliate_v2 as aff_routes

PHONE = "0900000123"
OTHER_PHONE = "0900000456"

def test_phone_history_only_returns_linked_owned_orders(isolated_db, monkeypatch):
    db = models.SessionLocal()
    try:
        for oid, user_id in (("QAORD001", "qa-owner"), ("QAORD002", "qa-other"), ("QAORD003", None)):
            db.add(models.Order(order_id=oid, service_type="mxh", package_name="Synthetic package",
                                amount=17000, status="COMPLETED", zalo=PHONE, uid="987000123",
                                user_id=user_id, token=f"qa-{oid}", created_at=models.now_gmt7()))
        db.commit()
    finally:
        db.close()
    client=app_mod.app.test_client()
    # Unknown or unverified exact IDs give no package/token/status, and SSR
    # tracking independently requires verification.
    for oid in ("QAORD003", "QA-DOES-NOT-EXIST"):
        denied = client.get("/api/orders/lookup", query_string={"q": oid})
        assert denied.get_json()["orders"] == []
        assert denied.get_json()["requires_verification"]
        track = client.get(f"/track/{oid}").get_data(as_text=True)
        assert "Synthetic package" not in track
        assert "Xác thực mã đơn" in track
    for route in ("/api/orders/lookup", "/api/order/lookup"):
        for method in ("GET", "POST"):
            r = client.get(route, query_string={"q": PHONE}) if method == "GET" else client.post(route, json={"query": PHONE})
            assert r.status_code == 200
            assert r.get_json()["orders"] == []
            assert r.get_json()["requires_verification"]
            assert "no-store" in r.headers["Cache-Control"]
        assert client.post(route, json={"query": PHONE, "order_code": "QAORD003", "phone": PHONE}).get_json()["orders"][0]["order_code"] == "QAORD003"
        assert not app_mod.app.test_client().post(route, json={"query": OTHER_PHONE, "order_code": "QAORD003"}).get_json()["orders"]
    # Exact token is a valid bearer capability; a bare code never is.
    token_client = app_mod.app.test_client()
    token_response = token_client.get("/api/order/lookup", query_string={"q":"QAORD003"}, headers={"X-Order-Token":"qa-QAORD003"})
    assert token_response.get_json()["orders"][0]["order_id"] == "QAORD003"
    monkeypatch.setattr("services.auth_session.get_current_user", lambda req=None: {"id": "qa-owner"})
    owner = client.get("/api/orders/lookup", query_string={"q": PHONE}).get_json()
    assert len(owner["orders"]) == 1
    assert owner["orders"][0]["order_id"].endswith("001")


def test_vip_approximate_only_for_unknown_phone_or_uid(isolated_db, monkeypatch):
    monkeypatch.setattr(models, "get_vip_discount", lambda *a, **k: {
        "vip_enabled": True, "discount_pct": 5, "next_tier_min_spent": 100000,
        "next_tier_name": "Gold", "amount_to_next_tier": 67321, "total_spent": 32679,
        "progress_pct": 32.679
    })
    monkeypatch.setattr("services.partner_tiers.get_partner_profile", lambda **kw: {
        "discounts": {"mxh": 3}, "amount_to_next_tier": 67321
    })
    c = app_mod.app.test_client()
    for url in (f"/api/vip/check?phone={PHONE}", f"/api/vip/check?uid=synthetic-uid"):
        result = c.get(url).get_json()
        assert result["spend_verified"] is False
        assert result["progress_pct"] == 30
        assert result["current_discount_pct"] == 5
        assert "total_spent" not in result
        for key in ["amount_to_next_tier", "remaining_to_next", "next_tier_needed", "next_tier_needed_formatted", "partner_amount_to_next_tier"]:
            assert result[key] is None
    monkeypatch.setattr("services.auth_session.get_current_user", lambda req=None: {"id": "qa-owner", "phone": PHONE, "phone_verified": False})
    assert c.get(f"/api/vip/check?phone={PHONE}").get_json()["spend_verified"] is False
    monkeypatch.setattr("services.auth_session.get_current_user", lambda req=None: {"id": "qa-owner", "phone": PHONE, "phone_verified": True})
    own = c.get(f"/api/vip/check?phone={PHONE}").get_json()
    assert own["spend_verified"] is True
    assert own["total_spent"] == 32679
    assert own["amount_to_next_tier"] == 67321
    assert not c.get(f"/api/vip/check?phone={PHONE}&uid=someone-else").get_json()["spend_verified"]
    assert not c.get(f"/api/vip/check?phone={OTHER_PHONE}").get_json()["spend_verified"]


def test_affiliate_identity_must_be_from_authenticated_session(isolated_db, monkeypatch):
    db = models.SessionLocal()
    try:
        db.add(CtvCode(code="QA-TEST", owner_user_id="qa-owner", owner_name="Private QA Title", note="private note"))
        db.commit()
    finally:
        db.close()
    c = app_mod.app.test_client()
    assert c.get("/api/affiliate/summary?user_id=qa-owner").status_code == 401
    assert c.post("/api/affiliate/bind", json={"user_id": "qa-owner", "ref_code": "FAKE"}).status_code == 401
    assert "Private QA Title" not in c.get("/affiliate/ma-cua-toi?user_id=qa-owner&code=QA-TEST").get_data(as_text=True)
    monkeypatch.setattr(aff_routes, "get_current_user", lambda req=None: {"id":"qa-other"})
    other = c.get("/affiliate/ma-cua-toi?code=QA-TEST")
    assert "Private QA Title" not in other.get_data(as_text=True)
    monkeypatch.setattr(aff_routes, "get_current_user", lambda req=None: {"id":"qa-owner"})
    own = c.get("/affiliate/ma-cua-toi?code=QA-TEST")
    assert "Private QA Title" in own.get_data(as_text=True) or "QA-TEST" in own.get_data(as_text=True)
    assert "no-store" in own.headers["Cache-Control"]
