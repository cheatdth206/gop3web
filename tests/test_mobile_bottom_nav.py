"""Tests for Feature 82: App-style Mobile Bottom Navigation (<768px)."""

from __future__ import annotations

import re
from pathlib import Path

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_mobile_bottom_nav_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["mobile_bottom_nav_app_style"] is False
    monkeypatch.delenv("FEATURE_MOBILE_BOTTOM_NAV_APP_STYLE", raising=False)
    assert is_feature_enabled("mobile_bottom_nav_app_style") is False

    monkeypatch.setenv("FEATURE_MOBILE_BOTTOM_NAV_APP_STYLE", "true")
    assert is_feature_enabled("mobile_bottom_nav_app_style") is True


def test_bottom_nav_renders_five_items_everywhere(monkeypatch):
    client = app_mod.app.test_client()

    # Flag False -> preserves legacy bar (no data-app-bottom-nav)
    monkeypatch.delenv("FEATURE_MOBILE_BOTTOM_NAV_APP_STYLE", raising=False)
    r_off = client.get("/")
    assert r_off.status_code == 200
    html_off = r_off.get_data(as_text=True)
    assert 'data-app-bottom-nav="1"' not in html_off
    nav_off = re.search(r'<nav[^>]*id="dthMobileStickyBar"[^>]*>(.*?)</nav>', html_off, re.S).group(1)
    assert nav_off.count('class="dth-sticky-btn') == 5
    assert 'href="/tra-cuu"' in nav_off
    assert 'data-mobile-sheet="services"' not in nav_off
    assert 'href="/?view=services#dthServicePicker"' in nav_off

    # Flag True -> same five public tabs with Lucide SVG + prefetch + correct active item
    monkeypatch.setenv("FEATURE_MOBILE_BOTTOM_NAV_APP_STYLE", "true")

    route_expected_active = [
        ("/", "Trang chủ"),
        ("/blog", "Dịch vụ"),
        ("/?tab=nap", "Dịch vụ"),
        ("/tra-cuu", "Lịch sử"),
        ("/dang-nhap", "Tài khoản"),
    ]
    for path, active_label in route_expected_active:
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        m = re.search(r'<nav[^>]*id="dthMobileStickyBar"[^>]*>(.*?)</nav>', html, re.S)
        assert m is not None, f"Missing #dthMobileStickyBar on {path}"
        nav_html = m.group(0)
        assert 'data-app-bottom-nav="1"' in nav_html
        assert "dth-mobile-sticky-bar--app" in nav_html
        labels = ("Trang chủ", "Dịch vụ", "Lịch sử", "Hỗ trợ", "Tài khoản")
        for label in labels:
            assert f">{label}</span>" in nav_html, f"Missing item {label} on {path}"
        assert nav_html.count('data-prefetch="1"') == len(labels)
        assert nav_html.count('class="dth-sticky-btn') == 5
        assert 'href="/track"' not in nav_html
        assert 'href="/?view=services#dthServicePicker"' in nav_html
        assert '>Dịch vụ</span>' in nav_html
        assert ">Tra cứu</span>" not in nav_html
        if path == "/":
            assert 'href="/tra-cuu"' in nav_html
            assert ">Tra cứu</span>" not in nav_html
        assert re.search(
            rf'aria-current="page"[^>]*aria-label="{re.escape(active_label)}"',
            nav_html,
        ), f"Expected active tab '{active_label}' on {path}"

    legacy = client.get("/track")
    assert legacy.status_code == 302 and legacy.headers["Location"] == "/tra-cuu"

    # Always hidden on /admin/*
    r_admin = client.get("/admin/login")
    assert r_admin.status_code == 200
    assert 'id="dthMobileStickyBar"' not in r_admin.get_data(as_text=True)


def test_bottom_nav_css_height_safe_area_main_padding_scale_and_desktop_hide():
    ux_css = (PROJECT_ROOT / "static" / "css" / "ux_upgrade.css").read_text(encoding="utf-8")
    shell_css = (PROJECT_ROOT / "static" / "css" / "layout_shell.css").read_text(encoding="utf-8")

    for css in (ux_css, shell_css):
        assert "calc(64px + env(safe-area-inset-bottom, 0px))" in css
        assert "body.has-dth-app-bottom-nav:not(.admin-page):not(.admin-login-page) main" in css
        assert "transform: scale(0.96);" in css
        assert "@media (max-width: 767px)" in css

    ux_js = (PROJECT_ROOT / "static" / "js" / "ux_upgrade.js").read_text(encoding="utf-8")
    assert "KEYBOARD_HEIGHT_DROP_PX = 150" in ux_js
    assert "heightDrop > KEYBOARD_HEIGHT_DROP_PX" in ux_js
    assert 'rel = "prefetch"' in ux_js


def test_native_home_currency_defaults_to_vnd_independent_of_timezone():
    import os
    import shutil
    import subprocess
    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the browser currency module test")
    js = """
    require('./static/js/vip_client_suite.js');
    const c = global.DTHCurrency;
    if (c.getCurrency() !== 'VND' || c.formatPrice(75000) !== '75.000đ') process.exit(1);
    c.setCurrency('USD', { persist: false, silent: true });
    if (c.getCurrency() !== 'USD') process.exit(2);
    """
    result = subprocess.run([node, "-e", js], cwd=PROJECT_ROOT,
                            env={**os.environ, "TZ": "America/New_York"},
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
