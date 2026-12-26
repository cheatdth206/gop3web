"""Every order channel charges the same amount and accepts the same targets (QA_FULL_REPORT VER-FIN-003,
VER-FIN-006, VER-SEC-005, CUST-SVC-01). Temporary SQLite, mocked bank and partners."""
import json
import secrets
from urllib.parse import parse_qs, urlparse

import pytest

import app as app_mod
import models
import routes.orders as orders_mod
from order_owner import owner_headers
from test_ux_polish_and_growth_suite import qa_env  # noqa: F401  (fixture)

GOOD_LINK = "https://www.tiktok.com/@qa/video/71065943122924536"
CHEAP = {
    "service_id": "tt_cheap", "name": "TikTok Views", "platform": "tiktok", "category": "TikTok View",
    "min": 100, "max": 500000, "price_per_unit": 1.96, "rate": 0.0682, "enabled": True, "active": True,
    "is_active": True, "is_maintenance": False,
}


@pytest.fixture()
def shop(qa_env, monkeypatch):  # noqa: F811
    cfg = qa_env["cfg_holder"]["data"]
    cfg["services"].append(dict(CHEAP))
    custom = {"name": "Tùy chọn", "price_per_pack": 2222, "min_packs": 4, "enabled": True}
    cfg["chungsuc_packages"]["goi_tuy_chon"] = custom
    cfg["packages"]["goi_tuy_chon"] = custom
    cfg["premium_services"]["spotify"] = {
        "name": "Spotify", "active": True, "input_label": "Email tài khoản Spotify cần nâng cấp",
        "packages": {"1m": {"id": "1m", "name": "1 tháng", "price": 80000}},
    }

    def details(amount, code, *_a, **_k):
        return {"qr_url": f"https://qr.invalid/{code}?amount={int(amount)}", "bank_name": "QA BANK",
                "bank_number": "0", "bank_holder_name": "QA TEST RECIPIENT"}

    monkeypatch.setattr(orders_mod, "create_zalopay_qr", details)
    monkeypatch.setattr(app_mod, "create_zalopay_qr", details)
    monkeypatch.setattr("services.bank.create_zalopay_qr", details)
    return qa_env


def _client():
    orders_mod._order_ip_tracker.clear()
    client = app_mod.app.test_client()
    client.environ_base["REMOTE_ADDR"] = "10." + ".".join(str(1 + secrets.randbelow(250)) for _ in range(3))
    return client


def _phone():
    return "09" + "".join(secrets.choice("0123456789") for _ in range(8))


def _link():
    return GOOD_LINK + str(secrets.randbelow(900) + 100)


def _post(path, payload, **kwargs):
    res = _client().post(path, json={"privacy_consent": True, "zalo": _phone(), **payload}, **kwargs)
    return res.status_code, res.get_json() or {}


def _row(code):
    db = models.SessionLocal()
    try:
        db.expire_all()
        return db.get(models.Order, code)
    finally:
        db.close()


def _qr_amount(url):
    return int(parse_qs(urlparse(url).query)["amount"][0])


def _mxh(quantity, link=None):
    link = link or _link()
    return {"service_type": "mxh", "service_id": "tt_cheap", "quantity": quantity, "link": link, "target": link}


@pytest.mark.parametrize("path", ["/api/order/create", "/api/mxh/order"])
def test_small_direct_order_is_saved_with_the_amount_the_qr_charges(shop, path):
    status, data = _post(path, _mxh(100))
    assert status == 200, data
    code = data.get("order_id") or data.get("order_code") or data["order"]["order_id"]
    order = _row(code)
    assert int(order.amount) == 2000
    assert _qr_amount(order.qr_url) == 2000
    assert order.amount_formatted.startswith("2.000")


@pytest.mark.parametrize("path", ["/api/order/create", "/api/mxh/order"])
def test_vietqr_minimum_applies_after_a_partial_voucher_and_not_after_a_full_one(shop, path):
    for face_value, expected in ((9000, 2000), (50000, 0)):
        voucher = f"QAV{secrets.token_hex(4).upper()}"
        models.create_refund_voucher_manual(None, amount=face_value, code=voucher)
        status, data = _post(path, {**_mxh(5000), "voucher_code": voucher})
        assert status == 200, data
        code = data.get("order_id") or data.get("order_code") or data["order"]["order_id"]
        order = _row(code)
        assert int(order.amount) == expected
        if expected:
            assert _qr_amount(order.qr_url) == expected
        else:
            assert not order.qr_url


def test_asking_twice_for_the_same_small_order_reuses_the_pending_one(shop):
    client, phone, payload = _client(), _phone(), _mxh(100)
    codes = set()
    for _ in range(2):
        data = client.post("/api/mxh/order", json={"privacy_consent": True, "zalo": phone, **payload}).get_json()
        assert data.get("success"), data
        codes.add(data.get("order_id") or data.get("order_code") or data["order"]["order_id"])
    assert len(codes) == 1


def test_custom_chungsuc_packs_have_one_limit_everywhere(shop):
    item = {"service_type": "chungsuc", "package_id": "goi_tuy_chon", "code": "QACODE88", "target": "QACODE88"}
    quote = _client().post("/api/cart/quote", json={"items": [{**item, "custom_packs": 501}]}).get_json()
    assert quote["items"][0]["eligible"] is False
    assert _post("/api/order/create", {**item, "custom_packs": 501})[0] == 400
    assert _post("/api/chungsuc/order", {**item, "custom_packs": 501})[0] == 400


def _bundle(items, price):
    db = models.SessionLocal()
    try:
        slug = f"qa-{secrets.token_hex(4)}"
        db.add(models.ServiceBundle(slug=slug, title="Combo QA", items_json=json.dumps(items), promo_price=price,
                                    original_price=price, is_active=True))
        db.commit()
        return slug
    finally:
        db.close()


MXH_ITEM = {"service_type": "mxh", "package_id": "tt_cheap", "package_name": "Views", "quantity": 500, "unit_price": 900}
SPOTIFY_ITEM = {"service_type": "premium", "package_id": "1m", "package_type": "spotify", "package_name": "Spotify",
                "quantity": 1, "unit_price": 80000}


def test_small_combo_total_matches_its_qr(shop):
    slug = _bundle([MXH_ITEM, {**MXH_ITEM, "quantity": 400}], 1500)
    status, data = _post("/api/bundles/order", {"bundle_slug": slug, "targets": {"0": _link(), "1": _link()}})
    assert status == 200, data
    db = models.SessionLocal()
    try:
        children = db.query(models.Order).filter(models.Order.batch_code == data["order_id"]).all()
        batch = db.get(models.CartBatch, data["order_id"])
        assert sum(int(c.amount) for c in children) == int(batch.total_amount) == 2000
        assert {_qr_amount(c.qr_url) for c in children} == {2000}
    finally:
        db.close()


@pytest.mark.parametrize("item,bad", [
    (MXH_ITEM, "<b>x</b>"), (MXH_ITEM, "javascript:alert(1)"), (MXH_ITEM, "https://a.vn/<script>"),
    (SPOTIFY_ITEM, "khong-phai-email"), (SPOTIFY_ITEM, "<b>qa@example.com</b>"),
])
def test_combo_refuses_what_checkout_refuses(shop, item, bad):
    slug = _bundle([item], 90000)
    status, data = _post("/api/bundles/order", {"bundle_slug": slug, "targets": {"0": bad}})
    assert status == 400, data
    assert data["invalid_item_index"] == 0


def _pending(service_type, **fields):
    code = f"QA{secrets.token_hex(4).upper()}"
    extra = fields.pop("extra", {})
    db = models.SessionLocal()
    try:
        db.add(models.Order(order_id=code, service_type=service_type, amount=80000, status="PENDING", zalo="0901234567",
                            token=secrets.token_hex(16), extra_data=json.dumps(extra), created_at=models.now_gmt7(),
                            **fields))
        db.commit()
        return code
    finally:
        db.close()


@pytest.mark.parametrize("service_type,fields,bad,good", [
    ("premium", {"package_id": "1m", "extra": {"platform": "spotify"}}, "khong-phai-email", "qa2@example.com"),
    ("mxh", {"package_id": "tt_cheap"}, "https://www.tiktok.com/@qa/<script>", GOOD_LINK),
])
def test_editing_a_target_follows_the_checkout_rules(shop, service_type, fields, bad, good):
    code = _pending(service_type, target="qa@example.com", **fields)
    for value, expected in ((bad, 400), (good, 200)):
        res = _client().post("/api/order/update-target", json={"order_id": code, "new_target": value,
                                                              "token": _row(code).token}, headers=owner_headers(code))
        assert res.status_code == expected, res.get_json()
    assert _row(code).target == good


@pytest.mark.parametrize("service_type,fields,bad", [
    ("premium", {"package_id": "1m", "extra": {"platform": "spotify"}}, "khong-phai-email"),
    ("mxh", {"package_id": "tt_cheap"}, "<script>alert(1)</script>"),
])
def test_gift_claim_follows_the_checkout_rules_and_keeps_the_gift(shop, service_type, fields, bad):
    code = _pending(service_type, target="GIFT_PENDING", **fields)
    token = models.create_gift_record(None, code, service_type, 1, "QA", "", package_name="QA")
    models.mark_gift_ready_by_order(None, code)
    res = _client().post(f"/api/gift/{token}/claim", json={"target": bad})
    assert res.status_code == 400, res.get_json()
    db = models.SessionLocal()
    try:
        gift = db.query(models.GiftLink).filter_by(gift_token=token).one()
        assert str(gift.claim_status).upper() != "CLAIMED"
    finally:
        db.close()


@pytest.mark.parametrize("service_type,bad", [("mxh", "<b>abcd</b>"), ("mxh", "data:text/html,x"), ("premium", "a b@example.com"),
                                              ("premium", "<b>x</b>")])
def test_gift_code_targets_refuse_markup(service_type, bad):
    ok, cleaned, message = orders_mod._validate_and_clean_reward_target(service_type, bad)
    assert not ok and not cleaned and message
