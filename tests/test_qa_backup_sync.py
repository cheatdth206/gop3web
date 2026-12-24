"""QA BUG-002/003 regressions; isolated synthetic database only."""

import gzip
import hashlib
import time
import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app as app_mod
import models
from models_growth_security import BackupPayload, BackupRecord, ensure_growth_security_tables
from services import security_ops


@pytest.fixture
def qa_db(tmp_path, monkeypatch):
    path = tmp_path / "qa_backup_sync.sqlite"
    eng = create_engine(f"sqlite:///{path}")
    factory = sessionmaker(bind=eng)
    monkeypatch.setattr(models, "engine", eng)
    monkeypatch.setattr(models, "SessionLocal", factory)
    models.Base.metadata.create_all(eng)
    ensure_growth_security_tables(eng, force=True)
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-only-backup-sync")
    monkeypatch.setenv("HMAC_SECRET_KEY", "qa-only-backup-sync-secret")
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "private"))
    monkeypatch.delenv("VERCEL", raising=False)
    yield path, factory
    eng.dispose()


def _admin_client():
    client = app_mod.app.test_client()
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 120
        sess["admin_2fa_passed"] = True
    return client


def _headers(site="same-origin", origin=None):
    origin = origin or ("https://localhost" if os.environ.get("VERCEL") == "1" else "http://localhost")
    return {
        "User-Agent": "Mozilla/5.0 QA",
        "Origin": origin,
        "Sec-Fetch-Site": site,
        "X-Requested-With": "XMLHttpRequest",
    }


def _serverless_with_fake_durable_store(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    # SQLite represents the persistent DB in these isolated unit tests only.
    monkeypatch.setattr(security_ops, "_is_durable_backup_database", lambda: True)
    # Verify code never attempts a filesystem write or lookup on serverless.
    def blocked():
        raise OSError("EROFS: filesystem unavailable in this simulation")
    monkeypatch.setattr(security_ops, "get_backup_dir", blocked)


def test_serverless_backup_is_downloadable_from_new_db_connection(qa_db, monkeypatch):
    path, factory = qa_db
    _serverless_with_fake_durable_store(monkeypatch)
    client = _admin_client()
    response = client.post("/api/admin/backup", json={"tier": "manual"}, headers=_headers())
    assert response.status_code == 201, response.get_json()
    backup = response.get_json()
    bid = backup["id"]
    assert backup["status"] == "verified"
    assert not (path.parent / "private").exists()
    with factory() as db:
        assert db.get(BackupRecord, bid).storage_path == "database"
        assert db.get(BackupPayload, bid) is not None

    # Simulate a separate warm/cold instance using the same DB, no shared disk
    # access to the backup file and a fresh SQLAlchemy engine/session.
    fresh_engine = create_engine(f"sqlite:///{path}")
    monkeypatch.setattr(models, "engine", fresh_engine)
    monkeypatch.setattr(models, "SessionLocal", sessionmaker(bind=fresh_engine))
    try:
        other = _admin_client()
        url = f"/api/admin/backup/{bid}/download"
        download = other.get(url)
        assert download.status_code == 200
        assert "private" in download.headers["Cache-Control"] and "no-store" in download.headers["Cache-Control"]
        assert "attachment;" in download.headers["Content-Disposition"]
        assert len(download.data) == backup["size_bytes"]
        sql = gzip.decompress(download.data).decode("utf-8")
        assert "CREATE TABLE" in sql
        assert app_mod.app.test_client().get(url).status_code == 401
        with models.SessionLocal() as db:
            payload = db.get(BackupPayload, bid)
            data = bytearray(payload.gzip_data)
            data[-1] ^= 1  # Same length, incorrect checksum.
            payload.gzip_data = bytes(data)
            db.commit()
        assert other.get(url).status_code == 404
    finally:
        fresh_engine.dispose()


def test_serverless_retention_marks_expired_and_excludes_backup_payloads(qa_db, monkeypatch):
    _, factory = qa_db
    _serverless_with_fake_durable_store(monkeypatch)
    client = _admin_client()
    ids = []
    for _ in range(8):
        r = client.post("/api/admin/backup", json={"tier": "daily"}, headers=_headers())
        assert r.status_code == 201
        ids.append(r.get_json()["id"])
    weekly_ids = []
    for _ in range(5):
        r = client.post("/api/admin/backup", json={"tier": "weekly"}, headers=_headers())
        assert r.status_code == 201
        weekly_ids.append(r.get_json()["id"])
    with factory() as db:
        assert db.query(BackupPayload).count() == 11
        assert db.query(BackupRecord).count() == 13
        for expired in (ids[0], weekly_ids[0]):
            assert db.get(BackupRecord, expired).status == "expired"
            assert db.get(BackupPayload, expired) is None
            assert client.get(f"/api/admin/backup/{expired}/download").status_code == 404
        raw = gzip.decompress(db.get(BackupPayload, weekly_ids[-1]).gzip_data).decode("utf-8")
        assert 'INSERT INTO "backup_payloads"' not in raw
        assert 'INSERT INTO "backup_records"' not in raw


def test_serverless_oversized_and_ephemeral_backup_never_claim_success(qa_db, monkeypatch):
    _, factory = qa_db
    monkeypatch.setenv("VERCEL", "1")
    client = _admin_client()
    result = client.post("/api/admin/backup", json={}, headers=_headers())
    assert result.status_code == 500
    assert result.get_json()["ok"] is False
    assert "bền vững" in result.get_json()["error"]
    _serverless_with_fake_durable_store(monkeypatch)
    monkeypatch.setattr(security_ops, "_MAX_SERVERLESS_BACKUP_BYTES", 1)
    result = client.post("/api/admin/backup", json={}, headers=_headers())
    assert result.status_code == 500
    assert result.get_json()["ok"] is False
    assert "4 MB" in result.get_json()["error"]
    with factory() as db:
        assert db.query(BackupRecord).count() == 0
        assert db.query(BackupPayload).count() == 0


def test_sync_all_is_post_only_and_browser_csrf_enforced(qa_db, monkeypatch):
    from services import partners

    _, factory = qa_db
    calls = []
    monkeypatch.setattr(models, "migrate_legacy_json_to_db", lambda: calls.append("migrate"))
    monkeypatch.setattr(partners, "sync_smm_order_live", lambda *a, **k: calls.append("sync") or True)
    with factory() as db:
        db.add(models.Order(order_id="TT_QA_SYNC", service_type="mxh", amount=1000,
                            status="PROCESSING", token="qa-sync-token"))
        db.commit()
    client = _admin_client()
    url = "/api/admin/orders/sync-all"
    assert client.get(url).status_code == 405
    assert client.head(url).status_code == 405
    assert client.post(url, headers=_headers("cross-site", "https://outside.invalid")).status_code == 403
    assert client.post(url, headers={"User-Agent": "Mozilla/5.0 QA"}).status_code == 403
    assert calls == []
    assert client.post(url, headers=_headers()).status_code == 200
    assert calls == ["migrate", "sync"]


def test_public_sync_is_post_only_and_rejects_cross_site(qa_db, monkeypatch):
    from services import partners

    _, factory = qa_db
    calls = []
    monkeypatch.setattr(partners, "sync_smm_order_live", lambda *a, **k: calls.append("sync") or True)
    with factory() as db:
        db.add(models.Order(order_id="TT_QA_PUBLIC_SYNC", service_type="mxh", amount=1000,
                            status="PROCESSING", token="qa-sync-token"))
        db.commit()
    client = app_mod.app.test_client()
    url = "/api/order/sync-progress/TT_QA_PUBLIC_SYNC"
    assert client.get(url).status_code == 405
    assert client.head(url).status_code == 405
    assert client.post(url, headers=_headers("cross-site", "https://outside.invalid")).status_code == 403
    assert calls == []
    assert client.post(url, headers=_headers()).status_code == 403
    assert calls == []
    assert client.post(url, headers=_headers(), json={"token": "bad"}).status_code == 403
    assert calls == []
    assert client.post(url, headers=_headers(), json={"token": "qa-sync-token"}).status_code == 200
    assert calls == ["sync"]

    # Existing checkout browser ownership and short-lived verified lookup
    # session both work without sending the payment token to the browser.
    with factory() as db:
        order = db.get(models.Order, "TT_QA_PUBLIC_SYNC")
        order.set_extra("order_client_scope_hash", hashlib.sha256(b"qa-browser-scope").hexdigest())
        db.commit()
    with client.session_transaction() as sess:
        sess["order_client_scope"] = "qa-browser-scope"
    assert client.post(url, headers=_headers()).status_code == 200
    assert calls == ["sync", "sync"]
    from services.order_lookup_service import _sign_lookup_token, LOOKUP_COOKIE_NAME
    verified = app_mod.app.test_client()
    verified.set_cookie(LOOKUP_COOKIE_NAME, _sign_lookup_token("TT_QA_PUBLIC_SYNC", int(time.time()) + 120))
    assert verified.post(url, headers=_headers()).status_code == 200
    assert calls == ["sync", "sync", "sync"]
    verified.set_cookie(LOOKUP_COOKIE_NAME, _sign_lookup_token("TT_QA_OTHER", int(time.time()) + 120))
    assert verified.post(url, headers=_headers()).status_code == 403
    assert calls == ["sync", "sync", "sync"]


def test_digest_is_post_only_and_cron_bearer_still_works(qa_db, monkeypatch):
    import routes.ai_admin_digest as digest

    calls = []
    monkeypatch.setenv("FEATURE_AI_ADMIN_DAILY_DIGEST", "true")
    monkeypatch.setenv("CRON_SECRET", "qa-cron-only")
    monkeypatch.setattr(digest, "run_admin_daily_digest",
                        lambda **kw: calls.append(kw) or {"ok": True})
    client = _admin_client()
    url = "/api/admin/digest"
    assert client.get(url).status_code == 405
    assert client.head(url).status_code == 405
    assert client.post(url, headers=_headers("cross-site", "https://outside.invalid")).status_code == 403
    anonymous = app_mod.app.test_client()
    assert anonymous.post(url).status_code == 401
    assert calls == []
    response = anonymous.post(url + "?dry_run=1", headers={"Authorization": "Bearer qa-cron-only"})
    assert response.status_code == 200
    assert calls == [{"send_telegram": False}]
