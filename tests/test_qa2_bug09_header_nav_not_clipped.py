"""QA report 2026-12-25, BUG-09: the last header pill ("Tra cứu") was cut to "Tra c" on desktop.

With the accessibility controls on (A+ button and currency pill) the right-hand cluster grows with the
chosen font scale and squeezes the pill row, which scrolls silently. From 1280px up the pills now fit at
100 / 115 / 130%; between 1024 and 1279px they cannot all fit, so the row stays scrollable but fades out at
its right edge, so a cut label reads as "more" instead of looking broken.
"""
import pytest

from tests.browser_helpers import run_in_browser

_MEASURE = r"""
const page = await open(null, { viewport: { width: %(w)d, height: 800 } });
await page.addInitScript((s) => { try { localStorage.setItem('dth:font-scale', s); } catch (e) {} }, %(scale)r);
await page.goto(base + '/', { waitUntil: 'load' });
await page.waitForTimeout(500);
return await page.evaluate(() => {
  const nav = document.querySelector('.dth-pc-nav');
  const box = nav.getBoundingClientRect();
  const shown = [...nav.querySelectorAll('a,button')].filter((e) => e.getBoundingClientRect().width > 0);
  const last = shown[shown.length - 1].getBoundingClientRect();
  const style = getComputedStyle(nav);
  return {
    lastLabel: shown[shown.length - 1].textContent.trim(), hiddenPx: Math.max(0, Math.round(last.right - box.right)),
    scrollable: nav.scrollWidth > nav.clientWidth, mask: style.webkitMaskImage || style.maskImage || 'none',
    fontButton: !!document.getElementById('btnHeaderFontScale'), pills: shown.length,
  };
});
"""


def _measure(width, scale):
    return run_in_browser(_MEASURE % {"w": width, "scale": scale})


@pytest.fixture(autouse=True)
def _a11y_controls_on(monkeypatch):
    monkeypatch.setenv("FEATURE_A11Y_THEME_AND_FONT_SCALE", "1")


@pytest.mark.parametrize("width", [1280, 1366, 1440, 1536])
@pytest.mark.parametrize("scale", ["1", "1.15", "1.3"])
def test_every_pill_fits_from_1280px_up_at_every_font_scale(width, scale):
    seen = _measure(width, scale)
    assert seen["fontButton"], "feature flag did not enable the A+ button"
    assert seen["lastLabel"] == "Tra cứu"
    assert seen["hiddenPx"] == 0 and not seen["scrollable"], seen


@pytest.mark.parametrize("width", [1024, 1100, 1279])
def test_a_row_that_cannot_fit_shows_it_can_scroll(width):
    seen = _measure(width, "1.3")
    assert seen["scrollable"], "the test assumes the pills do not fit here; recheck the breakpoint"
    assert seen["mask"] != "none", seen


def test_tablet_two_row_header_is_untouched():
    seen = run_in_browser(r"""
const page = await open(null, { viewport: { width: 800, height: 900 } });
await page.goto(base + '/', { waitUntil: 'load' });
await page.waitForTimeout(400);
return await page.evaluate(() => {
  const nav = document.querySelector('.dth-pc-nav');
  // Relative to the logo: the announcement bar above the header comes and goes.
  const brand = document.querySelector('.brand-link');
  return { below: nav.getBoundingClientRect().top >= brand.getBoundingClientRect().bottom, scrollable: nav.scrollWidth > nav.clientWidth, mask: getComputedStyle(nav).webkitMaskImage };
});
""")
    assert seen["below"] and seen["mask"] == "none"
