"""QA report 2026-12-25, BUG-04: revenue / order counters on /admin that disagree with each other.

* The "Thực Thu VietQR" card shows gross figures (cash + voucher) but `#statTotalRev`
  printed the cash-only `total_revenue`, with no hint that it is a different measure.
* The average-order badge says "toàn hệ thống" but averages the selected period only.
* "Đơn Chờ TT" printed "N mua • +G quà" although the gift orders are already inside N
  (the tooltip on the total says so), which reads like N+G orders.
* The "Đã TT · chờ xử lý" chip must show the number of PAID orders.
"""
import json
from uuid import uuid4

import pytest

import models
from app import app
from tests.admin_helpers import seed_admin_session
from tests.browser_helpers import admin_storage_state, run_in_browser


@pytest.fixture
def gift_order():
    db = models.SessionLocal()
    now = models.now_gmt7()
    oid = "PR" + uuid4().hex[:8].upper()
    db.add(models.Order(
        order_id=oid, token=uuid4().hex, status="COMPLETED", service_type="premium",
        package_id="qa-gift", package_name="QA", amount=0, created_at=now, paid_at=now,
        extra_data=json.dumps({"is_gift": True}),
    ))
    db.commit()
    yield oid
    db.query(models.Order).filter(models.Order.order_id == oid).delete()
    db.commit()
    db.close()


def _read(client):
    return run_in_browser("""
const page = await open('/admin', { storageState: %s });
await page.waitForFunction(() => document.querySelector('[data-pending-status="PAID"] .adm-tab-count')?.textContent.trim() !== '…');
await page.waitForFunction(() => /\\d/.test(document.getElementById('statGrossRev')?.textContent || '') && document.getElementById('statTotalOrders')?.textContent.trim() !== '…');
const t = (id) => page.evaluate((i) => document.getElementById(i)?.textContent.trim() ?? null, id);
const card = page.locator('#mapleDashboardReactRoot article', { has: page.locator('h4', { hasText: 'Đơn Chờ TT' }) });
return {
  totalRev: await t('statTotalRev'),
  avgTitle: await page.evaluate(() => document.getElementById('statAvgOrderBadge')?.title),
  paidChip: await page.locator('[data-pending-status="PAID"] .adm-tab-count').innerText(),
  note: await card.innerText(),
  totalOrders: await t('statTotalOrders'),
};
""" % admin_storage_state(client))


def test_total_revenue_uses_the_same_measure_as_the_figures_next_to_it(gift_order):
    client = seed_admin_session(app.test_client())
    seen = _read(client)
    all_time = models.get_profit_summary()["all_time"]
    assert all_time["gross_revenue_formatted"] in seen["totalRev"], seen["totalRev"]
    assert "gộp" in seen["totalRev"].lower(), seen["totalRev"]


def test_average_badge_tooltip_names_the_period_it_really_averages(gift_order):
    seen = _read(seed_admin_session(app.test_client()))
    assert "toàn hệ thống" not in seen["avgTitle"]
    assert "Hôm nay" in seen["avgTitle"], seen["avgTitle"]


@pytest.fixture
def bought_order():
    db = models.SessionLocal()
    now = models.now_gmt7()
    oid = "PR" + uuid4().hex[:8].upper()
    db.add(models.Order(order_id=oid, token=uuid4().hex, status="COMPLETED", service_type="premium",
                        package_id="qa-bought", package_name="QA", amount=10000, created_at=now, paid_at=now))
    db.commit()
    yield oid
    db.query(models.Order).filter(models.Order.order_id == oid).delete()
    db.commit()
    db.close()


def test_gift_orders_are_not_added_on_top_of_the_total(gift_order, bought_order):
    client = seed_admin_session(app.test_client())
    stats = client.get("/api/admin/stats").get_json()
    total, gifts = stats["counts"]["all"], stats["counts"]["gifts"]
    assert gifts >= 1 and total > gifts
    seen = _read(client)
    assert f"{total} đơn" in seen["note"], seen["note"]
    assert f"{total - gifts} mua" in seen["note"] and f"{gifts} quà" in seen["note"], seen["note"]
    assert f"+{gifts} quà" not in seen["note"], seen["note"]


def test_paid_chip_counts_paid_orders_only(gift_order):
    client = seed_admin_session(app.test_client())
    paid = client.get("/api/admin/stats").get_json()["status_counts"]["PAID"]
    seen = _read(client)
    assert seen["paidChip"].strip() == str(paid)
