"""Regressions for independent QA report #010, #011, #015 and #016.

The caller must run this suite with a disposable database and network guard.
Every referral record call is stubbed; tests never contact the payment provider.
"""
from __future__ import annotations
import json
from pathlib import Path
from unittest.mock import Mock
import pytest
import app as app_mod

@pytest.mark.parametrize("path", ["/", "/home", "/privacy", "/blog"])
@pytest.mark.parametrize("query", ["ref", "ref_code"])
def test_referral_landing_bypasses_all_cache_and_preserves_first_touch(monkeypatch, path, query):
    track = Mock(return_value=True)
    monkeypatch.setattr("services.affiliate_v2.record_ctv_click", track)
    with app_mod.app.test_client() as client:
        headers = {"X-Forwarded-For": "203.0.113.45"}
        res = client.get(f"{path}?{query}=QA2026", base_url="https://localhost", headers=headers)
        assert res.status_code == 200
        assert "no-store" in res.headers["Cache-Control"]
        assert "public" not in res.headers["Cache-Control"]
        assert res.headers["Vercel-CDN-Cache-Control"] == "no-store"
        cookie = next(v for v in res.headers.getlist("Set-Cookie") if v.startswith("dth_ref="))
        assert "dth_ref=QA2026" in cookie
        assert "SameSite=Lax" in cookie and "Secure" in cookie
        assert "Partitioned" not in cookie
        track.assert_called_once_with("QA2026", client_ip="127.0.0.1")
        res2 = client.get(f"{path}?{query}=QAOTHER", base_url="https://localhost")
        assert "no-store" in res2.headers["Cache-Control"]
        assert not any(v.startswith("dth_ref=") for v in res2.headers.getlist("Set-Cookie"))
        assert client.get_cookie("dth_ref").value == "QA2026"
        res3 = client.get(path, base_url="https://localhost")
        assert "public" in res3.headers.get("Cache-Control", ""), path
        assert "Set-Cookie" not in res3.headers

@pytest.mark.parametrize("query", ["ref", "ref_code"])
def test_malformed_ref_never_tracks_or_caches(monkeypatch, query):
    track = Mock()
    monkeypatch.setattr("services.affiliate_v2.record_ctv_click", track)
    with app_mod.app.test_client() as client:
        for code in ("", "%3Cscript%3E", "x"*17):
            res = client.get(f"/?{query}={code}")
            assert "no-store" in res.headers["Cache-Control"]
            assert not res.headers.getlist("Set-Cookie")
        track.assert_not_called()

def test_home_edge_rule_excludes_both_ref_params():
    settings = json.loads((Path(__file__).resolve().parents[1]/"vercel.json").read_text())
    home = next(rule for rule in settings["headers"] if rule["source"] == "/")
    assert {"ref", "ref_code"} <= {v["key"] for v in home["missing"] if v["type"] == "query"}
    sw = (Path(__file__).resolve().parents[1]/"static/sw.js").read_text()
    bypass_line = next(line for line in sw.splitlines() if line.startswith("const BYPASS_QUERY_KEYS"))
    assert "'ref'" in bypass_line and "'ref_code'" in bypass_line

@pytest.mark.parametrize(("route", "api", "flag"), [
    ("/viet-caption-ai", "/api/ai/caption", "FEATURE_AI_SALES_CAPTION_TOOL"),
    ("/kich-ban-video-15s", "/api/ai/video-script-15s", "FEATURE_AI_VIDEO_SCRIPT_15S"),
    ("/dat-ten-kenh-ai", "/api/ai/channel-naming", "FEATURE_AI_CHANNEL_NAMING_TOOL"),
    ("/phan-tich-link", "/api/ai/analyze-link", "FEATURE_AI_LINK_BUFF_ANALYZER"),
    ("/goi-y-combo", "/api/ai/combo-builder", "FEATURE_AI_BUDGET_COMBO_BUILDER"),
    ("/goi-y-comment", "/api/ai/comment-suggestions", "FEATURE_AI_TRENDING_COMMENT_SUGGESTER"),
])
def test_ai_page_and_api_feature_availability(monkeypatch, route, api, flag):
    with app_mod.app.test_client() as client:
        monkeypatch.setenv(flag, "false")
        page = client.get(route)
        assert page.status_code == 404
        assert "đang tạm ngưng" in page.get_data(as_text=True)
        assert "<form" not in page.get_data(as_text=True)
        assert "no-store" in page.headers["Cache-Control"]
        assert client.post(api,json={}).status_code == 404
        monkeypatch.setenv(flag, "true")
        page = client.get(route)
        assert page.status_code == 200
        assert "<form" in page.get_data(as_text=True)
        # Empty payload should hit input validation rather than gate; no provider call.
        assert client.post(api,json={}).status_code in (400, 422)

def test_robots_rules_and_cache():
    with app_mod.app.test_client() as client:
        for route in ("/robots.txt", "/static/robots.txt"):
            res = client.get(route)
            assert res.status_code == 200
            for name in ("/admin", "/api/", "/pay/", "/gift/", "/gop-quy/", "/don/", "/xac-nhan-don/"):
                assert f"Disallow: {name}" in res.get_data(as_text=True)
            assert res.headers["Cache-Control"] == "public, max-age=3600"
    settings = json.loads((Path(__file__).resolve().parents[1]/"vercel.json").read_text())
    for path in ("/robots.txt", "/static/robots.txt"):
        rule = next(r for r in settings["headers"] if r["source"] == path)
        assert {"key": "Cache-Control", "value": "public, max-age=3600"} in rule["headers"]

@pytest.mark.parametrize(("state", "active"), [("expired",False),("scheduled",False),("active",True),("disabled",False)])
def test_normalize_sale_with_matching_status_on_fresh_and_cache(monkeypatch, state, active):
    import time
    now = time.time()
    windows = {"expired": (now-60, now-30), "scheduled": (now+30, now+60), "active": (now-30, now+30), "disabled": (now-30, now+30)}
    start, end = windows[state]
    original = {"enabled":state!="disabled","discount_percent":30,"start_time":start,"end_time":end}
    # Keep all other fixture config present (services expect complete defaults).
    cfg = dict(app_mod.load_config(), sale_campaign=original.copy())
    fake_load = lambda: cfg
    monkeypatch.setattr(app_mod, "load_config", fake_load)
    monkeypatch.setattr(app_mod, "_ORIGINAL_LOAD_CONFIG", fake_load)
    app_mod.invalidate_runtime_caches()
    try:
        with app_mod.app.test_client() as client:
            for path in ("/api/public/config?fresh=1","/api/public/config","/api/public/config"):
                response = client.get(path)
                assert response.status_code == 200
                payload = response.get_json()
                assert payload["is_sale"] is active
                assert payload["sale_campaign"]["enabled"] is active
                assert payload["sale_discount"] == (30 if active else 0)
                assert cfg["sale_campaign"] == original
            # Simulate a window transition while a warmed RAM entry still exists.
            cfg["sale_campaign"]["end_time"] = now-1
            sale = client.get("/api/public/config").get_json()
            assert sale["is_sale"] is False and sale["sale_campaign"]["enabled"] is False
            assert sale["sale_discount"] == 0
    finally:
        app_mod.invalidate_runtime_caches()
