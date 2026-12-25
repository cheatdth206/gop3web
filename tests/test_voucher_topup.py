import sys
from telegram_helpers import confirmed_admin_callback
from admin_helpers import arm_admin_csrf
import uuid
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod
import models
import services.telegram_admin_bot as tg_admin


def _login_admin(monkeypatch, password="test-voucher-topup-pw"):
    monkeypatch.setenv("ADMIN_PASSWORD", password)
    client = app_mod.app.test_client()
    r = client.post("/api/admin/login", json={"password": password})
    assert r.status_code == 200
    arm_admin_csrf(client)
    return client


def _uniq_code(prefix="RFTP"):
    return f"{prefix}{uuid.uuid4().hex[:6].upper()}"


def test_voucher_topup_math_history_and_auto_reactivate(monkeypatch):
    client = _login_admin(monkeypatch)
    code = _uniq_code("RFTM")

    # 0) Unauthenticated top-up must be rejected (401)
    anon = app_mod.app.test_client()
    assert anon.post(f"/api/admin/refund-vouchers/{code}/topup", json={"amount": 10000}).status_code == 401

    # 1) Create voucher 200,000đ
    r_create = client.post(
        "/api/admin/refund-vouchers",
        json={"amount": 200000, "code": code, "note": "Khởi tạo test"},
    )
    assert r_create.status_code == 201
    v0 = r_create.get_json()["voucher"]
    assert v0["remaining_amount"] == 200000
    assert v0["initial_amount"] == 200000
    assert v0["amount"] == 200000
    assert v0["status"] == "ACTIVE"

    # 2) Consume 180,000đ -> remaining 20,000đ / 200,000đ
    c1 = models.consume_refund_voucher(None, code=code, order_id="CS990001", order_amount=180000)
    assert c1["ok"] is True
    assert c1["remaining_amount"] == 20000

    # 3) Top-up +50,000đ -> MUST become 70,000đ / 250,000đ (ratio <= 100%)
    r_tp1 = client.post(
        f"/api/admin/refund-vouchers/{code}/topup",
        json={"amount": 50000, "note": "Bù chênh lệch chuyển khoản"},
    )
    assert r_tp1.status_code == 200
    d1 = r_tp1.get_json()
    assert d1["ok"] is True
    assert d1["added_amount"] == 50000
    assert d1["reactivated"] is False
    v1 = d1["voucher"]
    assert v1["remaining_amount"] == 70000
    assert v1["amount"] == 70000
    assert v1["initial_amount"] == 250000
    assert v1["used_amount"] == 180000
    assert v1["status"] == "ACTIVE"
    assert "Bù chênh lệch chuyển khoản" in (v1.get("note") or "")
    topup_entries = [h for h in v1["usage_history"] if h.get("type") == "TOPUP"]
    assert len(topup_entries) == 1
    assert topup_entries[0]["amount"] == 50000
    assert topup_entries[0]["remaining_after"] == 70000
    assert topup_entries[0]["note"] == "Bù chênh lệch chuyển khoản"
    assert isinstance(topup_entries[0]["at"], int) and topup_entries[0]["at"] > 0

    # Customer /api/voucher/check immediately reflects 70,000đ
    r_chk1 = anon.post("/api/voucher/check", json={"code": code, "amount": 100000})
    assert r_chk1.status_code == 200
    assert r_chk1.get_json()["remaining_amount"] == 70000
    assert r_chk1.get_json()["initial_amount"] == 250000

    # 4) Consume remaining 70,000đ -> USED (0đ)
    c2 = models.consume_refund_voucher(None, code=code, order_id="CS990002", order_amount=70000)
    assert c2["ok"] is True
    assert c2["remaining_amount"] == 0
    assert c2["status"] == "USED"
    assert anon.post("/api/voucher/check", json={"code": code, "amount": 10000}).status_code == 400

    # 5) Top-up +30,000đ on USED voucher -> AUTO-REACTIVATE to ACTIVE (30,000đ / 280,000đ)
    r_tp2 = client.post(
        f"/api/admin/refund-vouchers/{code}/topup",
        json={"amount": 30000, "note": "Mở lại mã cho khách quen"},
    )
    assert r_tp2.status_code == 200
    d2 = r_tp2.get_json()
    assert d2["reactivated"] is True
    v2 = d2["voucher"]
    assert v2["status"] == "ACTIVE"
    assert v2["remaining_amount"] == 30000
    assert v2["amount"] == 30000
    assert v2["initial_amount"] == 280000
    assert v2["used_amount"] == 250000
    assert "stats" in d2 and isinstance(d2["stats"]["active_count"], int)

    # Customer can immediately reuse the exact same reactivated code
    r_chk2 = anon.post("/api/voucher/check", json={"code": code, "amount": 50000})
    assert r_chk2.status_code == 200
    assert r_chk2.get_json()["remaining_amount"] == 30000

    # 6) Revoke voucher then top-up +10,000đ -> AUTO-REACTIVATE from REVOKED to ACTIVE
    r_rev = client.post(f"/api/admin/refund-vouchers/{code}/revoke")
    assert r_rev.status_code == 200
    assert anon.post("/api/voucher/check", json={"code": code, "amount": 10000}).status_code == 400

    r_tp3 = client.post(f"/api/admin/refund-vouchers/{code}/topup", json={"amount": 10000})
    assert r_tp3.status_code == 200
    d3 = r_tp3.get_json()
    assert d3["reactivated"] is True
    assert d3["voucher"]["status"] == "ACTIVE"
    assert d3["voucher"]["remaining_amount"] == 40000
    assert d3["voucher"]["initial_amount"] == 290000

    r_chk3 = anon.post("/api/voucher/check", json={"code": code, "amount": 40000})
    assert r_chk3.status_code == 200
    assert r_chk3.get_json()["covers_full"] is True

    # 7) Releasing an earlier order after top-ups keeps balances & used_order_code consistent
    released = models.release_refund_voucher_for_order(None, "CS990002")
    assert released is True
    v_after_rel = models.get_refund_voucher_by_code(None, code)
    assert v_after_rel["remaining_amount"] == 110000
    assert v_after_rel["initial_amount"] == 290000
    assert v_after_rel["used_order_code"] == "CS990001"


def test_voucher_topup_strict_validation_and_duplicate_topup_flag(monkeypatch):
    client = _login_admin(monkeypatch)
    code = _uniq_code("RFVL")

    assert client.post("/api/admin/refund-vouchers", json={"amount": 20000, "code": code}).status_code == 201

    # Strict rejection of invalid amounts
    for bad_amount in (-10000, -1, 0, 500, 999, 1500.5, True, False, None, "", "NaN", "abc", "1000.5", "-5000"):
        r_bad = client.post(
            f"/api/admin/refund-vouchers/{code}/topup",
            json={"amount": bad_amount},
        )
        assert r_bad.status_code == 400, f"Expected 400 for amount={bad_amount!r}, got {r_bad.status_code}"

    # Balance completely unchanged after all invalid attempts
    assert models.get_refund_voucher_by_code(None, code)["remaining_amount"] == 20000

    # Non-existent code -> 404
    assert client.post("/api/admin/refund-vouchers/RF_NO_SUCH_CODE/topup", json={"amount": 10000}).status_code == 404

    # Duplicate code without topup_if_exists -> 409 with duplicate=True & existing_voucher
    r_dup = client.post("/api/admin/refund-vouchers", json={"amount": 15000, "code": code})
    assert r_dup.status_code == 409
    dup_body = r_dup.get_json()
    assert dup_body["duplicate"] is True
    assert dup_body["existing_voucher"]["code"] == code

    # Duplicate code WITH topup_if_exists=True -> 200 and accumulates directly
    r_smart = client.post(
        "/api/admin/refund-vouchers",
        json={"amount": 15000, "code": code, "note": "Cộng dồn tạo nhanh", "topup_if_exists": True},
    )
    assert r_smart.status_code == 200
    smart_body = r_smart.get_json()
    assert smart_body["topped_up"] is True
    assert smart_body["voucher"]["remaining_amount"] == 35000
    assert smart_body["voucher"]["initial_amount"] == 35000


def test_telegram_admin_bot_voucher_topup_inline_and_force_reply(monkeypatch):
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "999")
    code = _uniq_code("RFTG")
    models.create_refund_voucher_manual(None, amount=20000, code=code, note="Seed TG test")

    sent_messages = []
    edited_messages = []
    answered_cbs = []
    force_replies = []

    monkeypatch.setattr(tg_admin, "tg_send_message", lambda chat_id, text, reply_markup=None, **kw: sent_messages.append((chat_id, text, reply_markup)) or {"ok": True})
    monkeypatch.setattr(tg_admin, "tg_edit_message", lambda chat_id, msg_id, text, reply_markup=None, **kw: edited_messages.append((chat_id, msg_id, text, reply_markup)) or {"ok": True})
    monkeypatch.setattr(tg_admin, "tg_answer_callback", lambda cb_id, text="", show_alert=False: answered_cbs.append((cb_id, text, show_alert)) or {"ok": True})
    orig_force_reply = tg_admin.tg_send_force_reply
    monkeypatch.setattr(
        tg_admin,
        "tg_send_force_reply",
        lambda chat_id, action_tag, prompt_text, placeholder="": force_replies.append((chat_id, action_tag, prompt_text)) or orig_force_reply(chat_id, action_tag, prompt_text, placeholder),
    )

    # 1) List screen includes top-up button for the voucher
    list_text, list_kb = tg_admin._render_vouchers_screen(1)
    assert code in list_text
    flat_cbs = [btn.get("callback_data", "") for row in list_kb["inline_keyboard"] for btn in row]
    assert f"v:tp:{code}" in flat_cbs
    assert f"v:dt:{code}" in flat_cbs

    # 2) Open top-up quick menu via callback v:tp:<code>
    tg_admin.process_telegram_callback(
        {"id": "cb1", "data": f"v:tp:{code}", "from": {"id": 999}, "message": {"message_id": 10, "chat": {"id": 999, "type": "private"}}},
    )
    tp_kb = edited_messages[-1][3]
    tp_cbs = [btn.get("callback_data", "") for row in tp_kb["inline_keyboard"] for btn in row]
    for quick in ("10000", "20000", "50000", "100000"):
        assert f"v:tpa:{code}:{quick}" in tp_cbs
    assert f"v:tpc:{code}" in tp_cbs

    # 3) Quick +50,000đ callback v:tpa:<code>:50000
    res_quick = confirmed_admin_callback(
        {"id": "cb2", "data": f"v:tpa:{code}:50000", "from": {"id": 999}, "message": {"message_id": 10, "chat": {"id": 999, "type": "private"}}},
    )
    assert res_quick["ok"] is True
    v_mid = models.get_refund_voucher_by_code(None, code)
    assert v_mid["remaining_amount"] == 70000
    assert v_mid["initial_amount"] == 70000

    # 4) Custom amount callback v:tpc:<code> emits [#ACTION:VOUCHER_TOPUP:<CODE>]
    tg_admin.process_telegram_callback(
        {"id": "cb3", "data": f"v:tpc:{code}", "from": {"id": 999}, "message": {"message_id": 10, "chat": {"id": 999, "type": "private"}}},
    )
    assert force_replies[-1][1] == f"VOUCHER_TOPUP:{code}"
    assert f"[#ACTION:VOUCHER_TOPUP:{code}]" in sent_messages[-1][1]

    # 5) ForceReply invalid inputs rejected without changing balance
    for bad_reply in ("-5000", "0", "500", "NaN", "abc", "1200.5"):
        r_inv = tg_admin._handle_force_reply_submission(
            ["VOUCHER_TOPUP", code],
            {"text": bad_reply},
            999,
        )
        assert r_inv["ok"] is False
    assert models.get_refund_voucher_by_code(None, code)["remaining_amount"] == 70000

    # 6) ForceReply valid custom amount + note
    r_fr = tg_admin._handle_force_reply_submission(
        ["VOUCHER_TOPUP", code],
        {"text": "25000 | Bù thưởng Telegram"},
        999,
    )
    assert r_fr["ok"] is True
    v_final = models.get_refund_voucher_by_code(None, code)
    assert v_final["remaining_amount"] == 95000
    assert v_final["initial_amount"] == 95000
    assert "Bù thưởng Telegram" in (v_final.get("note") or "")


def test_voucher_topup_web_ui_assets_present():
    html = (ROOT_DIR / "templates" / "admin" / "vouchers.html").read_text(encoding="utf-8")
    js = (ROOT_DIR / "static" / "js" / "admin" / "vouchers.js").read_text(encoding="utf-8")
    css = (ROOT_DIR / "static" / "css" / "admin.css").read_text(encoding="utf-8")

    for marker in (
        'id="modalTopupVoucher"',
        'id="topupVoucherAmount"',
        'id="topupVoucherNote"',
        'id="topupVoucherNewBalance"',
        'id="topupReactivateBadge"',
        'id="btnConfirmTopupVoucher"',
        'data-amount="10000"',
        'data-amount="20000"',
        'data-amount="50000"',
        'data-amount="100000"',
        'data-amount="200000"',
    ):
        assert marker in html

    for marker in (
        'data-action="topup-voucher"',
        "btn-accept",
        "/topup",
        "topup_if_exists",
        "is-topup",
        "parseStrictPositiveInt",
        "openTopupModal",
        "updateTopupPreview",
    ):
        assert marker in js

    for marker in (
        ".voucher-usage-item.is-topup",
        ".voucher-topup-modal-card",
        ".topup-preview-box",
        ".topup-reactivate-notice",
    ):
        assert marker in css
