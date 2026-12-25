"""QA report 2026-12-25, BUG-01 (CRITICAL).

Knowing only the short order code must never reveal a customer's phone, email,
delivery target or private install links through the public status endpoints:
  GET /api/orders/<id>/status, /api/payment/check/<id>, /api/payment/check?order_id=,
  /api/order/status/<id>, /api/cart/status/<batch>

The caller proves ownership by one of: the browser that created the order, a
/tra-cuu session verified for that exact order, the per-order token header, or the
logged-in account that owns it. Everyone else gets the same 404 as for an unknown code.

Every value below is a fake QA sentinel; nothing here touches real data.
"""
import hashlib
import json
import secrets
import time
from datetime import timedelta

import pytest

import models
import routes.orders as orders_routes
from app import app
from utils import now_gmt7

# Not the number other suites share: finished orders here must never feed that number's VIP tier.
PHONE = "0965002244"
EMAIL = "qa-test-recipient@example.invalid"
USERNAME = "qa_test_username"
UID = "QA-UID-7770001"
LINK = "https://example.invalid/qa-target-link"
CODE = "QA-SECRET-CODE-0001"
IP = "203.0.113.77"
CHAT = "918273645"

PII = (PHONE, EMAIL, USERNAME, UID, LINK, CODE, IP, CHAT)

STATUS_URLS = (
    "/api/orders/{oid}/status",
    "/api/payment/check/{oid}",
    "/api/payment/check?order_id={oid}",
    "/api/order/status/{oid}",
)


_CREATED_IDS = []


@pytest.fixture(autouse=True)
def _no_bank_calls(monkeypatch):
    monkeypatch.setattr(orders_routes, "fetch_and_sync_zalopay_bank", lambda *a, **k: None)
    yield


@pytest.fixture(autouse=True)
def _remove_orders_this_module_created():
    """The local dev database is shared by the whole suite: leave no orders (or VIP spend) behind."""
    yield
    models.init_db()
    db = models.SessionLocal()
    try:
        db.query(models.Order).filter(
            (models.Order.order_id.in_(_CREATED_IDS)) | (models.Order.zalo == PHONE)
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()
        _CREATED_IDS.clear()


def _scope_hash(scope: str) -> str:
    return hashlib.sha256(scope.encode()).hexdigest()


def _make_order(*, status="PENDING", vip=False, batch_code=None, scope=None, user_id=None, suffix=""):
    models.init_db()
    oid = ("QB" + secrets.token_hex(4) + suffix).upper()
    token = "qa-token-" + secrets.token_hex(8)
    db = models.SessionLocal()
    order = models.Order(
        order_id=oid,
        service_type="locket" if vip else "premium",
        package_type="with_dns" if vip else "qa_pkg",
        package_name="QA TEST Giữ Gold" if vip else "QA TEST",
        amount=30000,
        status=status,
        partner_status="SUCCESS" if status == "COMPLETED" else "WAITING",
        zalo=PHONE,
        username=USERNAME,
        uid=UID,
        link=LINK,
        target=EMAIL,
        code=CODE,
        token=token,
        ip_address=IP,
        telegram_chat_id=CHAT,
        user_id=user_id,
        batch_code=batch_code,
        created_at=now_gmt7(),
        expires_at=now_gmt7() + timedelta(minutes=15),
        paid_at=now_gmt7() if status in ("PAID", "PROCESSING", "COMPLETED") else None,
    )
    if scope:
        order.set_extra("order_client_scope_hash", _scope_hash(scope))
    db.add(order)
    db.commit()
    db.close()
    _CREATED_IDS.append(oid)
    return oid, token


def _dump(resp) -> str:
    return json.dumps(resp.get_json(), ensure_ascii=False)


def _assert_no_pii(text: str, token: str = ""):
    for needle in PII + ((token,) if token else ()):
        assert needle not in text, f"leaked {needle!r}"


@pytest.mark.parametrize("url", STATUS_URLS)
@pytest.mark.parametrize("status", ["PENDING", "COMPLETED"])
def test_stranger_with_only_order_code_gets_no_pii(url, status):
    oid, token = _make_order(status=status)
    r = app.test_client().get(url.format(oid=oid))
    # Same answer as for a code that does not exist, so the code cannot be confirmed by guessing.
    unknown = app.test_client().get(url.format(oid="QBDOESNOTEXIST"))
    assert r.status_code == unknown.status_code == 404
    assert r.get_json() == unknown.get_json()
    _assert_no_pii(_dump(r), token)
    owner = app.test_client().get(url.format(oid=oid), headers={"X-Order-Token": token})
    body = owner.get_json()
    # The buyer's polling UI keeps working: status, paid flag and expiry are still present.
    assert body["success"] is True and body["status"] == status
    assert "is_paid" in body and "expires_at_ms" in body
    assert "no-store" in owner.headers["Cache-Control"]  # private data must never be cached


def test_stranger_gets_no_private_vip_install_links():
    oid, token = _make_order(status="COMPLETED", vip=True)
    r = app.test_client().get(f"/api/orders/{oid}/status")
    text = _dump(r)
    _assert_no_pii(text, token)
    for key in ("shadowrocket", "signed_module_url", "signed_config_url", "dns_link", "module_link", "video_token"):
        assert key not in text or '"%s": null' % key in text or '"%s": false' % key in text, key
    assert token not in text
    assert (r.get_json().get("order") or {}).get("show_locket_vip_config") in (False, None)


def test_browser_that_created_the_order_still_sees_its_own_data():
    scope = secrets.token_hex(16)
    oid, _ = _make_order(scope=scope)
    c = app.test_client()
    with c.session_transaction() as s:
        s["order_client_scope"] = scope
    for url in STATUS_URLS:
        body = c.get(url.format(oid=oid)).get_json()
        assert body["order"]["zalo"] == PHONE, url


def test_other_browser_scope_is_a_stranger():
    oid, token = _make_order(scope=secrets.token_hex(16))
    c = app.test_client()
    with c.session_transaction() as s:
        s["order_client_scope"] = secrets.token_hex(16)
    _assert_no_pii(_dump(c.get(f"/api/orders/{oid}/status")), token)


def test_verified_lookup_session_for_that_exact_order_sees_its_data():
    from services.order_lookup_service import LOOKUP_COOKIE_NAME, _sign_lookup_token
    oid, _ = _make_order()
    other, other_token = _make_order()
    c = app.test_client()
    c.set_cookie(LOOKUP_COOKIE_NAME, _sign_lookup_token(oid, int(time.time()) + 600))
    assert c.get(f"/api/orders/{oid}/status").get_json()["order"]["zalo"] == PHONE
    # The same cookie must not unlock a different order.
    _assert_no_pii(_dump(c.get(f"/api/orders/{other}/status")), other_token)


def test_order_token_header_proves_ownership_but_a_wrong_token_does_not():
    oid, token = _make_order()
    c = app.test_client()
    ok = c.get(f"/api/orders/{oid}/status", headers={"X-Order-Token": token}).get_json()
    assert ok["order"]["zalo"] == PHONE
    bad = c.get(f"/api/orders/{oid}/status", headers={"X-Order-Token": "wrong-" + token})
    _assert_no_pii(_dump(bad), token)


def test_order_token_in_query_string_is_not_accepted():
    """Tokens in URLs leak through logs and Referer; only the header counts."""
    oid, token = _make_order()
    r = app.test_client().get(f"/api/orders/{oid}/status?token={token}")
    _assert_no_pii(_dump(r), token)


def test_logged_in_owner_account_sees_its_data_and_other_accounts_do_not(monkeypatch):
    import services.auth_session as auth_session
    uid = "qa-user-" + secrets.token_hex(4)
    oid, token = _make_order(user_id=uid)
    monkeypatch.setattr(auth_session, "get_current_user", lambda *a, **k: {"id": uid})
    assert app.test_client().get(f"/api/orders/{oid}/status").get_json()["order"]["zalo"] == PHONE
    monkeypatch.setattr(auth_session, "get_current_user", lambda *a, **k: {"id": "someone-else"})
    _assert_no_pii(_dump(app.test_client().get(f"/api/orders/{oid}/status")), token)


def test_cart_batch_status_hides_children_from_strangers_but_not_from_the_owner():
    bcode = "CART" + secrets.token_hex(4).upper()
    scope = secrets.token_hex(16)
    a, ta = _make_order(batch_code=bcode, scope=scope, suffix="-1")
    b, tb = _make_order(batch_code=bcode, scope=scope, suffix="-2")
    stranger = app.test_client().get(f"/api/cart/status/{bcode}")
    assert stranger.status_code == 404
    _assert_no_pii(_dump(stranger), ta)
    assert tb not in _dump(stranger)
    # The /api/payment/check alias used by older pages is covered as well.
    _assert_no_pii(_dump(app.test_client().get(f"/api/payment/check/{bcode}")), ta)

    owner = app.test_client()
    with owner.session_transaction() as s:
        s["order_client_scope"] = scope
    items = owner.get(f"/api/cart/status/{bcode}").get_json()["items"]
    assert {i["order_id"] for i in items} == {a, b}
    assert all(i["zalo"] == PHONE for i in items)


def test_unknown_order_is_still_404():
    r = app.test_client().get("/api/orders/QBDOESNOTEXIST/status")
    assert r.status_code == 404


def test_real_creation_flow_stamps_ownership_so_the_creator_is_not_masked(monkeypatch):
    """End to end: the browser that creates an order through the public API keeps full
    access to its own status, while a second browser holding only the code does not."""
    from copy import deepcopy
    import app as app_module

    models.init_db()
    cfg = {
        "payment": {
            "bank_id": "970454",
            "bank_name": "QA TEST BANK",
            "account_number": "QA000000000001",
            "account_name": "QA TEST RECIPIENT",
        },
        "hotlike_services": {
            "fire": {"enabled": True, "min_quantity": 2000, "mother_price_per_thousand": 1000, "markup_percent": 200}
        },
    }
    monkeypatch.setattr(app_module, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(app_module, "save_orders", lambda orders: True)
    monkeypatch.setattr(
        app_module,
        "get_autonanh_service_status",
        lambda service_code, force_refresh=False: {"service_code": service_code, "is_maintenance": False, "reason": ""},
    )
    uid = f"7766{secrets.randbelow(900000) + 100000}"
    creator = app.test_client()
    r = creator.post(
        "/api/hotlike/create-order",
        json={"privacy_consent": True, "uid": uid, "service_key": "fire", "quantity": 2000, "zalo": PHONE},
    )
    assert r.status_code == 200
    oid = r.get_json()["order_code"]
    try:
        mine = creator.get(f"/api/orders/{oid}/status").get_json()
        assert mine["order"]["zalo"] == PHONE
        stranger = app.test_client().get(f"/api/orders/{oid}/status")
        assert stranger.status_code == 404
        _assert_no_pii(_dump(stranger))
        assert uid not in _dump(stranger)
    finally:
        db = models.SessionLocal()
        try:
            row = db.get(models.Order, oid)
            if row is not None:
                db.delete(row)
                db.commit()
        finally:
            db.close()
