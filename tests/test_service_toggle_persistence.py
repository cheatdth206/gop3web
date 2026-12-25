import time
from admin_helpers import seed_admin_session
from datetime import datetime, timedelta
from types import SimpleNamespace

import app as app_module
import routes.admin as admin_module
from app import app


class FakeServiceDatabase:
    def __init__(self):
        self.services = {
            "chungsuc": SimpleNamespace(
                service_key="chungsuc",
                is_active=True,
                status_state="OPERATIONAL",
                maintenance_msg="",
                reopen_at=datetime.now() - timedelta(minutes=1),
                updated_at=None,
                to_dict=lambda: {
                    "service_key": "chungsuc",
                    "is_active": self.services["chungsuc"].is_active,
                    "status_state": self.services["chungsuc"].status_state,
                    "maintenance_msg": self.services["chungsuc"].maintenance_msg,
                    "reopen_at": self.services["chungsuc"].reopen_at.isoformat()
                    if self.services["chungsuc"].reopen_at
                    else None,
                    "reopen_at_ts": None,
                    "updated_at": None,
                },
            )
        }

    def query(self, _model):
        return FakeServiceQuery(self)

    def add(self, service):
        self.services[service.service_key] = service

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


class FakeServiceQuery:
    def __init__(self, database):
        self.database = database
        self.service_key = None

    def filter_by(self, service_key=None, **kwargs):
        self.service_key = service_key
        return self

    def first(self):
        if self.service_key is None:
            return None
        return self.database.services.get(self.service_key)

    def all(self):
        return list(self.database.services.values())


def test_manually_disabling_service_clears_reopen_schedule_and_hides_it(monkeypatch):
    database = FakeServiceDatabase()
    # Fixture database models only service rows; explicitly mock 2FA configuration and
    # the revocation store (production fails closed when that store cannot be read).
    monkeypatch.setattr(admin_module, "_admin_session_revoked", lambda *_: False)
    monkeypatch.setattr("services.security_auth.is_admin_2fa_enabled", lambda *_: False)
    monkeypatch.setattr(admin_module.models, "SessionLocal", lambda: database)
    monkeypatch.setattr(admin_module.config_manager, "get_data", lambda: {"services_enabled": {}})
    monkeypatch.setattr(
        app_module,
        "_get_public_hotlike_service_status",
        lambda force_refresh=False: {
            "service_code": "FOLLOWHOT",
            "is_maintenance": False,
            "reason": ""
        }
    )
    client = app.test_client()
    seed_admin_session(client)

    response = client.post("/api/admin/services-toggle", json={"chungsuc": False})

    assert response.status_code == 200
    assert response.get_json()["services_enabled"]["chungsuc"] is False
    service = database.services["chungsuc"]
    assert service.is_active is False
    assert service.reopen_at is None

    flags = client.get("/api/public/feature-flags").get_json()["flags"]["chungsuc"]
    assert flags["is_active"] is False
    assert flags["reopen_at"] is None

    homepage = client.get("/").get_data(as_text=True)
    assert 'id="tab-chungsuc"' not in homepage
    assert 'id="mobile-tab-chungsuc"' not in homepage


def test_service_visibility_reads_persisted_status_not_stale_config(monkeypatch):
    database = FakeServiceDatabase()
    database.services["chungsuc"].is_active = False
    monkeypatch.setattr(admin_module.models, "SessionLocal", lambda: database)
    monkeypatch.setattr(
        app_module,
        "_get_public_hotlike_service_status",
        lambda force_refresh=False: {
            "service_code": "FOLLOWHOT",
            "is_maintenance": False,
            "reason": ""
        }
    )
    original_load_config = app_module.load_config
    monkeypatch.setattr(
        app_module,
        "load_config",
        lambda: {
            **original_load_config(),
            "services_enabled": {"chungsuc": True, "locket": True, "mxh": True, "premium": True},
        },
    )
    monkeypatch.setattr(app_module, "is_sale_active", lambda: (False, 0))

    response = app.test_client().get("/")

    assert response.status_code == 200
    assert b'id="tab-chungsuc"' not in response.data
    assert b'id="mobile-tab-chungsuc"' not in response.data


def test_premium_visibility_and_ordering_use_persisted_status(monkeypatch):
    database = FakeServiceDatabase()
    database.services["premium"] = SimpleNamespace(service_key="premium", is_active=False)
    monkeypatch.setattr(admin_module.models, "SessionLocal", lambda: database)
    monkeypatch.setattr(
        app_module,
        "load_config",
        lambda: {
            **app_module.config_manager.get_data(),
            "services_enabled": {"chungsuc": True, "locket": True, "mxh": True, "premium": True},
        },
    )

    client = app.test_client()
    services = client.get("/api/premium/services").get_json()
    order = client.post("/api/premium/order", json={"privacy_consent": True, "platform": "chatgpt"}).get_json()

    assert services["market_enabled"] is False
    assert order["success"] is False
    assert "tạm đóng" in order["msg"]


def test_service_toggle_route_is_registered_only_once():
    matching_rules = [rule for rule in app.url_map.iter_rules() if rule.rule == "/api/admin/services-toggle"]

    assert len(matching_rules) == 1
    assert matching_rules[0].endpoint == "admin_bp.admin_services_toggle_bp"
