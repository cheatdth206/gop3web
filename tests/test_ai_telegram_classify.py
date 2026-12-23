"""Tests for Feature 76: AI Telegram Natural Feedback/Complaint Classifier & Non-Blocking Webhook."""

from __future__ import annotations

import secrets
import threading
import time

import app as app_mod
import models
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services import telegram_admin_bot as admin_bot
from services.ai_common import InMemoryHashCache, InMemoryRateLimiter
from services.ai_telegram_classifier import (
    MAX_BOT_REPLY_WORDS,
    classify_customer_message,
    enforce_bot_reply_rules,
    handle_classified_telegram_message,
)


def test_telegram_ai_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["ai_telegram_complaint_router"] is False
    monkeypatch.delenv("FEATURE_AI_TELEGRAM_COMPLAINT_ROUTER", raising=False)
    assert is_feature_enabled("ai_telegram_complaint_router") is False

    client = app_mod.app.test_client()
    assert client.post("/api/ai/classify", json={"text": "đơn 1234 chưa lên view"}).status_code == 404


def test_classify_intents_and_reply_guardrails(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    limiter = InMemoryRateLimiter(max_requests=20)
    cache = InMemoryHashCache()

    c1, st1 = classify_customer_message("đơn 1234 chưa lên view", client_key="t:1", rate_limiter=limiter, cache=cache)
    assert st1 == 200
    assert c1["intent"] == "khieu_nai"
    assert c1["order_id"] == "1234"
    assert c1["urgency"] in (2, 3)
    assert c1["summary"]

    c2, st2 = classify_customer_message("giá follow tiktok bao nhiêu", client_key="t:1", rate_limiter=limiter, cache=cache)
    assert st2 == 200
    assert c2["intent"] == "hoi_gia"

    c3, st3 = classify_customer_message("kiểm tra trạng thái đơn DTH9876 giúp mình", client_key="t:1", rate_limiter=limiter, cache=cache)
    assert st3 == 200
    assert c3["intent"] == "hoi_don"
    assert c3["order_id"] == "DTH9876"

    # Refund-promise scrubber & 80-word cap
    guarded = enforce_bot_reply_rules("Mình sẽ hoàn tiền 100% cho bạn ngay lập tức. " + "test " * 90)
    assert "sẽ hoàn tiền" not in guarded.lower()
    assert len(guarded.split()) <= MAX_BOT_REPLY_WORDS


def test_complaint_creates_db_ticket_admin_done_button_and_price_order_flows(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    # 1. Complaint ("đơn 1234 chưa lên view") -> creates real SupportTicket + replies w/ ticket code + admin alert keyboard has "Đã xử lý"
    sent_messages: list[tuple[str, str]] = []
    admin_alerts: list[dict] = []

    def fake_send_customer(chat_id, text, **kwargs):
        sent_messages.append((str(chat_id), str(text)))

    def fake_send_admin(text, reply_markup=None, **kwargs):
        admin_alerts.append({"text": text, "reply_markup": reply_markup})
        return True, "ok"

    monkeypatch.setattr("services.telegram_bot.send_telegram_msg", fake_send_admin)

    db = models.SessionLocal()
    created_ticket_code = ""
    test_order_id = f"DTH{secrets.token_hex(3).upper()}"
    try:
        dummy_sess = type("Sess", (), {"zalo_phone": "0912345678"})()
        res_cmp = handle_classified_telegram_message(
            db,
            dummy_sess,
            chat_id="88001122",
            text="đơn 1234 chưa lên view",
            username="khach_test",
            send_fn=fake_send_customer,
        )
        assert res_cmp["intent"] == "khieu_nai"
        created_ticket_code = res_cmp["ticket_code"]
        assert created_ticket_code.startswith("TK")
        assert created_ticket_code in res_cmp["reply"]
        assert "mình" in res_cmp["reply"].lower()
        assert len(res_cmp["reply"].split()) <= MAX_BOT_REPLY_WORDS
        assert len(admin_alerts) >= 1
        kb_rows = admin_alerts[-1]["reply_markup"]["inline_keyboard"]
        all_buttons = [btn for row in kb_rows for btn in row]
        done_btn = next((b for b in all_buttons if "Đã xử lý" in b.get("text", "")), None)
        assert done_btn is not None
        assert done_btn["callback_data"] == f"adm:tkd:{created_ticket_code}"

        # Admin clicks "Đã xử lý" -> ticket status transitions to CLOSED in DB
        monkeypatch.setattr(admin_bot, "_is_admin", lambda *a, **kw: True)
        monkeypatch.setattr(admin_bot, "tg_answer_callback", lambda *a, **kw: True)
        monkeypatch.setattr(admin_bot, "tg_edit_message", lambda *a, **kw: True)
        done_res = admin_bot.handle_admin_ticket_done_callback(
            {"id": "cb1", "data": f"adm:tkd:{created_ticket_code}", "from": {"id": 999}, "message": {"chat": {"id": 999}, "message_id": 10, "text": "alert"}},
        )
        assert done_res["ok"] is True
        db.expire_all()
        tk_row = db.query(models.SupportTicket).filter_by(ticket_code=created_ticket_code).first()
        assert tk_row is not None and tk_row.status == "CLOSED"

        # 2. Price inquiry ("giá follow tiktok bao nhiêu") -> real live price + order link
        res_price = handle_classified_telegram_message(
            db,
            dummy_sess,
            chat_id="88001122",
            text="giá follow tiktok bao nhiêu",
            send_fn=fake_send_customer,
        )
        assert res_price["intent"] == "hoi_gia"
        assert res_price["suggestSlug"] == "tang-follow-tiktok"
        assert "/dat-hang/tang-follow-tiktok" in res_price["reply"]
        assert len(res_price["reply"].split()) <= MAX_BOT_REPLY_WORDS

        # 3. Order lookup -> reads real Order row from DB
        ord_row = models.Order(
            order_id=test_order_id,
            service_type="mxh",
            package_name="Tăng View TikTok 5K",
            amount=10000,
            status="PROCESSING",
            zalo="0912345678",
            token=secrets.token_hex(12),
        )
        db.add(ord_row)
        db.commit()

        res_ord = handle_classified_telegram_message(
            db,
            dummy_sess,
            chat_id="88001122",
            text=f"kiểm tra đơn {test_order_id} tới đâu rồi",
            send_fn=fake_send_customer,
        )
        assert res_ord["intent"] == "hoi_don"
        assert test_order_id in res_ord["reply"]
        assert "Đang xử lý" in res_ord["reply"]
    finally:
        db.rollback()
        if created_ticket_code:
            tk_del = db.query(models.SupportTicket).filter_by(ticket_code=created_ticket_code).first()
            if tk_del is not None:
                db.query(models.SupportMessage).filter_by(ticket_id=tk_del.id).delete()
                db.delete(tk_del)
        ord_del = db.query(models.Order).filter_by(order_id=test_order_id).first()
        if ord_del is not None:
            db.delete(ord_del)
        db.commit()
        db.close()


def test_webhook_returns_200_immediately_async_and_classify_http_route(monkeypatch):
    monkeypatch.setenv("FEATURE_AI_TELEGRAM_COMPLAINT_ROUTER", "true")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", "123456:TEST_TOKEN")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", "TEST_WEBHOOK_SECRET_76")

    client = app_mod.app.test_client()

    # HTTP /api/ai/classify works when flag is True
    r_cls = client.post("/api/ai/classify", json={"text": "đơn 1234 chưa lên view"})
    assert r_cls.status_code == 200
    d_cls = r_cls.get_json()
    assert d_cls["intent"] == "khieu_nai"
    assert d_cls["order_id"] == "1234"

    # Webhook returns HTTP 200 immediately (non-blocking) while worker runs asynchronously
    done_ev = threading.Event()

    def slow_processor(update):
        time.sleep(0.25)
        done_ev.set()
        return {"handled": True}

    monkeypatch.setattr("services.telegram_customer_service.process_customer_telegram_update", slow_processor)

    t0 = time.monotonic()
    r_hook = client.post(
        "/api/telegram/customer-webhook",
        json={"update_id": 7601, "message": {"chat": {"id": 555123}, "text": "đơn 1234 chưa lên view"}},
        headers={"X-Telegram-Bot-Api-Secret-Token": "TEST_WEBHOOK_SECRET_76"},
    )
    elapsed = time.monotonic() - t0
    assert r_hook.status_code == 200
    assert r_hook.get_json().get("queued") is True
    assert elapsed < 0.2, f"Webhook blocked instead of returning 200 async! elapsed={elapsed:.3f}s"
    assert done_ev.wait(timeout=2.0), "Async background webhook worker did not complete"


def test_webhook_runs_synchronously_on_vercel_and_for_commands_and_callbacks(monkeypatch):
    """Vercel serverless freezes containers immediately after HTTP 200, so daemon threads die mid-flight."""
    monkeypatch.setenv("FEATURE_AI_TELEGRAM_COMPLAINT_ROUTER", "true")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", "123456:TEST_TOKEN")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", "TEST_WEBHOOK_SECRET_76")

    client = app_mod.app.test_client()
    calls = []

    def sync_processor(update):
        calls.append(update.get("update_id"))
        return {"handled": True, "action": "ok"}

    monkeypatch.setattr("services.telegram_customer_service.process_customer_telegram_update", sync_processor)
    hdrs = {"X-Telegram-Bot-Api-Secret-Token": "TEST_WEBHOOK_SECRET_76"}

    # 1. Non-serverless /start command runs synchronously (no daemon thread)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    r_cmd = client.post(
        "/api/telegram/customer-webhook",
        json={"update_id": 8001, "message": {"chat": {"id": 555123}, "text": "/start"}},
        headers=hdrs,
    )
    assert r_cmd.status_code == 200
    assert r_cmd.get_json().get("queued") is None
    assert r_cmd.get_json()["result"]["handled"] is True
    assert 8001 in calls

    # 2. Non-serverless callback_query runs synchronously
    r_cb = client.post(
        "/api/telegram/customer-webhook",
        json={"update_id": 8002, "callback_query": {"id": "cb1", "data": "shop:home", "from": {"id": 555123}}},
        headers=hdrs,
    )
    assert r_cb.status_code == 200
    assert r_cb.get_json().get("queued") is None
    assert 8002 in calls

    # 3. On Vercel serverless (VERCEL=1), even free-text AI messages MUST run synchronously
    monkeypatch.setenv("VERCEL", "1")
    r_vercel = client.post(
        "/api/telegram/customer-webhook",
        json={"update_id": 8003, "message": {"chat": {"id": 555123}, "text": "đơn 1234 chưa lên view"}},
        headers=hdrs,
    )
    assert r_vercel.status_code == 200
    assert r_vercel.get_json().get("queued") is None
    assert r_vercel.get_json()["result"]["handled"] is True
    assert 8003 in calls
