"""BUG-013: the cart quantity controls wrapped onto several rows and needed a separate "Cập nhật"."""
import pytest

from tests.browser_helpers import run_in_browser

OPEN_CART = r"""
const quotes = [], bodies = [];
const start = (opts = {}, qty = 2500) => open(null, {
  viewport: { width: 390, height: 844 }, ...opts,
  mock: { '/api/cart/quote': async (r) => {
    const { items } = r.request().postDataJSON();
    quotes.push(items[0].quantity);
    const rows = items.map((it, index) => ({ index, eligible: true, amount: it.quantity * 2 }));
    await r.fulfill({ json: { ok: true, items: rows, total_amount: rows.reduce((s, x) => s + x.amount, 0) } });
  } },
}).then(async (page) => {
  await page.addInitScript(([q, scale]) => {
    if (sessionStorage.getItem('seeded')) return;
    sessionStorage.setItem('seeded', '1');
    localStorage.setItem('dth:font-scale', scale);
    localStorage.setItem('dth_cart_items', JSON.stringify([
      { id: 'a', service_type: 'hotlike', service_key: 'fire', quantity: q, uid: '123456789', target: '123456789', title: 'Hot lửa (không phải like khoảnh khắc)', raw_amount: q * 2, amount: q * 2 },
      { id: 'b', service_type: 'locket', package_type: 'no_dns', username: 'qa_user', target: 'qa_user', title: 'Locket', quantity: 1, raw_amount: 9000, amount: 9000 },
    ]));
  }, [qty, opts.scale || '1']);
  await page.goto(base + '/?tab=hotlike');
  await page.waitForFunction(() => typeof openCartModal === 'function' && document.querySelector('input[name="hotLikeService"]'));
  await page.evaluate(() => {
    document.querySelectorAll('input[name="hotLikeService"]').forEach((r) => { r.disabled = false; r.dataset.maintenance = 'false'; });
    openCartModal();
  });
  await page.waitForFunction(() => !document.getElementById('btnCheckoutCartBatch').disabled);
  return page;
});
const saved = (page) => page.evaluate(() => JSON.parse(localStorage.getItem('dth_cart_items')).map((i) => i.quantity));
const locked = (page) => page.locator('#btnCheckoutCartBatch').isDisabled();
const ready = (page) => page.waitForFunction(() => !document.getElementById('btnCheckoutCartBatch').disabled);
"""


@pytest.mark.parametrize("width", [320, 360, 390])
@pytest.mark.parametrize("scale", ["1", "1.3"])
def test_stepper_stays_on_one_row(monkeypatch, width, scale):
    monkeypatch.setenv("FEATURE_A11Y_THEME_AND_FONT_SCALE", "true")
    seen = run_in_browser(OPEN_CART + """
const page = await start({ viewport: { width: %d, height: 780 }, reducedMotion: 'reduce', scale: '%s' }, 1234567);
await page.waitForTimeout(500);
return page.evaluate(() => {
  const input = document.querySelector('#cartItemsList input[type="number"]');
  const row = input.closest('.dth-cart-item');
  const parts = [...input.parentElement.children].map((e) => e.getBoundingClientRect());
  const box = row.getBoundingClientRect();
  const ctx = document.createElement('canvas').getContext('2d');
  const css = getComputedStyle(input);
  ctx.font = `${css.fontWeight} ${css.fontSize} ${css.fontFamily}`;
  return {
    scale: getComputedStyle(document.documentElement).getPropertyValue('--font-scale').trim(),
    wideEnough: input.parentElement.getBoundingClientRect().width >= 200,
    labels: [...input.parentElement.children].map((e) => e.textContent.trim()),
    sameRow: Math.max(...parts.map((r) => r.top)) < Math.min(...parts.map((r) => r.bottom)),
    inside: parts.every((r) => r.left >= box.left && r.right <= box.right),
    touch: Math.min(...parts.map((r) => Math.min(r.width, r.height))),
    numberFits: ctx.measureText(input.value).width <= input.clientWidth - parseFloat(css.paddingLeft) - parseFloat(css.paddingRight),
    overflow: document.querySelector('#cartModal .modal-card').scrollWidth - document.querySelector('#cartModal .modal-card').clientWidth,
  };
});
""" % (width, scale))
    assert seen == {"scale": scale, "labels": ["−", "", "+"], "wideEnough": True, "sameRow": True, "inside": True,
                    "touch": seen["touch"], "numberFits": True, "overflow": 0}
    assert seen["touch"] >= 43.5


def test_changes_are_saved_once_after_the_last_one():
    seen = run_in_browser(OPEN_CART + r"""
const page = await start();
const out = {};
const plus = page.getByRole('button', { name: 'Tăng số lượng' });
const input = page.locator('#cartItemsList input[type="number"]');
quotes.length = 0;
for (let i = 0; i < 3; i++) await plus.click({ delay: 0 });
out.early = [await input.inputValue(), await saved(page), await locked(page)];
await page.waitForFunction(() => JSON.parse(localStorage.getItem('dth_cart_items'))[0].quantity === 2503);
await ready(page);
out.quotes = [...quotes];
out.title = await page.locator('.dth-cart-item-title').first().innerText();

// Typing: a half-typed number is neither saved nor reported, and the field keeps the focus.
await input.click();
await input.press('Control+a');
await input.pressSequentially('3');
await page.waitForTimeout(700);
out.half = [await input.inputValue(), await saved(page), await locked(page), await page.locator('.toast, .dth-toast, .toast-notification').filter({ hasText: 'số nguyên từ' }).count()];
await input.pressSequentially('000');
await page.waitForFunction(() => JSON.parse(localStorage.getItem('dth_cart_items'))[0].quantity === 3000);
out.focused = await page.evaluate(() => document.activeElement.type);
await ready(page);
await page.keyboard.type('5');
await page.waitForFunction(() => JSON.parse(localStorage.getItem('dth_cart_items'))[0].quantity === 30005);
await ready(page);

// Leaving the field with an impossible number puts the saved one back.
await input.press('Control+a');
await input.pressSequentially('7');
await input.press('Tab');
await page.waitForFunction(() => document.querySelector('#cartItemsList input[type="number"]').value === '30005');
await ready(page);
out.end = await saved(page);

// The other rows stay usable while a change is waiting to be saved.
await input.press('Control+a');
await input.pressSequentially('4000');
await page.locator('.dth-cart-item[data-cart-idx="1"] > .dth-cart-remove-btn').click();
await page.waitForFunction(() => { const c = JSON.parse(localStorage.getItem('dth_cart_items')); return c.length === 1 && c[0].quantity === 4000; });
return out;
""")
    assert seen["early"] == ["2503", [2500, 1], True]
    assert seen["quotes"] == [2503]
    assert "2.503 like" in seen["title"]
    assert seen["half"] == ["3", [2503, 1], True, 0]
    assert seen["focused"] == "number"
    assert seen["end"] == [30005, 1]
