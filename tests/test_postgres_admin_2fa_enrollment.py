"""Real PostgreSQL-only Admin 2FA regressions; never run on an ordinary DB."""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock, get_ident
import re

import pytest
from sqlalchemy import event, inspect, text

DB_URL = "postgresql+pg8000://qa_runner@127.0.0.1:55432/qa_dth_test?sslmode=disable"
if os.environ.get("DTH_ISOLATED_PG_QA") != "1" or os.environ.get("DATABASE_URL") != DB_URL:
    pytest.skip("Requires isolated local PostgreSQL QA database", allow_module_level=True)

import app as app_mod
import models
from models_growth_security import (
    AdminTwoFactor, AdminTwoFactorChange, AdminOtpCode, AttemptLimit,
    ensure_growth_security_tables, reset_growth_security_tables_cache,
)
from services import telegram_bot
import test_admin_2fa_enrollment as cases


@pytest.fixture
def pg2fa(monkeypatch):
    sessions = models.SessionLocal
    with sessions() as db:
        eng = db.get_bind()
        assert eng.dialect.name == "postgresql" and eng.dialect.driver == "pg8000"
        assert db.scalar(text("select current_database()")) == "qa_dth_test"
        assert db.scalar(text("select inet_server_addr()::text")) == "127.0.0.1/32"
        print("Verified disposable QA:", db.scalar(text("select version()")))
    reset_growth_security_tables_cache()
    ensure_growth_security_tables(bind_engine=eng, force=True)
    assert inspect(eng).has_table("admin_2fa_change")
    with sessions() as db:
        db.query(AdminTwoFactorChange).filter_by(admin_id="admin").delete()
        db.query(AdminOtpCode).filter_by(admin_id="admin").delete()
        db.query(AdminTwoFactor).filter_by(admin_id="admin").delete()
        db.query(AttemptLimit).filter(AttemptLimit.key.in_((
            "otp:admin", "otp-change:admin", "admin-2fa-password",
        ))).delete(synchronize_session=False)
        db.commit()
    monkeypatch.setenv("ADMIN_PASSWORD", cases.PASSWORD)
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", cases.CHAT_A + "," + cases.CHAT_B)
    monkeypatch.setenv("DTH_TELEGRAM_ENV_ONLY", "1")
    monkeypatch.setenv("HMAC_SECRET_KEY", "qa-only-2fa-hmac-key")
    monkeypatch.setenv("ADMIN_RECOVERY_SECRET", "qa-only-emergency-recovery")
    monkeypatch.delenv("DATA_ENC_KEY", raising=False)
    monkeypatch.delenv("DATA_ENC_KEY_OLD", raising=False)
    sent, fail = [], set()
    def synthetic_sender(text, *, chat_id=None, sensitive=False, **kw):
        assert sensitive is True
        assert chat_id in (cases.CHAT_A, cases.CHAT_B)
        code = re.search(r"(?<![0-9])[0-9]{6}(?![0-9])", text)
        assert code
        sent.append((chat_id, code.group()))
        return chat_id not in fail, "synthetic provider response"
    monkeypatch.setattr(telegram_bot, "send_telegram_message", synthetic_sender)
    yield sessions, sent, fail
    with sessions() as db:
        db.query(AdminTwoFactorChange).filter_by(admin_id="admin").delete()
        db.query(AdminOtpCode).filter_by(admin_id="admin").delete()
        db.query(AdminTwoFactor).filter_by(admin_id="admin").delete()
        db.query(AttemptLimit).filter(AttemptLimit.key.in_((
            "otp:admin", "otp-change:admin", "admin-2fa-password",
        ))).delete(synchronize_session=False)
        db.commit()
    sessions.remove()
    reset_growth_security_tables_cache()


def test_pg_additive_registration_recreates_only_pending_table_without_factor_change(pg2fa):
    sessions, _, _ = pg2fa
    with sessions() as db:
        eng = db.get_bind()
        # Represent an existing production-shaped schema in the disposable DB.
        db.add(AdminTwoFactor(admin_id="admin", enabled=True, chat_id=cases.CHAT_A, backup_codes_hash='["synthetic-prior-hash"]'))
        db.commit()
    before = cases.snapshot(sessions)
    # Drop only this test's empty pending table in the guarded local QA DB to
    # emulate a deployment from before the additive schema change.
    AdminTwoFactorChange.__table__.drop(bind=eng, checkfirst=True)
    assert not inspect(eng).has_table("admin_2fa_change")
    reset_growth_security_tables_cache()
    ensure_growth_security_tables(bind_engine=eng, force=True)
    ensure_growth_security_tables(bind_engine=eng)
    assert inspect(eng).has_table("admin_2fa_change")
    assert cases.snapshot(sessions) == before
    print("PASS: additive lazy table registration preserves existing factor and backup state")


def test_pg_setup_reauth_whitelist_session_binding_and_delivery(pg2fa):
    cases.test_setup_requires_fresh_password_allowlisted_private_recipient_and_delivered_otp(pg2fa)


def test_pg_failed_delivery_and_reconfiguration_preserve_factor(pg2fa):
    cases.test_failed_delivery_and_reconfiguration_do_not_touch_existing_factor(pg2fa)


def test_pg_disable_needs_fresh_password_and_current_otp(pg2fa):
    cases.test_disable_requires_password_and_current_otp_then_keeps_prior_hashes(pg2fa)


def test_pg_cancel_expiry_and_lockout_preserve_config(pg2fa):
    cases.test_cancel_expired_and_lockout_leave_configuration_unchanged(pg2fa)


def test_pg_login_backup_and_emergency_recovery_without_delivery(pg2fa):
    cases.test_login_without_telegram_delivery_allows_backup_and_emergency_recovery(pg2fa)


def run_lock_race(engine, table_fragment, one, two):
    """Synchronize two real SELECT ... FOR UPDATE requests before DB execution."""
    barrier = Barrier(2)
    lock = Lock()
    seen = set()
    def before_execute(conn, cursor, statement, parameters, context, executemany):
        stmt = statement.lower()
        if "select" not in stmt or "for update" not in stmt or table_fragment not in stmt:
            return
        tid = get_ident()
        with lock:
            first = tid not in seen
            seen.add(tid)
        if first:
            barrier.wait(timeout=8)
    event.listen(engine, "before_cursor_execute", before_execute)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.submit(one), pool.submit(two)
            outcomes = a.result(timeout=20), b.result(timeout=20)
    finally:
        event.remove(engine, "before_cursor_execute", before_execute)
    assert len(seen) == 2, "Expected genuine concurrent row-lock queries"
    return outcomes


def test_pg_same_enrollment_challenge_can_change_factor_only_once(pg2fa):
    sessions, sent, _ = pg2fa
    owner, token = cases.login()
    a = app_mod.app.test_client()
    b = app_mod.app.test_client()
    auth = {"X-Admin-Token": token}
    response = a.post("/api/admin/2fa/setup/start", headers=auth, json={
        "password": cases.PASSWORD, "chat_id": cases.CHAT_A,
    })
    assert response.status_code == 200
    challenge = response.json["challenge_id"]
    otp = sent[-1][1]
    with sessions() as db:
        eng = db.get_bind()
    def confirm(client):
        return client.post("/api/admin/2fa/setup/confirm", headers=auth, json={
            "challenge_id": challenge, "target_code": otp,
        })
    outcomes = run_lock_race(eng, "admin_2fa_change", lambda: confirm(a), lambda: confirm(b))
    statuses = [r.status_code for r in outcomes]
    assert statuses.count(200) == 1 and all(s in (200, 400, 409) for s in statuses)
    success = next(r.json for r in outcomes if r.status_code == 200)
    assert len(success["backup_codes"]) == 8
    assert all("backup_codes" not in r.json for r in outcomes if r.status_code != 200)
    assert owner.get("/api/admin/check-auth").status_code == 401
    assert app_mod.app.test_client().get("/api/admin/check-auth", headers={"X-Admin-Token": success["admin_token"]}).status_code == 200
    print("PASS: contending enrollment confirmation consumes challenge once and returns one backup set")


@pytest.mark.parametrize("use_backup", [False, True], ids=["otp", "backup"])
def test_pg_same_login_factor_cannot_be_used_by_two_pending_sessions(pg2fa, use_backup):
    sessions, sent, fail = pg2fa
    owner, _ = cases.login()
    enabled = cases.enable(owner, sent)
    if use_backup:
        fail.add(cases.CHAT_A)
    clients = [app_mod.app.test_client(), app_mod.app.test_client()]
    for client in clients:
        response = client.post("/api/admin/login", json={"password": cases.PASSWORD})
        assert response.status_code == 202 and response.json["requires_2fa"]
    code = enabled["backup_codes"][0] if use_backup else sent[-1][1]
    with sessions() as db:
        eng = db.get_bind()
    def verify(client):
        return client.post("/api/admin/2fa/verify", json={"code": code})
    fragment = "admin_2fa" if use_backup else "otp_codes"
    outcomes = run_lock_race(eng, fragment, lambda: verify(clients[0]), lambda: verify(clients[1]))
    assert sorted([r.status_code for r in outcomes]) == [200, 401]
    assert sorted(c.get("/api/admin/check-auth").status_code for c in clients) == [200, 401]
    print("PASS: one-time", "backup" if use_backup else "OTP", "is accepted by only one pending login")
