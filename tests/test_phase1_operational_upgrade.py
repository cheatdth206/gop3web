from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import models
from services import admin_watchdog, tg_shop_stock_service
from services.status_metrics import duration_samples
from utils import now_gmt7


def test_watchdog_fires_after_five_minutes_and_retries_failed_alert():
    admin_watchdog.reset_watchdog_cooldowns()
    now = now_gmt7()
    old = (now - timedelta(seconds=301)).isoformat()
    attempts = []
    result = admin_watchdog.check_bank_scan_stale_watchdog(
        last_scan_at=old, now_ts=now.timestamp(), sender=lambda msg: attempts.append(msg) or False)
    assert result["reason"] == "stale" and not result["alerted"]
    result = admin_watchdog.check_bank_scan_stale_watchdog(
        last_scan_at=old, now_ts=now.timestamp() + 1, sender=lambda msg: attempts.append(msg) or True)
    assert result["alerted"] and len(attempts) == 2


def test_cost_prefers_recorded_and_live_tangtim_unit_price():
    sample = SimpleNamespace(cost_amount=0, service_type="mxh", quantity=250,
                             package_id="900", package_type="", extra_data='{"partner_cost_amount": 0}')
    cfg = {"services": [{"id": "900", "base_price": 4.5}]}
    assert models.estimate_order_partner_cost(sample, cfg) == 1125
    sample.cost_amount = 1300
    assert models.estimate_order_partner_cost(sample, cfg) == 1300


def test_fifo_import_cost_is_from_exact_claimed_item_not_current_retail():
    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine)
    with Session(engine) as db:
        cat = models.DigitalStockCategory(name_vi="QA")
        db.add(cat); db.flush()
        prod = models.DigitalStockProduct(category_id=cat.id, name_vi="QA", price_vnd=50000)
        db.add(prod); db.flush()
        db.add(models.DigitalStockItem(product_id=prod.id, secret_payload="local test 1", acquisition_cost_vnd=20000))
        db.add(models.DigitalStockItem(product_id=prod.id, secret_payload="local test 2", acquisition_cost_vnd=22000))
        db.flush()
        ok, _, _ = tg_shop_stock_service._claim_available_stock_items_in_tx(
            db, prod.id, 1, "ORDERQA", "TEST", now_gmt7())
        assert ok
        assert tg_shop_stock_service.read_claimed_stock_cost(db, "ORDERQA", 1) == 20000
        assert tg_shop_stock_service.read_claimed_stock_cost(db, "ORDERQA", 2) is None


def test_bank_duration_ignores_cancelled_payment():
    now = now_gmt7()
    order = SimpleNamespace(status="CANCELLED", service_type="premium", created_at=now-timedelta(minutes=1),
                            paid_at=now, completed_at=None)
    assert not duration_samples([order], cutoff=now-timedelta(days=7), now=now,
                               normalize_datetime=lambda value: value, service_key="autobank")


def test_missing_cost_not_reported_as_full_margin():
    now = now_gmt7()
    order = SimpleNamespace(order_id=uuid4().hex, status="COMPLETED", service_type="premium",
                            amount=40000, cost_amount=0, quantity=1, package_id="unknown",
                            package_type="unknown", extra_data="{}", paid_at=now, created_at=now)
    summary = models.get_profit_summary(orders=[order], cfg={})["today"]
    assert summary["unknown_cost_orders"] == 1
    assert summary["profit_margin_pct"] is None
