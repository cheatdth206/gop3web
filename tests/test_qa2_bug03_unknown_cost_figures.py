"""QA report 2026-12-25, BUG-03.

When some paid orders have no partner cost, the net-profit figures must not be printed
as if they were known. `dashboard.js` fills the legacy KPI ids (the data bridge the Maple
dashboard reads) and `Number(null) === 0` turned an unknown margin into a real "0.0%",
while the "this month" line and the per-service matrix kept showing a profit anyway.
"""
import json
import re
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
def unknown_cost_order():
    db = models.SessionLocal()
    oid = _add(db)
    yield oid
    db.query(models.Order).filter(models.Order.order_id == oid).delete()
    db.commit()
    db.close()


PREFIX = {"chungsuc": "Cs", "hotlike": "Hl", "locket": "Lk", "mxh": "Mxh", "premium": "Pr"}


def _read_figures(client):
    return run_in_browser("""
const page = await open('/admin', { storageState: %s });
await page.waitForFunction(() => /chưa đủ giá vốn/.test(document.getElementById('statTodayMarginPct')?.textContent || ''));
const t = (id) => page.evaluate((i) => document.getElementById(i)?.textContent.trim() ?? null, id);
const out = {
  margin: await t('statTodayMarginPct'),
  month: await t('statMonthProfit'),
  monthMargin: await t('statMonthMarginPct'),
  services: {},
};
for (const [key, prefix] of Object.entries(%s)) {
  out.services[key] = { profit: await t('bd' + prefix + 'Profit'), share: await t('bd' + prefix + 'Share') };
}
return out;
""" % (admin_storage_state(client), json.dumps(PREFIX)))


def test_unknown_cost_is_never_shown_as_a_real_profit_or_zero_margin(unknown_cost_order):
    summary = models.get_profit_summary()
    assert summary["month"]["unknown_cost_orders"] >= 1
    seen = _read_figures(seed_admin_session(app.test_client()))
    assert "chưa đủ giá vốn" in seen["margin"]
    # "this month" line: no money figure while costs are missing
    assert not re.search(r"\d", seen["month"]), seen["month"]
    assert "%" not in seen["monthMargin"], seen["monthMargin"]


def test_each_service_cell_matches_whether_its_cost_is_known(unknown_cost_order):
    by_service = models.get_profit_summary()["today"]["by_service"]
    seen = _read_figures(seed_admin_session(app.test_client()))["services"]
    assert by_service["premium"]["unknown_cost_orders"] >= 1  # the fixture order
    for key in PREFIX:
        unknown = int(by_service[key].get("unknown_cost_orders") or 0)
        cell = seen[key]
        if unknown:
            assert not re.search(r"\d", cell["profit"]), (key, cell)
            assert "chưa đủ giá vốn" in cell["share"] and "0.0%" not in cell["share"], (key, cell)
        else:
            assert re.search(r"\d", cell["profit"]), (key, cell)
            assert "%" in cell["share"], (key, cell)
