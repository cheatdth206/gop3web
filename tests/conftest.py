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
    yield
    _clear()
