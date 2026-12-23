"""Regression checks for the actual shared action and status colour pairs."""
import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "static/css"


def luminance(color):
    values = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
    linear = [c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4 for c in values]
    return sum(a*b for a, b in zip(linear, (.2126, .7152, .0722)))


def ratio(fg, bg):
    a, b = sorted((luminance(fg), luminance(bg)))
    return (b + .05) / (a + .05)


def test_bento_action_status_and_pastel_pairs():
    tokens = (CSS / "tokens.css").read_text()
    def color(name):
        return re.search(rf"--{name}:\s*(#[0-9a-fA-F]{{6}})(?:;|\s)", tokens).group(1)

    for background in ("bb-indigo", "bb-hover", "bb-danger"):
        assert ratio("#FFFFFF", color(background)) >= 4.5
    for background in ("bb-paper", "bb-yellow", "bb-pink", "bb-lav", "bb-mint", "bb-blue"):
        assert ratio(color("bb-ink"), color(background)) >= 7
        assert ratio(color("bb-muted"), color(background)) >= 4.5
    assert ratio(color("bb-warning-ink"), color("bb-warning")) >= 4.5
    assert ratio(color("bb-mint-ink"), color("bb-mint-light")) >= 4.5


def test_footer_and_legacy_cta_resolve_paired_tokens():
    for name in ("landing_refresh.css", "theme-anime-giay.css"):
        text = (CSS / name).read_text()
        assert "color: var(--bb-footer-muted) !important" in text
        assert "color: var(--bb-footer-ink) !important" in text
        assert "background: var(--bb-footer-face) !important" in text
    shell = (CSS / "layout_shell.css").read_text()
    assert "--cta-champagne-ink: #1C1508" not in shell
    assert "--cta-champagne-ink: #14121F" not in shell
