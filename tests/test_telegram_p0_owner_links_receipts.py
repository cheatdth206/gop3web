"""Isolated Telegram authorization and one-use link regressions (no network/payment)."""
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import models
from services.telegram_order_access import customer_owns_order, customer_owns_batch, owned_orders_query, order_recipient_chat
from services.telegram_account_link import issue_account_link, consume_account_link
from services.telegram_update_receipts import claim_update, finish_update, get_update_state


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    from models_growth_security import AdminAuditLog
    import models_growth_security
    models.Base.metadata.create_all(engine, tables=[models.AuthUser.__table__, models.Order.__table__, models.CartBatch.__table__, models.TelegramAccountLink.__table__, models.TelegramUpdateReceipt.__table__, models.TelegramAdminIntent.__table__, AdminAuditLog.__table__])
    monkeypatch.setattr(models_growth_security, "ensure_growth_security_tables", lambda: None)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(models, "SessionLocal", factory)
    sess = factory()
    try:
        yield sess
    finally:
        sess.close()
        engine.dispose()


def _order(code, **kwargs):
    return models.Order(order_id=code, service_type="mxh", token="qa_" + code, amount=1234, **kwargs)


def _user(uid, cid=None):
    return models.AuthUser(id=uid, provider="email", external_id=uid, telegram_id=cid, display_name="Synthetic QA")


def test_owner_requires_authoritative_chat_and_does_not_use_phone(db):
    db.add_all([_user("qa1", "111"), _user("qa2", "222"),
        _order("TTQA1", user_id="qa1", zalo="0900000000"),
        _order("TTQA2", telegram_chat_id="222", zalo="0900000000"),
        _order("TTQA3", zalo="0900000000"),
        _order("TTQA4", user_id="qa1", telegram_chat_id="222")])
    db.commit()
    assert customer_owns_order(db, db.get(models.Order, "TTQA1"), "111")
    assert not customer_owns_order(db, db.get(models.Order, "TTQA1"), "222")
    assert not customer_owns_order(db, db.get(models.Order, "TTQA3"), "111")
    assert not customer_owns_order(db, db.get(models.Order, "TTQA4"), "111")
    assert not customer_owns_order(db, db.get(models.Order, "TTQA4"), "222")
    assert [o.order_id for o in owned_orders_query(db, "111").all()] == ["TTQA1"]
    assert order_recipient_chat(db, "TTQA3") == ""


def test_batch_all_children_must_belong_to_same_customer(db):
    batch = models.CartBatch(batch_code="CARTQA")
    db.add_all([batch, _order("TTQAB1", batch_code="CARTQA", telegram_chat_id="111"), _order("TTQAB2", batch_code="CARTQA", telegram_chat_id="222")])
    db.commit()
    assert not customer_owns_batch(db, batch, "111")
    assert order_recipient_chat(db, "CARTQA") == ""


def test_link_is_hashed_one_use_and_does_not_reassign(db):
    db.add_all([_user("qa1"), _user("qa2", "222")])
    db.commit()
    token = issue_account_link(db, "qa1")
    db.commit()
    assert token not in db.query(models.TelegramAccountLink).first().token_hash
    assert not consume_account_link(db, token, "222")
    assert consume_account_link(db, token, "111")
    assert not consume_account_link(db, token, "333")
    assert db.get(models.AuthUser, "qa1").telegram_id == "111"
    assert db.get(models.AuthUser, "qa2").telegram_id == "222"


def test_expired_and_replaced_link_cannot_be_consumed(db):
    db.add(_user("qa1"))
    db.commit()
    first = issue_account_link(db, "qa1")
    db.commit()
    second = issue_account_link(db, "qa1")
    db.commit()
    assert not consume_account_link(db, first, "111")
    db.query(models.TelegramAccountLink).update({"expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)})
    db.commit()
    assert not consume_account_link(db, second, "111")


def test_webhook_receipt_is_persistent_and_distinguishes_bots(db):
    assert claim_update("customer", 12345)
    assert not claim_update("customer", 12345)
    assert get_update_state("customer", 12345) == "PROCESSING"
    assert claim_update("admin", 12345)
    finish_update("customer", 12345, failed=True)
    assert get_update_state("customer", 12345) == "FAILED"
    assert not claim_update("customer", 12345)
    finish_update("admin", 12345)
    assert get_update_state("admin", 12345) == "DONE"


def test_canonical_progress_does_not_reach_100_before_completed():
    order = dict(order_id="TTQA", service_type="mxh", status="PROCESSING", quantity=100, delivered=100, remains=0)
    assert models.compute_public_order_tracking_state(order)["buff_percent"] == 99
    order["status"] = "COMPLETED"
    assert models.compute_public_order_tracking_state(order)["buff_percent"] == 100


def test_admin_intent_actor_bound_encrypted_and_one_use(db, monkeypatch):
    from services.telegram_admin_intents import create_intent, claim_intent, finish_intent
    from models_growth_security import AdminAuditLog
    monkeypatch.setenv("SESSION_SECRET", "qa-not-production-secret-" + "x" * 40)
    token = create_intent("111", "o:rf:TTQA", {"type": "callback", "data": "o:rf:TTQA"})
    row = db.query(models.TelegramAdminIntent).first()
    assert "o:rf:TTQA" not in row.payload_cipher
    assert claim_intent("222", token) is None
    assert claim_intent("111", token) == {"type": "callback", "data": "o:rf:TTQA"}
    assert claim_intent("111", token) is None
    finish_intent("111", token, True)
    db.expire_all()
    assert row.state == "DONE"
    assert row.payload_cipher == ""
    assert db.query(AdminAuditLog).count() == 3


def test_admin_mutation_gate_and_cancel(db, monkeypatch):
    from services.telegram_admin_intents import callback_requires_confirmation, message_requires_confirmation, create_intent, claim_intent
    monkeypatch.setenv("SESSION_SECRET", "qa-not-production-secret-" + "x" * 40)
    for data in ("o:ap:TTQA", "o:rf:TTQA", "v:tpa:QA:50000", "sh:uap:5", "adm:approve:TTQA", "s:csp:150"):
        assert callback_requires_confirmation(data)
    for data in ("m:home", "o:v:TTQA", "adm:cart:CARTQA", "o:ed:TTQA"):
        assert not callback_requires_confirmation(data)
    assert message_requires_confirmation({"text": "/shopadmin wallet 111 +50000"}, None)
    assert message_requires_confirmation({"text": "50000"}, ["VCHNEW"])
    assert not message_requires_confirmation({"text": "/stats"}, None)
    token = create_intent("111", "wallet", {"type": "message"})
    assert claim_intent("111", token, cancel=True) == {}
    assert claim_intent("111", token) is None
