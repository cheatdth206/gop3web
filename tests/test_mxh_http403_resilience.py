"""Regression suite for MXH (TangTim / SMM Panel v2) HTTP 403 diagnosis,
URL/redirect normalization, browser headers, form-urlencoded payload,
Cloudflare TLS fallback, optional MXH_PROXY_URL, and Admin test-connection endpoint.
"""

from __future__ import annotations

import json
import logging
import secrets
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod  # noqa: E402
import models  # noqa: E402
import services.fulfillment as fulfillment_svc  # noqa: E402
import services.http_pool as http_pool  # noqa: E402
import services.partner_http as partner_http  # noqa: E402
import services.partners as partners_svc  # noqa: E402
import services.telegram_bot as tg_bot  # noqa: E402


class _FakeResp:
    def __init__(self, status_code=200, text="", json_data=None, headers=None, url="https://tangtim.vn/api/v2"):
        self.status_code = status_code
        self.text = text
        self._json_data = json_data
        self.headers = dict(headers or {})
        if "Content-Type" not in self.headers and "content-type" not in self.headers:
            self.headers["Content-Type"] = "text/html; charset=utf-8" if "<html" in (text or "").lower() else "application/json"
        self.content = (text or "").encode("utf-8")
        self.url = url
        self.ok = 200 <= int(status_code) < 300

    def json(self):
        if self._json_data is not None:
            return self._json_data
        return json.loads(self.text)

    def close(self):
        pass


def _cleanup_order(oid: str):
    db = models.SessionLocal()
    try:
        o = db.get(models.Order, oid)
        if o:
            db.delete(o)
            db.commit()
    finally:
        db.close()


def test_normalize_mxh_api_url_and_admin_config_normalization(monkeypatch):
    assert partner_http.normalize_mxh_api_url("  https://tangtim.vn/api/v2/ \n") == "https://tangtim.vn/api/v2"
    assert partner_http.normalize_mxh_api_url("http://tangtim.vn/api/v2/") == "https://tangtim.vn/api/v2"
    assert partner_http.normalize_mxh_api_url("tangtim.vn/api/v2") == "https://tangtim.vn/api/v2"
    assert partner_http.normalize_mxh_api_url("https://tangtim.vn") == "https://tangtim.vn/api/v2"
    assert partner_http.normalize_mxh_api_url("https://tangtim.vn/") == "https://tangtim.vn/api/v2"
    assert partner_http.normalize_mxh_api_url("https://tangtim.vn/api") == "https://tangtim.vn/api/v2"
    assert partner_http.normalize_mxh_api_url("") == "https://tangtim.vn/api/v2"

    saved_cfg = {}
    base_cfg = {"tangtim": {"enabled": True, "api_url": "https://tangtim.vn/api/v2", "api_key": "old_key"}}
    monkeypatch.setattr(app_mod, "load_config", lambda: json.loads(json.dumps(base_cfg)))
    monkeypatch.setattr(app_mod, "save_config", lambda c, **kw: saved_cfg.update(c) or True)

    client = app_mod.app.test_client()
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = 9999999999

    resp = client.post(
        "/api/admin/mxh/config",
        json={"tangtim": {"api_url": "http://tangtim.vn/api/", "api_key": "  clean_key_123 \n"}},
        headers={"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"},
    )
    assert resp.status_code == 200
    assert saved_cfg["tangtim"]["api_url"] == "https://tangtim.vn/api/v2"
    assert saved_cfg["tangtim"]["api_key"] == "clean_key_123"


def test_http_pool_preserve_post_redirects_and_chrome_session_ua(monkeypatch):
    assert "python-requests" not in http_pool._SESSION.headers.get("User-Agent", "").lower()
    assert "Chrome/" in http_pool._SESSION.headers.get("User-Agent", "")

    calls = []

    def fake_session_request(method, url, **kwargs):
        calls.append((method, url, dict(kwargs)))
        if len(calls) == 1:
            return _FakeResp(
                status_code=301,
                text="",
                headers={"Location": "https://panel.example.com/api/v2"},
                url=url,
            )
        return _FakeResp(
            status_code=200,
            text='{"order": 555}',
            json_data={"order": 555},
            url=url,
        )

    monkeypatch.setattr(http_pool, "validate_outbound_url", lambda u, resolve_dns=True: u)
    monkeypatch.setattr(http_pool._SESSION, "request", fake_session_request)

    resp = http_pool.pooled_request(
        "POST",
        "http://panel.example.com/api/v2",
        data={"key": "abc", "action": "add"},
        headers=partner_http.build_partner_headers(form_encoded=True),
        preserve_post_redirects=True,
    )
    assert resp.status_code == 200
    assert len(calls) == 2
    assert calls[1][0] == "POST"
    assert calls[1][1] == "https://panel.example.com/api/v2"
    assert calls[1][2]["data"] == {"key": "abc", "action": "add"}


def test_mxh_403_cloudflare_vs_403_forbidden_vs_502_vs_valid_json(monkeypatch):
    models.init_db()
    secret_key = "SECRET_TT_403_DIAG_KEY"
    oid = f"TT403{secrets.token_hex(3).upper()}"
    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="mxh",
                package_id="3234",
                package_name="Tim TikTok 403 Test",
                link="https://www.tiktok.com/@demo/video/987654321",
                quantity=1000,
                amount=15000,
                status="PAID",
                partner_status="WAITING",
                token=f"tok_{oid.lower()}",
                created_at=models.now_gmt7(),
                paid_at=models.now_gmt7(),
            )
        )
        db.commit()
    finally:
        db.close()

    cfg_ok = {
        "tangtim": {
            "enabled": True,
            "api_url": "http://tangtim.vn/api/v2/",
            "api_key": f"  {secret_key}  ",
        }
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: cfg_ok)
    monkeypatch.setattr(app_mod.config_manager, "load_config", lambda: cfg_ok)
    monkeypatch.setattr(partners_svc.config_manager, "load_config", lambda: cfg_ok)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    captured_calls = []

    try:
        # 1. HTTP 403 Cloudflare JS Challenge HTML
        def cf_403_post(url, **kw):
            captured_calls.append((url, kw))
            return _FakeResp(
                status_code=403,
                text=(
                    f"<!DOCTYPE html><html><head><title>Just a moment... {secret_key}</title></head>"
                    "<body>Checking your browser before accessing...</body></html>"
                ),
                headers={"Content-Type": "text/html; charset=UTF-8", "Server": "cloudflare", "cf-mitigated": "challenge"},
            )

        monkeypatch.setattr(app_mod.requests, "post", cf_403_post)
        monkeypatch.setattr(partners_svc.requests, "post", cf_403_post)

        for fn in (app_mod.tangtim_process_order, partners_svc.tangtim_process_order):
            ok, msg = fn({
                "order_id": oid,
                "service_type": "mxh",
                "package_id": "3234",
                "link": "https://www.tiktok.com/@demo/video/987654321",
                "quantity": 1000,
            })
            assert ok is False
            assert "HTTP 403" in msg
            assert "Cloudflare/WAF" in msg
            assert "Just a moment..." in msg
            assert "bảo trì" not in msg.lower()
            assert secret_key not in msg

        # Verify exact SMM Panel v2 POST payload & browser headers
        sent_url, sent_kw = captured_calls[0]
        assert sent_url == "https://tangtim.vn/api/v2"
        assert "json" not in sent_kw
        assert sent_kw["data"] == {
            "key": secret_key,
            "action": "add",
            "service": "3234",
            "link": "https://www.tiktok.com/@demo/video/987654321",
            "quantity": "1000",
        }
        hdrs = sent_kw["headers"]
        assert "Chrome/" in hdrs["User-Agent"]
        assert "python-requests" not in hdrs["User-Agent"].lower()
        assert hdrs["Accept"] == "application/json, text/plain, */*"
        assert hdrs["Accept-Language"] == "vi-VN,vi;q=0.9,en-US;q=0.8"
        assert hdrs["Content-Type"].startswith("application/x-www-form-urlencoded")

        # Fulfillment wrapper keeps PAID status on 403 WAF failure (never downgrades paid order to FAILED)
        res_fulfill = fulfillment_svc.fulfill_single_order(oid, force=True, notify_fail=False)
        assert res_fulfill["ok"] is False
        assert res_fulfill["status"] == "PAID"
        assert res_fulfill["partner_status"] == "FAILED"
        assert "HTTP 403" in res_fulfill["error"]

        # 2. HTTP 403 generic Forbidden HTML -> NOT maintenance
        monkeypatch.setattr(
            app_mod.requests,
            "post",
            lambda url, **kw: _FakeResp(
                status_code=403,
                text="<html><head><title>403 Forbidden</title></head><body><h1>403 Forbidden</h1><p>nginx</p></body></html>",
                headers={"Content-Type": "text/html"},
            ),
        )
        ok_f, msg_f = app_mod.tangtim_process_order({
            "order_id": oid,
            "service_type": "mxh",
            "package_id": "3234",
            "link": "https://www.tiktok.com/@demo/video/987654321",
            "quantity": 1000,
        })
        assert ok_f is False
        assert "HTTP 403" in msg_f
        assert "403 Forbidden" in msg_f
        assert "bảo trì" not in msg_f.lower()

        # 3. HTTP 502 Bad Gateway -> maintenance/server error with title
        monkeypatch.setattr(
            app_mod.requests,
            "post",
            lambda url, **kw: _FakeResp(
                status_code=502,
                text="<html><head><title>502 Bad Gateway</title></head><body>502 Bad Gateway</body></html>",
                headers={"Content-Type": "text/html"},
            ),
        )
        ok_502, msg_502 = app_mod.tangtim_process_order({
            "order_id": oid,
            "service_type": "mxh",
            "package_id": "3234",
            "link": "https://www.tiktok.com/@demo/video/987654321",
            "quantity": 1000,
        })
        assert ok_502 is False
        assert "HTTP 502" in msg_502
        assert "502 Bad Gateway" in msg_502
        assert "bảo trì" in msg_502.lower()

        # 4. Valid JSON {"order": 991122} -> succeeds & sets PROCESSING
        monkeypatch.setattr(
            app_mod.requests,
            "post",
            lambda url, **kw: _FakeResp(
                status_code=200,
                text='{"order": 991122}',
                json_data={"order": 991122},
                headers={"Content-Type": "application/json"},
            ),
        )
        ok_good, res_good = app_mod.tangtim_process_order({
            "order_id": oid,
            "service_type": "mxh",
            "package_id": "3234",
            "link": "https://www.tiktok.com/@demo/video/987654321",
            "quantity": 1000,
        })
        assert ok_good is True
        assert res_good["order"] == 991122
    finally:
        _cleanup_order(oid)


def test_mxh_cloudflare_tls_fallback_and_optional_proxy_redaction(monkeypatch, caplog):
    secret_key = "KEY_FALLBACK_PROXY_777"
    proxy_url = "http://proxy_usr:proxy_secret_pw@203.0.113.88:8080"
    monkeypatch.setenv("MXH_PROXY_URL", proxy_url)

    primary_calls = []
    fallback_calls = []

    def primary_403(url, **kw):
        primary_calls.append((url, kw))
        return _FakeResp(
            status_code=403,
            text="<html><head><title>Just a moment...</title></head><body>Cloudflare</body></html>",
            headers={"Content-Type": "text/html", "Server": "cloudflare", "cf-mitigated": "challenge"},
        )

    def fake_cf_fallback(method, url, **kw):
        fallback_calls.append((method, url, kw))
        return (
            _FakeResp(
                status_code=200,
                text='{"balance": "3.50", "currency": "USD"}',
                json_data={"balance": "3.50", "currency": "USD"},
                headers={"Content-Type": "application/json"},
            ),
            "curl_cffi:chrome",
        )

    monkeypatch.setattr(app_mod.requests, "post", primary_403)
    monkeypatch.setattr(partner_http, "_cf_tls_fallback_request", fake_cf_fallback)

    with caplog.at_level(logging.WARNING):
        diag = partner_http.diagnose_mxh_connection(
            api_url="https://tangtim.vn/api/v2",
            api_key=secret_key,
            action="balance",
            requests_mod=app_mod.requests,
        )

    assert diag["ok"] is True
    assert diag["status_code"] == 200
    assert diag["transport"] == "curl_cffi:chrome"
    assert diag["via_proxy"] is True
    assert diag["balance_usd"] == 3.5
    assert len(primary_calls) == 1
    assert primary_calls[0][1]["proxies"] == {"http": proxy_url, "https": proxy_url}
    assert len(fallback_calls) == 1
    assert fallback_calls[0][2]["proxy_url"] == proxy_url
    assert "proxy_secret_pw" not in json.dumps(diag)
    assert "proxy_secret_pw" not in caplog.text
    assert secret_key not in json.dumps(diag)

    # Without MXH_PROXY_URL -> still works cleanly with via_proxy=False and no proxies kwarg
    monkeypatch.delenv("MXH_PROXY_URL", raising=False)
    primary_calls.clear()
    diag_noproxy = partner_http.diagnose_mxh_connection(
        api_url="https://tangtim.vn/api/v2",
        api_key=secret_key,
        action="balance",
        requests_mod=app_mod.requests,
    )
    assert diag_noproxy["ok"] is True
    assert diag_noproxy["via_proxy"] is False
    assert "proxies" not in primary_calls[0][1]


def test_admin_test_mxh_connection_endpoint_and_ui_wiring(monkeypatch):
    pub = app_mod.app.test_client()
    assert pub.post("/api/admin/mxh/test-connection", json={}).status_code == 401

    secret_key = "ADMIN_DIAG_SECRET_999"
    cfg_ok = {
        "tangtim": {
            "enabled": True,
            "api_url": "https://tangtim.vn/api/v2",
            "api_key": secret_key,
            "usd_rate": 25500,
        }
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: json.loads(json.dumps(cfg_ok)))
    monkeypatch.setattr(app_mod, "save_config", lambda *a, **kw: True)

    adm = app_mod.app.test_client()
    with adm.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = 9999999999

    hdr = {"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"}

    # 1. Cloudflare 403 returns diagnostic status_code=403 & <title> without leaking key or saying maintenance
    monkeypatch.setattr(
        app_mod.requests,
        "post",
        lambda url, **kw: _FakeResp(
            status_code=403,
            text="<html><head><title>Just a moment...</title></head><body>CF Challenge</body></html>",
            headers={"Content-Type": "text/html", "Server": "cloudflare", "cf-mitigated": "challenge"},
        ),
    )
    r_cf = adm.post("/api/admin/mxh/test-connection", json={"action": "balance"}, headers=hdr)
    assert r_cf.status_code == 200
    d_cf = r_cf.get_json()
    assert d_cf["ok"] is False
    assert d_cf["status_code"] == 403
    assert d_cf["title"] == "Just a moment..."
    assert d_cf["cf_mitigated"] == "challenge"
    assert d_cf["action_tested"] == "balance"
    assert "bảo trì" not in d_cf["msg"].lower()
    assert secret_key not in json.dumps(d_cf)

    # 2. Valid JSON balance returns ok=True, balance_usd, status_code=200
    seen_actions = []

    def ok_bal_post(url, **kw):
        seen_actions.append(kw["data"]["action"])
        return _FakeResp(
            status_code=200,
            text='{"balance": "4.20", "currency": "USD"}',
            json_data={"balance": "4.20", "currency": "USD"},
            headers={"Content-Type": "application/json"},
        )

    monkeypatch.setattr(app_mod.requests, "post", ok_bal_post)
    r_ok = adm.post("/api/admin/mxh/test-connection", json={"action": "add"}, headers=hdr)
    assert r_ok.status_code == 200
    d_ok = r_ok.get_json()
    assert d_ok["ok"] is True
    assert d_ok["status_code"] == 200
    assert d_ok["balance_usd"] == 4.2
    # Must NEVER allow action="add" in diagnostic test endpoint
    assert seen_actions == ["balance"]

    # 3. Admin UI template + JS wiring present
    mxh_html = (ROOT_DIR / "templates" / "admin" / "mxh.html").read_text(encoding="utf-8")
    mxh_js = (ROOT_DIR / "static" / "js" / "admin" / "mxh.js").read_text(encoding="utf-8")
    assert 'id="btnTestMxhConn"' in mxh_html
    assert 'id="mxhConnDiagResult"' in mxh_html
    assert "/api/admin/mxh/test-connection" in mxh_js
    assert "btnTestMxhConn" in mxh_js
