import json
from admin_helpers import seed_admin_session
from order_owner import owner_headers
import subprocess
import sys
import uuid
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as app_module
import models
from services import fulfillment as fulfillment_mod
from services import partners as partners_mod
from services import telegram_admin_bot as tg_admin_bot
from services import telegram_bot as tg_bot


def _admin_client():
    client = app_module.app.test_client()
    seed_admin_session(client)
    return client


def _make_order(**kwargs):
    kwargs.setdefault("token", uuid.uuid4().hex)
    return models.Order(**kwargs)


def _cleanup_ids(order_ids=(), batch_codes=(), voucher_codes=()):
    db = models.SessionLocal()
    try:
        for oid in order_ids:
            row = db.get(models.Order, oid)
            if row:
                db.delete(row)
        if hasattr(models, "CartBatch"):
            for bc in batch_codes:
                cb = db.get(models.CartBatch, bc)
                if cb:
                    db.delete(cb)
        for vc in voucher_codes:
            vr = db.query(models.RefundVoucher).filter(models.RefundVoucher.code == vc).first()
            if vr:
                db.delete(vr)
        db.commit()
    finally:
        db.close()


def test_public_apis_hide_all_supplier_and_internal_errors_while_preserving_locket_vip_and_admin_logs():
    tag = uuid.uuid4().hex[:6].upper()
    bcode = f"CARTSEC{tag}"
    oid_lk = f"{bcode}-1"
    oid_mxh = f"{bcode}-2"
    oid_hl = f"{bcode}-3"

    raw_mxh_err = "Not enough balance on https://tangtim.vn/api/v2 (insufficient balance)"
    raw_hl_err = (
        "URL: https://autonhanh.com/api/batches | HTTP N/A | "
        "Response: HTTPSConnectionPool(host='autonhanh.com', port=443): Read timed out. (read timeout=25)"
    )

    db = models.SessionLocal()
    try:
        o_lk = _make_order(
            order_id=oid_lk,
            batch_code=bcode,
            service_type="locket",
            package_id="with_dns",
            package_type="with_dns",
            package_name="Gói Giữ Gold (Vĩnh Viễn)",
            username="khachvip99",
            uid="uid_locket_99",
            target="khachvip99",
            zalo="0988777666",
            amount=0,
            status="COMPLETED",
            partner_status="SUCCESS",
            dns_link=f"/download-config?u=khachvip99&order_id={oid_lk}",
            module_link=partners_mod.LOCKET_SHADOW_MODULE_URL,
            token="tok_locket_vip_test",
        )
        o_lk.set_extra("item_amount", 25000)
        o_lk.set_extra("voucher_discount", 25000)
        o_lk.set_extra("show_locket_vip_config", True)

        o_mxh = _make_order(
            order_id=oid_mxh,
            batch_code=bcode,
            service_type="mxh",
            package_id="101",
            package_name="Like Bài Viết Facebook",
            link="https://www.facebook.com/ngoc.ruby3160/posts/pfbid02veryLongPublicPostHash1234567890",
            target="https://www.facebook.com/ngoc.ruby3160/posts/pfbid02veryLongPublicPostHash1234567890",
            quantity=1000,
            zalo="0988777666",
            amount=0,
            status="FAILED",
            partner_status="FAILED",
            cancel_reason=raw_mxh_err,
        )
        o_mxh.set_extra("error_msg", raw_mxh_err)
        o_mxh.set_extra("note", raw_mxh_err)
        o_mxh.set_extra("tangtim_error", raw_mxh_err)
        o_mxh.set_extra("item_amount", 10000)

        o_hl = _make_order(
            order_id=oid_hl,
            batch_code=bcode,
            service_type="hotlike",
            package_id="fire",
            package_name="Tăng Hot Lửa Liên Quân",
            uid="1234567890123",
            code="1234567890123",
            quantity=2000,
            zalo="0988777666",
            amount=0,
            status="FAILED",
            partner_status="FAILED",
            cancel_reason=raw_hl_err,
        )
        o_hl.set_extra("error_msg", raw_hl_err)
        o_hl.set_extra("note", raw_hl_err)
        o_hl.set_extra("autonhanh_error", raw_hl_err)
        o_hl.set_extra("needs_sync_verify", True)
        o_hl.set_extra("item_amount", 5000)

        cb = models.CartBatch(
            batch_code=bcode,
            zalo="0988777666",
            total_amount=0,
            status="FAILED",
            item_count=3,
            items_json=json.dumps([
                {"order_id": oid_lk, "service_type": "locket", "status": "COMPLETED", "show_locket_vip_config": True},
                {"order_id": oid_mxh, "service_type": "mxh", "status": "FAILED", "error_msg": raw_mxh_err},
                {"order_id": oid_hl, "service_type": "hotlike", "status": "FAILED", "error_msg": raw_hl_err},
            ], ensure_ascii=False),
        )

        db.add_all([o_lk, o_mxh, o_hl, cb])
        db.commit()

        # Admin to_dict MUST still preserve 100% full raw logs for debugging
        assert "Not enough balance" in (o_mxh.to_dict().get("error_msg") or "")
        assert "autonhanh.com/api/batches" in (o_hl.to_dict().get("error_msg") or "")

        # CartBatch.to_dict(for_client=True) MUST scrub all supplier leaks
        cb_pub = cb.to_dict(for_client=True)
        cb_dump = json.dumps(cb_pub, ensure_ascii=False).lower()
        for forbidden in ("autonhanh", "tangtim", "not enough balance", "httpsconnectionpool", "read timed out", "/api/batches"):
            assert forbidden not in cb_dump
        assert cb_pub["is_system_dispatching"] is False
        assert cb_pub["is_terminal_negative"] is True
        assert cb_pub["status_text"] == "Thất bại"
    finally:
        db.close()

    try:
        client = app_module.app.test_client()
        endpoints = [
            f"/api/orders/lookup?q={bcode}&phone=0988777666",
            f"/api/cart/status/{bcode}",
            f"/api/orders/lookup?q={oid_mxh}&phone=0988777666",
            f"/api/orders/lookup?q={oid_hl}&phone=0988777666",
            f"/api/payment/check/{oid_mxh}",
            f"/api/payment/check/{oid_hl}",
        ]
        forbidden_tokens = (
            "autonhanh",
            "autonanh",
            "tangtim",
            "not enough balance",
            "insufficient",
            "httpsconnectionpool",
            "read timed out",
            "/api/batches",
            "/api/v2",
            "không đủ số dư",
        )
        for url in endpoints:
            code = url.rsplit("/", 1)[-1]
            resp = client.get(url, headers=owner_headers(code))
            assert resp.status_code == 200, f"{url} returned {resp.status_code}"
            body_text = json.dumps(resp.get_json(), ensure_ascii=False).lower()
            for tok in forbidden_tokens:
                assert tok not in body_text, f"Leaked '{tok}' in {url}: {body_text[:400]}"

        # Verify FAILED state cleanly maps to terminal negative (no leaks) & preserved Locket Gold VIP config in batch lookup
        batch_json = client.get(f"/api/orders/lookup?q={bcode}&phone=0988777666").get_json()
        batch_obj = batch_json["orders"][0]
        assert batch_obj["is_system_dispatching"] is False
        assert batch_obj["is_terminal_negative"] is True
        assert batch_obj["status_text"] == "Thất bại"
        items_by_id = {it["order_id"]: it for it in batch_obj["items"]}

        lk_item = items_by_id[oid_lk]
        assert lk_item["show_locket_vip_config"] is True
        assert lk_item.get("dns_link")
        assert lk_item.get("module_link")
        assert lk_item.get("shadowrocket_install_url")

        for fail_oid in (oid_mxh, oid_hl):
            fi = items_by_id[fail_oid]
            assert fi["is_system_dispatching"] is False
            assert fi["is_terminal_negative"] is True
            assert fi["progress_percent"] == 0
            assert fi["status_text"] == "Thất bại"
            assert fi["error_msg"] is None
        # Customer's own Facebook URL MUST still be preserved cleanly
        assert "facebook.com/ngoc.ruby3160" in (items_by_id[oid_mxh].get("link") or "")
    finally:
        _cleanup_ids([oid_lk, oid_mxh, oid_hl], [bcode])


def test_vercel_max_duration_60_and_autonhanh_timeout_with_sync_verify_guard(monkeypatch):
    vercel_cfg = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert vercel_cfg["functions"]["api/index.py"]["memory"] == 512
    assert vercel_cfg["functions"]["api/index.py"]["maxDuration"] == 15
    assert partners_mod.AUTONHANH_BATCH_TIMEOUT == (5, 25)

    tag = uuid.uuid4().hex[:6].upper()
    oid = f"HLTO{tag}"
    uid = f"999000{tag}"

    db = models.SessionLocal()
    try:
        db.add(_make_order(
            order_id=oid,
            service_type="hotlike",
            package_id="fire",
            package_name="Tăng Hot Lửa Liên Quân",
            uid=uid,
            code=uid,
            quantity=1000,
            zalo="0911222333",
            amount=10000,
            status="PAID",
            partner_status="WAITING",
        ))
        db.commit()
    finally:
        db.close()

    posted_timeouts = []
    tg_alerts = []

    def fake_post(url, *args, **kwargs):
        posted_timeouts.append(kwargs.get("timeout"))
        raise requests.exceptions.ReadTimeout("HTTPSConnectionPool(host='autonhanh.com'): Read timed out. (read timeout=25)")

    class DummyResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)
            self.headers = {}

        def json(self):
            return self._payload

    def fake_get(url, *args, **kwargs):
        return DummyResp(200, {
            "batches": [
                {
                    "id": "an_batch_sync_777",
                    "targetUid": uid,
                    "quantity": 1000,
                    "serviceCode": "FOLLOWHOT",
                    "status": "RUNNING",
                }
            ]
        })

    monkeypatch.setattr(partners_mod, "_autonanh_headers", lambda cfg, force_login=False: ({"X-Api-Token": "tok"}, "api_token", None))
    monkeypatch.setattr(partners_mod, "pooled_post", fake_post)
    monkeypatch.setattr(partners_mod, "pooled_get", fake_get)
    monkeypatch.setattr(partners_mod, "send_telegram_msg", lambda msg, **kw: tg_alerts.append((msg, kw)) or True)

    try:
        ok1, err1 = partners_mod.autonhanh_submit_hotlike_order(
            {"order_id": oid, "service_type": "hotlike", "hotlike_type": "fire", "uid": uid, "quantity": 1000},
            an_cfg={"api_token": "tok"},
        )
        assert ok1 is False
        assert "Read timed out" in str(err1)
        assert posted_timeouts == [(5, 25), (5, 25)]

        # DB MUST flag needs_sync_verify = True after ReadTimeout
        db = models.SessionLocal()
        try:
            row = db.get(models.Order, oid)
            assert row.get_extra("needs_sync_verify") is True
        finally:
            db.close()

        # Retry MUST verify GET /batches first and link existing batch WITHOUT calling POST /batches again!
        ok2, res2 = partners_mod.autonhanh_submit_hotlike_order(
            {"order_id": oid, "service_type": "hotlike", "hotlike_type": "fire", "uid": uid, "quantity": 1000},
            an_cfg={"api_token": "tok"},
        )
        assert ok2 is True
        assert res2["id"] == "an_batch_sync_777"
        assert len(posted_timeouts) == 2  # 1 initial + 1 ReadTimeout retry; ZERO duplicate POST on sync-verify!

        db = models.SessionLocal()
        try:
            row = db.get(models.Order, oid)
            assert row.partner_order_id == "an_batch_sync_777"
            assert row.status == "PROCESSING"
            assert row.get_extra("needs_sync_verify") is False
        finally:
            db.close()
    finally:
        _cleanup_ids([oid])


def test_instant_qr_low_balance_alert_with_retry_button_and_timeout_alert(monkeypatch):
    tag = uuid.uuid4().hex[:6].upper()
    bcode = f"CARTALR{tag}"
    oid_tt = f"{bcode}-1"
    oid_hl = f"{bcode}-2"

    db = models.SessionLocal()
    try:
        db.add_all([
            _make_order(
                order_id=oid_tt,
                batch_code=bcode,
                service_type="mxh",
                package_id="101",
                package_name="Like Facebook Nhanh",
                link="https://facebook.com/post/123",
                quantity=500,
                zalo="0900111222",
                amount=10000,
                status="PAID",
                partner_status="WAITING",
            ),
            _make_order(
                order_id=oid_hl,
                batch_code=bcode,
                service_type="hotlike",
                package_id="fire",
                package_name="Tăng Hot Lửa",
                uid="888777666",
                code="888777666",
                quantity=1000,
                zalo="0900111222",
                amount=10000,
                status="PAID",
                partner_status="WAITING",
            ),
        ])
        db.commit()
    finally:
        db.close()

    qr_calls = []
    msg_calls = []

    def fake_low_bal_qr(**kwargs):
        qr_calls.append(kwargs)
        kb = tg_admin_bot.build_low_balance_keyboard(kwargs.get("partner", "tangtim"), order_id=kwargs.get("order_id", ""))
        kwargs["_built_kb"] = kb
        return {"ok": True, "method": "sendPhoto", "qr_url": "https://img.vietqr.io/demo.png"}

    monkeypatch.setattr(tg_bot, "send_low_balance_alert_with_qr", fake_low_bal_qr)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda msg, **kw: msg_calls.append((msg, kw)) or True)

    try:
        res_tt = fulfillment_mod.fulfill_single_order(
            oid_tt,
            tangtim_fn=lambda order_payload: (False, "Not enough balance"),
            notify_fail=True,
        )
        assert res_tt["ok"] is False
        assert len(qr_calls) == 1
        assert qr_calls[0]["partner"] == "tangtim"
        assert qr_calls[0]["force"] is True
        assert qr_calls[0]["order_id"] == oid_tt
        assert qr_calls[0]["batch_code"] == bcode
        kb_rows = tg_admin_bot.build_low_balance_keyboard("tangtim", order_id=oid_tt)["inline_keyboard"]
        assert kb_rows[0][0]["text"] == "🚀 Đẩy Lại Đơn Ngay"
        assert kb_rows[0][0]["callback_data"] == f"o:rt:{oid_tt}"

        res_hl = fulfillment_mod.fulfill_single_order(
            oid_hl,
            autonhanh_fn=lambda order_payload, force=False: (False, "URL: https://autonhanh.com/api/batches | Read timed out"),
            notify_fail=True,
        )
        assert res_hl["ok"] is False
        assert len(msg_calls) == 1
        sent_text, sent_kw = msg_calls[0]
        assert "TIMEOUT" in sent_text.upper()
        assert oid_hl in sent_text
        retry = [b for row in sent_kw["reply_markup"]["inline_keyboard"] for b in row
                 if b.get("callback_data") == f"o:rt:{oid_hl}"]
        assert len(retry) == 1 and "Chạy lại" in retry[0]["text"]

        db = models.SessionLocal()
        try:
            hl_row = db.get(models.Order, oid_hl)
            assert hl_row.get_extra("needs_sync_verify") is True
        finally:
            db.close()
    finally:
        _cleanup_ids([oid_tt, oid_hl], [bcode])


def test_voucher_balance_restored_on_admin_delete_cancel_and_telegram_refund():
    tag = uuid.uuid4().hex[:6].upper()
    vcode = f"RFREST{tag}"
    bcode = f"CARTVR{tag}"
    oid_lk = f"{bcode}-1"
    oid_mxh = f"{bcode}-2"
    oid_hl = f"{bcode}-3"
    oid_tg = f"TTTG{tag}"

    db = models.SessionLocal()
    try:
        # 1. Create a 50,000đ voucher and consume it completely across 3 batch items + 1 single order -> USED (0đ left)
        v = models.RefundVoucher(
            code=vcode,
            amount=0,
            initial_amount=50000,
            remaining_amount=0,
            used_amount=50000,
            status="USED",
            used_order_code=bcode,
            usage_history=json.dumps([
                {"order_id": bcode, "deducted_amount": 40000, "remaining_after": 10000},
                {"order_id": oid_tg, "deducted_amount": 10000, "remaining_after": 0},
            ]),
        )
        o_lk = _make_order(
            order_id=oid_lk, batch_code=bcode, service_type="locket", package_name="Locket Gold",
            amount=0, status="COMPLETED", partner_status="SUCCESS",
        )
        o_lk.set_extra("voucher_code", vcode)
        o_lk.set_extra("voucher_discount", 25000)

        o_mxh = _make_order(
            order_id=oid_mxh, batch_code=bcode, service_type="mxh", package_name="Like FB",
            amount=0, status="FAILED", partner_status="FAILED",
        )
        o_mxh.set_extra("voucher_code", vcode)
        o_mxh.set_extra("voucher_discount", 10000)

        o_hl = _make_order(
            order_id=oid_hl, batch_code=bcode, service_type="hotlike", package_name="Tăng Hot",
            amount=0, status="FAILED", partner_status="FAILED",
        )
        o_hl.set_extra("voucher_code", vcode)
        o_hl.set_extra("voucher_discount", 5000)

        o_tg = _make_order(
            order_id=oid_tg, service_type="mxh", package_name="Tim TikTok",
            amount=0, paid_at=models.now_gmt7(), status="FAILED", partner_status="FAILED",
        )
        o_tg.set_extra("voucher_code", vcode)
        o_tg.set_extra("voucher_discount", 10000)

        db.add_all([v, o_lk, o_mxh, o_hl, o_tg])
        db.commit()
    finally:
        db.close()

    try:
        client = _admin_client()

        # A. Delete ONLY failed child oid_mxh (10,000đ) -> voucher reactivates ACTIVE with 10,000đ (NOT 40,000đ!)
        r_del = client.post("/api/admin/order/delete", json={"order_id": oid_mxh})
        assert r_del.status_code == 200
        d_del = r_del.get_json()
        assert d_del["ok"] is True
        assert d_del["voucher_restored"]["code"] == vcode
        assert d_del["voucher_restored"]["amount"] == 10000

        db = models.SessionLocal()
        try:
            vr = db.query(models.RefundVoucher).filter(models.RefundVoucher.code == vcode).first()
            assert vr.status == "ACTIVE"
            assert vr.remaining_amount == 10000
            assert vr.used_amount == 40000
        finally:
            db.close()

        # B. Cancel failed child oid_hl (5,000đ) via /api/admin/order/update-status -> remaining becomes 15,000đ
        r_upd = client.post("/api/admin/order/update-status", json={"order_id": oid_hl, "status": "CANCELLED"})
        assert r_upd.status_code == 200
        d_upd = r_upd.get_json()
        assert d_upd["success"] is True
        assert d_upd["voucher_restored"]["amount"] == 5000

        # Calling cancel again on oid_hl MUST be idempotent (no double refund!)
        r_upd2 = client.post("/api/admin/order/update-status", json={"order_id": oid_hl, "status": "CANCELLED"})
        assert r_upd2.status_code == 200
        assert r_upd2.get_json().get("voucher_restored") is None

        db = models.SessionLocal()
        try:
            vr = db.query(models.RefundVoucher).filter(models.RefundVoucher.code == vcode).first()
            assert vr.remaining_amount == 15000
            assert vr.used_amount == 35000
        finally:
            db.close()

        # C. Telegram Admin Bot _action_order_refund on 0đ voucher-paid single order restores 10,000đ -> 25,000đ
        ok_rf, msg_rf = tg_admin_bot._action_order_refund(oid_tg)
        assert ok_rf is True
        assert vcode in msg_rf
        assert "10,000" in msg_rf or "10.000" in msg_rf

        db = models.SessionLocal()
        try:
            vr = db.query(models.RefundVoucher).filter(models.RefundVoucher.code == vcode).first()
            assert vr.status == "ACTIVE"
            assert vr.remaining_amount == 25000
            assert vr.used_amount == 25000  # Exactly Locket Gold COMPLETED item remains used!
        finally:
            db.close()
    finally:
        _cleanup_ids([oid_lk, oid_mxh, oid_hl, oid_tg], [bcode], [vcode])


def test_frontend_url_truncation_sanitization_and_css_layout():
    js_src = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
    css_src = (ROOT / "static" / "css" / "style.css").read_text(encoding="utf-8")

    # Verify CSS layout prevents long URL collision with status badge
    assert ".lookup-batch-item {" in css_src
    assert "align-items: flex-start;" in css_src
    assert "gap: 14px;" in css_src
    assert ".lookup-batch-item-main {" in css_src
    assert "overflow-wrap: anywhere;" in css_src
    assert "word-break: break-word;" in css_src
    assert ".lookup-batch-item-status {" in css_src
    assert "flex-shrink: 0;" in css_src
    assert "white-space: nowrap;" in css_src
    assert ".status-pill.dispatching {" in css_src
    assert "buildLocketVipBoxHtml(it)" in js_src

    # Execute actual JS helpers in Node.js to verify truncation & leak scrubbing
    node_script = r"""
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync(process.argv[1], 'utf8');
const fnMatches = [
  /function truncateDisplayTarget\([\s\S]*?\n\}/,
  /function isOrderSystemDispatching\([\s\S]*?\n\}/,
  /function stripLeadingStatusIcon\([\s\S]*?\n\}/,
  /function resolveLookupTrackingState\([\s\S]*?\n\}/,
  /function sanitizeClientDisplayNote\([\s\S]*?\n\}/,
];
const ctx = {};
vm.createContext(ctx);
for (const re of fnMatches) {
  const m = src.match(re);
  if (!m) throw new Error('Missing JS helper: ' + re);
  vm.runInContext(m[0], ctx);
}

const longUrl = 'https://www.facebook.com/ngoc.ruby3160/posts/pfbid02veryLongPostHash1234567890';
const shortTarget = ctx.truncateDisplayTarget(longUrl, 55);
if (!shortTarget.startsWith('facebook.com/ngoc.ruby3160')) throw new Error('Bad truncation: ' + shortTarget);
if (!shortTarget.endsWith('...') || shortTarget.length > 55) throw new Error('Too long: ' + shortTarget);

if (ctx.isOrderSystemDispatching({ status: 'FAILED', needs_customer_update: false }) !== false) {
  throw new Error('Expected FAILED NOT to be dispatching');
}
if (ctx.isOrderSystemDispatching({ status: 'MANUAL_REVIEW', needs_customer_update: false }) !== true) {
  throw new Error('Expected MANUAL_REVIEW without customer update to be dispatching');
}
if (ctx.isOrderSystemDispatching({ status: 'COORDINATING', needs_customer_update: false }) !== true) {
  throw new Error('Expected COORDINATING without customer update to be dispatching');
}
if (ctx.stripLeadingStatusIcon('⏳ Đang Điều Phối Xử Lý') !== 'Đang Điều Phối Xử Lý') {
  throw new Error('stripLeadingStatusIcon failed');
}
const trkBuff0 = ctx.resolveLookupTrackingState({ status: 'PROCESSING', service_type: 'mxh', quantity: 1000, remains: 1000, delivered: 0 });
if (trkBuff0.pct !== 0 || trkBuff0.step !== 3 || trkBuff0.buffPct !== 0) {
  throw new Error('Bad buff 0 state: ' + JSON.stringify(trkBuff0));
}
const trkBuffPartial99 = ctx.resolveLookupTrackingState({ status: 'PARTIAL', service_type: 'mxh', quantity: 1000, remains: 0, delivered: 1000 });
if (trkBuffPartial99.pct !== 99 || trkBuffPartial99.step !== 3 || trkBuffPartial99.isCompleted) {
  throw new Error('Non-completed PARTIAL must never reach 100%: ' + JSON.stringify(trkBuffPartial99));
}
const trkFail = ctx.resolveLookupTrackingState({ status: 'FAILED', service_type: 'mxh', quantity: 1000, delivered: 500, remains: 500 });
if (trkFail.pct !== 0 || !trkFail.isNegative) {
  throw new Error('FAILED must be negative 0%: ' + JSON.stringify(trkFail));
}
const trkDone = ctx.resolveLookupTrackingState({ status: 'DONE', service_type: 'locket' });
if (trkDone.pct !== 100 || trkDone.step !== 4 || !trkDone.isCompleted) {
  throw new Error('DONE must be 100% step 4: ' + JSON.stringify(trkDone));
}

const clean1 = ctx.sanitizeClientDisplayNote('Not enough balance');
const clean2 = ctx.sanitizeClientDisplayNote('URL: https://autonhanh.com/api/batches Read timed out');
if (/autonhanh|balance|timed out/i.test(clean1) || /autonhanh|balance|timed out/i.test(clean2)) {
  throw new Error('Leak survived JS sanitizer');
}
if (!clean1.includes('điều phối xử lý ưu tiên')) {
  throw new Error('Expected friendly note, got: ' + clean1);
}
console.log('JS_OK');
"""
    proc = subprocess.run(
        ["node", "-e", node_script, str(ROOT / "static" / "js" / "app.js")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Node check failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "JS_OK" in proc.stdout
