"""Isolated Telegram authorization and one-use link regressions (no network/payment)."""
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import models
from services.telegram_order_access import customer_owns_order, customer_owns_batch, owned_orders_query, order_recipient_chat
from services.login_challenge import create_telegram_challenge, deeplink_token, issue_telegram_code, verify_code
from services.account_linking import link_identity
from services.telegram_update_receipts import claim_update, finish_update, get_update_state


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    from models_growth_security import AdminAuditLog, TelegramAdminResource
    import models_growth_security
    models.Base.metadata.create_all(engine, tables=[models.AuthUser.__table__, models.Order.__table__, models.CartBatch.__table__, models.AuthLoginChallenge.__table__, models.TelegramUpdateReceipt.__table__, models.TelegramAdminIntent.__table__, models.TelegramCustomerSession.__table__, models.TelegramOrderNotification.__table__, AdminAuditLog.__table__, TelegramAdminResource.__table__])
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
    db.add_all([_user("qa1"), models.AuthUser(id="qa2", provider="email", external_id="qa2", telegram_id="222",
                                              email="qa2@example.com", display_name="Synthetic QA")])
    db.commit()
    raw = create_telegram_challenge(db, purpose="link", user_id="qa1")
    db.commit()
    token = deeplink_token(raw)
    row = db.query(models.AuthLoginChallenge).first()
    assert token not in (row.deeplink_hash, row.challenge_hash) and raw not in row.challenge_hash
    code, purpose = issue_telegram_code(db, token, "222")
    assert purpose == "link"
    assert issue_telegram_code(db, token, "111") is None  # first Telegram account keeps the link
    status, row, _ = verify_code(db, raw, code, purpose="link", user_id="qa1")
    assert status == "ok"
    assert link_identity(db, db.get(models.AuthUser, "qa1"), telegram_id=row.telegram_id) == "conflict"
    db.commit()
    assert verify_code(db, raw, code, purpose="link", user_id="qa1")[0] == "expired"
    assert issue_telegram_code(db, token, "222") is None
    assert db.get(models.AuthUser, "qa1").telegram_id is None
    assert db.get(models.AuthUser, "qa2").telegram_id == "222"


def test_expired_and_replaced_link_cannot_be_consumed(db):
    db.add(_user("qa1"))
    db.commit()
    first = create_telegram_challenge(db, purpose="link", user_id="qa1")
    second = create_telegram_challenge(db, purpose="link", user_id="qa1", previous_raw=first)
    db.commit()
    assert issue_telegram_code(db, deeplink_token(first), "111") is None
    db.query(models.AuthLoginChallenge).update({"expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)})
    db.commit()
    assert issue_telegram_code(db, deeplink_token(second), "111") is None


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


def test_customer_webhook_real_flask_entrypoint_rejects_bad_secret_and_dedupes(db, monkeypatch):
    from flask import Flask
    import routes.telegram_customer_bot as route
    app = Flask(__name__)
    app.register_blueprint(route.telegram_customer_bot_bp)
    monkeypatch.setattr(route.cust_bot_svc, "get_customer_bot_config",
        lambda: {"has_token": True, "webhook_secret": "qa-secret", "secret_source": "qa"})
    seen = []
    monkeypatch.setattr(route.cust_bot_svc, "process_customer_telegram_update", lambda update: seen.append(update["update_id"]) or {"handled": True})
    update = {"update_id": 41923, "message": {"chat": {"id": 111, "type": "private"}, "from": {"id": 111}, "text": "/menu"}}
    with app.test_client() as cli:
        assert cli.post("/api/telegram/customer-webhook", json=update).status_code == 403
        headers = {"X-Telegram-Bot-Api-Secret-Token": "qa-secret"}
        assert cli.post("/api/telegram/customer-webhook", json=update, headers=headers).get_json()["ok"]
        assert cli.post("/api/telegram/customer-webhook", json=update, headers=headers).get_json()["duplicate"]
    assert seen == [41923]


def test_admin_callback_does_not_execute_until_confirmed(db, monkeypatch):
    import services.telegram_admin_bot as admin
    monkeypatch.setenv("SESSION_SECRET", "qa-not-production-secret-" + "x" * 40)
    monkeypatch.setattr(admin, "_is_admin", lambda sender, cfg=None: str(sender) == "111")
    sent = []
    applied = []
    monkeypatch.setattr(admin, "tg_answer_callback", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(admin, "tg_send_message", lambda chat, text, reply_markup=None: sent.append(reply_markup) or {"ok": True})
    monkeypatch.setattr(admin, "_process_telegram_callback_impl", lambda cb, **kw: applied.append(cb["data"]) or {"ok": True})
    def cb(data, actor=111, chat_type="private"):
        return {"id": "qa", "from": {"id": actor}, "message": {"message_id": 1, "chat": {"id": actor, "type": chat_type}}, "data": data}
    assert admin.process_telegram_callback(cb("o:rf:TTQA", actor=222), cfg={})["forbidden"]
    report = admin.process_telegram_callback(cb("o:rf:TTQA"), cfg={})
    assert report["confirmation_required"]
    assert not applied
    confirm = sent[-1]["inline_keyboard"][0][0]["callback_data"]
    assert len(confirm.encode()) <= 64
    assert admin.process_telegram_callback(cb(confirm), cfg={})["ok"]
    assert not admin.process_telegram_callback(cb(confirm), cfg={})["ok"]
    assert applied == ["o:rf:TTQA"]


def test_customer_order_quote_confirmation_and_duplicate_without_network(db, monkeypatch):
    import services.telegram_customer_service as cust
    import services.telegram_bot as bot
    import routes.orders as orders
    import services.partner_tiers as tiers
    cfg = {"services": [{"service_id": "991", "name": "TikTok Views QA", "platform": "tiktok", "category": "Views",
                         "price_per_unit": 1.234, "base_price": 0.5, "min": 1000, "max": 100000, "tangtim_service_id": 991}]}
    monkeypatch.setattr(cust.config_manager, "load_config", lambda: cfg)
    monkeypatch.setattr(cust, "_check_firewall_safe", lambda **kwargs: (False, ""))
    monkeypatch.setattr(models, "get_vip_discount", lambda *args, **kwargs: {})
    monkeypatch.setattr(tiers, "group_vip", lambda *args, **kwargs: {"discount_pct": 0})
    monkeypatch.setattr(tiers, "enabled", lambda cfg: False)
    monkeypatch.setattr(orders, "_get_resolved_services_enabled", lambda cfg: {"mxh": True})
    monkeypatch.setattr(orders, "check_service_active", lambda key: (True, ""))
    monkeypatch.setattr(orders, "check_upstream_balance_guard", lambda *args, **kwargs: (True, ""))
    monkeypatch.setattr(cust, "_create_qr_for_bot_order", lambda amount, oid: {"qr_url": "https://example.invalid/qa-qr", "bank_name": "QA", "account_number": "QA", "account_name": "QA"})
    monkeypatch.setattr(cust, "_main_menu_keyboard", lambda lang="vi": {"inline_keyboard": []})
    monkeypatch.setattr(cust, "_sync_broadcast_subscriber_safe", lambda **kw: None)
    monkeypatch.setattr(cust, "send_customer_message", lambda *a, **kw: (True, "ok"))
    monkeypatch.setattr(cust, "send_customer_photo", lambda *a, **kw: (True, "ok"))
    monkeypatch.setattr(bot, "notify_new_order", lambda *a, **kw: None)
    sess = models.TelegramCustomerSession(chat_id="111", state=cust.STATE_AWAITING_ZALO)
    sess.set_draft({"target": "https://www.tiktok.com/@qa/video/1234567890123456789", "selected_package":
        {"service_type": "mxh", "package_id": "991", "package_type": "tiktok", "package_name": "QA", "quantity": 1000, "amount": 999999}})
    db.add(sess)
    db.commit()
    before = cust._handle_zalo_and_create_order(db, sess, "111", "0900000000")
    assert before["action"] == "awaiting_order_confirmation"
    assert db.query(models.Order).count() == 0
    nonce = sess.get_draft()["order_confirmation"]["nonce"]
    result = cust._handle_zalo_and_create_order(db, sess, "111", "", confirmed_nonce=nonce)
    assert result["action"] == "order_created"
    # Canonical code rounds unit 1.234 to 1.23, not raw bot snapshot 999999.
    assert result["amount"] == 1230
    assert db.query(models.Order).count() == 1
    assert cust._handle_zalo_and_create_order(db, sess, "111", "", confirmed_nonce=nonce)["action"] == "confirmation_expired"
    assert db.query(models.Order).count() == 1


def test_notification_receipt_deduplicates_alias_and_retry_backoff(db, monkeypatch):
    from services.telegram_order_notifications import claim_notification, finish_notification
    monkeypatch.setenv("SESSION_SECRET", "qa-not-production-secret-" + "x" * 40)
    key = claim_notification("TTQA", "DONE", "111")
    assert key
    assert claim_notification("TTQA", "COMPLETED", "111") is None
    finish_notification(key, False)
    assert claim_notification("TTQA", "COMPLETED", "111") is None
    row = db.get(models.TelegramOrderNotification, key)
    row.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    assert claim_notification("TTQA", "SUCCESS", "111") == key
    finish_notification(key, True)
    assert claim_notification("TTQA", "COMPLETED", "111") is None
    db.expire_all()
    assert row.state == "SENT"
    assert row.attempts == 2


def test_notification_receipt_does_not_detach_the_callers_session(db, monkeypatch):
    """Production uses one thread-scoped session; the receipt must not commit/close it."""
    from sqlalchemy.orm import scoped_session
    from services.telegram_order_notifications import claim_notification, finish_notification
    monkeypatch.setenv("SESSION_SECRET", "qa-not-production-secret-" + "x" * 40)
    monkeypatch.setattr(models, "SessionLocal", scoped_session(sessionmaker(bind=db.get_bind())))
    caller = models.SessionLocal()
    caller.add(_order("TTQASCOPE", telegram_chat_id="111", status="PAID"))
    caller.commit()
    order = caller.get(models.Order, "TTQASCOPE")
    finish_notification(claim_notification("TTQASCOPE", "PAID", "111"), True)
    order.status = "CANCELLED"
    caller.commit()
    models.SessionLocal.remove()
    assert models.SessionLocal().get(models.Order, "TTQASCOPE").status == "CANCELLED"
    models.SessionLocal.remove()


def test_second_admin_confirmation_request_supersedes_previous(db, monkeypatch):
    from services.telegram_admin_intents import create_intent, claim_intent
    monkeypatch.setenv("SESSION_SECRET", "qa-not-production-secret-" + "x" * 40)
    first = create_intent("111", "o:rf:TTQA", {"type": "callback", "data": "o:rf:TTQA"})
    second = create_intent("111", "o:rf:TTQA", {"type": "callback", "data": "o:rf:TTQA"})
    assert claim_intent("111", first) is None
    assert claim_intent("111", second) is not None


def test_notification_retry_respects_deadline_without_http():
    from services.telegram_order_notifications import retry_customer_notifications
    import time
    assert retry_customer_notifications(limit=1, deadline_ts=time.monotonic())["skipped"] == "deadline"


def test_stock_and_preorder_nonce_prevents_double_wallet_debit(monkeypatch):
    """Real SQLite ledger + stock claim; no provider/Telegram/bank calls."""
    from services import tg_shop_stock_service as stock
    from services import tg_shop_wallet_service as wallet
    import hashlib
    engine = create_engine("sqlite:///:memory:")
    tables = [models.AppConfig.__table__, models.Order.__table__, models.TelegramWalletUser.__table__,
              models.TelegramWalletTx.__table__, models.DigitalStockCategory.__table__, models.DigitalStockProduct.__table__,
              models.DigitalStockItem.__table__, models.DigitalPreOrder.__table__]
    models.Base.metadata.create_all(engine, tables=tables)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(models, "SessionLocal", factory)
    monkeypatch.setattr(stock.config_manager, "load_config", lambda: {})
    monkeypatch.setattr(stock, "get_exchange_rate_usdt", lambda **kw: 25000)
    monkeypatch.setattr(stock, "notify_referral_bonus_safe", lambda *a, **kw: None)
    db = factory()
    try:
        db.add_all([models.TelegramWalletUser(chat_id="111", balance_vnd=100000), models.DigitalStockCategory(id=1, name_vi="Synthetic QA")])
        db.commit()
        db.add(models.DigitalStockProduct(id=1, category_id=1, name_vi="QA stock", price_vnd=10000))
        db.commit()
        db.add_all([models.DigitalStockItem(product_id=1, secret_payload="SYNTHETIC-QA-ITEM-A", payload_hash=hashlib.sha256(b"qa-a").hexdigest(), acquisition_cost_vnd=1000),
                    models.DigitalStockItem(product_id=1, secret_payload="SYNTHETIC-QA-ITEM-B", payload_hash=hashlib.sha256(b"qa-b").hexdigest(), acquisition_cost_vnd=1000)])
        db.commit()
        # Re-read live amount at execution. Stale quote fails before any debit.
        stale = stock.purchase_digital_stock("111", 1, request_nonce="qa-stale", expected_total=9999)
        assert not stale["ok"] and stale["error_code"] == "price_changed"
        one = stock.purchase_digital_stock("111", 1, request_nonce="qa-buy", expected_total=10000)
        assert one["ok"]
        again = stock.purchase_digital_stock("111", 1, request_nonce="qa-buy", expected_total=10000)
        assert not again["ok"] and again["error_code"] == "already_processed"
        first_pre = stock.create_digital_preorder("111", 1, request_nonce="qa-pre", expected_total=10000)
        assert first_pre["ok"]
        repeat_pre = stock.create_digital_preorder("111", 1, request_nonce="qa-pre", expected_total=10000)
        assert not repeat_pre["ok"] and repeat_pre["error_code"] == "already_processed"
        db.expire_all()
        assert db.query(models.TelegramWalletUser).filter_by(chat_id="111").one().balance_vnd == 80000
        assert db.query(models.TelegramWalletTx).count() == 2
        assert db.query(models.DigitalStockItem).filter_by(status="sold").count() == 1
        assert db.query(models.DigitalPreOrder).count() == 1
    finally:
        db.close()
        engine.dispose()
