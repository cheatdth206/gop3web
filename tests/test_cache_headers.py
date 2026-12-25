import json
import re
from pathlib import Path

from flask import Response

import app as app_mod
from app import app
from services.cache_headers import (
    PRIVATE_NO_STORE_VALUE,
    is_sensitive_private_path,
    set_edge_cache,
    set_no_store,
)


STATIC_IMMUTABLE = "public, max-age=31536000, immutable"
NO_STORE = "no-cache, no-store, must-revalidate"


def test_homepage_versions_static_ui_assets():
    client = app.test_client()
    html = client.get("/").get_data(as_text=True)
    css_version = re.search(r'href="/static/css/home_base\.bundle\.css\?v=([^"]+)"', html)
    js_version = re.search(r'src="/static/js/app\.js\?v=([^"]+)"', html)

    assert css_version is not None
    assert js_version is not None
    assert css_version.group(1) == js_version.group(1) == app_mod.ASSET_VER
    assert app_mod.ASSET_VER and len(app_mod.ASSET_VER) >= 6

    status_html = client.get("/status").get_data(as_text=True)
    status_theme = re.search(r'src="/static/js/theme\.js\?v=([^"]+)"', status_html)
    assert status_theme is not None
    assert status_theme.group(1) == app_mod.ASSET_VER


def test_public_pages_have_complete_open_graph_metadata():
    client = app.test_client()
    required = {"og:type", "og:site_name", "og:title", "og:description", "og:image", "og:url"}
    paths = (
        "/status",
        "/privacy",
        "/terms",
        "/refund-policy",
        "/tao-bio-mien-phi",
        "/tao-ten-ki-tu-dac-biet-lien-quan",
        "/pk-do-hot-lien-quan",
        "/hashtag-xu-huong",
        "/tao-gop-quy",
        "/tao-khung-avatar",
        "/mod-aov",
    )

    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, path
        tags = dict(re.findall(
            r'<meta\s+property="([^"]+)"\s+content="([^"]*)"',
            response.get_data(as_text=True),
        ))
        assert required.issubset(tags), path
        assert all(tags[key].strip() for key in required), path


def test_hotlike_page_accepts_custom_quantity_from_2000():
    html = app.test_client().get("/").get_data(as_text=True)

    assert 'id="hotLikeQuantity"' in html
    assert 'type="number"' in html
    assert 'min="2000"' in html
    assert 'value="2000"' in html
    assert "Chọn gói hot (like)" not in html
    assert 'id="hotLikePackages"' not in html


def test_static_assets_are_cached_and_apis_are_no_store():
    client = app.test_client()

    # Static assets served with long-term immutable cache
    for path in (
        "/static/css/style.css",
        "/static/js/app.js",
        "/static/js/theme.js",
    ):
        with client.get(path) as response:
            assert response.headers["Cache-Control"] == STATIC_IMMUTABLE, path

    # Homepage `/` uses 120s Vercel Edge Cache with 0 Vary / 0 Set-Cookie; `?fresh=1` bypasses with no-store
    with client.get("/") as response:
        cc_home = response.headers["Cache-Control"]
        assert "public" in cc_home and "s-maxage=120" in cc_home and "stale-while-revalidate=600" in cc_home
        assert "Vary" not in response.headers
        assert "Set-Cookie" not in response.headers
    with client.get("/?fresh=1") as response:
        assert "no-store" in response.headers["Cache-Control"]

    # Private & transactional pages/APIs must NEVER be publicly cached
    for path in (
        "/admin",
        "/pay/nonexistent-token",
        "/gift/nonexistent-token",
        "/api/payment/check/XYZ",
        "/api/cron",
    ):
        with client.get(path) as response:
            cc_priv = response.headers.get("Cache-Control", "")
            assert "no-cache" in cc_priv, path
            assert "no-store" in cc_priv, path
            assert "private" in cc_priv, path

    # Public read endpoints allow Vercel Edge CDN caching with zero Vary / Set-Cookie
    _catalog_edge_paths = {
        "/api/packages",
        "/api/public/services",
        "/api/chungsuc/packages",
        "/api/mxh/services",
        "/api/premium/services",
    }
    for path in (
        "/api/packages",
        "/api/public/home-feed",
        "/api/public/recent-history",
        "/api/public/trending-packages",
        "/api/public/bundles",
        "/api/public/services",
        "/api/public/config",
        "/api/public/leaderboard",
        "/api/announcement",
        "/api/chungsuc/packages",
        "/api/mxh/services",
        "/api/premium/services",
    ):
        with client.get(path) as response:
            cc = response.headers["Cache-Control"]
            if path == "/api/public/leaderboard":
                assert "public" in cc and "max-age=5" in cc and "s-maxage=15" in cc and "stale-while-revalidate=30" in cc, (path, cc)
            elif path in _catalog_edge_paths:
                assert "public" in cc and "max-age=10" in cc and "s-maxage=25" in cc and "stale-while-revalidate=45" in cc, (path, cc)
            else:
                assert "public" in cc and "max-age=30" in cc and "s-maxage=120" in cc and "stale-while-revalidate=600" in cc, (path, cc)
            assert "Vary" not in response.headers, path
            assert "Set-Cookie" not in response.headers, path

    # Private / dynamic routes must stay strict private no-store
    for priv_path in ("/api/vip/check?phone=0912345678", "/gop-quy/tok123"):
        with client.get(priv_path) as response:
            cc_priv = response.headers.get("Cache-Control", "")
            assert "private" in cc_priv and "no-store" in cc_priv, priv_path


def test_vercel_edge_caching_headers():
    vercel_config = json.loads((Path(__file__).resolve().parents[1] / "vercel.json").read_text(encoding="utf-8"))

    # Singapore Edge region pinning
    assert vercel_config.get("regions") == ["sin1"]

    # Functions configuration
    assert "functions" in vercel_config
    assert "api/index.py" in vercel_config["functions"]
    max_duration = vercel_config["functions"]["api/index.py"]["maxDuration"]
    assert isinstance(max_duration, int) and not isinstance(max_duration, bool)
    assert 1 <= max_duration <= 60

    headers_list = vercel_config["headers"]
    header_sources = [rule["source"] for rule in headers_list]
    headers_map = {
        rule["source"]: {h["key"].lower(): h["value"] for h in rule["headers"]}
        for rule in headers_list
    }

    assert "/static/(.*)" in headers_map
    assert headers_map["/static/(.*)"]["cache-control"] == STATIC_IMMUTABLE

    favicon_source = "/(favicon.ico|favicon.png|favicon.svg|apple-touch-icon.png|manifest.json)"
    assert favicon_source in headers_map
    assert headers_map[favicon_source]["cache-control"] == STATIC_IMMUTABLE

    assert "/" in headers_map
    home_cc = headers_map["/"]["cache-control"]
    assert "public" in home_cc and "max-age=30" in home_cc and "s-maxage=120" in home_cc and "stale-while-revalidate=600" in home_cc
    home_rule = next(r for r in headers_list if r["source"] == "/")
    home_missing_q = {m.get("key") for m in home_rule.get("missing", []) if m.get("type") == "query"}
    assert {"fresh", "nocache", "t", "phone", "zalo"}.issubset(home_missing_q)
    assert any(
        m.get("type") == "header" and str(m.get("key") or "").lower() == "user-agent" and "Google-Site-Verification" in str(m.get("value") or "")
        for m in home_rule.get("missing", [])
    )

    public_source = "/api/(public/recent-history|public/config|public/trending-packages|public/bundles|announcement)"
    assert public_source in headers_map
    public_cc = headers_map[public_source]["cache-control"]
    assert "max-age=30" in public_cc
    assert "s-maxage=120" in public_cc
    assert "stale-while-revalidate=600" in public_cc

    assert "/api/public/leaderboard" in headers_map
    lb_cc = headers_map["/api/public/leaderboard"]["cache-control"]
    assert lb_cc == "public, max-age=5, s-maxage=15, stale-while-revalidate=30"
    lb_rule = next(r for r in headers_list if r["source"] == "/api/public/leaderboard")
    lb_missing_q = {m.get("key") for m in lb_rule.get("missing", []) if m.get("type") == "query"}
    assert "fresh" in lb_missing_q

    catalog_sources = (
        "/api/mxh/services",
        "/api/public/services",
        "/api/packages",
        "/api/chungsuc/packages",
        "/api/premium/services",
    )
    for cat_src in catalog_sources:
        assert cat_src in headers_map, cat_src
        assert headers_map[cat_src]["cache-control"] == "public, max-age=10, s-maxage=25, stale-while-revalidate=45", cat_src
        assert header_sources.index("/api/(.*)") < header_sources.index(cat_src) < header_sources.index("/api/admin/(.*)")

    assert "/api/(.*)" in headers_map
    assert "private" in headers_map["/api/(.*)"]["cache-control"]
    assert "no-store" in headers_map["/api/(.*)"]["cache-control"]

    assert "/api/admin/(.*)" in headers_map
    assert "private" in headers_map["/api/admin/(.*)"]["cache-control"]
    assert "no-store" in headers_map["/api/admin/(.*)"]["cache-control"]

    assert "/(admin|pay|gift)(.*)" in headers_map
    priv_pages_cc = headers_map["/(admin|pay|gift)(.*)"]["cache-control"]
    assert "private" in priv_pages_cc
    assert "no-cache" in priv_pages_cc
    assert "no-store" in priv_pages_cc
    assert "must-revalidate" in priv_pages_cc
    assert "max-age=0" in priv_pages_cc

    # Ordering: /api/(.*) before public override, /api/admin/(.*) after public override
    assert header_sources.index("/api/(.*)") < header_sources.index(public_source)
    assert header_sources.index(public_source) < header_sources.index("/api/admin/(.*)")
    assert header_sources.index("/api/(.*)") < header_sources.index("/api/public/leaderboard") < header_sources.index("/api/admin/(.*)")

    # Public API edge cache rule must bypass when fresh/nocache/t/phone/zalo query params are present
    public_rule = next(r for r in headers_list if r["source"] == public_source)
    missing_keys = {m.get("key") for m in public_rule.get("missing", []) if m.get("type") == "query"}
    assert {"fresh", "nocache", "t", "phone", "zalo"}.issubset(missing_keys)

    # VIP asset paths must NEVER be cached publicly at Edge CDN
    for vip_src in (
        "/static/videos/(.*)",
        "/static/modules/(.*)",
        r"/static/(.*\.(?:mobileconfig|sgmodule))",
        "/modules/(.*)",
    ):
        assert vip_src in headers_map, f"Missing private no-store header for {vip_src}"
        assert "private" in headers_map[vip_src]["cache-control"]
        assert "no-store" in headers_map[vip_src]["cache-control"]

    # Functions bundle optimization: private_assets/** included; heavy static/css & static/js & tests excluded under Vercel's 256-char glob limit; templates/ preserved
    fn_cfg = vercel_config["functions"]["api/index.py"]
    assert fn_cfg.get("includeFiles") == "private_assets/**"
    excl = str(fn_cfg.get("excludeFiles") or "")
    assert len(excl) <= 256, f"vercel.json excludeFiles exceeds Vercel 256-char schema limit ({len(excl)})"
    assert ("static/**" in excl) or ("static/css" in excl and "static/js" in excl)
    assert ("tests/**" in excl) or ("tests," in excl) or (",tests" in excl)
    assert "templates" not in excl

    # Rewrites: VIP paywalled paths MUST route to Flask (/api/index.py) so unauthorized access returns 403
    rewrites = vercel_config["rewrites"]
    for vip_src in (
        "/static/videos/(.*)",
        "/static/modules/(.*)",
        r"/static/(.*\.(?:mobileconfig|sgmodule))",
        "/modules/(.*)",
    ):
        assert any(r["source"] == vip_src and r["destination"] == "/api/index.py" for r in rewrites), vip_src

    catch_all = rewrites[-1]
    assert catch_all["destination"] == "/api/index.py"
    catch_all_pattern = re.compile(rf"^{catch_all['source']}$")
    assert catch_all_pattern.match("/") is not None
    assert catch_all_pattern.match("/api/packages") is not None
    assert catch_all_pattern.match("/static/css/style.css") is None
    assert catch_all_pattern.match("/static/js/app.js") is None
    assert catch_all_pattern.match("/favicon.ico") is None
    assert catch_all_pattern.match("/favicon.svg") is None
    assert catch_all_pattern.match("/robots.txt") is None


def test_admin_pages_version_static_ui_assets(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "test-cache-admin-pw")
    client = app.test_client()

    login_html = client.get("/admin/login").get_data(as_text=True)
    login_css = re.search(r'href="/static/css/admin\.css\?v=([^"]+)"', login_html)
    login_theme = re.search(r'src="/static/js/theme\.js\?v=([^"]+)"', login_html)
    assert login_css is not None
    assert login_theme is not None
    assert login_css.group(1) == login_theme.group(1) == app_mod.ASSET_VER
    assert f'href="/static/favicon.svg?v={app_mod.ASSET_VER}"' in login_html
    assert "DTHub" in login_html
    assert '<style id="dthAdminProTheme"' not in login_html

    res = client.post("/api/admin/login", json={"password": "test-cache-admin-pw"})
    assert res.status_code == 200

    for route, page_js in (
        ("/admin", "dashboard.js"),
        ("/admin/chungsuc", "chungsuc.js"),
        ("/admin/hotlike", "hotlike.js"),
        ("/admin/locket", "locket.js"),
        ("/admin/mxh", "mxh.js"),
        ("/admin/premium", "premium.js"),
        ("/admin/gifts", "gifts.js"),
        ("/admin/vouchers", "vouchers.js"),
        ("/admin/settings", "settings.js"),
    ):
        html = client.get(route).get_data(as_text=True)
        css_m = re.search(r'href="/static/css/admin\.css\?v=([^"]+)"', html)
        core_m = re.search(r'src="/static/js/admin_core\.js\?v=([^"]+)"', html)
        page_m = re.search(rf'src="/static/js/admin/{re.escape(page_js)}\?v=([^"]+)"', html)
        assert css_m is not None, route
        assert core_m is not None, route
        assert page_m is not None, route
        assert css_m.group(1) == core_m.group(1) == page_m.group(1) == app_mod.ASSET_VER, route
        assert f'href="/static/favicon.svg?v={app_mod.ASSET_VER}"' in html, route
        assert "DTHub" in html, route
        assert '<style id="dthAdminProTheme"' not in html, route


def test_cache_headers_helper_contract():
    resp_pub = Response("ok", status=200)
    resp_pub.headers["Set-Cookie"] = "session=secret"
    resp_pub.headers["Pragma"] = "no-cache"
    resp_pub.headers["Expires"] = "0"
    resp_pub.headers["Vary"] = "Cookie"

    set_edge_cache(resp_pub, s_maxage=60, swr=300, max_age=0)
    assert resp_pub.headers["Cache-Control"] == "public, max-age=0, s-maxage=60, stale-while-revalidate=300"
    assert "Set-Cookie" not in resp_pub.headers
    assert "Pragma" not in resp_pub.headers
    assert "Expires" not in resp_pub.headers
    assert "Vary" not in resp_pub.headers

    resp_priv = Response("secret", status=200)
    set_no_store(resp_priv)
    assert resp_priv.headers["Cache-Control"] == PRIVATE_NO_STORE_VALUE
    assert resp_priv.headers["Pragma"] == "no-cache"
    assert resp_priv.headers["Expires"] == "0"

    for sensitive in (
        "/admin",
        "/admin/settings",
        "/api/admin/stats",
        "/api/order/create",
        "/api/orders/HL123456/status",
        "/api/cart/checkout",
        "/api/bundles/order",
        "/api/payment/check/HL123",
        "/pay/abc123",
        "/gift/tok123",
        "/api/gift/tok123/claim",
        "/api/giftcode/redeem",
        "/api/giftcode/inspect",
        "/api/telegram/customer-webhook",
        "/api/cron/expire-orders",
        "/static/videos/guide_module.mp4",
        "/modules/dth.sgmodule",
    ):
        assert is_sensitive_private_path(sensitive) is True, sensitive

    for public_path in (
        "/",
        "/blog",
        "/sitemap.xml",
        "/llms.txt",
        "/tao-bio-mien-phi",
        "/pk-do-hot-lien-quan",
        "/cham-diem-kenh-tiktok",
        "/api/public/services",
        "/api/public/bundles",
        "/api/public/trending-packages",
        "/api/packages",
        "/static/css/style.css",
    ):
        assert is_sensitive_private_path(public_path) is False, public_path
