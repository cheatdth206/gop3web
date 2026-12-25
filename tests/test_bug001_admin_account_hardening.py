"""BUG-001: weak admin password warning, ADMIN_REQUIRE_2FA gate, revoke-all sessions."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

import app as app_mod
import routes.admin as admin_routes
from services.admin_password_policy import admin_password_problems, is_admin_2fa_required
from test_admin_2fa_enrollment import CHAT_A, PASSWORD, confirm, csrf, isolated_2fa, start  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
STRONG = "vK7#qTz9!mRw2$XpLd84"


def _login(client, password=PASSWORD):
    return client.post("/api/admin/login", json={"password": password})


@pytest.mark.parametrize("weak", ["dth12345", "Dthub2026", "admin", "Hoanganh1999", "admin-dth206-2026!!", "aaaaaaaaaaaaaaaaaaaa"])
def test_weak_admin_passwords_are_reported(weak):
    assert admin_password_problems(weak)


def test_strong_unset_or_hashed_passwords_are_not_reported():
    assert admin_password_problems(STRONG) == []
    assert admin_password_problems("") == []
    assert admin_password_problems("scrypt:32768:8:1$salt$hash") == []


def test_weak_env_password_warns_at_startup_without_crashing_or_leaking(tmp_path):
    env = {**os.environ, "ADMIN_PASSWORD": "Weakpw2026", "SECRET_KEY": "x" * 40, "PYTHONWARNINGS": "ignore"}
    run = subprocess.run(
        [sys.executable, "-c", "import app; print('BOOTED', app.app.test_client().get('/admin/login').status_code)"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=120,
    )
    assert "BOOTED 200" in run.stdout, run.stderr[-800:]
    assert "ADMIN_PASSWORD is weak" in run.stderr
    assert "Weakpw2026" not in run.stdout + run.stderr


def test_dashboard_shows_red_banner_only_while_the_account_is_weak(isolated_2fa, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "Weakpw2026")
    client = app_mod.app.test_client()
    assert _login(client, "Weakpw2026").status_code == 200
    page = client.get("/admin").get_data(as_text=True)
    assert 'id="dashAdminSecurityBanner"' in page and "Mật khẩu admin yếu" in page
    assert "Weakpw2026" not in page
    monkeypatch.setenv("ADMIN_PASSWORD", STRONG)
    page = client.get("/admin").get_data(as_text=True)
    assert "Mật khẩu admin yếu" not in page and "Chưa bật xác thực 2 bước" in page


def test_require_2fa_flag_parsing(monkeypatch):
    for raw, expected in (("true", True), ("1", True), ("false", False), ("0", False)):
        monkeypatch.setenv("ADMIN_REQUIRE_2FA", raw)
        assert is_admin_2fa_required() is expected


def _admin_get_rules():
    return sorted(r.rule for r in app_mod.app.url_map.iter_rules()
                  if r.rule.startswith("/api/admin/") and "GET" in r.methods and "<" not in r.rule)


def test_required_2fa_blocks_every_admin_api_until_enrolled(isolated_2fa, monkeypatch):
    _, sent, _ = isolated_2fa
    before = app_mod.app.test_client()
    old_token = _login(before).get_json()["admin_token"]
    monkeypatch.setenv("ADMIN_REQUIRE_2FA", "true")

    # Sessions and tokens issued without a second factor stop working immediately.
    assert before.get("/api/admin/stats").status_code == 401
    assert app_mod.app.test_client().get("/api/admin/stats", headers={"X-Admin-Token": old_token}).status_code == 401

    client = app_mod.app.test_client()
    body = _login(client).get_json()
    assert body["requires_2fa_enrollment"] is True and "admin_token" not in body
    # Feature-flagged routes check their own auth; switch them on so a 404 cannot hide a gap.
    monkeypatch.setenv("FEATURE_AI_ADMIN_DAILY_DIGEST", "true")
    monkeypatch.setenv("FEATURE_AI_CONTENT_MODERATION", "true")
    monkeypatch.setenv("CRON_SECRET", "qa-cron-secret")
    allowed = admin_routes._ADMIN_2FA_ENROLL_PATHS
    open_routes = [r for r in _admin_get_rules() if r not in allowed and client.get(r).status_code not in (401, 403)]
    assert open_routes == []
    assert client.get("/admin").status_code == 302
    assert client.get("/admin/settings").status_code == 302
    page = client.get("/admin/2fa-setup")
    assert page.status_code == 200 and 'id="admin2faStartForm"' in page.get_data(as_text=True)
    assert client.get("/api/admin/check-auth").get_json()["requires_2fa_enrollment"] is True

    # Enrolling through the existing allowlisted Telegram OTP flow unlocks the admin area.
    challenge = start(client).get_json()["challenge_id"]
    done = confirm(client, challenge, target=sent[-1][1])
    assert done.status_code == 200 and len(done.get_json()["backup_codes"]) == 8
    assert client.get("/api/admin/stats").status_code == 200
    assert client.get("/admin/2fa-setup").status_code == 302
    # The required factor cannot be turned off again from inside the session.
    assert start(client, action="disable").status_code == 409

    # The next login needs the one-time code.
    again = app_mod.app.test_client()
    assert _login(again).status_code == 202
    assert again.get("/api/admin/stats").status_code == 401
    assert again.post("/api/admin/2fa/verify", json={"code": sent[-1][1]}).status_code == 200
    assert again.get("/api/admin/stats").status_code == 200


def test_enrollment_session_cannot_enroll_an_unlisted_chat(isolated_2fa, monkeypatch):
    monkeypatch.setenv("ADMIN_REQUIRE_2FA", "true")
    client = app_mod.app.test_client()
    _login(client)
    assert start(client, chat="700000099").status_code == 400


def test_logout_all_revokes_every_cookie_and_token(isolated_2fa):
    first, second = app_mod.app.test_client(), app_mod.app.test_client()
    _login(first)
    token = _login(second).get_json()["admin_token"]
    assert first.post("/api/admin/logout-all").status_code == 403  # CSRF still enforced
    assert app_mod.app.test_client().post("/api/admin/logout-all").status_code == 401
    assert first.post("/api/admin/logout-all", headers=csrf(first)).status_code == 200
    assert first.get("/api/admin/stats").status_code == 401
    assert second.get("/api/admin/stats").status_code == 401
    assert app_mod.app.test_client().get("/api/admin/stats", headers={"X-Admin-Token": token}).status_code == 401
    fresh = app_mod.app.test_client()
    assert _login(fresh).status_code == 200
    assert fresh.get("/api/admin/stats").status_code == 200


def test_logout_all_reports_failure_when_revocation_is_not_stored(isolated_2fa, monkeypatch):
    client = app_mod.app.test_client()
    _login(client)
    headers = csrf(client)
    real = admin_routes._run_app_config_tx
    monkeypatch.setattr(admin_routes, "_run_app_config_tx", lambda op, default: default if default is None and op.__qualname__.startswith("admin_logout_all") else real(op, default))
    assert client.post("/api/admin/logout-all", headers=headers).status_code == 503


@pytest.mark.parametrize("rotate", ["SESSION_SECRET", "SECRET_KEY"])
def test_rotating_a_session_secret_invalidates_cookies_and_tokens(isolated_2fa, monkeypatch, rotate):
    client = app_mod.app.test_client()
    token = _login(client).get_json()["admin_token"]
    assert client.get("/api/admin/stats").status_code == 200
    if rotate == "SESSION_SECRET":
        monkeypatch.setenv("SESSION_SECRET", "rotated-" + "r" * 40)
    else:
        monkeypatch.setattr(app_mod.app, "secret_key", "rotated-" + "k" * 40)
    assert client.get("/api/admin/stats").status_code == 401
    assert app_mod.app.test_client().get("/api/admin/stats", headers={"X-Admin-Token": token}).status_code == 401


def test_settings_page_offers_logout_everywhere(isolated_2fa):
    client = app_mod.app.test_client()
    _login(client)
    page = client.get("/admin/settings").get_data(as_text=True)
    assert 'id="btnAdminLogoutAll"' in page and page.count('id="admin2faStartForm"') == 1
    assert "/api/admin/logout-all" in (ROOT / "static/js/admin_core.js").read_text(encoding="utf-8")
