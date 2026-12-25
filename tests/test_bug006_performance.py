"""BUG-006: keep the homepage light. Timings are measured by hand; these lock in their causes."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.browser_helpers import run_in_browser

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "static" / "css"


def test_css_bundles_match_their_sources():
    done = subprocess.run([sys.executable, str(ROOT / "scripts/build_css_bundles.py"), "--check"], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr + "\nRun: python scripts/build_css_bundles.py"


@pytest.mark.parametrize("path", ["/", "/?tab=hotlike", "/?tab=mxh"])
def test_homepage_requests_at_most_eight_own_stylesheets(path):
    from app import app
    html = app.test_client().get(path).get_data(as_text=True)
    html = re.sub(r"<noscript>.*?</noscript>", "", html, flags=re.S)
    sheets = re.findall(r'<link rel="stylesheet" href="(/static/css/[^"?]+)', html)
    assert len(sheets) == len(set(sheets)) <= 8, sheets


def test_body_font_ships_three_weights_with_swap():
    faces = re.findall(r"@font-face\s*\{(.*?)\}", (CSS / "tokens.css").read_text(encoding="utf-8"), re.S)
    vietnam = [f for f in faces if '"Be Vietnam Pro"' in f]
    assert {re.search(r"font-weight: (\d+)", f).group(1) for f in vietnam} == {"400", "700", "800"}
    assert all("font-display: swap" in f and "unicode-range" in f for f in faces)


def test_home_css_has_no_body_has_ancestor_rules():
    """`body:has(x) y` made the browser restyle all ~640 rendered elements on every DOM insertion."""
    # These never reach <body> on the homepage: their subject or first condition only exists elsewhere.
    elsewhere = ("#dthAssistantLauncher", ".dth-assistant-launcher", "#lookupHeading", ".DigitalReceipt", ":where(:not(.lh-landing-body))")
    found = []
    for name in ("home_core.bundle", "home_base.bundle", "home_landing.bundle", "home_step2.bundle", "home_bento.bundle",
                 "home_deferred.bundle", "theme-anime-giay", "mxh_checkout_refresh"):
        css = re.sub(r"/\*.*?\*/", "", (CSS / f"{name}.css").read_text(encoding="utf-8"), flags=re.S)
        for selectors in re.findall(r"([^{}]*\bbody[^{}]*:has\([^{}]*)\{", css):
            for selector in re.split(r",(?![^()]*\))", selectors):
                selector = " ".join(selector.split())
                if re.search(r"\bbody[^\s>+~]*:has\(.*\)+\s*[\s>+~]\s*[^\s)]", selector) and not any(e in selector for e in elsewhere):
                    found.append(f"{name}: {selector[:140]}")
    assert found == []


def test_homepage_boot_avoids_the_measured_long_tasks():
    result = run_in_browser(r"""
const page = await open(null);
const catalog = [];
page.on('request', (r) => { if (r.url().includes('/api/mxh/services')) catalog.push(r.url()); });
await page.addInitScript(() => {
  window.__canvasDraws = 0;
  const original = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (...a) { if (this.width === 1080) window.__canvasDraws += 1; return original.apply(this, a); };
});
await page.goto(base + '/?tab=mxh', { waitUntil: 'load' });
await page.waitForFunction(() => window.DTHLuxuryVip || document.querySelector('script[src*="vip_privileges"]'), null, { timeout: 15000 }).catch(() => {});
await page.waitForTimeout(2500);
return {
  catalog: catalog.length,
  hiddenCanvasDraws: await page.evaluate(() => window.__canvasDraws),
};
""")
    assert result["catalog"] == 1
    assert result["hiddenCanvasDraws"] == 0


def test_vip_card_is_drawn_when_opened_and_overlay_hides_speed_dial(monkeypatch):
    monkeypatch.setenv("FEATURE_AI_PACKAGE_CONSULTANT", "true")
    result = run_in_browser(r"""
const drawn = (p) => p.evaluate(() => { const c = document.getElementById('vipPassPreviewCanvas'); return c.getContext('2d').getImageData(540, 960, 1, 1).data[3]; });
const vip = await open('/dac-quyen-vip');
await vip.waitForTimeout(600);
const before = await drawn(vip);
await vip.locator('details:has(#vipPassPreviewCanvas) > summary').click();
await vip.locator('#vipPassPreviewCanvas').scrollIntoViewIfNeeded();
await vip.waitForFunction(() => document.getElementById('vipPassPreviewCanvas').getContext('2d').getImageData(540, 960, 1, 1).data[3] === 255);
const home = await open('/', { viewport: { width: 390, height: 844 } });
const dial = () => home.evaluate(() => getComputedStyle(document.querySelector('.dth-speed-dial')).visibility);
const out = { before, after: await drawn(vip), closed: await dial() };
await home.click('#dthMenuToggleBtn');
await home.waitForFunction(() => document.body.classList.contains('dth-overlay-open'));
out.open = await dial();
await home.keyboard.press('Escape');
await home.waitForFunction(() => !document.body.classList.contains('dth-overlay-open'));
out.closedAgain = await dial();
return out;
""")
    assert result == {"before": 0, "after": 255, "closed": "visible", "open": "hidden", "closedAgain": "visible"}
