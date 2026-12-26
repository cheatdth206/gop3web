"""The admin pages on a phone and an iPad: what the owner's screenshots showed, kept from coming back.

Measured in WebKit when it was fixed: every page and tab at 360, 390, 820, 1024 and 1180 pixels, menu open and
narrow. These checks hold the causes, which a text search can see.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def test_the_narrow_menu_state_is_off_wherever_the_menu_is_a_drawer():
    """Narrow on the wide screen, then the iPad is turned: only the dimmed backdrop came up, never the menu."""
    head = read("templates/admin/base.html")
    line = next(l for l in head.splitlines() if "getItem('dth_admin_sidebar_collapsed')" in l)
    assert "!window.matchMedia('(max-width: 1024px)').matches" in line
    script = read("static/js/admin_core.js")
    assert 'window.matchMedia("(max-width: 1024px)")' in script
    assert "Boolean(collapsed) && !drawerMode.matches" in script
    assert "drawerMode.addEventListener(\"change\"" in script
    assert "window.innerWidth >= 1024" not in script  # the drawer starts AT 1024, so this was off by one


def test_a_row_of_tabs_cannot_widen_the_lumi_page():
    """Safari sizes an automatic grid column by the whole row of tabs; the page then ran off the right edge."""
    rule = re.search(r"\.lumi-admin, \.lumi-admin section \{([^}]*)\}", read("static/css/admin_lumi.css")).group(1)
    assert "grid-template-columns: minmax(0, 1fr)" in rule


def test_wide_blocks_fit_the_smallest_phone():
    assert "minmax(min(340px, 100%), 1fr)" in read("static/css/admin.css")
    assert ".dbh-table-wrap { overflow-x:auto; }" in read("templates/admin/db_health.html")


def test_wide_tables_are_cards_on_a_phone():
    css = read("static/css/admin_phase3.css")
    media = css.index("@media (min-width:768px)")
    assert media < css.index(".admin-wide-data {") and media < css.index("#crmCustomersTable")
    assert "cell.dataset.label = names[index]" in read("static/js/admin_standalone.js")


def test_touch_sizes_reach_the_ipad_too():
    css = read("static/css/admin_nav.css")
    block = css[css.index("@media (max-width: 1024px), (pointer: coarse)"):]
    assert ".btn-topbar-action" in block.split("44px")[0]
