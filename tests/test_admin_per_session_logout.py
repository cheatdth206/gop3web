"""BUG-008: normal logout revokes a single durable Admin session."""
import time
import pytest
import app as app_mod
from routes import admin as auth


@pytest.fixture
def signed_in(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-password")
    a, b = app_mod.app.test_client(), app_mod.app.test_client()
    login_a = a.post("/api/admin/login", json={"password": "qa-password"})
    login_b = b.post("/api/admin/login", json={"password": "qa-password"})
    assert login_a.status_code == login_b.status_code == 200
    return a, b, login_a.get_json()["admin_token"], login_b.get_json()["admin_token"]


def check_bearer(token):
    return app_mod.app.test_client().get("/api/admin/check-auth", headers={"X-Admin-Token": token})


def test_cookie_logout_revokes_paired_bearer_but_not_other_device(signed_in):
    a, b, ta, tb = signed_in
    ca = a.get("/api/admin/check-auth").get_json()["csrf_token"]
    assert a.post("/api/admin/logout", headers={"X-Admin-CSRF": ca, "X-Requested-With": "XMLHttpRequest"}).status_code == 200
    assert a.get("/api/admin/check-auth").status_code == 401
    assert check_bearer(ta).status_code == 401
    assert b.get("/api/admin/check-auth").status_code == 200
    assert check_bearer(tb).status_code == 200


def test_bearer_logout_revokes_paired_cookie_but_not_other_device(signed_in):
    a, b, ta, tb = signed_in
    client = app_mod.app.test_client()
    assert client.post("/api/admin/logout", headers={"X-Admin-Token": ta}).status_code == 200
    assert a.get("/api/admin/check-auth").status_code == 401
    assert check_bearer(ta).status_code == 401
    assert b.get("/api/admin/check-auth").status_code == 200
    assert check_bearer(tb).status_code == 200


def test_global_revocation_still_invalidates_all_sessions(signed_in):
    a, b, ta, tb = signed_in
    auth._bump_admin_revocation_state(time.time())
    assert a.get("/api/admin/check-auth").status_code == 401
    assert b.get("/api/admin/check-auth").status_code == 401
    assert check_bearer(ta).status_code == 401
    assert check_bearer(tb).status_code == 401


def test_logout_db_failure_does_not_claim_success_or_clear_cookie(monkeypatch, signed_in):
    a, b, ta, tb = signed_in
    csrf = a.get("/api/admin/check-auth").get_json()["csrf_token"]
    monkeypatch.setattr(auth, "_record_admin_session_revocations", lambda *_: False)
    resp = a.post("/api/admin/logout", headers={"X-Admin-CSRF": csrf, "X-Requested-With": "XMLHttpRequest"})
    assert resp.status_code == 503 and resp.get_json()["success"] is False
    assert a.get("/api/admin/check-auth").status_code == 200
    assert check_bearer(ta).status_code == 200
    assert b.get("/api/admin/check-auth").status_code == 200


def test_legacy_cookie_read_only_until_login_and_ordinary_logout(monkeypatch, signed_in):
    a, b, _, tb = signed_in
    with a.session_transaction() as sess:
        sess.pop("admin_sid", None)
    check = a.get("/api/admin/check-auth")
    assert check.status_code == 200
    csrf = check.get_json()["csrf_token"]
    headers = {"X-Admin-CSRF": csrf, "X-Requested-With": "XMLHttpRequest"}
    # A harmless synthetic mutation checks the CSRF/auth policy before route logic.
    with a.session_transaction() as sess:
        legacy = dict(sess)
    from flask import session
    with app_mod.app.test_request_context("/api/admin/synthetic-write", method="POST", headers=headers):
        session.update(legacy)
        ok, msg = app_mod._check_admin_csrf()
        assert not ok and "đăng nhập lại" in msg
    assert a.post("/api/admin/logout", headers=headers).status_code == 200
    assert a.get("/api/admin/check-auth").status_code == 401
    assert b.get("/api/admin/check-auth").status_code == 200
    assert check_bearer(tb).status_code == 200


def test_revocation_marker_write_is_idempotent(monkeypatch):
    identity = "sid:" + "e" * 32
    assert auth._record_admin_session_revocations({identity})
    assert auth._record_admin_session_revocations({identity})
    assert auth._admin_session_revoked(identity)


def test_session_secret_rotation_invalidates_cookie_and_bearer(monkeypatch):
    from services import security_auth
    monkeypatch.setattr(security_auth, "is_admin_2fa_enabled", lambda *_: False)
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-password")
    monkeypatch.setenv("SESSION_SECRET", "synthetic-session-key-alpha-" + "a" * 32)
    client = app_mod.app.test_client()
    login = client.post("/api/admin/login", json={"password": "qa-password"})
    assert login.status_code == 200
    token = login.json["admin_token"]
    assert client.get("/api/admin/check-auth").status_code == 200
    monkeypatch.setenv("SESSION_SECRET", "synthetic-session-key-beta-" + "b" * 32)
    assert client.get("/api/admin/check-auth").status_code == 401
    anon = app_mod.app.test_client(use_cookies=False)
    assert anon.get("/api/admin/check-auth", headers={"X-Admin-Token": token}).status_code == 401


def test_logout_all_endpoint_revokes_two_real_test_sessions(signed_in):
    first, second, _, _ = signed_in
    csrf = first.get("/api/admin/check-auth").get_json()["csrf_token"]
    headers = {"X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": csrf}
    response = first.post("/api/admin/security/logout-all", json={"password": "qa-password"}, headers=headers)
    assert response.status_code == 200
    assert first.get("/api/admin/check-auth").status_code == 401
    assert second.get("/api/admin/check-auth").status_code == 401
