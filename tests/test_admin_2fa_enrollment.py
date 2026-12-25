"""Synthetic, isolated Admin OTP enrollment and change lifecycle. Never sends real Telegram messages."""
import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app as app_mod
import models
from models_growth_security import AdminTwoFactor, AdminTwoFactorChange, ensure_growth_security_tables, reset_growth_security_tables_cache
from services import security_auth, telegram_bot

PASSWORD = "qa-2fa-owner-password"
CHAT_A = "700000001"
CHAT_B = "700000002"


@pytest.fixture
def isolated_2fa(monkeypatch, tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'admin2fa.db'}", connect_args={"check_same_thread": False})
    sessions = sessionmaker(bind=eng, autoflush=False)
    monkeypatch.setattr(models, "engine", eng)
    monkeypatch.setattr(models, "SessionLocal", sessions)
    models.Base.metadata.create_all(bind=eng)
    reset_growth_security_tables_cache()
    ensure_growth_security_tables(bind_engine=eng, force=True)
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", CHAT_A + "," + CHAT_B)
    monkeypatch.setenv("DTH_TELEGRAM_ENV_ONLY", "1")
    monkeypatch.setenv("HMAC_SECRET_KEY", "qa-only-2fa-hmac-key")
    monkeypatch.setenv("ADMIN_RECOVERY_SECRET", "qa-only-emergency-recovery")
    monkeypatch.delenv("DATA_ENC_KEY", raising=False)
    monkeypatch.delenv("DATA_ENC_KEY_OLD", raising=False)
    sent = []
    fail = set()
    def fake_sender(text, *, chat_id=None, sensitive=False, **kw):
        assert sensitive is True
        code = re.search(r"(?<![0-9])[0-9]{6}(?![0-9])", text)
        assert code and chat_id in (CHAT_A, CHAT_B)
        sent.append((chat_id, code.group()))
        return chat_id not in fail, "synthetic provider response"
    monkeypatch.setattr(telegram_bot, "send_telegram_message", fake_sender)
    yield sessions, sent, fail
    reset_growth_security_tables_cache()
    eng.dispose()


def login():
    client = app_mod.app.test_client()
    response = client.post("/api/admin/login", json={"password": PASSWORD})
    assert response.status_code == 200
    return client, response.get_json()["admin_token"]


def csrf(client):
    response = client.get("/api/admin/check-auth")
    assert response.status_code == 200
    return {"X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": response.get_json()["csrf_token"]}


def start(client, action="setup", chat=CHAT_A, password=PASSWORD):
    return client.post("/api/admin/2fa/setup/start", headers=csrf(client),
                       json={"action": action, "chat_id": chat, "password": password})


def confirm(client, challenge, current="", target=""):
    return client.post("/api/admin/2fa/setup/confirm", headers=csrf(client),
                       json={"challenge_id": challenge, "current_code": current, "target_code": target})


def snapshot(sessions):
    with sessions() as db:
        cfg = db.get(AdminTwoFactor, "admin")
        return None if cfg is None else (cfg.enabled, cfg.chat_id, cfg.backup_codes_hash)


def release_cooldown(sessions):
    with sessions() as db:
        pending = db.get(AdminTwoFactorChange, "admin")
        if pending:
            pending.created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=31)
            db.commit()


def enable(client, sent):
    response = start(client)
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["delivered"] and payload["requires_target"] and not payload["requires_current"]
    assert "no-store" in response.headers["Cache-Control"]
    otp = sent[-1][1]
    assert otp not in response.get_data(as_text=True)
    result = confirm(client, payload["challenge_id"], target=otp)
    assert result.status_code == 200 and result.get_json()["enabled"] is True
    return result.get_json()


def test_setup_requires_fresh_password_allowlisted_private_recipient_and_delivered_otp(isolated_2fa):
    sessions, sent, _ = isolated_2fa
    client, old_token = login()
    other, other_token = login()
    assert start(client, password="bad").status_code == 403
    assert start(client, chat="-100700000001").status_code == 400
    assert start(client, chat="700000099").status_code == 400
    assert not sent and snapshot(sessions) is None
    assert client.post("/api/admin/2fa/setup/start", json={"password": PASSWORD, "chat_id": CHAT_A}).status_code == 403
    response = start(client)
    assert response.status_code == 200
    challenge = response.get_json()["challenge_id"]
    assert snapshot(sessions) is None
    otp = sent[-1][1]
    assert confirm(other, challenge, target=otp).status_code == 400
    wrong = "000000" if otp != "000000" else "111111"
    assert confirm(client, challenge, target=wrong).status_code == 400
    assert snapshot(sessions) is None
    result = confirm(client, challenge, target=otp)
    assert result.status_code == 200 and "no-store" in result.headers["Cache-Control"]
    data = result.get_json()
    assert data["enabled"] and len(data["backup_codes"]) == 8
    assert snapshot(sessions)[0] is True
    assert client.get("/api/admin/check-auth").status_code == 200
    for token in (old_token, other_token):
        assert app_mod.app.test_client().get("/api/admin/check-auth", headers={"X-Admin-Token": token}).status_code == 401
    assert other.get("/api/admin/check-auth").status_code == 401
    assert app_mod.app.test_client().get("/api/admin/check-auth", headers={"X-Admin-Token": data["admin_token"]}).status_code == 200
    assert confirm(client, challenge, target=otp).status_code == 400


def test_failed_delivery_and_reconfiguration_do_not_touch_existing_factor(isolated_2fa):
    sessions, sent, fail = isolated_2fa
    client, _ = login()
    fail.add(CHAT_A)
    failed = start(client)
    assert failed.status_code == 503 and snapshot(sessions) is None
    fail.clear()
    release_cooldown(sessions)
    result = enable(client, sent)
    previous = snapshot(sessions)
    release_cooldown(sessions)
    fail.add(CHAT_B)
    fail_response = start(client, action="reconfigure", chat=CHAT_B)
    assert fail_response.status_code == 503
    assert sent[-2][0] == CHAT_A and sent[-1][0] == CHAT_B
    assert snapshot(sessions) == previous
    fail.clear()
    release_cooldown(sessions)
    response = start(client, action="reconfigure", chat=CHAT_B)
    assert response.status_code == 200
    challenge = response.get_json()
    assert challenge["requires_current"] and challenge["requires_target"]
    current, new = sent[-2][1], sent[-1][1]
    assert snapshot(sessions) == previous
    assert confirm(client, challenge["challenge_id"], current=current, target="").status_code == 400
    assert snapshot(sessions) == previous
    outcome = confirm(client, challenge["challenge_id"], current=current, target=new)
    assert outcome.status_code == 200 and outcome.get_json()["enabled"]
    assert len(outcome.get_json()["backup_codes"]) == 8
    assert snapshot(sessions)[1] == CHAT_B and snapshot(sessions)[2] != previous[2]
    assert security_auth.verify_admin_otp_or_backup(code=result["backup_codes"][0])[1] == 401


def test_disable_requires_password_and_current_otp_then_keeps_prior_hashes(isolated_2fa):
    sessions, sent, _ = isolated_2fa
    client, _ = login()
    enable(client, sent)
    old = snapshot(sessions)
    release_cooldown(sessions)
    assert client.post("/api/admin/2fa/disable", headers=csrf(client), json={}).status_code == 400
    response = client.post("/api/admin/2fa/disable", headers=csrf(client), json={"password": PASSWORD})
    assert response.status_code == 200
    challenge = response.get_json()
    assert challenge["requires_current"] and not challenge["requires_target"]
    assert snapshot(sessions) == old
    result = confirm(client, challenge["challenge_id"], current=sent[-1][1])
    assert result.status_code == 200 and result.get_json()["enabled"] is False
    assert "backup_codes" not in result.get_json()
    assert snapshot(sessions) == (False, old[1], old[2])
    assert client.get("/api/admin/check-auth").status_code == 200


def test_cancel_expired_and_lockout_leave_configuration_unchanged(isolated_2fa):
    sessions, sent, _ = isolated_2fa
    client, _ = login()
    response = start(client)
    challenge = response.get_json()["challenge_id"]
    assert client.post("/api/admin/2fa/setup/cancel", headers=csrf(client), json={"challenge_id": challenge}).status_code == 200
    assert confirm(client, challenge, target=sent[-1][1]).status_code == 400
    release_cooldown(sessions)
    response = start(client)
    challenge = response.get_json()["challenge_id"]
    with sessions() as db:
        row = db.get(AdminTwoFactorChange, "admin")
        row.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        db.commit()
    assert confirm(client, challenge, target=sent[-1][1]).status_code == 400
    release_cooldown(sessions)
    response = start(client)
    challenge = response.get_json()["challenge_id"]
    wrong = "000000" if sent[-1][1] != "000000" else "111111"
    for _ in range(4):
        assert confirm(client, challenge, target=wrong).status_code == 400
    assert confirm(client, challenge, target=wrong).status_code == 429
    assert snapshot(sessions) is None
    assert client.get("/api/admin/check-auth").status_code == 200


def test_login_without_telegram_delivery_allows_backup_and_emergency_recovery(isolated_2fa):
    _, sent, fail = isolated_2fa
    client, _ = login()
    data = enable(client, sent)
    backup = data["backup_codes"][0]
    fail.add(CHAT_A)
    other = app_mod.app.test_client()
    pending = other.post("/api/admin/login", json={"password": PASSWORD})
    assert pending.status_code == 202 and pending.get_json()["requires_2fa"]
    assert "Không gửi được OTP" in pending.get_json()["msg"]
    assert other.get("/api/admin/check-auth").status_code == 401
    verified = other.post("/api/admin/2fa/verify", json={"code": backup})
    assert verified.status_code == 200 and verified.get_json()["method"] == "backup_code"
    third = app_mod.app.test_client()
    assert third.post("/api/admin/login", json={"password": PASSWORD}).status_code == 202
    assert third.post("/api/admin/2fa/verify", json={"code": backup}).status_code == 401
    result = third.post("/api/admin/2fa/verify", json={"recovery_secret": "qa-only-emergency-recovery"})
    assert result.status_code == 200 and result.get_json()["method"] == "recovery_secret"
