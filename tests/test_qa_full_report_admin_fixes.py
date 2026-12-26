"""Regressions for the admin findings in QA_FULL_REPORT.md (orders page, cashflow totals, audit log, profit)."""
import json
from datetime import datetime, timedelta

import pytest

import app as app_mod
import models
from tests.test_pg_groupby_safety import _login_admin, isolated_db  # noqa: F401  (fixture)


@pytest.fixture()
def admin(isolated_db, monkeypatch):  # noqa: F811
    from models_growth_security import ensure_growth_security_tables

    client = app_mod.app.test_client()
    _login_admin(client, monkeypatch)
    ensure_growth_security_tables()
    client.session_factory = isolated_db
    return client


def _add(client, *rows):
    db = client.session_factory()
    try:
        db.add_all(rows)
        db.commit()
    finally:
        db.close()


def _order(order_id, **kw):
    base = dict(
        order_id=order_id, service_type="locket", package_id="p", package_name="Locket Gold",
        amount=10000, status="PENDING", zalo="0901111111", created_at=models.now_gmt7(), extra_data="{}", token=f"tok-{order_id}",
    )
    return models.Order(**{**base, **kw})


def _audit_rows(client, **params):
    return client.get("/api/admin/audit", query_string=params).get_json()["logs"]


# --- ADM-UX-01 -------------------------------------------------------------
def test_orders_page_is_its_own_page(admin):
    page = admin.get("/admin/orders").get_data(as_text=True)
    assert 'id="ordersTable"' in page and "js/admin/orders.js" in page
    assert "mapleDashboardReactRoot" not in page
    assert app_mod.app.test_client().get("/admin/orders").status_code == 302


def test_orders_api_pages_and_filters_on_the_server(admin):
    day = datetime(2026, 5, 10, 23, 30)
    _add(
        admin,
        *[_order(f"LKPAGE{i:03d}", created_at=day - timedelta(minutes=i)) for i in range(30)],
        _order("HLOTHER1", service_type="hotlike", status="PROCESSING", amount=7000, created_at=day + timedelta(hours=1)),
        _order("HLOTHER2", service_type="hotlike", status="DISPATCHING", amount=5000, created_at=day + timedelta(hours=1)),
    )
    first = admin.get("/api/admin/orders?page=1&per_page=25").get_json()
    second = admin.get("/api/admin/orders?page=2&per_page=25").get_json()
    assert first["paging"] == {"page": 1, "pages": 2, "per_page": 25, "total": 32, "total_amount": 312000}
    codes = [o["order_id"] for o in first["orders"] + second["orders"]]
    assert len(codes) == len(set(codes)) == 32
    # A page past the end shows the last page, not an empty list.
    assert admin.get("/api/admin/orders?page=99").get_json()["paging"]["page"] == 2

    working = admin.get("/api/admin/orders?page=1&status=DISPATCHING,PROCESSING").get_json()
    assert working["paging"]["total"] == 2 and working["paging"]["total_amount"] == 12000
    one_day = admin.get("/api/admin/orders?page=1&date_from=2026-05-10&date_to=2026-05-10").get_json()
    assert one_day["paging"]["total"] == 30
    # Callers that do not page keep the old response shape.
    assert "paging" not in admin.get("/api/admin/orders").get_json()


# --- Cashflow totals ---------------------------------------------------------
def test_cashflow_totals_cover_every_matching_row_not_only_the_shown_ones(admin):
    now = models.now_gmt7()
    _add(admin, *[
        models.UnmatchedTransaction(
            trans_id=f"CF{i}", amount=1000, description="chuyen khoan", trans_time=now,
            bank_name="BVBank - ZaloPay", status="PENDING",
        ) for i in range(130)
    ])
    data = admin.get("/api/admin/unmatched-transactions").get_json()
    assert len(data["transactions"]) == 100
    assert data["filtered"]["UNMATCHED"] == {"count": 130, "amount": 130000}
    old = admin.get("/api/admin/unmatched-transactions?date_to=2020-01-01").get_json()
    assert old["filtered"]["UNMATCHED"] == {"count": 0, "amount": 0}


# --- ADM-AUD-01 --------------------------------------------------------------
def test_audit_skips_a_status_update_that_changed_nothing(admin):
    _add(admin, _order("LKSAME01", status="PAID", paid_at=models.now_gmt7()))
    r = admin.post("/api/admin/order/update-status", json={"order_id": "LKSAME01", "status": "PAID"})
    assert r.get_json()["msg"] == "Đơn đã ở trạng thái yêu cầu."
    assert _audit_rows(admin, q="LKSAME01") == []


def test_audit_records_target_edit_with_before_and_after(admin):
    _add(admin, _order("LKEDIT01", username="old_name", target="old_name"))
    r = admin.post("/api/admin/order/update-target", json={"order_id": "LKEDIT01", "target": "new_name"})
    assert r.status_code == 200, r.get_json()
    (row,) = _audit_rows(admin, q="LKEDIT01")
    assert (row["action"], row["entity"]) == ("update_target", "order")
    assert row["diff"] == [{"field": "target", "before": "old_name", "after": "new_name"}]


def test_audit_never_stores_premium_account_details(admin):
    _add(admin, _order("PREDIT01", service_type="premium", target="old@mail.com|oldpass"))
    r = admin.post("/api/admin/order/update-target", json={"order_id": "PREDIT01", "target": "new@mail.com|newpass"})
    assert r.status_code == 200, r.get_json()
    text = json.dumps(_audit_rows(admin, q="PREDIT01"))
    assert "update_target" in text and "oldpass" not in text and "newpass" not in text


def test_audit_covers_admin_writes_outside_the_admin_prefix(admin):
    _add(admin, _order("LKEDIT02", username="old_name", target="old_name"))
    assert admin.post("/api/order/update-target", json={"order_id": "LKEDIT02", "target": "new_name"}).status_code == 200
    assert [r["action"] for r in _audit_rows(admin, q="LKEDIT02")] == ["update_target"]
    # The same endpoint used by the customer is not an admin action.
    _add(admin, _order("LKEDIT03", username="old_name", target="old_name"))
    visitor = app_mod.app.test_client()
    r = visitor.post("/api/order/update-target",
                     json={"order_id": "LKEDIT03", "target": "new_name", "zalo": "0901111111"})
    assert r.status_code == 200
    assert _audit_rows(admin, q="LKEDIT03") == []


def test_audit_logs_logout_and_shows_vietnam_time_with_filters(admin, monkeypatch):
    from models_growth_security import AdminAuditLog

    # 20:00 UTC on 9 May is 03:00 on 10 May in Vietnam.
    _add(admin, AdminAuditLog(action="probe_action", entity="probe", entity_id="X1", ip="1.2.3.4",
                              created_at=datetime(2026, 5, 9, 20, 0, 0)))
    assert len(_audit_rows(admin, action="probe_action", **{"from": "2026-05-10", "to": "2026-05-10"})) == 1
    assert _audit_rows(admin, action="probe_action", to="2026-05-09") == []
    assert _audit_rows(admin, q="%") == []  # typed wildcards are plain text
    page = admin.get("/admin/audit?action=probe_action").get_data(as_text=True)
    assert "10/05/2026 03:00:00" in page and "1 hành động" in page

    assert admin.post("/api/admin/logout").status_code == 200
    _login_admin(admin, monkeypatch)
    assert [r["entity"] for r in _audit_rows(admin, action="logout")] == ["admin_session"]


def test_audit_page_is_paginated(admin):
    from models_growth_security import AdminAuditLog

    _add(admin, *[AdminAuditLog(action="bulk", entity="probe", entity_id=f"N{i}") for i in range(60)])
    page = admin.get("/admin/audit?action=bulk").get_data(as_text=True)
    assert "Trang 1 / 2" in page and "action=bulk&amp;page=2" in page


# --- Profit ------------------------------------------------------------------
def _paid(order_id, status="PAID", cash=20000, cost=5000, **kw):
    extra = {"cash_paid_amount": cash, "partner_cost_amount": cost}
    return _order(order_id, status=status, amount=cash, cost_amount=cost,
                  paid_at=models.now_gmt7(), extra_data=json.dumps(extra), **kw)


def test_dispatching_orders_count_as_revenue_everywhere(admin):
    _add(admin, _paid("LKDISP01", status="DISPATCHING"))
    profit = models.get_profit_summary(None, orders=[_paid("LKDISP02", status="DISPATCHING")], cfg={})
    assert profit["today"]["cash_revenue"] == 20000 and profit["today"]["real_net_profit"] == 15000
    stats = admin.get("/api/admin/stats").get_json()
    assert "20.000" in json.dumps(stats, ensure_ascii=False)


def test_public_sales_numbers_and_pay_for_me_use_the_same_paid_statuses():
    from routes import pay_for_me, storefront_boost
    assert set(pay_for_me._PAID_STATUSES) == set(storefront_boost._PAID_STATUSES) == set(models.PAID_STATUSES)


def test_unknown_cost_order_is_not_counted_as_pure_profit():
    known = _paid("MXKNOWN1", service_type="mxh")
    unknown = _paid("LKUNKN01", cash=50000, cost=0)
    today = models.get_profit_summary(None, orders=[known, unknown], cfg={})["today"]
    assert today["cash_revenue"] == 70000 and today["unknown_cost_orders"] == 1
    assert today["real_net_profit"] is None and today["profit_margin_pct"] is None
    assert today["known_cost_net_profit"] == 15000


# --- PYT-CFG-01 --------------------------------------------------------------
def test_every_declared_feature_flag_is_checked_somewhere():
    from pathlib import Path

    from config.features import DEFAULT_FEATURES, FEATURE_ENV_MAP

    assert set(DEFAULT_FEATURES) == set(FEATURE_ENV_MAP)
    root = Path(__file__).resolve().parent.parent
    code = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for pattern in ("*.py", "routes/*.py", "services/**/*.py", "templates/**/*.html", "static/js/*.js", "static/js/mod/*.js")
        for p in root.glob(pattern)
    )
    assert [f for f in DEFAULT_FEATURES if f not in code] == []


# --- Ownership gate must not detach the order it checks -------------------------
def test_changes_made_after_the_ownership_check_are_saved(admin):
    _add(
        admin,
        _paid("LKGIFT01", target="GIFT_PENDING", username="GIFT_PENDING", partner_status="WAITING"),
        models.GiftLink(gift_token="g" * 24, order_code="LKGIFT01", service_code="locket", claim_status="WAITING_PAYMENT"),
    )
    r = admin.post("/api/order/confirm-paid", json={"order_id": "LKGIFT01"})
    assert r.status_code == 200 and r.get_json()["is_paid"] is True
    db = admin.session_factory()
    try:
        assert db.get(models.Order, "LKGIFT01").partner_status == "GIFT_READY"
    finally:
        db.close()
