import json
import os
# Test-only synthetic destination: never make actual payments in tests.
os.environ.setdefault("DTH_PAYMENT_DEFAULTS_JSON", json.dumps({
    "bank_id": "970454", "bank_name": "Ngân Hàng Bản Việt (BVBank - ZaloPay)",
    "account_number": "QA000000000001", "account_name": "QA TEST RECIPIENT",
    "display_name": "QA TEST", "phone": "0900000000"
}))
# Synthetic key: wallet binding and Telegram workflow encryption fail closed without one.
os.environ.setdefault("SESSION_SECRET", "qa-not-production-session-secret-" + "x" * 32)

import pytest


@pytest.fixture(autouse=True)
def _reset_rate_limit_trackers():
    """Ensure in-memory rate-limit trackers never leak state across sequential pytest cases."""
    def _clear():
        try:
            import routes.orders as orders_mod
            if hasattr(orders_mod, "_order_ip_tracker"):
                orders_mod._order_ip_tracker.clear()
            if hasattr(orders_mod, "_locket_verify_fail_tracker"):
                orders_mod._locket_verify_fail_tracker.clear()
            if hasattr(orders_mod, "_GIFTCODE_FAIL_BUCKETS"):
                orders_mod._GIFTCODE_FAIL_BUCKETS.clear()
            if hasattr(orders_mod, "reset_privacy_request_rate_limit"):
                orders_mod.reset_privacy_request_rate_limit()
            if hasattr(orders_mod, "reset_payment_polling_rate_limit"):
                orders_mod.reset_payment_polling_rate_limit()
            if hasattr(orders_mod, "reset_lookup_rate_limit"):
                orders_mod.reset_lookup_rate_limit()
        except Exception:
            pass
        try:
            import routes.payments as payments_mod
            if hasattr(payments_mod, "reset_confirm_paid_rate_limit"):
                payments_mod.reset_confirm_paid_rate_limit()
        except Exception:
            pass
        try:
            import app as app_mod
            if hasattr(app_mod, "_LOCKET_ORACLE_BUCKETS"):
                app_mod._LOCKET_ORACLE_BUCKETS.clear()
            if hasattr(app_mod, "reset_public_review_rate_limit"):
                app_mod.reset_public_review_rate_limit()
        except Exception:
            pass
        try:
            import routes.admin as admin_mod
            if hasattr(admin_mod, "_ADMIN_LOGIN_FAIL_TRACKER"):
                admin_mod._ADMIN_LOGIN_FAIL_TRACKER.clear()
        except Exception:
            pass

    _clear()
    try:
        import config_manager as _cm_mod
        _cm_inst = getattr(_cm_mod, "config_manager", None)
        if _cm_inst is not None:
            _cm_inst._data = None
            _cm_inst._last_load_time = 0
            _cm_inst._last_disk_mtime = 0
            _cm_inst._last_github_pull_time = 0
    except Exception:
        pass
    yield
    _clear()
    try:
        import config_manager as _cm_mod
        _cm_inst = getattr(_cm_mod, "config_manager", None)
        if _cm_inst is not None:
            _cm_inst._data = None
            _cm_inst._last_load_time = 0
            _cm_inst._last_disk_mtime = 0
            _cm_inst._last_github_pull_time = 0
    except Exception:
        pass


@pytest.fixture(autouse=True, scope="session")
def _isolate_config_manager(tmp_path_factory):
    """Keep the config_manager singleton away from the repo-root config.json.

    `ConfigManager` freezes its `config_path` at import time, so tests that patch
    `app.CONFIG_FILE` still persisted into the checkout, poisoning later tests
    (e.g. Hotlike pricing) with whatever config.json happened to be on disk.
    """
    import config_manager as cm_mod

    inst = getattr(cm_mod, "config_manager", None)
    if inst is not None:
        inst.config_path = str(tmp_path_factory.mktemp("cm_config") / "config.json")
        inst._data = None
    yield


@pytest.fixture
def mock_verified_locket_profiles(monkeypatch):
    """Deterministic provider response for tests unrelated to Locket verification."""
    import hashlib
    from locket_api import LocketAPI

    def get_full_profile(self, username, *args, **kwargs):
        name = str(username).strip().lower()
        return {"username": name, "uid": "QA_" + hashlib.sha256(name.encode()).hexdigest()[:24]}

    monkeypatch.setattr(LocketAPI, "get_full_profile", get_full_profile)


@pytest.fixture
def admin_client(monkeypatch):
    """Flask test client logged in with a test password and a valid X-Admin-CSRF token."""
    import app as app_mod
    from admin_helpers import login_admin

    password = "Test-Only-Admin-Pass-2026"
    monkeypatch.setenv("ADMIN_PASSWORD", password)
    return login_admin(app_mod.app.test_client(), password)
