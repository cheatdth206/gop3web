"""BUG-004: quote, checkout and the add-to-cart buttons must agree on what a valid target is."""
import pytest

import app as app_module
import models
from routes import orders
from tests.browser_helpers import run_in_browser

MXH = {"platform": "tiktok", "name": "Tim TikTok", "min": 10, "max": 100000, "price_per_unit": 10, "active": True}


@pytest.fixture
def cfg(monkeypatch):
    configuration = {
        "services_enabled": dict.fromkeys(("hotlike", "chungsuc", "locket", "mxh", "premium"), True),
        "chungsuc_packages": {"full_3_ruong": {"name": "Full 3 rương", "price": 20000, "turns": 340}},
        "locket_packages": {"no_dns": {"name": "Basic", "price": 10000, "enabled": True}},
        "premium_services": {
            "netflix": {"active": True, "name": "Netflix", "packages": {"m": {"active": True, "name": "1 tháng", "price": 75000}}},
            "canva": {"active": True, "name": "Canva", "packages": {"m": {"active": True, "name": "1 tháng", "price": 50000}}},
        },
    }
    monkeypatch.setattr(orders, "_load_cart_pricing_config", lambda: configuration)
    monkeypatch.setattr(orders, "_get_resolved_services_enabled", lambda c: c["services_enabled"])
    monkeypatch.setattr(orders, "check_service_active", lambda key: (True, None))
    monkeypatch.setattr(orders, "check_upstream_balance_guard", lambda *a, **k: (True, ""))
    monkeypatch.setattr(orders, "get_autonanh_service_status", lambda *a, **k: {})
    from services import partner_tiers, partners, revenue_automation, tangtim_client
    monkeypatch.setattr(partners, "get_cached_autonanh_service_status", lambda *a, **k: {})
    monkeypatch.setattr(models, "get_hotlike_maintenance_state", lambda *a, **k: {})
    monkeypatch.setattr(partner_tiers, "enabled", lambda _cfg: False)
    monkeypatch.setattr(revenue_automation, "get_public_stock_availability", lambda: {"ok": True, "by_premium_key": {}})
    monkeypatch.setattr(tangtim_client, "canonical_mxh_services_by_id", lambda _cfg: {"1": MXH})
    monkeypatch.setattr(tangtim_client, "is_mxh_service_tangtim_ready", lambda *a, **k: True)
    monkeypatch.setattr(tangtim_client, "resolve_tangtim_service_id", lambda *a, **k: 1)
    return configuration


BASE = {
    "hotlike": {"service_type": "hotlike", "service_key": "fire", "quantity": 2000},
    "chungsuc": {"service_type": "chungsuc", "package_id": "full_3_ruong"},
    "locket": {"service_type": "locket", "package_type": "no_dns"},
    "mxh": {"service_type": "mxh", "service_id": "1", "quantity": 1000},
    "netflix": {"service_type": "premium", "platform": "netflix", "package_id": "m"},
    "canva": {"service_type": "premium", "platform": "canva", "package_id": "m"},
}

BAD = [
    *(("hotlike", {"uid": uid}) for uid in ("12ab", "1", "<b>x</b>", "", "1" * 26, "１２３４５")),
    ("chungsuc", {"code": "ab"}), ("chungsuc", {"code": "<b>x</b>"}),
    ("locket", {"username": "<b>x</b>"}), ("locket", {"username": "locket.cam"}), ("locket", {"target": ""}),
    ("mxh", {"link": "javascript:alert(1)"}), ("mxh", {"link": "<b>x</b>"}), ("mxh", {"link": ""}),
    ("mxh", {"link": "https://www.facebook.com/abc"}), ("mxh", {"link": "https://example.com/abc"}),
    ("netflix", {"target": ""}), ("netflix", {"target": "<b>x</b>"}), ("canva", {"target": "khong-phai-email"}),
]
GOOD = [
    ("hotlike", {"uid": "123456789"}), ("hotlike", {"uid": "12345 6789"}),
    ("hotlike", {"uid": "", "target": "Người nhận nhập sau", "is_gift": True}),
    ("chungsuc", {"code": "ABCD1234"}), ("locket", {"username": "qa_user"}),
    ("locket", {"username": "https://locket.cam/qa_user"}),
    ("mxh", {"link": "https://www.tiktok.com/@qa/video/123"}), ("mxh", {"link": "@qa.user"}),
    ("netflix", {"target": "qa_account"}), ("canva", {"target": "qa@example.com"}),
]


def quote(*items):
    response = app_module.app.test_client().post("/api/cart/quote", json={"items": list(items)})
    assert response.status_code == 200, response.get_json()
    return response.get_json()


@pytest.mark.parametrize("kind,target", BAD)
def test_quote_rejects_what_checkout_would_reject(cfg, kind, target):
    item = {**BASE[kind], **target}
    data = quote(item)
    row = data["items"][0]
    assert row["eligible"] is False and row["code"] == "INVALID_TARGET" and row["error"]
    assert data["total_amount"] is None
    with pytest.raises(ValueError) as exc:
        orders.calculate_cart_item_server(cfg, item)
    assert str(exc.value) == row["error"]


@pytest.mark.parametrize("kind,target", GOOD)
def test_quote_accepts_valid_targets(cfg, kind, target):
    row = quote({**BASE[kind], **target})["items"][0]
    assert row["eligible"] is True, row
    assert row["amount"] > 0


def test_one_bad_row_only_marks_itself(cfg):
    data = quote({**BASE["hotlike"], "uid": "123456789"}, {**BASE["hotlike"], "uid": "12ab"})
    assert [r["eligible"] for r in data["items"]] == [True, False]
    assert data["total_amount"] is None


def test_price_preview_without_any_target_is_still_allowed(cfg):
    assert all(r["eligible"] for r in quote(*BASE.values())["items"])


@pytest.mark.parametrize("uid", ["12ab", "1", "<b>x</b>"])
def test_checkout_still_returns_400(cfg, uid):
    response = app_module.app.test_client().post("/api/cart/checkout", json={
        "items": [{**BASE["hotlike"], "uid": uid}], "zalo": "0912345678", "privacy_consent": True,
    })
    assert response.status_code == 400
    assert response.get_json()["invalid_item_index"] == 0


def test_bad_uid_is_not_added_and_a_stored_bad_row_locks_checkout(cfg):
    result = run_in_browser(r"""
const page = await open('/?tab=hotlike');
await page.waitForFunction(() => typeof addToCart === 'function' && document.querySelector('input[name="hotLikeService"]'));
const add = (uid) => page.evaluate((v) => {
  const radio = document.querySelector('input[name="hotLikeService"]');
  radio.checked = true; radio.disabled = false; radio.dataset.maintenance = 'false';
  document.getElementById('hotLikeZalo').value = '0912345678';
  document.getElementById('hotLikeQuantity').value = '2000';
  document.getElementById('hotLikeUid').value = v;
  addToCart('hotlike');
  return JSON.parse(localStorage.getItem('dth_cart_items') || '[]').length;
}, uid);
const out = { bad: [] };
for (const uid of ['12ab', '1234', '<b>x</b>', '']) out.bad.push(await add(uid));
out.hint = await page.locator('.dth-inline-validation-hint[data-for="hotLikeUid"]').innerText();
out.focus = await page.evaluate(() => document.activeElement.id);
out.good = await add('123456789');
await page.evaluate(() => {
  const items = JSON.parse(localStorage.getItem('dth_cart_items'));
  items.push({ ...items[0], id: 'old-bad-row', uid: '12ab', target: '12ab' });
  localStorage.setItem('dth_cart_items', JSON.stringify(items));
  openCartModal();
});
await page.waitForSelector('#cartItemsList .dth-cart-item-error');
out.error = await page.locator('#cartItemsList .dth-cart-item[data-cart-idx="1"] .dth-cart-item-error').innerText();
out.locked = await page.locator('#btnCheckoutCartBatch').isDisabled();
await page.locator('#cartItemsList .dth-cart-item[data-cart-idx="1"] > .dth-cart-remove-btn').click();
await page.waitForFunction(() => !document.getElementById('btnCheckoutCartBatch').disabled);
return out;
""")
    assert result["bad"] == [0, 0, 0, 0]
    assert "5–25 chữ số" in result["hint"]
    assert result["focus"] == "hotLikeUid"
    assert result["good"] == 1
    assert "5–25 chữ số" in result["error"]
    assert result["locked"] is True
