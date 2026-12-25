"""Admin cookie CSRF: only authenticated sessions receive proof; mutations require it."""
import pytest
import app as app_mod


@pytest.fixture
def sessions(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-password")
    a, b = app_mod.app.test_client(), app_mod.app.test_client()
    ra = a.post("/api/admin/login", json={"password": "qa-password"})
    rb = b.post("/api/admin/login", json={"password": "qa-password"})
    assert ra.status_code == rb.status_code == 200
    return a, b, ra.get_json()["admin_token"], rb.get_json()["admin_token"]


def test_authenticated_csrf_bootstrap_is_private_and_bound_to_browser(sessions):
    a, b, token_a, _ = sessions
    a_resp = a.get("/api/admin/check-auth")
    b_resp = b.get("/api/admin/check-auth")
    assert a_resp.status_code == b_resp.status_code == 200
    assert "no-store" in a_resp.headers["Cache-Control"]
    assert a_resp.get_json()["csrf_token"] != b_resp.get_json()["csrf_token"]
    assert a.get("/api/admin/check-auth").get_json()["csrf_token"] == a_resp.get_json()["csrf_token"]
    anon = app_mod.app.test_client()
    denied = anon.get("/api/admin/check-auth")
    assert denied.status_code == 401 and "csrf_token" not in denied.get_json()
    bearer = anon.get("/api/admin/check-auth", headers={"X-Admin-Token": token_a})
    assert bearer.status_code == 200 and "csrf_token" not in bearer.get_json()


def test_cookie_write_needs_matching_csrf_but_bearer_still_supported(sessions):
    a, b, token_a, _ = sessions
    headers = {"X-Requested-With": "XMLHttpRequest", "Origin": "http://localhost"}
    csrf_a = a.get("/api/admin/check-auth").get_json()["csrf_token"]
    csrf_b = b.get("/api/admin/check-auth").get_json()["csrf_token"]
    assert a.post("/api/admin/logout", headers=headers).status_code == 403
    assert a.post("/api/admin/logout", headers={**headers, "X-Admin-CSRF": csrf_b}).status_code == 403
    assert a.post("/api/admin/logout", headers={**headers, "X-Admin-CSRF": csrf_a}).status_code == 200


def test_valid_explicit_bearer_can_logout_without_cookie(sessions):
    _, _, token_a, _ = sessions
    client = app_mod.app.test_client()
    assert client.post("/api/admin/logout", headers={"X-Admin-Token": token_a}).status_code == 200
