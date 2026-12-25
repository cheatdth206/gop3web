"""QA report 2026-12-25, BUG-10: 25 of 36 admin pages had no <h1> (the topbar title was an <h2>).

`admin/base.html` now renders the page title as the one <h1>. Eight standalone pages and `qr_cards.html`
all extend that base and used to add their own <h1>, so those section titles are <h2> now (styles follow).
"""
import re

import pytest

from app import app
from tests.admin_helpers import seed_admin_session
from tests.browser_helpers import admin_storage_state, run_in_browser


def _admin_pages():
    skip = {"/admin/login", "/admin/2fa-setup", "/admin/logout"}
    return sorted(r.rule for r in app.url_map.iter_rules()
                  if r.rule.startswith("/admin") and "GET" in r.methods and "<" not in r.rule
                  and not r.rule.startswith("/admin/api") and r.rule not in skip)


def test_every_admin_page_has_exactly_one_h1():
    client = seed_admin_session(app.test_client())
    checked, bad = 0, []
    for path in _admin_pages():
        res = client.get(path)
        if res.status_code != 200 or "text/html" not in res.content_type:
            continue
        checked += 1
        html = res.get_data(as_text=True)
        count = len(re.findall(r"<h1\b", html))
        if count != 1:
            bad.append((path, count))
    assert checked >= 30, f"only {checked} admin pages were rendered"
    assert bad == []


@pytest.mark.parametrize("path", ["/admin/dashboard", "/admin/customers", "/admin/vouchers", "/admin/settings"])
def test_the_h1_is_the_visible_topbar_title_with_its_old_look(path):
    client = seed_admin_session(app.test_client())
    seen = run_in_browser("""
const page = await open(%r, { storageState: %s });
const h1 = page.locator('h1');
await h1.first().waitFor();
return await h1.evaluateAll((els) => els.map((e) => {
  const s = getComputedStyle(e);
  return { id: e.id, text: e.textContent.trim(), size: parseFloat(s.fontSize), weight: Number(s.fontWeight), visible: !!(e.offsetWidth || e.offsetHeight) };
}));
""" % (path, admin_storage_state(client)))
    assert len(seen) == 1 and seen[0]["id"] == "adminPageTitle" and seen[0]["visible"]
    assert seen[0]["text"], "empty page title"
    # Same look as the <h2> it replaces (14px / 700 in admin_nav.css).
    assert seen[0]["size"] == 14 and seen[0]["weight"] == 700, seen[0]


def test_qr_cards_section_title_no_longer_competes_with_the_page_h1():
    html = open("templates/admin/qr_cards.html", encoding="utf-8").read()
    assert "<h1" not in html and '<h2 id="qrCatalogHeading"' in html


def test_standalone_pages_keep_their_heading_styles_after_the_demotion():
    css = open("static/css/admin_standalone.css", encoding="utf-8").read()
    assert ".admin-standalone :is(h1, h2)" in css
    for name in ("affiliate", "audit_logs", "backup", "blog_posts", "ctv_codes", "landing_pages", "leads", "short_links"):
        html = open(f"templates/admin/{name}.html", encoding="utf-8").read()
        assert '<h2 id="adminStandaloneHeading"' in html and "<h1" not in html, name
