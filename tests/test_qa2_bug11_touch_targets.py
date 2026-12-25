"""QA report 2026-12-25, BUG-11: on phones many controls were 32-42px high (paste buttons 37x32, "Quay lại dịch vụ",
"Bật thông báo", filter pills, the footer column headers...) and the A+ header button was 40px wide.

Each control the report names, plus the ones found while measuring, must be at least 44x44 CSS px on a phone.
Inline text links inside sentences are exempt (WCAG 2.5.8), and so are the Locket "skin" swatches, which live in a
horizontally scrolling picker and are a separate layout issue (documented in the fix report).
"""
import json

import pytest

from tests.browser_helpers import run_in_browser

# (path, selector) pairs that must be visible and >= 44x44 at 390px and 320px wide.
CONTROLS = [
    ("/?tab=hotlike", ".dth-inline-action-btn"),
    ("/?tab=hotlike", "#lhStep2BackBtn"),
    ("/?tab=hotlike", "#btnPwaEnablePush"),
    ("/?tab=chungsuc", "#btnPasteCS"),
    ("/?tab=locket", ".btn-paste"),
    ("/?tab=mxh", "#mxhPlatformFilter > button"),
    ("/?tab=mxh", "#mxhActionFilter > button"),
    ("/?tab=mxh", ".mxh-segment-track > button"),
    ("/?tab=mxh", "#mxhSortCycle"),
    ("/?tab=mxh", "#mxhQtyMinus"),
    ("/?tab=mxh", "#mxhQtyPlus"),
    ("/?tab=mxh", ".mxh-secondary-filters-summary"),
    ("/?tab=mxh", ".mxh-specs-details > summary"),
    ("/?tab=top", "#btnLbPeriodMonth"),
    ("/?tab=top", "#btnLbPeriodAll"),
    ("/?tab=tools", ".dth-tool-filter-chip"),
    ("/tra-cuu", ".dth-subnav__back"),
    ("/tra-cuu", ".bento-faq-row > summary"),
    ("/?tab=hotlike", ".ct-footer-col-title"),
]


def _measure(width):
    return run_in_browser(r"""
const res = {};
const wanted = %s;
let lastPath = null, page = null;
for (const [path, sel] of wanted) {
  if (path !== lastPath) { page = await open(path, { viewport: { width: %d, height: 844 } }); await page.waitForTimeout(800); lastPath = path; }
  res[path + ' ' + sel] = await page.evaluate((sel) => [...document.querySelectorAll(sel)].filter((e) => {
    const c = getComputedStyle(e), r = e.getBoundingClientRect();
    return c.display !== 'none' && c.visibility !== 'hidden' && r.width > 0 && r.height > 0 && !e.closest('[hidden]');
  }).map((e) => { const r = e.getBoundingClientRect(); return [Math.round(r.width * 10) / 10, Math.round(r.height * 10) / 10]; }), sel);
}
return res;
""" % (json.dumps(CONTROLS), width))


@pytest.mark.parametrize("width", [390, 320])
def test_named_controls_are_at_least_44_by_44_on_phones(width):
    seen = _measure(width)
    too_small = {k: [s for s in v if s[0] < 43.5 or s[1] < 43.5] for k, v in seen.items()}
    too_small = {k: v for k, v in too_small.items() if v}
    missing = [k for k, v in seen.items() if not v and "mxh-specs" not in k and "#mxhQty" not in k]
    assert too_small == {}, too_small
    assert missing == [], f"selectors that matched nothing visible (test out of date?): {missing}"


def test_a_header_button_is_not_narrower_than_44px_on_tablet_and_desktop(monkeypatch):
    monkeypatch.setenv("FEATURE_A11Y_THEME_AND_FONT_SCALE", "1")
    seen = run_in_browser(r"""
const res = {};
for (const w of [768, 1024, 1440]) {
  const page = await open('/', { viewport: { width: w, height: 900 } });
  await page.waitForTimeout(600);
  res[w] = await page.evaluate(() => { const b = document.getElementById('btnHeaderFontScale'); const r = b.getBoundingClientRect(); return [Math.round(r.width * 10) / 10, Math.round(r.height * 10) / 10]; });
}
return res;
""")
    for width, (w, h) in seen.items():
        assert w >= 43.5 and h >= 43.5, (width, w, h)


def test_desktop_sizes_are_not_enlarged():
    """The 44px rules are phone-only: a desktop pill stays as designed."""
    seen = run_in_browser(r"""
const page = await open('/?tab=mxh', { viewport: { width: 1440, height: 900 } });
await page.waitForTimeout(800);
return await page.evaluate(() => { const b = document.querySelector('#mxhPlatformFilter > button'); return Math.round(b.getBoundingClientRect().height); });
""")
    assert seen < 44
