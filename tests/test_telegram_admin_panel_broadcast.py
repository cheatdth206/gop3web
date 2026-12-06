# -*- coding: utf-8 -*-
"""
Đợt C — Track 2 Regression Suite: Admin Telegram Control Panel Broadcast Commands.
Covers:
1. Strict ADMIN_TELEGRAM_CHAT_ID authentication (fail-closed, non-admin `/broadcast` & `bc:*`
   callbacks rejected with `denied: True`, sender/chat spoofing blocked, 0 campaigns created/sent).
2. `/broadcast` & `bc:menu` live audience stats + 3 quick 1-tap templates (`giftcode`,
   `flash_sale`, `announcement`) creating READY previews with mandatory 3 buttons.
3. Custom compose flow via persistent SQL state (`models.AppConfig`, Serverless-safe):
   photo banner `file_id` + HTML caption + inline CTA (`Nhãn nút | https://...`), `bc:cta:<id>`
   edit, `/cancel` & `bc:abort`, and non-interference with other admin slash commands.
4. Full 2-step safe dispatch lifecycle:
   Preview -> Test to Admin (`bc:test:<id>`) -> Confirm Send Batch 1 of 25 (`bc:send:<id>`) ->
   Resume Remaining Batch (`bc:resume:<id>`, 0 duplicates, 403 -> blocked, 500 -> failed) ->
   Final Summary Report (`Tổng mục tiêu / Đã gửi thành công / Khách đã chặn Bot / Lỗi`).
5. Cancel flow (`bc:cancel:<id>`) blocking any subsequent `bc:send:<id>` + `bc:list` + zero token leak.

All tests run against an isolated SQLite DB in `tmp_path` with 100% mocked HTTP (0 real network calls).
"""

from __future__ import annotations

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

import models  # noqa: E402
from config_manager import config_manager  # noqa: E402
from services import telegram_admin_broadcast_commands as bc_cmd  # noqa: E402
from services import telegram_broadcast_service as bc_svc  # noqa: E402

ADMIN_ID = "777000111"
INTRUDER_ID = "999888777"
ADMIN_BOT_TOKEN = "111222333:FAKE_ADMIN_CONTROL_BOT_TOKEN_ABC"
CUSTOMER_BOT_TOKEN = "444555666:FAKE_CUSTOMER_BROADCAST_TOKEN_XYZ"


def _flatten_buttons(reply_markup: dict | None) -> list[dict]:
    if not isinstance(reply_markup, dict):
        return []
    out: list[dict] = []
    for row in reply_markup.get("inline_keyboard") or []:
        if isinstance(row, list):
            for btn in row:
                if isinstance(btn, dict):
                    out.append(btn)
    return out


def _make_callback(data: str, chat_id: str = ADMIN_ID, from_id: str | None = None, message_id: int = 101, cb_id: str = "cb_01") -> dict:
    return {
        "id": cb_id,
        "from": {"id": int(from_id if from_id is not None else chat_id)},
        "message": {
            "message_id": message_id,
            "chat": {"id": int(chat_id)},
        },
        "data": data,
    }


def _make_message(text: str = "", chat_id: str = ADMIN_ID, from_id: str | None = None, photo=None, caption: str = "", reply_to_text: str = "") -> dict:
    msg: dict = {
        "message_id": 201,
        "from": {"id": int(from_id if from_id is not None else chat_id)},
        "chat": {"id": int(chat_id)},
    }
    if text:
        msg["text"] = text
    if photo is not None:
        msg["photo"] = photo
    if caption:
        msg["caption"] = caption
    if reply_to_text:
        msg["reply_to_message"] = {"message_id": 200, "text": reply_to_text}
    return msg


@pytest.fixture
def panel_env(tmp_path, monkeypatch):
    """Isolated SQLite DB + isolated env tokens + fully mocked Telegram HTTP recorder."""
    db_file = tmp_path / "admin_panel_broadcast.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    session_local = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine))
    monkeypatch.setattr(models, "engine", engine)
    monkeypatch.setattr(models, "SessionLocal", session_local)
    models.Base.metadata.create_all(bind=engine)

    # Isolate from real config.json on disk
    monkeypatch.setattr(config_manager, "load_config", lambda *a, **kw: {})

    # Configure fake test credentials ONLY via env (never hardcoded real secrets)
    monkeypatch.setenv("ADMIN_TELEGRAM_CHAT_ID", ADMIN_ID)
    monkeypatch.delenv("TELEGRAM_ADMIN_CHAT_ID", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", ADMIN_BOT_TOKEN)
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", CUSTOMER_BOT_TOKEN)

    calls: list[dict] = []
    chat_status_overrides: dict[str, tuple[int, dict]] = {}

    def fake_http_post(url: str, *, json=None, timeout=None, **kw):
        method = str(url).rsplit("/", 1)[-1]
        payload = dict(json or {})
        calls.append({
            "url": str(url),
            "method": method,
            "payload": payload,
            "is_customer_bot": CUSTOMER_BOT_TOKEN in str(url),
            "is_admin_bot": ADMIN_BOT_TOKEN in str(url),
        })
        resp = MagicMock()
        target_chat = str(payload.get("chat_id") or "")
        if method in ("sendMessage", "sendPhoto") and target_chat in chat_status_overrides:
            sc, body = chat_status_overrides[target_chat]
            resp.status_code = sc
            resp.json.return_value = body
            resp.text = str(body)
            return resp
        resp.status_code = 200
        resp.json.return_value = {"ok": True, "result": {"message_id": 500 + len(calls)}}
        resp.text = '{"ok":true}'
        return resp

    try:
        yield {
            "calls": calls,
            "http_post": fake_http_post,
            "chat_status_overrides": chat_status_overrides,
            "session_local": session_local,
        }
    finally:
        session_local.remove()
        engine.dispose()


# ==============================================================================
# 1. STRICT ADMIN_TELEGRAM_CHAT_ID SECURITY TESTS
# ==============================================================================

def test_non_admin_blocked_from_broadcast_commands_and_callbacks(panel_env, monkeypatch):
    calls = panel_env["calls"]
    http_post = panel_env["http_post"]

    bc_svc.register_or_update_subscriber("10001", username="khach1", first_name="Khach 1")

    # Non-admin sends `/broadcast` -> caught by routing guard & strictly denied
    assert bc_cmd.is_broadcast_command_or_state(INTRUDER_ID, text="/broadcast") is True
    res_msg = bc_cmd.handle_admin_broadcast_message(
        _make_message("/broadcast", chat_id=INTRUDER_ID),
        cfg={},
        http_post=http_post,
    )
    assert res_msg["ok"] is False
    assert res_msg["denied"] is True

    # Non-admin attempts all `bc:*` callbacks -> ALL denied, 0 campaigns created/dispatched
    for cb_data in ("bc:menu", "bc:tpl:giftcode", "bc:compose", "bc:test:1", "bc:send:1", "bc:resume:1", "bc:cancel:1"):
        res_cb = bc_cmd.handle_admin_broadcast_callback(
            _make_callback(cb_data, chat_id=INTRUDER_ID),
            cfg={},
            http_post=http_post,
            delay_seconds=0.0,
        )
        assert res_cb["ok"] is False
        assert res_cb["denied"] is True

    # Spoofed actor mismatch (intruder `from.id` inside admin chat, or admin `from.id` inside group chat)
    res_spoof_from = bc_cmd.handle_admin_broadcast_callback(
        _make_callback("bc:tpl:giftcode", chat_id=ADMIN_ID, from_id=INTRUDER_ID),
        cfg={},
        http_post=http_post,
    )
    assert res_spoof_from["ok"] is False and res_spoof_from["denied"] is True

    res_spoof_group = bc_cmd.handle_admin_broadcast_message(
        _make_message("/broadcast", chat_id="-100999888", from_id=ADMIN_ID),
        cfg={},
        http_post=http_post,
    )
    assert res_spoof_group["ok"] is False and res_spoof_group["denied"] is True

    # Fail-closed when ADMIN_TELEGRAM_CHAT_ID is completely unset
    monkeypatch.delenv("ADMIN_TELEGRAM_CHAT_ID", raising=False)
    res_unconfigured = bc_cmd.handle_admin_broadcast_message(
        _make_message("/broadcast", chat_id=ADMIN_ID),
        cfg={},
        http_post=http_post,
    )
    assert res_unconfigured["ok"] is False and res_unconfigured["denied"] is True

    # Zero campaigns created, zero customer bot calls, zero draft states saved
    assert bc_svc.list_campaigns() == []
    assert [c for c in calls if c["is_customer_bot"]] == []
    assert bc_cmd.get_admin_broadcast_state(INTRUDER_ID) is None


# ==============================================================================
# 2. `/broadcast` MENU + ALL 3 QUICK TEMPLATES (`giftcode`, `flash_sale`, `announcement`)
# ==============================================================================

def test_menu_and_three_quick_templates_preview_flow(panel_env):
    calls = panel_env["calls"]
    http_post = panel_env["http_post"]

    # Seed audience: 3 active (2 with zalo), 1 muted, 1 blocked
    bc_svc.register_or_update_subscriber("20001", username="a1", first_name="A1", zalo_phone="0901112221")
    bc_svc.register_or_update_subscriber("20002", username="a2", first_name="A2", zalo_phone="0901112222")
    bc_svc.register_or_update_subscriber("20003", username="a3", first_name="A3")
    bc_svc.register_or_update_subscriber("20004", username="m1", first_name="Muted")
    bc_svc.set_subscriber_mute_status("20004", mute=True)
    bc_svc.register_or_update_subscriber("20005", username="b1", first_name="Blocked")
    db = models.SessionLocal()
    try:
        sub_b = db.query(models.TelegramSubscriber).filter_by(chat_id="20005").first()
        sub_b.is_blocked = True
        db.commit()
    finally:
        db.close()

    # Admin sends `/broadcast`
    res_menu = bc_cmd.handle_admin_broadcast_message(
        _make_message("/broadcast"),
        cfg={},
        http_post=http_post,
    )
    assert res_menu["ok"] is True
    assert res_menu["action"] == "menu"

    menu_send = [c for c in calls if c["method"] == "sendMessage"][-1]
    menu_txt = menu_send["payload"]["text"]
    assert "Tổng khách đã liên kết: <b>5</b>" in menu_txt
    assert "Đang nhận tin (Khả dụng): <b>3</b>" in menu_txt
    assert "Đã tắt nhận KM (/mute): <b>1</b>" in menu_txt
    assert "Đã chặn Bot: <b>1</b>" in menu_txt

    menu_cbs = {b.get("callback_data") for b in _flatten_buttons(menu_send["payload"].get("reply_markup"))}
    assert {"bc:tpl:giftcode", "bc:tpl:flash_sale", "bc:tpl:announcement", "bc:compose"}.issubset(menu_cbs)

    # Test all 3 quick 1-tap templates
    for tpl_key in ("giftcode", "flash_sale", "announcement"):
        before_len = len(calls)
        res_tpl = bc_cmd.handle_admin_broadcast_callback(
            _make_callback(f"bc:tpl:{tpl_key}"),
            cfg={},
            http_post=http_post,
        )
        assert res_tpl["ok"] is True
        assert res_tpl["action"] == "template_preview"
        assert res_tpl["template_key"] == tpl_key
        camp = res_tpl["campaign"]
        assert camp["status"] == "READY"
        assert camp["total_targets"] == 3
        assert camp["cta_url"].startswith("https://dth206.vercel.app/")

        cid = camp["id"]
        ui_calls = [c for c in calls[before_len:] if c["method"] in ("editMessageText", "sendMessage")]
        assert len(ui_calls) == 1
        preview_payload = ui_calls[0]["payload"]
        assert f"#{cid}" in preview_payload["text"]
        assert "<b>3</b>" in preview_payload["text"]

        preview_cbs = {b.get("callback_data") for b in _flatten_buttons(preview_payload.get("reply_markup"))}
        assert {f"bc:test:{cid}", f"bc:send:{cid}", f"bc:cancel:{cid}"}.issubset(preview_cbs)

    # Zero messages sent to customers during preview!
    assert [c for c in calls if c["is_customer_bot"]] == []


# ==============================================================================
# 3. CUSTOM COMPOSE: PHOTO BANNER + CAPTION + INLINE CTA + SERVERLESS DB STATE
# ==============================================================================

def test_custom_compose_photo_caption_cta_and_persistent_db_state(panel_env):
    calls = panel_env["calls"]
    http_post = panel_env["http_post"]

    bc_svc.register_or_update_subscriber("30001", username="u1", first_name="U1")
    bc_svc.register_or_update_subscriber("30002", username="u2", first_name="U2")

    # Step 1: Admin clicks `bc:compose`
    res_comp = bc_cmd.handle_admin_broadcast_callback(
        _make_callback("bc:compose"),
        cfg={},
        http_post=http_post,
    )
    assert res_comp["ok"] is True
    assert res_comp["action"] == "compose"

    # Verify draft state persisted in SQL `app_config` (Serverless-safe)
    persisted = bc_cmd.get_admin_broadcast_state(ADMIN_ID)
    assert persisted is not None
    assert persisted["step"] == "AWAITING_CONTENT"

    # Routing guard: photo message (empty text) routes to broadcast; unrelated slash `/orders` does NOT
    assert bc_cmd.is_broadcast_command_or_state(ADMIN_ID, text="") is True
    assert bc_cmd.is_broadcast_command_or_state(ADMIN_ID, text="Nội dung thường") is True
    assert bc_cmd.is_broadcast_command_or_state(ADMIN_ID, text="/orders") is False
    assert bc_cmd.is_broadcast_command_or_state(ADMIN_ID, text="/cancel") is True

    # Step 2: Admin sends a Photo Banner + HTML Caption + Inline CTA line
    banner_file_id = "AgACAgUAAxkBAAIB_BANNER_PHOTO_HD_001"
    photo_msg = _make_message(
        text="",
        photo=[
            {"file_id": "AgACAgUAAxkBAAIB_SMALL_001", "width": 320, "height": 180},
            {"file_id": banner_file_id, "width": 1280, "height": 720},
        ],
        caption=(
            "<b>SIÊU SALE CUỐI TUẦN DTH206</b>\n"
            "Giảm ngay 25% toàn bộ gói Locket Gold &amp; MXH!\n"
            "Đặt Gói Ngay | https://dth206.vercel.app/?tab=locket"
        ),
    )
    before = len(calls)
    res_preview = bc_cmd.handle_admin_broadcast_message(photo_msg, cfg={}, http_post=http_post)
    assert res_preview["ok"] is True
    assert res_preview["action"] == "preview"
    camp = res_preview["campaign"]
    cid = camp["id"]

    assert camp["photo_url"] == banner_file_id
    assert "SIÊU SALE CUỐI TUẦN DTH206" in camp["message_html"]
    assert "Đặt Gói Ngay |" not in camp["message_html"]
    assert camp["cta_label"] == "Đặt Gói Ngay"
    assert camp["cta_url"] == "https://dth206.vercel.app/?tab=locket"
    assert camp["total_targets"] == 2
    assert camp["status"] == "READY"

    # State cleared after preview generated
    assert bc_cmd.get_admin_broadcast_state(ADMIN_ID) is None

    # Preview was delivered as `sendPhoto` with all 3 mandatory confirmation buttons
    photo_previews = [c for c in calls[before:] if c["method"] == "sendPhoto"]
    assert len(photo_previews) == 1
    assert photo_previews[0]["payload"]["photo"] == banner_file_id
    prev_cbs = {b.get("callback_data") for b in _flatten_buttons(photo_previews[0]["payload"].get("reply_markup"))}
    assert {f"bc:test:{cid}", f"bc:send:{cid}", f"bc:cancel:{cid}"}.issubset(prev_cbs)

    # Step 3: Admin updates CTA via `bc:cta:<id>` (reject invalid `javascript:` then accept valid https)
    res_cta_prompt = bc_cmd.handle_admin_broadcast_callback(
        _make_callback(f"bc:cta:{cid}"),
        cfg={},
        http_post=http_post,
    )
    assert res_cta_prompt["ok"] is True
    assert bc_cmd.get_admin_broadcast_state(ADMIN_ID)["step"] == "AWAITING_CTA"

    res_bad_cta = bc_cmd.handle_admin_broadcast_message(
        _make_message("Click | javascript:alert(1)"),
        cfg={},
        http_post=http_post,
    )
    assert res_bad_cta["ok"] is False
    assert res_bad_cta["action"] == "cta_invalid"

    res_good_cta = bc_cmd.handle_admin_broadcast_message(
        _make_message("Mở Shop Ngay | https://dth206.vercel.app/?ref=tg"),
        cfg={},
        http_post=http_post,
    )
    assert res_good_cta["ok"] is True
    assert res_good_cta["campaign"]["cta_label"] == "Mở Shop Ngay"
    assert res_good_cta["campaign"]["cta_url"] == "https://dth206.vercel.app/?ref=tg"
    assert bc_cmd.get_admin_broadcast_state(ADMIN_ID) is None


# ==============================================================================
# 4. FULL LIFECYCLE: PREVIEW -> TEST -> SEND (BATCH 25) -> RESUME -> FINAL REPORT
# ==============================================================================

def test_full_lifecycle_test_send_batch_resume_and_final_report(panel_env):
    calls = panel_env["calls"]
    http_post = panel_env["http_post"]
    overrides = panel_env["chat_status_overrides"]

    # Seed 32 active subscribers (> batch_size=25) + 2 muted subscribers
    for i in range(1, 33):
        bc_svc.register_or_update_subscriber(str(40000 + i), username=f"cust{i}", first_name=f"Khach {i}")
    bc_svc.register_or_update_subscriber("49001", username="muted1")
    bc_svc.set_subscriber_mute_status("49001", mute=True)
    bc_svc.register_or_update_subscriber("49002", username="muted2")
    bc_svc.set_subscriber_mute_status("49002", mute=True)

    # Simulate 1 subscriber blocking bot (403) in batch 1, and 1 transient 500 error in batch 2
    overrides["40005"] = (403, {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked by the user"})
    overrides["40030"] = (500, {"ok": False, "error_code": 500, "description": "Internal Server Error"})

    # 1. Create Preview from quick template
    res_tpl = bc_cmd.handle_admin_broadcast_callback(
        _make_callback("bc:tpl:flash_sale"),
        cfg={},
        http_post=http_post,
        delay_seconds=0.0,
    )
    assert res_tpl["ok"] is True
    cid = res_tpl["campaign_id"]
    assert res_tpl["campaign"]["total_targets"] == 32

    # 2. Send Test to Admin (`bc:test:<id>`)
    before_test = len(calls)
    res_test = bc_cmd.handle_admin_broadcast_callback(
        _make_callback(f"bc:test:{cid}"),
        cfg={},
        http_post=http_post,
        delay_seconds=0.0,
    )
    assert res_test["ok"] is True
    assert res_test["action"] == "test_sent"
    test_sends = [c for c in calls[before_test:] if c["method"] == "sendMessage" and "[BẢN GỬI THỬ ADMIN]" in c["payload"].get("text", "")]
    assert len(test_sends) == 1
    assert test_sends[0]["payload"]["chat_id"] == ADMIN_ID
    # Still 0 customer broadcasts sent, campaign remains READY
    assert [c for c in calls if c["is_customer_bot"]] == []
    assert bc_svc.get_campaign(cid)["status"] == "READY"

    # 3. Confirm Send Full Broadcast (`bc:send:<id>`) -> executes Batch 1 (25 recipients)
    before_send = len(calls)
    res_b1 = bc_cmd.handle_admin_broadcast_callback(
        _make_callback(f"bc:send:{cid}"),
        cfg={},
        http_post=http_post,
        batch_size=25,
        delay_seconds=0.0,
    )
    assert res_b1["ok"] is True
    assert res_b1["action"] == "batch_partial"
    assert res_b1["has_more"] is True
    assert res_b1["remaining_count"] == 7
    assert res_b1["campaign"]["status"] == "PARTIAL"
    assert res_b1["campaign"]["sent_count"] == 24
    assert res_b1["campaign"]["blocked_count"] == 1

    # Verify progress card has `bc:resume:<cid>` button
    b1_ui = [c for c in calls[before_send:] if c["is_admin_bot"] and c["method"] in ("editMessageText", "sendMessage")][-1]
    b1_cbs = {b.get("callback_data") for b in _flatten_buttons(b1_ui["payload"].get("reply_markup"))}
    assert f"bc:resume:{cid}" in b1_cbs
    assert "Gửi Tiếp Phần Còn Lại" in json.dumps(b1_ui["payload"].get("reply_markup"), ensure_ascii=False)

    # 4. Click Resume (`bc:resume:<cid>`) -> executes Batch 2 (remaining 7 recipients) & completes
    before_resume = len(calls)
    res_b2 = bc_cmd.handle_admin_broadcast_callback(
        _make_callback(f"bc:resume:{cid}"),
        cfg={},
        http_post=http_post,
        batch_size=25,
        delay_seconds=0.0,
    )
    assert res_b2["ok"] is True
    assert res_b2["action"] == "batch_completed"
    assert res_b2["has_more"] is False
    assert res_b2["remaining_count"] == 0
    assert res_b2["campaign"]["status"] == "COMPLETED"
    assert res_b2["campaign"]["total_targets"] == 32
    assert res_b2["campaign"]["sent_count"] == 30
    assert res_b2["campaign"]["blocked_count"] == 1
    assert res_b2["campaign"]["failed_count"] == 1

    # Verify ZERO duplicates across all 32 active subscribers and 0 sends to muted users
    cust_calls = [c for c in calls if c["is_customer_bot"]]
    sent_chat_ids = [str(c["payload"]["chat_id"]) for c in cust_calls]
    assert len(sent_chat_ids) == 32
    assert len(set(sent_chat_ids)) == 32
    assert "49001" not in sent_chat_ids and "49002" not in sent_chat_ids

    # Verify Final Summary Report contents
    final_ui = [c for c in calls[before_resume:] if c["is_admin_bot"] and c["method"] in ("editMessageText", "sendMessage")][-1]
    report_txt = final_ui["payload"]["text"]
    assert "HOÀN TẤT CHIẾN DỊCH BROADCAST" in report_txt
    assert "Tổng mục tiêu: <b>32</b>" in report_txt
    assert "Đã gửi thành công: <b>30</b>" in report_txt
    assert "Khách đã chặn Bot: <b>1</b>" in report_txt
    assert "Lỗi: <b>1</b>" in report_txt

    # Verify 403 subscriber marked `is_blocked=True` in DB
    db = models.SessionLocal()
    try:
        sub_403 = db.query(models.TelegramSubscriber).filter_by(chat_id="40005").first()
        assert sub_403 is not None and sub_403.is_blocked is True
    finally:
        db.close()

    # 5. Re-clicking `bc:resume:<cid>` after COMPLETED is idempotent (0 extra customer sends)
    before_extra = len(calls)
    res_again = bc_cmd.handle_admin_broadcast_callback(
        _make_callback(f"bc:resume:{cid}"),
        cfg={},
        http_post=http_post,
        delay_seconds=0.0,
    )
    assert res_again["ok"] is True
    assert [c for c in calls[before_extra:] if c["is_customer_bot"]] == []


# ==============================================================================
# 5. CANCEL CAMPAIGN, ABORT COMPOSE, LIST HISTORY & ZERO TOKEN LEAK
# ==============================================================================

def test_cancel_campaign_abort_compose_list_and_zero_token_leak(panel_env):
    calls = panel_env["calls"]
    http_post = panel_env["http_post"]

    bc_svc.register_or_update_subscriber("50001", username="z1", first_name="Z1")

    # Compose -> `/cancel` aborts cleanly without creating campaign
    bc_cmd.handle_admin_broadcast_callback(_make_callback("bc:compose"), cfg={}, http_post=http_post)
    assert bc_cmd.get_admin_broadcast_state(ADMIN_ID) is not None
    res_abort = bc_cmd.handle_admin_broadcast_message(_make_message("/cancel"), cfg={}, http_post=http_post)
    assert res_abort["ok"] is True and res_abort["action"] == "aborted"
    assert bc_cmd.get_admin_broadcast_state(ADMIN_ID) is None
    assert bc_svc.list_campaigns() == []

    # Create preview -> Cancel (`bc:cancel:<id>`) -> subsequent `bc:send:<id>` blocked
    res_tpl = bc_cmd.handle_admin_broadcast_callback(_make_callback("bc:tpl:announcement"), cfg={}, http_post=http_post)
    cid = res_tpl["campaign_id"]

    res_cancel = bc_cmd.handle_admin_broadcast_callback(_make_callback(f"bc:cancel:{cid}"), cfg={}, http_post=http_post)
    assert res_cancel["ok"] is True
    assert res_cancel["action"] == "cancelled"
    assert bc_svc.get_campaign(cid)["status"] == "CANCELLED"

    res_send_after_cancel = bc_cmd.handle_admin_broadcast_callback(
        _make_callback(f"bc:send:{cid}"),
        cfg={},
        http_post=http_post,
        delay_seconds=0.0,
    )
    assert res_send_after_cancel["ok"] is False
    assert [c for c in calls if c["is_customer_bot"]] == []

    # `bc:list` renders history
    res_list = bc_cmd.handle_admin_broadcast_callback(_make_callback("bc:list"), cfg={}, http_post=http_post)
    assert res_list["ok"] is True and res_list["action"] == "list"

    # Zero Bot Token leaks across ALL message payloads
    all_payload_str = json.dumps([c["payload"] for c in calls], ensure_ascii=False)
    assert ADMIN_BOT_TOKEN not in all_payload_str
    assert CUSTOMER_BOT_TOKEN not in all_payload_str


# ==============================================================================
# 6. 429 RATE-LIMIT PAUSED -> RESUME, INLINE `/broadcast <text>` & FORCE REPLY
# ==============================================================================

def test_rate_limit_429_paused_resume_and_inline_broadcast_command(panel_env):
    calls = panel_env["calls"]
    http_post = panel_env["http_post"]
    overrides = panel_env["chat_status_overrides"]

    bc_svc.register_or_update_subscriber("60001", username="r1", first_name="R1")
    bc_svc.register_or_update_subscriber("60002", username="r2", first_name="R2")
    bc_svc.register_or_update_subscriber("60003", username="r3", first_name="R3")

    # Inline `/broadcast <HTML + CTA>` MUST still go through 2-step Preview (never auto-send!)
    res_inline = bc_cmd.handle_admin_broadcast_message(
        _make_message("/broadcast <b>Cập nhật bảo trì xong!</b>\nMở Web | https://dth206.vercel.app/"),
        cfg={},
        http_post=http_post,
    )
    assert res_inline["ok"] is True
    assert res_inline["action"] == "preview"
    cid = res_inline["campaign_id"]
    assert res_inline["campaign"]["status"] == "READY"
    assert res_inline["campaign"]["cta_label"] == "Mở Web"
    assert [c for c in calls if c["is_customer_bot"]] == []

    # Simulate Telegram 429 (retry_after=12s) on 2nd subscriber
    overrides["60002"] = (
        429,
        {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 12}},
    )
    before_send = len(calls)
    res_paused = bc_cmd.handle_admin_broadcast_callback(
        _make_callback(f"bc:send:{cid}"),
        cfg={},
        http_post=http_post,
        delay_seconds=0.0,
    )
    assert res_paused["ok"] is True
    assert res_paused["has_more"] is True
    assert res_paused["remaining_count"] == 2
    assert res_paused["campaign"]["status"] == "PAUSED"

    pause_ui = [c for c in calls[before_send:] if c["is_admin_bot"] and c["method"] in ("editMessageText", "sendMessage")][-1]
    assert "429" in pause_ui["payload"]["text"]
    assert "12 giây" in pause_ui["payload"]["text"]
    pause_cbs = {b.get("callback_data") for b in _flatten_buttons(pause_ui["payload"].get("reply_markup"))}
    assert f"bc:resume:{cid}" in pause_cbs

    # Clear 429 and click `bc:resume:<cid>` -> completes remaining 2 recipients with 0 duplicates
    overrides.pop("60002", None)
    res_done = bc_cmd.handle_admin_broadcast_callback(
        _make_callback(f"bc:resume:{cid}"),
        cfg={},
        http_post=http_post,
        delay_seconds=0.0,
    )
    assert res_done["ok"] is True
    assert res_done["has_more"] is False
    assert res_done["campaign"]["status"] == "COMPLETED"
    assert res_done["campaign"]["sent_count"] == 3

    # ForceReply `[#ACTION:BC_COMPOSE]` routing guard check
    assert bc_cmd.is_broadcast_command_or_state(ADMIN_ID, text="Tin mới", reply_to_text="[#ACTION:BC_COMPOSE]\nNhập tin") is True

