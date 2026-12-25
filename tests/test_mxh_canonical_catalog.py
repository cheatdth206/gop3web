"""BUG-006: every selling path uses one canonical MXH row per public service_id."""
import copy

import pytest


def mxh_row(sid, name, unit_price, *, platform="tiktok", action="view", minimum=1000, maximum=100000, **kw):
    return {
        "id": str(sid), "service_id": sid, "name": name, "platform": platform,
        "category": platform, "action": action, "price_per_unit": unit_price,
        "price_per_1k": int(round(unit_price * 1000)), "min": minimum, "max": maximum,
        "active": True, "admin_disabled": False, "is_maintenance": False,
        "upstream_available": True, **kw,
    }


def cfg_fixture():
    return {
        "services_enabled": {"mxh": True},
        "tangtim": {"enabled": True},
        "services": [
            mxh_row(23820, "TikTok Video Views", 1.96),
            mxh_row(3234, "Tim Việt", 15.71, action="like", minimum=50, maximum=200),
            mxh_row(298064, "Like Việt", 36.40, platform="facebook", action="like", maximum=50000),
            mxh_row(3227, "View Story", 76.72, platform="facebook", action="view", maximum=10000),
            mxh_row(555, "Gói đã đóng", 2.01, active=False, admin_disabled=True),
        ],
        "featured_packages": [
            mxh_row(23820, "50.000 view cũ", 1.85, price=12500, default_qty=50000),
            mxh_row(3234, "1.000 tim cũ", 14.82, action="like", minimum=50, maximum=200, price=8500, default_qty=1000),
            mxh_row(298064, "1.000 Like cũ", 34.32, platform="facebook", action="like", minimum=50, maximum=50000),
            mxh_row(3227, "Facebook Follower cũ", 72.34, platform="facebook", action="follow", minimum=50, maximum=10000),
            mxh_row(3234, "Gói tùy chọn cũ", 14.82, action="like", minimum=50, maximum=200, price=4250, default_qty=500),
            mxh_row(555, "Gói stale còn bật", 0.01),
            mxh_row(444, "TikTok View riêng", 2.50),
        ],
    }


def no_write(*args, **kwargs):
    pytest.fail("A catalog test reached a financial or upstream side effect")


def patch_public_catalog(monkeypatch, app_mod, cfg):
    monkeypatch.setattr(app_mod, "load_config", lambda: copy.deepcopy(cfg))
    monkeypatch.setattr(app_mod, "_get_public_hotlike_service_status", lambda **kw: {})
    monkeypatch.setattr(app_mod, "_get_mxh_recent_24h_speed_map_safe", lambda: {})
    monkeypatch.setattr(app_mod, "_get_public_catalog_version", lambda **kw: "test")
    monkeypatch.setattr(app_mod, "is_sale_active", lambda: (False, 0))


def test_canonical_first_deduplicates_preserves_featured_only_without_mutating():
    from services.tangtim_client import canonical_mxh_services_by_id

    cfg = cfg_fixture()
    before = copy.deepcopy(cfg)
    rows = canonical_mxh_services_by_id(cfg)
    assert list(rows) == ["23820", "3234", "298064", "3227", "555", "444"]
    assert rows["23820"] is cfg["services"][0]
    assert rows["3234"]["price_per_unit"] == 15.71
    assert rows["3227"]["name"] == "View Story"
    assert rows["555"]["active"] is False
    assert rows["444"] is cfg["featured_packages"][-1]
    assert cfg == before


def test_public_featured_mirrors_canonical_price_name_limits_and_filters_disabled(monkeypatch):
    import app as app_mod

    cfg = cfg_fixture()
    patch_public_catalog(monkeypatch, app_mod, cfg)
    with app_mod.app.test_request_context("/api/mxh/services?fresh=1"):
        response = app_mod.app.make_response(app_mod.get_mxh_services())
    assert response.status_code == 200
    body = response.get_json()
    regular = {str(r["service_id"]): r for r in body["services"]}
    featured = {str(r["service_id"]): r for r in body["featured"]}
    assert len(body["featured"]) == len(featured) == 5
    assert len(body["services"]) == len(regular) == 5
    assert "555" not in regular and "555" not in featured
    assert regular == featured
    assert regular["23820"]["price_per_1k"] == 1960
    assert regular["3234"]["max"] == 200
    assert regular["3234"].get("default_qty", 100) <= 200
    assert "price" not in regular["3234"]
    assert regular["3227"]["name"] == "View Story" and regular["3227"]["action"] == "view"


@pytest.mark.parametrize("sid,qty,amount,name", [
    ("23820", 1000, 1960, "TikTok Video Views"),
    ("3234", 100, 1571, "Tim Việt"),
    ("298064", 1000, 36400, "Like Việt"),
    ("3227", 1000, 76720, "View Story"),
    ("444", 1000, 2500, "TikTok View riêng"),
])
def test_real_cart_quote_matches_canonical_public_service(monkeypatch, sid, qty, amount, name):
    import routes.orders as orders

    cfg = cfg_fixture()
    monkeypatch.setattr(orders, "check_service_active", lambda *a: (True, ""))
    monkeypatch.setattr(orders, "check_upstream_balance_guard", lambda *a, **kw: (True, ""))
    calc = orders.calculate_cart_item_server(
        cfg, {"service_type": "mxh", "service_id": sid, "quantity": qty},
        services_enabled=cfg["services_enabled"], quote_only=True,
    )
    assert calc["amount"] == amount and calc["package_id"] == sid
    assert calc["package_name"].startswith(name + " (")


def test_inactive_canonical_cannot_be_resurrected_for_quote_or_direct_order(monkeypatch):
    import app as app_mod
    import routes.orders as orders

    cfg = cfg_fixture()
    patch_public_catalog(monkeypatch, app_mod, cfg)
    monkeypatch.setattr(orders, "check_service_active", lambda *a: (True, ""))
    monkeypatch.setattr(orders, "check_upstream_balance_guard", no_write)
    monkeypatch.setattr(app_mod, "_lookup_app_idempotent_order", lambda *a, **k: None)
    monkeypatch.setattr(app_mod, "_enforce_public_order_guards", lambda *a, **k: ("127.0.0.1", None))
    monkeypatch.setattr(app_mod, "get_services_enabled", lambda *a: cfg["services_enabled"])
    monkeypatch.setattr(app_mod, "generate_order_id", no_write)
    item = {"service_type": "mxh", "service_id": "555", "quantity": 1000,
            "is_gift": True, "privacy_consent": True, "zalo": "0912345678"}
    with pytest.raises(ValueError, match="tạm bảo trì"):
        orders.calculate_cart_item_server(cfg, item, services_enabled=cfg["services_enabled"], quote_only=True)
    with app_mod.app.test_request_context("/api/mxh/order", method="POST", json=item):
        resp = app_mod.app.make_response(app_mod.create_mxh_order())
    assert resp.status_code == 400 and resp.get_json()["success"] is False


def test_bot_ai_and_customer_packages_share_real_canonical_rate(monkeypatch):
    from services import telegram_price_consult as consult
    from services import telegram_customer_service as customer

    cfg = cfg_fixture()
    monkeypatch.setattr(customer.config_manager, "load_config", lambda: copy.deepcopy(cfg))
    ai_rows = {x["service_id"]: x for x in consult._active_candidates(cfg, "tiktok", "view", 1000)}
    tg_rows = {x["package_id"]: x for x in customer._load_mxh_packages_for_bot(platform="tiktok")}
    assert "555" not in ai_rows and "555" not in tg_rows
    assert ai_rows["23820"]["price"]["amount"] == 1960
    assert tg_rows["23820"]["price_per_1k"] == 1960
    assert tg_rows["23820"]["base_name"] == "TikTok Video Views"
    assert tg_rows["3234"]["max_qty"] == 200 and tg_rows["3234"]["unit_price"] == 15.71
    assert "444" in ai_rows and "444" in tg_rows


def test_bundle_catalog_uses_canonical_and_no_fabricated_or_stale_per_1k(monkeypatch):
    from services import bundle_service as bundle

    cfg = cfg_fixture()
    # Stale convenience field even on canonical row is not authoritative.
    cfg["services"][0]["price_per_1k"] = 1850
    cfg["featured_packages"].append(mxh_row(888, "Không có giá thực", 0))
    monkeypatch.setattr(bundle, "_load_catalog_source_config", lambda **kw: (copy.deepcopy(cfg), {}, {}))
    rows = {x["package_id"]: x for x in bundle.get_unified_bundle_catalog()["mxh"]}
    assert rows["23820"]["unit_price"] == 1960
    assert rows["3227"]["name"] == "View Story"
    assert rows["3234"]["max_qty"] == 200
    assert "555" not in rows and "888" not in rows and "444" in rows


def test_stale_bot_featured_name_requires_reselect_before_calculating(monkeypatch):
    from types import SimpleNamespace
    from services import telegram_customer_service as customer

    cfg = cfg_fixture()
    monkeypatch.setattr(customer.config_manager, "load_config", lambda: copy.deepcopy(cfg))
    monkeypatch.setattr(customer, "_update_customer_session", lambda *a, **kw: None)
    sent = []
    monkeypatch.setattr(customer, "send_customer_message", lambda *a, **kw: sent.append(a))
    monkeypatch.setattr(customer, "_main_menu_keyboard", lambda: {})
    monkeypatch.setattr(customer, "_prompt_for_zalo", no_write)
    sess = SimpleNamespace(get_draft=lambda: {"pending_qty_package": {
        "package_id": "3227", "package_type": "facebook", "base_name": "Facebook Follower cũ"
    }})
    ans = customer._handle_quantity_input(None, sess, "123", "1000")
    assert ans["action"] == "service_changed"
    assert sent and "chọn lại" in sent[0][1]
