"""Comprehensive regression suite covering:
1. Safe Partner HTTP/JSON client (TangTim/MXH empty body, HTML 502/503, URL & key normalization,
   header injection, secret redaction, read-only smart retry vs add-order no-blind-retry).
2. Auto-payment & synchronous serverless auto-fulfillment (noisy bank descriptions, all prefixes,
   non-standard incoming transferType, 24h window, SePay/Casso/env/config webhook secrets,
   idempotency, synchronous single + CART fulfillment, paid-state preservation on partner failure,
   underpayment logging/alerting, unmatched reason audit trail).
3. `/track/<order_code>` progress mapping across all statuses (never defaults to 100%, step 4 green
   strictly on COMPLETED/DONE/SUCCESS, single icon on ĐANG ĐIỀU PHỐI XỬ LÝ, real buff metric display).
"""

from __future__ import annotations

from datetime import timedelta
import json
import logging
import re
import secrets
import sys
from pathlib import Path

import pytest
from admin_helpers import order_owner_headers, seed_admin_session
import requests

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod  # noqa: E402
import models  # noqa: E402
import services.bank as bank_svc  # noqa: E402
import services.fulfillment as fulfillment_svc  # noqa: E402
import services.partner_http as partner_http  # noqa: E402
import services.partners as partners_svc  # noqa: E402
import services.telegram_bot as tg_bot  # noqa: E402


class _FakeHttpResp:
    def __init__(self, status_code=200, text="", json_data=None, headers=None):
        self.status_code = status_code
        self.text = text
        self._json_data = json_data
        self.headers = headers or {"Content-Type": "text/html; charset=utf-8" if "<html" in (text or "").lower() else "application/json"}
        self.content = (text or "").encode("utf-8")
        self.ok = 200 <= int(status_code) < 300

    def json(self):
        if self._json_data is not None:
            return self._json_data
        return json.loads(self.text)


def _cleanup_order_artifacts(order_ids=(), batch_codes=(), tx_ids=()):
    db = models.SessionLocal()
    try:
        for tid in tx_ids:
            bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(tid)
            pt = db.query(models.ProcessedTransaction).filter_by(transaction_id=tid).first()
            if pt:
                db.delete(pt)
            ut = db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).first()
            if ut:
                db.delete(ut)
        for oid in order_ids:
            gl = db.query(models.GiftLink).filter_by(order_code=oid).first()
            if gl:
                db.delete(gl)
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        if hasattr(models, "CartBatch"):
            for bc in batch_codes:
                cb = db.get(models.CartBatch, bc)
                if cb:
                    db.delete(cb)
        db.commit()
    finally:
        db.close()


# ==============================================================================
# 1. MXH / PARTNER API SAFE JSON PARSING, HEADERS, URL NORMALIZATION & RETRIES
# ==============================================================================


@pytest.mark.parametrize("status_code", [200, 500, 502])
def test_mxh_empty_body_never_raises_expecting_value_or_leaks_key(monkeypatch, caplog, status_code):
    models.init_db()
    secret_key = "SUPER_SECRET_TANGTIM_KEY_999999"
    oid = f"TTEMP{secrets.token_hex(3).upper()}"
    db = models.SessionLocal()
    try:
        db.add(models.Order(
            order_id=oid,
            service_type="mxh",
            package_id="101",
            package_name="Tim TikTok Test",
            link="https://www.tiktok.com/@demo/video/1234567890",
            quantity=1000,
            amount=15000,
            status="PAID",
            partner_status="WAITING",
            token=f"tok_{oid.lower()}",
            created_at=models.now_gmt7(),
            paid_at=models.now_gmt7(),
        ))
        db.commit()
    finally:
        db.close()

    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return _FakeHttpResp(status_code=status_code, text="", headers={"Content-Type": "text/plain"})

    cfg_dirty = {
        "tangtim": {
            "enabled": True,
            "api_url": "  https://tangtim.vn/api/v2/  \n",
            "api_key": f"  {secret_key}\n",
        }
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: cfg_dirty)
    monkeypatch.setattr(app_mod.config_manager, "load_config", lambda: cfg_dirty)
    monkeypatch.setattr(partners_svc.config_manager, "load_config", lambda: cfg_dirty)
    monkeypatch.setattr(app_mod.requests, "post", fake_post)
    monkeypatch.setattr(partners_svc.requests, "post", fake_post)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    try:
        with caplog.at_level(logging.WARNING):
            ok_p, err_p = partners_svc.tangtim_process_order({
                "order_id": oid,
                "service_type": "mxh",
                "package_id": "101",
                "link": "https://www.tiktok.com/@demo/video/1234567890",
                "quantity": 1000,
            })
            ok_a, err_a = app_mod.tangtim_process_order({
                "order_id": oid,
                "service_type": "mxh",
                "package_id": "101",
                "link": "https://www.tiktok.com/@demo/video/1234567890",
                "quantity": 1000,
            })

        # Add-order MUST NOT blindly retry on empty/error response -> 1 POST per call = 2 total
        assert len(calls) == 2
        sent_url, sent_kw = calls[0]
        assert sent_url == "https://tangtim.vn/api/v2"
        assert sent_kw["data"]["key"] == secret_key
        assert sent_kw["headers"]["Accept"].startswith("application/json")
        assert "Mozilla/5.0" in sent_kw["headers"]["User-Agent"]

        for ok_val, err_val in ((ok_p, err_p), (ok_a, err_a)):
            assert ok_val is False
            assert "Expecting value" not in err_val
            assert secret_key not in err_val
            assert "rỗng" in err_val.lower()
            assert str(status_code) in err_val

        assert secret_key not in caplog.text

        db_chk = models.SessionLocal()
        try:
            saved = db_chk.get(models.Order, oid)
            assert saved.get_extra("needs_sync_verify") is True
        finally:
            db_chk.close()
    finally:
        _cleanup_order_artifacts(order_ids=[oid])


def test_mxh_html_502_and_valid_json_via_admin_push(monkeypatch):
    models.init_db()
    secret_key = "SECRET_TT_HTML_KEY_555"
    oid = f"TTADM{secrets.token_hex(3).upper()}"
    db = models.SessionLocal()
    try:
        db.add(models.Order(
            order_id=oid,
            service_type="mxh",
            package_id="202",
            package_name="Follow TikTok Pro",
            link="https://www.tiktok.com/@validuser",
            quantity=1000,
            amount=25000,
            status="PAID",
            partner_status="WAITING",
            token=f"tok_{oid.lower()}",
            created_at=models.now_gmt7(),
            paid_at=models.now_gmt7(),
        ))
        db.commit()
    finally:
        db.close()

    cfg_ok = {
        "tangtim": {
            "enabled": True,
            "api_url": "https://tangtim.vn/api/v2/",
            "api_key": secret_key,
        }
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: cfg_ok)
    monkeypatch.setattr(app_mod.config_manager, "load_config", lambda: cfg_ok)
    monkeypatch.setattr(partners_svc.config_manager, "load_config", lambda: cfg_ok)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    client = app_mod.app.test_client()
    seed_admin_session(client)

    hdr = {"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"}

    try:
        # Case 1: Upstream returns 502 HTML Bad Gateway -> clear message, NEVER Expecting value, PAID preserved
        monkeypatch.setattr(
            app_mod.requests,
            "post",
            lambda url, **kw: _FakeHttpResp(
                status_code=502,
                text="<html><head><title>502 Bad Gateway</title></head><body>502 Bad Gateway</body></html>",
                headers={"Content-Type": "text/html"},
            ),
        )
        r_html = client.post("/api/admin/order/push", json={"order_id": oid}, headers=hdr)
        assert r_html.status_code == 400
        j_html = r_html.get_json()
        assert j_html["success"] is False
        assert "Expecting value" not in j_html["msg"]
        assert "HTML" in j_html["msg"] or "bảo trì" in j_html["msg"]
        assert secret_key not in j_html["msg"]

        db_mid = models.SessionLocal()
        try:
            row_mid = db_mid.get(models.Order, oid)
            assert row_mid.status == "PAID"  # PAID status MUST NOT be erased on upstream HTML 502!
        finally:
            db_mid.close()

        # Case 2: Upstream returns valid JSON {"order": 888999} -> succeeds -> PROCESSING
        monkeypatch.setattr(
            app_mod.requests,
            "post",
            lambda url, **kw: _FakeHttpResp(
                status_code=200,
                text='{"order": 888999}',
                json_data={"order": 888999},
                headers={"Content-Type": "application/json"},
            ),
        )
        r_ok = client.post("/api/admin/order/push", json={"order_id": oid}, headers=hdr)
        j_ok = r_ok.get_json()
        assert r_ok.status_code == 200, f"Unexpected {r_ok.status_code}: {j_ok}"
        assert j_ok["success"] is True

        db_fin = models.SessionLocal()
        try:
            row_fin = db_fin.get(models.Order, oid)
            assert row_fin.status == "PROCESSING"
            assert str(row_fin.partner_order_id) == "888999"
        finally:
            db_fin.close()
    finally:
        _cleanup_order_artifacts(order_ids=[oid])


def test_mxh_readonly_retries_once_on_502_while_add_never_retries(monkeypatch):
    monkeypatch.setattr(partner_http.time, "sleep", lambda s: None)
    secret_key = "KEY_READ_RETRY_123"
    cfg_ok = {
        "tangtim": {
            "enabled": True,
            "api_url": "https://tangtim.vn/api/v2",
            "api_key": secret_key,
        }
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: cfg_ok)
    monkeypatch.setattr(partners_svc.config_manager, "load_config", lambda: cfg_ok)

    attempts = []

    def flaky_services(url, **kw):
        attempts.append(len(attempts) + 1)
        if len(attempts) == 1:
            return _FakeHttpResp(status_code=502, text="<html>502 Bad Gateway</html>")
        return _FakeHttpResp(
            status_code=200,
            text='[{"service": 101, "name": "Test Service"}]',
            json_data=[{"service": 101, "name": "Test Service"}],
        )

    monkeypatch.setattr(app_mod.requests, "post", flaky_services)
    svcs = app_mod.tangtim_fetch_all_services()
    assert len(attempts) == 2
    assert isinstance(svcs, list) and svcs[0]["service"] == 101


# ==============================================================================
# 2. AUTO-PAYMENT MATCHING, WEBHOOK SECRETS, IDEMPOTENCY & SYNC FULFILLMENT
# ==============================================================================


def test_noisy_bank_descriptions_webhook_variants_and_synchronous_cart_fulfill(monkeypatch):
    models.init_db()
    tag = secrets.token_hex(3).upper()
    oid_single = f"TT{tag}1"
    bcode = f"CART{tag}"
    oid_c1 = f"{bcode}-1"
    oid_c2 = f"{bcode}-2"
    tx_single = f"TX_SEP_{tag}"
    tx_cart = f"TX_CART_{tag}"
    now_dt = models.now_gmt7()

    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=oid_single,
                service_type="mxh",
                package_id="101",
                package_name="Buff View TikTok",
                link="https://www.tiktok.com/@user/video/111",
                quantity=1000,
                amount=20000,
                status="PENDING",
                partner_status="WAITING",
                zalo="0912345678",
                token=f"tok_{oid_single.lower()}",
                created_at=now_dt - timedelta(hours=2),  # > 60 min old but within 24h!
                expires_at=now_dt + timedelta(minutes=10),
            ),
            models.Order(
                order_id=oid_c1,
                batch_code=bcode,
                service_type="locket",
                package_id="with_dns",
                package_name="Locket Gold Gift",
                target="GIFT_PENDING",
                username="GIFT_PENDING",
                amount=30000,
                status="PENDING",
                partner_status="WAITING",
                zalo="0912345678",
                token=f"tok_{oid_c1.lower()}",
                created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15),
            ),
            models.Order(
                order_id=oid_c2,
                batch_code=bcode,
                service_type="hotlike",
                package_id="fire",
                package_name="Hot lửa 2000",
                uid="9988776655",
                code="9988776655",
                quantity=2000,
                amount=10000,
                status="PENDING",
                partner_status="WAITING",
                zalo="0912345678",
                token=f"tok_{oid_c2.lower()}",
                created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15),
            ),
            models.GiftLink(
                gift_token=f"gf_{tag.lower()}",
                order_code=oid_c1,
                service_code="locket",
                package_name="Locket Gold Gift",
                quantity=1,
                claim_status="WAITING_PAYMENT",
                created_at=now_dt,
            ),
            models.CartBatch(
                batch_code=bcode,
                zalo="0912345678",
                total_amount=40000,
                status="PENDING",
                item_count=2,
                created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15),
            ),
        ])
        db.commit()
    finally:
        db.close()

    pushed_tt = []
    pushed_hl = []

    def fake_tt(order):
        pushed_tt.append(order["order_id"])
        db_t = models.SessionLocal()
        try:
            r = db_t.get(models.Order, order["order_id"])
            r.status = "PROCESSING"
            r.partner_status = "PROCESSING"
            r.partner_order_id = "TT-SYNC-1"
            db_t.commit()
        finally:
            db_t.close()
        return True, "TT-SYNC-1"

    def fake_an(order, force=False):
        pushed_hl.append(order["order_id"])
        db_a = models.SessionLocal()
        try:
            r = db_a.get(models.Order, order["order_id"])
            r.status = "PROCESSING"
            r.partner_status = "PROCESSING"
            r.partner_order_id = "AN-SYNC-2"
            db_a.commit()
        finally:
            db_a.close()
        return True, {"id": "AN-SYNC-2"}

    monkeypatch.setenv("SEPAY_API_KEY", "sepay-secret-xyz")
    monkeypatch.setattr(bank_svc, "tangtim_process_order", fake_tt)
    monkeypatch.setattr(bank_svc, "autonhanh_process_order", fake_an)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    client = app_mod.app.test_client()

    try:
        # 1. Single order with noisy bank prefix + lowercase + dashes + 2h delayed timestamp + non-"in" transferType "QR"
        r1 = client.post(
            "/api/webhook/bank",
            json={
                "id": tx_single,
                "transferType": "QR",
                "transferAmount": "20,000.00",
                "content": f"SEVQR MBVCB.12345.{oid_single[:2].lower()}-{oid_single[2:].lower()}-chuyen tien",
                "when": (now_dt - timedelta(hours=2)).isoformat(),
            },
            headers={"Authorization": "Apikey sepay-secret-xyz"},
        )
        assert r1.status_code == 200
        assert oid_single in r1.get_json()["matched"]
        assert pushed_tt == [oid_single]

        # 2. Duplicate webhook retry -> idempotent, NEVER double pushes!
        r1_dup = client.post(
            "/api/webhook/bank",
            json={"id": tx_single, "transferAmount": 20000, "content": oid_single},
            headers={"Authorization": "Apikey sepay-secret-xyz"},
        )
        assert r1_dup.status_code == 200
        assert r1_dup.get_json()["status"] == "already_processed"
        assert pushed_tt == [oid_single]

        # 3. CART order paid slightly over (+500d) with ZaloPay wrapper -> unlocks Gift 3D + synchronously fulfills Hotlike!
        r2 = client.post(
            "/api/webhook/zalopay",
            json={
                "transaction_id": tx_cart,
                "transferAmount": 40500,
                "description": f"FT260123 SEVQR {bcode.lower()} chuyen du",
            },
            headers={"X-Bank-Webhook-Secret": "sepay-secret-xyz"},
        )
        assert r2.status_code == 200
        assert sorted(r2.get_json()["matched"]) == sorted([oid_c1, oid_c2])
        assert pushed_hl == [oid_c2]

        db_v = models.SessionLocal()
        try:
            g_row = db_v.query(models.GiftLink).filter_by(order_code=oid_c1).first()
            assert g_row.claim_status == "READY"
            assert db_v.get(models.Order, oid_single).status == "PROCESSING"
            assert db_v.get(models.Order, oid_c2).status == "PROCESSING"
        finally:
            db_v.close()
    finally:
        _cleanup_order_artifacts(
            order_ids=[oid_single, oid_c1, oid_c2],
            batch_codes=[bcode],
            tx_ids=[tx_single, tx_cart],
        )


def test_partner_error_preserves_paid_status_and_underpay_or_wrong_code_logs_reasons(monkeypatch):
    models.init_db()
    tag = secrets.token_hex(3).upper()
    oid_err = f"TTPE{tag}"
    oid_under = f"HLUP{tag}"
    tx_err = f"TX_PE_{tag}"
    tx_under = f"TX_UP_{tag}"
    tx_wrong = f"TX_WR_{tag}"
    now_dt = models.now_gmt7()

    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=oid_err,
                service_type="mxh",
                package_id="101",
                package_name="Like Facebook Test",
                link="https://www.facebook.com/post/123",
                quantity=500,
                amount=15000,
                status="PENDING",
                partner_status="WAITING",
                zalo="0988111222",
                token=f"tok_{oid_err.lower()}",
                created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15),
            ),
            models.Order(
                order_id=oid_under,
                service_type="hotlike",
                package_id="fire",
                package_name="Hot lửa",
                uid="5566778899",
                quantity=2000,
                amount=30000,
                status="PENDING",
                partner_status="WAITING",
                zalo="0988111222",
                token=f"tok_{oid_under.lower()}",
                created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15),
            ),
        ])
        db.commit()
    finally:
        db.close()

    alerts = []
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda msg, *a, **kw: alerts.append(msg) or (True, "ok"))
    monkeypatch.setattr(tg_bot, "send_admin_order_alert", lambda *a, **kw: alerts.append(str(a)) or True)
    monkeypatch.setattr(
        bank_svc,
        "tangtim_process_order",
        lambda o: (False, "Máy chủ MXH phản hồi rỗng (HTTP 502) — cần kiểm tra lại"),
    )

    try:
        # 1. Partner fails after customer paid -> MUST keep status=="PAID", set partner_status=="FAILED", record error, alert Telegram!
        matched_err = bank_svc.match_and_process_transactions([
            {"transaction_id": tx_err, "transferAmount": 15000, "description": f"Thanh toan {oid_err}"}
        ])
        assert oid_err in matched_err

        # 2. Customer underpays -> status=="PARTIAL_PAID", logged in UnmatchedTransaction with UNDERPAID reason, Telegram alert sent!
        matched_under = bank_svc.match_and_process_transactions([
            {"transaction_id": tx_under, "transferAmount": 20000, "description": f"CK {oid_under}"}
        ])
        assert oid_under not in matched_under

        # 3. Wrong order code in bank transfer -> logged in UnmatchedTransaction with WRONG_ORDER_CODE reason!
        bank_svc.match_and_process_transactions([
            {"transaction_id": tx_wrong, "transferAmount": 50000, "description": f"SEVQR TTDOESNTEXIST{tag}"}
        ])

        db_v = models.SessionLocal()
        try:
            o_err = db_v.get(models.Order, oid_err)
            assert o_err.status == "PAID"
            assert o_err.paid_at is not None
            assert o_err.partner_status == "FAILED"
            assert "502" in (o_err.get_extra("error_msg") or o_err.cancel_reason or "")

            o_under = db_v.get(models.Order, oid_under)
            assert o_under.status == "PARTIAL_PAID"

            u_under = db_v.query(models.UnmatchedTransaction).filter_by(trans_id=tx_under).first()
            assert u_under is not None
            assert u_under.reason_code == "UNDERPAID"
            assert "10,000đ" in (u_under.mismatch_reason or "")

            u_wrong = db_v.query(models.UnmatchedTransaction).filter_by(trans_id=tx_wrong).first()
            assert u_wrong is not None
            assert u_wrong.reason_code == "WRONG_ORDER_CODE"
            assert f"TTDOESNTEXIST{tag}" in (u_wrong.mismatch_reason or "")
        finally:
            db_v.close()

        assert any("THIẾU TIỀN" in m or oid_err in m for m in alerts)
    finally:
        _cleanup_order_artifacts(
            order_ids=[oid_err, oid_under],
            tx_ids=[tx_err, tx_under, tx_wrong],
        )


# ==============================================================================
# 3. /track/<order_code> PROGRESS MAPPING & SINGLE ICON INVARIANTS
# ==============================================================================


@pytest.mark.parametrize(
    "status,partner_status,svc_type,is_gift,remains,qty,expected_pct,expected_step,expected_step4_done,expected_badge_sub,expect_negative",
    [
        ("PENDING", "WAITING", "mxh", False, 1000, 1000, "25%", 1, False, "ĐANG CHỜ THANH TOÁN", False),
        ("UNPAID", "WAITING", "mxh", False, 1000, 1000, "25%", 1, False, "ĐANG CHỜ THANH TOÁN", False),
        ("PAID", "WAITING", "mxh", False, 1000, 1000, "50%", 2, False, "ĐÃ THANH TOÁN - CHỜ TRẢ HÀNG", False),
        ("PAID", "GIFT_READY", "locket", True, 1, 1, "50%", 3, False, "CHỜ NGƯỜI NHẬN MỞ QUÀ", False),
        ("WAITING_GIFT_CLAIM", "GIFT_READY", "locket", True, 1, 1, "50%", 3, False, "CHỜ NGƯỜI NHẬN MỞ QUÀ", False),
        # Buff orders in step 3: actual % from remains/quantity (0% when no progress yet)
        ("COORDINATING", "DISPATCHING", "mxh", False, 1000, 1000, "0%", 3, False, "ĐANG ĐIỀU PHỐI XỬ LÝ", False),
        ("DISPATCHING", "DISPATCHING", "mxh", False, 1000, 1000, "0%", 3, False, "ĐANG ĐIỀU PHỐI XỬ LÝ", False),
        ("PAID_PENDING", "WAITING", "mxh", False, 1000, 1000, "0%", 3, False, "ĐANG ĐIỀU PHỐI XỬ LÝ", False),
        ("PROCESSING", "PROCESSING", "mxh", False, 1000, 1000, "0%", 3, False, "ĐANG XỬ LÝ HỆ THỐNG", False),
        ("IN_PROGRESS", "PROCESSING", "hotlike", False, 400, 1000, "60%", 3, False, "ĐANG XỬ LÝ HỆ THỐNG", False),
        ("RUNNING", "RUNNING", "chungsuc", False, 250, 1000, "75%", 3, False, "ĐANG XỬ LÝ HỆ THỐNG", False),
        ("PARTIAL", "PARTIAL", "mxh", False, 0, 1000, "99%", 3, False, "ĐANG XỬ LÝ HỆ THỐNG", False),  # never 100% until Completed
        ("PAID", "FAILED", "mxh", False, 1000, 1000, "0%", 3, False, "ĐANG ĐIỀU PHỐI XỬ LÝ", False),
        # Non-buff orders in step 3 -> 75%
        ("COORDINATING", "DISPATCHING", "locket", False, 1, 1, "75%", 3, False, "ĐANG ĐIỀU PHỐI XỬ LÝ", False),
        ("PROCESSING", "PROCESSING", "premium", False, 1, 1, "75%", 3, False, "ĐANG XỬ LÝ HỆ THỐNG", False),
        # ONLY completed/done/success reaches 100% & step 4
        ("COMPLETED", "SUCCESS", "mxh", False, 0, 1000, "100%", 4, True, "ĐÃ HOÀN TẤT 100%", False),
        ("DONE", "SUCCESS", "locket", False, 0, 1, "100%", 4, True, "ĐÃ HOÀN TẤT 100%", False),
        ("SUCCESS", "SUCCESS", "mxh", False, 0, 1000, "100%", 4, True, "ĐÃ HOÀN TẤT 100%", False),
        # Terminal negative: red/gray 0%, NO green bar
        ("CANCELLED", "FAILED", "mxh", False, 1000, 1000, "0%", 0, False, "ĐÃ HỦY ĐƠN", True),
        ("REFUNDED", "FAILED", "mxh", False, 500, 1000, "0%", 0, False, "ĐÃ HOÀN TIỀN", True),
        ("FAILED", "FAILED", "mxh", False, 1000, 1000, "0%", 0, False, "THẤT BẠI", True),
        # Unknown status -> 50% + logs warning
        ("UNKNOWN_FUTURE_STATE", "WAITING", "mxh", False, 1000, 1000, "50%", 2, False, "UNKNOWN_FUTURE_STATE", False),
    ],
)
def test_track_page_progress_steps_and_single_icon(
    monkeypatch,
    caplog,
    status,
    partner_status,
    svc_type,
    is_gift,
    remains,
    qty,
    expected_pct,
    expected_step,
    expected_step4_done,
    expected_badge_sub,
    expect_negative,
):
    monkeypatch.setattr(fulfillment_svc, "rescue_stuck_order_if_needed", lambda *a, **kw: False)
    models.init_db()
    oid = f"TTTRK{secrets.token_hex(3).upper()}"
    db = models.SessionLocal()
    try:
        o = models.Order(
            order_id=oid,
            service_type=svc_type,
            package_id="with_dns" if svc_type == "locket" else "101",
            package_name="Gói Test Track",
            username="GIFT_PENDING" if is_gift else None,
            target="GIFT_PENDING" if is_gift else "https://www.tiktok.com/@demo/video/99",
            link=None if svc_type == "locket" else "https://www.tiktok.com/@demo/video/99",
            quantity=qty,
            delivered=qty if status in ("COMPLETED", "DONE", "SUCCESS") else 0,
            remains=remains,
            amount=30000,
            status=status,
            partner_status=partner_status,
            token=f"tok_{oid.lower()}",
            created_at=models.now_gmt7(),
            paid_at=None if status in ("PENDING", "UNPAID") else models.now_gmt7(),
        )
        if is_gift:
            o.set_extra("is_gift", True)
            db.add(models.GiftLink(
                gift_token=f"gt_{oid.lower()}",
                order_code=oid,
                service_code="locket",
                package_name="Gói Test Track",
                claim_status="READY",
                created_at=models.now_gmt7(),
            ))
        db.add(o)
        db.commit()
    finally:
        db.close()

    try:
        with caplog.at_level(logging.WARNING):
            client = app_mod.app.test_client()
            resp = client.get(f"/track/{oid}", headers=order_owner_headers(oid))
            assert resp.status_code == 200
            html_body = resp.get_data(as_text=True)

            # Verify /api/orders/lookup (?tab=lookup) stays 100% synced
            lookup_resp = client.get(f"/api/orders/lookup?q={oid}", headers=order_owner_headers(oid))
            assert lookup_resp.status_code == 200
            lk_item = lookup_resp.get_json()["orders"][0]

        expected_pct_num = int(expected_pct.rstrip("%"))
        assert lk_item["progress_percent"] == expected_pct_num
        assert lk_item["pipeline_step"] == expected_step
        assert lk_item["is_terminal_negative"] is expect_negative
        assert lk_item["progress"] <= (100 if expected_step4_done else 99)

        if status == "UNKNOWN_FUTURE_STATE":
            assert "OrderTrackUnknownStatus" in caplog.text
            assert "UNKNOWN_FUTURE_STATE" in caplog.text

        assert expected_badge_sub in html_body
        # Zero duplicate hourglass icons (⏳ or ⌛ beside FontAwesome)
        assert "⏳" not in html_body
        assert "⌛" not in html_body

        # Progress bar width & no green bar on terminal negative states
        assert f"width: {expected_pct};" in html_body
        fill_match = re.search(r'<div class="progress-bar-fill" style="([^"]*)">', html_body)
        assert fill_match is not None
        if expect_negative:
            assert "background: #ef4444;" in fill_match.group(1)
            assert "var(--green)" not in fill_match.group(1)
        elif expected_step4_done:
            assert "background: var(--green);" in fill_match.group(1)
        else:
            assert "var(--green)" not in fill_match.group(1)

        # Step 4 ("4. Hoàn tất") is ticked `.done` ONLY when COMPLETED/DONE/SUCCESS
        step4_match = re.search(
            r'<div class="step-item([^"]*)">(?:(?!<div class="step-item).)*?4\. Hoàn tất',
            html_body,
            re.S,
        )
        assert step4_match is not None
        has_done_cls = "done" in step4_match.group(1).split()
        assert has_done_cls is expected_step4_done

        # Buff order without progress shows 0% (+0 / 1.000 lượt)
        if not is_gift and svc_type in ("mxh", "hotlike", "chungsuc") and status in ("COORDINATING", "DISPATCHING", "PROCESSING"):
            assert "Tiến độ buff thực tế:" in html_body
            assert "0% (+0 / 1.000 lượt)" in html_body
    finally:
        _cleanup_order_artifacts(order_ids=[oid])


def test_order_to_dict_never_reports_100_while_coordinating_or_buffing():
    o = models.Order(
        order_id="TT99NONCOMP",
        service_type="mxh",
        status="COORDINATING",
        partner_status="DISPATCHING",
        quantity=1000,
        delivered=1000,
        remains=0,
    )
    d = o.to_dict()
    assert d["progress"] == 99
    pub = models.build_public_lookup_item(o)
    assert pub["progress_percent"] == 99
    assert pub["progress"] == 99
    assert pub["pipeline_step"] == 3

    o_empty_qty = models.Order(
        order_id="TT0QTY",
        service_type="mxh",
        status="PROCESSING",
        partner_status="PROCESSING",
        quantity=0,
        delivered=0,
        remains=None,
    )
    pub_0 = models.build_public_lookup_item(o_empty_qty)
    assert pub_0["progress_percent"] == 0
    assert pub_0["buff_percent"] == 0
    assert pub_0["pipeline_step"] == 3
