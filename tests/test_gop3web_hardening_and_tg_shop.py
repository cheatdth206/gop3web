# -*- coding: utf-8 -*-
"""
Phase 1 Hardening & Phase 3 Telegram Digital Shop Comprehensive Verification Suite
(`tests/test_gop3web_hardening_and_tg_shop.py`):

Runs exclusively on isolated real SQLite WAL files in `tmp_path` (zero writes to live
`dth_services.db`, `orders.json`, or `config.json`; zero ResourceWarnings; zero fake mocks
for DB/financial/atomic concurrency logic).

Covers ALL 13 Phase 1 & Phase 3 requirements:
 1. `fulfill_cart_batch` `overall_timeout <= 11.0` & `per_item_timeout <= 7.5`.
 2. `/api/admin/vip/kpi-card.png` returns 200 valid PNG with Vietnamese TTF AND pure-Python
    fallback returns 200 valid PNG when PIL is disabled.
 3. `load_local_env_file()` loads `.env` locally and skips when `VERCEL=1`.
 4. `cleanup_duplicate_locket.py --dry-run` does not mutate DB or `orders.json`.
 5. i18n (`vi`/`en`/`zh`) complete key parity & non-empty translations.
 6. Referral `/start ref_<id>` strict anti-self-ref + referral bonus credited on purchase
    (with strict `CUSTOMER_TELEGRAM_BOT_TOKEN` vs `TELEGRAM_BOT_TOKEN` isolation).
 7. Bank `NAP...` deposit idempotency via `match_and_process_transactions` (calling twice
    with same `gateway_tx_id` credits wallet EXACTLY ONCE).
 8. Binance Pay USDT deposit submit + Admin 1-tap approve converts USDT -> VNĐ accurately
    and credits ONCE (idempotent against double-approve); reject credits 0.
 9. Multi-threaded `ThreadPoolExecutor` atomic stock purchase & wallet debit on REAL SQLite
    WAL `tmp_path` DB: proves NO overselling, NO double-selling, NO negative balance.
10. Bulk delivery sends `.txt` document (`sendDocument`) when `quantity >= 10`; coupon/voucher
    discount (`RefundVoucher`) applies cleanly.
11. Pre-order when `stock == 0`, cancel & 100% refund (multi-threaded double-cancel safe),
    and FIFO Auto-Fulfill when new stock is added (oldest `preorder_pending` fulfilled first).
12. Web `/admin/stock-vault` returns 200 OK (uses CSS vars, zero hardcoded `#141414`/`#1c1c1c`/`#fff`),
    CRUD & duplicate-skipping bulk import (including partial unique index sold re-import).
13. Partner REST API `/api/v1/balance`, `/api/v1/products`, `/api/v1/orders` with `X-API-Key`
    SHA-256 auth, `Cache-Control: private, no-store`, CSRF-exempt, and `partner_discount_pct`.
"""

from __future__ import annotations

import copy
import hashlib
import inspect
import io
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from admin_helpers import arm_admin_csrf
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod  # noqa: E402
import cleanup_duplicate_locket  # noqa: E402
import config_manager  # noqa: E402
import models  # noqa: E402
import services.admin_executive_kpi as kpi_svc  # noqa: E402
import services.bank as bank_svc  # noqa: E402
import services.fulfillment as fulfill_svc  # noqa: E402
import services.telegram_admin_bot as tg_admin_bot  # noqa: E402
import services.telegram_bot as tg_bot_svc  # noqa: E402
import services.telegram_customer_service as cust_bot_svc  # noqa: E402
import services.tg_shop_i18n as shop_i18n  # noqa: E402
import services.tg_shop_stock_service as stock_svc  # noqa: E402
import services.tg_shop_wallet_service as wallet_svc  # noqa: E402

ADMIN_HDR = {
    "Origin": "http://localhost",
    "X-Requested-With": "XMLHttpRequest",
}

TEST_CUST_BOT_TOKEN = "999111222:QA_CUSTOMER_BOT_ISOLATED_TOKEN_ONLY"
TEST_CUST_WEBHOOK_SECRET = "qa_cust_wh_secret_123456"
TEST_ADMIN_BOT_TOKEN = "111999888:QA_ADMIN_BOT_TOKEN_MUST_NOT_LEAK"


@pytest.fixture
def wal_env(tmp_path, monkeypatch):
    """Real SQLite WAL file DB in `tmp_path` + mocked outbound Telegram HTTP transport."""
    db_file = tmp_path / "phase1_phase3_wal.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    temp_engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False, "timeout": 20},
        future=True,
    )

    @event.listens_for(temp_engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=20000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    session_factory = sessionmaker(
        autocommit=False, autoflush=False, expire_on_commit=False, bind=temp_engine
    )
    temp_session_local = scoped_session(session_factory)

    orig_engine = models.engine
    orig_session_local = models.SessionLocal
    orig_init = models._DB_INITIALIZED

    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session_local)
    monkeypatch.setattr(models, "_DB_INITIALIZED", False)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))

    models.init_db()

    cfg_holder = {
        "cfg": {
            "payment": {
                "bank_id": "970454",
                "bank_name": "BVBank - ZaloPay",
                "account_number": "QA000000000001",
                "account_name": "QA TEST RECIPIENT",
            },
            "tg_shop": {
                "exchange_rate_usdt": 25500,
                "binance_pay_id": "123456789",
                "referral_percent": 5,
            },
        }
    }

    def _get_cfg(*a, **kw):
        return copy.deepcopy(cfg_holder["cfg"])

    def _save_cfg(new_cfg, *a, **kw):
        cfg_holder["cfg"] = copy.deepcopy(new_cfg)
        return True

    monkeypatch.setattr(app_mod, "_get_config_db_engine", lambda: temp_engine, raising=False)
    monkeypatch.setattr(config_manager, "load_config", _get_cfg)
    monkeypatch.setattr(config_manager, "save_config", _save_cfg)
    if hasattr(config_manager, "config_manager"):
        monkeypatch.setattr(
            config_manager.config_manager, "load", lambda force_reload=False: _get_cfg(), raising=False
        )
        monkeypatch.setattr(config_manager.config_manager, "save", _save_cfg, raising=False)
    monkeypatch.setattr(app_mod, "load_config", _get_cfg)
    monkeypatch.setattr(app_mod, "save_config", _save_cfg)

    # Isolate bank in-memory state
    monkeypatch.setattr(bank_svc, "KNOWN_PROCESSED_TRANSACTIONS", set())
    monkeypatch.setattr(bank_svc, "_last_bank_fetch", 0.0)
    monkeypatch.setattr(bank_svc, "_rate_limit_until", 0.0)

    # Isolate bot credentials (strict Customer vs Admin token separation)
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-phase3-admin-pass")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", TEST_CUST_BOT_TOKEN)
    monkeypatch.setenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET", TEST_CUST_WEBHOOK_SECRET)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TEST_ADMIN_BOT_TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "888777666")
    monkeypatch.setenv("EXCHANGE_RATE_USDT", "25500")
    monkeypatch.setenv("BINANCE_PAY_ID", "123456789")
    monkeypatch.setenv("REFERRAL_PERCENT", "5")

    cust_tg_calls: list[dict] = []
    admin_tg_calls: list[dict] = []

    def _fake_cust_post(url, *, json=None, data=None, files=None, requests_mod=None, timeout=None, **kw):
        url_str = str(url)
        method = url_str.rsplit("/", 1)[-1]
        cust_tg_calls.append({
            "url": url_str,
            "method": method,
            "json": json,
            "data": data,
            "files": files,
        })
        resp = MagicMock()
        resp.status_code = 200
        resp.content = b'{"ok":true,"result":{"message_id":101}}'
        resp.json.return_value = {"ok": True, "result": {"message_id": 101}}
        return resp

    def _fake_admin_api(method, payload=None, files=None, timeout=10, **kw):
        admin_tg_calls.append({"method": method, "payload": payload, "files": files})
        return {"ok": True, "result": {"message_id": 202}}

    monkeypatch.setattr(cust_bot_svc, "pooled_post", _fake_cust_post)
    monkeypatch.setattr(tg_admin_bot, "tg_api_call", _fake_admin_api, raising=False)
    monkeypatch.setattr(
        tg_bot_svc,
        "send_telegram_msg",
        lambda text, *a, **kw: (admin_tg_calls.append({"method": "sendMessage", "text": text}), True)[1],
        raising=False,
    )

    app_mod.invalidate_runtime_caches()
    app_mod.app.config["TESTING"] = True

    def _make_admin_client():
        c = app_mod.app.test_client()
        r = c.post(
            "/api/admin/login",
            json={"password": "qa-phase3-admin-pass"},
            headers=ADMIN_HDR,
        )
        assert r.status_code == 200, r.get_data(as_text=True)
        arm_admin_csrf(c)
        return c, r.get_json().get("admin_token", "")

    try:
        yield {
            "client": app_mod.app.test_client(),
            "make_admin_client": _make_admin_client,
            "session_local": temp_session_local,
            "session_factory": session_factory,
            "engine": temp_engine,
            "db_file": db_file,
            "tmp_path": tmp_path,
            "cust_tg_calls": cust_tg_calls,
            "admin_tg_calls": admin_tg_calls,
            "cfg_holder": cfg_holder,
        }
    finally:
        try:
            temp_session_local.remove()
        except Exception:
            pass
        temp_engine.dispose()
        models.engine = orig_engine
        models.SessionLocal = orig_session_local
        models._DB_INITIALIZED = orig_init
        app_mod.invalidate_runtime_caches()


def _create_category_and_product(session_local, *, price_vnd: int = 50000, name: str = "ChatGPT Plus 1M"):
    db = session_local()
    try:
        cat = db.query(models.DigitalStockCategory).first()
        if cat is None:
            models.seed_default_digital_stock_categories(db)
            db.commit()
            cat = db.query(models.DigitalStockCategory).first()
        prod = models.DigitalStockProduct(
            category_id=cat.id,
            name_vi=name,
            name_en=name,
            name_zh=name,
            price_vnd=price_vnd,
            warranty_desc="Bảo hành 30 ngày",
            is_active=True,
            sort_order=1,
        )
        db.add(prod)
        db.commit()
        return cat.id, prod.id
    finally:
        db.close()


# ==============================================================================
# 1. FULFILL_CART_BATCH TIMEOUT BOUNDS (PHASE 1)
# ==============================================================================


def test_01_fulfill_cart_batch_timeout_bounds():
    assert fulfill_svc.CART_BATCH_OVERALL_TIMEOUT_SECONDS <= 11.0
    assert fulfill_svc.PARTNER_CALL_TIMEOUT_SECONDS <= 7.5
    sig = inspect.signature(fulfill_svc.fulfill_cart_batch)
    assert float(sig.parameters["overall_timeout"].default) <= 11.0
    assert float(sig.parameters["per_item_timeout"].default) <= 7.5

    # Verify vercel.json excludeFiles length <= 256 & Hobby constraints
    vcfg = json.loads((ROOT_DIR / "vercel.json").read_text(encoding="utf-8"))
    fn = vcfg["functions"]["api/index.py"]
    assert len(fn["excludeFiles"]) <= 256
    assert fn["maxDuration"] == 15
    assert fn["memory"] == 512
    assert vcfg["regions"] == ["sin1"]


# ==============================================================================
# 2. KPI CARD PNG (VIETNAMESE TTF + PURE-PYTHON FALLBACK WHEN PIL DISABLED)
# ==============================================================================


def test_02_kpi_card_png_vietnamese_ttf_and_pure_python_fallback(wal_env, monkeypatch):
    admin_client, _ = wal_env["make_admin_client"]()

    # 2a. Bundled Vietnamese TTF exists & renders valid PNG via PIL
    fonts_dir = ROOT_DIR / "private_assets" / "fonts"
    ttf_files = list(fonts_dir.glob("*.ttf"))
    assert ttf_files, "Expected bundled Vietnamese TrueType font(s) in private_assets/fonts/"

    r_pil = admin_client.get("/api/admin/vip/kpi-card.png")
    assert r_pil.status_code == 200
    assert r_pil.mimetype == "image/png"
    assert r_pil.data.startswith(b"\x89PNG\r\n\x1a\n")
    with Image.open(io.BytesIO(r_pil.data)) as img:
        img.verify()
        assert img.size[0] >= 600 and img.size[1] >= 600

    # 2b. Pure-Python fallback when PIL is unavailable/disabled -> STILL returns 200 valid PNG!
    monkeypatch.setattr(kpi_svc, "Image", None)
    monkeypatch.setattr(kpi_svc, "ImageDraw", None)
    monkeypatch.setattr(kpi_svc, "ImageFont", None)

    r_pure = admin_client.get("/api/admin/vip/kpi-card.png")
    assert r_pure.status_code == 200
    assert r_pure.mimetype == "image/png"
    assert r_pure.data.startswith(b"\x89PNG\r\n\x1a\n")
    assert b"IHDR" in r_pure.data and b"IDAT" in r_pure.data and b"IEND" in r_pure.data
    with Image.open(io.BytesIO(r_pure.data)) as img2:
        img2.verify()


# ==============================================================================
# 3. LOCAL .env AUTO-LOADER PURE STDLIB (SKIPS WHEN VERCEL=1)
# ==============================================================================


def test_03_load_local_env_file_loads_locally_and_skips_on_vercel(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        '# comment line\n'
        'QA_ENV_TEST_KEY="hello_local"\n'
        "export QA_ENV_TEST_NUM=42\n"
        "QA_ENV_EXISTING=should_not_override\n",
        encoding="utf-8",
    )

    # 3a. On Vercel (VERCEL=1), MUST skip loading
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("QA_ENV_TEST_KEY", raising=False)
    monkeypatch.delenv("QA_ENV_TEST_NUM", raising=False)
    assert config_manager.load_local_env_file(str(env_file)) is False
    assert os.environ.get("QA_ENV_TEST_KEY") is None

    # 3b. Locally (VERCEL unset), loads missing keys without overriding existing ones
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("QA_ENV_EXISTING", "keep_me")
    assert config_manager.load_local_env_file(str(env_file)) is True
    assert os.environ.get("QA_ENV_TEST_KEY") == "hello_local"
    assert os.environ.get("QA_ENV_TEST_NUM") == "42"
    assert os.environ.get("QA_ENV_EXISTING") == "keep_me"


# ==============================================================================
# 4. CLEANUP_DUPLICATE_LOCKET.PY --DRY-RUN DOES NOT MUTATE DB OR orders.json
# ==============================================================================


def test_04_cleanup_duplicate_locket_dry_run_does_not_mutate_db_or_json(wal_env, monkeypatch):
    session_local = wal_env["session_local"]
    tmp_path = wal_env["tmp_path"]
    now_vn = models.now_gmt7()

    # Seed duplicate Locket orders in isolated DB
    db = session_local()
    try:
        db.add_all([
            models.Order(
                order_id="LKDUP01",
                service_type="locket",
                amount=50000,
                status="COMPLETED",
                zalo="0901112222",
                uid="uid_dup_123456",
                username="dup_locket",
                token="tok_lkdup01",
                created_at=now_vn - timedelta(hours=2),
            ),
            models.Order(
                order_id="LKDUP02",
                service_type="locket",
                amount=50000,
                status="PENDING",
                zalo="0901112222",
                uid="uid_dup_123456",
                username="dup_locket",
                token="tok_lkdup02",
                created_at=now_vn - timedelta(hours=1),
            ),
        ])
        db.commit()
    finally:
        db.close()

    # Seed temp orders.json pointing __file__ of cleanup_duplicate_locket to tmp_path
    orders_json_file = tmp_path / "orders.json"
    initial_json = {
        "LKDUP01": {
            "service_type": "locket",
            "uid": "uid_dup_123456",
            "username": "dup_locket",
            "status": "COMPLETED",
            "created_time": "2026-12-07 10:00:00",
        },
        "LKDUP02": {
            "service_type": "locket",
            "uid": "uid_dup_123456",
            "username": "dup_locket",
            "status": "PENDING",
            "created_time": "2026-12-07 11:00:00",
        },
    }
    raw_before = json.dumps(initial_json, ensure_ascii=False, indent=2)
    orders_json_file.write_text(raw_before, encoding="utf-8")

    monkeypatch.setattr(cleanup_duplicate_locket, "__file__", str(tmp_path / "cleanup_duplicate_locket.py"))

    # Run CLI entry with --dry-run
    res = cleanup_duplicate_locket.main(["--dry-run"])
    assert res["success"] is True
    assert res["dry_run"] is True
    assert res["db_deleted_count"] == 1
    assert res["json_deleted_count"] == 1

    # Verify DB is 100% UNMUTATED (still 2 rows)
    db = session_local()
    try:
        assert db.query(models.Order).filter_by(service_type="locket").count() == 2
    finally:
        db.close()

    # Verify orders.json is 100% UNMUTATED and deleted_orders.json was NOT created
    assert orders_json_file.read_text(encoding="utf-8") == raw_before
    assert not (tmp_path / "deleted_orders.json").exists()


# ==============================================================================
# 5. I18N (vi / en / zh) TRANSLATION COMPLETENESS
# ==============================================================================


def test_05_i18n_translations_complete_for_vi_en_zh():
    all_keys = shop_i18n.get_all_translation_keys()
    assert len(all_keys) >= 40
    for lang in ("vi", "en", "zh"):
        assert shop_i18n.normalize_lang(lang) == lang
        for key in all_keys:
            val = shop_i18n.t(key, lang)
            assert isinstance(val, str) and val.strip(), f"Empty translation for ({lang}, {key})"
            assert val != key, f"Untranslated key returned verbatim for ({lang}, {key})"


# ==============================================================================
# 6. REFERRAL /start ref_<id> ANTI-SELF-REF + REFERRAL BONUS ON PURCHASE
# ==============================================================================


def test_06_referral_start_anti_self_ref_and_purchase_bonus_with_token_isolation(wal_env):
    client = wal_env["client"]
    session_local = wal_env["session_local"]
    cust_tg_calls = wal_env["cust_tg_calls"]

    def _post_cust_webhook(chat_id: int, text: str, username: str = "u"):
        return client.post(
            "/api/telegram/customer-webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": TEST_CUST_WEBHOOK_SECRET},
            json={
                "update_id": int(time.time() * 1000) % 1_000_000_000,
                "message": {
                    "message_id": 1,
                    "chat": {"id": chat_id, "type": "private"},
                    "from": {"id": chat_id, "is_bot": False, "first_name": username, "username": username},
                    "text": text,
                },
            },
        )

    # 6a. Referrer registers & tries self-ref `/start ref_1001` -> MUST reject self-referral
    r_self = _post_cust_webhook(1001, "/start ref_1001", username="referrer_a")
    assert r_self.status_code == 200
    assert cust_tg_calls, "Expected outbound Customer Bot API call"
    # Verify STRICT token isolation: customer bot NEVER uses admin bot token!
    for call in cust_tg_calls:
        assert TEST_CUST_BOT_TOKEN in call["url"]
        assert TEST_ADMIN_BOT_TOKEN not in call["url"]

    # 6b. New user 2002 joins via `/start ref_1001` -> binds referrer_chat_id = "1001"
    r_ref = _post_cust_webhook(2002, "/start ref_1001", username="buyer_b")
    assert r_ref.status_code == 200

    db = session_local()
    try:
        u1 = db.query(models.TelegramWalletUser).filter_by(chat_id="1001").first()
        u2 = db.query(models.TelegramWalletUser).filter_by(chat_id="2002").first()
        assert u1 is not None and u1.referrer_chat_id is None
        assert u2 is not None and u2.referrer_chat_id == "1001"
        # Attempting to re-bind referrer to someone else fails (bind-once)
        ok_rebind, _ = wallet_svc.bind_user_referrer("2002", "3003", db=db)
        assert ok_rebind is False
        assert u2.referrer_chat_id == "1001"
    finally:
        db.close()

    # 6c. Fund buyer 2002 and buy 1 product (100,000đ) -> referrer 1001 earns 5% = 5,000đ bonus!
    _, prod_id = _create_category_and_product(session_local, price_vnd=100000, name="Claude Pro 1M")
    stock_svc.bulk_import_stock_items(prod_id, "claude1@dth.vn|pass1|2fa1\n")

    db = session_local()
    try:
        ok_c, _, _ = wallet_svc.atomic_credit_wallet(
            db, "2002", 200000, "admin_adjust", "ADJ_REF_TEST_1", note="Seed QA", auto_commit=True
        )
        assert ok_c is True
    finally:
        db.close()

    res_buy = stock_svc.purchase_digital_stock("2002", prod_id, quantity=1)
    assert res_buy["ok"] is True

    db = session_local()
    try:
        u1 = db.query(models.TelegramWalletUser).filter_by(chat_id="1001").first()
        u2 = db.query(models.TelegramWalletUser).filter_by(chat_id="2002").first()
        assert u2.balance_vnd == 100000
        assert u1.balance_vnd == 5000
        assert u1.referral_earned_vnd == 5000
        ref_tx = (
            db.query(models.TelegramWalletTx)
            .filter_by(chat_id="1001", tx_type="referral_bonus")
            .first()
        )
        assert ref_tx is not None
        assert ref_tx.tx_code.startswith("REF")
        assert ref_tx.amount_vnd == 5000
    finally:
        db.close()


# ==============================================================================
# 7. BANK NAP... DEPOSIT IDEMPOTENCY (EXACTLY-ONCE CREDIT)
# ==============================================================================


def test_07_bank_nap_deposit_idempotency_credits_wallet_exactly_once(wal_env):
    session_local = wal_env["session_local"]
    wallet_svc.get_or_create_wallet_user("3003", username="nap_user")
    dep = wallet_svc.create_vietqr_deposit_request("3003", 50000)
    assert dep["ok"] is True
    nap_code = dep["tx_code"]
    assert nap_code.startswith("NAP")

    bank_payload = [
        {
            "trans_id": "FT261207_NAP_IDEM_001",
            "amount": 50000,
            "description": f"MBVCB CHUYEN TIEN {nap_code} NAP VI",
            "type": "IN",
        }
    ]

    # Call match_and_process_transactions TWICE with the exact same gateway_tx_id!
    m1 = bank_svc.match_and_process_transactions(bank_payload)
    # Also clear RAM cache KNOWN_PROCESSED_TRANSACTIONS to prove DB-level idempotency (not just RAM!)
    bank_svc.KNOWN_PROCESSED_TRANSACTIONS.clear()
    m2 = bank_svc.match_and_process_transactions(bank_payload)

    assert len(m1) == 1
    assert len(m2) == 0

    db = session_local()
    try:
        u = db.query(models.TelegramWalletUser).filter_by(chat_id="3003").first()
        assert u.balance_vnd == 50000, f"Double credit detected! balance={u.balance_vnd}"
        assert u.total_deposited_vnd == 50000
        completed_txs = (
            db.query(models.TelegramWalletTx)
            .filter_by(chat_id="3003", tx_type="deposit_vietqr", status="completed")
            .all()
        )
        assert len(completed_txs) == 1
        assert completed_txs[0].gateway_tx_id == "FT261207_NAP_IDEM_001"
    finally:
        db.close()


# ==============================================================================
# 8. BINANCE PAY USDT DEPOSIT + ADMIN 1-TAP APPROVE / REJECT
# ==============================================================================


def test_08_binance_usdt_deposit_submit_approve_once_and_reject(wal_env):
    session_local = wal_env["session_local"]
    wallet_svc.get_or_create_wallet_user("4004", username="usdt_user")

    # 8a. Submit 10.0 USDT (rate = 25,500 -> 255,000đ)
    req1 = wallet_svc.create_usdt_deposit_request("4004", "BINANCE_ORD_9911", 10.0)
    assert req1["ok"] is True
    tx_code_1 = req1["tx_code"]

    # Admin 1-tap approve via Telegram Admin Bot callback `sh:uap:<tx_code>`
    cb_approve = tg_admin_bot._handle_shopadmin_callback(
        cb_id="cb_01",
        cb_data=f"sh:uap:{tx_code_1}",
        chat_id="888777666",
        message_id=55,
        from_id="888777666",
    )
    assert cb_approve["ok"] is True

    # Double-approve attempt MUST NOT double-credit!
    res_dup = wallet_svc.approve_usdt_deposit(tx_code_1, admin_actor="admin_retry")
    assert res_dup["ok"] is False

    db = session_local()
    try:
        u = db.query(models.TelegramWalletUser).filter_by(chat_id="4004").first()
        assert u.balance_vnd == 255000
        assert u.total_deposited_vnd == 255000
        tx1 = db.query(models.TelegramWalletTx).filter_by(tx_code=tx_code_1).first()
        assert tx1.status == "completed"
        assert tx1.amount_vnd == 255000
    finally:
        db.close()

    # 8b. Second USDT deposit rejected -> balance unchanged (stays 255,000đ)
    req2 = wallet_svc.create_usdt_deposit_request("4004", "BINANCE_ORD_FAKE", 20.0)
    assert req2["ok"] is True
    tx_code_2 = req2["tx_code"]

    cb_reject = tg_admin_bot._handle_shopadmin_callback(
        cb_id="cb_02",
        cb_data=f"sh:urj:{tx_code_2}",
        chat_id="888777666",
        message_id=56,
        from_id="888777666",
    )
    assert cb_reject["ok"] is True

    db = session_local()
    try:
        u = db.query(models.TelegramWalletUser).filter_by(chat_id="4004").first()
        assert u.balance_vnd == 255000
        tx2 = db.query(models.TelegramWalletTx).filter_by(tx_code=tx_code_2).first()
        assert tx2.status == "rejected"
    finally:
        db.close()


# ==============================================================================
# 9. MULTI-THREADED ATOMIC STOCK PURCHASE & WALLET RACE ON REAL SQLITE WAL FILE
# ==============================================================================


def test_09_multithreaded_atomic_stock_purchase_and_wallet_race_on_real_sqlite_wal(wal_env):
    session_local = wal_env["session_local"]
    session_factory = wal_env["session_factory"]

    # Confirm WAL journal mode is active on the real tmp_path SQLite file
    with wal_env["engine"].connect() as conn:
        mode = conn.exec_driver_sql("PRAGMA journal_mode").scalar()
        assert str(mode).lower() == "wal"

    # 9a. 16 concurrent buyers racing for ONLY 5 stock items (no oversell, no double-sell!)
    _, prod_id = _create_category_and_product(session_local, price_vnd=30000, name="Race Stock Product")
    stock_lines = "\n".join(f"acc_{i}@dth.vn|secret_{i}|2fa_{i}" for i in range(1, 6))
    imp = stock_svc.bulk_import_stock_items(prod_id, stock_lines, trigger_fifo=False)
    assert imp["added"] == 5

    buyer_ids = [f"race_buyer_{i}" for i in range(16)]
    db = session_local()
    try:
        for cid in buyer_ids:
            wallet_svc.get_or_create_wallet_user(cid, username=cid, db=db)
            wallet_svc.atomic_credit_wallet(
                db, cid, 100000, "admin_adjust", f"SEED_{cid}", auto_commit=False
            )
        db.commit()
    finally:
        db.close()

    def _buy_one(cid: str):
        # Each worker thread opens & commits its own independent SQLite WAL session (production path)
        return stock_svc.purchase_digital_stock(cid, prod_id, quantity=1)

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(_buy_one, buyer_ids))

    winners = [r for r in results if r.get("ok")]
    losers = [r for r in results if not r.get("ok")]
    assert len(winners) == 5, f"Expected exactly 5 winners, got {len(winners)}"
    assert len(losers) == 11

    delivered_payloads = [item for r in winners for item in r["items"]]
    assert len(delivered_payloads) == 5
    assert len(set(delivered_payloads)) == 5, "CRITICAL: Duplicate stock item sold twice!"

    db = session_local()
    try:
        avail_cnt = (
            db.query(models.DigitalStockItem)
            .filter_by(product_id=prod_id, status="available")
            .count()
        )
        sold_cnt = (
            db.query(models.DigitalStockItem)
            .filter_by(product_id=prod_id, status="sold")
            .count()
        )
        assert avail_cnt == 0 and sold_cnt == 5
        # Every winner lost 30,000đ; every loser still has 100,000đ; ZERO negative balances
        for cid in buyer_ids:
            u = db.query(models.TelegramWalletUser).filter_by(chat_id=cid).first()
            assert u.balance_vnd >= 0
            assert u.balance_vnd in (70000, 100000)
    finally:
        db.close()

    # 9b. Single-user wallet double-spend race: balance=100,000đ, item=40,000đ, 12 concurrent threads
    _, prod_id_2 = _create_category_and_product(session_local, price_vnd=40000, name="Wallet Race Item")
    stock_svc.bulk_import_stock_items(
        prod_id_2, "\n".join(f"w_{i}@dth.vn|pw_{i}" for i in range(15)), trigger_fifo=False
    )
    db = session_local()
    try:
        wallet_svc.get_or_create_wallet_user("race_single_wallet", db=db)
        wallet_svc.atomic_credit_wallet(
            db, "race_single_wallet", 100000, "admin_adjust", "SEED_SINGLE_WALLET", auto_commit=True
        )
    finally:
        db.close()

    def _buy_same_user(_idx: int):
        return stock_svc.purchase_digital_stock("race_single_wallet", prod_id_2, quantity=1)

    with ThreadPoolExecutor(max_workers=12) as pool:
        w_results = list(pool.map(_buy_same_user, range(12)))

    w_ok = [r for r in w_results if r.get("ok")]
    assert len(w_ok) == 2, f"Expected exactly 2 purchases from 100k balance @ 40k each, got {len(w_ok)}"

    db = session_local()
    try:
        u_sw = db.query(models.TelegramWalletUser).filter_by(chat_id="race_single_wallet").first()
        assert u_sw.balance_vnd == 20000
    finally:
        db.close()


# ==============================================================================
# 10. BULK DELIVERY (.txt sendDocument WHEN qty >= 10) & COUPON/VOUCHER DISCOUNT
# ==============================================================================


def test_10_bulk_delivery_sends_txt_document_and_coupon_voucher_applies(wal_env):
    session_local = wal_env["session_local"]
    cust_tg_calls = wal_env["cust_tg_calls"]

    _, prod_id = _create_category_and_product(session_local, price_vnd=10000, name="Bulk Account Pack")
    stock_svc.bulk_import_stock_items(
        prod_id, "\n".join(f"bulk_{i}@dth.vn|pass_{i}" for i in range(15)), trigger_fifo=False
    )

    db = session_local()
    try:
        wallet_svc.get_or_create_wallet_user("bulk_buyer_10", db=db)
        wallet_svc.atomic_credit_wallet(
            db, "bulk_buyer_10", 200000, "admin_adjust", "SEED_BULK_10", auto_commit=False
        )
        # Seed a DTHub RefundVoucher worth 20,000đ
        db.add(
            models.RefundVoucher(
                code="QA20K",
                initial_amount=20000,
                remaining_amount=20000,
                status="ACTIVE",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()
    finally:
        db.close()

    # Purchase qty=12 @ 10,000đ = 120,000đ minus 20,000đ voucher = 100,000đ paid!
    res = stock_svc.purchase_digital_stock("bulk_buyer_10", prod_id, quantity=12, coupon_code="QA20K")
    assert res["ok"] is True
    assert len(res["items"]) == 12
    assert res["coupon_discount_vnd"] == 20000
    assert res["total_paid_vnd"] == 100000
    assert res["balance_after_vnd"] == 100000

    # Deliver items -> qty >= 10 MUST trigger `sendDocument` with a `.txt` attachment!
    cust_tg_calls.clear()
    deliv = stock_svc.deliver_items_to_customer(
        chat_id="bulk_buyer_10",
        order_code=res["order_code"],
        product_name="Bulk Account Pack",
        items=res["items"],
        total_paid_vnd=res["total_paid_vnd"],
        balance_after_vnd=res["balance_after_vnd"],
        coupon_code="QA20K",
        coupon_discount_vnd=20000,
    )
    assert deliv["message_sent"] is True
    assert deliv["document_sent"] is True
    doc_calls = [c for c in cust_tg_calls if c["method"] == "sendDocument"]
    assert len(doc_calls) == 1, f"Expected sendDocument for qty>=10, got calls: {[c['method'] for c in cust_tg_calls]}"
    doc_tuple = doc_calls[0]["files"]["document"]
    assert doc_tuple[0].endswith(".txt")
    txt_bytes = doc_tuple[1] if isinstance(doc_tuple[1], bytes) else doc_tuple[1].read()
    txt_lines = [ln for ln in txt_bytes.decode("utf-8").splitlines() if ln.strip()]
    assert len(txt_lines) == 12


# ==============================================================================
# 11. PRE-ORDER (stock == 0), IDEMPOTENT 100% CANCEL/REFUND & FIFO AUTO-FULFILL
# ==============================================================================


def test_11_preorder_cancel_refund_idempotent_and_fifo_auto_fulfill(wal_env):
    session_local = wal_env["session_local"]
    session_factory = wal_env["session_factory"]
    cust_tg_calls = wal_env["cust_tg_calls"]

    _, prod_id = _create_category_and_product(session_local, price_vnd=50000, name="Zero-Stock VIP Key")

    db = session_local()
    try:
        for cid in ("pre_cancel_user", "pre_fifo_1", "pre_fifo_2"):
            wallet_svc.get_or_create_wallet_user(cid, db=db)
            wallet_svc.atomic_credit_wallet(
                db, cid, 200000, "admin_adjust", f"SEED_{cid}", auto_commit=False
            )
        db.commit()
    finally:
        db.close()

    # 11a. Pre-order when stock == 0 & test concurrent double-cancel 100% refund safety
    po_c = stock_svc.create_digital_preorder("pre_cancel_user", prod_id, quantity=2)
    assert po_c["ok"] is True
    assert po_c["total_paid_vnd"] == 100000
    assert po_c["balance_after_vnd"] == 100000
    po_code = po_c["preorder_code"]

    def _try_cancel(_i: int):
        return stock_svc.cancel_digital_preorder("pre_cancel_user", po_code)

    with ThreadPoolExecutor(max_workers=8) as pool:
        c_results = list(pool.map(_try_cancel, range(8)))

    assert sum(1 for r in c_results if r.get("ok")) == 1, "Double-cancel refunded more than once!"
    db = session_local()
    try:
        u_c = db.query(models.TelegramWalletUser).filter_by(chat_id="pre_cancel_user").first()
        assert u_c.balance_vnd == 200000  # Exact 100% refund, NEVER 300,000!
    finally:
        db.close()

    # 11b. FIFO Auto-Fulfill: pre_fifo_1 orders first (qty=2), pre_fifo_2 orders second (qty=2)
    po1 = stock_svc.create_digital_preorder("pre_fifo_1", prod_id, quantity=2)
    assert po1["ok"] is True
    time.sleep(0.02)
    po2 = stock_svc.create_digital_preorder("pre_fifo_2", prod_id, quantity=2)
    assert po2["ok"] is True

    # Import ONLY 2 items -> MUST auto-fulfill oldest `pre_fifo_1` FIRST, leaving `pre_fifo_2` pending!
    cust_tg_calls.clear()
    imp1 = stock_svc.bulk_import_stock_items(prod_id, "fifo_key_1\nfifo_key_2\n", trigger_fifo=True)
    assert imp1["added"] == 2
    assert len(imp1["fifo_fulfilled"]) == 1
    assert imp1["fifo_fulfilled"][0]["preorder_code"] == po1["preorder_code"]
    assert imp1["fifo_fulfilled"][0]["chat_id"] == "pre_fifo_1"

    db = session_local()
    try:
        r1 = db.query(models.DigitalPreOrder).filter_by(preorder_code=po1["preorder_code"]).first()
        r2 = db.query(models.DigitalPreOrder).filter_by(preorder_code=po2["preorder_code"]).first()
        assert r1.status == "fulfilled" and r1.fulfilled_at is not None
        assert r2.status == "preorder_pending"
    finally:
        db.close()

    # Import 2 more items -> now fulfills `pre_fifo_2`!
    imp2 = stock_svc.bulk_import_stock_items(prod_id, "fifo_key_3\nfifo_key_4\n", trigger_fifo=True)
    assert len(imp2["fifo_fulfilled"]) == 1
    assert imp2["fifo_fulfilled"][0]["preorder_code"] == po2["preorder_code"]


# ==============================================================================
# 12. WEB /admin/stock-vault (200 OK, LIGHT/DARK CSS VARS, CRUD & BULK IMPORT)
# ==============================================================================


def test_12_admin_stock_vault_html_css_discipline_crud_and_duplicate_skipping_import(wal_env):
    admin_client, _ = wal_env["make_admin_client"]()

    # 12a. GET /admin/stock-vault returns 200 OK & adheres to Light/Dark CSS variable discipline
    page = admin_client.get("/admin/stock-vault")
    assert page.status_code == 200
    html_text = page.get_data(as_text=True)
    assert "admin_stock_vault.js" in html_text
    tmpl_raw = (ROOT_DIR / "templates" / "admin" / "stock_vault.html").read_text(encoding="utf-8")
    assert 'extends "admin/base.html"' in tmpl_raw or "extends 'admin/base.html'" in tmpl_raw
    assert "var(--" in tmpl_raw
    assert not re.findall(r"#(?:141414|1c1c1c|fff(?:fff)?)\b", tmpl_raw, re.I)

    # 12b. Create Category -> Create Product -> Bulk Import with duplicates skipped cleanly
    r_cat = admin_client.post(
        "/api/admin/stock-vault/categories",
        json={"name_vi": "AI QA Pack", "name_en": "AI QA Pack", "name_zh": "AI QA", "sort_order": 9},
        headers=ADMIN_HDR,
    )
    assert r_cat.status_code in (200, 201), r_cat.get_data(as_text=True)
    cat_id = r_cat.get_json()["category"]["id"]

    r_prod = admin_client.post(
        "/api/admin/stock-vault/products",
        json={
            "category_id": cat_id,
            "name_vi": "GPT Team QA",
            "name_en": "GPT Team QA",
            "name_zh": "GPT Team QA",
            "price_vnd": 60000,
            "warranty_desc": "Bảo hành 1 đổi 1",
        },
        headers=ADMIN_HDR,
    )
    assert r_prod.status_code in (200, 201), r_prod.get_data(as_text=True)
    prod_id = r_prod.get_json()["product"]["id"]

    # First import with in-batch duplicate + blank lines (JSON items_text)
    r_imp1 = admin_client.post(
        f"/api/admin/stock-vault/products/{prod_id}/import",
        json={"items_text": "acct1@dth.vn|p1\n\nacct2@dth.vn|p2\nacct1@dth.vn|p1\n"},
        headers=ADMIN_HDR,
    )
    assert r_imp1.status_code == 200, r_imp1.get_data(as_text=True)
    d_imp1 = r_imp1.get_json()
    assert d_imp1["ok"] is True
    assert d_imp1["added"] == 2
    assert d_imp1["skipped_duplicates"] >= 1

    # Second import repeating existing available line via multipart .txt upload -> skipped smoothly, NO 500!
    r_imp2 = admin_client.post(
        f"/api/admin/stock-vault/products/{prod_id}/import",
        data={"file": (io.BytesIO(b"acct1@dth.vn|p1\nacct3@dth.vn|p3\n"), "stock.txt")},
        content_type="multipart/form-data",
        headers=ADMIN_HDR,
    )
    assert r_imp2.status_code == 200, r_imp2.get_data(as_text=True)
    d_imp2 = r_imp2.get_json()
    assert d_imp2["added"] == 1
    assert d_imp2["skipped_duplicates"] == 1

    # Partial unique index check: sell acct1, then re-importing acct1 (renewed account) SUCCEEDS!
    db = wal_env["session_local"]()
    try:
        wallet_svc.get_or_create_wallet_user("renew_buyer", db=db)
        wallet_svc.atomic_credit_wallet(
            db, "renew_buyer", 200000, "admin_adjust", "SEED_RENEW", auto_commit=True
        )
    finally:
        db.close()
    sold_res = stock_svc.purchase_digital_stock("renew_buyer", prod_id, quantity=1)
    assert sold_res["ok"] is True
    sold_payload = sold_res["items"][0]

    r_reimp = admin_client.post(
        f"/api/admin/stock-vault/products/{prod_id}/import",
        json={"items_text": f"{sold_payload}\n"},
        headers=ADMIN_HDR,
    )
    assert r_reimp.status_code == 200
    assert r_reimp.get_json()["added"] == 1


# ==============================================================================
# 13. PARTNER REST API /api/v1/* (X-API-Key SHA-256, Cache-Control, Discount)
# ==============================================================================


def test_13_partner_rest_api_v1_sha256_auth_cache_control_and_partner_discount(wal_env):
    client = wal_env["client"]
    session_local = wal_env["session_local"]

    _, prod_id = _create_category_and_product(session_local, price_vnd=100000, name="Partner Stock VIP")
    stock_svc.bulk_import_stock_items(
        prod_id, "partner_acc_1|pw1\npartner_acc_2|pw2\npartner_acc_3|pw3\n", trigger_fifo=False, acquisition_cost_vnd=50_000
    )

    # Create Partner with 15% wholesale discount & 500,000đ balance
    db = session_local()
    try:
        user, _ = wallet_svc.get_or_create_wallet_user("partner_9001", username="reseller_vip", db=db)
        user.is_partner = True
        user.partner_discount_pct = 15.0
        db.commit()
        wallet_svc.atomic_credit_wallet(
            db, "partner_9001", 500000, "admin_adjust", "SEED_PARTNER_9001", auto_commit=True
        )
    finally:
        db.close()

    raw_api_key, key_prefix = wallet_svc.generate_partner_api_key("partner_9001")
    assert raw_api_key and key_prefix

    # Verify DB stores ONLY SHA-256 hash, NEVER plaintext key!
    db = session_local()
    try:
        u = db.query(models.TelegramWalletUser).filter_by(chat_id="partner_9001").first()
        assert u.api_key_hash == hashlib.sha256(raw_api_key.encode("utf-8")).hexdigest()
        assert u.api_key_hash != raw_api_key
    finally:
        db.close()

    # 13a. Missing / wrong X-API-Key -> 401
    assert client.get("/api/v1/balance").status_code == 401
    assert client.get("/api/v1/balance", headers={"X-API-Key": "dth_invalid_key_000"}).status_code == 401

    hdrs = {"X-API-Key": raw_api_key}

    # 13b. GET /api/v1/balance -> 200 + private, no-store
    r_bal = client.get("/api/v1/balance", headers=hdrs)
    assert r_bal.status_code == 200
    cc_bal = r_bal.headers.get("Cache-Control", "").lower()
    assert "private" in cc_bal and "no-store" in cc_bal
    b_data = r_bal.get_json()
    assert b_data["balance_vnd"] == 500000
    assert b_data["is_partner"] is True
    assert float(b_data["partner_discount_pct"]) == 15.0

    # 13c. GET /api/v1/products -> 200 + wholesale 15% discounted price (85,000đ) + private, no-store
    r_prods = client.get("/api/v1/products", headers=hdrs)
    assert r_prods.status_code == 200
    cc_prods = r_prods.headers.get("Cache-Control", "").lower()
    assert "private" in cc_prods and "no-store" in cc_prods
    prods = r_prods.get_json()["products"]
    p_item = next(p for p in prods if p["id"] == prod_id)
    assert p_item["stock"] == 3
    assert p_item["price_vnd"] == 100000
    assert p_item["partner_price_vnd"] == 85000

    # 13d. POST /api/v1/orders (CSRF-exempt, cross-origin safe!) -> buys qty=2 @ 85,000đ = 170,000đ
    r_ord = client.post(
        "/api/v1/orders",
        headers=hdrs,
        json={"product_id": prod_id, "quantity": 2},
    )
    assert r_ord.status_code == 200, r_ord.get_data(as_text=True)
    cc_ord = r_ord.headers.get("Cache-Control", "").lower()
    assert "private" in cc_ord and "no-store" in cc_ord
    o_data = r_ord.get_json()
    assert o_data["ok"] is True
    assert o_data["total_paid_vnd"] == 170000
    assert o_data["balance_after_vnd"] == 330000
    assert len(o_data["items"]) == 2
    assert o_data["order_code"].startswith("BUY")

    # 13e. Banned partner -> 403 Forbidden
    db = session_local()
    try:
        u = db.query(models.TelegramWalletUser).filter_by(chat_id="partner_9001").first()
        u.is_banned = True
        db.commit()
    finally:
        db.close()

    r_banned = client.get("/api/v1/balance", headers=hdrs)
    assert r_banned.status_code == 403
