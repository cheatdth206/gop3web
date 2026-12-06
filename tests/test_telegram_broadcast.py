# -*- coding: utf-8 -*-
"""
Đợt C — Track 1 Tests:
  services/telegram_broadcast_service.py (100% mocked HTTP, isolated tmp_path SQLite DB, 0 ResourceWarning).
Covers:
  1. Subscriber registration, upsert, /mute -> /unmute, and audience statistics.
  2. Admin chat_id constant-time verification & zero secret hardcoding / zero token leakage.
  3. Campaign creation validation (http(s):// / Telegram file_id, XSS URL rejection, templates, reply markup).
  4. send_test_to_admin (sendMessage & sendPhoto).
  5. execute_campaign_batch: batch_size=25 pagination, anti-duplicate UniqueConstraint,
     403 Forbidden -> is_blocked=True, 429 retry_after (short retry <=2s & long PAUSED -> resume -> COMPLETED).
"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
import services.telegram_broadcast_service as bc_svc


class _MockTelegramResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {"ok": True, "result": {"message_id": 1}}

    def json(self):
        return self._payload


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "tg_broadcast_test.db"
    tmp_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    tmp_session_factory = sessionmaker(autocommit=False, autoflush=False, bind=tmp_engine)

    monkeypatch.setattr(models, "engine", tmp_engine)
    monkeypatch.setattr(models, "SessionLocal", tmp_session_factory)
    monkeypatch.setattr(models, "_DB_INITIALIZED", False)
    monkeypatch.setattr(models, "_DB_INITIALIZED_ENGINE_ID", None)
    models.init_db(force=True)

    try:
        yield tmp_session_factory
    finally:
        tmp_engine.dispose()


def test_subscriber_register_mute_unmute_and_audience_stats(isolated_db):
    s1 = bc_svc.register_or_update_subscriber("1001", username="@minh", first_name="Minh", zalo_phone="+84 912-345-678")
    assert s1["chat_id"] == "1001"
    assert s1["username"] == "minh"
    assert s1["zalo_phone"] == "0912345678"
    assert s1["is_subscribed"] is True
    assert s1["is_blocked"] is False

    # Upsert same chat_id updates cleanly
    s1_up = bc_svc.register_or_update_subscriber("1001", first_name="Minh VIP")
    assert s1_up["id"] == s1["id"]
    assert s1_up["first_name"] == "Minh VIP"
    assert s1_up["zalo_phone"] == "0912345678"

    bc_svc.register_or_update_subscriber("1002", username="lan", first_name="Lan")
    bc_svc.register_or_update_subscriber("1003", username="nam", first_name="Nam", zalo_phone="0988777666")

    # Mute 1002
    muted = bc_svc.set_subscriber_mute_status("1002", mute=True)
    assert muted["is_subscribed"] is False

    stats = bc_svc.get_broadcast_audience_stats()
    assert stats == {
        "total_subscribers": 3,
        "active_reachable": 2,
        "muted_count": 1,
        "blocked_count": 0,
        "with_zalo_count": 2,
    }

    # Unmute 1002 restores reachability
    unmuted = bc_svc.set_subscriber_mute_status("1002", mute=False)
    assert unmuted["is_subscribed"] is True
    assert unmuted["is_blocked"] is False
    assert bc_svc.get_broadcast_audience_stats()["active_reachable"] == 3


def test_admin_chat_auth_templates_validation_and_send_test(isolated_db, monkeypatch):
    monkeypatch.setenv("ADMIN_TELEGRAM_CHAT_ID", "999888777")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:FAKE_ADMIN_TOKEN_ABC")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", "654321:FAKE_CUST_TOKEN_XYZ")
    monkeypatch.setattr(bc_svc, "_load_cfg_safe", lambda cfg=None: {})

    assert bc_svc.is_authorized_admin_chat("999888777") is True
    assert bc_svc.is_authorized_admin_chat("111222333") is False
    assert bc_svc.is_authorized_admin_chat("") is False

    # Templates check
    assert {"giftcode", "flash_sale", "announcement"} <= set(bc_svc.BROADCAST_TEMPLATES.keys())
    for tpl in bc_svc.BROADCAST_TEMPLATES.values():
        assert tpl["cta_url"].startswith("https://dth206.vercel.app/")

    # XSS / invalid URLs rejected
    with pytest.raises(ValueError):
        bc_svc.create_campaign("Bad CTA", "Hello", cta_label="Click", cta_url="javascript:alert(1)")
    with pytest.raises(ValueError):
        bc_svc.create_campaign("Bad Photo", "Hello", photo_url="data:image/png;base64,abc")

    # Valid Telegram file_id & http(s) CTA accepted
    camp = bc_svc.create_campaign(
        title="Banner Sale",
        message_html="<b>Sale 20%</b> hôm nay!",
        photo_url="AgACAgUAAxkBAAIBamExampleFileId1234567890",
        cta_label="Mở ngay",
        cta_url="https://dth206.vercel.app/?tab=hotlike",
    )
    assert camp["status"] == "READY"
    assert camp["photo_url"].startswith("AgAC")

    markup = bc_svc.build_broadcast_reply_markup("Mở ngay", "https://dth206.vercel.app/", include_mute_button=True)
    assert markup["inline_keyboard"][0][0]["url"] == "https://dth206.vercel.app/"
    assert markup["inline_keyboard"][1][0]["callback_data"] == "sub:mute"

    # send_test_to_admin uses sendPhoto when photo_url is set
    captured_calls = []

    def fake_post(url, json=None, timeout=None):
        captured_calls.append((url, json))
        return _MockTelegramResponse(200, {"ok": True, "result": {"message_id": 77}})

    test_res = bc_svc.send_test_to_admin(campaign_id=camp["id"], http_post=fake_post)
    assert test_res["ok"] is True and test_res["sent"] is True
    assert len(captured_calls) == 1
    assert captured_calls[0][0].endswith("/sendPhoto")
    assert captured_calls[0][1]["chat_id"] == "999888777"
    assert "[BẢN GỬI THỬ ADMIN]" in captured_calls[0][1]["caption"]

    # Error scrubbing must never leak token
    def broken_post(url, json=None, timeout=None):
        raise RuntimeError(f"Failed calling {url}")

    err_res = bc_svc.send_test_to_admin(campaign_id=camp["id"], http_post=broken_post)
    assert err_res["ok"] is False
    assert "FAKE_ADMIN_TOKEN_ABC" not in err_res["error"]


def test_execute_campaign_batch_pagination_anti_duplicate_and_403_blocked(isolated_db, monkeypatch):
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", "654321:FAKE_CUST_TOKEN_XYZ")
    monkeypatch.setattr(bc_svc, "_load_cfg_safe", lambda cfg=None: {})

    # Register 32 active subscribers + 1 muted subscriber (must be skipped)
    for i in range(1, 33):
        bc_svc.register_or_update_subscriber(f"chat_{i:02d}", first_name=f"User {i}")
    bc_svc.register_or_update_subscriber("chat_muted", first_name="Muted")
    bc_svc.set_subscriber_mute_status("chat_muted", mute=True)

    camp = bc_svc.create_campaign(
        title="Batch 32 Users",
        message_html="<b>Thông báo mới</b>",
        cta_label="Xem ngay",
        cta_url="https://dth206.vercel.app/",
    )
    assert camp["total_targets"] == 32

    sent_chat_ids = []

    def fake_post(url, json=None, timeout=None):
        cid = json["chat_id"]
        sent_chat_ids.append(cid)
        if cid in ("chat_03", "chat_10"):
            return _MockTelegramResponse(403, {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked by the user"})
        if cid == "chat_05":
            return _MockTelegramResponse(400, {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"})
        return _MockTelegramResponse(200, {"ok": True, "result": {"message_id": 100}})

    # Batch 1: 25 recipients -> PARTIAL, 7 remaining
    res1 = bc_svc.execute_campaign_batch(camp["id"], batch_size=25, delay_seconds=0.0, http_post=fake_post)
    assert res1["ok"] is True
    assert res1["batch_sent"] == 22
    assert res1["batch_blocked"] == 2
    assert res1["batch_failed"] == 1
    assert res1["remaining_count"] == 7
    assert res1["has_more"] is True
    assert res1["campaign"]["status"] == "PARTIAL"
    assert "chat_muted" not in sent_chat_ids

    # Verify chat_03 & chat_10 auto-marked is_blocked=True in DB
    stats = bc_svc.get_broadcast_audience_stats()
    assert stats["blocked_count"] == 2
    assert stats["active_reachable"] == 30

    # Batch 2 (resume): remaining 7 recipients -> COMPLETED
    res2 = bc_svc.execute_campaign_batch(camp["id"], batch_size=25, delay_seconds=0.0, http_post=fake_post)
    assert res2["ok"] is True
    assert res2["batch_sent"] == 7
    assert res2["remaining_count"] == 0
    assert res2["has_more"] is False
    assert res2["campaign"]["status"] == "COMPLETED"
    assert res2["campaign"]["completed_at"] is not None
    assert res2["campaign"]["sent_count"] == 29
    assert res2["campaign"]["blocked_count"] == 2
    assert res2["campaign"]["failed_count"] == 1

    # Anti-duplicate: every chat_id received AT MOST ONE attempt across both batches
    assert len(sent_chat_ids) == 32
    assert len(set(sent_chat_ids)) == 32

    # Calling batch 3 on COMPLETED campaign sends 0 additional messages
    res3 = bc_svc.execute_campaign_batch(camp["id"], batch_size=25, delay_seconds=0.0, http_post=fake_post)
    assert res3["ok"] is True
    assert res3["already_completed"] is True
    assert len(sent_chat_ids) == 32


def test_execute_campaign_batch_429_short_retry_and_long_pause_resume(isolated_db, monkeypatch):
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", "654321:FAKE_CUST_TOKEN_XYZ")
    monkeypatch.setattr(bc_svc, "_load_cfg_safe", lambda cfg=None: {})

    sleeps = []
    monkeypatch.setattr(bc_svc.time, "sleep", lambda sec: sleeps.append(sec))

    for i in range(1, 5):
        bc_svc.register_or_update_subscriber(f"rl_chat_{i}", first_name=f"RL {i}")

    camp = bc_svc.create_campaign(title="Rate Limit Test", message_html="Hello RL")
    attempts = {}

    def fake_post(url, json=None, timeout=None):
        cid = json["chat_id"]
        attempts[cid] = attempts.get(cid, 0) + 1
        # Short retry_after=1 on rl_chat_2 -> retries once automatically and succeeds
        if cid == "rl_chat_2" and attempts[cid] == 1:
            return _MockTelegramResponse(
                429,
                {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 1}},
            )
        # Long retry_after=15 on rl_chat_3 first hit -> pauses campaign cleanly without dropping rl_chat_3
        if cid == "rl_chat_3" and attempts[cid] == 1:
            return _MockTelegramResponse(
                429,
                {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 15}},
            )
        return _MockTelegramResponse(200, {"ok": True, "result": {"message_id": 200}})

    # First run: rl_chat_1 OK, rl_chat_2 429(1s)->sleep(1)->retry OK, rl_chat_3 429(15s)->PAUSED
    r1 = bc_svc.execute_campaign_batch(camp["id"], batch_size=25, delay_seconds=0.0, http_post=fake_post)
    assert r1["ok"] is True
    assert r1["rate_limited"] is True
    assert r1["retry_after"] == 15
    assert r1["campaign"]["status"] == "PAUSED"
    assert r1["batch_sent"] == 2
    assert r1["remaining_count"] == 2  # rl_chat_3 & rl_chat_4 still pending
    assert r1["has_more"] is True
    assert 1.0 in sleeps

    # Resume after cooldown: sends to rl_chat_3 & rl_chat_4 -> COMPLETED
    r2 = bc_svc.execute_campaign_batch(camp["id"], batch_size=25, delay_seconds=0.0, http_post=fake_post)
    assert r2["ok"] is True
    assert r2["rate_limited"] is False
    assert r2["batch_sent"] == 2
    assert r2["remaining_count"] == 0
    assert r2["has_more"] is False
    assert r2["campaign"]["status"] == "COMPLETED"
    assert r2["campaign"]["sent_count"] == 4

    # Cancel campaign helper check
    c2 = bc_svc.create_campaign(title="Cancel Me", message_html="Draft")
    cancelled = bc_svc.cancel_campaign(c2["id"])
    assert cancelled["status"] == "CANCELLED"
    r_after_cancel = bc_svc.execute_campaign_batch(c2["id"], http_post=fake_post)
    assert r_after_cancel["ok"] is False


def test_backfill_sessions_to_subscribers_and_empty_audience_error(isolated_db, monkeypatch):
    import services.telegram_customer_service as cust_svc

    monkeypatch.delenv("CUSTOMER_TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("CUSTOMER_TELEGRAM_BOT_USERNAME", raising=False)
    monkeypatch.setattr(bc_svc, "_load_cfg_safe", lambda cfg=None: {})

    # 1. Create empty-audience campaign -> execute_campaign_batch returns clear error if missing token or 0 recipients
    c_empty = bc_svc.create_campaign(title="No Users Yet", message_html="Test empty")
    assert c_empty["total_targets"] == 0

    res_no_tok = bc_svc.execute_campaign_batch(c_empty["id"])
    assert res_no_tok["ok"] is False
    assert "Token" in res_no_tok["error"]

    # Configure token via DB AppConfig (Setting) -> unified config reads DB first
    db = isolated_db()
    try:
        cust_svc._write_db_settings_map(
            {
                cust_svc.SETTING_KEY_BOT_TOKEN: "888777666:DB_CFG_TEST_TOKEN_4321",
                cust_svc.SETTING_KEY_BOT_USERNAME: "https://t.me/@huonglyai_bot",
            },
            db=db,
        )
        cfg = cust_svc.get_customer_bot_config(db=db)
        assert cfg["token"] == "888777666:DB_CFG_TEST_TOKEN_4321"
        assert cfg["token_source"] == "db"
        assert cfg["token_masked"] == "••••••••4321"
        assert cfg["bot_username"] == "huonglyai_bot"
    finally:
        db.close()

    res_zero_subs = bc_svc.execute_campaign_batch(c_empty["id"])
    assert res_zero_subs["ok"] is False
    assert "người nhận" in res_zero_subs["error"].lower() or "subscriber" in res_zero_subs["msg"].lower()

    # 2. Seed TelegramCustomerSession rows and test idempotent backfill
    db = isolated_db()
    try:
        db.add(models.TelegramCustomerSession(chat_id="30001", state="IDLE", draft_json="{}", zalo_phone="0911223344"))
        db.add(models.TelegramCustomerSession(chat_id="30002", state="IDLE", draft_json="{}", zalo_phone="+84922334455"))
        db.commit()
    finally:
        db.close()

    bf1 = bc_svc.backfill_subscribers_from_sessions()
    assert bf1["ok"] is True
    assert bf1["inserted"] == 2

    bf2 = bc_svc.backfill_subscribers_from_sessions()
    assert bf2["ok"] is True
    assert bf2["inserted"] == 0

    stats = bc_svc.get_broadcast_audience_stats()
    assert stats["total_subscribers"] == 2
    assert stats["active_reachable"] == 2
    assert stats["with_zalo_count"] == 2

