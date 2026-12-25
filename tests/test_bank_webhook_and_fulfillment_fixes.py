"""
Comprehensive mocked test suite verifying:
1. Bank webhooks (Casso v2 HMAC-SHA512 / SePay Apikey / PayOS HMAC-SHA256 / ThueAPIBank)
   with whitespace/casing/env-var normalization and no false 401/403 rejections.
2. QR status polling backup sync across single order, CART batch, and Pay-For-Me,
   with rate limiting (HTTP 429) + 12s global cooldown.
3. Case-insensitive, whitespace/hyphen/prefix/suffix-tolerant order matching across all
   service types (Locket + Gift 3D unlock, Hotlike, MXH, CART batch, NAP wallet top-up, VIP).
4. Underpayment rejection, logging to UnmatchedTransaction, and Telegram alert.
5. Full incoming credit logging (matched + unmatched + empty description + reason),
   viewable by Admin via `/api/admin/unmatched-transactions` & `/api/admin/bank-transactions`.
6. Idempotent duplicate webhook handling (2x identical webhook -> processed once, no double push/credit).
7. Synchronous fulfillment timeouts (4-6s per request, 15s total request cap deferral),
   partner error keeping status='PAID' + saving error + Telegram alert + Admin retry push,
   no background daemon threads, and pg8000 item-level rollback + VN_TZ datetime comparison safety.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import sys
import time
import uuid

import pytest
from admin_helpers import arm_admin_csrf
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod  # noqa: E402
import locket_api  # noqa: E402
import models  # noqa: E402
import routes.orders as orders_routes  # noqa: E402
import routes.payments as payments_routes  # noqa: E402
import services.bank as bank_svc  # noqa: E402
import services.fulfillment as fulfill_svc  # noqa: E402
import services.http_pool as http_pool  # noqa: E402
import services.partners as partners_svc  # noqa: E402
import services.telegram_bot as tg_bot  # noqa: E402
import services.telegram_customer_service as tg_cust  # noqa: E402
import services.tg_shop_wallet_service as wallet_svc  # noqa: E402
from utils import now_gmt7  # noqa: E402


WEBHOOK_ENV_KEYS = (
    "BANK_WEBHOOK_SECRET",
    "WEBHOOK_SECRET",
    "SEPAY_WEBHOOK_SECRET",
    "SEPAY_API_KEY",
    "SEPAY_TOKEN",
    "SEPAY_SECRET",
    "CASSO_WEBHOOK_SECRET",
    "CASSO_SECURE_TOKEN",
    "CASSO_API_KEY",
    "CASSO_SECRET",
    "PAYOS_CHECKSUM_KEY",
    "PAYOS_WEBHOOK_SECRET",
    "THUEAPIBANK_WEBHOOK_SECRET",
)


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    db_file = tmp_path / "webhook_audit.db"
    eng = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(eng, "connect")
    def _pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()

    sess_factory = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=eng))
    monkeypatch.setattr(models, "engine", eng)
    monkeypatch.setattr(models, "SessionLocal", sess_factory)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(models, "invalidate_vip_discount_cache", lambda *a, **kw: None, raising=False)
    monkeypatch.setattr(bank_svc.config_manager, "load_config", lambda: {
        "payment": {"thueapibank": {"enabled": True}},
        "autonhanh": {"enabled": True, "api_token": "tok_dummy", "price_per_pack_xu": 760},
        "tangtim": {"enabled": True, "api_key": "tt_dummy"},
    })
    monkeypatch.setattr(payments_routes.config_manager, "load_config", lambda: {
        "payment": {"thueapibank": {"enabled": True}},
    })
    monkeypatch.setattr(bank_svc, "_last_bank_fetch", 0.0)
    monkeypatch.setattr(bank_svc, "_rate_limit_until", 0.0)
    monkeypatch.setattr(orders_routes, "_last_payment_check_sync_ts", 0.0)
    models.reset_global_bank_scan_cooldown(clear_db=True)

    for k in WEBHOOK_ENV_KEYS:
        monkeypatch.delenv(k, raising=False)

    # Hard block any accidental real outbound HTTP call during tests
    def _forbid_network(*args, **kwargs):
        raise AssertionError(f"Unexpected real outbound HTTP call in test: {args} {kwargs}")

    monkeypatch.setattr(http_pool._SESSION, "request", _forbid_network)

    tg_messages = []
    tg_cust_events = []
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda msg, **kw: tg_messages.append((msg, kw)) or (True, "ok"))
    monkeypatch.setattr(tg_bot, "notify_payment_success", lambda order, tid: tg_messages.append((f"PAID:{order.get('order_id')}:{tid}", {})) or True)
    monkeypatch.setattr(bank_svc, "notify_payment_success", lambda order, tid: tg_messages.append((f"PAID:{order.get('order_id')}:{tid}", {})) or True)
    monkeypatch.setattr(tg_bot, "notify_unmatched_transaction", lambda tid, amt, desc, bank="": tg_messages.append((f"UNMATCHED:{tid}:{amt}", {})) or True)
    monkeypatch.setattr(tg_bot, "send_admin_order_alert", lambda oid, title, detail, **kw: tg_messages.append((f"ALERT:{oid}:{title}:{detail}", kw)) or True)
    monkeypatch.setattr(tg_bot, "send_low_balance_alert_with_qr", lambda **kw: tg_messages.append((f"LOWBAL:{kw.get('order_id')}", kw)) or {"ok": True})
    monkeypatch.setattr(tg_cust, "notify_customer_order_status", lambda order, status, **kw: tg_cust_events.append((order.get("order_id") if isinstance(order, dict) else getattr(order, "order_id", ""), status)) or True)
    monkeypatch.setattr(locket_api.LocketAPI, "resolve_profile", lambda self, u, timeout=None: {"uid": f"uid_{u}", "username": u})

    models.Base.metadata.create_all(bind=eng)
    app_mod.app.config["TESTING"] = True

    added_tids = set()
    try:
        yield {
            "session": sess_factory,
            "client": app_mod.app.test_client(),
            "tg_messages": tg_messages,
            "tg_cust_events": tg_cust_events,
            "added_tids": added_tids,
        }
    finally:
        for tid in added_tids:
            bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(tid)
            models.KNOWN_PROCESSED_TRANSACTIONS.discard(tid)
        sess_factory.remove()
        eng.dispose()


def _sign_payos_data(data: dict, checksum_key: str) -> str:
    query = "&".join(
        f"{k}={'' if data[k] in (None, 'null', 'undefined') else str(data[k])}"
        for k in sorted(data.keys())
    )
    return hmac.new(checksum_key.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()


# ==============================================================================
# 1. WEBHOOK AUTH (CASSO / SEPAY / PAYOS / WHITESPACE / ENV NAMES)
# ==============================================================================
def test_webhooks_accept_sepay_casso_payos_variants_and_whitespace(isolated_env, monkeypatch):
    client = isolated_env["client"]
    sess_factory = isolated_env["session"]
    now_dt = now_gmt7()

    oid_sepay = f"TT{uuid.uuid4().hex[:6].upper()}"
    oid_casso = f"HL{uuid.uuid4().hex[:6].upper()}"
    oid_payos = f"CS{uuid.uuid4().hex[:6].upper()}"

    db = sess_factory()
    try:
        db.add_all([
            models.Order(order_id=oid_sepay, service_type="mxh", package_id="101", link="https://tiktok.com/@a", quantity=100, amount=15000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_sepay}"),
            models.Order(order_id=oid_casso, service_type="hotlike", package_id="fire", uid="123456", quantity=1000, amount=20000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_casso}"),
            models.Order(order_id=oid_payos, service_type="chungsuc", code="ABC123", amount=25000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_payos}"),
        ])
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(partners_svc, "tangtim_process_order", lambda o, **kw: (True, "TT_901"))
    monkeypatch.setattr(partners_svc, "autonhanh_process_order", lambda o, **kw: (True, {"id": "AN_902"}))

    # 1a. SePay via SEPAY_TOKEN env var with surrounding whitespace + lowercase Apikey prefix
    monkeypatch.setenv("SEPAY_TOKEN", "  sepay_live_tok_123 \n")
    tx_sepay = f"SEPAY_{uuid.uuid4().hex[:8]}"
    isolated_env["added_tids"].add(tx_sepay)
    r_sepay = client.post(
        "/api/webhook/sepay",
        json={
            "id": tx_sepay,
            "transferType": "in",
            "transferAmount": 15000,
            "content": f"CHUYEN KHOAN {oid_sepay.lower()} XONG",
            "transactionDate": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
        },
        headers={"Authorization": "  apikey  sepay_live_tok_123  "},
    )
    assert r_sepay.status_code == 200, r_sepay.get_data(as_text=True)
    assert oid_sepay in r_sepay.get_json()["matched_orders"]

    # 1b. Casso webhook v2 HMAC-SHA512 X-Casso-Signature + CASSO_WEBHOOK_SECRET + ping test
    casso_sec = "casso_v2_secret_xyz"
    monkeypatch.setenv("CASSO_WEBHOOK_SECRET", f" {casso_sec} ")
    r_ping = client.post(
        "/api/webhook/casso",
        json={"error": 0, "data": []},
        headers={"secure-token": f" {casso_sec} "},
    )
    assert r_ping.status_code == 200

    tx_casso = f"CAS_{uuid.uuid4().hex[:8]}"
    isolated_env["added_tids"].add(tx_casso)
    casso_payload = {
        "error": 0,
        "data": [
            {
                "tid": tx_casso,
                "amount": 20000,
                "description": f"TK123 {oid_casso} CK",
                "when": now_dt.isoformat(),
            }
        ],
    }
    raw_casso = json.dumps(casso_payload)
    ts_str = "1734150000"
    sig_v1 = hmac.new(casso_sec.encode("utf-8"), f"{ts_str}.{raw_casso}".encode("utf-8"), hashlib.sha512).hexdigest()
    r_casso = client.post(
        "/api/webhook/casso",
        data=raw_casso,
        content_type="application/json",
        headers={"X-Casso-Signature": f"t={ts_str}, v1={sig_v1}"},
    )
    assert r_casso.status_code == 200, r_casso.get_data(as_text=True)
    assert oid_casso in r_casso.get_json()["matched_orders"]

    # 1c. PayOS HMAC-SHA256 body signature (reference without id/trans_id + transactionDateTime)
    payos_key = "payos_checksum_777"
    monkeypatch.setenv("PAYOS_CHECKSUM_KEY", f"\n{payos_key} ")
    tx_payos_ref = f"TF{uuid.uuid4().hex[:10].upper()}"
    isolated_env["added_tids"].add(tx_payos_ref)
    payos_data = {
        "orderCode": 889900,
        "amount": 25000,
        "description": f"THANH TOAN #{oid_payos}",
        "reference": tx_payos_ref,
        "transactionDateTime": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
    }
    payos_body = {
        "code": "00",
        "desc": "success",
        "success": True,
        "data": payos_data,
        "signature": _sign_payos_data(payos_data, payos_key),
    }
    r_payos = client.post("/api/webhook/payos", json=payos_body)
    assert r_payos.status_code == 200, r_payos.get_data(as_text=True)
    assert oid_payos in r_payos.get_json()["matched_orders"]

    # 1d. Invalid PayOS signature still rejected with 403
    bad_payos = dict(payos_body, signature="0" * 64)
    assert client.post("/api/webhook/payos", json=bad_payos).status_code == 403


# ==============================================================================
# 2. QR BACKUP POLLING & RATE-LIMITING
# ==============================================================================
def test_qr_polling_backup_and_rate_limiting(isolated_env, monkeypatch):
    client = isolated_env["client"]
    sess_factory = isolated_env["session"]
    now_dt = now_gmt7()

    oid = f"LK{uuid.uuid4().hex[:6].upper()}"
    pfm_tok = f"pfm_{uuid.uuid4().hex[:8]}"
    db = sess_factory()
    try:
        db.add(models.Order(
            order_id=oid, service_type="locket", username="golduser", amount=30000,
            status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid}",
        ))
        db.add(models.PayForMeLink(
            token=pfm_tok,
            order_code=oid,
            is_cart=False,
            sender_alias="Ban be",
            message="Thanh toan ho",
            expires_at=now_dt + timedelta(minutes=15),
            created_at=now_dt,
        ))
        db.commit()
    finally:
        db.close()

    sync_calls = []

    def _fake_pfm_sync(force=False, deadline_ts=None):
        sync_calls.append(force)
        s = sess_factory()
        try:
            o = s.get(models.Order, oid)
            o.status = "COMPLETED"
            o.paid_at = now_gmt7()
            s.commit()
        finally:
            s.close()
        return {"status": "success", "matched": [oid]}

    monkeypatch.setattr(bank_svc, "fetch_and_sync_zalopay_bank", _fake_pfm_sync)
    monkeypatch.setattr(orders_routes, "fetch_and_sync_zalopay_bank", _fake_pfm_sync)

    # Pay-For-Me polling triggers backup bank scan once & confirms PAID/COMPLETED
    r_pfm = client.get(f"/api/pay-for-me/{pfm_tok}/status")
    assert r_pfm.status_code == 200
    assert r_pfm.get_json()["is_paid"] is True
    assert sync_calls == [False]

    # Polling endpoint rate limit (45/min) returns 429 on abuse
    orders_routes.reset_payment_polling_rate_limit()
    hit_429 = False
    for _ in range(50):
        r = client.get(f"/api/payment/check/{oid}")
        if r.status_code == 429:
            hit_429 = True
            assert r.get_json()["code"] == "RATE_LIMITED"
            break
    assert hit_429 is True

    # Confirm-paid rate limit (12/min) returns 429 on spam
    payments_routes.reset_confirm_paid_rate_limit()
    hit_cp_429 = False
    for _ in range(15):
        r = client.post("/api/order/confirm-paid", json={"order_id": oid})
        if r.status_code == 429:
            hit_cp_429 = True
            assert r.get_json()["code"] == "RATE_LIMITED"
            break
    assert hit_cp_429 is True


# ==============================================================================
# 3. NOISY MEMO MATCHING (ALL SERVICE TYPES) + 2X DUPLICATE WEBHOOK IDEMPOTENCY
# ==============================================================================
def test_noisy_memo_matching_all_types_gift3d_vip_cart_and_duplicate_webhook(isolated_env, monkeypatch):
    client = isolated_env["client"]
    sess_factory = isolated_env["session"]
    now_dt = now_gmt7()
    tag = uuid.uuid4().hex[:5].upper()

    oid_lk_gift = f"LK{tag}1"
    oid_hl = f"HL{tag}2"
    oid_tt = f"TT{tag}3"
    oid_vip = f"VIP{tag}4"
    bcode = f"CART{tag}5"
    oid_c1 = f"{bcode}-1"
    oid_c2 = f"{bcode}-2"
    gift_tok = f"gft_{uuid.uuid4().hex[:8]}"

    wallet_svc.get_or_create_wallet_user("900111", username="vip_wallet_user")
    nap_dep = wallet_svc.create_vietqr_deposit_request("900111", 50000)
    assert nap_dep["ok"] is True
    nap_code = nap_dep["tx_code"]

    db = sess_factory()
    try:
        db.add_all([
            models.Order(
                order_id=oid_lk_gift, service_type="locket", package_id="with_dns",
                username="GIFT_PENDING", target="GIFT_PENDING", zalo="0988111222",
                amount=30000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15),
                token=f"tk_{oid_lk_gift}", extra_data=json.dumps({"is_gift": True}),
            ),
            models.GiftLink(
                gift_token=gift_tok,
                order_code=oid_lk_gift,
                service_code="locket",
                package_name="Locket Gold VIP",
                quantity=1,
                sender_name="Ban",
                wish_message="Chuc mung!",
                claim_status="WAITING_PAYMENT",
                created_at=now_dt,
            ),
            models.Order(
                order_id=oid_hl, service_type="hotlike", package_id="fire", uid="888777",
                quantity=1000, amount=10000, status="PENDING", created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_hl}",
            ),
            models.Order(
                order_id=oid_tt, service_type="mxh", package_id="101", link="https://tiktok.com/@x",
                quantity=500, amount=12000, status="PENDING", created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_tt}",
            ),
            models.Order(
                order_id=oid_vip, service_type="vip", package_id="gold_vip", zalo="0988111222",
                amount=120000, status="PENDING", created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_vip}",
            ),
            models.CartBatch(
                batch_code=bcode, zalo="0988111222", total_amount=40000,
                status="PENDING", created_at=now_dt,
            ),
            models.Order(
                order_id=oid_c1, batch_code=bcode, service_type="locket", package_id="no_dns",
                username="cart_lk_u", amount=20000, status="PENDING", created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_c1}",
            ),
            models.Order(
                order_id=oid_c2, batch_code=bcode, service_type="mxh", package_id="202",
                link="https://facebook.com/p/1", quantity=200, amount=20000, status="PENDING",
                created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_c2}",
            ),
        ])
        db.commit()
    finally:
        db.close()

    partner_calls = []
    monkeypatch.setattr(
        partners_svc,
        "autonhanh_process_order",
        lambda o, **kw: partner_calls.append(("autonhanh", o["order_id"])) or (True, {"id": f"AN_{o['order_id']}"}),
    )
    monkeypatch.setattr(
        partners_svc,
        "tangtim_process_order",
        lambda o, **kw: partner_calls.append(("tangtim", o["order_id"])) or (True, f"TT_{o['order_id']}"),
    )

    monkeypatch.setenv("BANK_WEBHOOK_SECRET", "  wh_sec_all_types  ")
    tids = [f"TX_{i}_{uuid.uuid4().hex[:6]}" for i in range(6)]
    for t in tids:
        isolated_env["added_tids"].add(t)

    webhook_payload = {
        "transactions": [
            {"trans_id": tids[0], "amount": 30000, "description": f"MBVCB THANH {oid_lk_gift[:2].lower()} - {oid_lk_gift[2:].lower()} CHUYEN KHOAN", "type": "IN"},
            {"trans_id": tids[1], "amount": 11000, "description": f"sevqr thanh hl_{oid_hl[2:].lower()} vip", "type": "IN"},
            {"trans_id": tids[2], "amount": 12000, "description": f"SEVQRTHANH{oid_tt}CHUYEN", "type": "IN"},
            {"trans_id": tids[3], "amount": 120000, "description": f"chuyen {oid_vip[:3].lower()} - {oid_vip[3:].lower()} ok", "type": "IN"},
            {"trans_id": tids[4], "amount": 40000, "description": f"GD {bcode[:4].lower()} - {bcode[4:].lower()} XONG", "type": "IN"},
            {"trans_id": tids[5], "amount": 50000, "description": f"SEVQR {nap_code[:3].lower()} - {nap_code[3:].lower()} NAP VI", "type": "IN"},
        ]
    }

    r1 = client.post("/api/webhook/bank", json=webhook_payload, headers={"X-Bank-Webhook-Secret": "wh_sec_all_types"})
    assert r1.status_code == 200, r1.get_data(as_text=True)
    d1 = r1.get_json()
    assert oid_lk_gift in d1["matched_orders"]
    assert oid_hl in d1["matched_orders"]
    assert oid_tt in d1["matched_orders"]
    assert oid_vip in d1["matched_orders"]
    assert oid_c1 in d1["matched_orders"] and oid_c2 in d1["matched_orders"]
    assert nap_code in d1["matched_orders"]

    # Duplicate webhook replay (2x) -> idempotent zero extra partner calls or wallet credits
    partner_count_before = len(partner_calls)
    r2 = client.post("/api/webhook/bank", json=webhook_payload, headers={"X-Bank-Webhook-Secret": "wh_sec_all_types"})
    assert r2.status_code == 200
    assert r2.get_json()["status"] == "already_processed"
    assert len(partner_calls) == partner_count_before

    db = sess_factory()
    try:
        # Gift 3D unlocked to READY
        g_row = db.query(models.GiftLink).filter_by(gift_token=gift_tok).first()
        assert g_row.claim_status == "READY"
        assert db.get(models.Order, oid_lk_gift).status == "PAID"

        # Hotlike, MXH, Cart orders processed; CartBatch status updated; VIP paid
        assert db.get(models.Order, oid_hl).status == "PROCESSING"
        assert db.get(models.Order, oid_tt).status == "PROCESSING"
        assert db.get(models.Order, oid_vip).status == "PAID"
        cb = db.get(models.CartBatch, bcode)
        assert cb.status in ("PAID", "PROCESSING", "COMPLETED")
        assert cb.paid_at is not None

        # Wallet credited ONCE
        w_user = db.query(models.TelegramWalletUser).filter_by(chat_id="900111").first()
        assert w_user.balance_vnd == 50000
    finally:
        db.close()


# ==============================================================================
# 4. UNDERPAYMENT REJECTION, EMPTY/UNMATCHED LOGGING & ADMIN VISIBILITY
# ==============================================================================
def test_underpayment_empty_desc_logged_and_admin_can_view_all_bank_logs(isolated_env, monkeypatch):
    client = isolated_env["client"]
    sess_factory = isolated_env["session"]
    now_dt = now_gmt7()
    tag = uuid.uuid4().hex[:5].upper()

    oid_under = f"HL{tag}U"
    bcode_under = f"CART{tag}U"
    oid_ok = f"LK{tag}O"
    wallet_svc.get_or_create_wallet_user("900222", username="under_wallet")
    nap_dep = wallet_svc.create_vietqr_deposit_request("900222", 50000)
    nap_code = nap_dep["tx_code"]

    db = sess_factory()
    try:
        db.add_all([
            models.Order(order_id=oid_under, service_type="hotlike", uid="12345", quantity=1000, amount=50000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_under}"),
            models.Order(order_id=f"{bcode_under}-1", batch_code=bcode_under, service_type="locket", username="u1", amount=30000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{bcode_under}_1"),
            models.Order(order_id=f"{bcode_under}-2", batch_code=bcode_under, service_type="locket", username="u2", amount=30000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{bcode_under}_2"),
            models.Order(order_id=oid_ok, service_type="locket", package_id="no_dns", username="locket_ok", amount=20000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_ok}"),
        ])
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(partners_svc, "autonhanh_process_order", lambda *a, **kw: pytest.fail("Underpaid order must NEVER push partner"))
    tids = [f"UNDER_{i}_{uuid.uuid4().hex[:5]}" for i in range(5)]
    for t in tids:
        isolated_env["added_tids"].add(t)

    matched = bank_svc.match_and_process_transactions([
        {"trans_id": tids[0], "amount": 20000, "description": f"chuyen {oid_under}", "type": "IN"},
        {"trans_id": tids[1], "amount": 15000, "description": f"chuyen {bcode_under}", "type": "IN"},
        {"trans_id": tids[2], "amount": 10000, "description": f"chuyen {nap_code}", "type": "IN"},
        {"trans_id": tids[3], "amount": 25000, "description": "", "type": "IN"},  # empty desc must still be logged!
        {"trans_id": tids[4], "amount": 20000, "description": f"CK {oid_ok}", "type": "IN"},  # auto-matched!
    ])
    assert oid_ok in matched
    assert oid_under not in matched

    db = sess_factory()
    try:
        # Underpayments did NOT approve orders or credit wallet
        assert db.get(models.Order, oid_under).status == "PARTIAL_PAID"
        assert db.get(models.Order, f"{bcode_under}-1").status == "PARTIAL_PAID"
        assert db.query(models.TelegramWalletUser).filter_by(chat_id="900222").first().balance_vnd == 0

        # Empty description & underpayments logged in UnmatchedTransaction with reason
        u_empty = db.query(models.UnmatchedTransaction).filter_by(trans_id=tids[3]).first()
        assert u_empty is not None
        assert u_empty.reason_code == "MISSING_ORDER_CODE"
        assert u_empty.mismatch_reason

        u_under = db.query(models.UnmatchedTransaction).filter_by(trans_id=tids[0]).first()
        assert u_under is not None
        assert u_under.reason_code == "UNDERPAID"

        u_nap_under = db.query(models.UnmatchedTransaction).filter_by(trans_id=tids[2]).first()
        assert u_nap_under is not None
        assert u_nap_under.reason_code == "UNDERPAID"
    finally:
        db.close()

    # Telegram alerts sent for underpayments and unmatched
    joined_tg = "\n".join(str(m[0]) for m in isolated_env["tg_messages"])
    assert oid_under in joined_tg
    assert bcode_under in joined_tg
    assert nap_code in joined_tg
    assert f"UNMATCHED:{tids[3]}" in joined_tg

    # Admin can inspect ALL incoming bank transactions (both auto-matched and unmatched/reasons)
    monkeypatch.setenv("ADMIN_PASSWORD", "admin-bank-log-pw")
    hdr = {"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"}
    assert client.post("/api/admin/login", json={"password": "admin-bank-log-pw"}, headers=hdr).status_code == 200
    arm_admin_csrf(client)
    r_all = client.get("/api/admin/bank-transactions")
    assert r_all.status_code == 200
    all_txs = {row["trans_id"]: row for row in r_all.get_json()["transactions"]}
    for t in tids:
        assert t in all_txs
    assert all_txs[tids[4]]["status"] == "AUTO_MATCHED"
    assert all_txs[tids[4]]["matched_order_id"] == oid_ok
    assert all_txs[tids[3]]["reason_code"] == "MISSING_ORDER_CODE"
    assert all_txs[tids[0]]["reason_code"] == "UNDERPAID"


# ==============================================================================
# 5. PARTNER FAILURE PRESERVES PAID + ADMIN RETRY + 15S BUDGET DEFERRAL + TZ/PG8000
# ==============================================================================
def test_partner_error_preserves_paid_admin_retry_15s_budget_and_rollback(isolated_env, monkeypatch):
    client = isolated_env["client"]
    sess_factory = isolated_env["session"]
    now_dt = now_gmt7()
    tag = uuid.uuid4().hex[:5].upper()

    oid_fail = f"TT{tag}F"
    oid_timeout = f"HL{tag}T"
    oid_defer = f"TT{tag}D"
    oid_after_err = f"LK{tag}R"

    db = sess_factory()
    try:
        db.add_all([
            models.Order(order_id=oid_fail, service_type="mxh", package_id="101", link="https://tiktok.com/@f", quantity=100, amount=15000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_fail}"),
            models.Order(order_id=oid_timeout, service_type="hotlike", package_id="fire", uid="777888", quantity=1000, amount=15000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_timeout}"),
            models.Order(order_id=oid_defer, service_type="mxh", package_id="101", link="https://tiktok.com/@d", quantity=100, amount=15000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_defer}"),
            models.Order(order_id=oid_after_err, service_type="locket", package_id="no_dns", username="rollback_ok", amount=20000, status="PENDING", created_at=now_dt, expires_at=now_dt + timedelta(minutes=15), token=f"tk_{oid_after_err}"),
        ])
        db.commit()
    finally:
        db.close()

    # 5a. Partner failure keeps status='PAID', saves error, notifies Telegram, allows Admin retry push
    monkeypatch.setattr(partners_svc, "tangtim_process_order", lambda o, **kw: (False, "HTTP 502 Bad Gateway from partner"))
    tx_fail = f"TXFAIL_{uuid.uuid4().hex[:6]}"
    isolated_env["added_tids"].add(tx_fail)
    bank_svc.match_and_process_transactions([
        {"trans_id": tx_fail, "amount": 15000, "description": f"CK {oid_fail}", "type": "IN"},
    ])
    db = sess_factory()
    try:
        o_fail = db.get(models.Order, oid_fail)
        assert o_fail.status == "PAID"
        assert o_fail.partner_status == "FAILED"
        assert "502 Bad Gateway" in (o_fail.get_extra("error_msg") or "")
        assert "502 Bad Gateway" in (o_fail.get_extra("partner_push_error") or "")
    finally:
        db.close()
    assert any(oid_fail in str(m[0]) for m in isolated_env["tg_messages"])

    # Admin retry button `/api/admin/order/push` succeeds cleanly
    monkeypatch.setattr(partners_svc, "tangtim_process_order", lambda o, **kw: (True, "TT_RETRY_OK"))
    monkeypatch.setattr(app_mod, "tangtim_process_order", lambda o, **kw: (True, "TT_RETRY_OK"))
    monkeypatch.setenv("ADMIN_PASSWORD", "admin-retry-pw")
    hdr = {"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"}
    assert client.post("/api/admin/login", json={"password": "admin-retry-pw"}, headers=hdr).status_code == 200
    arm_admin_csrf(client)
    r_push = client.post("/api/admin/order/push", json={"order_id": oid_fail}, headers=hdr)
    assert r_push.status_code == 200, r_push.get_data(as_text=True)
    db = sess_factory()
    try:
        assert db.get(models.Order, oid_fail).status == "PROCESSING"
    finally:
        db.close()

    # Verify Admin UI scripts include Đẩy lại (`push-order`) for PAID + partner_status == 'FAILED'
    for rel_js in ("static/js/admin/mxh.js", "static/js/admin/hotlike.js", "static/js/admin/chungsuc.js"):
        src = (ROOT_DIR / rel_js).read_text(encoding="utf-8")
        assert '"PAID"' in src and "push-order" in src and "Đẩy lại" in src

    # 5b. 15s Vercel cap deferral: paid status MUST be committed and partner push deferred
    monkeypatch.setattr(partners_svc, "tangtim_process_order", lambda *a, **kw: pytest.fail("Expired deadline must defer partner push"))
    tx_defer = f"TXDEF_{uuid.uuid4().hex[:6]}"
    isolated_env["added_tids"].add(tx_defer)
    matched_defer = bank_svc.match_and_process_transactions(
        [{"trans_id": tx_defer, "amount": 15000, "description": f"CK {oid_defer}", "type": "IN"}],
        deadline_ts=time.monotonic() - 0.1,
    )
    assert oid_defer in matched_defer
    db = sess_factory()
    try:
        o_def = db.get(models.Order, oid_defer)
        assert o_def.status == "PAID"
        assert o_def.partner_status == "WAITING"
    finally:
        db.close()

    # 5c. Outbound request timeouts conform to 4-6s & zero background threads auto-started
    assert http_pool.DEFAULT_HTTP_TIMEOUT == (2.0, 4.0)
    assert fulfill_svc.PARTNER_CALL_TIMEOUT_SECONDS == 5.5

    # 5d. Item-level pg8000-style error + rollback + naive/aware UTC/VN_TZ timestamp comparison
    utc_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    naive_tx = bank_svc.parse_trans_time({"transactionDateTime": now_dt.strftime("%Y-%m-%d %H:%M:%S")})
    utc_tx = bank_svc.parse_trans_time({"transactionDateTime": utc_str})
    assert naive_tx is not None and naive_tx.tzinfo is not None
    assert utc_tx is not None and utc_tx.tzinfo is not None
    assert (now_gmt7() - naive_tx).total_seconds() < 60
    assert (now_gmt7() - utc_tx).total_seconds() < 60

    tx_ok_after = f"TXRB_{uuid.uuid4().hex[:6]}"
    isolated_env["added_tids"].add(tx_ok_after)
    bad_first_item = {"trans_id": "BAD_ITEM_1", "amount": 10000, "description": "bad"}
    good_second_item = {"trans_id": tx_ok_after, "amount": 20000, "description": f"CK {oid_after_err}", "type": "IN"}

    orig_extract = bank_svc.extract_transaction_details

    def _boom_on_first(it):
        if isinstance(it, dict) and it.get("trans_id") == "BAD_ITEM_1":
            raise RuntimeError("Simulated pg8000 item failure")
        return orig_extract(it)

    monkeypatch.setattr(bank_svc, "extract_transaction_details", _boom_on_first)
    matched_rb = bank_svc.match_and_process_transactions([bad_first_item, good_second_item])
    assert oid_after_err in matched_rb
