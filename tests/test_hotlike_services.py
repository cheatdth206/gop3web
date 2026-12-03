import time
from copy import deepcopy
from urllib.parse import parse_qs, urlparse

import app as app_module
from app import app


def admin_client():
    client = app.test_client()
    with client.session_transaction() as admin_session:
        admin_session["is_admin"] = True
        admin_session["admin_expires_at"] = time.time() + 3600
    return client


def hotlike_payload():
    return {
        "services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "price_tiers": [
                    {"quantity": 1000, "provider_cost": 1000},
                    {"quantity": 2000, "provider_cost": 2000},
                    {"quantity": 5000, "provider_cost": 5000},
                    {"quantity": 10000, "provider_cost": 9000}
                ],
                "markup_percent": 200,
                "provider_service_id": "fire-id"
            },
            "moment": {
                "enabled": False,
                "min_quantity": 5000,
                "price_tiers": [
                    {"quantity": 1000, "provider_cost": 800},
                    {"quantity": 10000, "provider_cost": 8000}
                ],
                "markup_percent": 200,
                "provider_service_id": "moment-id"
            }
        },
        "balance_alert_threshold": 2000
    }


def test_legacy_hotlike_dispatch_uses_exported_autonhanh_submitter(monkeypatch):
    import services.partners as partners

    order = {
        "order_id": "HLTEST1234",
        "service_type": "hotlike",
        "uid": "4300808049198193",
        "quantity": 2000
    }
    expected = (True, {"id": "partner-order-1"})
    saved_orders = {}
    monkeypatch.setattr(app_module, "load_config", lambda: {"autonhanh": {"enabled": True}})
    monkeypatch.setattr(app_module, "load_orders", lambda: {})
    monkeypatch.setattr(app_module, "save_orders", lambda orders: saved_orders.update(orders))
    monkeypatch.setattr(partners, "autonhanh_submit_hotlike_order", lambda submitted, cfg: expected)

    assert app_module.autonhanh_process_order(order, force=True) == expected
    assert saved_orders[order["order_id"]] is order


def test_hotlike_batch_surfaces_invalid_shop_mode_without_overrides(monkeypatch):
    import services.partners as partners

    class ErrorResponse:
        status_code = 400
        text = '{"error":"INVALID_SHOP_MODE"}'

        def json(self):
            return {"error": "INVALID_SHOP_MODE"}

    class EmptySession:
        def query(self, model):
            return self

        def filter_by(self, **kwargs):
            return self

        def first(self):
            return None

        def close(self):
            pass

    posted = {}
    monkeypatch.setattr(partners, "_autonanh_headers", lambda cfg: ({"x-api-token": "test"}, "api_token", None))
    monkeypatch.setattr(partners, "_autonanh_resolve_hotlike_service", lambda headers, kind, cfg: ("fire-service", None))
    monkeypatch.setattr(partners.requests, "post", lambda url, **kwargs: posted.update(kwargs) or ErrorResponse())
    monkeypatch.setattr(partners.models, "SessionLocal", EmptySession)
    monkeypatch.setattr(partners, "send_telegram_msg", lambda message: None)

    ok, result = partners.autonhanh_submit_hotlike_order({
        "order_id": "HLTEST1234",
        "uid": "4300808049198193",
        "quantity": 2000
    }, {})

    assert ok is False
    assert "INVALID_SHOP_MODE" in result
    assert "Verify the shop/API credentials" in result
    assert posted["json"] == {
        "serviceCode": "fire-service",
        "quantity": 2000,
        "lines": ["4300808049198193"]
    }


def test_chungsuc_batch_surfaces_invalid_shop_mode_without_overrides(monkeypatch):
    import services.partners as partners

    class ErrorResponse:
        status_code = 400
        text = '{"error":"INVALID_SHOP_MODE"}'

        def json(self):
            return {"error": "INVALID_SHOP_MODE"}

    posted = {}
    monkeypatch.setattr(partners.config_manager, "load_config", lambda: {"autonhanh": {"enabled": True}})
    monkeypatch.setattr(partners, "_autonanh_headers", lambda cfg: ({"x-api-token": "test"}, "api_token", None))
    monkeypatch.setattr(partners, "autonhanh_fetch_balance", lambda: (None, None))
    monkeypatch.setattr(partners.requests, "post", lambda url, **kwargs: posted.update(kwargs) or ErrorResponse())

    ok, result = partners.autonhanh_process_order({
        "order_id": "CS123456",
        "code": "INVITECODE",
        "package_id": "full_3_ruong"
    }, force=True)

    assert ok is False
    assert "INVALID_SHOP_MODE" in result
    assert "endpoint supports the submitted service and payload" in result
    assert posted["json"] == {
        "invite_code": "INVITECODE",
        "pack_count": 9,
        "note": "DTH Portal #CS123456"
    }
    assert posted["headers"]["Idempotency-Key"]


def test_autonanh_error_reports_conflict_and_rate_limit_details():
    import services.partners as partners

    class ErrorResponse:
        def __init__(self, status_code, body, payload, headers=None):
            self.status_code = status_code
            self.text = str(body)
            self.payload = payload
            self.headers = headers or {}

        def json(self):
            return self.payload

    conflict = ErrorResponse(
        409,
        '{"error":"IDEMPOTENCY_CONFLICT","message":"Key already used"}',
        {"error": "IDEMPOTENCY_CONFLICT", "message": "Key already used"}
    )
    rate_limited = ErrorResponse(
        429,
        '{"error":"RATE_LIMITED","message":"Try again later"}',
        {"error": "RATE_LIMITED", "message": "Try again later"},
        {"Retry-After": "8"}
    )
    rate_limited_by_body = ErrorResponse(
        429,
        '{"error":"RATE_LIMITED","details":{"retryAfterSeconds":5}}',
        {"error": "RATE_LIMITED", "details": {"retryAfterSeconds": 5}}
    )

    conflict_message = partners._autonanh_http_error("https://autonhanh.com/api/batches", conflict)
    rate_limit_message = partners._autonanh_http_error("https://autonhanh.com/api/batches", rate_limited)
    body_rate_limit_message = partners._autonanh_http_error(
        "https://autonhanh.com/api/batches",
        rate_limited_by_body
    )

    assert "HTTP 409" in conflict_message
    assert "IDEMPOTENCY_CONFLICT" in conflict_message
    assert "HTTP 429" in rate_limit_message
    assert "Retry-After: 8s" in rate_limit_message
    assert "Retry-After: 5s" in body_rate_limit_message


def test_public_hotlike_prices_apply_markup_without_exposing_provider_fields():
    services, default_service = app_module.build_hotlike_public_services({
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "price_tiers": [
                    {"quantity": 1000, "provider_cost": 1000},
                    {"quantity": 2000, "provider_cost": 2000},
                    {"quantity": 10000, "provider_cost": 9000},
                    {"quantity": 100000, "provider_cost": 69000}
                ],
                "markup_percent": 200,
                "provider_service_id": "internal-fire-id"
            },
            "moment": {
                "enabled": True,
                "min_quantity": 2000,
                "price_tiers": [
                    {"quantity": 1000, "provider_cost": 800},
                    {"quantity": 10000, "provider_cost": 8000},
                    {"quantity": 20000, "provider_cost": 15000},
                    {"quantity": 50000, "provider_cost": 38000},
                    {"quantity": 100000, "provider_cost": 75000},
                    {"quantity": 200000, "provider_cost": 140000},
                    {"quantity": 400000, "provider_cost": 220000},
                    {"quantity": 500000, "provider_cost": 250000},
                    {"quantity": 1000000, "provider_cost": 350000}
                ],
                "markup_percent": 200,
                "provider_service_id": "internal-moment-id"
            }
        }
    })

    assert default_service["id"] == "fire"
    assert services[0]["sale_price_per_thousand"] == 2000
    assert services[0]["sale_tiers"][2]["sale_total_price"] == 27000
    assert services[0]["sale_tiers"][-1]["sale_price_per_thousand"] == 2070
    assert services[0]["sale_tiers"][-1]["sale_total_price"] == 207000
    assert services[1]["available"] is True
    assert services[1]["sale_tiers"][-1]["sale_total_price"] == 1050000
    assert all("provider_service_id" not in service for service in services)
    assert all("price_tiers" not in service for service in services)


def test_hotlike_checkout_uses_bank_defaults_and_returns_complete_vietqr(monkeypatch):
    cfg = {
        "payment": {
            "bank_id": "",
            "bank_name": "",
            "account_number": "",
            "account_name": ""
        },
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "price_tiers": [
                    {"quantity": 2000, "provider_cost": 1000},
                    {"quantity": 5000, "provider_cost": 2500}
                ],
                "markup_percent": 200,
                "provider_service_id": "fire-id"
            }
        }
    }
    monkeypatch.setattr(app_module, "load_config", lambda: deepcopy(cfg))
    monkeypatch.setattr(app_module, "save_orders", lambda orders: True)

    response = app.test_client().post(
        "/api/hotlike/create-order",
        json={"uid": "4300808049198193", "service_key": "fire", "quantity": 2000}
    )

    assert response.status_code == 200
    data = response.get_json()
    order = data["order"]
    assert data["success"] is True
    assert all(data[key] for key in ("order_code", "amount", "qr_url", "bank_name", "account_no", "account_name"))
    assert data["order_code"] == order["order_id"]
    assert data["amount"] == order["amount"]
    assert order["qr_url"].startswith("https://img.vietqr.io/image/970454-99ZP24261M43061759-compact2.png?")
    assert parse_qs(urlparse(order["qr_url"]).query) == {
        "amount": [str(order["amount"])],
        "addInfo": [order["order_id"]],
        "accountName": ["ZALOPAY_DINH TUAN HUNG"]
    }
    assert order["bank_name"] == "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    assert order["account_no"] == "99ZP24261M43061759"
    assert order["account_name"] == "ZALOPAY_DINH TUAN HUNG"


def test_hotlike_admin_config_saves_both_services_and_threshold(monkeypatch):
    saved_config = {"unrelated_setting": "preserve"}

    def load_test_config():
        return deepcopy(saved_config)

    def save_test_config(updated):
        saved_config.clear()
        saved_config.update(deepcopy(updated))
        return True

    monkeypatch.setattr(app_module, "load_config", load_test_config)
    monkeypatch.setattr(app_module, "save_config", save_test_config)

    response = admin_client().post(
        "/api/admin/hotlike/config",
        json=hotlike_payload()
    )

    assert response.status_code == 200
    assert response.get_json()["success"] is True
    assert saved_config["unrelated_setting"] == "preserve"
    assert saved_config["hotlike_services"]["fire"]["markup_percent"] == 200
    assert saved_config["hotlike_services"]["fire"]["price_tiers"][-1]["quantity"] == 10000
    assert saved_config["hotlike_services"]["moment"]["min_quantity"] == 5000
    assert saved_config["hotlike_services"]["balance_alert_threshold"] == 2000


def test_hotlike_admin_config_rejects_minimum_below_2000(monkeypatch):
    saved_config = {}
    monkeypatch.setattr(app_module, "load_config", lambda: deepcopy(saved_config))
    monkeypatch.setattr(app_module, "save_config", lambda updated: saved_config.update(updated))
    payload = hotlike_payload()
    payload["services"]["fire"]["min_quantity"] = 1999

    response = admin_client().post("/api/admin/hotlike/config", json=payload)

    assert response.status_code == 400
    assert response.get_json()["success"] is False
    assert saved_config == {}


def test_hotlike_customer_page_shows_both_modes_but_keeps_checkout_disabled():
    response = app.test_client().get("/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'name="hotLikeService"' in html
    assert 'id="hotLikeQuantity"' in html
    assert "Hot lửa (không phải like khoảnh khắc)" in html
    assert "Hot like khoảnh khắc" in html
    assert "Đặt hàng tạm thời chưa mở" in html
    assert "provider_service_id" not in html
    assert "autonhanh.com" not in html.lower()


def test_admin_page_exposes_hotlike_settings():
    response = admin_client().get("/admin")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'id="panel-hotlike"' in html
    assert 'id="hotLikeFirePriceTiers"' in html
    assert 'id="hotLikeMomentPriceTiers"' in html
    assert 'id="hotLikeBalanceThreshold"' in html
