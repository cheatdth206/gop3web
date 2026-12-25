import json
from telegram_helpers import confirmed_admin_callback, confirmed_admin_message
from admin_helpers import seed_admin_session
import pathlib
import time
import uuid

import models
import services.telegram_admin_bot as tg_admin_bot
from app import app


ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent


def _admin_client():
    client = app.test_client()
    seed_admin_session(client)
    return client


def _create_voucher(code, amount, status="ACTIVE", remaining=None, used=0, note="Test voucher"):
    rem = amount if remaining is None else remaining
    db = models.SessionLocal()
    try:
        v = models.RefundVoucher(
            code=code,
            amount=rem,
            initial_amount=amount,
            remaining_amount=rem,
            used_amount=used,
            status=status,
            note=note,
            usage_history="[]",
        )
        db.add(v)
        db.commit()
    finally:
        db.close()


def _cleanup_vouchers(codes):
    db = models.SessionLocal()
    try:
        for c in codes:
            row = db.query(models.RefundVoucher).filter(models.RefundVoucher.code == c).first()
            if row:
                db.delete(row)
        db.commit()
    finally:
        db.close()


def _cleanup_orders(order_ids):
    db = models.SessionLocal()
    try:
        for oid in order_ids:
            row = db.get(models.Order, oid)
            if row:
                db.delete(row)
        db.commit()
    finally:
        db.close()


def test_single_delete_voucher_auth_404_409_force_and_order_preservation():
    tag = uuid.uuid4().hex[:6].upper()
    code_active = f"RFACT{tag}"
    code_revoked = f"RFREV{tag}"
    code_used = f"RFUSD{tag}"
    oid_hist = f"HLVCH{tag}"

    _create_voucher(code_active, 81000, status="ACTIVE", remaining=81000)
    _create_voucher(code_revoked, 20000, status="REVOKED", remaining=20000)
    _create_voucher(code_used, 30000, status="USED", remaining=0, used=30000)

    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid_hist,
                service_type="hotlike",
                package_id="fire",
                package_name="Tăng Hot Lửa",
                amount=0,
                amount_formatted="0đ",
                status="COMPLETED",
                partner_status="SUCCESS",
                zalo="0901122334",
                uid="99887766",
                token=uuid.uuid4().hex,
                quantity=2000,
                extra_data=json.dumps({"voucher_code": code_active, "voucher_discount": 19000}),
            )
        )
        db.commit()
    finally:
        db.close()

    unauth_client = app.test_client()
    client = _admin_client()

    try:
        # 1. Auth guard
        r_unauth = unauth_client.delete(f"/api/admin/refund-vouchers/{code_active}")
        assert r_unauth.status_code == 401

        # 2. Not found -> 404
        r_404 = client.delete(f"/api/admin/refund-vouchers/RFNOPE{tag}")
        assert r_404.status_code == 404
        assert r_404.get_json()["ok"] is False

        # 3. ACTIVE with remaining > 0 without force -> 409 need_force
        r_409 = client.delete(f"/api/admin/refund-vouchers/{code_active}")
        assert r_409.status_code == 409
        d_409 = r_409.get_json()
        assert d_409["ok"] is False
        assert d_409["need_force"] is True
        assert d_409["remaining_amount"] == 81000
        assert models.get_refund_voucher_by_code(None, code_active) is not None

        # 4. ACTIVE with force=true -> 200 deleted, historical Order preserved!
        r_del_active = client.delete(f"/api/admin/refund-vouchers/{code_active}?force=true")
        assert r_del_active.status_code == 200
        d_act = r_del_active.get_json()
        assert d_act["ok"] is True
        assert d_act["code"] == code_active
        assert isinstance(d_act.get("stats"), dict)
        assert models.get_refund_voucher_by_code(None, code_active) is None

        db = models.SessionLocal()
        try:
            hist_order = db.get(models.Order, oid_hist)
            assert hist_order is not None
            assert hist_order.get_extra("voucher_code") == code_active
        finally:
            db.close()

        # 5. POST /.../delete on REVOKED without force -> 200
        r_del_rev = client.post(f"/api/admin/refund-vouchers/{code_revoked}/delete", json={})
        assert r_del_rev.status_code == 200
        assert models.get_refund_voucher_by_code(None, code_revoked) is None

        # 6. DELETE on USED without force -> 200
        r_del_used = client.delete(f"/api/admin/refund-vouchers/{code_used}")
        assert r_del_used.status_code == 200
        assert models.get_refund_voucher_by_code(None, code_used) is None
    finally:
        _cleanup_vouchers([code_active, code_revoked, code_used])
        _cleanup_orders([oid_hist])


def test_batch_delete_codes_and_cleanup_inactive_preserves_active_vouchers():
    tag = uuid.uuid4().hex[:6].upper()
    c_keep = f"RFKP{tag}"
    c_act_del = f"RFAD{tag}"
    c_used = f"RFUS{tag}"
    c_rev = f"RFRV{tag}"

    _create_voucher(c_keep, 50000, status="ACTIVE", remaining=50000)
    _create_voucher(c_act_del, 25000, status="ACTIVE", remaining=25000)
    _create_voucher(c_used, 15000, status="USED", remaining=0, used=15000)
    _create_voucher(c_rev, 30000, status="REVOKED", remaining=30000)

    client = _admin_client()
    try:
        # 1. Batch delete with an active voucher without force -> 409 atomic abort
        r_block = client.post(
            "/api/admin/refund-vouchers/batch-delete",
            json={"codes": [c_act_del, c_used], "force": False},
        )
        assert r_block.status_code == 409
        d_blk = r_block.get_json()
        assert d_blk["need_force"] is True
        assert d_blk["active_with_balance_count"] == 1
        assert d_blk["active_total_remaining"] == 25000
        assert models.get_refund_voucher_by_code(None, c_act_del) is not None
        assert models.get_refund_voucher_by_code(None, c_used) is not None

        # 2. Batch delete with force=true -> deletes selected code
        r_force = client.post(
            "/api/admin/refund-vouchers/batch-delete",
            json={"codes": [c_act_del], "force": True},
        )
        assert r_force.status_code == 200
        d_f = r_force.get_json()
        assert d_f["ok"] is True
        assert d_f["deleted_count"] == 1
        assert d_f["deleted_codes"] == [c_act_del]
        assert models.get_refund_voucher_by_code(None, c_act_del) is None

        # 3. cleanup_inactive deletes USED & REVOKED while keeping ACTIVE with balance > 0
        r_clean = client.post(
            "/api/admin/refund-vouchers/batch-delete",
            json={"mode": "cleanup_inactive"},
        )
        assert r_clean.status_code == 200
        d_c = r_clean.get_json()
        assert d_c["ok"] is True
        assert d_c["mode"] == "cleanup_inactive"
        assert c_used in d_c["deleted_codes"]
        assert c_rev in d_c["deleted_codes"]
        assert c_keep not in d_c["deleted_codes"]
        assert models.get_refund_voucher_by_code(None, c_used) is None
        assert models.get_refund_voucher_by_code(None, c_rev) is None
        kept = models.get_refund_voucher_by_code(None, c_keep)
        assert kept is not None
        assert kept["remaining_amount"] == 50000
        assert kept["status"] == "ACTIVE"
    finally:
        _cleanup_vouchers([c_keep, c_act_del, c_used, c_rev])


def test_telegram_delvoucher_command_and_inline_callbacks(monkeypatch):
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "999")
    tag = uuid.uuid4().hex[:6].upper()
    code_cmd = f"RFTG{tag}"
    code_cb = f"RFCB{tag}"
    _create_voucher(code_cmd, 45000, status="ACTIVE", remaining=45000)
    _create_voucher(code_cb, 30000, status="ACTIVE", remaining=30000)

    sent_msgs = []
    edited_msgs = []
    cb_answers = []

    monkeypatch.setattr(tg_admin_bot, "tg_send_message", lambda cid, text, reply_markup=None, **kw: sent_msgs.append((cid, text, reply_markup)) or {"ok": True})
    monkeypatch.setattr(tg_admin_bot, "tg_edit_message", lambda cid, mid, text, reply_markup=None, **kw: edited_msgs.append((cid, mid, text, reply_markup)) or {"ok": True})
    monkeypatch.setattr(tg_admin_bot, "tg_answer_callback", lambda cb_id, text="", show_alert=False: cb_answers.append((cb_id, text, show_alert)) or {"ok": True})

    try:
        # 1. /delvoucher without args -> usage hint
        res_empty = confirmed_admin_message({
            "chat": {"id": 999, "type": "private"},
            "from": {"id": 999},
            "text": "/delvoucher",
        })
        assert res_empty["handled"] is True
        assert "/delvoucher" in sent_msgs[-1][1]

        # 2. /delvoucher <CODE> -> permanently deletes and responds with balance & status
        res_ok = confirmed_admin_message({
            "chat": {"id": 999, "type": "private"},
            "from": {"id": 999},
            "text": f"/delvoucher {code_cmd}",
        })
        assert res_ok["ok"] is True
        assert code_cmd in sent_msgs[-1][1]
        assert "45.000" in sent_msgs[-1][1]
        assert "ACTIVE" in sent_msgs[-1][1]
        assert models.get_refund_voucher_by_code(None, code_cmd) is None

        # 3. Inline 2-step delete: v:dl:<CODE> asks confirmation, v:dlc:<CODE> deletes
        tg_admin_bot.process_telegram_callback({
            "id": "cb1",
            "data": f"v:dl:{code_cb}",
            "from": {"id": 999},
            "message": {"chat": {"id": 999, "type": "private"}, "message_id": 99},
        })
        assert code_cb in edited_msgs[-1][2]
        assert "30.000" in edited_msgs[-1][2]
        assert models.get_refund_voucher_by_code(None, code_cb) is not None

        confirmed_admin_callback({
            "id": "cb2",
            "data": f"v:dlc:{code_cb}",
            "from": {"id": 999},
            "message": {"chat": {"id": 999, "type": "private"}, "message_id": 99},
        })
        assert code_cb in edited_msgs[-1][2]
        assert models.get_refund_voucher_by_code(None, code_cb) is None
    finally:
        _cleanup_vouchers([code_cmd, code_cb])


def test_voucher_delete_ui_contracts_and_css_balance():
    html = (ROOT_DIR / "templates" / "admin" / "vouchers.html").read_text(encoding="utf-8")
    js = (ROOT_DIR / "static" / "js" / "admin" / "vouchers.js").read_text(encoding="utf-8")
    css = (ROOT_DIR / "static" / "css" / "admin.css").read_text(encoding="utf-8")

    # HTML contracts
    for marker in (
        'id="voucherSelectAllCb"',
        'colspan="8"',
        'id="btnCleanupInactiveVouchers"',
        'id="voucherBulkBar"',
        'id="btnBulkDeleteVouchers"',
        'id="btnClearVoucherSelection"',
        'id="voucherDeleteConfirmModal"',
        'id="voucherDeleteActiveWarning"',
        'id="btnConfirmDeleteVoucher"',
        'id="modalTopupVoucher"',
        'id="modalVoucherHistory"',
    ):
        assert marker in html, f"vouchers.html missing {marker}"

    # JS contracts
    for marker in (
        "voucher-row-cb",
        'data-action="delete-voucher"',
        "openVoucherDeleteConfirmModal",
        "executePendingVoucherDelete",
        "/api/admin/refund-vouchers/batch-delete",
        'mode: "cleanup_inactive"',
        "C.renderSkeletonRows(tbody, 8, 4)",
        'C.renderEmptyRow(tbody, 8,',
        'data-action="topup-voucher"',
        'data-action="history-voucher"',
        'data-action="revoke-voucher"',
    ):
        assert marker in js, f"vouchers.js missing {marker}"

    # CSS brace balance & token usage
    assert css.count("{") == css.count("}")
    for marker in (
        ".voucher-bulk-bar",
        ".voucher-delete-warning-box",
        ".btn-admin-danger",
        ".is-deleting-row",
    ):
        assert marker in css, f"admin.css missing {marker}"
