import json
import re
from pathlib import Path

from app import app


STATIC_IMMUTABLE = "public, max-age=31536000, immutable"
NO_STORE = "no-cache, no-store, must-revalidate"


def test_homepage_versions_static_ui_assets():
    html = app.test_client().get("/").get_data(as_text=True)
    css_version = re.search(r'href="/static/css/style\.css\?v=([^"]+)"', html)
    js_version = re.search(r'src="/static/js/app\.js\?v=([^"]+)"', html)

    assert css_version is not None
    assert js_version is not None
    assert css_version.group(1) == js_version.group(1)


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
        response = client.get(path)
        assert response.headers["Cache-Control"] == STATIC_IMMUTABLE, path

    # Dynamic pages and APIs must not be cached
    for path in (
        "/",
        "/api/payment/check/XYZ",
        "/api/cron",
    ):
        response = client.get(path)
        assert "no-cache" in response.headers["Cache-Control"], path
        assert "no-store" in response.headers["Cache-Control"], path

    # Public read endpoints allow Vercel Edge CDN caching
    for path in (
        "/api/packages",
        "/api/public/recent-history",
        "/api/public/config",
        "/api/announcement",
    ):
        response = client.get(path)
        cc = response.headers["Cache-Control"]
        assert "public" in cc and "s-maxage=60" in cc, path


def test_vercel_edge_caching_headers():
    vercel_config = json.loads((Path(__file__).resolve().parents[1] / "vercel.json").read_text(encoding="utf-8"))
    
    headers_map = {
        rule["source"]: {h["key"].lower(): h["value"] for h in rule["headers"]}
        for rule in vercel_config["headers"]
    }

    assert "/static/(.*)" in headers_map
    assert headers_map["/static/(.*)"]["cache-control"] == STATIC_IMMUTABLE

    assert "/api/(public/recent-history|public/config|announcement|packages|chungsuc/packages)" in headers_map
    assert "s-maxage=60" in headers_map["/api/(public/recent-history|public/config|announcement|packages|chungsuc/packages)"]["cache-control"]

    assert "/api/(.*)" in headers_map
    assert "no-store" in headers_map["/api/(.*)"]["cache-control"]
