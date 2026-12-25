"""QA report 2026-12-25, BUG-17: `#statUnknownCostOrders` was a bare number ("3") with no meaning for a screen reader."""
import re
from uuid import uuid4

import pytest

import models
from app import app
from tests.admin_helpers import seed_admin_session
from tests.browser_helpers import admin_storage_state, run_in_browser


@pytest.fixture
def unknown_cost_order():
    db = models.SessionLocal()
    now = models.now_gmt7()
    oid = "PR" + uuid4().hex[:8].upper()
    db.add(models.Order(
        order_id=oid, token=uuid4().hex, status="COMPLETED", service_type="premium", package_id="qa-no-cost",
        package_name="QA", amount=40000, created_at=now, paid_at=now, extra_data="{}",
    ))
    db.commit()
    yield oid
    db.query(models.Order).filter(models.Order.order_id == oid).delete()
    db.commit()
    db.close()


def test_server_rendered_markup_already_explains_the_number():
    html = seed_admin_session(app.test_client()).get("/admin").get_data(as_text=True)
    span = re.search(r'<span[^>]*id="statUnknownCostOrders"[^>]*>([^<]*)</span>', html)
    assert span, "statUnknownCostOrders span is missing"
    assert "đơn chưa có giá vốn" in span.group(1)
    assert "sr-only" in span.group(0)


def test_live_value_keeps_the_number_first_and_the_data_bridge_still_reads_it(unknown_cost_order):
    client = seed_admin_session(app.test_client())
    seen = run_in_browser("""
const page = await open('/admin', { storageState: %s });
await page.waitForFunction(() => /chưa đủ giá vốn/.test(document.getElementById('statTodayMarginPct')?.textContent || ''));
return {
  text: await page.evaluate(() => document.getElementById('statUnknownCostOrders').textContent.trim()),
  cls: await page.evaluate(() => document.getElementById('statUnknownCostOrders').className),
  snapshot: await page.evaluate(() => window.MapleDashboardData.readSnapshot().unknownCostOrders),
};
""" % admin_storage_state(client))
    expected = models.get_profit_summary()["today"]["unknown_cost_orders"]
    assert expected >= 1
    assert seen["text"] == f"{expected} đơn chưa có giá vốn"
    assert "sr-only" in seen["cls"]
    assert seen["snapshot"] == expected
