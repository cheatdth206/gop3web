"""BUG-009: the "Lãi Ròng" card used to print "Chưa đủ giá vốn" in the KPI money font."""
from datetime import timedelta
from uuid import uuid4

import pytest

import models
from app import app
from tests.admin_helpers import seed_admin_session
from tests.browser_helpers import admin_storage_state, run_in_browser


def _add(db, **kw):
    now = models.now_gmt7()
    values = {
        "order_id": "PR" + uuid4().hex[:8].upper(), "token": uuid4().hex, "status": "COMPLETED",
        "service_type": "premium", "package_id": "qa-no-cost", "package_name": "QA", "amount": 40000,
        "created_at": now, "paid_at": now, "extra_data": "{}",
    }
    values.update(kw)
    db.add(models.Order(**values))
    db.commit()
    return values["order_id"]


@pytest.fixture
def orders():
    db = models.SessionLocal()
    old = models.now_gmt7() - timedelta(days=62)
    made = {
        "unknown_today": _add(db),
        "unknown_old": _add(db, created_at=old, paid_at=old),
        "known_today": _add(db, extra_data='{"stock_cost_verified": true}'),
        "unpaid": _add(db, status="PENDING", paid_at=None),
    }
    yield made
    db.query(models.Order).filter(models.Order.order_id.in_(made.values())).delete()
    db.commit()
    db.close()


@pytest.mark.parametrize("period", ["today", "month", "all_time"])
@pytest.mark.parametrize("service", ["all", "premium"])
def test_order_list_has_exactly_the_orders_the_summary_counts(orders, period, service):
    client = seed_admin_session(app.test_client())
    res = client.get(f"/api/admin/orders?cost=unknown&period={period}&service={service}")
    listed = {o["order_id"] for o in res.get_json()["orders"]}
    bucket = models.get_profit_summary()[period]
    counted = bucket if service == "all" else bucket["by_service"][service]
    assert len(listed) == counted["unknown_cost_orders"]
    expected = {orders["unknown_today"]} | ({orders["unknown_old"]} if period == "all_time" else set())
    assert listed & set(orders.values()) == expected


def test_order_filter_needs_an_admin(orders):
    res = app.test_client().get("/api/admin/orders?cost=unknown")
    assert res.status_code == 401


@pytest.mark.parametrize("width", [390, 1440])
def test_card_shows_a_dash_and_a_badge_that_opens_the_filtered_orders(orders, width):
    client = seed_admin_session(app.test_client())
    seen = run_in_browser("""
const page = await open('/admin', { storageState: %s, viewport: { width: %d, height: 900 } });
const card = page.locator('#mapleDashboardReactRoot article', { has: page.locator('h4', { hasText: 'Lãi Ròng' }) });
const badge = card.getByText(/đơn chưa có giá vốn/);
await badge.waitFor();
const out = {
  value: await card.locator('.maple-kpi-money').first().innerText(),
  hero: await page.locator('.maple-hero-mini .maple-kpi-money').first().innerText(),
  badge: await badge.innerText(),
  kpiTexts: await page.locator('#mapleDashboardReactRoot .maple-kpi-money').allInnerTexts(),
  overflow: await card.evaluate((c) => {
    const box = c.getBoundingClientRect();
    return [...c.querySelectorAll('*')].filter((e) => {
      const r = e.getBoundingClientRect();
      return r.width && (r.right > box.right + 1 || r.bottom > box.bottom + 1);
    }).map((e) => e.outerHTML.slice(0, 120));
  }),
};
await badge.click();
const id = %r;
await page.waitForFunction((t) => document.querySelector('[data-pending-list]').innerText.includes(t), id);
out.ids = (await page.locator('.adm-pending-card-id').allInnerTexts()).map((t) => t.replace('#', ''));
out.pressed = await page.locator('.adm-pending-chip[aria-pressed="true"]').innerText();
return out;
""" % (admin_storage_state(client), width, orders["unknown_today"]))
    count = models.get_profit_summary()["today"]["unknown_cost_orders"]
    assert seen["value"] == "—"
    assert seen["hero"] == "—"
    assert seen["badge"] == f"{count} đơn chưa có giá vốn"
    assert not [t for t in seen["kpiTexts"] if "đơn" in t or "giá vốn" in t]
    assert seen["overflow"] == []
    assert len(seen["ids"]) == count and orders["known_today"] not in seen["ids"]
    assert "Chưa có giá vốn" in seen["pressed"] and str(count) in seen["pressed"]
