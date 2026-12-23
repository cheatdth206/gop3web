"""Mock đầy đủ các action của tangtim.vn /api/v2."""
import json

import pytest

from services import tangtim_client as tt

CFG = {"tangtim": {"api_url": "http://tangtim.vn/api/v2/", "api_key": "  SECRETKEY123 \n"}}


class FakeResp:
    def __init__(self, payload=None, status=200, text=None, ctype="application/json", headers=None):
        self.status_code = status
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload)
        self.headers = {"Content-Type": ctype, **(headers or {})}
        self.url = "https://tangtim.vn/api/v2"
        self.content = self.text.encode()

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


@pytest.fixture
def api(monkeypatch):
    calls = []
    state = {"responses": []}

    def fake(url, requests_mod=None, **kw):
        calls.append({"url": url, **kw})
        r = state["responses"].pop(0) if len(state["responses"]) > 1 else state["responses"][0]
        return r

    import services.partner_http as ph
    monkeypatch.setattr(ph, "_resolve_patched_http_fn", lambda http_fn=None, post_fn=None: fake)
    monkeypatch.setattr(ph, "_cf_tls_fallback_request", lambda *a, **k: (None, ""))
    monkeypatch.setattr(ph.time, "sleep", lambda *_: None)
    state["calls"] = calls
    return state


def _set(api, *resps):
    api["responses"] = list(resps)


def test_services_parse_and_form_headers(api):
    _set(api, FakeResp([{"service": 1, "name": "Like", "type": "Default", "category": "FB",
                         "rate": "10", "min": "10", "max": "1000", "refill": True, "x": 1}]))
    r = tt.get_services(CFG)
    assert r["ok"] and r["services"][0]["service"] == 1 and "x" not in r["services"][0]
    c = api["calls"][0]
    assert c["url"] == "https://tangtim.vn/api/v2"
    assert c["data"] == {"key": "SECRETKEY123", "action": "services"}
    assert "json" not in c
    h = c["headers"]
    assert h["Origin"] == "https://tangtim.vn" and h["Referer"] == "https://tangtim.vn/"
    assert "Chrome" in h["User-Agent"] and "python-requests" not in h["User-Agent"]
    assert h["Content-Type"].startswith("application/x-www-form-urlencoded")
    assert h["Accept-Language"].startswith("vi-VN")


def test_add_ok_error_and_no_retry(api):
    _set(api, FakeResp({"order": 99999}))
    assert tt.add_order(5, "https://fb.com/x", 100, CFG) == {"ok": True, "order": "99999", "error": ""}
    assert api["calls"][0]["data"]["action"] == "add"
    _set(api, FakeResp({"error": "Not enough funds"}))
    r = tt.add_order(5, "l", 100, CFG)
    assert not r["ok"] and "Not enough funds" in r["error"]
    api["calls"].clear()
    _set(api, FakeResp(None, 503, "<html><title>Bad Gateway</title></html>", "text/html"),
         FakeResp({"order": 1}))
    r = tt.add_order(5, "l", 100, CFG)
    assert not r["ok"] and len(api["calls"]) == 1


def test_status_single_negative_remains(api):
    _set(api, FakeResp({"charge": "0.5", "start_count": "10", "status": "In progress", "remains": "-2"}))
    r = tt.get_status(123, CFG, quantity=100)
    assert r["ok"] and r["remains"] == 0 and r["status"] == "PROCESSING"
    assert r["progress"] == 99  # chưa Completed thì không 100%
    assert api["calls"][0]["data"]["order"] == "123"


def test_status_batch(api):
    _set(api, FakeResp({"123": {"charge": "1", "start_count": "0", "status": "Completed", "remains": "0"},
                        "456": {"error": "Incorrect order ID"}}))
    r = tt.get_status_batch(["123", "456"], CFG)
    assert api["calls"][0]["data"]["orders"] == "123,456"
    assert r["orders"]["123"]["status"] == "COMPLETED"
    assert r["orders"]["456"]["error"] == "Incorrect order ID"


def test_batch_chunks_100(api):
    _set(api, FakeResp({}))
    tt.get_status_batch([str(i) for i in range(250)], CFG)
    assert len(api["calls"]) == 3


@pytest.mark.parametrize("raw,exp", [("Pending", "PENDING"), ("Processing", "PROCESSING"),
                                     ("In progress", "PROCESSING"), ("Completed", "COMPLETED"),
                                     ("Partial", "PARTIAL"), ("Canceled", "CANCELED"), ("???", "UNKNOWN")])
def test_status_mapping(raw, exp):
    assert tt.map_partner_status(raw) == exp


def test_progress_clamp():
    assert tt.compute_progress(100, "-5", "PROCESSING") == 99
    assert tt.compute_progress(100, "0", "COMPLETED") == 100
    assert tt.compute_progress(100, "500", "PENDING") == 0
    assert tt.parse_remains("-2") == 0 and tt.parse_remains(None) is None


def test_balance(api):
    _set(api, FakeResp({"balance": "100.84", "currency": "VND"}))
    assert tt.get_balance(CFG) == {"ok": True, "balance": 100.84, "currency": "VND", "error": ""}
    _set(api, FakeResp({"error": "Invalid API key"}))
    assert not tt.get_balance(CFG)["ok"]


def test_refill_and_refill_status(api):
    _set(api, FakeResp({"refill": "1"}))
    r = tt.request_refill(10, CFG)
    assert r["ok"] and r["items"][0]["refill"] == "1" and api["calls"][0]["data"]["order"] == "10"
    _set(api, FakeResp([{"order": 10, "refill": 1}, {"order": 11, "refill": {"error": "x"}}]))
    r = tt.request_refill([10, 11], CFG)
    assert api["calls"][-1]["data"]["orders"] == "10,11" and len(r["items"]) == 2
    _set(api, FakeResp([{"refill": 1, "status": "Completed"}, {"refill": 2, "error": "Refill not found"}]))
    r = tt.get_refill_status([1, 2], CFG)
    assert api["calls"][-1]["data"]["refills"] == "1,2"
    assert r["items"][0]["ok"] and not r["items"][1]["ok"] and r["items"][1]["error"] == "Refill not found"
    _set(api, FakeResp({"status": "Pending"}))
    assert tt.get_refill_status(1, CFG)["items"][0]["status"] == "Pending"


def test_http_403_html_hides_key_and_shows_title(api):
    body = "<html><head><title>Just a moment... SECRETKEY123</title></head></html>"
    _set(api, FakeResp(None, 403, body, "text/html", {"cf-mitigated": "challenge", "server": "cloudflare"}))
    r = tt.get_balance(CFG)
    assert not r["ok"] and "403" in r["error"] and "SECRETKEY123" not in r["error"]
    assert "Just a moment" in r["error"]


def test_readonly_retries_once_on_503_add_does_not(api):
    _set(api, FakeResp(None, 503, "<html><title>Service Unavailable</title></html>", "text/html"),
         FakeResp({"balance": "5", "currency": "VND"}))
    assert tt.get_balance(CFG)["ok"] and len(api["calls"]) == 2


def test_missing_key_and_domain_only_url(api, monkeypatch):
    monkeypatch.delenv("TANGTIM_API_KEY", raising=False)
    assert "API Key" in tt.get_balance({"tangtim": {"api_url": "tangtim.vn"}})["error"]
    assert tt.resolve_credentials({"tangtim": {"api_url": "tangtim.vn", "api_key": "k"}})[0] == "https://tangtim.vn/api/v2"


def test_resolve_tangtim_service_id_rejects_slugs_and_prefers_mapped_id():
    assert tt.parse_positive_tangtim_service_id("1234") == 1234
    assert tt.parse_positive_tangtim_service_id(567) == 567
    assert tt.parse_positive_tangtim_service_id("S7") is None
    assert tt.parse_positive_tangtim_service_id("mxh-1") is None
    assert tt.parse_positive_tangtim_service_id("") is None
    assert tt.parse_positive_tangtim_service_id(0) is None
    assert tt.parse_positive_tangtim_service_id(True) is None

    # Prefer explicit tangtim_service_id even if package_id is an internal code like 'S7'
    assert tt.resolve_tangtim_service_id({"package_id": "S7", "tangtim_service_id": 4321}) == 4321
    # Catalog fallback resolves 'S7' -> 4321 when configured
    cfg = {"featured_packages": [{"service_id": "S7", "tangtim_service_id": 4321}]}
    assert tt.resolve_tangtim_service_id({"package_id": "S7"}, cfg=cfg) == 4321
    # Unmapped 'S7' without tangtim_service_id returns None
    assert tt.resolve_tangtim_service_id({"package_id": "S7"}, cfg={}) is None


def test_mxh_checkout_rejects_unmapped_service_and_hides_from_public_catalog(monkeypatch):
    import app as app_mod

    test_cfg = {
        "services_enabled": {"mxh": True},
        "tangtim": {"enabled": True, "api_url": "https://tangtim.vn/api/v2", "api_key": "k_test", "balance_vnd": 999999},
        "services": [
            {
                "service_id": "S7",
                "name": "Gói lỗi chưa map ID",
                "platform": "tiktok",
                "action": "like",
                "active": True,
                "upstream_available": True,
                "price_per_unit": 31.0,
                "price_per_1k": 31000,
                "min": 1000,
                "max": 50000,
            },
            {
                "service_id": "2045",
                "tangtim_service_id": 2045,
                "name": "Tim TikTok Chuẩn",
                "platform": "tiktok",
                "action": "like",
                "active": True,
                "upstream_available": True,
                "price_per_unit": 15.0,
                "price_per_1k": 15000,
                "min": 1000,
                "max": 50000,
            },
        ],
        "featured_packages": [],
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: json.loads(json.dumps(test_cfg)))

    client = app_mod.app.test_client()
    pub_resp = client.get("/api/mxh/services?fresh=1")
    assert pub_resp.status_code == 200
    pub_data = pub_resp.get_json()
    pub_ids = [str(s.get("service_id")) for s in pub_data.get("services", [])]
    assert "S7" not in pub_ids
    assert "2045" in pub_ids

    # Checkout with unmapped 'S7' must fail BEFORE creating order/VietQR
    bad_resp = client.post(
        "/api/mxh/order",
        json={
            "privacy_consent": True,
            "service_id": "S7",
            "link": "https://www.tiktok.com/@user/video/1234567890",
            "quantity": 1000,
            "zalo": "0912345678",
        },
        headers={"Origin": "http://localhost"},
    )
    assert bad_resp.status_code == 400
    assert bad_resp.get_json()["success"] is False


def test_tangtim_process_order_rejects_non_numeric_service_id(monkeypatch):
    import services.partners as partners_svc

    monkeypatch.setattr(
        partners_svc.config_manager,
        "load_config",
        lambda: {"tangtim": {"enabled": True, "api_url": "https://tangtim.vn/api/v2", "api_key": "k_test"}},
    )
    called = []
    monkeypatch.setattr(partners_svc, "pooled_post", lambda *a, **kw: called.append(1))

    ok, msg = partners_svc.tangtim_process_order({
        "order_id": "TTK97DI0",
        "package_id": "S7",
        "link": "https://www.tiktok.com/@user/video/123",
        "quantity": 1000,
    })
    assert ok is False
    assert "Service ID" in msg
    assert called == []


def test_admin_push_order_override_service_id_rescues_invalid_service_order(monkeypatch):
    import app as app_mod
    import models
    import services.partners as partners_svc

    oid = "TTK97DI0_TEST"
    db = models.SessionLocal()
    try:
        old = db.get(models.Order, oid)
        if old:
            db.delete(old)
            db.commit()
        db.add(models.Order(
            order_id=oid,
            service_type="mxh",
            package_id="S7",
            package_name="Tim TikTok (1,000)",
            amount=31000,
            status="FAILED",
            paid_at=models.now_gmt7(),
            partner_status="FAILED",
            link="https://www.tiktok.com/@user/video/123456",
            quantity=1000,
            zalo="0912345678",
            token="tok_test_ttk97di0",
            extra_data=json.dumps({"tangtim_error": "Invalid service !", "error_msg": "Invalid service !"}),
        ))
        db.commit()
    finally:
        db.close()

    sent_payloads = []

    def fake_mxh_request(method, url, **kwargs):
        sent_payloads.append(dict(kwargs.get("data") or {}))
        return {
            "ok": True,
            "response": type("R", (), {"status_code": 200})(),
            "data": {"order": 889900},
            "error": "",
        }

    test_cfg = {"tangtim": {"enabled": True, "api_url": "https://tangtim.vn/api/v2", "api_key": "k_test"}}
    monkeypatch.setattr(partners_svc.config_manager, "load_config", lambda: test_cfg)
    monkeypatch.setattr(app_mod, "load_config", lambda: test_cfg)
    monkeypatch.setattr("services.partner_http.mxh_partner_request", fake_mxh_request)

    client = app_mod.app.test_client()
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = 9999999999

    try:
        # 1. Invalid override_service_id must be rejected with 400
        bad = client.post(
            "/api/admin/order/push",
            json={"order_id": oid, "override_service_id": "S7"},
            headers={"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"},
        )
        assert bad.status_code == 400
        assert bad.get_json()["ok"] is False

        # 2. Valid numeric override_service_id updates order and dispatches to tangtim.vn
        good = client.post(
            "/api/admin/order/push",
            json={"order_id": oid, "override_service_id": "2045"},
            headers={"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"},
        )
        assert good.status_code == 200
        assert good.get_json()["ok"] is True
        assert len(sent_payloads) == 1
        assert sent_payloads[0]["action"] == "add"
        assert sent_payloads[0]["service"] == "2045"

        db = models.SessionLocal()
        try:
            saved = db.get(models.Order, oid)
            assert saved is not None
            assert saved.status == "PROCESSING"
            assert saved.package_id == "2045"
            assert saved.get_extra("tangtim_service_id") == 2045
            assert saved.get_extra("previous_package_id") == "S7"
            assert saved.get_extra("tangtim_error") is None
        finally:
            db.close()
    finally:
        db = models.SessionLocal()
        try:
            row = db.get(models.Order, oid)
            if row:
                db.delete(row)
                db.commit()
        finally:
            db.close()
