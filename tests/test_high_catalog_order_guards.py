"""Regression coverage for the two HIGH-risk catalog/order defects."""
import copy

import pytest

from services.tangtim_client import (
    enforce_mxh_test_catalog_lock,
    is_mxh_service_tangtim_ready,
    is_mxh_test_service,
)
from utils import resolve_locket_package_pricing, validate_locket_order_package


TEST_IDS = (21277, 297527, 297710)


def mxh_row(sid, name="Dịch vụ Threads thật"):
    return {
        "id": str(sid), "service_id": sid, "name": name,
        "platform": "threads", "action": "like", "active": True,
        "admin_disabled": False, "upstream_available": True,
        "is_maintenance": False, "price_per_unit": 15.0,
        "price_per_1k": 15000, "min": 10, "max": 50000,
    }


def sample_cfg():
    return {
        "services_enabled": {"mxh": True, "locket": True},
        "tangtim": {"enabled": True},
        "services": [*[mxh_row(i) for i in TEST_IDS],
                     mxh_row(999991, "TEST CẤM DÙNG"), mxh_row(2045)],
        "featured_packages": [mxh_row(297527, "Renamed feature")],
        "locket_packages": {
            "with_dns": {"name": "Gói giữ Gold", "price": 30000},
            "no_dns": {"name": "Gói cơ bản", "price": 17000},
            "off": {"name": "Gói đã tắt", "price": 20000, "active": False},
        },
    }


def forbidden(*args, **kwargs):
    pytest.fail("Blocked request reached a downstream operation or persistence")


def as_response(app_mod, handler, path, payload):
    with app_mod.app.test_request_context(path, method="POST", json=payload):
        return app_mod.app.make_response(handler())


@pytest.mark.parametrize("sid", TEST_IDS)
def test_test_service_is_blocked_even_if_renamed_or_reactivated(sid):
    cfg = sample_cfg()
    item = mxh_row(sid)
    assert is_mxh_test_service(item, cfg=cfg)
    assert not is_mxh_service_tangtim_ready(item, cfg=cfg)
    # An internal display alias does not bypass the mapped provider ID.
    mapped = {"id": "custom-alias", "provider_service_id": sid, "name": "Đã đổi tên"}
    assert is_mxh_test_service(mapped, cfg=cfg)
    enforce_mxh_test_catalog_lock(cfg)
    row = next(r for r in cfg["services"] if r["service_id"] == sid)
    assert row["is_test"] is True
    assert row["active"] is False and row["admin_disabled"] is True
    assert row["is_maintenance"] is True and row["maintenance_reason"]
    assert cfg["services"][-1] == mxh_row(2045)


def test_test_name_match_is_specific_and_case_accent_insensitive():
    assert is_mxh_test_service(mxh_row(999991, "TEST CẤM DÙNG (không hỗ trợ)"))
    assert is_mxh_test_service(mxh_row(999992, "test cam dung"))
    assert not is_mxh_test_service(mxh_row(999993, "Tested fast service"))
    assert not is_mxh_test_service(mxh_row(2045))


def test_test_rows_not_exposed_by_public_catalog(monkeypatch):
    import app as app_mod

    cfg = sample_cfg()
    monkeypatch.setattr(app_mod, "load_config", lambda: copy.deepcopy(cfg))
    monkeypatch.setattr(app_mod, "_get_public_hotlike_service_status", lambda **kw: {})
    monkeypatch.setattr(app_mod, "_get_mxh_recent_24h_speed_map_safe", lambda: {})
    monkeypatch.setattr(app_mod, "_get_public_catalog_version", lambda **kw: "test")
    monkeypatch.setattr(app_mod, "is_sale_active", lambda: (False, 0))
    with app_mod.app.test_request_context("/api/mxh/services?fresh=1"):
        response = app_mod.app.make_response(app_mod.get_mxh_services())
    assert response.status_code == 200
    payload = response.get_json()
    assert {str(s["service_id"]) for s in payload["services"]} == {"2045"}
    assert payload["featured"] == []


@pytest.mark.parametrize("sid", TEST_IDS)
def test_checkout_and_direct_mxh_order_reject_test_service(monkeypatch, sid):
    import app as app_mod
    import routes.orders as orders

    cfg = sample_cfg()
    monkeypatch.setattr(app_mod, "load_config", lambda: copy.deepcopy(cfg))
    monkeypatch.setattr(app_mod, "_enforce_public_order_guards", lambda *a, **k: ("127.0.0.1", None))
    monkeypatch.setattr(app_mod, "get_services_enabled", lambda *a, **k: cfg["services_enabled"])
    monkeypatch.setattr(app_mod, "_lookup_app_idempotent_order", lambda *a, **k: None)
    monkeypatch.setattr(app_mod, "generate_order_id", forbidden)
    monkeypatch.setattr(orders, "check_service_active", lambda *a, **k: (True, ""))
    monkeypatch.setattr(orders, "check_upstream_balance_guard", forbidden)
    item = {"service_type": "mxh", "service_id": str(sid), "quantity": 1000,
            "is_gift": True, "privacy_consent": True, "zalo": "0912345678"}
    resp = as_response(app_mod, app_mod.create_mxh_order, "/api/mxh/order", item)
    assert resp.status_code == 400 and resp.get_json()["success"] is False
    assert "tạm đóng" in resp.get_json()["msg"]
    with pytest.raises(ValueError, match="MXH"):
        orders.calculate_cart_item_server(cfg, item, services_enabled=cfg["services_enabled"], quote_only=True)


def test_admin_test_service_cannot_be_reenabled(monkeypatch):
    import app as app_mod

    cfg = sample_cfg()
    monkeypatch.setattr(app_mod, "load_config", lambda: copy.deepcopy(cfg))
    monkeypatch.setattr(app_mod, "save_config", forbidden)
    with app_mod.app.test_request_context("/api/admin/mxh/service/21277/toggle-active", method="POST", json={"active": True}):
        response = app_mod.app.make_response(app_mod.admin_toggle_mxh_service_active.__wrapped__("21277"))
        assert response.status_code == 400
    response = as_response(app_mod, app_mod.admin_batch_toggle_mxh_services.__wrapped__,
                           "/api/admin/mxh/services/batch-toggle",
                           {"service_ids": ["21277", "2045"], "active": True})
    assert response.status_code == 400
    with app_mod.app.test_request_context("/api/admin/service/21277/toggle-maintenance", method="POST"):
        response = app_mod.app.make_response(app_mod.admin_toggle_service_maintenance.__wrapped__("21277"))
        assert response.status_code == 400
    formatted = app_mod.format_mxh_service_for_client(mxh_row(21277), cfg=cfg)
    assert formatted["active"] is False and formatted["is_maintenance"] is True


@pytest.mark.parametrize("payload", [
    {"package_id": "xxx"}, {"package_type": "xxx"},
    {"package_id": "xxx", "package_type": "with_dns"},
    {"package_id": "no_dns", "package_type": "with_dns"},
    {"package_id": ""}, {"package_type": None}, {"package_id": 1},
])
def test_invalid_locket_package_is_never_defaulted(payload):
    cfg = sample_cfg()
    with pytest.raises(ValueError, match="Gói Locket không hợp lệ"):
        validate_locket_order_package(cfg, payload)
    invalid = resolve_locket_package_pricing(cfg, "xxx")
    assert invalid["package_type"] == "xxx" and invalid["found"] is False
    assert invalid["amount"] == 0


def test_valid_configured_locket_packages_keep_prices_and_omitted_default():
    cfg = sample_cfg()
    assert validate_locket_order_package(cfg, {}) == "with_dns"
    assert validate_locket_order_package(cfg, {"package_type": "with_dns", "package_id": "with_dns"}) == "with_dns"
    assert validate_locket_order_package(cfg, {"package_id": "no_dns"}) == "no_dns"
    assert resolve_locket_package_pricing(cfg, "with_dns")["amount"] == 30000
    assert resolve_locket_package_pricing(cfg, "no_dns")["amount"] == 17000
    with pytest.raises(ValueError, match="không nhận đơn"):
        validate_locket_order_package(cfg, {"package_id": "off"})
    with pytest.raises(ValueError, match="không hợp lệ"):
        validate_locket_order_package({}, {})


@pytest.mark.parametrize("path", ["/api/locket/order", "/api/payment/create-order"])
def test_direct_locket_endpoint_rejects_before_side_effects(monkeypatch, path):
    import app as app_mod

    monkeypatch.setattr(app_mod, "load_config", sample_cfg)
    monkeypatch.setattr(app_mod, "_enforce_public_order_guards", forbidden)
    monkeypatch.setattr(app_mod, "_lookup_app_idempotent_order", forbidden)
    monkeypatch.setattr(app_mod, "generate_order_id", forbidden)
    body = {"username": "@abc", "package_id": "xxx", "zalo": "0912345678", "privacy_consent": True}
    resp = as_response(app_mod, app_mod.create_locket_order, path, body)
    assert resp.status_code == 400 and resp.get_json()["success"] is False
    assert resp.get_json()["msg"] == "Gói Locket không hợp lệ."


def test_generic_order_endpoint_rejects_invalid_locket_before_db(monkeypatch):
    import app as app_mod
    import routes.orders as orders

    monkeypatch.setattr(orders.config_manager, "load_config", sample_cfg)
    monkeypatch.setattr(orders, "check_order_rate_limit", lambda *a: True)
    monkeypatch.setattr(orders, "verify_turnstile", lambda *a: True)
    monkeypatch.setattr(orders.models, "is_blacklisted", forbidden)
    monkeypatch.setattr(orders.models, "SessionLocal", forbidden)
    monkeypatch.setattr(orders, "generate_order_id", forbidden)
    body = {"service_type": "locket", "username": "@abc", "package_id": "xxx",
            "zalo": "0912345678", "privacy_consent": True}
    resp = as_response(app_mod, orders.create_order, "/api/order/create", body)
    assert resp.status_code == 400 and resp.get_json()["success"] is False
    assert resp.get_json()["msg"] == "Gói Locket không hợp lệ."


def test_cart_quote_keeps_valid_price_but_rejects_unknown_before_profile(monkeypatch):
    import routes.orders as orders

    cfg = sample_cfg()
    monkeypatch.setattr(orders, "check_service_active", lambda *a: (True, ""))
    item = {"service_type": "locket", "package_id": "xxx"}
    with pytest.raises(ValueError, match="Gói Locket không hợp lệ"):
        orders.calculate_cart_item_server(cfg, item, services_enabled=cfg["services_enabled"], quote_only=True)
    item["package_id"] = "no_dns"
    quote = orders.calculate_cart_item_server(cfg, item, services_enabled=cfg["services_enabled"], quote_only=True)
    assert quote["package_id"] == "no_dns" and quote["amount"] == 17000
