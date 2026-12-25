import json
from pathlib import Path
import re

import pytest

import app as app_module
from services.cache_headers import apply_edge_cache


ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client():
    app_module.app.config["TESTING"] = True
    app_module.invalidate_runtime_caches()
    with app_module.app.test_client() as test_client:
        yield test_client


def test_vercelignore_and_requirements_lean_runtime():
    vercelignore = (ROOT / ".vercelignore").read_text(encoding="utf-8")
    for pattern in (
        "tests/",
        "test_*.py",
        "*_test.py",
        ".pytest_cache/",
        "__pycache__/",
        ".graphify/",
        ".agent-hq/",
        "scripts/",
        "docs/",
        "*.md",
        "*.db",
        "*.sqlite*",
        "*.log",
        "*.bak",
        "*.tmp",
        "p17*",
        "desktop_*",
        "ipad_*",
        "services/git_checkpoint.py",
        "swarm_spider_radar.py",
    ):
        assert pattern in vercelignore, f"Missing {pattern} in .vercelignore"

    reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    # Pillow==10.4.0 is pinned for KPI card PNG; gunicorn is excluded for lean Vercel serverless builds.
    assert "pillow==10.4.0" in reqs
    for forbidden_pkg in ("pytest", "playwright", "coverage", "black", "flake8", "aiogram", "fastapi", "uvicorn", "python-dotenv", "gunicorn"):
        assert forbidden_pkg not in reqs, f"Forbidden/dev package {forbidden_pkg} must not be in requirements.txt"
    assert (ROOT / "requirements-dev.txt").exists()


def test_vercel_json_hobby_memory_duration_and_static_headers():
    cfg = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert cfg.get("regions") == ["sin1"]
    fn_cfg = cfg["functions"]["api/index.py"]
    assert fn_cfg["memory"] == 512
    assert fn_cfg["maxDuration"] == 15
    assert len(fn_cfg.get("excludeFiles", "")) <= 256

    headers_map = {
        rule["source"]: {h["key"].lower(): h["value"] for h in rule.get("headers", [])}
        for rule in cfg.get("headers", [])
    }
    for static_src in (
        "/static/(.*)",
        "/(favicon.ico|favicon.png|favicon.svg|apple-touch-icon.png|manifest.json)",
    ):
        assert static_src in headers_map, f"Missing {static_src} static header rule"
        cc = headers_map[static_src]["cache-control"]
        assert "max-age=31536000" in cc and "immutable" in cc, static_src
    # robots.txt has no version in its URL, so crawlers must pick up edits within the hour.
    robots_cc = headers_map["/robots.txt"]["cache-control"]
    assert "public" in robots_cc and "max-age=3600" in robots_cc and "immutable" not in robots_cc

    home_feed_rule = "/api/(public/home-feed|public/exchange-rate|public/verified-reviews|public/feature-flags|tools/trending-hashtags|services)"
    assert home_feed_rule in headers_map
    assert "s-maxage=120" in headers_map[home_feed_rule]["cache-control"]


def test_apply_edge_cache_helper_and_home_feed_endpoint(client):
    with app_module.app.test_request_context("/api/public/home-feed"):
        resp = app_module.app.make_response(("ok", 200))
        resp.headers["Vary"] = "Cookie"
        resp.headers["Set-Cookie"] = "session=secret; Path=/"
        apply_edge_cache(resp, s_maxage=120, swr=600)
        cc = resp.headers["Cache-Control"]
        assert "public" in cc and "max-age=30" in cc and "s-maxage=120" in cc and "stale-while-revalidate=600" in cc
        assert "Vary" not in resp.headers
        assert "Set-Cookie" not in resp.headers

    res = client.get("/api/public/home-feed")
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["ok"] is True and payload["success"] is True
    assert "recent_history" in payload and "items" in payload["recent_history"]
    assert "trending_packages" in payload
    assert "bundles" in payload
    cc_feed = res.headers.get("Cache-Control", "")
    assert "public" in cc_feed and "s-maxage=120" in cc_feed and "stale-while-revalidate=600" in cc_feed
    assert "Set-Cookie" not in res.headers
    assert "Vary" not in res.headers

    res_fresh = client.get("/api/public/home-feed?fresh=1")
    assert res_fresh.status_code == 200
    assert "no-store" in res_fresh.headers.get("Cache-Control", "")


def test_public_edge_cache_and_sensitive_private_routes(client):
    for path in (
        "/",
        "/api/public/trending-packages",
        "/api/public/bundles",
        "/api/public/recent-history",
        "/api/public/services",
        "/blog",
        "/danh-gia",
        "/sitemap.xml",
        "/llms.txt",
    ):
        res = client.get(path)
        assert res.status_code == 200, path
        cc = res.headers.get("Cache-Control", "")
        if path == "/api/public/services":
            assert "public" in cc and "max-age=10" in cc and "s-maxage=25" in cc and "stale-while-revalidate=45" in cc, (path, cc)
        else:
            assert "public" in cc and "s-maxage=120" in cc and "stale-while-revalidate=600" in cc, (path, cc)
        assert "Set-Cookie" not in res.headers, path
        assert "Vary" not in res.headers, path

    for priv_path in (
        "/admin",
        "/api/admin/orders",
        "/api/orders/DTH999999/status",
        "/api/vip/check?phone=0912345678",
        "/pay/nonexistent",
        "/gift/nonexistent",
        "/gop-quy/nonexistent",
    ):
        res = client.get(priv_path)
        cc = res.headers.get("Cache-Control", "")
        assert "private" in cc and "no-store" in cc, (priv_path, cc)


def test_frontend_anti_duplicate_and_polling_guards():
    app_js = (ROOT / "static/js/app.js").read_text(encoding="utf-8")
    trending_js = (ROOT / "static/js/trending_packages.js").read_text(encoding="utf-8")
    admin_dash_js = (ROOT / "static/js/admin/dashboard.js").read_text(encoding="utf-8")
    vip_tools_js = (ROOT / "static/js/viral_vip_tools.js").read_text(encoding="utf-8")
    pay_for_me_js = (ROOT / "static/js/pay_for_me.js").read_text(encoding="utf-8")
    gift_3d_js = (ROOT / "static/js/gift_3d_card.js").read_text(encoding="utf-8")

    # Zero cache-busters on public APIs
    for js_text in (app_js, trending_js):
        assert not re.search(r"/api/public/[^\"'`\n]*[?&](?:t|_)=\$\{Date\.now", js_text)
        assert not re.search(r"/api/order/sync-progress/[^\"'`\n]*[?&]t=", js_text)

    # Single-session visit beacon lock, 600ms debounce + 5-min VIP sessionStorage cache, and unified home-feed
    assert "dth_visit_sent_session" in app_js
    assert "dth_vip_check_v1_" in app_js
    assert "600" in app_js
    assert "fetchHomeFeed" in app_js and "/api/public/home-feed" in trending_js
    assert "dth_home_feed_v1" in trending_js

    # Visibility & idle guards on polling intervals
    assert "document.hidden" in app_js
    assert "UNMATCHED_LIVE_INTERVAL_MS = 45000" in admin_dash_js
    assert "UNMATCHED_IDLE_PAUSE_MS = 300000" in admin_dash_js
    assert "document.hidden" in admin_dash_js
    assert "document.hidden" in vip_tools_js and "45000" in vip_tools_js
    assert "document.hidden" in pay_for_me_js
    assert "document.hidden" in gift_3d_js
