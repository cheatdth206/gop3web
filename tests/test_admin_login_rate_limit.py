"""Rate-limit for POST /api/admin/login (used by the /admin/login page).

5 failed attempts / 15 minutes / IP -> temporary lock (HTTP 429 + Retry-After).
State is persisted in AppConfig so it survives serverless cold starts (Vercel),
with an in-memory tracker as fallback.
"""
import secrets

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import scoped_session, sessionmaker

from app import app
import models
import routes.admin as admin_routes

PASSWORD = "rl-test-admin-password"


def _client_for(ip: str):
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = ip
    return client


def _post(client, password):
    return client.post(
        "/api/admin/login",
        json={"password": password},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )


@pytest.fixture
def unique_ip(tmp_path, monkeypatch):
    db_file = tmp_path / "admin_login_rl.db"
    temp_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )
    temp_session_local = scoped_session(
        sessionmaker(autocommit=False, autoflush=False, bind=temp_engine)
    )
    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session_local)
    models.Base.metadata.create_all(bind=temp_engine)

    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    ip = f"198.51.100.{secrets.randbelow(200) + 20}"
    ip_key = admin_routes._admin_login_ip_key(ip)
    admin_routes._clear_admin_login_fail_db(ip_key)
    try:
        yield ip
    finally:
        admin_routes._clear_admin_login_fail_db(ip_key)
        with admin_routes._ADMIN_LOGIN_FAIL_LOCK:
            admin_routes._ADMIN_LOGIN_FAIL_TRACKER.pop(ip, None)
        temp_session_local.remove()
        temp_engine.dispose()


def test_policy_is_five_failures_per_fifteen_minutes():
    assert admin_routes._ADMIN_LOGIN_MAX_FAILS == 5
    assert admin_routes._ADMIN_LOGIN_WINDOW_SEC == 900.0


def test_locks_after_five_failures_and_blocks_even_correct_password(unique_ip):
    client = _client_for(unique_ip)
    for i in range(5):
        r = _post(client, "wrong-password")
        assert r.status_code == 401
        body = r.get_json()
        assert body["remaining_attempts"] == 4 - i

    locked = _post(client, PASSWORD)
    assert locked.status_code == 429
    body = locked.get_json()
    assert body["locked"] is True
    assert 0 < body["retry_after"] <= 900
    assert "khoá" in body["msg"]
    assert int(locked.headers["Retry-After"]) == body["retry_after"]


def test_lock_survives_memory_wipe_cold_start(unique_ip):
    client = _client_for(unique_ip)
    for _ in range(5):
        assert _post(client, "nope").status_code == 401
    with admin_routes._ADMIN_LOGIN_FAIL_LOCK:
        admin_routes._ADMIN_LOGIN_FAIL_TRACKER.clear()
    assert _post(client, PASSWORD).status_code == 429


def test_memory_fallback_when_db_unavailable(unique_ip, monkeypatch):
    monkeypatch.setattr(admin_routes, "_get_admin_login_fails_db", lambda *_a, **_k: [])
    monkeypatch.setattr(admin_routes, "_record_admin_login_fail_db", lambda *_a, **_k: [])
    client = _client_for(unique_ip)
    for _ in range(5):
        assert _post(client, "bad").status_code == 401
    assert _post(client, PASSWORD).status_code == 429


def test_other_ip_not_affected_and_success_resets_counter(unique_ip):
    client = _client_for(unique_ip)
    for _ in range(4):
        assert _post(client, "bad").status_code == 401
    assert _post(client, PASSWORD).status_code == 200
    # Counter reset after success: 4 more failures still allowed.
    for _ in range(4):
        assert _post(client, "bad").status_code == 401
    assert _post(client, PASSWORD).status_code == 200


def test_failures_expire_after_window(unique_ip, monkeypatch):
    client = _client_for(unique_ip)
    for _ in range(5):
        assert _post(client, "bad").status_code == 401
    assert _post(client, PASSWORD).status_code == 429

    real_time = admin_routes.time.time
    real_mono = admin_routes.time.monotonic

    class _FakeTime:
        @staticmethod
        def time():
            return real_time() + 901

        @staticmethod
        def monotonic():
            return real_mono() + 901

        def __getattr__(self, name):
            return getattr(admin_routes.time.__class__, name)

    import time as _time_mod

    fake = type("T", (), {})()
    for attr in dir(_time_mod):
        if not attr.startswith("__"):
            setattr(fake, attr, getattr(_time_mod, attr))
    fake.time = _FakeTime.time
    fake.monotonic = _FakeTime.monotonic
    monkeypatch.setattr(admin_routes, "time", fake)
    assert _post(client, PASSWORD).status_code == 200


def test_empty_malformed_password_does_not_consume_attempts(unique_ip):
    c = _client_for(unique_ip)
    for body in ({}, {"password": None}, {"password": []}, {"password": 4}, {"password": "   "}, {"password": "a" * 4097}, {"password": "\ud800"}):
        assert c.post("/api/admin/login", json=body).status_code == 400
    assert c.post("/api/admin/login", data="{broken", content_type="application/json").status_code == 400
    assert admin_routes._get_admin_login_fails_db(admin_routes._admin_login_ip_key(unique_ip), __import__("time").time()) == []
    assert _post(c, "wrong").get_json()["remaining_attempts"] == 4
    assert _post(c, PASSWORD).status_code == 200
