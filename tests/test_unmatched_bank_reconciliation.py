"""
Phase 16 — Comprehensive Regression & Concurrency Suite for:
1. ZaloPay / Bank Transaction Classifier (`INTERNAL_SWEEP`, `OUTGOING_TRANSFER`,
   `INCOMING_CUSTOMER_PAYMENT`) + Double-Gate blocking (`extract_transaction_details`
   & `match_and_process_transactions`) + `purge_noise_unmatched_transactions()`.
2. Live 15s Reconciliation Queue API (`GET /api/admin/unmatched-transactions?live_scan=1`,
   12s cooldown, status counts, `last_bank_scan_at`, `server_time`, `candidate_orders`
   for both single orders and `CART...` batches).
3. Manual Reconciliation Core (`POST /api/admin/match-transaction` &
   `/api/admin/unmatched-transactions/<trans_id>/match`): single `#ORDER`, `#CART...`,
   `409 AMOUNT_SHORTFALL`, `force_partial` (non-downgrade), `force_override`, `409 ALREADY_MATCHED`.
4. 1-Tap Voucher Conversion (`/to-voucher`) + 5x Concurrent Race Protection (`1x 200` + `4x 409`).
5. Quick Actions (`ignore` -> `unignore` -> `delete`, `409` on `MATCHED`, `cleanup-noise`).
6. Auth (401) & CSRF (403) protection across all new reconciliation endpoints + `to_dict()` contract.
7. Packaging & `.gitignore` verification (`services/link_doctor.py` standalone import & git tracking).

All tests run against an isolated temporary SQLite database in `tmp_path` so
production `dth_services.db` and `config.json` are never touched (0 ResourceWarnings).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import importlib
import json
from pathlib import Path
import py_compile
import subprocess
import sys

import pytest
from admin_helpers import arm_admin_csrf
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_module  # noqa: E402
import models  # noqa: E402
import services.bank as bank_svc  # noqa: E402
import services.fulfillment as fulfill_svc  # noqa: E402
import services.partners as partners_svc  # noqa: E402
import services.telegram_bot as tg_svc  # noqa: E402


ADMIN_HDR = {
    "Origin": "http://localhost",
    "X-Requested-With": "XMLHttpRequest",
}


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    """Provide an isolated WAL SQLite DB + authenticated Flask admin client."""
    db_file = tmp_path / "phase16_reconciliation.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    temp_engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(temp_engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    temp_session_local = scoped_session(
        sessionmaker(autocommit=False, autoflush=False, bind=temp_engine)
    )

    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session_local)
    models.Base.metadata.create_all(bind=temp_engine)

    # Isolate bank in-memory state across tests
    monkeypatch.setattr(bank_svc, "KNOWN_PROCESSED_TRANSACTIONS", set())
    monkeypatch.setattr(bank_svc, "_last_bank_fetch", 0.0)
    monkeypatch.setattr(bank_svc, "_rate_limit_until", 0.0)
    monkeypatch.setenv("ADMIN_PASSWORD", "phase16-qa-admin-pw")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")

    app_module.app.config["TESTING"] = True

    def _make_admin_client():
        c = app_module.app.test_client()
        resp = c.post(
            "/api/admin/login",
            json={"password": "phase16-qa-admin-pw"},
            headers=ADMIN_HDR,
        )
        assert resp.status_code == 200, f"Admin login failed: {resp.get_data(as_text=True)}"
        arm_admin_csrf(c)
        return c

    client = _make_admin_client()
    try:
        yield {
            "client": client,
            "make_admin_client": _make_admin_client,
            "session_factory": temp_session_local,
            "engine": temp_engine,
            "db_file": db_file,
        }
    finally:
        temp_session_local.remove()
        temp_engine.dispose()


def _seed_order(
    db,
    order_id: str,
    amount: int,
    *,
    service_type: str = "hotlike",
    status: str = "PENDING",
    zalo: str = "0912345678",
    target: str = "1234567890",
    batch_code: str | None = None,
    created_at=None,
    extra_data: dict | None = None,
):
    now = created_at or models.now_gmt7()
    o = models.Order(
        order_id=order_id,
        token=f"tok_{order_id.lower()}",
        service_type=service_type,
        package_name=f"Gói {order_id}",
        target=target,
        zalo=zalo,
        amount=amount,
        cost_amount=max(0, amount // 2),
        status=status,
        batch_code=batch_code,
        created_at=now,
        extra_data=json.dumps(extra_data or {}),
    )
    db.add(o)
    return o


def _seed_unmatched(
    db,
    trans_id: str,
    amount: int,
    description: str,
    *,
    status: str = "PENDING",
    matched_order_id: str | None = None,
    trans_time=None,
    bank_name: str = "BVBank - ZaloPay",
):
    row = models.UnmatchedTransaction(
        trans_id=trans_id,
        amount=amount,
        description=description,
        bank_name=bank_name,
        status=status,
        matched_order_id=matched_order_id,
        trans_time=trans_time or models.now_gmt7(),
    )
    db.add(row)
    return row


# ==============================================================================
# 1. INTERNAL_SWEEP CLASSIFIER + DOUBLE-GATE + PURGE NOISE
# ==============================================================================
@pytest.mark.parametrize(
    "tid,amount,desc",
    [
        ("ZP_SWEEP_4K", 4000, "Nhận tiền tự động vào Số dư sinh lời Số dư..."),
        ("ZP_SWEEP_6K", 6000, "Nhận tiền tự động vào Số dư sinh lời Số dư khả dụng"),
        ("ZP_SWEEP_RUT", 10000, "Rút tiền từ Số dư sinh lời"),
        ("ZP_SWEEP_NAP", 20000, "Nạp tiền vào Số dư sinh lời"),
        ("ZP_SWEEP_LOI", 1500, "Tiền lời từ Số dư sinh lời"),
        ("ZP_SWEEP_TUI", 5000, "Túi Thần Tài tự động sinh lời hàng ngày"),
    ],
)
def test_internal_sweep_each_sample_classified_and_zeroed(tid, amount, desc):
    assert bank_svc.classify_bank_transaction({}, desc) == "INTERNAL_SWEEP"
    tx_obj = {"trans_id": tid, "amount": amount, "description": desc}
    assert bank_svc.classify_bank_transaction(tx_obj) == "INTERNAL_SWEEP"
    _ext_tid, ext_amt, _ext_desc = bank_svc.extract_transaction_details(tx_obj)
    assert ext_amt == 0, f"extract_transaction_details must return amount=0 for {desc}"


def test_internal_sweep_blocked_in_match_and_purged_safely(isolated_env, monkeypatch):
    tg_calls = []
    monkeypatch.setattr(tg_svc, "send_telegram_msg", lambda *a, **kw: tg_calls.append((a, kw)) or True)
    monkeypatch.setattr(tg_svc, "notify_payment_success", lambda *a, **kw: tg_calls.append((a, kw)) or True)
    monkeypatch.setattr(bank_svc, "notify_payment_success", lambda *a, **kw: tg_calls.append((a, kw)) or True)

    db = isolated_env["session_factory"]()
    try:
        _seed_order(db, "HL4K01", 4000, status="PENDING")
        _seed_order(db, "HL6K01", 6000, status="PENDING")
        db.commit()
    finally:
        db.close()

    raw_batch = [
        {"trans_id": "ZP_SWEEP_4K", "amount": 4000, "description": "Nhận tiền tự động vào Số dư sinh lời Số dư... HL4K01"},
        {"trans_id": "ZP_SWEEP_6K", "amount": 6000, "description": "Nhận tiền tự động vào Số dư sinh lời Số dư... HL6K01"},
        {"trans_id": "ZP_SWEEP_RUT", "amount": 10000, "description": "Rút tiền từ Số dư sinh lời"},
        {"trans_id": "ZP_SWEEP_NAP", "amount": 20000, "description": "Nạp tiền vào Số dư sinh lời"},
        {"trans_id": "ZP_SWEEP_LOI", "amount": 1500, "description": "Tiền lời từ Số dư sinh lời"},
        {"trans_id": "ZP_SWEEP_TUI", "amount": 5000, "description": "Túi Thần Tài"},
    ]
    matched = bank_svc.match_and_process_transactions(raw_batch)
    assert matched == []
    assert tg_calls == []

    db = isolated_env["session_factory"]()
    try:
        assert db.query(models.UnmatchedTransaction).count() == 0
        assert db.query(models.Order).filter_by(order_id="HL4K01").first().status == "PENDING"
        assert db.query(models.Order).filter_by(order_id="HL6K01").first().status == "PENDING"

        # Seed legacy noise rows + 1 MATCHED sweep row + 1 genuine customer row -> purge_noise
        _seed_unmatched(db, "OLD_SWEEP_4K", 4000, "Nhận tiền tự động vào Số dư sinh lời Số dư...", status="PENDING")
        _seed_unmatched(db, "OLD_SWEEP_6K", 6000, "Nhận tiền tự động vào Số dư sinh lời Số dư...", status="PENDING")
        _seed_unmatched(db, "OLD_SWEEP_TUI", 5000, "Túi Thần Tài tự động", status="PENDING")
        _seed_unmatched(
            db,
            "KEEP_MATCHED_SWEEP",
            6000,
            "Nhận tiền tự động vào Số dư sinh lời Số dư...",
            status="MATCHED",
            matched_order_id="HL6K01",
        )
        _seed_unmatched(
            db,
            "KEEP_CUSTOMER_6K",
            6000,
            "Nhận tiền từ TRAN BAO HAN Nhận tiền qua mã...",
            status="PENDING",
        )
        db.commit()

        stats = models.purge_noise_unmatched_transactions(db, include_ignored=False)
        assert stats["deleted"] == 3
        assert stats["internal_sweep"] == 3
        assert stats["outgoing_transfer"] == 0

        remaining_ids = {r.trans_id for r in db.query(models.UnmatchedTransaction).all()}
        assert remaining_ids == {"KEEP_MATCHED_SWEEP", "KEEP_CUSTOMER_6K"}
    finally:
        db.close()


# ==============================================================================
# 2. OUTGOING_TRANSFER CLASSIFIER + DOUBLE-GATE + PURGE NOISE
# ==============================================================================
@pytest.mark.parametrize(
    "tx_obj",
    [
        {"trans_id": "ZP_OUT_750K", "amount": 750000, "description": "Hùng dùng Zalopay chuyển tiền Chuyển tiền ..."},
        {"trans_id": "ZP_OUT_110K", "amount": 110000, "description": "Hùng dùng Zalopay chuyển tiền Chuyển tiền ..."},
        {"trans_id": "ZP_OUT_PAY", "amount": 50000, "description": "Hùng dùng ZaloPay thanh toán dịch vụ"},
        {"trans_id": "ZP_OUT_TO", "amount": 80000, "description": "Chuyển tiền đến NGUYEN VAN B"},
        {"trans_id": "ZP_OUT_WITHDRAW", "amount": 200000, "description": "Rút tiền về tài khoản Vietcombank"},
        {"trans_id": "ZP_OUT_TOPUP", "amount": 50000, "description": "Nạp tiền điện thoại 0912345678"},
        {"trans_id": "ZP_OUT_BILL", "amount": 300000, "description": "Thanh toán hóa đơn điện nước"},
        {"trans_id": "ZP_FLAG_SIGN", "amount": 6000, "sign": -1, "description": "Giao dịch ngân hàng"},
        {"trans_id": "ZP_FLAG_IO", "amount": 6000, "io": -1, "description": "Giao dịch ngân hàng"},
        {"trans_id": "ZP_FLAG_OUT", "amount": 6000, "transferType": "OUT", "description": "Giao dịch ngân hàng"},
        {"trans_id": "ZP_FLAG_DEBIT", "amount": 6000, "type": "DEBIT", "description": "Giao dịch ngân hàng"},
        {"trans_id": "ZP_FLAG_NEG", "amount": -6000, "description": "Giao dịch ngân hàng"},
    ],
    ids=lambda d: d["trans_id"],
)
def test_outgoing_transfer_each_sample_classified_and_zeroed(tx_obj):
    assert bank_svc.classify_bank_transaction(tx_obj) == "OUTGOING_TRANSFER"
    assert bank_svc.extract_transaction_details(tx_obj)[1] == 0


def test_outgoing_transfer_blocked_in_match_and_purged_safely(isolated_env, monkeypatch):
    tg_calls = []
    monkeypatch.setattr(tg_svc, "send_telegram_msg", lambda *a, **kw: tg_calls.append((a, kw)) or True)
    monkeypatch.setattr(tg_svc, "notify_payment_success", lambda *a, **kw: tg_calls.append((a, kw)) or True)
    monkeypatch.setattr(bank_svc, "notify_payment_success", lambda *a, **kw: tg_calls.append((a, kw)) or True)

    db = isolated_env["session_factory"]()
    try:
        _seed_order(db, "HL750K", 750000, status="PENDING")
        _seed_order(db, "HL6K02", 6000, status="PENDING")
        db.commit()
    finally:
        db.close()

    all_txs = [
        {"trans_id": "ZP_OUT_750K", "amount": 750000, "description": "Hùng dùng Zalopay chuyển tiền Chuyển tiền ... HL750K"},
        {"trans_id": "ZP_OUT_110K", "amount": 110000, "description": "Hùng dùng Zalopay chuyển tiền Chuyển tiền ..."},
        {"trans_id": "ZP_FLAG_SIGN", "amount": 6000, "sign": -1, "description": "HL6K02"},
        {"trans_id": "ZP_FLAG_IO", "amount": 6000, "io": -1, "description": "HL6K02"},
        {"trans_id": "ZP_FLAG_OUT", "amount": 6000, "transferType": "OUT", "description": "HL6K02"},
        {"trans_id": "ZP_FLAG_DEBIT", "amount": 6000, "type": "DEBIT", "description": "HL6K02"},
        {"trans_id": "ZP_FLAG_NEG", "amount": -6000, "description": "HL6K02"},
    ]
    matched = bank_svc.match_and_process_transactions(all_txs)
    assert matched == []
    assert tg_calls == []

    db = isolated_env["session_factory"]()
    try:
        assert db.query(models.UnmatchedTransaction).count() == 0
        assert db.query(models.Order).filter_by(order_id="HL750K").first().status == "PENDING"
        assert db.query(models.Order).filter_by(order_id="HL6K02").first().status == "PENDING"

        _seed_unmatched(db, "OLD_OUT_750K", 750000, "Hùng dùng Zalopay chuyển tiền Chuyển tiền ...", status="PENDING")
        _seed_unmatched(db, "OLD_OUT_110K", 110000, "Hùng dùng Zalopay chuyển tiền Chuyển tiền ...", status="PENDING")
        _seed_unmatched(
            db,
            "KEEP_MATCHED_OUT",
            110000,
            "Hùng dùng Zalopay chuyển tiền Chuyển tiền ...",
            status="MATCHED",
            matched_order_id="HL750K",
        )
        _seed_unmatched(
            db,
            "KEEP_REAL_HAN",
            6000,
            "Nhận tiền từ TRAN BAO HAN Nhận tiền qua mã...",
            status="PENDING",
        )
        db.commit()

        stats = models.purge_noise_unmatched_transactions(db, include_ignored=False)
        assert stats["deleted"] == 2
        assert stats["outgoing_transfer"] == 2

        remaining_ids = {r.trans_id for r in db.query(models.UnmatchedTransaction).all()}
        assert remaining_ids == {"KEEP_MATCHED_OUT", "KEEP_REAL_HAN"}
    finally:
        db.close()


# ==============================================================================
# 3. INCOMING CUSTOMER PAYMENT, LIVE_SCAN=1 (12s COOLDOWN) & CANDIDATE ORDERS
# ==============================================================================
def test_incoming_payment_live_scan_12s_cooldown_and_candidate_orders(isolated_env, monkeypatch):
    desc_han = "Nhận tiền từ TRAN BAO HAN Nhận tiền qua mã..."
    assert bank_svc.classify_bank_transaction({}, desc_han) == "INCOMING_CUSTOMER_PAYMENT"
    ext_tid, ext_amt, _ = bank_svc.extract_transaction_details(
        {"trans_id": "ZP_HAN_6K", "amount": 6000, "description": desc_han}
    )
    assert ext_tid == "ZP_HAN_6K"
    assert ext_amt == 6000

    now = models.now_gmt7()
    db = isolated_env["session_factory"]()
    try:
        _seed_unmatched(db, "ZP_HAN_6K", 6000, desc_han, status="PENDING", trans_time=now)
        _seed_unmatched(
            db,
            "ZP_NOISE_SWEEP",
            4000,
            "Nhận tiền tự động vào Số dư sinh lời Số dư...",
            status="PENDING",
            trans_time=now - timedelta(minutes=2),
        )
        _seed_unmatched(
            db,
            "ZP_DONE_PREV",
            15000,
            "Nhận tiền từ LE VAN C",
            status="MATCHED",
            matched_order_id="HLOLD1",
            trans_time=now - timedelta(minutes=10),
        )
        _seed_unmatched(
            db,
            "ZP_IGN_PREV",
            2000,
            "Nhận tiền từ PHAM D",
            status="IGNORED",
            trans_time=now - timedelta(minutes=15),
        )

        # Candidate orders: exact 6k single order, exact 6k CART batch (2x 3k), and non-exact 10k order
        _seed_order(db, "HL92A1", 6000, status="PENDING", zalo="0912000111", created_at=now - timedelta(minutes=1))
        cb = models.CartBatch(
            batch_code="CART6K01",
            total_amount=6000,
            item_count=2,
            zalo="0912000222",
            status="PENDING",
            created_at=now - timedelta(minutes=3),
        )
        db.add(cb)
        _seed_order(
            db,
            "CART6K01-1",
            3000,
            status="PENDING",
            zalo="0912000222",
            batch_code="CART6K01",
            created_at=now - timedelta(minutes=3),
        )
        _seed_order(
            db,
            "CART6K01-2",
            3000,
            status="PENDING",
            zalo="0912000222",
            batch_code="CART6K01",
            created_at=now - timedelta(minutes=3),
        )
        _seed_order(db, "HL10K9", 10000, status="PENDING", zalo="0912000333", created_at=now - timedelta(minutes=2))
        db.commit()
    finally:
        db.close()

    monkeypatch.setenv("THUEAPIBANK_ZALOPAY_TOKEN", "qa-live-scan-token")
    http_calls = []

    class _FakeResp:
        status_code = 200
        text = '{"transactions": []}'

        def json(self):
            return {"transactions": []}

    def _fake_pooled_get(url, **kwargs):
        http_calls.append(url)
        return _FakeResp()

    monkeypatch.setattr(bank_svc, "pooled_get", _fake_pooled_get)

    client = isolated_env["client"]
    r1 = client.get("/api/admin/unmatched-transactions?live_scan=1")
    assert r1.status_code == 200
    assert "no-store" in r1.headers.get("Cache-Control", "")
    d1 = r1.get_json()
    assert d1["ok"] is True
    assert d1["total_count"] == 3
    assert d1["unmatched_count"] == 1
    assert d1["matched_count"] == 1
    assert d1["ignored_count"] == 1
    assert d1["purged_noise"]["deleted"] == 1
    assert d1["last_bank_scan_at"] is not None
    assert d1["server_time"]
    assert len(http_calls) == 1

    # Immediate 2nd live_scan=1 MUST hit 12s cooldown without calling upstream again
    r2 = client.get("/api/admin/unmatched-transactions?live_scan=1")
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert len(http_calls) == 1
    assert d2["scan_result"]["status"] == "skipped"
    assert "12" in str(d2["scan_result"].get("msg", ""))

    # Verify TRAN BAO HAN row + candidate_orders contains both single HL92A1 and CART6K01
    han_rows = [t for t in d1["transactions"] if t["trans_id"] == "ZP_HAN_6K"]
    assert len(han_rows) == 1
    han = han_rows[0]
    assert han["status_group"] == "UNMATCHED"
    assert han["trans_time_iso"]
    cands = {c["order_id"]: c for c in han["candidate_orders"]}
    assert "HL92A1" in cands
    assert cands["HL92A1"]["exact_amount_match"] is True
    assert cands["HL92A1"]["is_cart"] is False
    assert "CART6K01" in cands
    assert cands["CART6K01"]["exact_amount_match"] is True
    assert cands["CART6K01"]["is_cart"] is True


# ==============================================================================
# 4. MANUAL MATCH: SINGLE ORDER (#HL92A1) & CART BATCH (#CART7788)
# ==============================================================================
def test_manual_match_single_order_with_hash_and_cart_batch(isolated_env, monkeypatch):
    fulfill_single_calls = []
    fulfill_cart_calls = []
    affiliate_calls = []
    notify_calls = []

    monkeypatch.setattr(
        partners_svc,
        "autonhanh_process_order",
        lambda order_dict, **kw: fulfill_single_calls.append(order_dict["order_id"]) or {"ok": True},
    )
    monkeypatch.setattr(
        fulfill_svc,
        "fulfill_cart_batch",
        lambda bcode, **kw: fulfill_cart_calls.append(bcode) or {"ok": True},
    )
    monkeypatch.setattr(
        bank_svc,
        "_award_affiliate_commission_safe",
        lambda _db, order_obj: affiliate_calls.append(getattr(order_obj, "order_id", str(order_obj))),
    )
    monkeypatch.setattr(
        bank_svc,
        "notify_payment_success",
        lambda *a, **kw: notify_calls.append((a, kw)) or True,
    )

    now = models.now_gmt7()
    db = isolated_env["session_factory"]()
    try:
        _seed_order(db, "HL92A1", 6000, service_type="hotlike", status="PENDING", created_at=now)
        _seed_unmatched(db, "ZP_SINGLE_1", 6000, "Nhận tiền từ TRAN BAO HAN", status="PENDING", trans_time=now)

        cb = models.CartBatch(
            batch_code="CART7788",
            total_amount=12000,
            item_count=2,
            zalo="0912888999",
            status="PENDING",
            created_at=now,
        )
        db.add(cb)
        _seed_order(db, "CART7788-1", 6000, service_type="hotlike", status="PENDING", batch_code="CART7788", created_at=now)
        _seed_order(db, "CART7788-2", 6000, service_type="hotlike", status="PENDING", batch_code="CART7788", created_at=now)
        _seed_unmatched(db, "ZP_CART_1", 12000, "Nhận tiền từ NGUYEN THI M", status="PENDING", trans_time=now)
        db.commit()
    finally:
        db.close()

    client = isolated_env["client"]
    # Single order with leading '#'
    r_single = client.post(
        "/api/admin/match-transaction",
        json={"trans_id": "ZP_SINGLE_1", "order_id": "#HL92A1"},
        headers=ADMIN_HDR,
    )
    assert r_single.status_code == 200, r_single.get_data(as_text=True)
    assert r_single.get_json()["ok"] is True
    assert "HL92A1" in fulfill_single_calls

    # Re-matching an already MATCHED tx returns 409
    r_dup = client.post(
        "/api/admin/match-transaction",
        json={"trans_id": "ZP_SINGLE_1", "order_id": "#HL92A1"},
        headers=ADMIN_HDR,
    )
    assert r_dup.status_code == 409
    assert r_dup.get_json()["code"] == "ALREADY_MATCHED"

    # Cart batch with leading '#' via RESTful alias
    r_cart = client.post(
        "/api/admin/unmatched-transactions/ZP_CART_1/match",
        json={"order_id": "#CART7788"},
        headers=ADMIN_HDR,
    )
    assert r_cart.status_code == 200, r_cart.get_data(as_text=True)
    d_cart = r_cart.get_json()
    assert d_cart["ok"] is True
    assert d_cart["is_cart_batch"] is True
    assert "CART7788" in fulfill_cart_calls
    assert set(affiliate_calls) >= {"HL92A1", "CART7788-1", "CART7788-2"}
    assert len(notify_calls) >= 2

    db = isolated_env["session_factory"]()
    try:
        o_single = db.query(models.Order).filter_by(order_id="HL92A1").first()
        assert o_single.status == "PAID"
        u_single = db.query(models.UnmatchedTransaction).filter_by(trans_id="ZP_SINGLE_1").first()
        assert u_single.status == "MATCHED"
        assert u_single.matched_order_id == "HL92A1"
        assert db.query(models.ProcessedTransaction).filter_by(transaction_id="ZP_SINGLE_1").first() is not None

        cb_after = db.query(models.CartBatch).filter_by(batch_code="CART7788").first()
        assert cb_after.status == "PAID"
        for cid in ("CART7788-1", "CART7788-2"):
            assert db.query(models.Order).filter_by(order_id=cid).first().status == "PAID"
        u_cart = db.query(models.UnmatchedTransaction).filter_by(trans_id="ZP_CART_1").first()
        assert u_cart.status == "MATCHED"
        assert u_cart.matched_order_id == "CART7788"
        assert db.query(models.ProcessedTransaction).filter_by(transaction_id="ZP_CART_1").first() is not None
    finally:
        db.close()


# ==============================================================================
# 5. AMOUNT SHORTFALL (409) -> FORCE_PARTIAL (NO DOWNGRADE) & FORCE_OVERRIDE
# ==============================================================================
def test_amount_shortfall_409_force_partial_no_downgrade_and_force_override(isolated_env, monkeypatch):
    monkeypatch.setattr(partners_svc, "autonhanh_process_order", lambda order_dict, **kw: {"ok": True})
    monkeypatch.setattr(bank_svc, "notify_payment_success", lambda *a, **kw: True)
    monkeypatch.setattr(bank_svc, "_notify_manual_partial_payment", lambda *a, **kw: True)

    now = models.now_gmt7()
    db = isolated_env["session_factory"]()
    try:
        _seed_order(db, "HL10K01", 10000, status="PENDING", created_at=now)
        _seed_order(db, "HL10K02", 10000, status="PENDING", created_at=now)
        _seed_order(db, "HLPAID01", 10000, status="PAID", created_at=now)
        _seed_unmatched(db, "ZP_SF_6K_A", 6000, "Nhận tiền từ TRAN BAO HAN", status="PENDING", trans_time=now)
        _seed_unmatched(db, "ZP_SF_4K_B", 4000, "Nhận tiền từ TRAN BAO HAN bổ sung", status="PENDING", trans_time=now)
        _seed_unmatched(db, "ZP_SF_6K_OV", 6000, "Nhận tiền từ KHACH OVERRIDE", status="PENDING", trans_time=now)
        _seed_unmatched(db, "ZP_SF_2K_NODG", 2000, "Nhận tiền từ KHACH PAID", status="PENDING", trans_time=now)
        db.commit()
    finally:
        db.close()

    client = isolated_env["client"]
    hdr = ADMIN_HDR

    # Step 1: 6,000đ into 10,000đ without flags -> 409 AMOUNT_SHORTFALL
    r409 = client.post(
        "/api/admin/unmatched-transactions/ZP_SF_6K_A/match",
        json={"order_id": "HL10K01"},
        headers=hdr,
    )
    assert r409.status_code == 409
    d409 = r409.get_json()
    assert d409["needs_confirmation"] is True
    assert d409["code"] == "AMOUNT_SHORTFALL"
    assert d409["tx_amount"] == 6000
    assert d409["required_amount"] == 10000
    assert d409["shortfall_amount"] == 4000

    # Step 2: Retry with force_partial=True -> 200 PARTIAL_PAID (cumulative 6k, remaining 4k)
    r_part = client.post(
        "/api/admin/unmatched-transactions/ZP_SF_6K_A/match",
        json={"order_id": "HL10K01", "force_partial": True},
        headers=hdr,
    )
    assert r_part.status_code == 200
    d_part = r_part.get_json()
    assert d_part["partial_paid"] is True
    assert d_part["cumulative_paid"] == 6000
    assert d_part["remaining_amount"] == 4000

    db = isolated_env["session_factory"]()
    try:
        assert db.query(models.Order).filter_by(order_id="HL10K01").first().status == "PARTIAL_PAID"
    finally:
        db.close()

    # Step 3: Second payment of remaining 4,000đ completes the order -> PAID
    r_rest = client.post(
        "/api/admin/unmatched-transactions/ZP_SF_4K_B/match",
        json={"order_id": "HL10K01"},
        headers=hdr,
    )
    assert r_rest.status_code == 200
    db = isolated_env["session_factory"]()
    try:
        assert db.query(models.Order).filter_by(order_id="HL10K01").first().status == "PAID"
    finally:
        db.close()

    # Step 4: Non-downgrade guard — force_partial=True on already PAID order must NEVER downgrade to PARTIAL_PAID
    r_nodg = client.post(
        "/api/admin/unmatched-transactions/ZP_SF_2K_NODG/match",
        json={"order_id": "HLPAID01", "force_partial": True},
        headers=hdr,
    )
    assert r_nodg.status_code == 200
    db = isolated_env["session_factory"]()
    try:
        assert db.query(models.Order).filter_by(order_id="HLPAID01").first().status == "PAID"
    finally:
        db.close()

    # Step 5: force_override=True approves 6,000đ -> 10,000đ order directly as PAID
    r_ov = client.post(
        "/api/admin/unmatched-transactions/ZP_SF_6K_OV/match",
        json={"order_id": "HL10K02", "force_override": True},
        headers=hdr,
    )
    assert r_ov.status_code == 200
    db = isolated_env["session_factory"]()
    try:
        assert db.query(models.Order).filter_by(order_id="HL10K02").first().status == "PAID"
    finally:
        db.close()


def test_cart_batch_shortfall_409_partial_accumulation_and_upgrade(isolated_env, monkeypatch):
    monkeypatch.setattr(fulfill_svc, "fulfill_cart_batch", lambda bcode, **kw: {"ok": True})
    monkeypatch.setattr(bank_svc, "notify_payment_success", lambda *a, **kw: True)
    monkeypatch.setattr(bank_svc, "_notify_manual_partial_payment", lambda *a, **kw: True)

    now = models.now_gmt7()
    db = isolated_env["session_factory"]()
    try:
        cb = models.CartBatch(
            batch_code="CART10K",
            total_amount=10000,
            item_count=2,
            zalo="0912111222",
            status="PENDING",
            created_at=now,
        )
        db.add(cb)
        _seed_order(db, "CART10K-1", 5000, status="PENDING", batch_code="CART10K", created_at=now)
        _seed_order(db, "CART10K-2", 5000, status="PENDING", batch_code="CART10K", created_at=now)
        _seed_unmatched(db, "ZP_CBSF_6K", 6000, "Nhận tiền từ TRAN BAO HAN", status="PENDING", trans_time=now)
        _seed_unmatched(db, "ZP_CBSF_4K", 4000, "Nhận tiền từ TRAN BAO HAN lần 2", status="PENDING", trans_time=now)
        db.commit()
    finally:
        db.close()

    client = isolated_env["client"]
    hdr = ADMIN_HDR

    r409 = client.post("/api/admin/unmatched-transactions/ZP_CBSF_6K/match", json={"order_id": "#CART10K"}, headers=hdr)
    assert r409.status_code == 409
    d409 = r409.get_json()
    assert d409["is_cart_batch"] is True
    assert d409["code"] == "AMOUNT_SHORTFALL"
    assert d409["shortfall_amount"] == 4000

    r_part = client.post(
        "/api/admin/unmatched-transactions/ZP_CBSF_6K/match",
        json={"order_id": "#CART10K", "force_partial": True},
        headers=hdr,
    )
    assert r_part.status_code == 200
    assert r_part.get_json()["partial_paid"] is True
    assert r_part.get_json()["remaining_amount"] == 4000

    r_done = client.post("/api/admin/unmatched-transactions/ZP_CBSF_4K/match", json={"order_id": "#CART10K"}, headers=hdr)
    assert r_done.status_code == 200
    assert r_done.get_json()["partial_paid"] is False

    db = isolated_env["session_factory"]()
    try:
        assert db.query(models.CartBatch).filter_by(batch_code="CART10K").first().status == "PAID"
        assert db.query(models.Order).filter_by(order_id="CART10K-1").first().status == "PAID"
        assert db.query(models.Order).filter_by(order_id="CART10K-2").first().status == "PAID"
    finally:
        db.close()


# ==============================================================================
# 6. CONVERT TO VOUCHER + 5x CONCURRENT RACE PROTECTION (1x 200 + 4x 409)
# ==============================================================================
def test_convert_unmatched_to_voucher_and_5x_concurrent_race(isolated_env):
    now = models.now_gmt7()
    db = isolated_env["session_factory"]()
    try:
        _seed_unmatched(db, "ZP_VCH_SINGLE", 6000, "Nhận tiền từ TRAN BAO HAN", status="PENDING", trans_time=now)
        _seed_unmatched(db, "ZP_VCH_RACE", 6000, "Nhận tiền từ TRAN BAO HAN race", status="PENDING", trans_time=now)
        db.commit()
    finally:
        db.close()

    client = isolated_env["client"]
    r_v = client.post(
        "/api/admin/unmatched-transactions/ZP_VCH_SINGLE/to-voucher",
        json={"zalo": "0912345678", "note": "Khách chuyển nhầm"},
        headers=ADMIN_HDR,
    )
    assert r_v.status_code == 200, r_v.get_data(as_text=True)
    dv = r_v.get_json()
    assert dv["ok"] is True
    vcode = dv["voucher_code"]
    assert vcode
    assert dv["amount"] == 6000

    db = isolated_env["session_factory"]()
    try:
        rv = db.query(models.RefundVoucher).filter_by(code=vcode).first()
        assert rv is not None
        assert int(rv.amount) == 6000
        assert int(rv.remaining_amount) == 6000
        assert rv.bound_target == "0912345678"

        utx = db.query(models.UnmatchedTransaction).filter_by(trans_id="ZP_VCH_SINGLE").first()
        assert utx.status == "MATCHED"
        assert utx.matched_order_id == f"VOUCHER:{vcode}"[:32]
        assert db.query(models.ProcessedTransaction).filter_by(transaction_id="ZP_VCH_SINGLE").first() is not None
    finally:
        db.close()

    # 5x concurrent race -> strictly 1x 200 + 4x 409, 0x 500, strictly 1 RefundVoucher
    clients = [isolated_env["make_admin_client"]() for _ in range(5)]

    def _fire(c):
        resp = c.post(
            "/api/admin/unmatched-transactions/ZP_VCH_RACE/to-voucher",
            json={"zalo": "0988777666"},
            headers=ADMIN_HDR,
        )
        return resp.status_code

    with ThreadPoolExecutor(max_workers=5) as ex:
        statuses = list(ex.map(_fire, clients))

    assert statuses.count(200) == 1, f"Expected exactly 1x 200, got {statuses}"
    assert statuses.count(409) == 4, f"Expected exactly 4x 409, got {statuses}"
    assert 500 not in statuses

    db = isolated_env["session_factory"]()
    try:
        vouchers_for_race = (
            db.query(models.RefundVoucher)
            .filter(models.RefundVoucher.order_code == "TX:ZP_VCH_RACE")
            .all()
        )
        assert len(vouchers_for_race) == 1
        assert int(vouchers_for_race[0].amount) == 6000
    finally:
        db.close()


# ==============================================================================
# 7. IGNORE -> UNIGNORE -> DELETE, MATCHED 409 GUARD & CLEANUP-NOISE
# ==============================================================================
def test_ignore_unignore_delete_matched_guard_and_cleanup_noise(isolated_env):
    now = models.now_gmt7()
    db = isolated_env["session_factory"]()
    try:
        _seed_unmatched(db, "ZP_LIFE_1", 6000, "Nhận tiền từ TRAN BAO HAN", status="PENDING", trans_time=now)
        _seed_unmatched(
            db,
            "ZP_MATCHED_LOCK",
            12000,
            "Nhận tiền từ KHACH LOCK",
            status="MATCHED",
            matched_order_id="HL8888",
            trans_time=now,
        )
        _seed_unmatched(
            db,
            "ZP_CLN_SWEEP",
            4000,
            "Nhận tiền tự động vào Số dư sinh lời Số dư...",
            status="PENDING",
            trans_time=now,
        )
        _seed_unmatched(
            db,
            "ZP_CLN_OUT",
            110000,
            "Hùng dùng Zalopay chuyển tiền Chuyển tiền ...",
            status="PENDING",
            trans_time=now,
        )
        _seed_unmatched(db, "ZP_CLN_IGN", 9000, "Nhận tiền từ KHACH BO QUA", status="IGNORED", trans_time=now)
        _seed_unmatched(db, "ZP_CLN_REAL", 6000, "Nhận tiền từ TRAN BAO HAN giữ lại", status="PENDING", trans_time=now)
        db.commit()
    finally:
        db.close()

    client = isolated_env["client"]
    hdr = ADMIN_HDR

    assert client.post("/api/admin/unmatched-transactions/ZP_LIFE_1/ignore", headers=hdr).status_code == 200
    assert client.post("/api/admin/unmatched-transactions/ZP_LIFE_1/unignore", headers=hdr).status_code == 200
    assert client.post("/api/admin/unmatched-transactions/ZP_LIFE_1/ignore", headers=hdr).status_code == 200
    assert client.delete("/api/admin/unmatched-transactions/ZP_LIFE_1", headers=hdr).status_code == 200
    assert client.delete("/api/admin/unmatched-transactions/ZP_LIFE_1", headers=hdr).status_code == 404

    # MATCHED 409 guards
    assert client.post("/api/admin/unmatched-transactions/ZP_MATCHED_LOCK/ignore", headers=hdr).status_code == 409
    assert client.post("/api/admin/unmatched-transactions/ZP_MATCHED_LOCK/unignore", headers=hdr).status_code == 409
    assert client.delete("/api/admin/unmatched-transactions/ZP_MATCHED_LOCK", headers=hdr).status_code == 409

    # cleanup-noise with include_ignored=False
    r_c1 = client.post(
        "/api/admin/unmatched-transactions/cleanup-noise",
        json={"include_ignored": False},
        headers=hdr,
    )
    assert r_c1.status_code == 200
    d_c1 = r_c1.get_json()
    assert d_c1["deleted_count"] == 2
    assert d_c1["internal_sweep"] == 1
    assert d_c1["outgoing_transfer"] == 1

    db = isolated_env["session_factory"]()
    try:
        ids_after_c1 = {r.trans_id for r in db.query(models.UnmatchedTransaction).all()}
        assert ids_after_c1 == {"ZP_MATCHED_LOCK", "ZP_CLN_IGN", "ZP_CLN_REAL"}
    finally:
        db.close()

    # cleanup-noise with include_ignored=True
    r_c2 = client.post(
        "/api/admin/unmatched-transactions/cleanup-noise",
        json={"include_ignored": True},
        headers=hdr,
    )
    assert r_c2.status_code == 200
    d_c2 = r_c2.get_json()
    assert d_c2["deleted_count"] == 1
    assert d_c2["ignored_deleted"] == 1

    db = isolated_env["session_factory"]()
    try:
        ids_after_c2 = {r.trans_id for r in db.query(models.UnmatchedTransaction).all()}
        assert ids_after_c2 == {"ZP_MATCHED_LOCK", "ZP_CLN_REAL"}
    finally:
        db.close()


# ==============================================================================
# 8. AUTH (401), CSRF (403) & UnmatchedTransaction.to_dict() CONTRACT
# ==============================================================================
def test_unmatched_endpoints_require_auth_and_block_cross_origin_csrf(isolated_env):
    anon = app_module.app.test_client()
    assert anon.get("/api/admin/unmatched-transactions").status_code == 401
    assert anon.post("/api/admin/unmatched-transactions/T1/match", json={"order_id": "HL1"}, headers=ADMIN_HDR).status_code == 401
    assert anon.post("/api/admin/unmatched-transactions/T1/ignore", headers=ADMIN_HDR).status_code == 401
    assert anon.post("/api/admin/unmatched-transactions/T1/unignore", headers=ADMIN_HDR).status_code == 401
    assert anon.delete("/api/admin/unmatched-transactions/T1", headers=ADMIN_HDR).status_code == 401
    assert anon.post("/api/admin/unmatched-transactions/T1/to-voucher", json={}, headers=ADMIN_HDR).status_code == 401
    assert anon.post("/api/admin/unmatched-transactions/cleanup-noise", json={}, headers=ADMIN_HDR).status_code == 401

    client = isolated_env["client"]
    evil_hdr = {"Origin": "https://evil.example.com", "X-Requested-With": "XMLHttpRequest"}
    assert client.post("/api/admin/unmatched-transactions/T1/ignore", headers=evil_hdr).status_code == 403
    assert client.post("/api/admin/unmatched-transactions/T1/to-voucher", json={}, headers=evil_hdr).status_code == 403
    assert client.post("/api/admin/unmatched-transactions/cleanup-noise", json={}, headers=evil_hdr).status_code == 403
    # Missing X-Requested-With header also blocked by CSRF guard
    assert client.post("/api/admin/unmatched-transactions/T1/ignore", headers={"Origin": "http://localhost", "X-Requested-With": "", "X-Admin-CSRF": ""}).status_code == 403


def test_unmatched_transaction_to_dict_status_group_and_iso_contract(isolated_env):
    now = models.now_gmt7()
    db = isolated_env["session_factory"]()
    try:
        r_p = _seed_unmatched(db, "TD_P", 6000, "Nhận tiền từ TRAN BAO HAN", status="PENDING", trans_time=now)
        r_m = _seed_unmatched(db, "TD_M", 6000, "Nhận tiền từ KHACH M", status="MATCHED", matched_order_id="HL1", trans_time=now)
        r_i = _seed_unmatched(db, "TD_I", 6000, "Nhận tiền từ KHACH I", status="IGNORED", trans_time=now)
        db.commit()
        dp, dm, di = r_p.to_dict(), r_m.to_dict(), r_i.to_dict()
        assert dp["status_group"] == "UNMATCHED" and dp["trans_time_iso"]
        assert dm["status_group"] == "MATCHED" and dm["matched_order_id"] == "HL1"
        assert di["status_group"] == "IGNORED" and di["trans_time_iso"]
    finally:
        db.close()


# ==============================================================================
# 9. PACKAGING & .gitignore CONTRACT (services/link_doctor.py TRACKED)
# ==============================================================================
def test_link_doctor_standalone_import_and_gitignore_rules():
    ld_path = ROOT_DIR / "services" / "link_doctor.py"
    assert ld_path.is_file(), "services/link_doctor.py must exist"
    py_compile.compile(str(ld_path), doraise=True)

    mod = importlib.import_module("services.link_doctor")
    assert hasattr(mod, "extract_clean_url")
    assert hasattr(mod, "extract_object_id")
    assert hasattr(mod, "analyze_link")
    cleaned = mod.extract_clean_url("  https://www.tiktok.com/@dthservices/video/7123456789012345678  ")
    assert "tiktok.com" in cleaned

    gi_path = ROOT_DIR / ".gitignore"
    with open(gi_path, "r", encoding="utf-8") as fh:
        gi_lines = [line.strip() for line in fh.readlines() if line.strip() and not line.strip().startswith("#")]

    for must_ignore in (".agent-hq/", "services/git_checkpoint.py", "services/telegram_bridge.py"):
        assert must_ignore in gi_lines, f"Missing {must_ignore} in .gitignore"
    assert "services/link_doctor.py" not in gi_lines

    proc_ld = subprocess.run(
        ["git", "-C", str(ROOT_DIR), "check-ignore", "services/link_doctor.py"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_ld.returncode == 1, f"services/link_doctor.py MUST NOT be git-ignored: {proc_ld.stdout}"

    for ignored_rel in (".agent-hq/state.json", "services/git_checkpoint.py", "services/telegram_bridge.py"):
        proc_ign = subprocess.run(
            ["git", "-C", str(ROOT_DIR), "check-ignore", ignored_rel],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc_ign.returncode == 0, f"{ignored_rel} MUST be git-ignored"
