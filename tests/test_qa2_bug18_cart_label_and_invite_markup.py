"""QA report 2026-12-25, BUG-18.

(1) `#headerCartBtn` read "Giỏ hàng 00/10": the hidden number badge and the "0/10" counter were both
    exposed next to the label. The button now has one accessible name, "Giỏ hàng (N trên 10 sản phẩm)",
    and both counters are aria-hidden (they are visual only).
(2) `extract_invite_code('<b>xx</b>')` stripped the angle brackets and returned a valid-looking code
    'bxxb'. Anything containing `<` or `>` is now rejected, including by the two callers that used to
    fall back to the raw text when it returned nothing.
"""
import json

import pytest

from tests.browser_helpers import run_in_browser
from utils import extract_invite_code


# ---------- (2) invite code --------------------------------------------------------------------
@pytest.mark.parametrize("raw", [
    "<b>xx</b>", "<script>alert(1)</script>", "ABCD<1234", "ABCD>1234", "--<b>ABCD</b>--",
    "https://example.com/?code=ABCD1234&x=<b>",
])
def test_markup_is_rejected_outright(raw):
    assert extract_invite_code(raw) == ""


@pytest.mark.parametrize("raw, expected", [
    ("ABCD1234", "ABCD1234"),
    ("  ab-cd_12  ", "ab-cd_12"),
    ("-- XYZ789 --", "XYZ789"),
    ("https://example.com/invite?code=QWER1234&utm=1", "QWER1234"),
    ("mã mời: ABCD1234", "mmiABCD1234"),  # old, unchanged behaviour: only the markup case is new
    ("", ""),
    (None, ""),
])
def test_ordinary_codes_behave_as_before(raw, expected):
    assert extract_invite_code(raw) == expected


def test_bundle_child_does_not_fall_back_to_the_raw_markup():
    from services.bundle_service import _validate_and_resolve_child_target

    item = {"service_type": "chungsuc", "package_name": "QA"}
    with pytest.raises(ValueError, match="mã mời"):
        _validate_and_resolve_child_target(item, 0, {"code": "<b>xx</b>"})
    with pytest.raises(ValueError, match="mã mời"):
        _validate_and_resolve_child_target(item, 0, {"code": "<b>ABCD1234</b>"})
    assert _validate_and_resolve_child_target(item, 0, {"code": "ABCD1234"})["code"] == "ABCD1234"


def test_gift_reward_target_rejects_markup_for_chungsuc():
    from routes.orders import _validate_and_clean_reward_target

    ok, cleaned, msg = _validate_and_clean_reward_target("chungsuc", "<b>xx</b>")
    assert ok is False and cleaned == "" and msg
    ok, cleaned, _ = _validate_and_clean_reward_target("chungsuc", "ABCD1234")
    assert ok is True and cleaned == "ABCD1234"


# ---------- (1) cart button --------------------------------------------------------------------
def _probe(path, items):
    return run_in_browser("""
const page = await open(%s);
await page.evaluate((items) => localStorage.setItem('dth_cart_items', JSON.stringify(items)), %s);
await page.reload({ waitUntil: 'load' });
await page.evaluate(() => { window.dispatchEvent(new Event('pageshow')); if (typeof renderCartBadge === 'function') renderCartBadge(); });
const btn = page.locator('#headerCartBtn');
const read = async () => ({
  label: await btn.getAttribute('aria-label'),
  badgeHidden: await page.locator('#headerCartBadge').getAttribute('aria-hidden'),
  counterHidden: await page.locator('#headerCartBtn .bento-cart-count').getAttribute('aria-hidden'),
  byName: await page.getByRole(%s, { name: /^Giỏ hàng \\(\\d+ trên 10 sản phẩm\\)$/ }).count(),
});
return await read();
""" % (json.dumps(path), json.dumps(items), json.dumps("button" if path == "/" else "link")))


@pytest.mark.parametrize("path", ["/", "/tra-cuu"])
def test_cart_button_has_one_accessible_name_when_empty(path):
    seen = _probe(path, [])
    assert seen["label"] == "Giỏ hàng (0 trên 10 sản phẩm)"
    assert seen["badgeHidden"] == "true" and seen["counterHidden"] == "true"
    assert seen["byName"] == 1


@pytest.mark.parametrize("path", ["/", "/tra-cuu"])
def test_cart_label_follows_the_item_count(path):
    seen = _probe(path, [{"id": i} for i in range(3)])
    assert seen["label"] == "Giỏ hàng (3 trên 10 sản phẩm)", seen
