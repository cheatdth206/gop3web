import os
import sys
import json
import uuid
import time
import types
from pathlib import Path
from datetime import datetime, timedelta

import pytest
from admin_helpers import arm_admin_csrf
import requests
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod
import models
import config_manager as cfg_mgr
import services.bank as bank_svc
import services.partner_http as partner_http
import services.telegram_bot as tg_bot
import services.telegram_customer_service as tg_cust
import services.partners as partners_svc


class DummyResponse:
    def __init__(self, status_code=200, json_data=None, text="", headers=None):
        self.status_code = status_code
        self._json_data = json_data
        self.headers = dict(headers or {})
        if json_data is not None and not text:
            self.text = json.dumps(json_data, ensure_ascii=False)
            self.headers.setdefault("Content-Type", "application/json")
        else:
            self.text = text
            self.headers.setdefault("Content-Type", "text/html; charset=utf-8")

    @property
    def content(self):
        return (self.text or "").encode("utf-8")

    def json(self):
        if self._json_data is not None:
            return self._json_data
        return json.loads(self.text)


@pytest.fixture()
def isolated_bank_env(tmp_path, monkeypatch):
    db_file = tmp_path / "bank_audit_test.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    sess_factory = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=eng))
    monkeypatch.setattr(models, "engine", eng)
    monkeypatch.setattr(models, "SessionLocal", sess_factory)
    monkeypatch.setattr(app_mod, "SessionLocal", sess_factory, raising=False)
    monkeypatch.setattr(bank_svc, "SessionLocal", sess_factory, raising=False)

    models.Base.metadata.create_all(bind=eng)
    app_mod.app.config["TESTING"] = True

    monkeypatch.setattr(bank_svc, "_last_bank_fetch", 0)
    monkeypatch.setattr(bank_svc, "_rate_limit_until", 0)
    monkeypatch.setattr(
        bank_svc,
        "_last_bank_scan_meta",
        {
            "status": "never",
            "error": "",
            "http_code": None,
            "last_attempt_at": None,
            "last_success_at": None,
            "fetched_count": 0,
            "new_saved_count": 0,
            "matched_count": 0,
            "latest_tx_time": None,
            "latest_tx_time_formatted": None,
        },
    )

    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: True)
    monkeypatch.setattr(tg_bot, "notify_payment_success", lambda *a, **kw: True)
    monkeypatch.setattr(tg_bot, "send_admin_order_alert", lambda *a, **kw: True)
    monkeypatch.setattr(tg_cust, "notify_customer_order_status", lambda *a, **kw: True)
    monkeypatch.setattr(partners_svc, "autonhanh_process_order", lambda *a, **kw: (True, "OK"))
    monkeypatch.setattr(partners_svc, "tangtim_process_order", lambda *a, **kw: (True, "OK"))
    monkeypatch.setattr(bank_svc, "notify_payment_success", lambda *a, **kw: True)
    monkeypatch.setattr(bank_svc, "autonhanh_process_order", lambda *a, **kw: (True, "OK"))
    monkeypatch.setattr(bank_svc, "tangtim_process_order", lambda *a, **kw: (True, "OK"))

    # Block any real outbound CF fallback attempts in tests
    monkeypatch.setattr(
        partner_http,
        "_cf_tls_fallback_request",
        lambda *a, **kw: (False, None, None, "Blocked CF fallback in offline pytest"),
    )

    cfg = {
        "payment": {
            "bank_api_url": "https://api.mockbank.local/v1/transactions?token={token}",
            "bank_api_provider": "custom",
            "thueapibank": {"enabled": True, "token": "TEST_SECRET_BANK_TOKEN_999"},
        }
    }
    monkeypatch.setattr(cfg_mgr.config_manager, "load_config", lambda *a, **kw: cfg)
    monkeypatch.setattr(bank_svc, "resolve_bank_api_key", lambda *_a, **_kw: ("TEST_SECRET_BANK_TOKEN_999", "config"))

    monkeypatch.setenv("ADMIN_PASSWORD", "audit-admin-pw")
    client = app_mod.app.test_client()
    hdr = {"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"}
    r_login = client.post("/api/admin/login", json={"password": "audit-admin-pw"}, headers=hdr)
    assert r_login.status_code == 200
    arm_admin_csrf(client)

    added_tids = set()
    try:
        yield {
            "session": sess_factory,
            "client": client,
            "headers": hdr,
            "cfg": cfg,
            "added_tids": added_tids,
        }
    finally:
        for tid in added_tids:
            bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(tid)
            models.KNOWN_PROCESSED_TRANSACTIONS.discard(tid)
        sess_factory.remove()
        eng.dispose()


def test_bank_sync_multipage_unsorted_sorts_desc_persists_all_and_dedups(isolated_bank_env, monkeypatch):
    sess_factory = isolated_bank_env["session"]
    fixed_now = datetime(2026, 12, 15, 16, 0, 0, tzinfo=models.VN_TZ)
    monkeypatch.setattr(bank_svc, "now_gmt7", lambda: fixed_now)
    monkeypatch.setattr(models, "now_gmt7", lambda: fixed_now)

    oid_match = f"TT{uuid.uuid4().hex[:6].upper()}"
    db = sess_factory()
    try:
        db.add(
            models.Order(
                order_id=oid_match,
                service_type="mxh",
                package_id="mxh_s7",
                package_name="Follower Test",
                amount=50000,
                status="PENDING",
                token=f"tok_{uuid.uuid4().hex[:12]}",
                created_at=datetime(2026, 12, 15, 13, 0, 0, tzinfo=models.VN_TZ),
                expires_at=datetime(2026, 12, 15, 23, 59, 59, tzinfo=models.VN_TZ),
            )
        )
        db.commit()
    finally:
        db.close()

    tid_newest_p2 = f"TX_15DEC_NEWEST_{uuid.uuid4().hex[:5]}"
    tid_match_15dec = f"TX_15DEC_MATCH_{uuid.uuid4().hex[:5]}"
    tid_mid_10dec = f"TX_10DEC_OLD_{uuid.uuid4().hex[:5]}"
    tid_old_03dec = f"TX_03DEC_OLD_{uuid.uuid4().hex[:5]}"
    tid_old_29nov = f"TX_29NOV_OLD_{uuid.uuid4().hex[:5]}"
    isolated_bank_env["added_tids"].update(
        {tid_newest_p2, tid_match_15dec, tid_mid_10dec, tid_old_03dec, tid_old_29nov}
    )

    recorded_calls = []

    def _mock_bank_http(url, **kwargs):
        params = dict(kwargs.get("params") or {})
        recorded_calls.append({"url": url, "params": params})
        req_page = int(params.get("page") or 1)
        if req_page == 1:
            # Unsorted items returned on Page 1 with pagination indicator
            return DummyResponse(
                200,
                {
                    "status": "success",
                    "page": 1,
                    "total_pages": 2,
                    "transactions": [
                        {
                            "trans_id": tid_old_03dec,
                            "amount": 35000,
                            "description": "CHUYEN KHOAN CU KHONG MA",
                            "occurred_at": "03/12/2026 11:20:00",
                            "type": "IN",
                        },
                        {
                            "trans_id": tid_match_15dec,
                            "amount": 50000,
                            "description": f"THANH TOAN {oid_match}",
                            "transactionDateTime": "2026-12-15 14:15:00",
                            "type": "IN",
                        },
                        {
                            "trans_id": tid_mid_10dec,
                            "amount": 42000,
                            "description": "KHONG GHI NOI DUNG 10 DEC",
                            "occurred_at": "2026-12-10T09:00:00+07:00",
                            "type": "IN",
                        },
                    ],
                },
            )
        return DummyResponse(
            200,
            {
                "status": "success",
                "page": 2,
                "total_pages": 2,
                "transactions": [
                    {
                        "trans_id": tid_old_29nov,
                        "amount": 25000,
                        "description": "CHUYEN KHOAN THANG 11",
                        "occurred_at": "2026-11-29 21:00:00",
                        "type": "IN",
                    },
                    {
                        "trans_id": tid_newest_p2,
                        "amount": 88000,
                        "description": "CHUYEN KHOAN MOI NHAT KHONG KHOP",
                        "occurred_at": "15/12/2026 15:45:30",
                        "type": "IN",
                    },
                ],
            },
        )

    monkeypatch.setattr(bank_svc, "pooled_get", _mock_bank_http)
    monkeypatch.setattr(requests, "get", lambda url, **kw: _mock_bank_http(url, **kw))

    seen_order_arg = []
    orig_match = bank_svc.match_and_process_transactions

    def _spy_match(items, *args, **kwargs):
        seen_order_arg.extend([bank_svc.extract_transaction_details(x)[0] for x in items])
        return orig_match(items, *args, **kwargs)

    monkeypatch.setattr(bank_svc, "match_and_process_transactions", _spy_match)

    res = bank_svc.fetch_and_sync_zalopay_bank(force=True)
    assert res["ok"] is True
    assert res["status"] == "success"
    assert res["fetched_count"] == 5
    assert res["matched_count"] == 1
    assert oid_match in res["matched"]
    assert res["new_saved_count"] == 5
    assert res["latest_tx_time_formatted"] == "15/12/2026 15:45:30"
    assert len(recorded_calls) == 2

    # Check query parameters include date window, page, limit, sort=DESC
    p1 = recorded_calls[0]["params"]
    assert p1["from_date"] == "2026-12-01"
    assert p1["to_date"] == "2026-12-15"
    assert p1["sort"] == "DESC"
    assert p1["page"] == 1
    assert p1["limit"] == 100

    # Newest first even when API returned newest item on page 2
    assert seen_order_arg == [
        tid_newest_p2,
        tid_match_15dec,
        tid_mid_10dec,
        tid_old_03dec,
        tid_old_29nov,
    ]

    # Verify DB persisted matched AND unmatched (>24h historical ones included!) with real timestamps
    db = sess_factory()
    try:
        pt = db.query(models.ProcessedTransaction).filter_by(transaction_id=tid_match_15dec).first()
        assert pt is not None
        assert pt.matched_order_id == oid_match
        assert pt.processed_at.strftime("%Y-%m-%d %H:%M:%S") == "2026-12-15 14:15:00"

        for tid_u, expected_ts in (
            (tid_newest_p2, "2026-12-15 15:45:30"),
            (tid_mid_10dec, "2026-12-10 09:00:00"),
            (tid_old_03dec, "2026-12-03 11:20:00"),
            (tid_old_29nov, "2026-11-29 21:00:00"),
        ):
            u_row = db.query(models.UnmatchedTransaction).filter_by(trans_id=tid_u).first()
            assert u_row is not None, f"Missing persisted incoming tx {tid_u}"
            assert u_row.trans_time.strftime("%Y-%m-%d %H:%M:%S") == expected_ts

        # Old (>24h) credits are tagged OLD_UNMATCHED_TX so they never auto-match future orders but stay in bank log
        u_dec03 = db.query(models.UnmatchedTransaction).filter_by(trans_id=tid_old_03dec).first()
        assert u_dec03.reason_code == "OLD_UNMATCHED_TX"
    finally:
        db.close()

    # Second scan when Page 1 has all known IDs stops after Page 1 (dedup early stop)
    recorded_calls.clear()
    res_dedup = bank_svc.fetch_and_sync_zalopay_bank(force=True)
    assert res_dedup["ok"] is True
    assert len(recorded_calls) == 1
    assert res_dedup["new_saved_count"] == 0


def test_bank_sync_errors_401_403_200_error_and_timeout_not_swallowed(isolated_bank_env, monkeypatch):
    client = isolated_bank_env["client"]
    headers = isolated_bank_env["headers"]
    sess_factory = isolated_bank_env["session"]

    # First run 1 clean success so last_success_scan_at is populated
    tid_seed = f"TX_SEED_{uuid.uuid4().hex[:6]}"
    isolated_bank_env["added_tids"].add(tid_seed)
    monkeypatch.setattr(
        bank_svc,
        "pooled_get",
        lambda *a, **kw: DummyResponse(
            200,
            {
                "status": "success",
                "transactions": [
                    {
                        "trans_id": tid_seed,
                        "amount": 10000,
                        "description": "SEED TX",
                        "occurred_at": "2026-12-03 12:00:00",
                        "type": "IN",
                    }
                ],
            },
        ),
    )
    ok_res = bank_svc.fetch_and_sync_zalopay_bank(force=True)
    assert ok_res["ok"] is True
    seed_last_fetch = float(bank_svc._last_bank_fetch)
    seed_success_iso = ok_res["last_success_scan_at"]
    assert seed_last_fetch > 0
    assert seed_success_iso

    # Advance DB row timestamp slightly to prove no new success scan happens during errors
    assert sess_factory is not None

    scenarios = [
        ("401", "401", lambda *a, **kw: DummyResponse(401, {"status": "error", "message": "Invalid token TEST_SECRET_BANK_TOKEN_999"})),
        ("403", "403", lambda *a, **kw: DummyResponse(403, text="<html><title>Just a moment...</title>Forbidden</html>")),
        ("200_error", "Token het han", lambda *a, **kw: DummyResponse(200, {"status": "error", "message": "Token het han TEST_SECRET_BANK_TOKEN_999"})),
        ("timeout", "time", lambda *a, **kw: (_ for _ in ()).throw(requests.exceptions.ReadTimeout("Timed out connecting bank"))),
    ]

    for label, expected_substr, mock_fn in scenarios:
        monkeypatch.setattr(bank_svc, "pooled_get", mock_fn)
        monkeypatch.setattr(requests, "get", lambda *a, **kw: mock_fn(*a, **kw))

        # 1. Direct service call must NOT swallow error and must NOT advance _last_bank_fetch
        err_res = bank_svc.fetch_and_sync_zalopay_bank(force=True)
        assert err_res["ok"] is False, f"{label}: expected ok=False"
        assert err_res["success"] is False, f"{label}: expected success=False"
        assert err_res["status"] == "error", f"{label}: expected status='error'"
        assert err_res["error"], f"{label}: missing error message"
        assert expected_substr.lower() in err_res["error"].lower(), f"{label}: unexpected err={err_res['error']}"
        assert "TEST_SECRET_BANK_TOKEN_999" not in err_res["error"], f"{label}: token leaked in error!"
        assert float(bank_svc._last_bank_fetch) == seed_last_fetch, f"{label}: _last_bank_fetch falsely advanced!"

        state = bank_svc.get_last_bank_scan_state()
        assert state["status"] == "error"
        assert state["last_success_at"] == seed_success_iso

        # 2. POST /api/admin/check-bank exposes error clearly so Admin UI does not show green success toast
        r_check = client.post("/api/admin/check-bank", headers=headers)
        assert r_check.status_code == 200
        d_check = r_check.get_json()
        assert d_check["ok"] is False
        assert d_check["success"] is False
        assert d_check["status"] == "error"
        assert d_check["error"]
        assert d_check["last_bank_scan_state"]["status"] == "error"
        assert d_check["last_success_scan_at"] == seed_success_iso

        # 3. GET /api/admin/unmatched-transactions?live_scan=1&force=1 returns scan_result error for banner
        r_unm = client.get("/api/admin/unmatched-transactions?live_scan=1&force=1", headers=headers)
        assert r_unm.status_code == 200
        d_unm = r_unm.get_json()
        assert d_unm["scan_result"]["ok"] is False
        assert d_unm["scan_result"]["status"] == "error"
        assert d_unm["scan_result"]["error"]
        assert d_unm["last_bank_scan_state"]["status"] == "error"


def test_bank_transactions_tab_sorts_real_timestamp_desc_paginates_past_70(isolated_bank_env):
    sess_factory = isolated_bank_env["session"]
    client = isolated_bank_env["client"]
    headers = isolated_bank_env["headers"]

    # Insert 115 distinct transactions spanning 29/11, 03/12 (70 old rows), 10/12, 15/12 + 1 NULL timestamp + 1 cross-table overlap
    db = sess_factory()
    try:
        # 70 old transactions on 03/12/2026 (mimics stuck at 03/12/2026 70 rows scenario)
        for i in range(70):
            tid = f"OLD0312_{i:03d}"
            dt = datetime(2026, 12, 3, 0, 0, 0, tzinfo=models.VN_TZ) + timedelta(minutes=i)
            db.add(
                models.UnmatchedTransaction(
                    trans_id=tid,
                    amount=10000 + i,
                    description=f"Old 03/12 #{i}",
                    bank_name="ZaloPay",
                    trans_time=dt,
                    status="PENDING",
                )
            )

        # Even older 29/11/2026 rows (note string "29/11/2026" > "15/12/2026" alphabetically — catches DD/MM/YYYY string sorting bugs!)
        for i in range(10):
            dt_nov = datetime(2026, 11, 29, 20, 0, 0, tzinfo=models.VN_TZ) + timedelta(minutes=i)
            db.add(
                models.UnmatchedTransaction(
                    trans_id=f"NOV29_{i:03d}",
                    amount=20000 + i,
                    description=f"Nov 29 #{i}",
                    bank_name="ZaloPay",
                    trans_time=dt_nov,
                    status="IGNORED",
                )
            )

        # Null timestamp row should sort LAST (NULLS LAST), never ahead of 15/12
        db.add(
            models.UnmatchedTransaction(
                trans_id="NULL_TIME_TX",
                amount=5555,
                description="Missing timestamp tx",
                bank_name="ZaloPay",
                status="PENDING",
            )
        )
        db.flush()
        db.query(models.UnmatchedTransaction).filter_by(trans_id="NULL_TIME_TX").update(
            {"trans_time": None}, synchronize_session=False
        )

        # 35 newer transactions between 04/12 and 15/12 across BOTH UnmatchedTransaction & ProcessedTransaction
        for i in range(20):
            dt_mid = datetime(2026, 12, 10, 8, 0, 0, tzinfo=models.VN_TZ) + timedelta(minutes=i * 5)
            db.add(
                models.UnmatchedTransaction(
                    trans_id=f"DEC10_{i:03d}",
                    amount=30000 + i,
                    description=f"Dec 10 unmatched #{i}",
                    bank_name="BVBank",
                    trans_time=dt_mid,
                    status="PENDING",
                )
            )

        for i in range(15):
            dt_new = datetime(2026, 12, 15, 9, 0, 0, tzinfo=models.VN_TZ) + timedelta(minutes=i * 20)
            db.add(
                models.ProcessedTransaction(
                    transaction_id=f"DEC15_MATCH_{i:03d}",
                    amount=50000 + i,
                    description=f"Matched Dec 15 #{i}",
                    bank_name="BVBank - ZaloPay",
                    matched_order_id=f"ORD{i:04d}",
                    processed_at=dt_new,
                )
            )

        # Explicit top transaction on 15/12/2026 15:45 + overlapping trans_id across both tables (must count once!)
        db.add(
            models.UnmatchedTransaction(
                trans_id="DEC15_TOP_OVERLAP",
                amount=99000,
                description="Top Dec 15 tx",
                bank_name="BVBank",
                trans_time=datetime(2026, 12, 15, 15, 45, 0, tzinfo=models.VN_TZ),
                status="MATCHED",
                matched_order_id="TOP999",
            )
        )
        db.add(
            models.ProcessedTransaction(
                transaction_id="DEC15_TOP_OVERLAP",
                amount=99000,
                description="Top Dec 15 tx",
                bank_name="BVBank",
                matched_order_id="TOP999",
                processed_at=datetime(2026, 12, 15, 15, 45, 0, tzinfo=models.VN_TZ),
            )
        )
        db.commit()
    finally:
        db.close()

    # Expected unique total: 70 + 10 + 1 + 20 + 15 + 1 = 117
    r_p1 = client.get("/api/admin/bank-transactions?page=1&per_page=100", headers=headers)
    assert r_p1.status_code == 200
    d1 = r_p1.get_json()
    assert d1["ok"] is True
    assert d1["total_count"] == 117
    assert d1["total_pages"] == 2
    assert d1["page"] == 1
    assert d1["per_page"] == 100
    assert d1["has_next"] is True
    assert d1["has_prev"] is False
    assert len(d1["transactions"]) == 100

    # Strict chronological DESC order: 15/12 newest first -> 10/12 -> 03/12
    assert d1["transactions"][0]["trans_id"] == "DEC15_TOP_OVERLAP"
    assert d1["transactions"][1]["trans_id"] == "DEC15_MATCH_014"
    timestamps_p1 = [tx["occurred_at"] for tx in d1["transactions"] if tx.get("occurred_at")]
    assert len(timestamps_p1) == 100
    assert timestamps_p1 == sorted(timestamps_p1, reverse=True)
    # Every 15/12 item precedes 10/12, which precedes 03/12; 29/11 & NULL are on page 2
    tids_p1 = [tx["trans_id"] for tx in d1["transactions"]]
    assert "DEC15_MATCH_000" in tids_p1
    assert "DEC10_000" in tids_p1
    assert "OLD0312_069" in tids_p1
    assert "NOV29_009" not in tids_p1
    assert "NULL_TIME_TX" not in tids_p1

    # Page 2 returns remaining 17 oldest rows with NULL_TIME_TX last
    r_p2 = client.get("/api/admin/bank-transactions?page=2&per_page=100", headers=headers)
    assert r_p2.status_code == 200
    d2 = r_p2.get_json()
    assert d2["total_count"] == 117
    assert d2["page"] == 2
    assert d2["has_next"] is False
    assert d2["has_prev"] is True
    assert len(d2["transactions"]) == 17
    assert d2["transactions"][-1]["trans_id"] == "NULL_TIME_TX"
    assert d2["transactions"][0]["trans_id"].startswith(("OLD0312_", "NOV29_"))


def test_dashboard_ui_contains_error_banner_and_bank_log_pagination():
    html_src = (ROOT_DIR / "templates/admin/dashboard.html").read_text(encoding="utf-8")
    css_src = (ROOT_DIR / "static/css/admin.css").read_text(encoding="utf-8")
    maple_css = (ROOT_DIR / "static/css/dashboard_maple.css").read_text(encoding="utf-8")
    maple_data = (ROOT_DIR / "static/js/admin/dashboard_maple_data.js").read_text(encoding="utf-8")
    maple_jsx = (ROOT_DIR / "static/js/admin/dashboard_maple_react.jsx").read_text(encoding="utf-8")
    js_src = (ROOT_DIR / "static/js/admin/dashboard.js").read_text(encoding="utf-8")

    assert "unmatchedScanStatusBanner" in html_src
    assert "unmatchedBankPaginationBar" in html_src
    assert "btnBankLogPrevPage" in html_src and "btnBankLogNextPage" in html_src
    assert "mapleDashboardReactRoot" in html_src
    assert "dashboard_maple.css" in html_src
    assert "dashboard_maple_data.js" in html_src
    assert "dashboard_maple_react.jsx" in html_src
    assert "#ECE7E1" in maple_css and "maple-raised" in maple_css and "maple-recessed" in maple_css
    assert "MapleDashboardData" in maple_data
    assert "MapleDashboardApp" in maple_jsx and "MapleArcDial" in maple_jsx
    assert ".unmatched-scan-banner.is-error" in css_src
    assert ".unmatched-last-scan.is-error" in css_src
    assert "Quét lỗi — chưa đồng bộ" in js_src
    assert 'qsParams.set("force", "1")' in js_src
    assert "parseTimestampMs(data.last_bank_scan_at) || parseTimestampMs(data.server_time)" not in js_src



_ORIG_RESOLVE_BANK_KEY = bank_svc.resolve_bank_api_key


def test_bank_token_whitespace_priority_and_apisix_401_no_retry(isolated_bank_env, monkeypatch):
    client = isolated_bank_env["client"]
    headers = isolated_bank_env["headers"]
    monkeypatch.setattr(bank_svc, "resolve_bank_api_key", _ORIG_RESOLVE_BANK_KEY)

    # 1. Env vs DB Settings priority: DB Settings MUST win consistently for BOTH sync & create_zalopay_qr
    monkeypatch.setenv("BANK_API_KEY", "env_bank_key_1111")
    monkeypatch.setenv("THUEBANK_API_KEY", "env_thuebank_2222")
    monkeypatch.setenv("THUEAPIBANK_ZALOPAY_TOKEN", "env_zalopay_3333")
    monkeypatch.setenv("THUEAPIBANK_TOKEN", "env_legacy_4444")

    dirty_db_cfg = {
        "payment": {
            "bank_api_key": "  \n\t\u200bdb_settings_tok_9876\r\n  ",
            "thueapibank": {"enabled": True, "token": "  \n\t\u200bdb_settings_tok_9876\r\n  "},
        }
    }
    monkeypatch.setattr(cfg_mgr.config_manager, "load_config", lambda *a, **kw: dirty_db_cfg)

    resolved_key, resolved_src = bank_svc.resolve_bank_api_key()
    assert resolved_key == "db_settings_tok_9876"
    assert resolved_src == "settings"

    seen_get_urls = []
    seen_post_tokens = []

    def _ok_bank_get(url, **kw):
        seen_get_urls.append(url)
        return DummyResponse(200, {"status": "success", "transactions": []})

    def _ok_qr_post(url, **kw):
        seen_post_tokens.append((kw.get("data") or {}).get("token"))
        return DummyResponse(200, {"status": "success", "qr_code": "data:image/png;base64,QUJD"})

    monkeypatch.setattr(bank_svc, "pooled_get", _ok_bank_get)
    monkeypatch.setattr(bank_svc, "pooled_post", _ok_qr_post)
    monkeypatch.setattr(requests, "get", _ok_bank_get)
    monkeypatch.setattr(requests, "post", _ok_qr_post)

    # Token with whitespace/newlines/zero-width chars is stripped cleanly before sending
    sync_ok = bank_svc.fetch_and_sync_zalopay_bank(force=True)
    assert sync_ok["ok"] is True
    assert seen_get_urls[0] == "https://thueapibank.vn/historyapizalopay/db_settings_tok_9876"

    qr_ok = bank_svc.create_zalopay_qr(50000, "ZPCHK01")
    assert qr_ok["qr_url"] == "data:image/png;base64,QUJD"
    assert seen_post_tokens == ["db_settings_tok_9876"]

    # When DB settings token is empty, fallback strictly to Env priority (BANK_API_KEY > THUEAPIBANK_ZALOPAY_TOKEN)
    monkeypatch.setattr(cfg_mgr.config_manager, "load_config", lambda *a, **kw: {"payment": {"thueapibank": {"enabled": True, "token": ""}}})
    seen_get_urls.clear()
    seen_post_tokens.clear()
    bank_svc.fetch_and_sync_zalopay_bank(force=True)
    bank_svc.create_zalopay_qr(50000, "ZPCHK02")
    assert seen_get_urls[0] == "https://thueapibank.vn/historyapizalopay/env_bank_key_1111"
    assert seen_post_tokens == ["env_bank_key_1111"]

    # 2. Static API key 401 APISIX HTML -> ZERO retry (exact 1 HTTP call), clear error naming env/Admin field, zero secret leak
    apisix_calls = []

    def _apisix_401(url, **kw):
        apisix_calls.append(url)
        return DummyResponse(
            401,
            text="<html><head><title>401 Authorization Required</title></head><body><h1>401 Authorization Required</h1><p>Powered by APISIX</p></body></html>",
            headers={"Content-Type": "text/html"},
        )

    monkeypatch.setattr(bank_svc, "pooled_get", _apisix_401)
    monkeypatch.setattr(requests, "get", _apisix_401)

    res_401 = bank_svc.fetch_and_sync_zalopay_bank(force=True)
    assert len(apisix_calls) == 1, "Static API key 401 must NOT retry!"
    assert res_401["ok"] is False
    assert res_401["http_code"] == 401
    assert res_401["source"] == "env:BANK_API_KEY"
    assert "401: token sai/hết hạn" in res_401["error"]
    assert "/admin/settings" in res_401["error"]
    assert "BANK_API_KEY" in res_401["error"]
    assert "env_bank_key_1111" not in res_401["error"]

    # 3. Admin read-only Test Connection endpoint returns status code, source, masked_key, zero token leak
    apisix_calls.clear()
    r_test_401 = client.post("/api/admin/bank/test-connection", headers=headers)
    assert r_test_401.status_code == 200
    d_401 = r_test_401.get_json()
    assert len(apisix_calls) == 1
    assert d_401["ok"] is False
    assert d_401["http_code"] == 401
    assert d_401["source"] == "env:BANK_API_KEY"
    assert d_401["masked_key"] == "••••••••1111"
    assert "env_bank_key_1111" not in json.dumps(d_401)

    # Test Connection returns 200 success when token is valid
    monkeypatch.setattr(bank_svc, "pooled_get", _ok_bank_get)
    monkeypatch.setattr(requests, "get", _ok_bank_get)
    r_test_ok = client.post("/api/admin/bank/test-connection", headers=headers)
    assert r_test_ok.status_code == 200
    d_ok = r_test_ok.get_json()
    assert d_ok["ok"] is True
    assert d_ok["http_code"] == 200
    assert d_ok["source"] == "env:BANK_API_KEY"
    assert d_ok["masked_key"] == "••••••••1111"
    assert "env_bank_key_1111" not in json.dumps(d_ok)


def test_settings_ui_has_readonly_bank_test_button():
    settings_html = (ROOT_DIR / "templates/admin/settings.html").read_text(encoding="utf-8")
    settings_js = (ROOT_DIR / "static/js/admin/settings.js").read_text(encoding="utf-8")
    assert "btnTestBankConnection" in settings_html
    assert "bankTestConnResult" in settings_html
    assert "/api/admin/bank/test-connection" in settings_js
    assert "testBankConnection" in settings_js
