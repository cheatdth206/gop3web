"""Shared Admin login helpers for the test-suite.

Production requires every state-changing ``/api/admin/*`` request made with a
cookie session to carry a per-session ``X-Admin-CSRF`` token, and requires that
session to have an ``admin_sid``. These helpers follow the real browser
contract (log in -> read the token from ``/api/admin/check-auth`` -> attach it)
instead of relaxing the guard. Explicit per-request headers always win, so a
test can still send a wrong Origin or an empty token on purpose.
"""
import secrets
import time

ADMIN_ORIGIN = "http://localhost"


def arm_admin_csrf(client):
    """Attach the CSRF contract of an already authenticated client to all its requests."""
    res = client.get("/api/admin/check-auth", headers={"X-Requested-With": "XMLHttpRequest"})
    assert res.status_code == 200, res.get_data(as_text=True)
    token = res.get_json().get("csrf_token")
    assert token, "check-auth must return csrf_token for a cookie session"
    client.environ_base.update({
        "HTTP_X_ADMIN_CSRF": token,
        "HTTP_X_REQUESTED_WITH": "XMLHttpRequest",
        "HTTP_ORIGIN": ADMIN_ORIGIN,
    })
    return client


def seed_admin_session(client, ttl=3600, **extra):
    """Create a modern (sid-bound) signed Admin session, then arm CSRF."""
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_logged_in"] = True
        sess["admin_expires_at"] = time.time() + ttl
        sess["admin_sid"] = secrets.token_hex(16)
        sess.update(extra)
    return arm_admin_csrf(client)


def login_admin(client, password):
    """Password login through the real endpoint, then arm CSRF."""
    res = client.post(
        "/api/admin/login",
        json={"password": password},
        headers={"X-Requested-With": "XMLHttpRequest", "Origin": ADMIN_ORIGIN},
    )
    assert res.status_code == 200, res.get_data(as_text=True)
    return arm_admin_csrf(client)


def order_owner_headers(order_id):
    """Ownership proof a customer browser sends for its own order (never the bare code)."""
    import models

    db = models.SessionLocal()
    try:
        return {"X-Order-Token": db.get(models.Order, order_id).token}
    finally:
        db.close()
