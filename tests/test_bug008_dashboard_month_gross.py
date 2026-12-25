"""BUG-008: "Gộp (kỳ)" and "Cả tháng này" sit side by side, so both must be cash + voucher.

Before the fix the month figure was cash only, and on the first of a month (or for a shop
where every sale used a voucher) the month total was lower than the total of today.
"""
import json
from uuid import uuid4

import pytest

import models
from app import app
from tests.admin_helpers import seed_admin_session
from tests.browser_helpers import admin_storage_state, run_in_browser


@pytest.fixture
def voucher_order():
    oid = "PR" + uuid4().hex[:8].upper()
    db = models.SessionLocal()
    try:
        now = models.now_gmt7()
        db.add(models.Order(
            order_id=oid, token=uuid4().hex, status="COMPLETED", service_type="premium", package_name="QA", amount=40000,
            created_at=now, paid_at=now,
            extra_data=json.dumps({"cash_paid_amount": 40000, "voucher_used_amount": 15000, "gross_amount": 55000}),
        ))
        db.commit()
        yield oid
    finally:
        db.query(models.Order).filter(models.Order.order_id == oid).delete()
        db.commit()
        db.close()


def test_month_figure_is_the_gross_revenue_of_the_profit_summary(voucher_order):
    client = seed_admin_session(app.test_client())
    seen = run_in_browser("""
const state = %s;
const page = await open(null, { storageState: state });
const stats = page.waitForResponse((r) => r.url().includes('/api/admin/') && r.request().method() === 'GET' && r.ok()
  && r.json().then((d) => !!d.profit_summary, () => false));
await page.goto(base + '/admin');
const summary = (await (await stats).json()).profit_summary;
const line = page.locator('#mapleDashboardReactRoot p', { hasText: 'Cả tháng này' });
await page.waitForFunction((t) => document.querySelector('#mapleDashboardReactRoot')?.innerText.includes(t), summary.today.gross_revenue_formatted);
const out = { summary: {}, lines: {} };
for (const period of ['today', 'month']) {
  await page.evaluate((p) => window.MapleDashboardData.switchProfitPeriod(p), period);
  await page.waitForTimeout(150);
  out.summary[period] = summary[period];
  out.lines[period] = await line.innerText();
}
return out;
""" % admin_storage_state(client))
    today, month = seen["summary"]["today"], seen["summary"]["month"]
    assert month["voucher_revenue"] >= 15000
    assert month["gross_revenue"] == month["cash_revenue"] + month["voucher_revenue"]
    assert seen["lines"]["today"] == (
        f"Tổng giá trị đơn gồm voucher: {today['gross_revenue_formatted']} · Cả tháng này: {month['gross_revenue_formatted']}"
    )
    # With "Tháng này" selected both halves describe the same bucket and must be equal.
    assert seen["lines"]["month"] == (
        f"Tổng giá trị đơn gồm voucher: {month['gross_revenue_formatted']} · Cả tháng này: {month['gross_revenue_formatted']}"
    )
