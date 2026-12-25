"""New DTHub logo (Dec 2026): blue tile-grid mark with a lightning bolt, plus the "DT" + yellow "Hub" pill wordmark.

The mark lives in static/brand/dthub-mark.svg; favicon / PWA icons / the OG emblem are exports of the same artwork.
These tests pin where it appears and that the old "D" glyph logo is gone.
"""
import io
import json
import pathlib
import re

import pytest
from PIL import Image

from app import app
from tests.admin_helpers import seed_admin_session
from tests.browser_helpers import run_in_browser

ROOT = pathlib.Path(__file__).resolve().parent.parent
BLUE = (0x2E, 0x5A, 0xF1)
OLD_GLYPH = "M6.5 7.5h7.4c4.9 0 8.1 3.4 8.1 8.5s-3.2 8.5-8.1 8.5H6.5v-17z"


def _px_close(px, rgb, tol=40):
    return all(abs(int(a) - b) <= tol for a, b in zip(px[:3], rgb))


# ---- files ---------------------------------------------------------------------------------------------------------

def test_svg_mark_is_the_new_logo_and_favicon_matches():
    mark = (ROOT / "static/brand/dthub-mark.svg").read_text(encoding="utf-8")
    assert mark.lstrip().startswith("<svg") and "#2E5AF1" in mark and "#F9BF2B" in mark and OLD_GLYPH not in mark
    assert (ROOT / "static/favicon.svg").read_text(encoding="utf-8") == mark
    assert len(mark) < 6000, "the logo SVG should stay tiny (it is requested on every page)"


@pytest.mark.parametrize("path,size,opaque", [
    ("static/favicon.png", (64, 64), False),
    ("static/apple-touch-icon.png", (180, 180), True),
    ("static/icons/icon-192.png", (192, 192), True),
    ("static/icons/icon-512.png", (512, 512), True),
    ("static/icons/icon-maskable-512.png", (512, 512), True),
    ("static/brand/dthub-mark-256.png", (256, 256), False),
    ("private_assets/brand/dthub-mark-256.png", (256, 256), False),
])
def test_exported_icons_have_the_right_size_and_show_the_new_artwork(path, size, opaque):
    im = Image.open(ROOT / path).convert("RGBA")
    assert im.size == size
    assert (im.getchannel("A").getextrema()[0] == 255) == opaque, "iOS/PWA icons are opaque; favicon/mark are transparent"
    blue = sum(1 for px in im.resize((32, 32)).getdata() if _px_close(px, BLUE) and px[3] > 200)
    assert blue > 60, f"{path} does not contain the logo's blue body"


def test_maskable_icon_keeps_the_logo_inside_the_safe_zone():
    im = Image.open(ROOT / "static/icons/icon-maskable-512.png").convert("RGB")
    w = im.width
    ring = [im.getpixel((x, y)) for x in range(0, w, 8) for y in range(0, w, 8)
            if ((x - w / 2) ** 2 + (y - w / 2) ** 2) ** 0.5 > w * 0.4]
    assert all(px == (255, 255, 255) for px in ring), "logo pixels fall outside the 80% maskable safe circle"


def test_favicon_ico_holds_all_classic_sizes():
    ico = Image.open(ROOT / "static/favicon.ico")
    assert {(16, 16), (32, 32), (48, 48), (64, 64)} <= set(ico.info["sizes"])


def test_no_template_still_draws_the_old_glyph_logo():
    leftovers = [str(p.relative_to(ROOT)) for p in (ROOT / "templates").rglob("*.html") if OLD_GLYPH in p.read_text(encoding="utf-8")]
    assert leftovers == []


# ---- rendered pages -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["/", "/tra-cuu", "/blog"])
def test_public_header_drawer_and_footer_use_the_new_mark_and_wordmark(path):
    html = app.test_client().get(path).get_data(as_text=True)
    assert html.count('class="dthub-mark-img"') >= 2, "header and drawer should both carry the mark"
    assert 'src="/static/brand/dthub-mark.svg"' in html
    assert '<span class="dthub-wm">DT<span class="dthub-wm-hub">Hub</span></span>' in html
    assert "bento-star-mark" not in html and "dth-service-header-star" not in html


def test_admin_sidebar_and_login_use_the_new_mark():
    client = seed_admin_session(app.test_client())
    side = client.get("/admin/dashboard").get_data(as_text=True)
    assert 'class="sidebar-brand-icon dthub-brand-mark dthub-mark-holder"' in side and "dthub-mark-img" in side
    login = app.test_client().get("/admin/login").get_data(as_text=True)
    assert "dthub-mark-img" in login and "dthub-svg-bg" not in login


def test_brand_assets_are_served_with_the_right_types():
    client = app.test_client()
    res = client.get("/static/brand/dthub-mark.svg")
    assert res.status_code == 200 and res.mimetype == "image/svg+xml"
    assert client.get("/favicon.ico").status_code == 200 and client.get("/static/brand/dthub-mark-256.png").mimetype == "image/png"
    manifest = json.loads(client.get("/static/manifest.webmanifest").get_data(as_text=True))
    assert any(i["sizes"] == "512x512" and i.get("purpose") == "maskable" for i in manifest["icons"])


# ---- looks (real browser) --------------------------------------------------------------------------------------------

_LOOK = r"""
const page = await open('/', { viewport: { width: %(w)d, height: 900 } });
await page.evaluate((t) => { localStorage.setItem('dth:theme', t); }, %(theme)r);
await page.reload({ waitUntil: 'load' });
await page.waitForTimeout(600);
return await page.evaluate(() => {
  const img = document.querySelector('header .brand-link .dthub-mark-img');
  const box = img.getBoundingClientRect();
  const title = document.querySelector('header .brand-title');
  const hub = title.querySelector('.dthub-wm-hub'); const hs = getComputedStyle(hub);
  const tb = title.getBoundingClientRect(); const hb = hub.getBoundingClientRect();
  const ok = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.right <= innerWidth && r.left >= 0; };
  return { loaded: img.complete && img.naturalWidth > 0, w: Math.round(box.width), h: Math.round(box.height),
    text: title.textContent.replace(/\s+/g, ''), hubBg: hs.backgroundColor, hubFg: hs.color, titleVisible: ok(title), markVisible: ok(img),
    pillInsideTitle: hb.right <= tb.right + 1 && hb.left >= tb.left - 1,
    holderBg: getComputedStyle(img.parentElement).backgroundColor, holderBorder: getComputedStyle(img.parentElement).borderTopWidth };
});
"""


@pytest.mark.parametrize("width", [1440, 390])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_header_logo_renders_cleanly_in_both_themes_and_viewports(width, theme):
    seen = run_in_browser(_LOOK % {"w": width, "theme": theme})
    assert seen["loaded"] and seen["markVisible"] and seen["titleVisible"], seen
    assert 30 <= seen["w"] <= 52 and seen["w"] == seen["h"], seen
    assert seen["text"] == "DTHub" and seen["pillInsideTitle"], seen
    assert seen["hubBg"] == "rgb(252, 235, 137)" and seen["hubFg"] == "rgb(21, 26, 38)", seen
    assert seen["holderBg"] == "rgba(0, 0, 0, 0)" and seen["holderBorder"] == "0px", "the old yellow tile around the mark is gone"


# ---- OG image ---------------------------------------------------------------------------------------------------------

def test_dynamic_og_image_carries_the_new_emblem():
    from services.og_image import render_og_png
    im = Image.open(io.BytesIO(render_og_png(title="Tang Hot", subtitle="x", price="10.000d", og_type="service"))).convert("RGB")
    assert im.size == (1200, 630)
    emblem = im.crop((72, 68, 128, 124))
    blue = sum(1 for px in emblem.getdata() if _px_close(px, BLUE, 45))
    assert blue > 400, "the 56px emblem should be mostly the logo's blue"
    white = sum(1 for px in emblem.getdata() if px == (255, 255, 255))
    assert white < 100, "the old white tile with a purple D must be gone"
