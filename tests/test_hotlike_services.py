import time
from telegram_helpers import next_update_id
from admin_helpers import order_owner_headers, seed_admin_session
from copy import deepcopy
from urllib.parse import parse_qs, urlparse

import app as app_module
from app import app


def admin_client():
    client = app.test_client()
    seed_admin_session(client)
    return client


def hotlike_payload():
    return {
        "services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "mother_price_per_thousand": 1000,
                "markup_percent": 200,
                "provider_service_id": "fire-id"
            },
            "moment": {
                "enabled": False,
                "min_quantity": 5000,
                "mother_price_per_thousand": 800,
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


def test_hotlike_batch_uses_live_contract_and_surfaces_shop_mode_error(monkeypatch):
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

    posted = []
    monkeypatch.setattr(partners, "_autonanh_headers", lambda cfg: ({"x-api-token": "test"}, "api_token", None))
    monkeypatch.setattr(partners.requests, "post", lambda url, **kwargs: posted.append(kwargs) or ErrorResponse())
    monkeypatch.setattr(partners.models, "SessionLocal", EmptySession)
    monkeypatch.setattr(partners, "send_telegram_msg", lambda message: None)

    order = {
        "order_id": "HLTEST1234",
        "uid": "4300808049198193",
        "quantity": 2000
    }
    ok, result = partners.autonhanh_submit_hotlike_order(order, {})

    assert ok is False
    assert "INVALID_SHOP_MODE" in result
    assert "Verify the shop/API credentials" in result
    assert posted[0]["json"] == {
        "serviceCode": "FOLLOWHOT",
        "quantity": 2000,
        "shopManaged": True,
        "targetUid": "4300808049198193"
    }
    retry_ok, _ = partners.autonhanh_submit_hotlike_order(order, {})
    assert retry_ok is False
    assert posted[0]["headers"]["Idempotency-Key"]
    assert posted[1]["headers"]["Idempotency-Key"] == posted[0]["headers"]["Idempotency-Key"]


def test_hotlike_batch_supports_configured_service_code_and_target_alias(monkeypatch):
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
    monkeypatch.setattr(partners.requests, "post", lambda url, **kwargs: posted.update(kwargs) or ErrorResponse())
    monkeypatch.setattr(partners.models, "SessionLocal", EmptySession)
    monkeypatch.setattr(partners, "send_telegram_msg", lambda message: None)

    partners.autonhanh_submit_hotlike_order({
        "order_id": "HLTEST5678",
        "target": "target-uid",
        "pack_count": "1000"
    }, {"fire_service_code": "CUSTOM_FOLLOWHOT"})

    assert posted["json"] == {
        "serviceCode": "CUSTOM_FOLLOWHOT",
        "quantity": 1000,
        "shopManaged": True,
        "targetUid": "target-uid"
    }


def test_autonanh_service_status_uses_cache_and_detects_package_maintenance(monkeypatch):
    import services.partners as partners

    class ServiceResponse:
        status_code = 200

        def __init__(self, payload):
            self.payload = payload

        def json(self):
            return self.payload

    responses = [
        ServiceResponse({
            "services": [{
                "code": "FOLLOWHOT",
                "isActive": True,
                "packages": [{"code": "MOMENT", "isActive": False}]
            }]
        }),
        ServiceResponse({
            "services": [{"code": "FOLLOWHOT", "isActive": True}]
        })
    ]
    requests_made = []
    partners._autonanh_service_status_cache.clear()
    monkeypatch.setattr(partners.config_manager, "load_config", lambda: {"autonhanh": {}})
    monkeypatch.setattr(
        partners,
        "_autonanh_headers",
        lambda cfg, force_login=False: ({"Authorization": "Bearer test"}, "bearer", None)
    )
    monkeypatch.setattr(
        partners.requests,
        "get",
        lambda url, **kwargs: requests_made.append((url, kwargs)) or responses.pop(0)
    )

    cached_status = partners.get_autonanh_service_status()
    assert cached_status["is_maintenance"] is True
    assert "MOMENT" in cached_status["reason"]
    assert partners.get_autonanh_service_status()["is_maintenance"] is True
    refreshed_status = partners.get_autonanh_service_status(force_refresh=True)

    assert refreshed_status["is_maintenance"] is False
    assert len(requests_made) == 2
    assert requests_made[0][0] == "https://autonhanh.com/api/services"
    partners._autonanh_service_status_cache.clear()


def test_hotlike_submitter_marks_inactive_service_as_maintenance(monkeypatch):
    import services.partners as partners

    class ErrorResponse:
        status_code = 400
        text = '{"error":"SERVICE_INACTIVE","message":"Service is inactive"}'
        headers = {}

        def json(self):
            return {"error": "SERVICE_INACTIVE", "message": "Service is inactive"}

    class EmptySession:
        def query(self, model):
            return self

        def filter_by(self, **kwargs):
            return self

        def first(self):
            return None

        def close(self):
            pass

    partners._autonanh_service_status_cache.clear()
    monkeypatch.setattr(partners, "_autonanh_headers", lambda cfg: ({"x-api-token": "test"}, "api_token", None))
    monkeypatch.setattr(partners.requests, "post", lambda url, **kwargs: ErrorResponse())
    monkeypatch.setattr(partners.models, "SessionLocal", EmptySession)
    monkeypatch.setattr(partners, "send_telegram_msg", lambda message: None)

    ok, _ = partners.autonhanh_submit_hotlike_order({
        "order_id": "HLMAINT123",
        "uid": "4300808049198193",
        "quantity": 2000
    }, {})

    assert ok is False
    assert partners.get_autonanh_service_status()["is_maintenance"] is True
    partners._autonanh_service_status_cache.clear()


def test_hotlike_batch_accepts_201_created_response(monkeypatch):
    import services.partners as partners

    class CreatedResponse:
        status_code = 201

        def json(self):
            return {"id": 9858, "serviceCode": "FOLLOWHOT", "status": "QUEUED"}

    class PersistedOrder:
        partner_order_id = None

        def set_extra(self, key, value):
            setattr(self, key, value)

    persisted_order = PersistedOrder()

    class FakeSession:
        def query(self, model):
            return self

        def filter_by(self, **kwargs):
            return self

        def first(self):
            return persisted_order

        def commit(self):
            pass

        def close(self):
            pass

    posted = {}
    monkeypatch.setattr(partners, "_autonanh_headers", lambda cfg: ({"x-api-token": "test"}, "api_token", None))
    monkeypatch.setattr(partners.requests, "post", lambda url, **kwargs: posted.update(kwargs) or CreatedResponse())
    monkeypatch.setattr(partners.models, "SessionLocal", FakeSession)

    order = {
        "order_id": "HLTEST9012",
        "uid": "4300808049198193",
        "quantity": 1000
    }
    ok, result = partners.autonhanh_submit_hotlike_order(order, {})

    assert ok is True
    assert result["id"] == 9858
    assert order["partner_order_id"] == "9858"
    assert persisted_order.partner_order_id == "9858"
    assert posted["json"] == {
        "serviceCode": "FOLLOWHOT",
        "quantity": 1000,
        "shopManaged": True,
        "targetUid": "4300808049198193"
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

    # Legacy price_tiers fall back to the smallest tier as the mother price per 1.000 like.
    assert default_service["id"] == "fire"
    assert services[0]["mother_price_per_thousand"] == 1000
    assert services[0]["sale_price_per_thousand"] == 2000
    assert services[0]["sale_tiers"] == [{"quantity": 2000, "sale_total_price": 4000, "sale_price_per_thousand": 2000}]
    assert services[1]["available"] is True
    assert services[1]["mother_price_per_thousand"] == 800
    assert services[1]["sale_tiers"][-1]["sale_total_price"] == 3200
    assert all("provider_service_id" not in service for service in services)
    assert all("price_tiers" not in service for service in services)


def test_upstream_maintenance_disables_locally_enabled_hotlike_services():
    services, default_service = app_module.build_hotlike_public_services(
        {
            "hotlike_services": {
                "fire": {
                    "enabled": True,
                    "min_quantity": 2000,
                    "mother_price_per_thousand": 1000,
                    "markup_percent": 200
                },
                "moment": {
                    "enabled": True,
                    "min_quantity": 2000,
                    "mother_price_per_thousand": 1000,
                    "markup_percent": 200
                }
            }
        },
        {
            "service_code": "FOLLOWHOT",
            "is_maintenance": True,
            "reason": "Bảo trì theo lịch."
        }
    )

    assert default_service is None
    assert all(service["is_maintenance"] for service in services)
    assert all(service["available"] is False for service in services)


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
    monkeypatch.setattr(
        app_module,
        "get_autonanh_service_status",
        lambda service_code, force_refresh=False: {
            "service_code": service_code,
            "is_maintenance": False,
            "reason": ""
        }
    )

    response = app.test_client().post(
        "/api/hotlike/create-order",
        json={"privacy_consent": True, "uid": "4300808049198193", "service_key": "fire", "quantity": 2000, "zalo": "0901234567"}
    )

    assert response.status_code == 200
    data = response.get_json()
    order = data["order"]
    assert data["success"] is True
    assert all(data[key] for key in ("order_code", "amount", "qr_url", "bank_name", "account_no", "account_name"))
    assert data["order_code"] == order["order_id"]
    assert data["amount"] == order["amount"]
    assert order["qr_url"].startswith("https://img.vietqr.io/image/970454-QA000000000001-compact2.png?")
    assert parse_qs(urlparse(order["qr_url"]).query) == {
        "amount": [str(order["amount"])],
        "addInfo": [order["order_id"]],
        "accountName": ["QA TEST RECIPIENT"]
    }
    assert order["bank_name"] == "Ngân Hàng Bản Việt (BVBank - ZaloPay)"
    assert order["account_no"] == "QA000000000001"
    assert order["account_name"] == "QA TEST RECIPIENT"


def test_hotlike_order_rejects_maintenance_before_creating_payment(monkeypatch):
    qr_calls = []
    save_calls = []
    monkeypatch.setattr(app_module, "load_config", lambda: {})
    monkeypatch.setattr(
        app_module,
        "get_autonanh_service_status",
        lambda service_code, force_refresh=False: {
            "service_code": service_code,
            "is_maintenance": True,
            "reason": "Gói đang bảo trì."
        }
    )
    monkeypatch.setattr(
        app_module,
        "_generate_payment_qr_url",
        lambda *args: qr_calls.append(args) or "qr"
    )
    monkeypatch.setattr(app_module, "save_orders", lambda orders: save_calls.append(orders))

    response = app.test_client().post(
        "/api/hotlike/create-order",
        json={"privacy_consent": True, "uid": "4300808049198193", "service_key": "fire", "quantity": 2000, "zalo": "0901234567"}
    )

    assert response.status_code == 400
    assert response.get_json()["is_maintenance"] is True
    assert "đang bảo trì" in response.get_json()["msg"].lower()
    assert qr_calls == []
    assert save_calls == []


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
    assert saved_config["hotlike_services"]["fire"]["mother_price_per_thousand"] == 1000
    assert "price_tiers" not in saved_config["hotlike_services"]["fire"]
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


def test_hotlike_customer_page_shows_both_modes_but_keeps_checkout_disabled(monkeypatch):
    monkeypatch.setattr(
        app_module,
        "_get_public_hotlike_service_status",
        lambda force_refresh=False: {
            "service_code": "FOLLOWHOT",
            "is_maintenance": False,
            "reason": ""
        }
    )
    response = app.test_client().get("/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'name="hotLikeService"' in html
    assert 'id="hotLikeQuantity"' in html
    assert "Hot lửa (không phải like khoảnh khắc)" in html
    assert "Hot like khoảnh khắc" in html
    assert 'id="btnBuyHotlike"' in html
    assert 'data-maintenance="true"' not in html
    assert "provider_service_id" not in html
    assert "autonhanh.com" not in html.lower()


def test_hotlike_maintenance_is_rendered_in_selector(monkeypatch):
    monkeypatch.setattr(
        app_module,
        "_get_public_hotlike_service_status",
        lambda force_refresh=False: {
            "service_code": "FOLLOWHOT",
            "is_maintenance": True,
            "reason": "Dịch vụ Tăng Hot đang bảo trì."
        }
    )

    response = app.test_client().get("/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'id="hotLikeMaintenanceNotice"' in html
    assert 'class="badge-maintenance hotlike-maintenance-badge">Bảo trì</span>' in html
    assert 'data-maintenance="true"' in html
    assert 'onclick="createHotlikeOrder()" disabled' in html
    assert "Dịch vụ Tăng Hot đang bảo trì." in html


def test_hotlike_package_api_exposes_upstream_maintenance(monkeypatch):
    monkeypatch.setattr(
        app_module,
        "_get_public_hotlike_service_status",
        lambda force_refresh=False: {
            "service_code": "FOLLOWHOT",
            "is_maintenance": True,
            "reason": "Dịch vụ Tăng Hot đang bảo trì."
        }
    )

    response = app.test_client().get("/api/chungsuc/packages")

    assert response.status_code == 200
    data = response.get_json()
    assert data["hotlike_service_status"]["is_maintenance"] is True
    assert all(service["is_maintenance"] for service in data["hotlike_services"])
    assert all(not service["available"] for service in data["hotlike_services"])


def test_admin_page_exposes_hotlike_settings():
    response = admin_client().get("/admin/hotlike")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'id="hotlikeConfigForm"' in html
    assert 'id="hotLikeFireMotherPrice"' in html
    assert 'id="hotLikeMomentMotherPrice"' in html
    assert 'id="hotLikeBalanceThreshold"' in html


def test_parse_hotlike_packages_html_states():
    import services.partners as partners

    html_select_disabled = """
    <select id="hot-packages" data-service-packages='[]' disabled>
      <option value="100">100 hot(like) = (80 Xu)</option>
    </select>
    """
    res_disabled = partners.parse_hotlike_packages_html(html_select_disabled)
    assert res_disabled["status"] == "maintenance"
    assert res_disabled["is_maintenance"] is True
    assert "80 Xu" not in res_disabled["reason"]

    html_all_opts_maint = """
    <select id="hot-packages" data-service-packages='[]'>
      <option value="100" disabled>100 hot(like) = (80 Xu) · Bảo trì</option>
      <option value="200">200 hot(like) = (160 Xu) · Bảo trì</option>
    </select>
    """
    res_opts_maint = partners.parse_hotlike_packages_html(html_all_opts_maint)
    assert res_opts_maint["status"] == "maintenance"
    assert res_opts_maint["is_maintenance"] is True
    assert "80 Xu" not in res_opts_maint["reason"]

    html_active = """
    <select id="hot-packages" data-service-packages='[]'>
      <option value="100" disabled>100 hot(like) = (80 Xu) · Bảo trì</option>
      <option value="1000">1000 hot(like) = (800 Xu)</option>
    </select>
    """
    res_active = partners.parse_hotlike_packages_html(html_active)
    assert res_active["status"] == "active"
    assert res_active["is_maintenance"] is False

    assert partners.parse_hotlike_packages_html("<html><body>Login required</body></html>")["status"] == "unknown"
    assert partners.parse_hotlike_packages_html('<select id="hot-packages" data-service-packages></select>')["status"] == "unknown"


def test_hotlike_html_status_cache_unknown_preserves_state_and_no_leak(monkeypatch):
    import services.partners as partners

    class HtmlResp:
        def __init__(self, status_code, text):
            self.status_code = status_code
            self.text = text

    mother_url = "https://mother-secret.invalid/hot-service"
    pages = [
        HtmlResp(
            200,
            '<select id="hot-packages" data-service-packages><option value="100" disabled>100 hot(like) = (80 Xu) · Bảo trì</option></select>'
        ),
        HtmlResp(302, ""),
        HtmlResp(
            200,
            '<select id="hot-packages" data-service-packages><option value="1000">1000 hot(like) = (800 Xu)</option></select>'
        ),
    ]
    calls = []
    partners._autonanh_service_status_cache.clear()
    assert partners.AUTONANH_SERVICE_STATUS_TTL == 180
    monkeypatch.setenv("MOTHER_SITE_COOKIE", "sid=mother_env_cookie")
    monkeypatch.setenv("MOTHER_SITE_UA", "DTH-Test-UA/1.0")
    monkeypatch.setattr(
        partners.config_manager,
        "load_config",
        lambda: {"autonhanh": {"hotlike_page_url": mother_url}}
    )
    monkeypatch.setattr(
        partners.requests,
        "get",
        lambda url, **kwargs: calls.append((url, kwargs)) or pages.pop(0)
    )

    first = partners.get_autonhanh_service_status("FOLLOWHOT")
    assert first["status"] == "maintenance"
    assert first["status_label"] == "Bảo trì"
    assert first["is_maintenance"] is True
    assert mother_url not in first["reason"]
    assert "80 Xu" not in first["reason"]
    assert calls[0][1]["timeout"] == (2.5, 4.0)
    assert calls[0][1]["allow_redirects"] is False
    assert calls[0][1]["headers"]["Cookie"] == "sid=mother_env_cookie"
    assert calls[0][1]["headers"]["User-Agent"] == "DTH-Test-UA/1.0"

    # Cached within 60s TTL (no extra HTTP call)
    cached = partners.get_autonhanh_service_status("FOLLOWHOT")
    assert cached["is_maintenance"] is True
    assert len(calls) == 1

    # force_refresh hits unknown HTML -> keeps cached is_maintenance=True
    unknown_res = partners.get_autonhanh_service_status("FOLLOWHOT", force_refresh=True)
    assert unknown_res["status"] == "unknown"
    assert unknown_res["is_maintenance"] is True
    assert len(calls) == 2

    # Public API does not leak mother URL or Xu price
    pub_resp = app.test_client().get("/api/chungsuc/packages")
    assert pub_resp.status_code == 200
    pub_text = pub_resp.get_data(as_text=True)
    assert mother_url not in pub_text
    assert "80 Xu" not in pub_text

    # Admin force-refresh transitions to active once mother HTML recovers
    admin_resp = admin_client().post("/api/admin/hotlike/refresh-status")
    assert admin_resp.status_code == 200
    assert admin_resp.get_json()["hotlike_service_status"]["is_maintenance"] is False
    assert len(calls) == 3
    partners._autonanh_service_status_cache.clear()


def test_mother_order_progress_sync_paused_and_no_financial_leak(monkeypatch):
    import models
    import services.partners as partners

    sample_mother_order = {
        "id": "batch-paused-999",
        "orderId": "MOTHER-SECRET-ORDER-999",
        "groupOrderIds": ["GRP-1", "GRP-2"],
        "status": "PROCESSING",
        "paymentStatus": "PAID",
        "unitPrice": 80,
        "amount": 1600,
        "reservedAmount": 1600,
        "chargedAmount": 1600,
        "refundedAmount": 0,
        "pricingRole": "RESELLER_VIP",
        "paymentMethod": "WALLET_XU",
        "shopManaged": True,
        "followHotPlayerName": "DTH_ProPlayer",
        "followHotStartHot": 12000,
        "followHotCurrentHot": 13250,
        "followHotTargetHot": 14000,
        "followHotDeliveredPoints": 1250,
        "followHotLastMinuteLikes": 45,
        "hotTargetIsOnline": True,
        "hotTargetPaused": True,
        "hotTargetPauseReason": "UID đang online, vui lòng thoát game để hệ thống chạy tiếp.",
        "postLikeAwaitingPosts": True,
        "postLikeCapacityWaiting": True,
        "postLikeCapacityMessage": "Đang chờ bài viết mới để thả tim.",
        "processingLog": [
            {"code": "STARTED", "message": "Bắt đầu chạy", "unitPrice": 80},
            {"code": "HOT_TARGET_RESUMED", "message": "Tiếp tục chạy"},
            {"code": "HOT_TARGET_PAUSED", "message": "Tạm dừng do UID online", "orderId": "SECRET-LOG-ID"},
        ],
    }

    class FakeResp:
        status_code = 200

        def json(self):
            return {"orders": [sample_mother_order]}

    partners._autonanh_order_progress_cache.clear()
    fetch_calls = []
    monkeypatch.setenv("AUTONHANH_WEB_COOKIE", "sid=super_secret_cookie")
    monkeypatch.setenv("AUTONHANH_ORDER_HISTORY_URL", "https://mother.invalid/api/orders/history")
    monkeypatch.setattr(partners.config_manager, "load_config", lambda: {"autonhanh": {}})
    monkeypatch.setattr(
        partners,
        "_autonanh_headers",
        lambda cfg, force_login=False: ({"Accept": "application/json"}, "api_token", None),
    )
    monkeypatch.setattr(
        partners.requests,
        "get",
        lambda url, **kwargs: fetch_calls.append((url, kwargs)) or FakeResp(),
    )

    oid = "HLTESTSYNC01"
    db = models.SessionLocal()
    try:
        existing = db.get(models.Order, oid)
        if existing:
            db.delete(existing)
            db.commit()
        o = models.Order(
            order_id=oid,
            service_type="hotlike",
            package_id="fire",
            package_name="Hot lửa",
            amount=50000,
            amount_formatted="50,000đ",
            status="PROCESSING",
            partner_status="PROCESSING",
            partner_order_id="batch-paused-999",
            quantity=2000,
            uid="4300808049198193",
            token="tok-sync-01",
        )
        db.add(o)
        db.commit()
    finally:
        db.close()

    try:
        # 1. API sync-progress (force=True)
        resp = app.test_client().post(f"/api/order/sync-progress/{oid}", json={"token": "tok-sync-01"})
        assert resp.status_code == 200
        body_text = resp.get_data(as_text=True)
        data = resp.get_json()["order"]
        hp = data["hotlike_progress"]
        assert hp["player_name"] == "DTH_ProPlayer"
        assert hp["start_hot"] == 12000
        assert hp["current_hot"] == 13250
        assert hp["target_hot"] == 14000
        assert hp["delivered_points"] == 1250
        assert hp["speed_per_min"] == 45
        assert hp["is_online"] is True
        assert hp["is_paused"] is True
        assert hp["post_like_waiting"] is True
        assert len(hp["recent_logs"]) == 3

        # Ensure zero leak of mother-site financial/ID fields
        for forbidden in (
            "unitPrice", "reservedAmount", "chargedAmount", "refundedAmount", "pricingRole",
            "paymentMethod", "orderId", "groupOrderIds", "shopManaged",
            "MOTHER-SECRET-ORDER-999", "RESELLER_VIP", "WALLET_XU",
            "SECRET-LOG-ID", "super_secret_cookie",
        ):
            assert forbidden not in body_text

        # 2. Public track page uses 20s cache (still 1 HTTP call) and shows warnings/stats
        track_resp = app.test_client().get(f"/track/{oid}", headers=order_owner_headers(oid))
        assert track_resp.status_code == 200
        track_html = track_resp.get_data(as_text=True)
        assert "DTH_ProPlayer" in track_html
        assert "13.250" in track_html
        assert "45 like/phút" in track_html
        assert "UID đang online, vui lòng thoát game để hệ thống chạy tiếp" in track_html
        assert "Đang chờ bài viết mới để thả tim" in track_html
        assert "MOTHER-SECRET-ORDER-999" not in track_html
        assert "unitPrice" not in track_html
        assert len(fetch_calls) == 1
        assert fetch_calls[0][1]["headers"]["Cookie"] == "sid=super_secret_cookie"
    finally:
        db = models.SessionLocal()
        try:
            existing = db.get(models.Order, oid)
            if existing:
                db.delete(existing)
                db.commit()
        finally:
            db.close()
        partners._autonanh_order_progress_cache.clear()


def test_mother_order_progress_sync_failed_refunded_and_done(monkeypatch):
    import models
    import services.partners as partners

    class FakeResp:
        def __init__(self, payload):
            self.status_code = 200
            self._payload = payload

        def json(self):
            return self._payload

    partners._autonanh_order_progress_cache.clear()
    monkeypatch.setattr(partners.config_manager, "load_config", lambda: {"autonhanh": {}})
    monkeypatch.setattr(
        partners,
        "_autonanh_headers",
        lambda cfg, force_login=False: ({"Accept": "application/json"}, "api_token", None),
    )

    oid_fail = "HLTESTFAIL02"
    oid_done = "HLTESTDONE03"
    db = models.SessionLocal()
    try:
        for oid in (oid_fail, oid_done):
            ex = db.get(models.Order, oid)
            if ex:
                db.delete(ex)
        db.commit()
        db.add(models.Order(
            order_id=oid_fail,
            service_type="hotlike",
            package_id="fire",
            package_name="Hot lửa",
            amount=50000,
            amount_formatted="50,000đ",
            status="PROCESSING",
            partner_status="PROCESSING",
            partner_order_id="batch-fail-2",
            quantity=2000,
            token="tok-fail-02",
        ))
        db.add(models.Order(
            order_id=oid_done,
            service_type="chungsuc",
            package_id="cs1",
            package_name="Chung sức",
            amount=30000,
            amount_formatted="30,000đ",
            status="PROCESSING",
            partner_status="PROCESSING",
            partner_order_id="batch-done-3",
            quantity=2000,
            token="tok-done-03",
        ))
        db.commit()
    finally:
        db.close()

    try:
        # Case A: FAILED + REFUNDED
        monkeypatch.setattr(
            partners.requests,
            "get",
            lambda url, **kwargs: FakeResp({
                "id": "batch-fail-2",
                "orderId": "MOTHER-FAIL-2",
                "status": "FAILED",
                "paymentStatus": "REFUNDED",
                "refundedAmount": 77777,
                "chargedAmount": 77777,
                "unitPrice": 80,
                "followHotPlayerName": "FailPlayer",
            }),
        )
        r_fail = app.test_client().post(f"/api/order/sync-progress/{oid_fail}", json={"token": "tok-fail-02"})
        assert r_fail.status_code == 200
        assert r_fail.get_json()["order"]["status"] == "FAILED"
        assert r_fail.get_json()["order"]["partner_status"] == "FAILED"
        assert "77777" not in r_fail.get_data(as_text=True)
        assert "REFUNDED" not in r_fail.get_data(as_text=True)

        track_fail = app.test_client().get(f"/track/{oid_fail}", headers=order_owner_headers(oid_fail))
        assert track_fail.status_code == 200
        track_fail_html = track_fail.get_data(as_text=True)
        assert "THẤT BẠI" in track_fail_html
        assert "width: 0%;" in track_fail_html
        assert "77777" not in track_fail_html

        # Case B: DONE
        monkeypatch.setattr(
            partners.requests,
            "get",
            lambda url, **kwargs: FakeResp({
                "id": "batch-done-3",
                "status": "DONE",
                "startHot": 1000,
                "currentHot": 3000,
                "targetHot": 3000,
                "deliveredPoints": 2000,
            }),
        )
        r_done = app.test_client().post(f"/api/order/sync-progress/{oid_done}", json={"token": "tok-done-03"})
        assert r_done.status_code == 200
        done_order = r_done.get_json()["order"]
        assert done_order["status"] == "COMPLETED"
        assert done_order["partner_status"] == "SUCCESS"
        assert done_order["remains"] == 0
    finally:
        db = models.SessionLocal()
        try:
            for oid in (oid_fail, oid_done):
                ex = db.get(models.Order, oid)
                if ex:
                    db.delete(ex)
            db.commit()
        finally:
            db.close()
        partners._autonanh_order_progress_cache.clear()


def test_profit_summary_and_mother_balance_alert_cooldown(monkeypatch):
    import models
    import services.partners as partners

    oid = "DTHPROFIT01"
    db = models.SessionLocal()
    try:
        # The database is shared with other tests, which may leave paid orders without a recorded cost.
        # Those are deliberately left out of the profit, so measure what this order adds.
        before = models.get_profit_summary(db)
        db.add(
            models.Order(
                order_id=oid,
                service_type="hotlike",
                package_name="Hot lửa",
                uid="9988776655",
                zalo="0988776655",
                token="tok_profit_01",
                quantity=1000,
                amount=50000,
                cost_amount=32000,
                status="COMPLETED",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        summary = models.get_profit_summary(db)
        for period in ("today", "month"):
            added = {name: summary[period][name] - before[period][name] for name in ("revenue", "cost", "profit")}
            assert added == {"revenue": 50000, "cost": 32000, "profit": 18000}, period

        sent_alerts = []
        mem_cfg = {
            "min_mother_balance": 100000,
            "autonhanh": {},
            "hotlike_services": {"balance_alert_threshold": 100000},
        }
        partners._last_mother_balance_alert_ts = 0.0
        monkeypatch.setattr(partners.config_manager, "load_config", lambda: mem_cfg)
        monkeypatch.setattr(partners.config_manager, "save_config", lambda c: mem_cfg.update(c) or True)
        monkeypatch.setattr(partners, "autonhanh_fetch_balance", lambda: (45000, None))
        monkeypatch.setattr(
            partners,
            "send_telegram_msg",
            lambda msg, chat_id=None: sent_alerts.append(msg) or (True, None),
        )

        r1 = partners.fetch_mother_balance_and_alert(force=False)
        assert r1["ok"] is True
        assert r1["low_balance"] is True
        assert r1["alert_sent"] is True
        assert len(sent_alerts) == 1

        # Second call inside 30-minute cooldown must NOT spam Telegram
        r2 = partners.fetch_mother_balance_and_alert(force=False)
        assert r2["low_balance"] is True
        assert r2["alert_sent"] is False
        assert len(sent_alerts) == 1

        # Admin stats and manual refresh expose profit_summary and mother_balance
        client = admin_client()
        st = client.get("/api/admin/stats")
        assert st.status_code == 200
        st_json = st.get_json()
        assert "profit_summary" in st_json
        assert st_json["mother_balance"]["balance"] == 45000

        rf = client.post("/api/admin/mother-balance/refresh", json={})
        assert rf.status_code == 200
        assert rf.get_json()["balance"] == 45000
        assert rf.get_json()["low_balance"] is True
    finally:
        partners._last_mother_balance_alert_ts = 0.0
        ex = db.get(models.Order, oid)
        if ex:
            db.delete(ex)
            db.commit()
        db.close()


def test_telegram_customer_deeplink_and_progress_notifications(monkeypatch):
    import secrets
    import models
    import services.partners as partners
    import services.telegram_bot as tg_bot

    oid = "DTHTGNOTIFY01"
    db = models.SessionLocal()
    try:
        # A message is sent once per order and event; a receipt left by an earlier run would swallow it.
        db.query(models.TelegramOrderNotification).filter(models.TelegramOrderNotification.order_code == oid).delete()
        db.add(
            models.Order(
                order_id=oid,
                service_type="hotlike",
                package_name="Hot lửa",
                uid="7766554433",
                zalo="0912345678",
                token="tok_tg_01",
                quantity=1000,
                amount=20000,
                status="PROCESSING",
                partner_order_id="AN-TG-01",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        sent_msgs = []
        monkeypatch.setattr(
            tg_bot,
            "send_telegram_msg",
            lambda text, chat_id=None: sent_msgs.append((str(chat_id), text)) or (True, "ok"),
        )
        monkeypatch.setattr(
            app_module,
            "send_telegram_msg",
            lambda text, chat_id=None: sent_msgs.append((str(chat_id), text)) or (True, "ok"),
        )
        import services.telegram_admin_bot as tg_admin
        bot_token = secrets.token_urlsafe(24)
        monkeypatch.setattr(
            app_module,
            "load_config",
            lambda: {"telegram": {"bot_token": bot_token, "chat_id": "999999"}},
        )
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
        monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
        wh_secret = tg_admin.compute_telegram_webhook_secret(bot_token)

        # Critical #5 & #7: Missing webhook secret OR unsigned /start order_<OID> must NOT bind chat_id
        wh_no_sec = app.test_client().post(
            "/api/telegram/webhook",
            json={"update_id": next_update_id(), "message": {"chat": {"id": 55443322}, "text": f"/start order_{oid}"}},
        )
        assert wh_no_sec.status_code == 200
        assert wh_no_sec.get_json().get("ignored") is True
        db.expire_all()
        assert db.get(models.Order, oid).telegram_chat_id is None

        wh_unsigned = app.test_client().post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={"update_id": next_update_id(), "message": {"chat": {"id": 55443322}, "text": f"/start order_{oid}"}},
        )
        assert wh_unsigned.status_code == 200
        db.expire_all()
        assert db.get(models.Order, oid).telegram_chat_id is None
        sent_msgs.clear()

        # Telegram P0: even a signed start link must not bind an order through the Admin webhook.
        start_param = tg_bot.build_telegram_start_param(oid)
        wh = app.test_client().post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={
                "update_id": next_update_id(),
                "message": {
                    "from": {"id": 55443322},
                    "chat": {"id": 55443322, "type": "private"},
                    "text": f"/start {start_param}",
                }
            },
        )
        assert wh.get_json() == {"ok": True, "ignored": True}
        db.expire_all()
        assert db.get(models.Order, oid).telegram_chat_id is None
        assert sent_msgs == []

        # The order's authoritative chat (set at checkout / account link) receives progress events.
        db.get(models.Order, oid).telegram_chat_id = "55443322"
        db.commit()

        # Order events leave through the customer bot, never through the Admin bot.
        customer_out = []
        monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", "424242:QA_CUSTOMER_BOT")
        monkeypatch.setattr(
            "services.telegram_customer_service.send_customer_message",
            lambda chat_id, text, **kw: customer_out.append((str(chat_id), text)) or (True, "ok"),
        )

        # Trigger HOT_TARGET_PAUSED, FAILED, DONE (deduped per event)
        assert tg_bot.notify_customer_order_event(db, oid, "HOT_TARGET_PAUSED") is True
        assert tg_bot.notify_customer_order_event(db, oid, "HOT_TARGET_PAUSED") is False
        assert tg_bot.notify_customer_order_event(db, oid, "FAILED") is True
        assert tg_bot.notify_customer_order_event(db, oid, "DONE") is True

        assert not any(cid == "55443322" for cid, _ in sent_msgs)
        customer_msgs = [body for cid, body in customer_out if cid == "55443322"]
        assert "tạm dừng" in customer_msgs[0]
        assert "sự cố" in customer_msgs[1]
        assert "hoàn tất" in customer_msgs[2]
        assert len(customer_msgs) == 3
    finally:
        partners._autonanh_order_progress_cache.clear()
        ex = db.get(models.Order, oid)
        if ex:
            db.delete(ex)
            db.commit()
        db.close()


def test_hotlike_check_uid_returns_warnings_caches_and_hides_mother_url(monkeypatch):
    import routes.orders as orders_routes
    import services.partners as partners

    orders_routes._UID_CHECK_CACHE.clear()
    orders_routes._UID_CHECK_RATE.clear()
    calls = []

    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "data": {
                    "player_name": "KrixiPro",
                    "current_hot": 12500,
                    "is_online": True,
                    "post_count": 0,
                    "internal_mother_url": "https://secret-mother.example.com/api",
                }
            }

    monkeypatch.setattr(
        partners.config_manager,
        "load_config",
        lambda: {"autonhanh": {"check_uid_url": "https://secret-mother.example.com/check"}},
    )
    monkeypatch.setattr(partners, "_autonanh_headers", lambda cfg: ({"x-api-token": "t"}, "api_token", None))
    monkeypatch.setattr(partners.requests, "get", lambda *a, **kw: calls.append(a[0]) or FakeResp())

    client = app.test_client()
    bad = client.get("/api/hotlike/check-uid?uid=abc")
    assert bad.status_code == 400

    r1 = client.get("/api/hotlike/check-uid?uid=1234567890&mode=moment")
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["ok"] is True
    assert d1["player_name"] == "KrixiPro"
    assert d1["current_hot"] == 12500
    assert d1["is_online"] is True
    assert d1["post_count"] == 0
    assert len(d1["warnings"]) >= 2
    assert "secret-mother.example.com" not in r1.get_data(as_text=True)

    # Cached for 30s -> second call does not hit upstream again
    r2 = client.get("/api/hotlike/check-uid?uid=1234567890&mode=moment")
    assert r2.status_code == 200
    assert r2.get_json()["player_name"] == "KrixiPro"
    assert len(calls) == 1
    orders_routes._UID_CHECK_CACHE.clear()


def test_hotlike_dual_maintenance_detects_option_text_and_preserves_db_on_cookie_expiry(monkeypatch):
    import models
    import services.partners as partners

    partners._autonanh_service_status_cache.clear()

    html_fire_active = """
    <div class="sidebar"><span>Tăng Hot</span></div>
    <select id="hot-packages">
      <option value="">-- Chọn gói --</option>
      <option value="2000">2000 hot(like) = (1600 Xu)</option>
    </select>
    <button type="submit">Mua ngay</button>
    """
    html_moment_maint = """
    <div class="sidebar"><span>Tăng Hot Khoảnh Khắc</span></div>
    <select id="hot-packages">
      <option value="">-- Chọn gói --</option>
      <option value="100">100 hot(like) = (80 Xu) · Bảo trì</option>
    </select>
    <button type="submit">Mua ngay</button>
    """
    html_login_expired = """
    <html><body><form action="/login"><input type="password" name="password"></form></body></html>
    """

    class FakeResp:
        def __init__(self, status_code, text):
            self.status_code = status_code
            self.text = text

    monkeypatch.setattr(
        partners.config_manager,
        "load_config",
        lambda: {
            "autonhanh": {
                "hotlike_fire_page_url": "https://autonhanh.com/tang-hot-like",
                "hotlike_moment_page_url": "https://autonhanh.com/tang-hot-like-khoanh-khac",
            }
        },
    )

    try:
        # 1. Fire active, Moment has "100 hot(like) = (80 Xu) · Bảo trì" inside option -> moment_maintenance = True
        def fake_get_maint(url, **kw):
            if "khoanh-khac" in url:
                return FakeResp(200, html_moment_maint)
            return FakeResp(200, html_fire_active)

        monkeypatch.setattr(partners.requests, "get", fake_get_maint)
        res1 = partners.sync_hotlike_dual_maintenance(force_refresh=True)
        assert res1["fire_maintenance"] is False
        assert res1["moment_maintenance"] is True
        assert res1["moment_status"] == "MAINTENANCE"

        db_state = models.get_hotlike_maintenance_state()
        assert db_state["fire_maintenance"] is False
        assert db_state["moment_maintenance"] is True

        # 2. Cookie expired / redirect to login -> status UNKNOWN, MUST preserve moment_maintenance = True (not fake active)
        monkeypatch.setattr(
            partners.requests,
            "get",
            lambda url, **kw: FakeResp(302, html_login_expired),
        )
        res2 = partners.sync_hotlike_dual_maintenance(force_refresh=True)
        assert res2["moment_status"] == "UNKNOWN"
        assert res2["moment_maintenance"] is True
        assert models.get_hotlike_maintenance_state()["moment_maintenance"] is True
    finally:
        models.save_hotlike_maintenance_state(
            fire_maintenance=False,
            moment_maintenance=False,
            fire_status="ACTIVE",
            moment_status="ACTIVE",
            raw_reason="",
        )
        partners._autonanh_service_status_cache.clear()


def test_autonhanh_live_api_services_contract_detects_postlike_shop_managed_maintenance(monkeypatch):
    import models
    import services.partners as partners

    partners._autonanh_service_status_cache.clear()

    # Exact sanitized structure observed from live GET https://autonhanh.com/api/services
    live_services_payload = [
        {
            "code": "CHUNGSUC",
            "name": "chung sức",
            "isActive": False,
            "shopManaged": {"enabled": True, "available": False},
        },
        {
            "code": "FOLLOWHOT",
            "name": "Tăng hot (like lửa) không tụt",
            "isActive": True,
            "shopManaged": {"enabled": True, "serviceCode": "FOLLOWHOT", "available": True},
        },
        {
            "code": "POSTLIKE",
            "name": "Tăng Hot(like khoảnh khắc)",
            "isActive": True,
            "shopManaged": {"enabled": True, "serviceCode": "POSTLIKE", "available": False},
        },
    ]

    class FakeResp:
        status_code = 200

        def json(self):
            return live_services_payload

    monkeypatch.setattr(partners.config_manager, "load_config", lambda: {"autonhanh": {}})
    monkeypatch.setattr(partners, "_autonanh_headers", lambda cfg, force_login=False: ({"Authorization": "Bearer red"}, "bearer", None))
    monkeypatch.setattr(partners.requests, "get", lambda *a, **kw: FakeResp())

    try:
        st = partners.get_autonanh_service_status("FOLLOWHOT", force_refresh=True)
        assert st["fire_maintenance"] is False
        assert st["fire_status"] == "ACTIVE"
        assert st["moment_maintenance"] is True
        assert st["moment_status"] == "MAINTENANCE"
        assert st["chung_suc_maintenance"] is True
        assert st["chung_suc_status"] == "MAINTENANCE"

        db_state = models.get_hotlike_maintenance_state()
        assert db_state["fire_maintenance"] is False
        assert db_state["moment_maintenance"] is True
        assert db_state["chung_suc_maintenance"] is True

        # Public hotlike services: fire remains available, moment is locked as maintenance
        cfg_sample = {
            "hotlike_services": {
                "fire": {"enabled": True, "min_quantity": 2000, "mother_price_per_thousand": 1000, "markup_percent": 200},
                "moment": {"enabled": True, "min_quantity": 2000, "mother_price_per_thousand": 800, "markup_percent": 200},
            }
        }
        pub_services, _ = app_module.build_hotlike_public_services(cfg_sample, st)
        by_id = {s["id"]: s for s in pub_services}
        assert by_id["fire"]["is_maintenance"] is False
        assert by_id["fire"]["available"] is True
        assert by_id["moment"]["is_maintenance"] is True
        assert by_id["moment"]["available"] is False
    finally:
        models.save_hotlike_maintenance_state(
            chung_suc_maintenance=False,
            fire_maintenance=False,
            moment_maintenance=False,
            chung_suc_status="ACTIVE",
            fire_status="ACTIVE",
            moment_status="ACTIVE",
            raw_reason="",
        )
        partners._autonanh_service_status_cache.clear()
