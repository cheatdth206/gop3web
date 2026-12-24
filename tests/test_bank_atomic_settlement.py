"""Bank idempotency against a disposable SQLite database; no real API calls."""
from datetime import timedelta
import uuid

import pytest
import requests
from sqlalchemy import create_engine
from sqlalchemy.orm import scoped_session, sessionmaker
from sqlalchemy.orm.session import Session

import models
from services import bank, telegram_bot, telegram_customer_service
from services import tg_shop_wallet_service as wallet


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    engine = create_engine("sqlite:///" + str(tmp_path / "bank.sqlite"))
    models.Base.metadata.create_all(engine, tables=[
        models.Order.__table__, models.CartBatch.__table__, models.ProcessedTransaction.__table__,
        models.UnmatchedTransaction.__table__, models.TelegramWalletUser.__table__,
        models.TelegramWalletTx.__table__,
    ])
    sessions = scoped_session(sessionmaker(bind=engine, autoflush=False))
    monkeypatch.setattr(models, "SessionLocal", sessions)
    monkeypatch.setattr(models, "KNOWN_PROCESSED_TRANSACTIONS", set())
    monkeypatch.setattr(bank, "KNOWN_PROCESSED_TRANSACTIONS", set())
    monkeypatch.setattr(models, "expire_stale_qr_orders", lambda: None)
    monkeypatch.setattr(bank, "_invalidate_leaderboard_cache_safe", lambda: None)
    monkeypatch.setattr(bank, "_award_affiliate_commission_safe", lambda *a, **k: None)
    monkeypatch.setattr(bank, "_is_gift_pending_order", lambda *a, **k: False)
    monkeypatch.setattr(bank, "_fulfill_paid_order", lambda *a, **k: None)
    def no_http(*args, **kwargs):
        raise AssertionError("Bank tests must not perform network requests")
    monkeypatch.setattr(requests.sessions.Session, "request", no_http)
    monkeypatch.setattr(telegram_bot, "notify_unmatched_transaction", lambda *a, **k: True)
    monkeypatch.setattr(telegram_bot, "send_telegram_msg", lambda *a, **k: True)
    monkeypatch.setattr(telegram_bot, "send_admin_order_alert", lambda *a, **k: True)
    monkeypatch.setattr(telegram_customer_service, "send_customer_message", lambda *a, **k: True)
    monkeypatch.setattr(telegram_customer_service, "notify_customer_order_status", lambda *a, **k: True)
    monkeypatch.setattr(wallet, "get_exchange_rate_usdt", lambda **kwargs: 25000)
    yield sessions
    sessions.remove()
    engine.dispose()


def txid():
    return uuid.uuid4().hex


def add_order(sessions, code, amount=10000):
    with sessions.session_factory() as db:
        db.add(models.Order(order_id=code, service_type="mxh", amount=amount,
                            status="PENDING", token=txid(), created_at=models.now_gmt7(),
                            expires_at=models.now_gmt7()+timedelta(minutes=15)))
        db.commit()


def transaction(tid, code, amount):
    return {"id": tid, "amount": amount, "description": code}


def inject_commit_failure(monkeypatch):
    real_commit = Session.commit
    state = {"failed": False}
    def commit_once(self):
        if not state["failed"]:
            state["failed"] = True
            raise RuntimeError("simulated commit outage")
        return real_commit(self)
    monkeypatch.setattr(Session, "commit", commit_once)
    return state


def test_atomic_claim_is_rolled_back_then_replayed(ledger):
    tid = txid()
    with ledger.session_factory() as db:
        assert models.record_processed_transaction(tid, 10000, db=db)
        db.rollback()
        assert db.get(models.ProcessedTransaction, tid) is None
        assert tid not in models.KNOWN_PROCESSED_TRANSACTIONS
        assert models.record_processed_transaction(tid, 10000, db=db)
        db.commit()
        assert db.get(models.ProcessedTransaction, tid) is not None
        assert not models.record_processed_transaction(tid, 10000, db=db)


def test_order_commit_failure_leaves_transaction_retryable(ledger, monkeypatch):
    code, tid = "TTABC123", txid()
    add_order(ledger, code)
    injected = inject_commit_failure(monkeypatch)
    stats = {}
    assert bank.match_and_process_transactions([transaction(tid, code, 10000)], stats_out=stats) == []
    assert injected["failed"] and stats["failed_count"] == 1
    with ledger.session_factory() as db:
        assert db.get(models.Order, code).status == "PENDING"
        assert db.get(models.ProcessedTransaction, tid) is None
    assert tid not in bank.KNOWN_PROCESSED_TRANSACTIONS
    assert bank.match_and_process_transactions([transaction(tid, code, 10000)]) == [code]
    with ledger.session_factory() as db:
        assert db.get(models.Order, code).status == "PAID"
        assert db.get(models.ProcessedTransaction, tid).matched_order_id == code
    assert bank.match_and_process_transactions([transaction(tid, code, 10000)]) == []


def test_partial_inbox_and_claim_rollback_together(ledger, monkeypatch):
    code, tid = "TTABC124", txid()
    add_order(ledger, code)
    injected = inject_commit_failure(monkeypatch)
    stats = {}
    bank.match_and_process_transactions([transaction(tid, code, 4000)], stats_out=stats)
    assert injected["failed"] and stats["failed_count"] == 1
    with ledger.session_factory() as db:
        assert db.get(models.Order, code).status == "PENDING"
        assert db.get(models.ProcessedTransaction, tid) is None
        assert db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).first() is None
    bank.match_and_process_transactions([transaction(tid, code, 4000)])
    with ledger.session_factory() as db:
        assert db.get(models.Order, code).status == "PARTIAL_PAID"
        assert db.get(models.ProcessedTransaction, tid) is not None
        assert db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).one().reason_code == "UNDERPAID"
    bank.match_and_process_transactions([transaction(tid, code, 4000)])
    bank.match_and_process_transactions([transaction(txid(), code, 6000)])
    with ledger.session_factory() as db:
        assert db.get(models.Order, code).status == "PAID"
        assert db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).one().status == "MATCHED"


def test_wallet_commit_failure_does_not_consume_deposit(ledger, monkeypatch):
    code, tid, chat = "NAPABC123", txid(), "999999001"
    with ledger.session_factory() as db:
        wallet.get_or_create_wallet_user(chat, db=db)
        db.add(models.TelegramWalletTx(tx_code=code, chat_id=chat,
                    tx_type="deposit_vietqr", amount_vnd=10000, status="pending"))
        db.commit()
    injected = inject_commit_failure(monkeypatch)
    with ledger.session_factory() as db:
        failed = wallet.reconcile_vietqr_wallet_deposit(db, code, 10000, tid, code)
        assert injected["failed"] and not failed["matched"] and failed.get("error")
        assert db.get(models.ProcessedTransaction, tid) is None
        assert db.query(models.TelegramWalletUser).filter_by(chat_id=chat).one().balance_vnd == 0
        assert db.query(models.TelegramWalletTx).filter_by(tx_code=code).one().status == "pending"
        result = wallet.reconcile_vietqr_wallet_deposit(db, code, 10000, tid, code)
        assert result["matched"] and not result["already_processed"]
        assert db.get(models.ProcessedTransaction, tid) is not None
        assert db.query(models.TelegramWalletUser).filter_by(chat_id=chat).one().balance_vnd == 10000
        assert wallet.reconcile_vietqr_wallet_deposit(db, code, 10000, tid, code)["already_processed"]
        assert db.query(models.TelegramWalletUser).filter_by(chat_id=chat).one().balance_vnd == 10000


def test_wallet_underpaid_claim_and_inbox_rollback_together(ledger, monkeypatch):
    code, tid, chat = "NAPABC124", txid(), "999999002"
    with ledger.session_factory() as db:
        wallet.get_or_create_wallet_user(chat, db=db)
        db.add(models.TelegramWalletTx(tx_code=code, chat_id=chat,
                    tx_type="deposit_vietqr", amount_vnd=10000, status="pending"))
        db.commit()
    injected = inject_commit_failure(monkeypatch)
    with ledger.session_factory() as db:
        with pytest.raises(RuntimeError, match="simulated commit outage"):
            wallet.reconcile_vietqr_wallet_deposit(db, code, 3000, tid, code)
        assert injected["failed"]
        assert db.get(models.ProcessedTransaction, tid) is None
        assert db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).first() is None
        replay = wallet.reconcile_vietqr_wallet_deposit(db, code, 3000, tid, code)
        assert replay["matched"] and replay["underpaid"]
        assert db.get(models.ProcessedTransaction, tid) is not None
        assert db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).one().reason_code == "UNDERPAID"
        assert db.query(models.TelegramWalletUser).filter_by(chat_id=chat).one().balance_vnd == 0
        assert db.query(models.TelegramWalletTx).filter_by(tx_code=code).one().status == "pending"


def test_direct_wallet_credit_retries_without_double_balance(ledger, monkeypatch):
    chat, tid = "999999003", txid()
    code = "NAP" + chat
    with ledger.session_factory() as db:
        wallet.get_or_create_wallet_user(chat, db=db)
        db.commit()
    injected = inject_commit_failure(monkeypatch)
    with ledger.session_factory() as db:
        failed = wallet.reconcile_vietqr_wallet_deposit(db, code, 10000, tid, code)
        assert injected["failed"] and not failed["matched"]
        assert db.get(models.ProcessedTransaction, tid) is None
        assert db.query(models.TelegramWalletUser).filter_by(chat_id=chat).one().balance_vnd == 0
        assert db.query(models.TelegramWalletTx).filter_by(gateway_tx_id=tid).first() is None
        result = wallet.reconcile_vietqr_wallet_deposit(db, code, 10000, tid, code)
        assert result["matched"] and result["amount_vnd"] == 10000
        assert db.query(models.TelegramWalletUser).filter_by(chat_id=chat).one().balance_vnd == 10000
        assert wallet.reconcile_vietqr_wallet_deposit(db, code, 10000, tid, code)["already_processed"]
        assert db.query(models.TelegramWalletUser).filter_by(chat_id=chat).one().balance_vnd == 10000


def test_bank_webhook_rejects_bad_secret_and_retries_failed_commit(ledger, monkeypatch):
    from flask import Flask
    from routes import payments

    app = Flask(__name__)
    app.register_blueprint(payments.payments_bp)
    secret = "isolated-webhook-test-secret-only"
    monkeypatch.setattr(payments, "_resolve_expected_webhook_secrets", lambda: [secret])
    monkeypatch.setattr(payments, "_verify_casso_v2_signature", lambda *a: False)
    monkeypatch.setattr(payments, "_verify_payos_signature", lambda *a: False)
    monkeypatch.setattr(payments, "_invalidate_leaderboard_cache_safe", lambda: None)
    code, tid = "TTABC125", txid()
    add_order(ledger, code)
    payload = transaction(tid, code, 10000)
    client = app.test_client()
    assert client.post("/api/webhook/bank", json=payload, headers={"X-Bank-Webhook-Secret": "wrong"}).status_code == 403
    injected = inject_commit_failure(monkeypatch)
    headers = {"X-Bank-Webhook-Secret": secret}
    failed = client.post("/api/webhook/bank", json=payload, headers=headers)
    assert injected["failed"] and failed.status_code == 503
    assert failed.json["status"] == "retry_required"
    with ledger.session_factory() as db:
        assert db.get(models.Order, code).status == "PENDING"
        assert db.get(models.ProcessedTransaction, tid) is None
    retry = client.post("/api/webhook/bank", json=payload, headers=headers)
    assert retry.status_code == 200 and retry.json["matched"] == [code]
    dup = client.post("/api/webhook/bank", json=payload, headers=headers)
    assert dup.status_code == 200 and dup.json["status"] == "already_processed"
