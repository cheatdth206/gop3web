"""Policy indicators use synthetic inputs; no environment secrets are inspected."""
from services.admin_password_policy import admin_2fa_required, admin_password_policy


def test_requirement_is_opt_in(monkeypatch):
    monkeypatch.delenv("ADMIN_REQUIRE_2FA", raising=False)
    assert not admin_2fa_required()
    for value in ("1", "TRUE", "yes", "on"):
        monkeypatch.setenv("ADMIN_REQUIRE_2FA", value)
        assert admin_2fa_required()
    for value in ("0", "false", "", "invalid"):
        monkeypatch.setenv("ADMIN_REQUIRE_2FA", value)
        assert not admin_2fa_required()


def test_status_never_returns_secret():
    assert admin_password_policy(None) == "unconfigured"
    assert admin_password_policy("short") == "weak"
    assert admin_password_policy("replace-with-strong-admin-password") == "weak"
    assert admin_password_policy("1" * 20) == "weak"
    assert admin_password_policy("pbkdf2:sha256:synthetic-hash") == "unverifiable"
    assert admin_password_policy("scrypt:synthetic-hash") == "unverifiable"
    assert admin_password_policy("Test-Only!Value-1847") == "length_ok"


def test_startup_warning_never_logs_password(monkeypatch, caplog):
    from services.admin_password_policy import warn_admin_password_on_startup
    monkeypatch.setenv("ADMIN_PASSWORD", "SyntheticShort1")
    warn_admin_password_on_startup()
    assert "ADMIN_PASSWORD is weak" in caplog.text
    assert "SyntheticShort1" not in caplog.text
    assert admin_password_policy("SyntheticLongName2026") == "weak"
