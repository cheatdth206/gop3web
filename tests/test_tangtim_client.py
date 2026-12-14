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
