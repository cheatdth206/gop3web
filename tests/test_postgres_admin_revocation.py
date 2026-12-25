"""Run only on an isolated disposable PostgreSQL database; no production access."""
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock, get_ident

import pytest
from sqlalchemy import event, text

DB_URL = "postgresql+pg8000://qa_runner@127.0.0.1:55432/qa_dth_test?sslmode=disable"
if os.environ.get("DTH_ISOLATED_PG_QA") != "1" or os.environ.get("DATABASE_URL") != DB_URL:
    pytest.skip("Requires isolated local PostgreSQL QA instance", allow_module_level=True)

import models
import app as app_mod
from routes import admin as auth


@pytest.fixture
def pg_engine():
    # Exercise the actual app SessionLocal, not an independent ORM substitute.
    with models.SessionLocal() as db:
        engine = db.get_bind()
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "pg8000"
        assert db.scalar(text("select current_database()")) == "qa_dth_test"
        assert db.scalar(text("select inet_server_addr()::text")) == "127.0.0.1/32"
        print("QA database:", db.scalar(text("select version()")))
    return engine


def test_same_revocation_marker_concurrent_insert_retries_and_is_idempotent(pg_engine):
    identity = "sid:" + secrets.token_hex(16)
    key = auth._admin_revocation_key(identity)
    barrier = Barrier(2)
    lock = Lock()
    first_reads = set()

    def after_execute(conn, cursor, statement, parameters, context, executemany):
        # Synchronize actual SELECTs before either worker inserts. Each runs the
        # real durable revocation method end to end on its own DB connection.
        if "select" not in statement.lower() or "app_config" not in statement.lower():
            return
        if key not in repr(parameters):
            return
        tid = get_ident()
        with lock:
            first = tid not in first_reads
            first_reads.add(tid)
        if first:
            barrier.wait(timeout=8)

    event.listen(pg_engine, "after_cursor_execute", after_execute)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            one = pool.submit(auth._record_admin_session_revocations, {identity})
            two = pool.submit(auth._record_admin_session_revocations, {identity})
            assert one.result(timeout=20) is True
            assert two.result(timeout=20) is True
    finally:
        event.remove(pg_engine, "after_cursor_execute", after_execute)
    assert len(first_reads) == 2, "Expected both genuine initial PostgreSQL reads"
    with models.SessionLocal() as db:
        assert db.query(models.AppConfig).filter_by(key=key).count() == 1
    assert auth._admin_session_revoked(identity)
    print("PASS: two contending writes, one durable revocation row, both return success")


def test_parallel_device_logouts_keep_unrelated_browser_and_bearer_authenticated(pg_engine, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-pg-admin-only")
    clients = [app_mod.app.test_client() for _ in range(3)]
    bearer_tokens = []
    csrf_tokens = []
    for client in clients:
        login = client.post("/api/admin/login", json={"password": "qa-pg-admin-only"})
        assert login.status_code == 200
        bearer_tokens.append(login.get_json()["admin_token"])
        check = client.get("/api/admin/check-auth")
        assert check.status_code == 200
        csrf_tokens.append(check.get_json()["csrf_token"])
    barrier = Barrier(2)

    def logout(index):
        barrier.wait(timeout=8)
        return clients[index].post("/api/admin/logout", headers={
            "X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": csrf_tokens[index]
        }).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(logout, 0)
        two = pool.submit(logout, 1)
        assert one.result(timeout=20) == two.result(timeout=20) == 200
    for index in range(3):
        expected = 200 if index == 2 else 401
        assert clients[index].get("/api/admin/check-auth").status_code == expected
        assert app_mod.app.test_client().get("/api/admin/check-auth", headers={
            "X-Admin-Token": bearer_tokens[index]
        }).status_code == expected
    print("PASS: parallel logout revokes exactly two corresponding cookie and bearer sessions; third remains valid")
