"""Real disposable PostgreSQL concurrency tests; never use production credentials or external APIs."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from datetime import timedelta
import uuid

import pytest
import requests
from sqlalchemy import text
from sqlalchemy.orm import scoped_session, sessionmaker, Session

DB_URL = "postgresql+pg8000://qa_runner@127.0.0.1:55432/qa_dth_test?sslmode=disable"
if os.environ.get("DTH_ISOLATED_PG_QA") != "1" or os.environ.get("DATABASE_URL") != DB_URL:
    pytest.skip("Requires isolated local PostgreSQL QA instance", allow_module_level=True)

import models
from services import bank, telegram_bot, telegram_customer_service
from services import tg_shop_wallet_service as wallet
from services import telegram_update_receipts as receipts


@pytest.fixture
def pg(monkeypatch):
    engine = models.build_db_engine(DB_URL)
    with engine.connect() as conn:
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "pg8000"
        assert conn.scalar(text("select current_database()")) == "qa_dth_test"
        assert conn.scalar(text("select inet_server_addr()::text")) == "127.0.0.1/32"
        print(conn.scalar(text("select version()")))
    tables = [
        models.Order.__table__, models.CartBatch.__table__, models.ProcessedTransaction.__table__,
        models.UnmatchedTransaction.__table__, models.TelegramWalletUser.__table__,
        models.TelegramWalletTx.__table__, models.TelegramUpdateReceipt.__table__,
    ]
    models.Base.metadata.create_all(engine, tables=tables)
    with engine.begin() as conn:
        for table in reversed(tables):
            conn.execute(table.delete())
    sessions = scoped_session(sessionmaker(bind=engine, autoflush=False, expire_on_commit=False))
    monkeypatch.setattr(models, "SessionLocal", sessions)
    monkeypatch.setattr(models, "KNOWN_PROCESSED_TRANSACTIONS", set())
    monkeypatch.setattr(bank, "KNOWN_PROCESSED_TRANSACTIONS", set())
    monkeypatch.setattr(models, "expire_stale_qr_orders", lambda: None)
    monkeypatch.setattr(bank, "_invalidate_leaderboard_cache_safe", lambda: None)
    monkeypatch.setattr(bank, "_award_affiliate_commission_safe", lambda *a, **k: None)
    monkeypatch.setattr(bank, "_is_gift_pending_order", lambda *a, **k: False)
    monkeypatch.setattr(bank, "_fulfill_paid_order", lambda *a, **k: None)
    def no_http(*a, **kw):
        raise AssertionError("No external HTTP allowed in isolated PG QA")
    monkeypatch.setattr(requests.sessions.Session, "request", no_http)
    monkeypatch.setattr(telegram_bot, "notify_unmatched_transaction", lambda *a, **k: True)
    monkeypatch.setattr(telegram_bot, "send_telegram_msg", lambda *a, **k: True)
    monkeypatch.setattr(telegram_bot, "send_admin_order_alert", lambda *a, **k: True)
    monkeypatch.setattr(telegram_customer_service, "send_customer_message", lambda *a, **k: True)
    monkeypatch.setattr(telegram_customer_service, "notify_customer_order_status", lambda *a, **k: True)
    monkeypatch.setattr(wallet, "get_exchange_rate_usdt", lambda **kw: 25000)
    yield sessions, engine
    sessions.remove()
    engine.dispose()


def race(fn1, fn2):
    barrier = Barrier(2)
    def run(fn):
        barrier.wait(timeout=10)
        return fn()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(run, fn1)
        second = pool.submit(run, fn2)
        return first.result(timeout=20), second.result(timeout=20)


def txid():
    return uuid.uuid4().hex


def test_pg_conflicting_bank_claim_waits_for_rollback_and_reclaims(pg):
    sessions, engine = pg
    tid = txid()
    started = Event()
    pid = []
    def competing_claim():
        with sessions.session_factory() as db:
            pid.append(db.scalar(text("select pg_backend_pid()")))
            started.set()
            claimed = models.record_processed_transaction(tid, 10000, db=db)
            db.commit()
            return claimed
    with sessions.session_factory() as owner, ThreadPoolExecutor(max_workers=1) as pool:
        assert models.record_processed_transaction(tid, 4000, db=owner)
        other = pool.submit(competing_claim)
        try:
            assert started.wait(5)
            with engine.connect() as observer:
                deadline = time.monotonic() + 8
                waiting = False
                while time.monotonic() < deadline:
                    observer.rollback()
                    waiting = observer.scalar(text(
                        "select wait_event_type='Lock' from pg_stat_activity where pid=:pid"
                    ), {"pid": pid[0]})
                    if waiting:
                        break
                    time.sleep(.05)
                assert waiting, "Expected genuine PostgreSQL lock contention"
            assert not other.done()
        finally:
            owner.rollback()
        assert other.result(timeout=10) is True
    with sessions.session_factory() as db:
        row = db.get(models.ProcessedTransaction, tid)
        assert row.amount == 10000
        assert not models.record_processed_transaction(tid, 9000, db=db)
        db.rollback()
        assert db.get(models.ProcessedTransaction, tid).amount == 10000


def test_pg_telegram_duplicate_update_claimed_exactly_once(pg):
    sessions, _ = pg
    result = race(lambda: receipts.claim_update("customer", 12345),
                  lambda: receipts.claim_update("customer", 12345))
    assert sorted(result) == [False, True]
    assert receipts.get_update_state("customer", 12345) == "PROCESSING"
    assert receipts.claim_update("admin", 12345)
    receipts.finish_update("admin", 12345, failed=True)
    receipts.finish_update("customer", 12345)
    assert receipts.get_update_state("customer", 12345) == "DONE"
    assert receipts.get_update_state("admin", 12345) == "FAILED"
    assert not receipts.claim_update("customer", 12345)
    assert not receipts.claim_update("admin", 12345)
    with sessions.session_factory() as db:
        assert db.query(models.TelegramUpdateReceipt).count() == 2


def test_pg_simultaneous_partial_transfers_settle_order_once(pg, monkeypatch):
    sessions, _ = pg
    code = "TTQAAB123"
    t1, t2 = txid(), txid()
    with sessions.session_factory() as db:
        db.add(models.Order(order_id=code, service_type="mxh", amount=10000,
                            status="PENDING", token=txid(), created_at=models.now_gmt7(),
                            expires_at=models.now_gmt7()+timedelta(minutes=15)))
        db.commit()
    delivered = []
    monkeypatch.setattr(bank, "_fulfill_paid_order", lambda *a, **kw: delivered.append(1))
    def settle(tid, amount):
        return bank.match_and_process_transactions([{"id": tid, "amount": amount, "description": code}])
    r1, r2 = race(lambda: settle(t1, 4000), lambda: settle(t2, 6000))
    assert sorted([*r1, *r2]) == [code]
    with sessions.session_factory() as db:
        assert db.get(models.Order, code).status == "PAID"
        rows = db.query(models.ProcessedTransaction).filter_by(matched_order_id=code).all()
        assert {row.transaction_id for row in rows} == {t1,t2}
        assert sum(row.amount for row in rows) == 10000
        assert db.query(models.UnmatchedTransaction).filter_by(matched_order_id=code).one().status == "MATCHED"
    assert settle(t1, 4000) == [] and settle(t2, 6000) == []
    assert len(delivered) == 1


def test_pg_duplicate_wallet_deposit_and_rollback(pg, monkeypatch):
    sessions, _ = pg
    chat, code, tid = "999991001", "NAPQA123", txid()
    with sessions.session_factory() as db:
        wallet.get_or_create_wallet_user(chat, db=db)
        db.add(models.TelegramWalletTx(tx_code=code, chat_id=chat,
                    tx_type="deposit_vietqr", amount_vnd=10000, status="pending"))
        db.commit()
    real_commit = Session.commit
    failed = False
    def fail_once(self):
        nonlocal failed
        if not failed:
            failed = True
            raise RuntimeError("synthetic commit failure")
        return real_commit(self)
    def settle():
        with sessions.session_factory() as db:
            return wallet.reconcile_vietqr_wallet_deposit(db, code, 10000, tid, code)
    with monkeypatch.context() as mp:
        mp.setattr(Session, "commit", fail_once)
        assert not settle()["matched"]
    assert failed
    with sessions.session_factory() as db:
        assert db.get(models.ProcessedTransaction, tid) is None
        assert db.query(models.TelegramWalletUser).filter_by(chat_id=chat).one().balance_vnd == 0
        assert db.query(models.TelegramWalletTx).filter_by(tx_code=code).one().status == "pending"
    outcomes = race(settle, settle)
    assert sum(bool(x.get("matched") and not x.get("already_processed")) for x in outcomes) == 1
    assert sum(bool(x.get("already_processed")) for x in outcomes) == 1
    with sessions.session_factory() as db:
        assert db.query(models.ProcessedTransaction).filter_by(transaction_id=tid).count() == 1
        user = db.query(models.TelegramWalletUser).filter_by(chat_id=chat).one()
        assert user.balance_vnd == user.total_deposited_vnd == 10000
        tx = db.query(models.TelegramWalletTx).filter_by(tx_code=code).one()
        assert tx.status == "completed" and tx.gateway_tx_id == tid and tx.balance_after_vnd == 10000
