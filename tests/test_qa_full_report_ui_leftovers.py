"""UI leftovers found when re-checking QA_FULL_REPORT in a real browser (source-level guards)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = ROOT / "static" / "css"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_reduced_motion_does_not_reset_transform_of_whole_landing_page():
    # `transform: none !important` on `*` also pulled the off-screen skip link into view.
    src = _read("static/css/landing_refresh.css")
    block = src[src.index("18. REDUCED MOTION"):]
    block = block[:block.index("}", block.index("::after"))]
    assert not re.search(r"transform:\s*none\s*!important", block)


def test_hidden_gift_hint_is_not_forced_visible():
    src = _read("static/css/bento_storefront.css")
    rule = next(l for l in src.splitlines() if "#hotLikeQuantityPolicy,.footer-desc)" in l)
    assert ':not([hidden],[style*="display: none"]' in rule


def test_mxh_disabled_filter_pills_stay_readable():
    js = _read("static/js/app.js")
    assert '"0.35"' not in re.search(r"function updateMxhFilterBadges.*?\n}\n", js, re.S).group(0)


def test_selected_mxh_code_badge_contrast_in_dark_theme():
    src = _read("static/css/bento_storefront.css")
    assert ".mxh-radio-row:is(.is-selected,[aria-checked=\"true\"]) .mxh-radio-code{background:#4F46E5" in src


def test_closed_service_notice_button_and_admin_link_hit_area():
    assert ".dth-closed-service-notice .action-btn{" in _read("static/css/bento_storefront.css")
    assert "#mapleDashboardReactRoot a.group" in _read("static/css/dashboard_maple.css")
