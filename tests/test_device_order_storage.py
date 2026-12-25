"""Orders remembered by the browser: one list, a 30-day limit and a button that erases it."""
import json

from routes import auth
from tests.browser_helpers import run_in_browser


def test_old_lists_are_merged_and_expire_after_30_days():
    seen = run_in_browser(r"""
const page = await open('/tra-cuu');
await page.evaluate(() => {
  const day = 864e5, put = (k, v) => localStorage.setItem(k, JSON.stringify(v));
  put('dth_recent_orders_v1', [{ order_id: 'NEW1', saved_at: Date.now() - 29 * day }, { order_id: 'OLD1', saved_at: Date.now() - 31 * day }]);
  put('dth_my_orders', [{ order_id: 'new1' }, { order_id: 'MY1', package_name: 'Locket' }]);
  put('dth_recent_orders', [{ order_code: 'MY1' }, null, 'x']);
  localStorage.setItem('dth_user_orders', '{broken');
});
await page.reload();
const state = () => page.evaluate(() => ({
  codes: JSON.parse(localStorage.getItem('dth_recent_orders_v1') || '[]').map((o) => o.order_id || o.order_code),
  legacy: ['dth_my_orders', 'dth_recent_orders', 'dth_user_orders'].filter((k) => localStorage.getItem(k) !== null),
}));
const out = { merged: await state() };
await page.evaluate(() => {
  dthRecentOrders.save({ order_id: 'MY1', status: 'PAID' });
  for (let i = 0; i < 20; i++) dthRecentOrders.save({ order_id: 'X' + i });
  dthRecentOrders.remove('x19');
});
const kept = (await state()).codes;
out.kept = [kept.length, kept[0]];
const home = await open('/');
await home.evaluate(() => { saveRecentOrder({ order_id: 'HL9', status: 'PAID', amount: 1000 }); });
out.home = await home.evaluate(() => [getStoredMyOrders().map((o) => o.order_id), Object.keys(localStorage).filter((k) => /_orders/.test(k))]);
return out;
""")
    assert seen == {
        "merged": {"codes": ["NEW1", "MY1"], "legacy": []},
        "kept": [14, "X18"],
        "home": [["HL9"], ["dth_recent_orders_v1"]],
    }


def test_account_button_erases_customer_data(monkeypatch):
    user = {"id": 987654, "display_name": "QA", "session_provider": "email", "phone": "", "avatar_url": "", "email": ""}
    monkeypatch.setattr(auth, "get_current_user", lambda *a, **k: user)
    seen = run_in_browser(r"""
const page = await open('/tai-khoan');
await page.evaluate(() => {
  for (const [k, v] of Object.entries({
    dth_recent_orders_v1: '[{"order_id":"A1"}]', dth_cart_items: '[]', dth_last_zalo: '0900000000', dth_saved_email: 'qa@example.test',
    dthPaidOrder: '{}', 'dth:theme': 'dark', 'dth:font-scale': '1.15', dth_currency_v1: 'VND', other_site_key: '1',
  })) localStorage.setItem(k, v);
  sessionStorage.setItem('dth_pending_order', '{}');
});
let cleared = 0;
page.on('request', (r) => { if (r.url().endsWith('/api/tra-cuu/clear')) cleared++; });
const button = page.getByRole('button', { name: 'Xóa dữ liệu trên thiết bị này' });
const customer = () => page.evaluate(() => ['dth_recent_orders_v1', 'dth_cart_items', 'dth_last_zalo', 'dth_saved_email', 'dthPaidOrder'].filter((k) => localStorage.getItem(k) !== null).length + (sessionStorage.getItem('dth_pending_order') ? 1 : 0));
page.once('dialog', (d) => d.dismiss());
await button.click();
const cancelled = await customer();
page.once('dialog', (d) => d.accept());
await button.click();
await page.getByText('Đã xóa dữ liệu trên thiết bị này.').waitFor();
return { cancelled, after: await customer(), cleared,
  settings: await page.evaluate(() => ['dth:theme', 'dth:font-scale', 'dth_currency_v1', 'other_site_key'].map((k) => localStorage.getItem(k))) };
""")
    assert seen == {"cancelled": 6, "after": 0, "cleared": 1, "settings": ["dark", "1.15", "VND", "1"]}, json.dumps(seen)
