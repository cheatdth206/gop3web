"""Scheduled bank scan: cadence, order of work, and no false alarm between runs."""
import json
from datetime import timedelta
from pathlib import Path

import pytest

import models
from app import app
from services import admin_watchdog, bank
from utils import now_gmt7

SECRET = {"Authorization": "Bearer schedule-test-secret"}


@pytest.fixture
def cron(monkeypatch):
    """Cron client with an old last scan, a scan stub to configure, and every side effect recorded."""
    monkeypatch.setenv("CRON_SECRET", "schedule-test-secret")
    admin_watchdog.reset_watchdog_cooldowns()
    state = {"last": (now_gmt7() - timedelta(hours=7)).isoformat(), "result": {"ok": True}, "calls": []}

    def scan(force=False, deadline_ts=None):
        state["calls"].append("scan")
        assert force is False and deadline_ts is not None
        if isinstance(state["result"], Exception):
            raise state["result"]
        if state["result"].get("ok"):
            state["last"] = now_gmt7().isoformat()
        return state["result"]

    monkeypatch.setattr(bank, "fetch_and_sync_zalopay_bank", scan)
    monkeypatch.setattr(bank, "get_last_bank_scan_at", lambda: state["last"])
    monkeypatch.setattr(models, "expire_stale_qr_orders", lambda: state["calls"].append("expire") or 0)
    monkeypatch.setattr(admin_watchdog, "_default_send_admin", lambda *a, **k: state["calls"].append("alert") or True)
    import services.partners as partners
    monkeypatch.setattr(partners, "fetch_mother_balance_and_alert", lambda **k: None)
    monkeypatch.setattr(partners, "auto_sync_partner_catalog_if_stale", lambda **k: None)
    state["client"] = app.test_client()
    yield state
    admin_watchdog.reset_watchdog_cooldowns()


def test_payments_are_scanned_before_orders_expire_and_a_good_scan_sends_no_alarm(cron):
    assert cron["client"].get("/api/cron/expire-orders", headers=SECRET).status_code == 200
    assert cron["calls"] == ["scan", "expire"]


@pytest.mark.parametrize("result", [{"ok": False, "status": "error"}, RuntimeError("provider down")])
def test_failed_scan_still_expires_orders_and_alerts_admin(cron, result):
    cron["result"] = result
    assert cron["client"].get("/api/cron/expire-orders", headers=SECRET).status_code == 200
    assert cron["calls"] == ["scan", "alert", "expire"]


def test_scan_switched_off_by_admin_is_not_reported_as_an_outage(cron):
    cron["result"] = {"ok": False, "status": "disabled"}
    body = cron["client"].get("/api/cron/bank-watchdog", headers=SECRET).get_json()
    assert cron["calls"] == ["scan"]
    assert body["recovery_ok"] is False and body["watchdog"]["bank_scan"]["reason"] == "disabled"


def test_watchdog_endpoint_reports_a_recovered_scan(cron):
    body = cron["client"].get("/api/cron/bank-watchdog", headers=SECRET).get_json()
    assert body["recovery_ok"] is True and body["watchdog"]["bank_scan"]["reason"] == "healthy"


def test_vercel_schedules_replace_crons_within_hobby_limits():
    config = json.loads((Path(__file__).resolve().parents[1] / "vercel.json").read_text(encoding="utf-8"))
    assert "crons" not in config  # Both keys together would run every job twice.
    schedules = config["schedules"]
    assert schedules["expire-orders"]["schedule"] == "*/15 * * * *"
    assert {s["path"] for s in schedules.values()} == {
        "/api/cron/expire-orders", "/api/cron/daily-digest", "/api/cron/binance-read"}
    routes = {str(rule): rule.methods for rule in app.url_map.iter_rules()}
    for item in schedules.values():
        assert item["requestMethod"] in routes[item["path"]]
    # Hobby may start a run 15 minutes late; the digest must still land on the same Vietnam day (ends 17:00 UTC).
    minute, hour = map(int, schedules["daily-digest"]["schedule"].split()[:2])
    assert hour * 60 + minute + 15 < 17 * 60
