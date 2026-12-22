"""Tests for Feature 89: Accessible Dark/Light System Theme + 100%/115%/130% Large Text."""

from __future__ import annotations

import re
from pathlib import Path

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = _rel_luminance(fg), _rel_luminance(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def test_a11y_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["a11y_theme_and_font_scale"] is False
    monkeypatch.delenv("FEATURE_A11Y_THEME_AND_FONT_SCALE", raising=False)
    assert is_feature_enabled("a11y_theme_and_font_scale") is False

    monkeypatch.setenv("FEATURE_A11Y_THEME_AND_FONT_SCALE", "true")
    assert is_feature_enabled("a11y_theme_and_font_scale") is True


def test_all_light_and_dark_text_tokens_meet_wcag_aa_contrast():
    tokens_css = (PROJECT_ROOT / "static" / "css" / "tokens.css").read_text(encoding="utf-8")
    assert "--font-scale: 1;" in tokens_css
    assert "font-size: calc(16px * var(--font-scale, 1));" in tokens_css

    # Extract dark block tokens after NIGHT DARK MODE header
    light_part, dark_part = tokens_css.split("NIGHT DARK MODE", 1)

    def pick(section: str, var_name: str) -> str:
        m = re.search(rf"{re.escape(var_name)}\s*:\s*(#[0-9A-Fa-f]{{6}})\s*;", section)
        assert m is not None, f"Missing {var_name}"
        return m.group(1)

    dark_surface = pick(dark_part, "--surface")
    dark_paper = pick(dark_part, "--paper")
    for var_name in ("--text", "--text-body", "--text-muted", "--text-faint", "--violet", "--success", "--warning", "--danger"):
        fg = pick(dark_part, var_name)
        r_surf = _contrast_ratio(fg, dark_surface)
        r_pap = _contrast_ratio(fg, dark_paper)
        assert r_surf >= 4.5, f"Dark {var_name} ({fg}) on {dark_surface} failed AA: {r_surf:.2f}:1"
        assert r_pap >= 4.5, f"Dark {var_name} ({fg}) on {dark_paper} failed AA: {r_pap:.2f}:1"

    light_surface = pick(light_part, "--surface")
    for var_name in ("--text", "--text-body", "--text-muted", "--text-faint"):
        fg = pick(light_part, var_name)
        r = _contrast_ratio(fg, light_surface)
        assert r >= 4.5, f"Light {var_name} ({fg}) on {light_surface} failed AA: {r:.2f}:1"


def test_a11y_controls_and_anti_fouc_script_gating(monkeypatch):
    client = app_mod.app.test_client()

    # Flag False -> font-scale header button & a11y script hidden
    monkeypatch.delenv("FEATURE_A11Y_THEME_AND_FONT_SCALE", raising=False)
    html_off = client.get("/").get_data(as_text=True)
    assert 'id="btnHeaderFontScale"' not in html_off
    assert "js/a11y_display.js" not in html_off

    # Flag True -> anti-FOUC system theme + font-scale script, header & drawer controls, account section
    monkeypatch.setenv("FEATURE_A11Y_THEME_AND_FONT_SCALE", "true")
    for path in ("/", "/tra-cuu"):
        html_on = client.get(path).get_data(as_text=True)
        assert 'id="btnHeaderFontScale"' in html_on
        assert 'data-font-scale-opt="1.15"' in html_on
        assert 'data-font-scale-opt="1.3"' in html_on
        assert 'data-a11y-theme-opt="system"' in html_on
        assert 'root.style.setProperty("--font-scale"' in html_on
        assert "prefers-color-scheme: dark" in html_on
        assert "js/a11y_display.js" in html_on

    acct_tpl = (PROJECT_ROOT / "templates" / "account.html").read_text(encoding="utf-8")
    assert "Chữ lớn cho người lớn tuổi" in acct_tpl
    assert 'data-font-scale-opt="1.3"' in acct_tpl
