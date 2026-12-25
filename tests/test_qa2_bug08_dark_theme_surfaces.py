"""QA report 2026-12-25, BUG-08: pieces of the public header and the voucher box stayed white in the dark theme.

bento_storefront.css painted `#bentoDesktopCurrency`, its options, `#btnHeaderFontScale` and
`.dth-voucher-box` with a literal `white !important` while their text colour followed the dark theme,
leaving pale text (`USD`, `A+`, the voucher label) on a white background. They now use `--bb-surface`,
which is #fff in the light theme (no visible change there) and the dark surface in the dark theme.
"""
import json
import pathlib
import re

import pytest

from tests.browser_helpers import run_in_browser

ROOT = pathlib.Path(__file__).resolve().parents[1]
SELECTORS = ("#bentoDesktopCurrency", ".dth-currency-opt", "#btnHeaderFontScale", ".dth-voucher-box")

_MEASURE = r"""
const page = await open(null, { viewport: { width: %(w)d, height: %(h)d } });
await page.addInitScript((t) => { try { localStorage.setItem('dth:theme', t); } catch (e) {} }, %(theme)s);
await page.goto(base + %(path)s, { waitUntil: 'load' });
await page.waitForTimeout(600);
return await page.evaluate((sels) => {
  const parse = (c) => { const m = c.match(/[\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m.length > 3 ? m[3] : 1 }; };
  const lum = ({ r, g, b }) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const backdrop = (el) => { for (let n = el; n; n = n.parentElement) { const c = parse(getComputedStyle(n).backgroundColor); if (c.a > 0.5) return c; } return { r: 255, g: 255, b: 255, a: 1 }; };
  const out = [];
  for (const el of document.querySelectorAll(sels.join(','))) {
    const box = el.getBoundingClientRect();
    if (!box.width || !box.height || getComputedStyle(el).visibility === 'hidden') continue;
    const bg = backdrop(el), fg = parse(getComputedStyle(el).color);
    const l1 = lum(bg), l2 = lum(fg);
    out.push({ el: (el.id ? '#' + el.id : '.' + String(el.className).split(' ')[0]), bg: [bg.r, bg.g, bg.b], contrast: +((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2) });
  }
  return out;
}, %(sels)s);
"""


def _measure(w, h, theme, path):
    return run_in_browser(_MEASURE % {"w": w, "h": h, "theme": json.dumps(theme), "path": json.dumps(path),
                                      "sels": json.dumps(list(SELECTORS))})


@pytest.mark.parametrize("w,h,path", [
    (1440, 900, "/"), (1280, 800, "/"), (1024, 768, "/"), (390, 844, "/?tab=hotlike"),
    (390, 844, "/?tab=locket"), (320, 568, "/?tab=hotlike"),
])
def test_dark_theme_surfaces_keep_readable_contrast(w, h, path):
    seen = _measure(w, h, "dark", path)
    assert seen, "nothing measured: the page layout changed"
    bad = [s for s in seen if s["contrast"] < 4.5]
    assert bad == [], bad


def test_a_white_background_no_longer_hides_in_the_dark_theme_for_the_reported_elements():
    seen = _measure(1440, 900, "dark", "/")
    pill = [s for s in seen if s["el"] == "#bentoDesktopCurrency"]
    assert pill and pill[0]["bg"] != [255, 255, 255]


def test_light_theme_still_renders_these_surfaces_white():
    seen = _measure(1440, 900, "light", "/")
    pill = [s for s in seen if s["el"] == "#bentoDesktopCurrency"]
    assert pill and pill[0]["bg"] == [255, 255, 255] and pill[0]["contrast"] >= 4.5


@pytest.mark.parametrize("css", ["static/css/bento_storefront.css", "static/css/home_bento.bundle.css"])
def test_no_literal_white_on_the_reported_selectors(css):
    """Static guard that also covers #btnHeaderFontScale, which is hidden at the sizes above."""
    text = (ROOT / css).read_text(encoding="utf-8")
    offenders = []
    for rule in re.findall(r"[^{}]+\{[^{}]*\}", text):
        selector, _, body = rule.partition("{")
        if any(s in selector for s in SELECTORS) and re.search(r"background(?:-color)?\s*:\s*(?:white|#fff(?:fff)?)\b", body, re.I):
            offenders.append(rule.strip()[:140])
    assert offenders == []
