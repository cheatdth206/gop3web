"""BUG-14: admin icons and fonts are served from this site. BUG-16: the hero star is decoration."""
import re

import app as app_mod
from tests.admin_helpers import seed_admin_session
from tests.browser_helpers import admin_storage_state, run_in_browser

ROOT = app_mod.app.root_path


def test_admin_pages_load_no_external_styles_or_fonts():
    client = app_mod.app.test_client()
    pages = {"/admin/login": client.get("/admin/login").get_data(as_text=True)}
    seed_admin_session(client)
    pages["/admin/dashboard"] = client.get("/admin/dashboard").get_data(as_text=True)
    for path, html in pages.items():
        assert "vendor/fontawesome/css/all.min.css" in html, path
        assert not re.search(r"<link[^>]+https?://(?:cdnjs|fonts)\.", html), path


def test_vendored_icon_css_points_only_at_files_that_exist():
    from pathlib import Path

    css = Path(ROOT, "static/vendor/fontawesome/css/all.min.css")
    urls = set(re.findall(r"url\(([^)]+)\)", css.read_text(encoding="utf-8")))
    assert urls and all((css.parent / u).is_file() for u in urls)


def test_dashboard_icons_render_with_every_external_host_blocked():
    client = app_mod.app.test_client()
    seed_admin_session(client)
    result = run_in_browser(r"""
      const p = await open(null, {viewport: {width: 1440, height: 900}, storageState: %s});
      const external = []; p.on('request', r => { const u = new URL(r.url()); if (/^http/.test(u.protocol) && u.origin !== base && /style|font/.test(r.resourceType())) external.push(r.url()); });
      await p.goto(base + '/admin/dashboard', {waitUntil: 'load'});
      await p.waitForFunction(() => document.fonts.check('900 16px "Font Awesome 6 Free"') && [...document.fonts].some(f => /Font Awesome 6 Free/.test(f.family) && f.weight === '900' && f.status === 'loaded'));
      const icon = await p.$$eval('i.fa-solid', els => els.filter(e => e.offsetParent).slice(0, 5).map(e => getComputedStyle(e).fontFamily.includes('Font Awesome 6 Free') && getComputedStyle(e, '::before').content !== 'none'));
      return {external, ok: icon.length > 0 && icon.every(Boolean), body: await p.evaluate(() => [...document.fonts].some(f => /Be Vietnam Pro/.test(f.family) && f.status === 'loaded'))};
    """ % admin_storage_state(client))
    assert result == {"external": [], "ok": True, "body": True}


def test_hero_star_is_hidden_from_assistive_tech_and_outlined():
    result = run_in_browser(r"""
      const p = await open('/', {viewport: {width: 1440, height: 900}});
      return p.$eval('.bento-hero-star', e => ({hidden: !!e.closest('[aria-hidden="true"]'), stroke: parseFloat(getComputedStyle(e).webkitTextStrokeWidth), color: getComputedStyle(e).webkitTextStrokeColor}));
    """)
    assert result == {"hidden": True, "stroke": 2.5, "color": "rgb(15, 23, 42)"}
