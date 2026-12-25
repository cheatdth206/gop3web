"""Comprehensive tests for Feature 80: Complete PWA (feature flag, manifest, SW caching, static /offline, InstallAppButton, Apple meta)."""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path

import app as app_mod
from config.features import DEFAULT_FEATURES, get_features, is_feature_enabled

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n", f"Not a valid PNG: {path}"
    return struct.unpack(">II", header[16:24])


def test_feature_flag_defaults_false_and_respects_env(monkeypatch):
    assert DEFAULT_FEATURES["pwa_complete"] is False

    monkeypatch.delenv("FEATURE_PWA_COMPLETE", raising=False)
    assert get_features()["pwa_complete"] is False
    assert is_feature_enabled("pwa_complete") is False

    for truthy in ("true", "TRUE", "1", "yes", "on"):
        monkeypatch.setenv("FEATURE_PWA_COMPLETE", truthy)
        assert is_feature_enabled("pwa_complete") is True

    for falsy in ("false", "0", "no", "off", ""):
        monkeypatch.setenv("FEATURE_PWA_COMPLETE", falsy)
        assert is_feature_enabled("pwa_complete") is False

    assert is_feature_enabled("unknown_flag_xyz") is False


def test_install_app_widget_gated_by_feature_flag(monkeypatch):
    client = app_mod.app.test_client()

    # Default False -> InstallAppButton widget & script MUST NOT be emitted
    monkeypatch.delenv("FEATURE_PWA_COMPLETE", raising=False)
    for route in ("/", "/tra-cuu", "/dang-nhap"):
        resp = client.get(route)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert 'id="dthInstallAppBanner"' not in html
        assert "js/pwa_install.js" not in html

    # Enabled True -> InstallAppButton widget is rendered initially hidden (zero CLS/hydration flicker)
    monkeypatch.setenv("FEATURE_PWA_COMPLETE", "true")
    for route in ("/", "/tra-cuu", "/dang-nhap"):
        resp = client.get(route)
        assert resp.status_code == 200
        if route == "/":
            assert "Set-Cookie" not in resp.headers
        html = resp.get_data(as_text=True)
        assert 'id="dthInstallAppBanner"' in html
        assert 'data-dismiss-days="7"' in html
        assert "Chia sẻ &rarr; Thêm vào MH chính" in html
        assert "Để sau" in html
        assert "js/pwa_install.js" in html


def test_manifest_brand_tokens_and_icon_dimensions():
    client = app_mod.app.test_client()
    resp = client.get("/manifest.webmanifest")
    assert resp.status_code == 200
    assert "application/manifest+json" in resp.content_type
    data = json.loads(resp.get_data(as_text=True))

    assert data["name"] == "DTHub"
    assert data["short_name"] == "DTHub"
    assert data["display"] == "standalone"
    assert data["start_url"] == "/"
    assert data["theme_color"] == "#6459DB"
    assert data["background_color"] == "#FFFFFF"

    assert _png_size(PROJECT_ROOT / "static" / "icons" / "icon-192.png") == (192, 192)
    assert _png_size(PROJECT_ROOT / "static" / "icons" / "icon-512.png") == (512, 512)
    assert _png_size(PROJECT_ROOT / "static" / "icons" / "icon-maskable-512.png") == (512, 512)
    assert _png_size(PROJECT_ROOT / "static" / "apple-touch-icon.png") == (180, 180)


def test_offline_page_is_completely_static_with_zero_external_fetches():
    client = app_mod.app.test_client()
    resp = client.get("/offline")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "Bạn đang ngoại tuyến" in html
    assert re.search(r'<body[^>]*style="box-sizing:border-box;', html)
    assert re.search(r'<main[^>]*style="box-sizing:border-box;', html)
    # Must NOT fetch any external stylesheet, script, font, or API
    assert not re.search(r'<link\b[^>]*rel=["\'](?:stylesheet|preload)["\']', html, re.I)
    assert not re.search(r"<script\b[^>]*\bsrc=", html, re.I)
    assert "fetch(" not in html
    assert "XMLHttpRequest" not in html


def test_service_worker_runtime_caching_strategies_and_guards():
    client = app_mod.app.test_client()
    resp = client.get("/static/sw.js")
    assert resp.status_code == 200
    assert resp.headers.get("Service-Worker-Allowed") == "/"
    assert "must-revalidate" in (resp.headers.get("Cache-Control") or "")

    sw = resp.get_data(as_text=True)
    # 1. Network-first for API
    assert "apiNetworkFirstWithTimeout" in sw
    assert "API_TIMEOUT_MS = 3000" in sw
    # 2. Stale-while-revalidate for static pages
    assert "pageStaleWhileRevalidate" in sw
    assert "STATIC_CACHEABLE_PAGES" in sw
    assert "PAGES_CACHE" in sw
    # 3. Cache-first for images AND fonts
    assert "imageCacheFirst" in sw
    assert "fontCacheFirst" in sw
    assert "FONT_CACHE" in sw
    assert "FONT_EXT_RE" in sw
    # 4. Offline fallback & strict sensitive bypasses
    assert "offlineFallbackResponse" in sw
    for guard in ("'/admin'", "'/api'", "'/api/auth'", "'/pay'", "'/gift'", "set-cookie", "no-store", "private"):
        assert guard in sw


def test_apple_pwa_meta_tags_across_public_routes_without_duplicates():
    client = app_mod.app.test_client()
    for path in ("/", "/tra-cuu", "/dang-nhap", "/status",  "/dac-quyen-vip"):
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert html.count('name="apple-mobile-web-app-capable"') == 1, f"Expected 1 apple-mobile-web-app-capable on {path}"
        assert 'rel="apple-touch-icon"' in html, f"Missing apple-touch-icon on {path}"
        assert 'rel="manifest"' in html, f"Missing manifest link on {path}"
