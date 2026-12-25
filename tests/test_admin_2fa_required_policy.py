"""Regression checks for the opt-in policy; no real bot messages or data."""
from services import security_auth


def test_required_policy_is_fail_closed(monkeypatch):
    monkeypatch.setenv("ADMIN_REQUIRE_2FA", "1")
    # Policy evaluation must not assume enrollment or alter stored state.
    def no_database():
        raise AssertionError("No database access expected here")
    monkeypatch.setattr(security_auth, "ensure_growth_security_tables", no_database)
    assert security_auth.is_admin_2fa_enabled("admin") is True
    result, status = security_auth.start_admin_2fa_change(
        session_id="a" * 32, action="disable",
    )
    assert status == 403 and result["ok"] is False
    assert security_auth.disable_admin_2fa() is False


def test_required_policy_prevents_password_only_session(tmp_path, monkeypatch):
    import app as app_mod
    import models
    from routes import admin
    from sqlalchemy import create_engine
    from sqlalchemy.orm import scoped_session, sessionmaker

    engine = create_engine(f"sqlite:///{tmp_path / 'required-factor.db'}")
    factory = scoped_session(sessionmaker(bind=engine))
    monkeypatch.setattr(models, "SessionLocal", factory)
    monkeypatch.setattr(models, "engine", engine)
    models.Base.metadata.create_all(engine)
    monkeypatch.setenv("ADMIN_REQUIRE_2FA", "1")
    monkeypatch.setattr(admin, "get_admin_password", lambda: "synthetic-test-password")
    # Mock only external OTP delivery; the real flag, login and session gates run.
    monkeypatch.setattr(security_auth, "issue_admin_otp", lambda **_: (
        {"ok": True, "delivered": True}, 200,
    ))
    try:
        client = app_mod.app.test_client()
        result = client.post("/api/admin/login", json={"password": "synthetic-test-password"})
        assert result.status_code == 202
        assert result.json["requires_2fa"] is True
        assert "admin_token" not in result.json
        assert client.get("/api/admin/check-auth").status_code == 401
    finally:
        factory.remove()
        engine.dispose()
