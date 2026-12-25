"""The menu shows "Hạng VIP hiện tại" only for the phone linked to the signed-in account."""
import json

import pytest

from tests.browser_helpers import run_in_browser

BODY = r"""
const phone = %s;
const me = phone === null ? {ok: true, authenticated: false, user: null}
  : {ok: true, authenticated: true, user: {id: 1, display_name: 'QA', phone, email: ''}};
const page = await open('/', {
  viewport: {width: 390, height: 844},
  storageState: {cookies: [], origins: [{origin: base, localStorage: [
    {name: 'dth_last_zalo', value: '0900000001'}, {name: 'dth:theme', value: 'dark'}]}]},
  mock: {'/api/auth/me': r => r.fulfill({json: me}),
    '/api/vip/check': r => { const p = new URL(r.request().url()).searchParams.get('phone');
      return r.fulfill({json: {ok: true, success: true, vip_enabled: true, phone: p, tier_name: 'Hạng thử', discount_pct: 5}}); }},
});
const rank = () => page.evaluate(() => { const b = document.getElementById('dthDrawerVipRank');
  return b.hidden ? null : document.getElementById('dthDrawerVipRankText').textContent; });
await page.evaluate(p => handleHomeVipLookupSubmit(p, {silent: true}), phone || '0900000001');
await page.waitForFunction(() => gHomeVipLastCheck);
const out = {own: await rank()};
await page.evaluate(() => handleHomeVipLookupSubmit('0900000003', {silent: true}));
await page.waitForFunction(() => gHomeVipActivePhone === '0900000003');
out.afterOtherLookup = await rank();
await page.click('#dthMenuToggleBtn');
out.close = await page.$eval('#dthDrawerCloseBtn', e => { const c = getComputedStyle(e); return c.color !== c.backgroundColor && c.backgroundColor !== 'rgb(255, 255, 255)'; });
return out;
"""


@pytest.mark.parametrize("account_phone", [None, "", "0900000002"], ids=["guest", "no-linked-phone", "linked"])
def test_rank_card_follows_the_account_phone(account_phone):
    seen = run_in_browser(BODY % json.dumps(account_phone))
    if account_phone:
        assert seen["own"] and "002" in seen["own"] and "Hạng thử" in seen["own"]
        assert seen["afterOtherLookup"] == seen["own"], "looking up another number must not replace the account's rank"
    else:
        assert seen["own"] is None and seen["afterOtherLookup"] is None
    assert seen["close"], "the close button must stay readable in the dark theme"
