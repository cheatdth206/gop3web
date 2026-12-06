"""
Phase 17B — Track 2D Regression Suite for Customer Telegram Order Bot:
1. Strict credential isolation from Admin Bot (`CUSTOMER_TELEGRAM_BOT_TOKEN` &
   `CUSTOMER_TELEGRAM_WEBHOOK_SECRET` ONLY; zero fallback to `TELEGRAM_BOT_TOKEN`;
   zero token/secret exposure on `GET /api/telegram/customer-webhook`).
2. Webhook secret verification via `X-Telegram-Bot-Api-Secret-Token` (`hmac.compare_digest`):
   503 when unconfigured, 403 on missing/wrong secret, 200 on valid secret, 400 on bad JSON.
3. Persistent DB state machine (`models.TelegramCustomerSession`, 0 RAM state):
   - `/start` & `/cancel` + Inline Keyboard main menu
   - Liên Quân UID lookup (`services.partners.fetch_mother_uid_profile`), 0 `autonhanh` leak
   - Full TikTok checkout flow: paste TikTok link from IDLE -> Inline Keyboard package select ->
     invalid Zalo re-prompt (draft preserved) -> valid Zalo -> real `models.Order` created ->
     `sendPhoto` VietQR sent directly in chat -> session reset to `IDLE`
   - `sendPhoto` error graceful fallback to `sendMessage`
   - Firewall enforcement (`services.firewall_service.check_firewall_block`) blocks checkout & writes 0 orders
   - Order status lookup shortcut (`#TT...`)

All tests run against an isolated WAL SQLite DB in `tmp_path` (0 production DB touches,
0 `gop3web/data/*` writes, 0 outbound network requests, 0 ResourceWarnings).
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
import sys
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_module  # noqa: E402
import models  # noqa: E402
import services.bank as bank_svc  # noqa: E402
import services.firewall_service as fw_svc  # noqa: E402
import services.partners as partners_svc  # noqa: E402
import services.telegram_bot as admin_tg_svc  # noqa: E402
import services.telegram_customer_service as cust_bot_svc  # noqa: E402


CUST_TOKEN = "999000111:TEST_CUSTOMER_BOT_ONLY_TOKEN_XYZ"
CUST_SECRET = "cust_wh_secret_987654321"
ADMIN_TOKEN = "111222333:ADMIN_BOT_SHOULD_NEVER_BE_USED"
TINY_PNG_B64 = base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
).decode("ascii")


@pytest.fixture
def bot_env(tmp_path, monkeypatch):
    """Isolated WAL SQLite DB + mocked Telegram Bot API transport + Flask test client."""
    db_file = tmp_path / "phase17b_customer_bot.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    temp_engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(temp_engine, "connect")
    def _pragmas(dbapi_conn, _rec):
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
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))

    models.Base.metadata.create_all(bind=temp_engine)
    fw_svc.invalidate_firewall_cache()

    # Configure isolated customer bot credentials AND distinct admin bot token to verify strict isolation
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", ADMIN_TOKEN)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "admin_secret_must_not_work")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", CUST_TOKEN)
    monkeypatch.setenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", CUST_SECRET)

    # Capture all outbound HTTP calls made by telegram_customer_service
    tg_calls: list[dict] = []
    fail_send_photo = {"flag": False}

    def _fake_pooled_post(url, *, json=None, data=None, files=None, requests_mod=None, timeout=None, **kw):
        method = str(url).rsplit("/", 1)[-1]
        tg_calls.append({
            "url": str(url),
            "method": method,
            "json": json,
            "data": data,
            "files": files,
        })
        resp = MagicMock()
        if method == "sendPhoto" and fail_send_photo["flag"]:
            resp.status_code = 500
            resp.content = b'{"ok":false,"description":"Simulated photo upload failure"}'
            resp.json.return_value = {"ok": False, "description": "Simulated photo upload failure"}
            return resp
        resp.status_code = 200
        resp.content = b'{"ok":true,"result":{"message_id":1}}'
        resp.json.return_value = {"ok": True, "result": {"message_id": 1}}
        return resp

    monkeypatch.setattr(cust_bot_svc, "pooled_post", _fake_pooled_post)
    monkeypatch.setattr(admin_tg_svc, "notify_new_order", lambda *a, **kw: None)

    app_module.app.config["TESTING"] = True
    client = app_module.app.test_client()
    try:
        yield {
            "client": client,
            "session_factory": temp_session_local,
            "tg_calls": tg_calls,
            "fail_send_photo": fail_send_photo,
        }
    finally:
        fw_svc.invalidate_firewall_cache()
        temp_session_local.remove()
        temp_engine.dispose()


def _wh_headers(secret: str | None = CUST_SECRET) -> dict:
    if secret is None:
        return {}
    return {"X-Telegram-Bot-Api-Secret-Token": secret}


def _msg_update(chat_id: int, text: str) -> dict:
    return {
        "update_id": 1001,
        "message": {
            "message_id": 10,
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": chat_id, "first_name": "Tester"},
            "text": text,
        },
    }


def _cb_update(chat_id: int, cb_data: str, cb_id: str = "cb_001") -> dict:
    return {
        "update_id": 1002,
        "callback_query": {
            "id": cb_id,
            "from": {"id": chat_id, "first_name": "Tester"},
            "message": {
                "message_id": 11,
                "chat": {"id": chat_id, "type": "private"},
            },
            "data": cb_data,
        },
    }


# ==============================================================================
# 1. ISOLATION & WEBHOOK SECRET VERIFICATION
# ==============================================================================


def test_isolation_from_admin_bot_and_status_no_leak(bot_env, monkeypatch):
    client = bot_env["client"]

    # Configured status NEVER leaks token or secret values
    r_ok = client.get("/api/telegram/customer-webhook")
    assert r_ok.status_code == 200
    body = r_ok.get_json()
    assert body["configured"] is True
    assert body["has_token"] is True
    assert body["has_webhook_secret"] is True
    assert body["webhook_path"] == "/api/telegram/customer-webhook"
    raw_txt = r_ok.get_data(as_text=True)
    assert CUST_TOKEN not in raw_txt
    assert CUST_SECRET not in raw_txt
    assert ADMIN_TOKEN not in raw_txt

    # Clear CUSTOMER_* env vars while keeping TELEGRAM_BOT_TOKEN set -> MUST stay unconfigured (no fallback!)
    monkeypatch.delenv("CUSTOMER_TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", raising=False)

    st = cust_bot_svc.get_customer_bot_status()
    assert st == {
        "configured": False,
        "has_token": False,
        "has_webhook_secret": False,
        "webhook_path": "/api/telegram/customer-webhook",
    }

    r_unconf = client.post("/api/telegram/customer-webhook", json=_msg_update(500, "/start"))
    assert r_unconf.status_code == 503
    unconf_json = r_unconf.get_json()
    assert unconf_json["ok"] is False
    assert unconf_json["error"] == "missing_token"


def test_webhook_secret_token_enforcement(bot_env, monkeypatch):
    client = bot_env["client"]

    # 1. Manual webhook mode (no strict lock in DB, even with or without env secret):
    #    - Omitting X-Telegram-Bot-Api-Secret-Token MUST still process valid Telegram update (no 403/503 trap!)
    monkeypatch.delenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", raising=False)
    r_no_sec_env = client.post("/api/telegram/customer-webhook", json=_msg_update(100, "/start"))
    assert r_no_sec_env.status_code == 200
    assert r_no_sec_env.get_json()["result"]["action"] == "start"

    monkeypatch.setenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", CUST_SECRET)
    r_manual_no_hdr = client.post("/api/telegram/customer-webhook", json=_msg_update(101, "/start"))
    assert r_manual_no_hdr.status_code == 200
    assert r_manual_no_hdr.get_json()["result"]["action"] == "start"

    # 2. If caller supplies an invalid secret header while secret is configured -> ALWAYS 403
    assert client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(101, "/start"),
        headers=_wh_headers("admin_secret_must_not_work"),
    ).status_code == 403
    assert client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(101, "/start"),
        headers=_wh_headers("wrong-secret"),
    ).status_code == 403

    # 3. Strict mode locked in DB (after 1-click webhook sync): missing header -> 403
    db = bot_env["session_factory"]()
    try:
        cust_bot_svc._write_db_settings_map({cust_bot_svc.SETTING_KEY_WEBHOOK_STRICT: "1"}, db=db)
    finally:
        db.close()

    assert client.post("/api/telegram/customer-webhook", json=_msg_update(101, "/start")).status_code == 403
    assert client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(101, "/start"),
        headers=_wh_headers("wrong-secret"),
    ).status_code == 403

    # Valid secret + invalid JSON payload -> 400 (never 500)
    assert client.post(
        "/api/telegram/customer-webhook",
        json=["not", "a", "dict"],
        headers=_wh_headers(),
    ).status_code == 400

    # Valid secret + /start -> 200
    bot_env["tg_calls"].clear()
    r_valid = client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(101, "/start"),
        headers=_wh_headers(),
    )
    assert r_valid.status_code == 200
    assert r_valid.get_json()["result"]["action"] == "start"

    # Verify outbound call used ONLY CUSTOMER_TELEGRAM_BOT_TOKEN (never ADMIN_TOKEN)
    assert len(bot_env["tg_calls"]) == 1
    assert f"/bot{CUST_TOKEN}/sendMessage" in bot_env["tg_calls"][0]["url"]
    assert ADMIN_TOKEN not in bot_env["tg_calls"][0]["url"]


# ==============================================================================
# 2. /START, /CANCEL & LIÊN QUÂN UID LOOKUP FLOW
# ==============================================================================


def test_start_cancel_and_lq_uid_lookup_scrubs_partner_names(bot_env, monkeypatch):
    client = bot_env["client"]
    tg_calls = bot_env["tg_calls"]
    chat_id = 777001

    # /start shows main Inline Keyboard with 5 menu buttons
    r_start = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "/start"), headers=_wh_headers())
    assert r_start.status_code == 200
    kb = tg_calls[-1]["json"]["reply_markup"]["inline_keyboard"]
    btn_texts = [row[0]["text"] for row in kb]
    assert any("UID Liên Quân" in t for t in btn_texts)
    assert any("TikTok" in t for t in btn_texts)
    assert any("Đặt Đơn Nhanh" in t for t in btn_texts)
    assert any("GiftCode" in t for t in btn_texts)
    assert any("Tắt Thông Báo KM" in t for t in btn_texts)
    assert any("Hỗ trợ" in t for t in btn_texts)

    # Tap "Tra cứu UID Liên Quân" -> DB state moves to AWAITING_LQ_UID
    r_menu = client.post("/api/telegram/customer-webhook", json=_cb_update(chat_id, "menu:lq_uid"), headers=_wh_headers())
    assert r_menu.status_code == 200
    db = bot_env["session_factory"]()
    try:
        sess_row = db.query(models.TelegramCustomerSession).filter_by(chat_id=str(chat_id)).first()
        assert sess_row is not None and sess_row.state == cust_bot_svc.STATE_AWAITING_LQ_UID
    finally:
        db.close()

    # Invalid UID stays in AWAITING_LQ_UID
    r_bad_uid = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "abc123"), headers=_wh_headers())
    assert r_bad_uid.status_code == 200
    assert r_bad_uid.get_json()["result"]["action"] == "lq_uid_invalid"

    # Mock LQ lookup returning partner brand string to verify scrubbing
    monkeypatch.setattr(
        partners_svc,
        "fetch_mother_uid_profile",
        lambda uid, mode="fire": {
            "ok": True,
            "uid": uid,
            "player_name": "Chiến Thần AutoNhanh",
            "hot": 12800,
            "rank": "Chiến Tướng",
        },
    )

    r_uid = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "841234567890"), headers=_wh_headers())
    assert r_uid.status_code == 200
    res_uid = r_uid.get_json()["result"]
    assert res_uid["action"] == "lq_uid_found"
    assert res_uid["state"] == cust_bot_svc.STATE_AWAITING_PACKAGE

    sent_msg = tg_calls[-1]["json"]["text"]
    assert "841234567890" in sent_msg
    assert "12800" in sent_msg
    assert "autonhanh" not in sent_msg.lower()
    # Offers Inline buttons to place Tăng Hot order right away
    pkg_kb = tg_calls[-1]["json"]["reply_markup"]["inline_keyboard"]
    assert any(btn["callback_data"].startswith("pkg:sel:") for row in pkg_kb for btn in row)

    # /cancel resets session to IDLE and clears draft
    r_cancel = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "/cancel"), headers=_wh_headers())
    assert r_cancel.status_code == 200
    db = bot_env["session_factory"]()
    try:
        sess_row = db.query(models.TelegramCustomerSession).filter_by(chat_id=str(chat_id)).first()
        assert sess_row.state == cust_bot_svc.STATE_IDLE
        assert sess_row.get_draft() == {}
    finally:
        db.close()


# ==============================================================================
# 3. FULL TIKTOK ORDER FLOW -> REAL DB ORDER -> SENDPHOTO VIETQR -> IDLE RESET
# ==============================================================================


def test_full_tiktok_order_flow_creates_real_order_and_sends_vietqr_photo(bot_env, monkeypatch):
    client = bot_env["client"]
    tg_calls = bot_env["tg_calls"]
    chat_id = 888002
    tiktok_link = "https://vt.tiktok.com/ZSY998877/"

    qr_calls = []

    def _fake_qr(amount, order_code):
        qr_calls.append((amount, order_code))
        return {
            "qr_url": f"data:image/png;base64,{TINY_PNG_B64}",
            "bank_name": "BVBank - ZaloPay",
            "bank_number": "99ZP24261M43061759",
            "bank_holder_name": "ZALOPAY_DINH TUAN HUNG",
        }

    monkeypatch.setattr(bank_svc, "create_zalopay_qr", _fake_qr)

    # Step 1: Paste TikTok link directly from IDLE -> shows Inline Keyboard of TikTok packages
    r1 = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, tiktok_link), headers=_wh_headers())
    assert r1.status_code == 200
    assert r1.get_json()["result"]["action"] == "tiktok_packages_shown"
    assert r1.get_json()["result"]["state"] == cust_bot_svc.STATE_AWAITING_PACKAGE
    pkg_kb = tg_calls[-1]["json"]["reply_markup"]["inline_keyboard"]
    first_cb = pkg_kb[0][0]["callback_data"]
    assert first_cb == "pkg:sel:0"

    # Step 2: Click package button -> state transitions to AWAITING_ZALO
    r2 = client.post("/api/telegram/customer-webhook", json=_cb_update(chat_id, first_cb), headers=_wh_headers())
    assert r2.status_code == 200
    assert r2.get_json()["result"]["action"] == "awaiting_zalo"
    assert r2.get_json()["result"]["state"] == cust_bot_svc.STATE_AWAITING_ZALO

    # Step 3: Invalid Zalo phone -> re-prompts cleanly, preserves AWAITING_ZALO & writes 0 orders
    for bad_phone in ("12345", "0987654321", "khong-phai-sdt"):
        r_bad = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, bad_phone), headers=_wh_headers())
        assert r_bad.status_code == 200
        assert r_bad.get_json()["result"]["action"] == "zalo_invalid"
        assert r_bad.get_json()["result"]["state"] == cust_bot_svc.STATE_AWAITING_ZALO

    db_mid = bot_env["session_factory"]()
    try:
        assert db_mid.query(models.Order).count() == 0
    finally:
        db_mid.close()

    # Step 4: Valid VN Zalo phone -> creates real DB Order + calls sendPhoto with VietQR PNG + resets to IDLE
    r3 = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "0916778899"), headers=_wh_headers())
    assert r3.status_code == 200
    res3 = r3.get_json()["result"]
    assert res3["action"] == "order_created"
    assert res3["photo_sent"] is True
    assert res3["state"] == cust_bot_svc.STATE_IDLE
    oid = res3["order_id"]
    assert oid.startswith("TT")

    # Verify create_zalopay_qr called once for the created order
    assert len(qr_calls) == 1
    assert qr_calls[0][1] == oid

    # Verify sendPhoto called with multipart PNG + complete payment caption & 0 partner brand leaks
    photo_calls = [c for c in tg_calls if c["method"] == "sendPhoto"]
    assert len(photo_calls) == 1
    pc = photo_calls[0]
    assert f"/bot{CUST_TOKEN}/sendPhoto" in pc["url"]
    assert pc["files"] is not None and "photo" in pc["files"]
    caption = pc["data"]["caption"]
    assert oid in caption
    assert "99ZP24261M43061759" in caption
    for forbidden in ("autonhanh", "tangtim", "tikwm"):
        assert forbidden not in caption.lower()

    # Verify DB Order + DB TelegramCustomerSession reset
    db = bot_env["session_factory"]()
    try:
        ord_row = db.get(models.Order, oid)
        assert ord_row is not None
        assert ord_row.status == "PENDING"
        assert ord_row.service_type == "mxh"
        assert ord_row.zalo == "0916778899"
        assert ord_row.amount > 0
        assert "vt.tiktok.com" in (ord_row.link or "")

        sess_row = db.query(models.TelegramCustomerSession).filter_by(chat_id=str(chat_id)).first()
        assert sess_row.state == cust_bot_svc.STATE_IDLE
        assert sess_row.get_draft() == {}
        assert sess_row.zalo_phone == "0916778899"
    finally:
        db.close()

    # Step 5: Order lookup shortcut (#TT...) works cleanly in IDLE
    r_lu = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, f"#{oid}"), headers=_wh_headers())
    assert r_lu.status_code == 200
    assert r_lu.get_json()["result"]["action"] == "order_lookup"
    assert r_lu.get_json()["result"]["found"] is True
    assert oid in tg_calls[-1]["json"]["text"]


def test_sendphoto_failure_gracefully_falls_back_to_sendmessage(bot_env, monkeypatch):
    client = bot_env["client"]
    tg_calls = bot_env["tg_calls"]
    bot_env["fail_send_photo"]["flag"] = True
    chat_id = 888003

    monkeypatch.setattr(
        bank_svc,
        "create_zalopay_qr",
        lambda amount, code: {"qr_url": f"https://img.vietqr.io/image/970454-99ZP-compact2.png?addInfo={code}"},
    )

    client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "https://www.tiktok.com/@ok/video/123"), headers=_wh_headers())
    client.post("/api/telegram/customer-webhook", json=_cb_update(chat_id, "pkg:sel:0"), headers=_wh_headers())
    r_done = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "0917889900"), headers=_wh_headers())
    assert r_done.status_code == 200
    res = r_done.get_json()["result"]
    assert res["action"] == "order_created"
    assert res["photo_sent"] is False
    # Verify sendPhoto was attempted AND fallback sendMessage sent the payment caption!
    assert tg_calls[-2]["method"] == "sendPhoto"
    assert tg_calls[-1]["method"] == "sendMessage"
    assert res["order_id"] in tg_calls[-1]["json"]["text"]


# ==============================================================================
# 4. FIREWALL ENFORCEMENT ON CUSTOMER BOT CHECKOUT
# ==============================================================================


def test_customer_bot_blocks_checkout_when_firewall_matches(bot_env):
    client = bot_env["client"]
    tg_calls = bot_env["tg_calls"]
    chat_id = 888004

    db = bot_env["session_factory"]()
    try:
        fw_svc.add_firewall_rule("phone", "0918889900", reason="SĐT spam bị tường lửa chặn 24h", duration_hours=24, db=db)
    finally:
        db.close()

    client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "https://www.tiktok.com/@spam/video/999"), headers=_wh_headers())
    client.post("/api/telegram/customer-webhook", json=_cb_update(chat_id, "pkg:sel:0"), headers=_wh_headers())
    r_blk = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "0918889900"), headers=_wh_headers())
    assert r_blk.status_code == 200
    res_blk = r_blk.get_json()["result"]
    assert res_blk["action"] == "firewall_blocked"
    assert res_blk["blocked"] is True
    assert res_blk["state"] == cust_bot_svc.STATE_IDLE

    # Zero sendPhoto calls, clear block reply, 0 orders in DB, session reset to IDLE
    assert not any(c["method"] == "sendPhoto" for c in tg_calls)
    assert "tường lửa" in tg_calls[-1]["json"]["text"].lower()

    db = bot_env["session_factory"]()
    try:
        assert db.query(models.Order).count() == 0
        sess_row = db.query(models.TelegramCustomerSession).filter_by(chat_id=str(chat_id)).first()
        assert sess_row.state == cust_bot_svc.STATE_IDLE
        assert sess_row.get_draft() == {}
    finally:
        db.close()

    # Also verify target-based firewall rule blocks a clean Zalo phone
    chat_id_2 = 888005
    db = bot_env["session_factory"]()
    try:
        fw_svc.add_firewall_rule("target", "https://www.tiktok.com/@badtarget/video/777", reason="Link bị chặn", duration_hours=None, db=db)
    finally:
        db.close()

    client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id_2, "https://www.tiktok.com/@badtarget/video/777"), headers=_wh_headers())
    client.post("/api/telegram/customer-webhook", json=_cb_update(chat_id_2, "pkg:sel:0"), headers=_wh_headers())
    r_blk2 = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id_2, "0912334455"), headers=_wh_headers())
    assert r_blk2.status_code == 200
    assert r_blk2.get_json()["result"]["action"] == "firewall_blocked"


def test_lq_uid_to_hotlike_order_creation_and_zalo_reuse(bot_env, monkeypatch):
    client = bot_env["client"]
    tg_calls = bot_env["tg_calls"]
    chat_id = 888006

    monkeypatch.setattr(
        partners_svc,
        "fetch_mother_uid_profile",
        lambda uid, mode="fire": {"ok": True, "uid": uid, "player_name": "Krixi VIP", "hot": 3200},
    )
    monkeypatch.setattr(
        bank_svc,
        "create_zalopay_qr",
        lambda amount, code: {"qr_url": f"data:image/png;base64,{TINY_PNG_B64}", "bank_name": "BVBank"},
    )

    # Send 12-digit UID straight from IDLE -> lookup -> select Hotlike package -> Zalo -> HL order + sendPhoto
    r1 = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "991122334455"), headers=_wh_headers())
    assert r1.status_code == 200 and r1.get_json()["result"]["action"] == "lq_uid_found"
    r2 = client.post("/api/telegram/customer-webhook", json=_cb_update(chat_id, "pkg:sel:0"), headers=_wh_headers())
    assert r2.status_code == 200 and r2.get_json()["result"]["state"] == cust_bot_svc.STATE_AWAITING_ZALO
    r3 = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "0919001122"), headers=_wh_headers())
    assert r3.status_code == 200
    res3 = r3.get_json()["result"]
    assert res3["action"] == "order_created"
    assert res3["service_type"] == "hotlike"
    assert res3["order_id"].startswith("HL")
    assert res3["photo_sent"] is True
    assert any(c["method"] == "sendPhoto" for c in tg_calls)


# ==============================================================================
# 5. BROADCAST SUBSCRIBER AUTO-SYNC, ZALO LINKING & /MUTE / SUB:MUTE / /UNMUTE
# ==============================================================================


def test_customer_bot_auto_registers_subscriber_syncs_zalo_and_mute_unmute(bot_env, monkeypatch):
    client = bot_env["client"]
    tg_calls = bot_env["tg_calls"]
    chat_id = 999123

    monkeypatch.setattr(
        bank_svc,
        "create_zalopay_qr",
        lambda amount, code: {
            "qr_url": f"data:image/png;base64,{TINY_PNG_B64}",
            "bank_name": "BVBank - ZaloPay",
            "bank_number": "99ZP24261M43061759",
            "bank_holder_name": "ZALOPAY_DINH TUAN HUNG",
        },
    )

    # 1. /start automatically creates TelegramSubscriber with username & first_name and is_subscribed=True
    start_upd = {
        "update_id": 2001,
        "message": {
            "message_id": 20,
            "chat": {"id": chat_id, "type": "private", "username": "khach_vip_99", "first_name": "Minh"},
            "from": {"id": chat_id, "username": "khach_vip_99", "first_name": "Minh"},
            "text": "/start",
        },
    }
    r_start = client.post("/api/telegram/customer-webhook", json=start_upd, headers=_wh_headers())
    assert r_start.status_code == 200

    db = bot_env["session_factory"]()
    try:
        sub = db.query(models.TelegramSubscriber).filter_by(chat_id=str(chat_id)).first()
        assert sub is not None
        assert sub.username == "khach_vip_99"
        assert sub.first_name == "Minh"
        assert sub.is_subscribed is True
        assert sub.is_blocked is False
        assert sub.zalo_phone == ""
        assert sub.last_active_at is not None
    finally:
        db.close()

    # 2. Valid Zalo during checkout updates TelegramSubscriber.zalo_phone automatically
    client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(chat_id, "https://www.tiktok.com/@vip/video/555666"),
        headers=_wh_headers(),
    )
    client.post(
        "/api/telegram/customer-webhook",
        json=_cb_update(chat_id, "pkg:sel:0"),
        headers=_wh_headers(),
    )
    r_ord = client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(chat_id, "0934567890"),
        headers=_wh_headers(),
    )
    assert r_ord.status_code == 200
    assert r_ord.get_json()["result"]["action"] == "order_created"

    db = bot_env["session_factory"]()
    try:
        sub = db.query(models.TelegramSubscriber).filter_by(chat_id=str(chat_id)).first()
        assert sub is not None
        assert sub.zalo_phone == "0934567890"
        assert sub.is_subscribed is True
    finally:
        db.close()

    # 3. /mute command disables promotional broadcasts & offers inline `sub:unmute` button
    r_mute = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "/mute"), headers=_wh_headers())
    assert r_mute.status_code == 200
    res_mute = r_mute.get_json()["result"]
    assert res_mute["action"] == "subscriber_muted"
    assert res_mute["is_subscribed"] is False
    mute_kb = tg_calls[-1]["json"]["reply_markup"]["inline_keyboard"]
    assert any(btn.get("callback_data") == "sub:unmute" for row in mute_kb for btn in row)

    db = bot_env["session_factory"]()
    try:
        sub = db.query(models.TelegramSubscriber).filter_by(chat_id=str(chat_id)).first()
        assert sub.is_subscribed is False
        # Simulate previously blocked flag to verify /unmute clears is_blocked too
        sub.is_blocked = True
        db.commit()
    finally:
        db.close()

    # 4. /unmute command re-enables broadcasts & clears is_blocked
    r_unmute = client.post("/api/telegram/customer-webhook", json=_msg_update(chat_id, "/unmute"), headers=_wh_headers())
    assert r_unmute.status_code == 200
    res_unmute = r_unmute.get_json()["result"]
    assert res_unmute["action"] == "subscriber_unmuted"
    assert res_unmute["is_subscribed"] is True
    unmute_kb = tg_calls[-1]["json"]["reply_markup"]["inline_keyboard"]
    assert any(btn.get("callback_data") == "sub:mute" for row in unmute_kb for btn in row)

    db = bot_env["session_factory"]()
    try:
        sub = db.query(models.TelegramSubscriber).filter_by(chat_id=str(chat_id)).first()
        assert sub.is_subscribed is True
        assert sub.is_blocked is False
    finally:
        db.close()

    # 5. Inline callback `sub:mute` -> disables, and `sub:unmute` -> re-enables
    r_cb_mute = client.post("/api/telegram/customer-webhook", json=_cb_update(chat_id, "sub:mute"), headers=_wh_headers())
    assert r_cb_mute.status_code == 200
    assert r_cb_mute.get_json()["result"]["action"] == "subscriber_muted"

    db = bot_env["session_factory"]()
    try:
        assert db.query(models.TelegramSubscriber).filter_by(chat_id=str(chat_id)).first().is_subscribed is False
    finally:
        db.close()

    r_cb_unmute = client.post("/api/telegram/customer-webhook", json=_cb_update(chat_id, "sub:unmute"), headers=_wh_headers())
    assert r_cb_unmute.status_code == 200
    assert r_cb_unmute.get_json()["result"]["action"] == "subscriber_unmuted"

    db = bot_env["session_factory"]()
    try:
        sub = db.query(models.TelegramSubscriber).filter_by(chat_id=str(chat_id)).first()
        assert sub.is_subscribed is True
        assert sub.is_blocked is False
        assert sub.zalo_phone == "0934567890"
    finally:
        db.close()


# ==============================================================================
# 6. SIGNED ORDER DEEP-LINK, /START WEB & ORD_ LINKING, AUTO STATUS ALERTS
# ==============================================================================


def test_signed_order_deeplink_start_web_order_link_and_forged_rejection(bot_env, monkeypatch):
    client = bot_env["client"]
    tg_calls = bot_env["tg_calls"]

    # 1. Default bot username is huonglyai_bot + env override works + <= 64 chars
    monkeypatch.delenv("CUSTOMER_TELEGRAM_BOT_USERNAME", raising=False)
    default_url = cust_bot_svc.build_telegram_order_deeplink("TT2026ABC1")
    assert default_url.startswith("https://t.me/huonglyai_bot?start=ord_TT2026ABC1_")
    start_val = default_url.split("?start=", 1)[1]
    assert len(start_val) <= 64
    ok_sig, parsed_oid = cust_bot_svc.verify_telegram_order_start_param(start_val)
    assert ok_sig is True and parsed_oid == "TT2026ABC1"

    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_USERNAME", "https://t.me/@custom_dth_bot")
    custom_url = cust_bot_svc.build_telegram_order_deeplink("HL999888")
    assert custom_url.startswith("https://t.me/custom_dth_bot?start=ord_HL999888_")
    monkeypatch.delenv("CUSTOMER_TELEGRAM_BOT_USERNAME", raising=False)

    # 2. /start web registers subscriber with is_subscribed=True, is_blocked=False
    chat_web = 700101
    r_web = client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(chat_web, "/start web"),
        headers=_wh_headers(),
    )
    assert r_web.status_code == 200
    assert r_web.get_json()["result"]["action"] == "start_web"
    db = bot_env["session_factory"]()
    try:
        sub_w = db.query(models.TelegramSubscriber).filter_by(chat_id=str(chat_web)).first()
        assert sub_w is not None and sub_w.is_subscribed is True and sub_w.is_blocked is False
    finally:
        db.close()

    # 3. Seed a real Order in DB, then test /start ord_<valid_code>_<hmac8>
    db = bot_env["session_factory"]()
    try:
        db.add(
            models.Order(
                order_id="TT2026ABC1",
                service_type="mxh",
                package_id="tt_like_1000",
                package_name="Tăng 1.000 Tim TikTok AutoNhanh",
                amount=15000,
                amount_formatted="15.000đ",
                status="PENDING",
                zalo="0915223344",
                token="tok_abc1",
            )
        )
        db.commit()
    finally:
        db.close()

    # 3a. Forged HMAC must be rejected without leaking order details or linking zalo_phone
    chat_attacker = 700102
    r_forged = client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(chat_attacker, "/start ord_TT2026ABC1_00000000"),
        headers=_wh_headers(),
    )
    assert r_forged.status_code == 200
    assert r_forged.get_json()["result"]["action"] == "deeplink_invalid_sig"
    assert r_forged.get_json()["result"]["verified"] is False
    assert "0915223344" not in tg_calls[-1]["json"]["text"]
    assert "TT2026ABC1" not in tg_calls[-1]["json"]["text"]
    db = bot_env["session_factory"]()
    try:
        att_sub = db.query(models.TelegramSubscriber).filter_by(chat_id=str(chat_attacker)).first()
        assert att_sub is None or att_sub.zalo_phone == ""
    finally:
        db.close()

    # 3b. Valid HMAC links zalo_phone automatically into TelegramSubscriber and confirms order status
    chat_buyer = 700103
    r_link = client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(chat_buyer, f"/start {start_val}"),
        headers=_wh_headers(),
    )
    assert r_link.status_code == 200
    res_link = r_link.get_json()["result"]
    assert res_link["action"] == "order_linked"
    assert res_link["verified"] is True
    assert res_link["order_id"] == "TT2026ABC1"
    assert res_link["zalo_linked"] is True
    sent_link_msg = tg_calls[-1]["json"]["text"]
    assert "#TT2026ABC1" in sent_link_msg
    assert "autonhanh" not in sent_link_msg.lower()

    db = bot_env["session_factory"]()
    try:
        buyer_sub = db.query(models.TelegramSubscriber).filter_by(chat_id=str(chat_buyer)).first()
        assert buyer_sub is not None
        assert buyer_sub.zalo_phone == "0915223344"
        assert buyer_sub.is_subscribed is True
        assert buyer_sub.is_blocked is False
    finally:
        db.close()

    # 4. notify_customer_order_status sends PAID, COMPLETED & VOUCHER_REFUND alerts (0 partner leaks)
    tg_calls.clear()
    db = bot_env["session_factory"]()
    try:
        ord_row = db.get(models.Order, "TT2026ABC1")
        r_paid = cust_bot_svc.notify_customer_order_status(ord_row, "PAID", db=db)
        assert r_paid["sent"] == 1
        r_done = cust_bot_svc.notify_customer_order_status(ord_row, "COMPLETED", db=db)
        assert r_done["sent"] == 1
        r_vouch = cust_bot_svc.notify_customer_order_status(
            ord_row, "VOUCHER_REFUND", extra_info={"code": "RF998877", "amount": 15000}, db=db
        )
        assert r_vouch["sent"] == 1
    finally:
        db.close()

    assert len(tg_calls) == 3
    all_texts = [c["json"]["text"] for c in tg_calls]
    assert "#TT2026ABC1" in all_texts[0] and "thanh toán" in all_texts[0].lower()
    assert "#TT2026ABC1" in all_texts[1] and "hoàn tất" in all_texts[1].lower()
    assert "RF998877" in all_texts[2] and "voucher" in all_texts[2].lower()
    for txt in all_texts:
        for forbidden in ("autonhanh", "tangtim", "tikwm"):
            assert forbidden not in txt.lower()

    # Missing CUSTOMER_TELEGRAM_BOT_TOKEN silently skips without raising
    monkeypatch.delenv("CUSTOMER_TELEGRAM_BOT_TOKEN", raising=False)
    r_skip = cust_bot_svc.notify_customer_order_status(
        {"order_id": "TT2026ABC1", "zalo": "0915223344", "amount": 15000}, "PAID"
    )
    assert r_skip["sent"] == 0 and r_skip["skipped"] is True


def test_huonglyai_bot_1click_sync_overview_backfill_and_broadcast_e2e(bot_env, monkeypatch):
    """
    Full E2E verification for @huonglyai_bot:
    1) Web home & deep-links point to https://t.me/huonglyai_bot (zero legacy bot handle anywhere)
    2) POST /api/admin/telegram-broadcast/sync-webhook handles 429 retry_after, verifies getMe/setWebhook/getWebhookInfo,
       saves token/username/secret in DB Setting (masked on overview, zero plaintext leak)
    3) /start, /start web, /start ord_... (with & without secret header before/after sync) immediately increment
       /api/admin/telegram-broadcast/overview subscriber counts >= 1
    4) Creating broadcast & calling send-batch delivers via DB token, and notify_customer_order_status sends PAID/COMPLETED!
    """
    import time as _time
    import services.telegram_broadcast_service as bc_svc

    client = bot_env["client"]
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = _time.time() + 3600

    csrf_hdrs = {"X-Requested-With": "XMLHttpRequest"}

    # 1. Public homepage renders @huonglyai_bot and ZERO legacy bot username
    r_home = client.get("/")
    assert r_home.status_code == 200
    home_html = r_home.get_data(as_text=True)
    assert "https://t.me/huonglyai_bot?start=web" in home_html
    assert ("dthlixi" + "_bot") not in home_html

    # Clear env vars to prove DB Setting storage works completely independently!
    monkeypatch.delenv("CUSTOMER_TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("CUSTOMER_TELEGRAM_BOT_USERNAME", raising=False)

    # 2. Seed one legacy TelegramCustomerSession to verify overview auto-backfill
    db = bot_env["session_factory"]()
    try:
        db.add(
            models.TelegramCustomerSession(
                chat_id="555001",
                state="IDLE",
                draft_json="{}",
                zalo_phone="0901112233",
            )
        )
        db.add(
            models.Order(
                order_id="HL2026E2E",
                service_type="hotlike",
                package_id="fire",
                package_name="Tăng 2.000 Hot Lửa",
                amount=20000,
                amount_formatted="20.000đ",
                status="PENDING",
                zalo="0988112233",
                token="tok_e2e_1",
            )
        )
        db.commit()
    finally:
        db.close()

    # 3. Pre-sync webhook still processes /start WITHOUT secret header if DB token exists
    db_tok = "777888999:DB_STORED_HUONGLYAI_TOKEN_9999"
    sync_calls = []
    sleeps = []
    monkeypatch.setattr(cust_bot_svc.time, "sleep", lambda s: sleeps.append(s))

    def _fake_get(url, timeout=10, **kw):
        method = str(url).rsplit("/", 1)[-1]
        sync_calls.append(("GET", method, url, None))
        resp = MagicMock()
        if method == "getMe":
            resp.status_code = 200
            resp.json.return_value = {"ok": True, "result": {"id": 777888999, "is_bot": True, "username": "huonglyai_bot"}}
            return resp
        if method == "getWebhookInfo":
            resp.status_code = 200
            resp.json.return_value = {
                "ok": True,
                "result": {
                    "url": "https://dth206.vercel.app/api/telegram/customer-webhook",
                    "pending_update_count": 0,
                    "last_error_message": "",
                },
            }
            return resp
        resp.status_code = 200
        resp.json.return_value = {"ok": True, "result": {}}
        return resp

    set_attempts = {"n": 0}

    def _fake_post(url, *, json=None, data=None, files=None, requests_mod=None, timeout=10, **kw):
        method = str(url).rsplit("/", 1)[-1]
        sync_calls.append(("POST", method, url, json))
        resp = MagicMock()
        if method == "setWebhook":
            set_attempts["n"] += 1
            if set_attempts["n"] == 1:
                resp.status_code = 429
                resp.json.return_value = {
                    "ok": False,
                    "error_code": 429,
                    "description": "Too Many Requests: retry after 1",
                    "parameters": {"retry_after": 1},
                }
                return resp
            resp.status_code = 200
            resp.json.return_value = {"ok": True, "result": True}
            return resp
        resp.status_code = 200
        resp.content = b'{"ok":true,"result":{"message_id":99}}'
        resp.json.return_value = {"ok": True, "result": {"message_id": 99}}
        return resp

    monkeypatch.setattr(cust_bot_svc, "pooled_get", _fake_get)
    monkeypatch.setattr(cust_bot_svc, "pooled_post", _fake_post)

    # 4. Run 1-click sync-webhook (handles 429 retry_after -> waits >= 1.2s -> succeeds!)
    r_sync = client.post(
        "/api/admin/telegram-broadcast/sync-webhook",
        json={"bot_token": db_tok},
        headers=csrf_hdrs,
    )
    assert r_sync.status_code == 200
    sync_json = r_sync.get_json()
    assert sync_json["ok"] is True
    assert sync_json["bot_username"] == "huonglyai_bot"
    assert sync_json["webhook_url"] == "https://dth206.vercel.app/api/telegram/customer-webhook"
    assert sync_json["url_matches"] is True
    assert "Đã kết nối @huonglyai_bot" in sync_json["status_text"]
    assert "Lỗi gần nhất: Không có" in sync_json["status_text"]
    assert db_tok not in json.dumps(sync_json)
    assert sync_json["token_masked"] == "••••••••9999"
    assert any(s >= 1.2 for s in sleeps)

    set_payloads = [p for (_m, meth, _u, p) in sync_calls if meth == "setWebhook"]
    assert len(set_payloads) == 2
    assert set_payloads[-1]["url"] == "https://dth206.vercel.app/api/telegram/customer-webhook"
    db_secret = cust_bot_svc.get_customer_bot_config()["webhook_secret"]
    assert db_secret and set_payloads[-1]["secret_token"] == db_secret

    # 5. Overview backfills TelegramCustomerSession (555001) & exposes only masked token
    r_ov1 = client.get("/api/admin/telegram-broadcast/overview")
    assert r_ov1.status_code == 200
    ov1 = r_ov1.get_json()
    assert db_tok not in json.dumps(ov1)
    assert db_secret not in json.dumps(ov1)
    assert ov1["bot_status"]["token_masked"] == "••••••••9999"
    assert ov1["bot_status"]["bot_username"] == "huonglyai_bot"
    assert ov1["audience_stats"]["total_subscribers"] >= 1

    # 6. Customers send /start, /start web, and /start ord_<hmac8> (using DB secret)
    r_s1 = client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(666101, "/start"),
        headers={"X-Telegram-Bot-Api-Secret-Token": db_secret},
    )
    assert r_s1.status_code == 200
    r_s2 = client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(666102, "/start web"),
        headers={"X-Telegram-Bot-Api-Secret-Token": db_secret},
    )
    assert r_s2.status_code == 200
    ord_param = cust_bot_svc.build_telegram_order_start_param("HL2026E2E")
    r_s3 = client.post(
        "/api/telegram/customer-webhook",
        json=_msg_update(666103, f"/start {ord_param}"),
        headers={"X-Telegram-Bot-Api-Secret-Token": db_secret},
    )
    assert r_s3.status_code == 200
    assert r_s3.get_json()["result"]["action"] == "order_linked"

    r_ov2 = client.get("/api/admin/telegram-broadcast/overview")
    assert r_ov2.status_code == 200
    ov2 = r_ov2.get_json()
    assert ov2["audience_stats"]["total_subscribers"] == 4
    assert ov2["audience_stats"]["active_reachable"] == 4

    # 7. Create campaign & send-batch via DB-stored token
    bc_posts = []

    def _fake_bc_post(url, *, json=None, timeout=None, **kw):
        bc_posts.append((url, dict(json or {})))
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"ok": True, "result": {"message_id": 888}}
        return resp

    monkeypatch.setattr(bc_svc, "pooled_post", _fake_bc_post)

    r_camp = client.post(
        "/api/admin/telegram-broadcast/campaigns",
        json={
            "title": "Quà GiftCode @huonglyai_bot",
            "message_html": "<b>Tặng GiftCode 0đ cho thành viên mới!</b>",
            "cta_label": "Mở DTHub",
            "cta_url": "https://dth206.vercel.app/?tab=giftcode",
            "target_segment": "all_active",
        },
        headers=csrf_hdrs,
    )
    assert r_camp.status_code == 201
    cid = r_camp.get_json()["campaign"]["id"]

    r_batch = client.post(
        f"/api/admin/telegram-broadcast/campaigns/{cid}/send-batch",
        json={"batch_size": 25},
        headers=csrf_hdrs,
    )
    assert r_batch.status_code == 200
    b_res = r_batch.get_json()
    assert b_res["ok"] is True
    assert b_res["batch_sent"] == 4
    assert b_res["campaign"]["sent_count"] == 4
    assert b_res["campaign"]["status"] == "COMPLETED"
    assert all(db_tok in u for (u, _p) in bc_posts)

    # 8. Payment/completion status auto-notifies linked customer 666103 using DB token!
    sync_calls.clear()
    db = bot_env["session_factory"]()
    try:
        ord_row = db.get(models.Order, "HL2026E2E")
        r_paid = cust_bot_svc.notify_customer_order_status(ord_row, "PAID", db=db)
        assert r_paid["sent"] == 1
        r_done = cust_bot_svc.notify_customer_order_status(ord_row, "COMPLETED", db=db)
        assert r_done["sent"] == 1
    finally:
        db.close()

    notify_msgs = [p for (_m, meth, u, p) in sync_calls if meth == "sendMessage" and db_tok in u]
    assert len(notify_msgs) == 2
    assert notify_msgs[0]["chat_id"] == "666103"
    assert "#HL2026E2E" in notify_msgs[0]["text"]
    assert "#HL2026E2E" in notify_msgs[1]["text"]


