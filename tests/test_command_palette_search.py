"""Tests for Feature 88: Site-wide Instant Command Palette Search (Ctrl/Cmd+K, static index)."""

from __future__ import annotations

from pathlib import Path

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.search_index import STATIC_INDEX_JS_PATH, build_static_search_index, normalize_vi

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_command_palette_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["command_palette_search"] is False
    monkeypatch.delenv("FEATURE_COMMAND_PALETTE_SEARCH", raising=False)
    assert is_feature_enabled("command_palette_search") is False

    monkeypatch.setenv("FEATURE_COMMAND_PALETTE_SEARCH", "true")
    assert is_feature_enabled("command_palette_search") is True


def test_static_search_index_contains_services_tools_pages_and_faqs():
    assert normalize_vi("Đặt Đơn Tăng Độ Hot Liên Quân") == "dat don tang do hot lien quan"
    assert STATIC_INDEX_JS_PATH.is_file()
    raw_js = STATIC_INDEX_JS_PATH.read_text(encoding="utf-8")
    assert "window.__DTH_SEARCH_INDEX" in raw_js

    items = build_static_search_index()
    groups = {it["group"] for it in items}
    assert groups == {"Dịch vụ", "Công cụ", "Trang"}

    services = [it for it in items if it["group"] == "Dịch vụ"]
    tools = [it for it in items if it["group"] == "Công cụ"]
    faqs = [it for it in items if it.get("badge") == "FAQ"]
    assert len(services) >= 5
    assert len(tools) >= 17
    assert len(faqs) >= 5
    assert any(s.get("price") for s in services)


def test_command_palette_html_and_css_gating(monkeypatch):
    client = app_mod.app.test_client()

    # Flag False -> trigger button & palette overlay hidden
    monkeypatch.delenv("FEATURE_COMMAND_PALETTE_SEARCH", raising=False)
    for path in ("/", "/tra-cuu"):
        html_off = client.get(path).get_data(as_text=True)
        assert 'id="btnHeaderCmdPalette" class="action-btn dth-mobile-search-fallback"' in html_off
        assert 'data-open-cmdk="1"' not in html_off
        assert 'id="dthCmdkOverlay"' not in html_off
        assert "js/command_palette.js" not in html_off

    # Flag True -> header magnifying glass + overlay + static index + zero-fetch script present
    monkeypatch.setenv("FEATURE_COMMAND_PALETTE_SEARCH", "true")
    for path in ("/", "/tra-cuu"):
        html_on = client.get(path).get_data(as_text=True)
        assert 'id="btnHeaderCmdPalette"' in html_on
        assert 'id="dthCmdkOverlay"' in html_on
        assert "js/search_index.js" in html_on
        assert "js/command_palette.js" in html_on
        assert "Tìm kiếm gần nhất" in html_on

    css = (PROJECT_ROOT / "static" / "css" / "layout_shell.css").read_text(encoding="utf-8")
    assert "height: 100dvh;" in css
    assert "width: 560px;" in css
