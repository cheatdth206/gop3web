from copy import deepcopy

import app as app_module
from app import app


def admin_client(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-config-owner")
    client = app.test_client()
    assert client.post("/api/admin/login", json={"password": "qa-config-owner"}).status_code == 200
    check = client.get("/api/admin/check-auth")
    assert check.status_code == 200
    return client, {"X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": check.get_json()["csrf_token"]}


def test_saving_premium_services_preserves_unsubmitted_services_and_packages(monkeypatch):
    config = {
        "premium_services": {
            "existing": {
                "name": "Old name",
                "custom_setting": "keep",
                "packages": {
                    "existing_package": {
                        "name": "Existing package",
                        "price": 1000,
                        "vendor_code": "legacy-code",
                    }
                },
            },
            "untouched": {
                "name": "Untouched service",
                "packages": {"untouched_package": {"name": "Untouched package", "price": 2000}},
            },
        }
    }
    saved_config = deepcopy(config)

    def load_test_config():
        return deepcopy(saved_config)

    def save_test_config(updated):
        saved_config.clear()
        saved_config.update(deepcopy(updated))
        return True

    monkeypatch.setattr(app_module, "load_config", load_test_config)
    monkeypatch.setattr(app_module, "save_config", save_test_config)

    client, headers = admin_client(monkeypatch)
    response = client.post(
        "/api/admin/premium/save-all",
        headers=headers,
        json={
            "services": {
                "existing": {"name": "Updated name"},
                "new": {
                    "name": "New service",
                    "packages": {
                        "new_package": {"name": "New package", "price": 3000},
                    },
                },
            }
        },
    )

    assert response.status_code == 200
    assert response.get_json()["success"] is True
    assert saved_config["premium_services"] == {
        "existing": {
            "name": "Updated name",
            "custom_setting": "keep",
            "packages": {
                "existing_package": {
                    "name": "Existing package",
                    "price": 1000,
                    "vendor_code": "legacy-code",
                }
            },
        },
        "untouched": config["premium_services"]["untouched"],
        "new": {
            "name": "New service",
            "packages": {
                "new_package": {
                    "name": "New package",
                    "price": 3000,
                    "id": "new_package",
                    "price_formatted": "3.000đ",
                }
            },
        },
    }


def test_saving_partial_package_configs_preserves_existing_entries(monkeypatch):
    config = {
        "premium_services": {
            "chatgpt": {
                "name": "ChatGPT",
                "packages": {
                    "existing": {"name": "Existing package", "price": 1000, "custom": "keep"},
                },
            }
        },
        "chungsuc_packages": {
            "existing": {"name": "Existing CS package", "price": 4000, "turns": 2},
        },
    }
    saved_config = deepcopy(config)

    def load_test_config():
        return deepcopy(saved_config)

    def save_test_config(updated):
        saved_config.clear()
        saved_config.update(deepcopy(updated))
        return True

    monkeypatch.setattr(app_module, "load_config", load_test_config)
    monkeypatch.setattr(app_module, "save_config", save_test_config)
    client, headers = admin_client(monkeypatch)

    premium_response = client.post(
        "/api/admin/premium/save-config",
        headers=headers,
        json={
            "platform": "chatgpt",
            "packages": {"added": {"name": "Added package", "price": 2000}},
        },
    )
    chung_suc_response = client.post(
        "/api/admin/chungsuc/config",
        headers=headers,
        json={"packages": {"added": {"name": "Added CS package", "price": 5000}}},
    )

    assert premium_response.status_code == 200
    assert chung_suc_response.status_code == 200
    assert saved_config["premium_services"]["chatgpt"]["packages"] == {
        "existing": config["premium_services"]["chatgpt"]["packages"]["existing"],
        "added": {"name": "Added package", "price": 2000},
    }
    assert saved_config["chungsuc_packages"] == {
        "existing": config["chungsuc_packages"]["existing"],
        "added": {"name": "Added CS package", "price": 5000},
    }


def test_saving_margin_guard_preserves_other_config_and_enforces_auth(monkeypatch):
    config = {
        "custom_field": "must-stay-intact",
        "payment": {"bank_id": "970454", "account_number": "99ZP2426"},
        "premium_services": {"chatgpt": {"name": "ChatGPT", "packages": {"p1": {"price": 1000}}}},
        "margin_guard": {"enabled": True, "min_margin_pct": 20, "action_mode": "auto_raise", "round_step": 500},
    }
    saved_config = deepcopy(config)

    def load_test_config():
        return deepcopy(saved_config)

    def save_test_config(updated):
        saved_config.clear()
        saved_config.update(deepcopy(updated))
        return True

    monkeypatch.setattr(app_module, "load_config", load_test_config)
    monkeypatch.setattr(app_module, "save_config", save_test_config)

    # Unauthenticated -> 401 JSON
    unauth = app.test_client().post("/api/admin/margin-guard", json={"min_margin_pct": 35})
    assert unauth.status_code == 401
    assert unauth.is_json

    client, headers = admin_client(monkeypatch)
    bad = client.post(
        "/api/admin/margin-guard",
        headers=headers,
        json={"enabled": True, "min_margin_pct": 999, "action_mode": "auto_raise", "round_step": 500},
    )
    assert bad.status_code == 400

    res = client.post(
        "/api/admin/margin-guard",
        headers=headers,
        json={"enabled": True, "min_margin_pct": 35, "action_mode": "auto_pause", "round_step": 1000},
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["ok"] is True
    assert body["margin_guard"] == {
        "enabled": True,
        "min_margin_pct": 35.0,
        "action_mode": "auto_pause",
        "round_step": 1000,
    }
    assert saved_config["custom_field"] == "must-stay-intact"
    assert saved_config["payment"] == config["payment"]
    assert saved_config["premium_services"] == config["premium_services"]
