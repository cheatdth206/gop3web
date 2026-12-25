"""Comprehensive test suite for Group E — Security & Anti-Fraud (#145–#154)."""

from __future__ import annotations

import gzip
import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app as app_mod
import models
from models_growth_security import (
    AdminAuditLog,
    AdminOtpCode,
    LoginLog,
    OrderConfirmation,
    OrderSecurityMeta,
    SensitiveFieldVault,
    ensure_growth_security_tables,
    reset_growth_security_tables_cache,
)
from routes.admin import issue_admin_auth_token
from scripts.migrate_encrypt_sensitive import migrate_orders_batch
from scripts.rotate_enc_key import rotate_all_encrypted_fields
from services.data_crypto import (
    decrypt,
    encrypt,
    generate_data_enc_key,
    hmac_lookup_hash,
    is_encryption_enabled,
    mask_sensitive,
)
from services.order_protection import (
    evaluate_order_spam_and_bot_risk,
    issue_signed_form_timestamp,
    record_order_security_meta,
)
from services.security_auth import (
    check_attempt_lockout,
    clear_attempt_limit,
    cleanup_old_login_logs,
    disable_admin_2fa,
    get_user_recent_logins,
    is_admin_2fa_enabled,
    issue_admin_otp,
    record_failed_attempt,
    record_login_event,
    revoke_all_user_sessions,
    truncate_ip_privacy,
    verify_admin_otp_or_backup,
)
from services.security_ops import (
    confirm_order_by_token,
    create_database_backup,
    create_order_confirmation_token,
    issue_invoice_signature,
    log_admin_action,
    process_order_confirmations_cron,
    verify_gzip_backup_file,
    verify_invoice_by_code,
)
from utils import now_gmt7


@pytest.fixture()
def sec_env(tmp_path, monkeypatch):
    db_file = tmp_path / "group_e_test.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    monkeypatch.setattr(models, "engine", eng)
    monkeypatch.setattr(models, "SessionLocal", Session)
    models.Base.metadata.create_all(bind=eng)
    reset_growth_security_tables_cache()
    ensure_growth_security_tables(bind_engine=eng, force=True)

    monkeypatch.setenv("ADMIN_PASSWORD", "sec-admin-pass-456")
    monkeypatch.setenv("HMAC_SECRET_KEY", "sec-hmac-secret-key-xyz")
    monkeypatch.setenv("INVOICE_SECRET", "invoice-secret-v1-xyz")
    monkeypatch.setenv("ADMIN_RECOVERY_SECRET", "emergency-recovery-999")
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "private_backups"))
    monkeypatch.delenv("DATA_ENC_KEY", raising=False)
    monkeypatch.delenv("DATA_ENC_KEY_OLD", raising=False)

    client = app_mod.app.test_client()
    token = issue_admin_auth_token()
    headers = {"X-Admin-Token": token}
    yield client, headers, Session, tmp_path
    eng.dispose()


def _seed_order(Session, order_id: str, amount: int = 120000, status: str = "pending", phone: str = "0912345678"):
    db = Session()
    try:
        od = models.Order(
            order_id=order_id,
            service_type="tang-follow-tiktok",
            package_id="p1",
            package_type="standard",
            package_name="Gói TikTok 1K",
            amount=amount,
            amount_formatted=f"{amount:,}đ",
            status=status,
            zalo=phone,
            username="khach1",
            code=order_id,
            token=f"tok_{order_id}",
            created_at=now_gmt7(),
            updated_at=now_gmt7(),
        )
        db.add(od)
        db.commit()
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #145 — Login Logs, Anomaly Detection & Logout All Devices
# ---------------------------------------------------------------------------
def test_145_login_logs_anomaly_and_revoke_all(sec_env):
    _, _, Session, _ = sec_env

    assert truncate_ip_privacy("203.113.152.77") == "203.113.152.0"

    alerts = []
    # First login establishes baseline (no anomaly)
    e1 = record_login_event(user_id="usr_1", ip="203.113.152.10", user_agent="Chrome/120 Windows", method="zalo", success=True)
    assert e1["is_anomaly"] is False

    # Second login from different UA -> flags anomaly & shows banner
    e2 = record_login_event(user_id="usr_1", ip="203.113.152.10", user_agent="Safari/17 iPhone", method="zalo", success=True)
    assert e2["is_anomaly"] is True

    # Admin anomaly sends Telegram alert
    record_login_event(user_id="admin", ip="1.2.3.4", user_agent="Chrome/120", method="password", success=True)
    record_login_event(
        user_id="admin",
        ip="5.6.7.8",
        user_agent="Firefox/130",
        method="password",
        success=True,
        telegram_alerter=lambda m: alerts.append(m),
    )
    assert len(alerts) == 1

    act = get_user_recent_logins("usr_1", limit=10)
    assert act["anomaly_banner"] is True and len(act["activities"]) == 2

    # Logout all devices increments session_version and clears banner
    rev = revoke_all_user_sessions("usr_1")
    assert rev["ok"] is True and rev["session_version"] == 2
    assert get_user_recent_logins("usr_1")["anomaly_banner"] is False

    # 90-day cleanup
    db = Session()
    try:
        db.add(LoginLog(user_id="usr_1", ip="1.1.1.0", ip_hash="h", user_agent="Old", method="zalo", success=True, created_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=95)))
        db.commit()
    finally:
        db.close()
    assert cleanup_old_login_logs(90) == 1


# ---------------------------------------------------------------------------
# #146 — Admin 2FA via Telegram OTP + Single-Use Backup Codes + Recovery Secret
# ---------------------------------------------------------------------------
def test_146_admin_2fa_setup_login_lockout_and_recovery(sec_env, monkeypatch):
    client, headers, Session, _ = sec_env
    sent = []
    import re
    from services import telegram_bot
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", "123456789")
    monkeypatch.setenv("DTH_TELEGRAM_ENV_ONLY", "1")
    def fake_sender(text, *, chat_id=None, sensitive=False, **kw):
        assert sensitive
        sent.append((chat_id, re.search(r"(?<![0-9])[0-9]{6}(?![0-9])", text).group()))
        return True, "synthetic"
    monkeypatch.setattr(telegram_bot, "send_telegram_message", fake_sender)

    # Step 1: Fresh password + allowlisted private account stages a delivered OTP.
    r1 = client.post("/api/admin/2fa/setup/start", headers=headers,
                     json={"password": "sec-admin-pass-456", "chat_id": "123456789"})
    assert r1.status_code == 200 and r1.json["delivered"] is True
    assert is_admin_2fa_enabled("admin") is False
    setup_otp = sent[-1][1]

    # Step 2: Confirm the delivered OTP -> enables 2FA and returns 8 backup codes once.
    r2 = client.post("/api/admin/2fa/setup/confirm", headers=headers,
                     json={"challenge_id": r1.json["challenge_id"], "target_code": setup_otp})
    assert r2.status_code == 200 and len(r2.json["backup_codes"]) == 8
    assert is_admin_2fa_enabled("admin") is True
    backup_code = r2.json["backup_codes"][0]

    # Step 3: Password login now requires 2FA (HTTP 202, requires_2fa=True)
    rl = client.post("/api/admin/login", json={"password": "sec-admin-pass-456"})
    assert rl.status_code == 202 and rl.get_json()["requires_2fa"] is True

    # Sending a new login OTP invalidates previous login OTP
    otp_old, _ = issue_admin_otp(admin_id="admin", purpose="login", telegram_sender=lambda c, m: True)
    otp_new, _ = issue_admin_otp(admin_id="admin", purpose="login", telegram_sender=lambda c, m: True)
    _, st_old = verify_admin_otp_or_backup(code=otp_old["_test_otp"], admin_id="admin", purpose="login")
    assert st_old == 401

    # Valid new OTP succeeds
    ok_res, st_new = verify_admin_otp_or_backup(code=otp_new["_test_otp"], admin_id="admin", purpose="login")
    assert st_new == 200 and ok_res["method"] == "otp"

    # Single-use backup code works once, fails second time
    ok_bk, st_bk = verify_admin_otp_or_backup(code=backup_code, admin_id="admin", purpose="login")
    assert st_bk == 200 and ok_bk["method"] == "backup_code"
    _, st_bk2 = verify_admin_otp_or_backup(code=backup_code, admin_id="admin", purpose="login")
    assert st_bk2 == 401

    # 5 wrong attempts -> locked for 15 minutes (429)
    for _ in range(4):
        verify_admin_otp_or_backup(code="000000", admin_id="admin", purpose="login")
    locked_res, locked_st = verify_admin_otp_or_backup(code="000000", admin_id="admin", purpose="login")
    assert locked_st == 429 and locked_res["locked"] is True

    # Emergency recovery secret still works after clearing lockout
    clear_attempt_limit("otp:admin")
    rec_res, rec_st = verify_admin_otp_or_backup(code="", admin_id="admin", purpose="login", recovery_secret="emergency-recovery-999")
    assert rec_st == 200 and rec_res["method"] == "recovery_secret"
    disable_admin_2fa("admin")


# ---------------------------------------------------------------------------
# #147 Anti-Spam Soft Hold & #150 4-Layer Bot Order Protection
# ---------------------------------------------------------------------------
def test_147_150_spam_soft_hold_and_bot_risk_scoring(sec_env):
    _, _, Session, _ = sec_env

    # 3 normal orders for same phone -> allowed; 4th -> soft-hold with reason spam_sdt
    for i in range(3):
        ev = evaluate_order_spam_and_bot_risk(phone="+84 912 345 678", client_ip=f"10.0.0.{i+1}")
        assert ev["action"] == "allow"
        record_order_security_meta(order_id=f"ORD-SP-{i}", evaluation=ev)

    ev4 = evaluate_order_spam_and_bot_risk(phone="0912345678", client_ip="10.0.0.99")
    assert ev4["action"] == "hold" and "spam_sdt" in ev4["reasons"]

    # VIP / repeat buyer gets 2x limit (allowed at 3 prior orders)
    ev4_vip = evaluate_order_spam_and_bot_risk(phone="0912345678", client_ip="10.0.0.99", is_vip=True)
    assert ev4_vip["action"] == "allow"

    # #150 Bot submission: honeypot filled + < 1s form time -> rejected (>=100 score)
    now_ts = int(datetime.now(timezone.utc).timestamp())
    ts_tok = issue_signed_form_timestamp(now_ts=now_ts)
    bot_ev = evaluate_order_spam_and_bot_risk(
        phone="0988777666",
        client_ip="192.0.2.10",
        honeypot="spam-bot-value",
        form_ts_token=ts_tok,
        now_utc=datetime.fromtimestamp(now_ts + 1, tz=timezone.utc),
    )
    assert bot_ev["action"] == "reject" and bot_ev["risk_score"] >= 150
    assert bot_ev["customer_message"] == "Vui lòng thử lại sau ít phút."

    # Human submission (> 5s elapsed, empty honeypot) -> allowed
    human_ev = evaluate_order_spam_and_bot_risk(
        phone="0988777665",
        client_ip="192.0.2.11",
        honeypot="",
        form_ts_token=ts_tok,
        now_utc=datetime.fromtimestamp(now_ts + 6, tz=timezone.utc),
    )
    assert human_ev["action"] == "allow" and human_ev["risk_score"] == 0


# ---------------------------------------------------------------------------
# #148 — Signed Tamper-Evident Invoice & /verify
# ---------------------------------------------------------------------------
def test_148_signed_invoice_and_tamper_detection(sec_env, monkeypatch):
    client, _, Session, _ = sec_env
    _seed_order(Session, "ORD-INV-1001", amount=250000, status="completed")

    sig_info = issue_invoice_signature("ORD-INV-1001")
    assert sig_info is not None and len(sig_info["sig"]) == 16

    # Printable invoice page renders QR & signature
    assert client.get("/don/ORD-INV-1001/in").status_code == 404  # a stranger with only the code
    monkeypatch.setattr("routes.security_suite.order_status_caller_is_owner", lambda *a, **k: True)
    r_print = client.get("/don/ORD-INV-1001/in")
    assert r_print.status_code == 200 and sig_info["public_code"] in r_print.get_data(as_text=True)

    # /api/verify returns Valid
    r_v1 = client.get(f"/api/verify?code={sig_info['public_code']}")
    assert r_v1.status_code == 200 and r_v1.get_json()["valid"] is True

    # Tamper amount directly in DB -> /api/verify detects tampering!
    db = Session()
    try:
        od = db.query(models.Order).filter(models.Order.order_id == "ORD-INV-1001").first()
        od.amount = 999999
        db.commit()
    finally:
        db.close()

    r_v2 = client.get(f"/api/verify?code={sig_info['public_code']}")
    assert r_v2.status_code == 200 and r_v2.get_json()["valid"] is False
    assert "thay đổi" in r_v2.get_json()["message"].lower()


# ---------------------------------------------------------------------------
# #149 — Order Confirmation Gate (cho_xac_nhan, no-login confirm, 15m remind, 60m auto-cancel)
# ---------------------------------------------------------------------------
def test_149_order_confirmation_and_cron_auto_cancel(sec_env):
    client, _, Session, _ = sec_env
    t0 = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    # Order 1: confirm via link without login -> status changes cho_xac_nhan -> pending
    _seed_order(Session, "ORD-CONF-1", status="pending")
    tok_info = create_order_confirmation_token("ORD-CONF-1", now_utc=t0)
    db = Session()
    try:
        assert db.query(models.Order).filter(models.Order.order_id == "ORD-CONF-1").first().status == "cho_xac_nhan"
    finally:
        db.close()

    res_ok, st_ok = confirm_order_by_token(tok_info["token"], now_utc=t0 + timedelta(minutes=5))
    assert st_ok == 200 and res_ok["status"] == "pending"

    # Order 2: unconfirmed -> reminded at 20m, auto-cancelled at 65m
    _seed_order(Session, "ORD-CONF-2", status="pending")
    create_order_confirmation_token("ORD-CONF-2", now_utc=t0)
    reminded_ids = []
    c1 = process_order_confirmations_cron(now_utc=t0 + timedelta(minutes=20), reminder_sender=lambda oid: reminded_ids.append(oid))
    assert c1["reminded"] == 1 and reminded_ids == ["ORD-CONF-2"]

    c2 = process_order_confirmations_cron(now_utc=t0 + timedelta(minutes=65))
    assert c2["cancelled"] == 1
    db = Session()
    try:
        assert db.query(models.Order).filter(models.Order.order_id == "ORD-CONF-2").first().status == "cancelled"
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #151 — Unified Temporary Lockout (5 fails -> 15m, repeat -> 30m -> 60m)
# ---------------------------------------------------------------------------
def test_151_attempt_lockout_backoff_and_recovery(sec_env):
    t0 = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
    key = "login:testuser@example.com"

    for i in range(4):
        res = record_failed_attempt(key, now_utc=t0 + timedelta(seconds=i))
        assert res["locked"] is False
    res5 = record_failed_attempt(key, now_utc=t0 + timedelta(seconds=10))
    assert res5["locked"] is True and res5["lock_minutes"] == 15

    allowed, retry_s, msg = check_attempt_lockout(key, now_utc=t0 + timedelta(minutes=5))
    assert allowed is False and retry_s > 0 and "Sai quá nhiều lần" in msg

    # After 16 minutes -> unlocked; failing 5 more times doubles lockout to 30m
    allowed_after, _, _ = check_attempt_lockout(key, now_utc=t0 + timedelta(minutes=16))
    assert allowed_after is True
    for i in range(5):
        res2 = record_failed_attempt(key, now_utc=t0 + timedelta(minutes=17, seconds=i))
    assert res2["locked"] is True and res2["lock_minutes"] == 30

    # Successful login clears key
    clear_attempt_limit(key)
    assert check_attempt_lockout(key, now_utc=t0 + timedelta(minutes=18))[0] is True


# ---------------------------------------------------------------------------
# #152 Auto-Backup & 1-Click CSV Export + #153 Append-Only Audit Logs
# ---------------------------------------------------------------------------
def test_152_153_backup_export_and_audit_logs(sec_env):
    client, headers, Session, tmp_path = sec_env
    _seed_order(Session, "ORD-EXP-1", amount=85000, status="completed", phone="0909888777")

    # #152 Create verified gzip backup via Admin API
    r_bk = client.post("/api/admin/backup", headers=headers, json={"tier": "manual"})
    assert r_bk.status_code == 201
    bk_data = r_bk.get_json()
    assert bk_data["ok"] is True and bk_data["size_bytes"] > 0 and bk_data["status"] == "verified"

    bk_path = tmp_path / "private_backups" / bk_data["filename"]
    assert verify_gzip_backup_file(bk_path) is True
    with gzip.open(bk_path, "rb") as gz:
        assert len(gz.read()) > 20

    # 1-Click UTF-8 BOM CSV export for Excel Vietnamese compatibility
    r_csv = client.get("/api/admin/export/orders?format=csv", headers=headers)
    assert r_csv.status_code == 200
    assert r_csv.data.startswith(b"\xef\xbb\xbf")
    assert "Gói TikTok 1K" in r_csv.data.decode("utf-8-sig")

    # #153 Audit log records before/after diff + redacts secrets + blocks unauthenticated (403)
    log_admin_action(
        action="update",
        entity="service",
        entity_id="tang-follow-tiktok",
        before={"price": 10000, "api_key": "raw-secret-1"},
        after={"price": 12000, "api_key": "raw-secret-2"},
    )
    assert client.get("/api/admin/audit").status_code == 403
    r_aud = client.get("/api/admin/audit?entity=service", headers=headers)
    assert r_aud.status_code == 200
    logs = r_aud.get_json()["logs"]
    assert len(logs) >= 1
    row = logs[0]
    assert row["before"]["api_key"] == "***" and row["after"]["api_key"] == "***"
    assert any(d["field"] == "price" and d["before"] == 10000 and d["after"] == 12000 for d in row["diff"])


# ---------------------------------------------------------------------------
# #154 — AES-256-GCM Encryption, HMAC Lookup Hash, Batch Migration & Key Rotation
# ---------------------------------------------------------------------------
def test_154_field_encryption_migration_and_rotation(sec_env, monkeypatch):
    _, _, Session, _ = sec_env

    # Without DATA_ENC_KEY -> disabled safely, no 500 error
    assert is_encryption_enabled() is False
    assert encrypt("0912345678") == "0912345678"
    assert mask_sensitive("0912345678", style="phone") == "0912***678"

    # Enable AES-256-GCM key1
    key1 = generate_data_enc_key()
    monkeypatch.setenv("DATA_ENC_KEY", key1)
    assert is_encryption_enabled() is True

    ct = encrypt("0912345678")
    assert ct != "0912345678"
    assert decrypt(ct) == "0912345678"

    # Seed plaintext order, run batch migration -> DB stores ciphertext + vault lookup hash
    _seed_order(Session, "ORD-ENC-1", phone="0912345678")
    mig = migrate_orders_batch(rollback=False)
    assert mig["processed"] >= 1

    db = Session()
    try:
        od = db.query(models.Order).filter(models.Order.order_id == "ORD-ENC-1").first()
        assert od.zalo.startswith("enc:v1:")
        assert "0912345678" not in od.zalo
        assert decrypt(od.zalo) == "0912345678"

        # Indexed HMAC lookup matches normalized phone (+84 -> 0)
        h = hmac_lookup_hash("+84 912 345 678", normalizer="phone")
        v = db.query(SensitiveFieldVault).filter(SensitiveFieldVault.lookup_hash == h).first()
        assert v is not None and v.record_id == "ORD-ENC-1"
    finally:
        db.close()

    # Key rotation: key1 -> key2 (DATA_ENC_KEY_OLD=key1, DATA_ENC_KEY=key2)
    key2 = generate_data_enc_key()
    monkeypatch.setenv("DATA_ENC_KEY_OLD", key1)
    monkeypatch.setenv("DATA_ENC_KEY", key2)
    rot = rotate_all_encrypted_fields()
    assert rot["rotated"] >= 2

    # Remove OLD key -> still decrypts cleanly with key2
    monkeypatch.delenv("DATA_ENC_KEY_OLD", raising=False)
    db = Session()
    try:
        od = db.query(models.Order).filter(models.Order.order_id == "ORD-ENC-1").first()
        assert decrypt(od.zalo) == "0912345678"
    finally:
        db.close()

    # Rollback decrypts cleanly back to plaintext
    rb = migrate_orders_batch(rollback=True)
    assert rb["processed"] >= 1
    db = Session()
    try:
        od = db.query(models.Order).filter(models.Order.order_id == "ORD-ENC-1").first()
        assert od.zalo == "0912345678"
    finally:
        db.close()
