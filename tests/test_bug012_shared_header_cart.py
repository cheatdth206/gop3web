"""BUG-012: the cart count differed between pages, and 404 pages had no cart or menu at all."""
import re

import pytest

from app import app
from tests.browser_helpers import run_in_browser

PAGES = ["/", "/tra-cuu", "/danh-gia", "/blog", "/status", "/dac-quyen-vip", "/terms", "/mod-aov",
         "/hashtag-xu-huong", "/khong-co-trang-nay", "/viet-caption-ai"]


@pytest.mark.parametrize("path", ["/khong-co-trang-nay", "/viet-caption-ai"])
def test_404_and_switched_off_tools_use_the_shared_header(path):
    client = app.test_client()
    res = client.get(path)
    html = res.get_data(as_text=True)
    assert res.status_code == 404
    assert 'id="headerCartBtn"' in html and 'id="dthMenuToggleBtn"' in html
    assert len(re.findall(r"<h1[ >]", html)) == 1

    embedded = client.get(path + "?embed=1")
    assert embedded.status_code == 404
    assert 'id="headerCartBtn"' not in embedded.get_data(as_text=True)


def test_unknown_api_path_still_answers_json():
    res = app.test_client().get("/api/khong-co-that")
    assert res.status_code == 404 and res.is_json


@pytest.mark.parametrize("width", [390, 1280])
def test_every_page_shows_the_same_count(width):
    seen = run_in_browser("""
const page = await open('/tra-cuu', { viewport: { width: %d, height: 850 } });
const look = () => page.evaluate(() => {
  const btn = document.getElementById('headerCartBtn');
  const count = btn.querySelector('.bento-cart-count');
  const a = btn.getBoundingClientRect(), b = count ? count.getBoundingClientRect() : { width: 0 };
  return {
    text: btn.innerText.replace(/\\s+/g, ' ').trim().replace('Giỏ hàng ', ''),
    onButton: b.width > 0 && b.right > a.left && b.left < a.right && b.bottom > a.top && b.top < a.bottom,
    overflow: document.documentElement.scrollWidth - innerWidth,
  };
});
const out = {};
for (const path of %r) {
  await page.evaluate(() => localStorage.removeItem('dth_cart_items'));
  await page.goto(base + path);
  await page.waitForFunction(() => document.readyState === 'complete');
  out[path] = [await look()];
  await page.evaluate(() => localStorage.setItem('dth_cart_items', JSON.stringify([1, 2, 3].map((i) => (
    { cart_item_id: 'qa' + i, service_type: 'hotlike', package_id: 'hot_2k', quantity: 1 })))));
  await page.reload();
  out[path].push(await look());
}
// Another tab changes the cart while this page is open.
await page.goto(base + '/tra-cuu');
const other = await page.context().newPage();
await other.goto(base + '/status');
await other.evaluate(() => localStorage.setItem('dth_cart_items', '[{}]'));
await page.waitForFunction(() => document.querySelector('.bento-cart-count').textContent === '1/10');
return out;
""" % (width, PAGES))
    for path, (empty, filled) in seen.items():
        assert (empty["text"], filled["text"]) == ("0/10", "3/10"), path
        assert filled["onButton"] and filled["overflow"] <= 0, (path, filled)
