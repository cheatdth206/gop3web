"""Targeted QA fixes. All provider boundaries are replaced before execution."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import app as app_mod
import models
from routes import orders
from services import locket_identity, status_metrics


@pytest.fixture
def cfg(monkeypatch):
    configuration = {
        "services_enabled": {"locket": True, "premium": True},
        "locket_packages": {
            "with_dns": {"name": "Premium", "price": 30000, "enabled": True},
            "no_dns": {"name": "Basic", "price": 10000, "enabled": True},
        },
        "premium_services": {
            "netflix": {"active": True, "name": "Netflix", "packages": {
                "monthly": {"active": True, "name": "Monthly", "price": 75000},
            }},
        }
    }
    monkeypatch.setattr(orders, "_load_cart_pricing_config", lambda: configuration)
    monkeypatch.setattr(orders, "_get_resolved_services_enabled", lambda c: c["services_enabled"])
    monkeypatch.setattr(orders, "check_service_active", lambda key: (True, None))
    from services import partner_tiers
    monkeypatch.setattr(partner_tiers, "enabled", lambda _cfg: False)
    return configuration


def test_quote_no_targets_or_consent_without_mutations(cfg, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Quote must not call provider, reserve voucher or create orders")
    monkeypatch.setattr(orders, "create_cart_batch_orders", forbidden)
    monkeypatch.setattr(orders, "get_autonanh_service_status", forbidden)
    monkeypatch.setattr(models, "consume_refund_voucher", forbidden)
    monkeypatch.setattr(locket_identity, "resolve_verified_uid", forbidden)
    from services import revenue_automation
    monkeypatch.setattr(revenue_automation, "get_public_stock_availability",
                        lambda: {"ok": True, "by_premium_key": {"netflix:monthly": {
                            "available_stock": 1, "unlimited": False}}})
    client = app_mod.app.test_client()
    items = [{"service_type": "locket", "package_type": "no_dns", "amount": 1},
             {"service_type": "premium", "platform": "netflix", "package_id": "monthly", "amount": 1}]
    result = client.post("/api/cart/quote", json={"items": items})
    assert result.status_code == 200
    assert "no-store" in result.headers["Cache-Control"]
    data = result.get_json()
    assert [row["amount"] for row in data["items"]] == [10000, 75000]
    assert data["total_amount"] == 85000
    assert all(row["eligible"] for row in data["items"])
    result = client.post("/api/cart/quote", json={"items": items + [items[1]]}).get_json()
    assert result["items"][2]["eligible"] is False
    assert result["total_amount"] is None
    cfg["services_enabled"]["locket"] = False
    result = client.post("/api/cart/quote", json={"items": items}).get_json()
    assert not result["items"][0]["eligible"]
    assert result["total_amount"] is None


def test_stale_quote_requires_exact_pre_voucher_amounts():
    rows = [{"amount": 15000}, {"amount": 5000}]
    orders._assert_cart_quote_matches(rows, [15000, 5000], 20000)
    with pytest.raises(orders.CartPriceChangedError):
        orders._assert_cart_quote_matches(rows, [10000, 10000], 20000)
    with pytest.raises(orders.CartPriceChangedError):
        orders._assert_cart_quote_matches(rows, None, 19000)
    with pytest.raises(orders.CartPriceChangedError):
        orders._assert_cart_quote_matches(rows, [True, 5000], None)


def test_premium_stock_finite_and_unlimited_and_unmapped():
    stock = {"ok": True, "by_premium_key": {
        "netflix:monthly": {"available_stock": 0, "unlimited": False},
        "spotify:monthly": {"available_stock": 0, "unlimited": True},
    }}
    with pytest.raises(ValueError):
        orders._assert_premium_stock("netflix", "monthly", stock=stock)
    orders._assert_premium_stock("spotify", "monthly", stock=stock)
    orders._assert_premium_stock("manual", "other", stock=stock)
    with pytest.raises(ValueError):
        orders._assert_premium_stock("netflix", "monthly", stock={"ok": False})


def test_verified_locket_profile_bound_by_username_and_claim(monkeypatch):
    from locket_api import LocketAPI
    calls = []
    def mock_profile(_self, username):
        calls.append(username)
        return {"uid": "provider-resolved-uid"} if username == "verified_user" else None
    monkeypatch.setattr(LocketAPI, "get_full_profile", mock_profile)
    with app_mod.app.test_request_context("/"):
        assert locket_identity.resolve_verified_uid("verified_user") == "provider-resolved-uid"
        assert locket_identity.resolve_verified_uid("VERIFIED_USER", "provider-resolved-uid") == "provider-resolved-uid"
        assert calls == ["verified_user"]
        with pytest.raises(ValueError):
            locket_identity.resolve_verified_uid("verified_user", "forged-uid")
        with pytest.raises(ValueError):
            locket_identity.resolve_verified_uid("unknown", "provider-resolved-uid")
    with app_mod.app.test_request_context("/"):
        with pytest.raises(ValueError):
            locket_identity.resolve_verified_uid("unknown", "provider-resolved-uid")


def test_cancel_pending_returns_held_voucher_once_and_blocks_received_payment():
    client = app_mod.app.test_client()
    scope = secrets.token_hex(32)
    with client.session_transaction() as sess:
        sess["order_client_scope"] = scope
    db = models.SessionLocal()
    oid, paid_oid = ["QAC" + secrets.token_hex(5).upper() for _ in range(2)]
    code = "QAV" + secrets.token_hex(4).upper()
    token = secrets.token_hex(20)
    second_token = secrets.token_hex(20)
    try:
        for order_id, order_token in ((oid, token), (paid_oid, second_token)):
            obj = models.Order(order_id=order_id, service_type="premium", token=order_token,
                               amount=15000, status="PENDING", zalo="0912345678")
            obj.set_extra("order_client_scope_hash", hashlib.sha256(scope.encode()).hexdigest())
            db.add(obj)
        db.add(models.RefundVoucher(code=code, amount=10000, initial_amount=10000,
                                    remaining_amount=10000, status="ACTIVE"))
        db.flush()
        assert models.consume_refund_voucher(db, code=code, order_id=oid, order_amount=25000,
                                             candidates=["0912345678"])["ok"]
        db.add(models.ProcessedTransaction(transaction_id="QA" + secrets.token_hex(10), amount=1000,
                                           matched_order_id=paid_oid))
        db.commit()
        assert client.post("/api/order/cancel", json={"order_id": paid_oid, "token": second_token}).status_code == 409
        assert client.post("/api/order/cancel", json={"order_id": oid, "token": token}).status_code == 200
        assert client.post("/api/order/cancel", json={"order_id": oid, "token": token}).status_code == 200
        db.expire_all()
        assert db.query(models.RefundVoucher).filter_by(code=code).one().remaining_amount == 10000
        assert db.get(models.Order, paid_oid).status == "PENDING"
    finally:
        db.query(models.ProcessedTransaction).filter_by(matched_order_id=paid_oid).delete()
        db.query(models.RefundVoucher).filter_by(code=code).delete()
        db.query(models.Order).filter(models.Order.order_id.in_([oid, paid_oid])).delete()
        db.commit()
        db.close()


def test_dispatch_and_completion_separate_only_explicit_test_rows_removed():
    now = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
    paid = now - timedelta(hours=4)
    def row(extra):
        return SimpleNamespace(service_type="mxh", status="COMPLETED",
                               created_at=paid-timedelta(minutes=1), paid_at=paid,
                               completed_at=now, extra_data=extra)
    valid = row({"dispatch_started_at": paid + timedelta(seconds=30)})
    no_dispatch = row({})
    explicit_test = row({"is_test_order": True, "dispatch_started_at": paid})
    malformed = row({"dispatch_started_at": {"bad": True}})
    normalize = lambda x: x if isinstance(x, datetime) else None
    options = dict(cutoff=now-timedelta(days=7), now=now, normalize_datetime=normalize, service_key="mxh")
    assert status_metrics.dispatch_samples([valid, no_dispatch, explicit_test, malformed], **options) == [30]
    assert status_metrics.duration_samples([valid, no_dispatch, explicit_test], **options) == [14400, 14400]
