import copy
import json
import re
import sys
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from telegram_helpers import confirmed_admin_message, last_callback_data
from admin_helpers import seed_admin_session
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod
from config_manager import config_manager
import models
import services.telegram_admin_bot as tg_admin
import services.telegram_bot as tg_bot
import services.telegram_customer_service as tg_cust


ADMIN_TG_ID = "999000555"


def _wave5_cfg() -> dict:
    return {
        "site_name": "DTHub",
        "site_title": "DTHub Test",
        "vip_enabled": True,
        "vip_tiers": [
            {"tier": "VIP1", "name": "VIP Bạc", "min_spent": 100_000, "discount_pct": 5, "badge_color": "#94a3b8"},
            {"tier": "VIP2", "name": "VIP Vàng", "min_spent": 500_000, "discount_pct": 15, "badge_color": "#f59e0b"},
            {"tier": "VIP3", "name": "VIP Kim Cương", "min_spent": 2_000_000, "discount_pct": 25, "badge_color": "#38bdf8"},
        ],
        # VIP discounts apply only to a live server price whose cost is known.
        "locket_packages": {
            "with_dns": {"name": "Giữ Gold (Vĩnh Viễn)", "price": 100_000, "cost_price": 5_000},
        },
        "payment": {
            "bank_id": "970454",
            "bank_name": "BVBank",
            "account_number": "99ZP123456",
            "account_name": "DTH TEST",
        },
        "telegram": {
            "chat_id": ADMIN_TG_ID,
            "bot_token": "123456:WAVE5_ADMIN_BOT_TOKEN",
        },
    }


@pytest.fixture()
def isolated_inbox_env(tmp_path, monkeypatch):
    """Isolated temp SQLite DB + temp config + mocked Telegram Admin & Customer bots (0 live HTTP)."""
    db_file = tmp_path / f"wave5_inbox_{uuid.uuid4().hex[:8]}.db"
    temp_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(temp_engine, "connect")
    def _pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()

    temp_session = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=temp_engine))
    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))
    models.Base.metadata.create_all(bind=temp_engine)

    cfg_file = tmp_path / "config.json"
    cfg = app_mod._apply_config_defaults(_wave5_cfg())
    cfg_file.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    monkeypatch.setattr(app_mod, "CONFIG_FILE", str(cfg_file))
    monkeypatch.setattr(config_manager, "config_path", str(cfg_file))
    if hasattr(app_mod, "sync_file_to_github_now"):
        monkeypatch.setattr(app_mod, "sync_file_to_github_now", lambda *a, **k: True)
    if hasattr(config_manager, "_sync_github_async"):
        monkeypatch.setattr(config_manager, "_sync_github_async", lambda *a, **k: None)

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:WAVE5_ADMIN_BOT_TOKEN")
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", ADMIN_TG_ID)
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", ADMIN_TG_ID)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dth206.vercel.app")
    monkeypatch.setenv("ADMIN_PASSWORD", "wave5-admin-pw")
    monkeypatch.delenv("VERCEL", raising=False)
    # Inbox contract only: with the AI small-talk layer off, free text goes straight to a ticket.
    monkeypatch.setenv("DTH_CUSTOMER_AI_CHAT_ENABLED", "false")
    monkeypatch.setenv("FEATURE_AI_TELEGRAM_COMPLAINT_ROUTER", "false")

    config_manager._data = copy.deepcopy(cfg)
    config_manager._last_load_time = time.time()
    app_mod._config_cache_mem = copy.deepcopy(cfg)
    app_mod._config_cache_ts = time.time()
    app_mod.save_config(copy.deepcopy(cfg), sync_github=False)
    app_mod.invalidate_runtime_caches()

    customer_msgs = []
    admin_alerts = []
    admin_api_calls = []

    def _fake_send_customer(chat_id, text, reply_markup=None, **kw):
        customer_msgs.append({"chat_id": str(chat_id), "text": str(text), "reply_markup": reply_markup})
        return True, "ok"

    def _fake_send_admin_msg(text, reply_markup=None, chat_id=None, **kw):
        admin_alerts.append({"text": str(text), "reply_markup": reply_markup, "chat_id": chat_id})
        return True, "ok"

    def _fake_tg_admin_api(method, payload=None, files=None, timeout=8):
        admin_api_calls.append({"method": method, "payload": payload or {}, "files": files})
        return {"ok": True, "result": {"message_id": 888}}

    monkeypatch.setattr(tg_cust, "send_customer_message", _fake_send_customer)
    monkeypatch.setattr(
        tg_cust,
        "send_customer_message_with_id",
        lambda chat_id, text, reply_markup=None, **kw: (
            customer_msgs.append({"chat_id": str(chat_id), "text": str(text), "reply_markup": reply_markup})
            or (True, 901, "ok")
        ),
    )
    monkeypatch.setattr(tg_cust, "answer_callback_query", lambda *a, **k: True)
    monkeypatch.setattr(tg_cust, "edit_customer_message", lambda *a, **k: (True, "ok"))
    monkeypatch.setattr(tg_cust, "send_customer_photo", lambda *a, **k: (True, "ok"))
    monkeypatch.setattr(
        tg_cust,
        "_create_qr_for_bot_order",
        lambda amount, order_id: {
            "qr_url": f"https://img.vietqr.io/test/{order_id}?amount={amount}",
            "bank_name": "BVBank",
            "bank_number": "99ZP123456",
            "account_number": "99ZP123456",
            "account_name": "DTH TEST",
            "bank_holder_name": "DTH TEST",
        },
    )
    monkeypatch.setattr(tg_bot, "send_telegram_msg", _fake_send_admin_msg)
    if hasattr(tg_bot, "send_telegram_message"):
        monkeypatch.setattr(tg_bot, "send_telegram_message", _fake_send_admin_msg)
    monkeypatch.setattr(tg_admin, "tg_api_call", _fake_tg_admin_api)

    app_mod.app.config["TESTING"] = True
    admin_client = app_mod.app.test_client()
    seed_admin_session(admin_client)

    pub_client = app_mod.app.test_client()

    yield {
        "admin_client": admin_client,
        "pub_client": pub_client,
        "cfg": cfg,
        "customer_msgs": customer_msgs,
        "admin_alerts": admin_alerts,
        "admin_api_calls": admin_api_calls,
    }

    app_mod._config_cache_mem = None
    app_mod._config_cache_ts = 0
    app_mod.invalidate_runtime_caches()
    config_manager._data = None
    config_manager._last_load_time = 0
    temp_session.remove()
    temp_engine.dispose()


def _tg_text_update(chat_id: int, text: str, username: str = "buyer_vip", first_name: str = "Khách VIP") -> dict:
    return {
        "message": {
            "message_id": int(uuid.uuid4().int % 100000),
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": chat_id, "username": username, "first_name": first_name},
            "text": text,
        }
    }


def _tg_callback_update(chat_id: int, data: str) -> dict:
    return {
        "callback_query": {
            "id": f"cb_{uuid.uuid4().hex[:8]}",
            "from": {"id": chat_id, "username": "buyer_vip", "first_name": "Khách VIP"},
            "message": {"chat": {"id": chat_id, "type": "private"}, "message_id": 50},
            "data": data,
        }
    }


# ==============================================================================
# 1. ANTI-DROP 2ND MESSAGE ("hey" -> "gsrfgsrefgsdfgv") & JUMP TO TOP OF INBOX
# ==============================================================================


def test_customer_bot_normal_state_hey_then_second_msg_anti_drop_and_inbox_top(isolated_inbox_env):
    admin_client = isolated_inbox_env["admin_client"]
    customer_msgs = isolated_inbox_env["customer_msgs"]

    # Seed an older OPEN ticket so we verify the newly active ticket jumps to #0
    db = models.SessionLocal()
    try:
        older_dt = models.now_gmt7() - timedelta(hours=2)
        old_t = models.SupportTicket(
            ticket_code="TKOLD001",
            source="web",
            zalo_phone="0900111222",
            subject="Older ticket",
            status="OPEN",
            created_at=older_dt,
            updated_at=older_dt,
        )
        db.add(old_t)
        db.flush()
        db.add(models.SupportMessage(ticket_id=old_t.id, sender="customer", body="Old msg", created_at=older_dt))
        db.commit()
    finally:
        db.close()

    cust_chat_id = 5550001

    # 1st free-text message in normal/IDLE state: "hey"
    res1 = tg_cust.process_customer_telegram_update(_tg_text_update(cust_chat_id, "hey"))
    assert res1.get("handled") is True
    tcode1 = res1.get("ticket_code")
    assert tcode1 and tcode1.startswith("TK")
    assert res1.get("created_new") is True

    # 2nd consecutive message: "gsrfgsrefgsdfgv"
    customer_msgs.clear()
    res2 = tg_cust.process_customer_telegram_update(_tg_text_update(cust_chat_id, "gsrfgsrefgsdfgv"))
    assert res2.get("handled") is True
    assert res2.get("ticket_code") == tcode1
    assert res2.get("created_new") is False

    # Customer received "💬 Đã gửi tiếp tới Admin (#<code>)" + inline button "✅ Kết thúc hỗ trợ / Về Menu"
    assert len(customer_msgs) >= 1
    last_cust_msg = customer_msgs[-1]
    assert f"Đã gửi tiếp tới Admin (#{tcode1})" in last_cust_msg["text"]
    kb = last_cust_msg.get("reply_markup") or {}
    all_btns = [b for row in kb.get("inline_keyboard", []) for b in row]
    assert any("Kết thúc hỗ trợ" in str(b.get("text") or "") and b.get("callback_data") == "support:end" for b in all_btns)

    # Inbox API: ticket jumps to index 0, message_count==2, last_message_body=="gsrfgsrefgsdfgv", needs_reply==True
    r_list = admin_client.get("/api/admin/inbox/tickets")
    assert r_list.status_code == 200
    data = r_list.get_json()
    assert data["ok"] is True
    tickets = data["tickets"]
    assert len(tickets) == 2
    top = tickets[0]
    assert top["ticket_code"] == tcode1
    assert top["status"] == "OPEN"
    assert top["message_count"] == 2
    assert top["last_message_body"] == "gsrfgsrefgsdfgv"
    assert top["last_message_sender"] == "customer"
    assert top["needs_reply"] is True
    assert data["open_count"] == 2
    assert data["needs_reply_count"] == 2


# ==============================================================================
# 2. CLOSED TICKET STARTS FRESH CODE, support:end EXITS, WEB 24H UPSERT REUSES
# ==============================================================================


def test_closed_ticket_creates_new_code_support_end_and_web_24h_upsert(isolated_inbox_env):
    admin_client = isolated_inbox_env["admin_client"]
    pub_client = isolated_inbox_env["pub_client"]
    hdr = {"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"}

    cust_chat_id = 5550002
    r1 = tg_cust.process_customer_telegram_update(_tg_text_update(cust_chat_id, "Xin chào shop"))
    tcode1 = r1["ticket_code"]
    tid1 = r1["ticket_id"]

    # Tap support:end -> exits SUPPORT_CHAT back to STATE_IDLE
    r_end = tg_cust.process_customer_telegram_update(_tg_callback_update(cust_chat_id, "support:end"))
    assert r_end.get("handled") is True
    assert r_end.get("state") == tg_cust.STATE_IDLE

    # Close ticket via admin status endpoint
    r_close = admin_client.post(f"/api/admin/inbox/tickets/{tid1}/status", json={"status": "CLOSED"}, headers=hdr)
    assert r_close.status_code == 200

    # Next customer message starts a BRAND NEW ticket code
    r2 = tg_cust.process_customer_telegram_update(_tg_text_update(cust_chat_id, "Hỏi thêm đơn mới"))
    tcode2 = r2["ticket_code"]
    assert tcode2 and tcode2 != tcode1
    assert r2["created_new"] is True

    # Web support within 24h reuses OPEN/ANSWERED ticket
    rw1 = pub_client.post(
        "/api/public/support-tickets",
        json={"zalo_phone": "0912345678", "body": "Hỗ trợ đơn web lần 1"},
    )
    assert rw1.status_code == 201, rw1.get_data(as_text=True)
    dw1 = rw1.get_json()
    assert dw1["ok"] is True and dw1["created_new"] is True
    web_code = dw1["ticket"]["ticket_code"]
    web_tid = dw1["ticket"]["id"]

    rw2 = pub_client.post(
        "/api/public/support-tickets",
        json={"zalo_phone": "0912345678", "body": "Hỗ trợ đơn web lần 2 bổ sung"},
    )
    assert rw2.status_code == 201
    dw2 = rw2.get_json()
    assert dw2["ok"] is True and dw2["created_new"] is False
    assert dw2["ticket"]["ticket_code"] == web_code

    # Close web ticket -> next web submission creates a new ticket code
    assert admin_client.post(f"/api/admin/inbox/tickets/{web_tid}/status", json={"status": "CLOSED"}, headers=hdr).status_code == 200
    rw3 = pub_client.post(
        "/api/public/support-tickets",
        json={"zalo_phone": "0912345678", "body": "Phiếu web mới sau khi đóng"},
    )
    assert rw3.status_code == 201
    dw3 = rw3.get_json()
    assert dw3["created_new"] is True
    assert dw3["ticket"]["ticket_code"] != web_code


# ==============================================================================
# 3 & 4. ADMIN BOT ALERT + adm:tkr: ForceReply + 2-WAY PHONE REPLY -> CUSTOMER PUSH
# ==============================================================================


def test_admin_bot_alert_adm_tkr_force_reply_and_two_way_phone_reply(isolated_inbox_env):
    admin_client = isolated_inbox_env["admin_client"]
    admin_alerts = isolated_inbox_env["admin_alerts"]
    admin_api_calls = isolated_inbox_env["admin_api_calls"]
    customer_msgs = isolated_inbox_env["customer_msgs"]
    cfg = isolated_inbox_env["cfg"]

    cust_chat_id = 5550003
    r_cust = tg_cust.process_customer_telegram_update(
        _tg_text_update(cust_chat_id, "Admin kiểm tra đơn giúp em với ạ", username="khach_tg_03")
    )
    tcode = r_cust["ticket_code"]

    # 3. Verify Admin Bot alert format & inline buttons (callback_data <= 64B)
    assert len(admin_alerts) == 1
    alert = admin_alerts[0]
    assert "📩" in alert["text"]
    assert f"[HỖ TRỢ KHÁCH HÀNG #{tcode}]" in alert["text"]
    assert "Admin kiểm tra đơn giúp em với ạ" in alert["text"]

    kb = alert["reply_markup"]
    btns = [b for row in kb["inline_keyboard"] for b in row]
    reply_btn = next((b for b in btns if b.get("callback_data") == f"adm:tkr:{tcode}"), None)
    assert reply_btn is not None
    assert "Trả lời khách ngay" in reply_btn["text"]
    assert len(reply_btn["callback_data"].encode("utf-8")) <= 64
    inbox_btn = next((b for b in btns if "/admin/inbox" in str(b.get("url") or "")), None)
    assert inbox_btn is not None

    # 4A. Unauthorized user clicking adm:tkr: is rejected
    unauth = tg_bot.handle_admin_callback(
        None,
        {
            "id": "cb_bad",
            "from": {"id": 111222333},
            "message": {"chat": {"id": int(ADMIN_TG_ID), "type": "private"}, "message_id": 10},
            "data": f"adm:tkr:{tcode}",
        },
        cfg=cfg,
    )
    assert unauth["ok"] is False

    # 4B. Authorized Admin clicking adm:tkr: (via handle_admin_callback) sends ForceReply with [#TICKET_REPLY:<code>]
    admin_api_calls.clear()
    cb_payload = {
        "id": "cb_tkr_1",
        "from": {"id": int(ADMIN_TG_ID)},
        "message": {"chat": {"id": int(ADMIN_TG_ID), "type": "private"}, "message_id": 11},
        "data": f"adm:tkr:{tcode}",
    }
    res_tkr = tg_bot.handle_admin_callback(None, cb_payload, cfg=cfg)
    assert res_tkr["ok"] is True
    assert res_tkr.get("action") == "ticket_reply_prompted"

    force_sends = [c["payload"] for c in admin_api_calls if c["method"] == "sendMessage"]
    assert len(force_sends) == 1
    prompt_msg = force_sends[0]
    assert f"[#TICKET_REPLY:{tcode}]" in prompt_msg["text"]
    rm = prompt_msg["reply_markup"]
    if isinstance(rm, str):
        rm = json.loads(rm)
    assert rm.get("force_reply") is True

    # 4C. Admin replies to ForceReply prompt -> saves SupportMessage(sender='admin'), status='ANSWERED',
    #     needs_reply=False, and pushes reply straight to customer on @huonglyai_bot
    customer_msgs.clear()
    admin_reply_body = "Admin đã xử lý xong đơn cho bạn rồi nhé!"
    res_reply = confirmed_admin_message(
        {
            "from": {"id": int(ADMIN_TG_ID)},
            "chat": {"id": int(ADMIN_TG_ID), "type": "private"},
            "text": admin_reply_body,
            "reply_to_message": {"text": prompt_msg["text"]},
        },
        cfg=cfg,
    )
    assert res_reply.get("handled") is True
    assert res_reply.get("ok") is True

    # Verify customer received push on @huonglyai_bot
    assert any(m["chat_id"] == str(cust_chat_id) and admin_reply_body in m["text"] for m in customer_msgs)

    # Verify DB & Inbox API state
    r_list = admin_client.get("/api/admin/inbox/tickets")
    assert r_list.status_code == 200
    t_row = next(t for t in r_list.get_json()["tickets"] if t["ticket_code"] == tcode)
    assert t_row["status"] == "ANSWERED"
    assert t_row["needs_reply"] is False
    assert t_row["last_message_sender"] == "admin"
    assert t_row["last_message_body"] == admin_reply_body
    assert t_row["message_count"] == 2


# ==============================================================================
# 5. WEB POST /api/admin/inbox/tickets/<id>/reply -> ANSWERED, needs_reply=False, TG PUSH
# ==============================================================================


def test_web_admin_inbox_reply_updates_ticket_and_pushes_to_customer_bot(isolated_inbox_env):
    admin_client = isolated_inbox_env["admin_client"]
    customer_msgs = isolated_inbox_env["customer_msgs"]
    hdr = {"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"}

    cust_chat_id = 5550004
    r_cust = tg_cust.process_customer_telegram_update(_tg_text_update(cust_chat_id, "Em cần hỗ trợ đơn #LK999"))
    tid = r_cust["ticket_id"]
    tcode = r_cust["ticket_code"]

    customer_msgs.clear()
    web_reply = "Shop đã kiểm tra và kích hoạt đơn #LK999 cho bạn!"
    r_rep = admin_client.post(
        f"/api/admin/inbox/tickets/{tid}/reply",
        json={"body": web_reply},
        headers=hdr,
    )
    assert r_rep.status_code == 200, r_rep.get_data(as_text=True)
    d_rep = r_rep.get_json()
    assert d_rep["ok"] is True
    assert d_rep["ticket"]["status"] == "ANSWERED"
    assert d_rep["ticket"]["needs_reply"] is False
    assert d_rep["message"]["sender"] == "admin"
    assert d_rep["message"]["body"] == web_reply

    # Pushed to @huonglyai_bot
    assert any(m["chat_id"] == str(cust_chat_id) and web_reply in m["text"] for m in customer_msgs)

    # Confirmed via GET /api/admin/inbox/tickets
    t_row = next(t for t in admin_client.get("/api/admin/inbox/tickets").get_json()["tickets"] if t["ticket_code"] == tcode)
    assert t_row["status"] == "ANSWERED"
    assert t_row["needs_reply"] is False


# ==============================================================================
# 6. /api/admin/stats inbox_open COUNT & FRONTEND REAL-TIME 8S UI CONTRACTS
# ==============================================================================


def test_admin_stats_inbox_open_count_and_frontend_inbox_ui_contracts(isolated_inbox_env):
    admin_client = isolated_inbox_env["admin_client"]
    now_dt = models.now_gmt7()

    db = models.SessionLocal()
    try:
        for code, st in (
            ("TKST01", "OPEN"),
            ("TKST02", "OPEN"),
            ("TKST03", "ANSWERED"),
            ("TKST04", "CLOSED"),
        ):
            db.add(
                models.SupportTicket(
                    ticket_code=code,
                    source="web",
                    zalo_phone="0912000111",
                    subject=f"Ticket {code}",
                    status=st,
                    created_at=now_dt,
                    updated_at=now_dt,
                )
            )
        db.commit()
    finally:
        db.close()

    r_stats = admin_client.get("/api/admin/stats")
    assert r_stats.status_code == 200, r_stats.get_data(as_text=True)
    counts = (r_stats.get_json() or {}).get("counts") or {}
    assert int(counts.get("inbox_open", -1)) == 2
    assert int(counts.get("support_open", -1)) == 2

    # Admin inbox page renders cleanly
    r_page = admin_client.get("/admin/inbox")
    assert r_page.status_code == 200
    page_html = r_page.get_data(as_text=True)
    assert 'id="badgeCountInbox"' in page_html
    assert 'id="inboxTicketsList"' in page_html
    assert 'id="inboxLiveStatusText"' in page_html
    assert 'id="inboxNeedsReplyBadge"' in page_html

    # Frontend contracts across base.html, inbox.html, admin_core.js, admin_vip_ops.js, admin.css
    base_html = (ROOT_DIR / "templates" / "admin" / "base.html").read_text(encoding="utf-8")
    inbox_html = (ROOT_DIR / "templates" / "admin" / "inbox.html").read_text(encoding="utf-8")
    core_js = (ROOT_DIR / "static" / "js" / "admin_core.js").read_text(encoding="utf-8")
    ops_js = (ROOT_DIR / "static" / "js" / "admin_vip_ops.js").read_text(encoding="utf-8")
    admin_css = (ROOT_DIR / "static" / "css" / "admin.css").read_text(encoding="utf-8")

    assert 'id="badgeCountInbox"' in base_html
    assert "badgeCountInbox" in core_js and "inbox_open" in core_js
    assert "8s" in inbox_html or "8000" in ops_js
    assert "CHỜ TRẢ LỜI" in ops_js
    assert "8000" in ops_js
    assert "visibilitychange" in ops_js
    assert "document.hidden" in ops_js

    clean_css = re.sub(r"/\*.*?\*/", "", admin_css, flags=re.S)
    assert clean_css.count("{") == clean_css.count("}")


# ==============================================================================
# 7. BONUS: TELEGRAM CUSTOMER ORDER APPLIES DYNAMIC ADMIN VIP DISCOUNT
# ==============================================================================


def test_bonus_telegram_customer_bot_order_applies_dynamic_vip_discount(isolated_inbox_env, mock_verified_locket_profiles):
    phone_vip = "0912345678"
    cust_chat_id = "5550099"
    now_dt = models.now_gmt7()

    db = models.SessionLocal()
    try:
        # Seed 600,000đ paid spend -> CTV, 25% Locket discount
        db.add(
            models.Order(
                order_id="SEEDVIP01",
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold",
                amount=600_000,
                amount_formatted="600.000đ",
                status="COMPLETED",
                partner_status="SUCCESS",
                zalo=phone_vip,
                username="seed_vip_u",
                target="seed_vip_u",
                token=uuid.uuid4().hex[:16],
                created_at=now_dt,
                paid_at=now_dt,
            )
        )
        sess_row = models.TelegramCustomerSession(
            chat_id=cust_chat_id,
            state=tg_cust.STATE_AWAITING_ZALO,
            draft_json=json.dumps(
                {
                    "target": "vip_tg_buyer",
                    "selected_package": {
                        "service_type": "locket",
                        "package_id": "with_dns",
                        "package_type": "with_dns",
                        "package_name": "Giữ Gold (Vĩnh Viễn)",
                        "quantity": 1,
                        "amount": 100_000,
                        "cost_amount": 5_000,
                    },
                }
            ),
            updated_at=now_dt,
        )
        db.add(sess_row)
        db.commit()

        res = tg_cust.process_customer_telegram_update(_tg_text_update(int(cust_chat_id), phone_vip))
        assert res["action"] == "awaiting_order_confirmation", res
        button = last_callback_data(isolated_inbox_env["customer_msgs"], "ord:confirm:")
        res = tg_cust.process_customer_telegram_update(_tg_callback_update(int(cust_chat_id), button))
        oid = res.get("order_id")
        assert oid, res
        created = db.get(models.Order, oid)
        assert created is not None
        assert int(created.discount_pct or 0) == 25
        assert int(created.amount or 0) == 75_000
    finally:
        db.close()
