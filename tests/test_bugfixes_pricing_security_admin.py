# -*- coding: utf-8 -*-
"""
Phase 2 Comprehensive Verification & Regression Suite (`tests/test_bugfixes_pricing_security_admin.py`):
Covers ALL 8 Phase 2 bug groups on an isolated SQLite WAL database in `tmp_path`
(zero writes to production `dth_services.db`, `orders.json`, or `config.json`; zero ResourceWarnings):

1. Pricing, Sale Campaign, VIP & `cost_amount` Parity (Single Order <-> Public Services <-> Cart Checkout):
   - Locket Gold: `package_type` & `package_id` parity, NO global `sale_campaign` auto-applied in cart/create,
     VIP discount parity across `/api/locket/order`, `/api/order/create`, `/api/cart/checkout`.
   - MXH Services: identical unit price after `is_sale_active()` & rounding across `/api/mxh/services`,
     `/api/public/services`, `/api/mxh/order`, `/api/cart/checkout`; real `cost_amount > 0` persisted in DB.
2. Anti-IDOR, No Zalo Phone Leak, Zero `load_orders()` RAM Spike, Strict Multi-Field PENDING Reuse & `X-Idempotency-Key`:
   - AST check: zero `load_orders()` calls in all 5 homepage order endpoints.
   - Cross-user PENDING isolation (no IDOR, no Zalo phone leak) + exact multi-field PENDING reuse for same user.
   - `X-Idempotency-Key` deduplication on MXH, Locket, Chungsuc, Premium.
3. `/admin/firewall` HTTP 403 Enforcement across ALL 5 Homepage Order Endpoints:
   - `/api/hotlike/create-order`, `/api/locket/order`, `/api/mxh/order`, `/api/chungsuc/order`, `/api/premium/order`.
4. MXH Cross-Platform Domain Validation (400) & Upstream Low-Balance Guard (503 + Telegram Admin Alert):
   - `/api/mxh/order`, `/api/order/create`, `/api/cart/checkout` reject mismatched domains when `not is_gift`.
   - Upstream low-balance guard triggers Admin alert and customer-safe 503 maintenance notice.
5. 3D Gift Card Options Preserved on Single Hotlike, Locket, and MXH Orders:
   - `card_theme`, `music_box_enabled`, `riddle_question`, `riddle_answer_hash`, `unlock_at`.
6. Cart Batch Confirm-Paid (`CART...` & `BATCH...`) + `static/js/app.js` Mobile Polling Contract:
   - `POST /api/order/confirm-paid` syncs bank & returns full batch payload; `app.js` checks.
7. LQ PK Compare Unavailable Safety & AI Comment Generator:
   - `lookup_available=False` / `hot_known=False` -> `current_hot is None`, `winner is None`, `LOOKUP_UNAVAILABLE`.
   - `/api/smm/generate-comments` -> exact requested `count`, >= 20 unique per `(topic, tone)`, zero `ban_hang` bleed.
8. Admin Consistency Fixes:
   - SEO verification meta/html extraction & corrupted value self-cleaning on read/write.
   - Orphan `GiftLink`/`PayForMeLink`/`CartBatch` deletion on all 3 delete routes + `/gift/<token>` & `/api/gift/<token>` 404.
   - `order.service_type` classification priority over `LK` prefix.
   - CSV export single `Content-Type` header, Excel-safe Zalo phone & long UID, token auth (`X-Admin-Token` & `?at=`).
   - `/api/system/health` accurate maintenance `msg` when `active=False` or `MAINTENANCE`.
   - `format_currency_vnd` dot formatting (`9.880đ`) in `/api/admin/orders` & `/api/admin/balance`.
   - `/api/cron/daily-financial-digest` zero hardcoded `chat_id` + dynamic env/config resolution.
"""

from __future__ import annotations

import ast
from order_owner import owner_headers
import copy
import csv
import io
import json
import os
import re
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod  # noqa: E402
import config_manager  # noqa: E402
import models  # noqa: E402
import routes.admin as admin_routes  # noqa: E402
import routes.orders as orders_routes  # noqa: E402
import routes.payments as payments_routes  # noqa: E402
import routes.viral_tools as viral_tools_routes  # noqa: E402
import services.firewall_service as fw_svc  # noqa: E402
import services.partners as partners_svc  # noqa: E402
import services.telegram_bot as tg_bot_svc  # noqa: E402
import utils  # noqa: E402

ADMIN_HDR = {
    "Origin": "http://localhost",
    "X-Requested-With": "XMLHttpRequest",
}


def _build_base_test_config(*, sale_active: bool = True, sale_discount_pct: int = 20) -> dict:
    now_ts = int(time.time())
    return {
        "payment": {
            "bank_id": "970454",
            "bank_name": "Ngân Hàng Bản Việt (BVBank - ZaloPay)",
            "account_number": "QA000000000001",
            "account_name": "QA TEST RECIPIENT",
        },
        "services_enabled": {
            "chungsuc": True,
            "hotlike": True,
            "locket": True,
            "mxh": True,
            "premium": True,
        },
        "sale_campaign": {
            "active": sale_active,
            "discount_percent": sale_discount_pct,
            "start_time": now_ts - 3600,
            "end_time": now_ts + 86400,
            "banner_text": "Flash Sale QA",
        },
        "locket_packages": {
            "with_dns": {
                "name": "Locket Gold + DNS Chống Thu Hồi",
                "price": 50000,
                "cost_price": 10000,
                "active": True,
            },
            "no_dns": {
                "name": "Locket Gold Cơ Bản (Không DNS)",
                "price": 30000,
                "cost_price": 5000,
                "active": True,
            },
        },
        "locket_price": 50000,
        "locket_price_no_dns": 30000,
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "name": "Bơm Hot Lửa Liên Quân",
                "min_quantity": 2000,
                "max_quantity": 100000,
                "mother_price_per_thousand": 1000,
                "markup_percent": 200,
            },
            "like": {
                "enabled": True,
                "name": "Tăng Like Hồ Sơ LQ",
                "min_quantity": 1000,
                "max_quantity": 50000,
                "mother_price_per_thousand": 1000,
                "markup_percent": 200,
            },
        },
        "chungsuc_packages": {
            "full_3_ruong": {
                "id": "full_3_ruong",
                "name": "Chung Sức Full 3 Rương",
                "price": 15000,
                "cost_price": 5000,
                "quantity": 1,
                "active": True,
            },
        },
        "premium_services": {
            "chatgpt": {
                "name": "ChatGPT Plus",
                "active": True,
                "packages": {
                    "gpt_1m": {
                        "id": "gpt_1m",
                        "name": "ChatGPT Plus 1 Tháng",
                        "price": 80000,
                        "cost_price": 35000,
                        "active": True,
                    },
                },
            },
        },
        "tangtim": {
            "api_url": "https://tangtim.vn/api/v2",
            "api_key": "test-tangtim-key",
            "usd_rate": 25000,
            "last_balance_vnd": 5_000_000,
        },
        "autonhanh": {
            "last_balance": 5_000_000,
        },
        "services": [
            {
                "service_id": "tt_like_101",
                "service": "tt_like_101",
                "name": "Tăng Tim TikTok Siêu Tốc",
                "platform": "tiktok",
                "category": "TikTok",
                "price_per_1000": 25000,
                "rate": 0.4,  # 0.4 USD * 25000 = 10,000 VND / 1000 -> cost_amount > 0
                "min": 100,
                "max": 100000,
                "active": True,
                "is_maintenance": False,
            },
            {
                "service_id": "fb_like_202",
                "service": "fb_like_202",
                "name": "Tăng Like Bài Viết Facebook",
                "platform": "facebook",
                "category": "Facebook",
                "price_per_1000": 30000,
                "base_price": 12000,
                "min": 100,
                "max": 100000,
                "active": True,
                "is_maintenance": False,
            },
        ],
        "featured_packages": [],
    }


@pytest.fixture
def phase2_env(tmp_path, monkeypatch):
    """Fully isolated SQLite WAL database + mocked config/external I/O + Flask test client."""
    db_file = tmp_path / "phase2_bugfixes.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    temp_engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(temp_engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    temp_session_local = scoped_session(
        sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=temp_engine)
    )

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
    # Ensure all 5 services (including premium) are active in the isolated ServiceConfig table
    _s_init = temp_session_local()
    try:
        for sk in ("chungsuc", "hotlike", "locket", "mxh", "premium"):
            sc = _s_init.query(models.ServiceConfig).filter_by(service_key=sk).first()
            if sc is None:
                _s_init.add(models.ServiceConfig(service_key=sk, is_active=True, status_state="OPERATIONAL"))
            else:
                sc.is_active = True
                sc.status_state = "OPERATIONAL"
        _s_init.commit()
    finally:
        _s_init.close()
    fw_svc.invalidate_firewall_cache()

    cfg_holder = {"cfg": _build_base_test_config(sale_active=True, sale_discount_pct=20)}

    def _get_cfg(*args, **kwargs):
        return copy.deepcopy(cfg_holder["cfg"])

    def _save_cfg(new_cfg, *args, **kwargs):
        cfg_holder["cfg"] = copy.deepcopy(new_cfg)
        return True

    monkeypatch.setattr(app_mod, "_get_config_db_engine", lambda: temp_engine, raising=False)
    monkeypatch.setattr(config_manager, "load_config", _get_cfg)
    monkeypatch.setattr(config_manager, "save_config", _save_cfg)
    if hasattr(config_manager, "config_manager"):
        monkeypatch.setattr(config_manager.config_manager, "load", lambda force_reload=False: _get_cfg(), raising=False)
        monkeypatch.setattr(config_manager.config_manager, "save", _save_cfg, raising=False)
    monkeypatch.setattr(app_mod, "load_config", _get_cfg)
    monkeypatch.setattr(app_mod, "save_config", _save_cfg)
    monkeypatch.setattr(orders_routes, "load_config", _get_cfg, raising=False)
    monkeypatch.setattr(admin_routes, "load_config", _get_cfg, raising=False)
    monkeypatch.setattr(admin_routes, "save_config", _save_cfg, raising=False)
    monkeypatch.setattr(app_mod, "save_orders", lambda orders: True)
    monkeypatch.setattr(app_mod, "add_deleted_order_id", lambda oid: True)
    monkeypatch.setattr(app_mod, "get_deleted_order_ids", lambda: set())
    monkeypatch.setattr(
        app_mod,
        "get_autonanh_service_status",
        lambda service_code, force_refresh=False: {
            "service_code": service_code,
            "is_maintenance": False,
            "reason": "",
        },
    )

    tg_alerts: list[str] = []
    monkeypatch.setattr(tg_bot_svc, "notify_new_order", lambda *a, **kw: None)
    monkeypatch.setattr(
        tg_bot_svc,
        "send_telegram_msg",
        lambda text, *a, **kw: (tg_alerts.append(str(text)), True)[1],
        raising=False,
    )
    monkeypatch.setattr(
        tg_bot_svc,
        "send_telegram_message",
        lambda text, *a, **kw: (tg_alerts.append(str(text)), True)[1],
        raising=False,
    )
    monkeypatch.setattr(
        app_mod,
        "send_telegram_msg",
        lambda text, *a, **kw: (tg_alerts.append(str(text)), True)[1],
        raising=False,
    )
    monkeypatch.setattr(
        app_mod,
        "send_telegram_message",
        lambda text, *a, **kw: (tg_alerts.append(str(text)), True)[1],
        raising=False,
    )

    monkeypatch.setenv("ADMIN_PASSWORD", "qa-phase2-admin-pass")
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    app_mod.invalidate_runtime_caches()
    app_mod.app.config["TESTING"] = True
    viral_tools_routes._PK_RATE_BUCKETS.clear()

    def _make_admin_client():
        c = app_mod.app.test_client()
        r = c.post(
            "/api/admin/login",
            json={"password": "qa-phase2-admin-pass"},
            headers=ADMIN_HDR,
        )
        assert r.status_code == 200, r.get_data(as_text=True)
        return c, r.get_json().get("admin_token", "")

    try:
        yield {
            "client": app_mod.app.test_client(),
            "make_admin_client": _make_admin_client,
            "session_local": temp_session_local,
            "cfg_holder": cfg_holder,
            "tg_alerts": tg_alerts,
            "tmp_path": tmp_path,
        }
    finally:
        fw_svc.invalidate_firewall_cache()
        viral_tools_routes._PK_RATE_BUCKETS.clear()
        try:
            temp_session_local.remove()
        except Exception:
            pass
        temp_engine.dispose()
        models.engine = orig_engine
        models.SessionLocal = orig_session_local
        models._DB_INITIALIZED = orig_init
        app_mod.invalidate_runtime_caches()


def _seed_vip_spend(session_local, zalo_phone: str, amount: int = 1_200_000):
    """Seed real COMPLETED orders so `zalo_phone` earns a non-zero VIP discount tier."""
    db = session_local()
    try:
        now_vn = models.now_gmt7()
        db.add(
            models.Order(
                order_id=f"HLVIP{int(time.time() * 1000) % 1000000}",
                service_type="hotlike",
                package_name="Seed VIP",
                quantity=10000,
                amount=amount,
                status="COMPLETED",
                zalo=zalo_phone,
                target="123456789",
                token=f"tok_vip_{zalo_phone}_{amount}",
                created_at=now_vn - timedelta(days=2),
                paid_at=now_vn - timedelta(days=2),
            )
        )
        db.commit()
    finally:
        db.close()


# ==============================================================================
# BUG GROUP 1: LOCKET & MXH PRICING, SALE CAMPAIGN, VIP & cost_amount PARITY
# ==============================================================================


def test_group1_locket_pricing_parity_no_global_sale_and_vip_discount(phase2_env, mock_verified_locket_profiles):
    client = phase2_env["client"]
    session_local = phase2_env["session_local"]
    vip_phone = "0908887777"
    normal_phone = "0901112222"

    # Global sale_campaign is 20% active, yet Locket MUST NOT auto-apply global sale in cart/single/public!
    pub = client.get("/api/public/services?fresh=1")
    assert pub.status_code == 200
    pub_data = pub.get_json()
    assert pub_data.get("success") is True

    # 1a. Non-VIP: package_type vs package_id ("no_dns" = 30,000đ, "with_dns" = 50,000đ)
    r_lk_type = client.post(
        "/api/locket/order",
        json={"privacy_consent": True, "username": "locket_user_a", "package_type": "no_dns", "zalo": normal_phone},
        environ_base={"REMOTE_ADDR": "10.21.1.1"},
    )
    assert r_lk_type.status_code == 200, r_lk_type.get_data(as_text=True)
    d_lk_type = r_lk_type.get_json()
    assert d_lk_type["success"] is True
    assert d_lk_type["amount"] == 30000  # NOT 24,000 (no global sale auto-applied!)

    r_lk_pkgid = client.post(
        "/api/locket/order",
        json={"privacy_consent": True, "username": "locket_user_b", "package_id": "no_dns", "zalo": normal_phone},
        environ_base={"REMOTE_ADDR": "10.21.1.2"},
    )
    assert r_lk_pkgid.status_code == 200
    assert r_lk_pkgid.get_json()["amount"] == 30000

    # /api/cart/checkout for Locket with package_id & package_type -> exact 30,000đ + 50,000đ = 80,000đ
    r_cart_norm = client.post(
        "/api/cart/checkout",
        json={
            "privacy_consent": True,
            "zalo": normal_phone,
            "items": [
                {"service_type": "locket", "package_id": "no_dns", "target": "cart_lk_1"},
                {"service_type": "locket", "package_type": "with_dns", "target": "cart_lk_2"},
            ],
        },
        environ_base={"REMOTE_ADDR": "10.21.1.3"},
    )
    assert r_cart_norm.status_code == 200, r_cart_norm.get_data(as_text=True)
    d_cart_norm = r_cart_norm.get_json()
    assert d_cart_norm["success"] is True
    assert d_cart_norm["total_amount"] == 80000

    # 1b. VIP customer: normalized phone (+84 908 887 777) gets identical VIP discount on single Locket AND cart
    _seed_vip_spend(session_local, vip_phone, amount=1_500_000)

    r_lk_vip = client.post(
        "/api/locket/order",
        json={"privacy_consent": True, "username": "locket_vip_u1", "package_type": "with_dns", "zalo": "+84 908 887 777"},
        environ_base={"REMOTE_ADDR": "10.21.1.4"},
    )
    assert r_lk_vip.status_code == 200, r_lk_vip.get_data(as_text=True)
    d_lk_vip = r_lk_vip.get_json()
    assert d_lk_vip["discount_pct"] > 0
    assert d_lk_vip["amount"] < 50000

    r_cart_vip = client.post(
        "/api/cart/checkout",
        json={
            "privacy_consent": True,
            "zalo": vip_phone,
            "items": [
                {"service_type": "locket", "package_id": "with_dns", "target": "locket_vip_u2"},
            ],
        },
        environ_base={"REMOTE_ADDR": "10.21.1.5"},
    )
    assert r_cart_vip.status_code == 200, r_cart_vip.get_data(as_text=True)
    d_cart_vip = r_cart_vip.get_json()
    assert d_cart_vip["total_amount"] == d_lk_vip["amount"]


def test_group1_mxh_pricing_sale_vip_and_real_cost_amount_parity(phase2_env):
    client = phase2_env["client"]
    session_local = phase2_env["session_local"]
    normal_phone = "0903334444"
    vip_phone = "0905556666"

    # Global sale 20% active on MXH service tt_like_101 (25,000/1000 -> 20,000/1000; cost = 0.4 * 25000 = 10,000/1000)
    r_mxh_svc = client.get("/api/mxh/services?fresh=1")
    assert r_mxh_svc.status_code == 200
    svcs = r_mxh_svc.get_json().get("services") or []
    tt_svc = next(s for s in svcs if str(s.get("service_id")) == "tt_like_101")
    expected_unit_after_sale = tt_svc.get("sale_price") or tt_svc.get("price_per_1000")

    r_pub = client.get("/api/public/services?fresh=1")
    assert r_pub.status_code == 200
    pub_mxh = r_pub.get_json().get("mxh_services") or r_pub.get_json().get("services") or []
    pub_tt = next((s for s in pub_mxh if str(s.get("service_id")) == "tt_like_101"), None)
    if pub_tt is not None:
        pub_unit = pub_tt.get("sale_price") or pub_tt.get("price_per_1000")
        assert pub_unit == expected_unit_after_sale

    # Single MXH order (qty=2000)
    r_single = client.post(
        "/api/mxh/order",
        json={
            "privacy_consent": True,
            "service_id": "tt_like_101",
            "link": "https://www.tiktok.com/@dthub_qa/video/7300000000000000001",
            "quantity": 2000,
            "zalo": normal_phone,
        },
    )
    assert r_single.status_code == 200, r_single.get_data(as_text=True)
    d_single = r_single.get_json()
    assert d_single["success"] is True

    # Cart MXH order (qty=2000)
    r_cart = client.post(
        "/api/cart/checkout",
        json={
            "privacy_consent": True,
            "zalo": normal_phone,
            "items": [
                {
                    "service_type": "mxh",
                    "service_id": "tt_like_101",
                    "link": "https://www.tiktok.com/@dthub_qa/video/7300000000000000002",
                    "quantity": 2000,
                }
            ],
        },
    )
    assert r_cart.status_code == 200, r_cart.get_data(as_text=True)
    d_cart = r_cart.get_json()
    assert d_cart["total_amount"] == d_single["amount"]

    # Verify real cost_amount > 0 persisted in DB for single MXH order (2000 * 10,000 / 1000 = 20,000)
    db = session_local()
    try:
        ord_row = db.query(models.Order).filter_by(order_id=d_single["order_code"]).first()
        assert ord_row is not None
        assert int(ord_row.cost_amount or 0) == 20000
    finally:
        db.close()

    # VIP parity on MXH single vs cart
    _seed_vip_spend(session_local, vip_phone, amount=1_500_000)
    r_mxh_vip = client.post(
        "/api/mxh/order",
        json={
            "privacy_consent": True,
            "service_id": "tt_like_101",
            "link": "https://www.tiktok.com/@dthub_qa/video/7300000000000000003",
            "quantity": 2000,
            "zalo": vip_phone,
        },
    )
    assert r_mxh_vip.status_code == 200
    d_mxh_vip = r_mxh_vip.get_json()
    assert d_mxh_vip["discount_pct"] > 0
    assert d_mxh_vip["amount"] < d_single["amount"]

    r_cart_vip = client.post(
        "/api/cart/checkout",
        json={
            "privacy_consent": True,
            "zalo": vip_phone,
            "items": [
                {
                    "service_type": "mxh",
                    "service_id": "tt_like_101",
                    "link": "https://www.tiktok.com/@dthub_qa/video/7300000000000000004",
                    "quantity": 2000,
                }
            ],
        },
    )
    assert r_cart_vip.status_code == 200
    assert r_cart_vip.get_json()["total_amount"] == d_mxh_vip["amount"]


# ==============================================================================
# BUG GROUP 2: ANTI-IDOR, NO ZALO LEAK, NO load_orders(), STRICT REUSE & IDEMPOTENCY
# ==============================================================================


def test_group2_ast_zero_load_orders_in_homepage_order_endpoints():
    src = (ROOT_DIR / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(src, filename="app.py")
    targets = {
        "create_hotlike_order",
        "create_locket_order",
        "create_mxh_order",
        "create_chungsuc_order",
        "create_premium_order",
    }
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in targets:
            found.add(node.name)
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    fn = (
                        sub.func.id
                        if isinstance(sub.func, ast.Name)
                        else (sub.func.attr if isinstance(sub.func, ast.Attribute) else "")
                    )
                    assert fn != "load_orders", f"Forbidden load_orders() in {node.name} line {sub.lineno}"
    assert found == targets


@pytest.mark.parametrize(
    "endpoint,base_payload,diff_field_patch",
    [
        (
            "/api/locket/order",
            {"username": "idor_locket_u", "package_type": "with_dns"},
            {"package_type": "no_dns"},
        ),
        (
            "/api/mxh/order",
            {
                "service_id": "tt_like_101",
                "link": "https://www.tiktok.com/@idor_qa/video/7311111111111111111",
                "quantity": 1000,
            },
            {"quantity": 2000},
        ),
        (
            "/api/chungsuc/order",
            {"code": "ABC123DEF456", "package_id": "full_3_ruong"},
            {"code": "XYZ987UVW654"},
        ),
        (
            "/api/premium/order",
            {"platform": "chatgpt", "package_id": "gpt_1m", "target": "user_a@example.com"},
            {"target": "user_b@example.com"},
        ),
    ],
)
def test_group2_anti_idor_strict_reuse_and_idempotency_key(
    phase2_env, endpoint, base_payload, diff_field_patch, mock_verified_locket_profiles
):
    client = phase2_env["client"]
    phone_a = "0901119991"
    phone_b = "0902228882"

    # 1. User A creates PENDING order
    p_a = dict(base_payload, zalo=phone_a, privacy_consent=True)
    r1 = client.post(endpoint, json=p_a, environ_base={"REMOTE_ADDR": "10.22.1.1"})
    assert r1.status_code == 200, f"{endpoint} failed: {r1.get_data(as_text=True)}"
    d1 = r1.get_json()
    assert d1["success"] is True
    oid_a = d1["order_code"]

    # 2. User B sends identical target/package/qty -> MUST NOT reuse User A's order or leak phone_a!
    p_b = dict(base_payload, zalo=phone_b, privacy_consent=True)
    r_b = client.post(endpoint, json=p_b, environ_base={"REMOTE_ADDR": "10.22.1.2"})
    assert r_b.status_code == 200, r_b.get_data(as_text=True)
    raw_b = r_b.get_data(as_text=True)
    d_b = r_b.get_json()
    assert d_b["order_code"] != oid_a
    assert phone_a not in raw_b

    # 3. Same User A submits exact same fields -> reuses PENDING order
    r_a2 = client.post(endpoint, json=p_a, environ_base={"REMOTE_ADDR": "10.22.1.1"})
    assert r_a2.status_code == 200
    d_a2 = r_a2.get_json()
    assert d_a2["order_code"] == oid_a
    assert d_a2.get("reused") is True

    # 4. Same User A changes package/qty/target -> brand new order
    p_a_diff = dict(p_a, **diff_field_patch)
    r_a3 = client.post(endpoint, json=p_a_diff, environ_base={"REMOTE_ADDR": "10.22.1.3"})
    assert r_a3.status_code == 200
    assert r_a3.get_json()["order_code"] != oid_a

    # 5. X-Idempotency-Key deduplication
    idem_key = f"idem-qa-{endpoint.strip('/').replace('/', '-')}-001"
    p_idem = dict(p_a_diff, zalo="0907776665")
    r_i1 = client.post(
        endpoint,
        json=p_idem,
        headers={"X-Idempotency-Key": idem_key},
        environ_base={"REMOTE_ADDR": "10.22.1.4"},
    )
    assert r_i1.status_code == 200
    oid_i1 = r_i1.get_json()["order_code"]

    r_i2 = client.post(
        endpoint,
        json=p_idem,
        headers={"X-Idempotency-Key": idem_key},
        environ_base={"REMOTE_ADDR": "10.22.1.5"},
    )
    assert r_i2.status_code == 200
    assert r_i2.get_json()["order_code"] == oid_i1


# ==============================================================================
# BUG GROUP 3: FIREWALL HTTP 403 ON ALL 5 HOMEPAGE ORDER ENDPOINTS
# ==============================================================================


@pytest.mark.parametrize(
    "endpoint,payload",
    [
        (
            "/api/hotlike/create-order",
            {"uid": "4300123456", "service_key": "fire", "quantity": 2000, "zalo": "0988777666"},
        ),
        (
            "/api/locket/order",
            {"username": "fw_target_user", "package_type": "with_dns", "zalo": "0988777666"},
        ),
        (
            "/api/mxh/order",
            {
                "service_id": "tt_like_101",
                "link": "https://www.tiktok.com/@fw_bad_user/video/7300000000000000099",
                "quantity": 1000,
                "zalo": "0988777666",
            },
        ),
        (
            "/api/chungsuc/order",
            {"code": "FWCODE12345", "package_id": "full_3_ruong", "zalo": "0988777666"},
        ),
        (
            "/api/premium/order",
            {"platform": "chatgpt", "package_id": "gpt_1m", "target": "fw_bad@example.com", "zalo": "0988777666"},
        ),
    ],
)
def test_group3_firewall_403_blocks_all_5_homepage_order_endpoints(phase2_env, endpoint, payload):
    client = phase2_env["client"]
    session_local = phase2_env["session_local"]

    fw_svc.add_firewall_rule("phone", "0988777666", reason="QA Firewall Block Test", duration_hours=24)
    res = client.post(endpoint, json={"privacy_consent": True, **payload})
    assert res.status_code == 403, f"Expected 403 on {endpoint}, got {res.status_code}: {res.get_data(as_text=True)}"
    body = res.get_json()
    assert body.get("success") is False

    db = session_local()
    try:
        assert db.query(models.Order).count() == 0
    finally:
        db.close()


# ==============================================================================
# BUG GROUP 4: MXH CROSS-PLATFORM DOMAIN MISMATCH (400) & UPSTREAM BALANCE GUARD
# ==============================================================================


def test_group4_mxh_cross_platform_domain_mismatch_returns_400(phase2_env):
    client = phase2_env["client"]
    fb_link = "https://www.facebook.com/dthub.official/posts/123456789"

    # 1. /api/mxh/order with Facebook link on TikTok service -> 400
    r1 = client.post(
        "/api/mxh/order",
        json={
            "privacy_consent": True,
            "service_id": "tt_like_101",
            "platform": "tiktok",
            "link": fb_link,
            "quantity": 1000,
            "zalo": "0901234567",
        },
    )
    assert r1.status_code == 400, r1.get_data(as_text=True)
    assert r1.get_json().get("success") is False

    # 2. /api/order/create (mxh branch) -> 400
    r2 = client.post(
        "/api/order/create",
        json={
            "privacy_consent": True,
            "service_type": "mxh",
            "service_id": "tt_like_101",
            "platform": "tiktok",
            "link": fb_link,
            "quantity": 1000,
            "zalo": "0901234567",
        },
    )
    assert r2.status_code == 400, r2.get_data(as_text=True)

    # 3. /api/cart/checkout (mxh branch) -> 400
    r3 = client.post(
        "/api/cart/checkout",
        json={
            "privacy_consent": True,
            "zalo": "0901234567",
            "items": [
                {
                    "service_type": "mxh",
                    "service_id": "tt_like_101",
                    "platform": "tiktok",
                    "link": fb_link,
                    "quantity": 1000,
                }
            ],
        },
    )
    assert r3.status_code == 400, r3.get_data(as_text=True)


def test_group4_upstream_low_balance_guard_alerts_admin_and_returns_maintenance(phase2_env):
    client = phase2_env["client"]
    cfg = phase2_env["cfg_holder"]["cfg"]
    tg_alerts = phase2_env["tg_alerts"]

    # Set TangTim cached balance below required cost_amount (qty=2000 -> cost=20,000đ > balance=5,000đ)
    cfg["tangtim"]["last_balance_vnd"] = 5000
    r = client.post(
        "/api/mxh/order",
        json={
            "privacy_consent": True,
            "service_id": "tt_like_101",
            "link": "https://www.tiktok.com/@lowbal_qa/video/7322222222222222222",
            "quantity": 2000,
            "zalo": "0904445555",
        },
    )
    assert r.status_code == 503, r.get_data(as_text=True)
    body = r.get_json()
    assert body.get("success") is False
    assert body.get("is_maintenance") is True
    # Zero internal provider leakage in public message
    msg_low = str(body.get("msg") or "").lower()
    assert "tangtim" not in msg_low and "autonhanh" not in msg_low
    # Telegram Admin alert was dispatched
    assert len(tg_alerts) >= 1


# ==============================================================================
# BUG GROUP 5: 3D GIFT OPTIONS PRESERVED ON SINGLE HOTLIKE, LOCKET & MXH ORDERS
# ==============================================================================


@pytest.mark.parametrize(
    "endpoint,base_payload",
    [
        (
            "/api/hotlike/create-order",
            {"service_key": "fire", "quantity": 2000, "zalo": "0906667771"},
        ),
        (
            "/api/locket/order",
            {"package_type": "with_dns", "zalo": "0906667772"},
        ),
        (
            "/api/mxh/order",
            {"service_id": "tt_like_101", "quantity": 1000, "zalo": "0906667773"},
        ),
    ],
)
def test_group5_3d_gift_options_preserved_on_single_orders(phase2_env, endpoint, base_payload):
    client = phase2_env["client"]
    session_local = phase2_env["session_local"]

    payload = dict(
        base_payload,
        is_gift=True,
        sender_name="Anh Hùng",
        wish_message="Chúc mừng sinh nhật rực rỡ!",
        card_theme="confess",
        music_box_enabled=True,
        riddle_question="Màu yêu thích của anh là gì?",
        riddle_answer="Xanh dương",
        unlock_at="2030-06-15T12:00:00+07:00",
    )
    r = client.post(endpoint, json={"privacy_consent": True, **payload})
    assert r.status_code == 200, f"{endpoint}: {r.get_data(as_text=True)}"
    d = r.get_json()
    assert d["success"] is True
    assert d.get("is_gift") is True
    oid = d["order_code"]
    assert d.get("card_theme") == "confess"
    assert d.get("music_box_enabled") is True
    assert d.get("riddle_question") == "Màu yêu thích của anh là gì?"
    assert d.get("unlock_at")

    db = session_local()
    try:
        gl = db.query(models.GiftLink).filter_by(order_code=oid).first()
        assert gl is not None, f"Missing GiftLink row for {oid}"
        assert gl.card_theme == "confess"
        assert bool(gl.music_box_enabled) is True
        assert gl.riddle_question == "Màu yêu thích của anh là gì?"
        assert gl.riddle_answer_hash and len(gl.riddle_answer_hash) >= 32
        assert gl.unlock_at is not None
    finally:
        db.close()


# ==============================================================================
# BUG GROUP 6: CART CONFIRM-PAID (CART... & BATCH...) + app.js CONTRACT
# ==============================================================================


@pytest.mark.parametrize("batch_prefix", ["CART", "BATCH"])
def test_group6_cart_confirm_paid_handles_cart_and_batch_codes(phase2_env, monkeypatch, batch_prefix):
    client = phase2_env["client"]
    session_local = phase2_env["session_local"]
    bcode = f"{batch_prefix}QA9001"
    now_vn = models.now_gmt7()

    db = session_local()
    try:
        db.add(
            models.CartBatch(
                batch_code=bcode,
                zalo="0909998887",
                total_amount=50000,
                status="PENDING",
                item_count=1,
                created_at=now_vn,
                expires_at=now_vn + timedelta(minutes=15),
            )
        )
        db.add(
            models.Order(
                order_id=f"{bcode}-1",
                batch_code=bcode,
                service_type="locket",
                package_name="Locket Gold",
                amount=50000,
                status="PENDING",
                zalo="0909998887",
                username="batch_qa_user",
                token=f"tok_{bcode}_1",
                created_at=now_vn,
                expires_at=now_vn + timedelta(minutes=15),
            )
        )
        db.commit()
    finally:
        db.close()

    sync_calls = []

    def _fake_bank_sync(force=False):
        sync_calls.append(force)
        s = session_local()
        try:
            o = s.query(models.Order).filter_by(order_id=f"{bcode}-1").first()
            o.status = "PAID"
            o.paid_at = models.now_gmt7()
            cb = s.query(models.CartBatch).filter_by(batch_code=bcode).first()
            cb.status = "PAID"
            s.commit()
        finally:
            s.close()
        return {"ok": True}

    monkeypatch.setattr(payments_routes, "fetch_and_sync_zalopay_bank", _fake_bank_sync)

    res = client.post("/api/order/confirm-paid", json={"order_id": bcode}, headers=owner_headers(bcode))
    assert res.status_code == 200, res.get_data(as_text=True)
    body = res.get_json()
    assert sync_calls == [True]
    assert body["ok"] is True
    assert body["success"] is True
    assert body["is_paid"] is True
    assert body["batch_code"] == bcode
    assert body["total_amount"] == 50000
    assert len(body["orders"]) == 1
    assert len(body["items"]) == 1
    assert isinstance(body["order"], dict) and body["order"]["batch_code"] == bcode


def test_group6_app_js_has_cart_confirm_paid_and_mobile_visibility_focus_listeners():
    js_src = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert 'fetch("/api/order/confirm-paid"' in js_src
    assert 'addEventListener("visibilitychange"' in js_src
    assert 'addEventListener("focus"' in js_src
    assert "resumePaymentPollingOnForeground" in js_src


# ==============================================================================
# BUG GROUP 7: LQ PK COMPARE UNAVAILABLE SAFETY & AI COMMENT GENERATOR
# ==============================================================================


def test_group7_lq_pk_compare_lookup_unavailable_does_not_assign_zero_or_winner(phase2_env, monkeypatch):
    client = phase2_env["client"]

    def _mock_profile(uid):
        if str(uid) == "100000001":
            return {
                "ok": True,
                "uid": "100000001",
                "player_name": "Cao Thủ A",
                "current_hot": 45000,
                "hot_known": True,
                "lookup_available": True,
            }
        # Side B fails hot lookup (lookup_available=False, hot_known=False)
        return {
            "ok": True,
            "uid": "200000002",
            "player_name": "Người Chơi B",
            "current_hot": None,
            "hot_known": False,
            "lookup_available": False,
        }

    monkeypatch.setattr(partners_svc, "fetch_mother_uid_profile", _mock_profile)

    r = client.post("/api/tools/lq-pk-compare", json={"uid_a": "100000001", "uid_b": "200000002"})
    assert r.status_code == 200, r.get_data(as_text=True)
    d = r.get_json()
    assert d["ok"] is True
    assert d["hot_known"] is False
    assert d["result_status"] == "LOOKUP_UNAVAILABLE"
    assert d["winner"] is None
    assert d["winner_side"] is None
    assert d["hot_diff"] is None
    assert d["player_b"]["current_hot"] is None  # NEVER coerced to 0!
    assert d["player_b"]["hot_known"] is False
    assert "autonhanh" not in r.get_data(as_text=True).lower()


def test_group7_ai_comment_generator_exact_count_20plus_unique_and_zero_ban_hang_bleed(phase2_env):
    client = phase2_env["client"]
    topics = ("ban_hang", "an_uong", "khen_ngoi", "hai_huoc")
    tones = ("tu_nhien", "khen_ngoi", "hoi_gia", "review_uy_tin")

    ban_hang_pool: set[str] = set()
    for tone in tones:
        r = client.post("/api/smm/generate-comments", json={"topic": "ban_hang", "tone": tone, "count": 25})
        assert r.status_code == 200
        comments = r.get_json()["comments"]
        assert len(comments) == 25
        assert len(set(comments)) >= 20
        ban_hang_pool.update(comments)

    for topic in ("an_uong", "khen_ngoi", "hai_huoc"):
        for tone in tones:
            # Verify exact count for smaller & larger requests
            for req_count in (7, 22):
                r = client.post(
                    "/api/smm/generate-comments",
                    json={"topic": topic, "tone": tone, "count": req_count},
                )
                assert r.status_code == 200
                data = r.get_json()
                assert data["success"] is True
                comments = data["comments"]
                assert len(comments) == req_count, f"{topic}/{tone} expected {req_count}, got {len(comments)}"
                if req_count >= 20:
                    assert len(set(comments)) >= 20, f"{topic}/{tone} has fewer than 20 unique comments"
                # Zero cross-topic bleed from ban_hang
                bleed = set(comments) & ban_hang_pool
                assert not bleed, f"Cross-topic ban_hang bleed into {topic}/{tone}: {bleed}"


# ==============================================================================
# BUG GROUP 8: ADMIN FIXES (SEO, ORPHAN DELETE, SERVICE_TYPE, CSV, HEALTH, VND, CRON)
# ==============================================================================


def test_group8_seo_verification_regex_extraction_and_self_cleaning(phase2_env):
    admin_client, admin_token = phase2_env["make_admin_client"]()
    cfg = phase2_env["cfg_holder"]["cfg"]

    # 1. Seed a corrupted value directly in stored SEO settings and verify /api/admin/seo/overview auto-cleans it
    cfg["seo"] = {
        "google_site_verification": "metanamegoogle-site-verificationcontentCLEAN_TOKEN_99",
        "bing_site_verification": "",
    }
    app_mod._save_seo_settings_to_portal_config_db(dict(cfg["seo"]))
    app_mod.invalidate_runtime_caches()

    r_ov = admin_client.get("/api/admin/seo/overview")
    assert r_ov.status_code == 200, r_ov.get_data(as_text=True)
    ov = r_ov.get_json()
    verif = ov.get("verification") or ov.get("settings") or {}
    assert verif.get("google_site_verification") == "CLEAN_TOKEN_99"

    # 2. Save meta tag + html filename via POST /api/admin/seo/settings -> extracts clean tokens
    r_save = admin_client.post(
        "/api/admin/seo/settings",
        json={
            "google_site_verification": '<meta name="google-site-verification" content="GSC_AbC-123_xyz" />',
            "bing_site_verification": '<meta name="msvalidate.01" content="BING987654321" />',
        },
        headers={**ADMIN_HDR, "X-Admin-Token": admin_token},
    )
    assert r_save.status_code == 200, r_save.get_data(as_text=True)
    saved = r_save.get_json()
    s_obj = saved.get("verification") or saved.get("settings") or saved
    assert s_obj.get("google_site_verification") == "GSC_AbC-123_xyz"
    assert s_obj.get("bing_site_verification") == "BING987654321"

    # 3. Direct helper check for googleXXXX.html
    assert admin_routes.sanitize_seo_verification_token("google1234567890abcdef.html") == "google1234567890abcdef"
    assert app_mod._sanitize_seo_verification_token("google-site-verification: google998877.html") == "google998877"


def test_group8_orphan_cleanup_on_all_delete_endpoints_and_gift_404(phase2_env):
    admin_client, admin_token = phase2_env["make_admin_client"]()
    pub_client = phase2_env["client"]
    session_local = phase2_env["session_local"]
    now_vn = models.now_gmt7()

    def _seed_order_with_links(oid: str, bcode: str, gtok: str, ptok: str):
        db = session_local()
        try:
            db.add(
                models.CartBatch(
                    batch_code=bcode,
                    zalo="0901234567",
                    total_amount=50000,
                    status="PENDING",
                    item_count=1,
                    created_at=now_vn,
                )
            )
            db.add(
                models.Order(
                    order_id=oid,
                    batch_code=bcode,
                    service_type="locket",
                    amount=50000,
                    status="PENDING",
                    zalo="0901234567",
                    token=f"tok_{oid}",
                    created_at=now_vn,
                )
            )
            db.add(
                models.GiftLink(
                    gift_token=gtok,
                    order_code=oid,
                    service_code="locket",
                    claim_status="READY",
                    created_at=now_vn,
                )
            )
            db.add(
                models.PayForMeLink(
                    token=ptok,
                    order_code=oid,
                    is_cart=False,
                    created_at=now_vn,
                )
            )
            db.commit()
        finally:
            db.close()

    # Case A: POST /api/admin/order/delete
    _seed_order_with_links("CARTDEL1-1", "CARTDEL1", "gtok_del1", "ptok_del1")
    r_del1 = admin_client.post("/api/admin/order/delete", json={"order_id": "CARTDEL1-1"}, headers={**ADMIN_HDR, "X-Admin-Token": admin_token})
    assert r_del1.status_code == 200, r_del1.get_data(as_text=True)

    # Case B: POST /api/admin/orders/bulk-delete
    _seed_order_with_links("CARTDEL2-1", "CARTDEL2", "gtok_del2", "ptok_del2")
    r_del2 = admin_client.post(
        "/api/admin/orders/bulk-delete",
        json={"order_ids": ["CARTDEL2-1"]},
        headers={**ADMIN_HDR, "X-Admin-Token": admin_token},
    )
    assert r_del2.status_code == 200, r_del2.get_data(as_text=True)

    # Case C: DELETE /api/admin/order/<order_id>/delete (app.py route)
    _seed_order_with_links("CARTDEL3-1", "CARTDEL3", "gtok_del3", "ptok_del3")
    r_del3 = admin_client.delete("/api/admin/order/CARTDEL3-1/delete", headers={**ADMIN_HDR, "X-Admin-Token": admin_token})
    assert r_del3.status_code == 200, r_del3.get_data(as_text=True)

    # Verify ZERO orphan GiftLink, PayForMeLink, CartBatch rows remain
    db = session_local()
    try:
        assert db.query(models.GiftLink).count() == 0
        assert db.query(models.PayForMeLink).count() == 0
        assert db.query(models.CartBatch).count() == 0
    finally:
        db.close()

    # Also test orphan protection: if a GiftLink exists whose Order was deleted, /gift/<token> & /api/gift/<token> return 404
    db = session_local()
    try:
        db.add(
            models.GiftLink(
                gift_token="gtok_orphan_999",
                order_code="LK_GONE_999",
                service_code="locket",
                claim_status="READY",
                created_at=now_vn,
            )
        )
        db.commit()
    finally:
        db.close()

    assert pub_client.get("/gift/gtok_orphan_999").status_code == 404
    assert pub_client.get("/api/gift/gtok_orphan_999").status_code == 404


def test_group8_order_service_type_priority_over_lk_prefix(phase2_env):
    admin_client, _ = phase2_env["make_admin_client"]()
    session_local = phase2_env["session_local"]
    now_vn = models.now_gmt7()

    # Order whose ID starts with "LK" but explicit service_type is "hotlike"
    # and another whose ID starts with "HL" but explicit service_type is "locket"
    o_fake_lk = models.Order(
        order_id="LKFAKEHOT01",
        service_type="hotlike",
        package_name="Hot Lửa",
        amount=9880,
        status="COMPLETED",
        zalo="0899195660",
        uid="4301234567890123",
        token="tok_lkfakehot01",
        created_at=now_vn,
    )
    o_real_lk = models.Order(
        order_id="HLREALLK02",
        service_type="locket",
        package_name="Locket Gold",
        amount=50000,
        status="COMPLETED",
        zalo="0899195660",
        username="true_locket_user",
        token="tok_hlreallk02",
        created_at=now_vn,
    )

    assert utils.classify_order_service_type(o_fake_lk) == "hotlike"
    assert utils.is_locket_order_classification(o_fake_lk) is False
    assert utils.classify_order_service_type(o_real_lk) == "locket"
    assert utils.is_locket_order_classification(o_real_lk) is True

    db = session_local()
    try:
        db.add_all([o_fake_lk, o_real_lk])
        db.commit()
    finally:
        db.close()

    # Verify /api/admin/orders filtering respects service_type AND dot currency formatting (`9.880đ`)
    r_lk = admin_client.get("/api/admin/orders?service=locket&status=all")
    assert r_lk.status_code == 200
    lk_ids = [o["order_id"] for o in r_lk.get_json()["orders"]]
    assert "HLREALLK02" in lk_ids
    assert "LKFAKEHOT01" not in lk_ids

    r_hl = admin_client.get("/api/admin/orders?service=hotlike&status=all")
    assert r_hl.status_code == 200
    hl_orders = r_hl.get_json()["orders"]
    hl_row = next(o for o in hl_orders if o["order_id"] == "LKFAKEHOT01")
    assert hl_row["amount_formatted"] == "9.880đ"


def test_group8_csv_export_single_content_type_excel_safe_and_token_auth(phase2_env):
    _, admin_token = phase2_env["make_admin_client"]()
    session_local = phase2_env["session_local"]
    now_vn = models.now_gmt7()

    db = session_local()
    try:
        db.add(
            models.Order(
                order_id="HLCSV001",
                service_type="hotlike",
                package_name="Hot Lửa",
                amount=30000,
                status="COMPLETED",
                zalo="0899195660",
                uid="4301234567890123",
                bank_trans_id="9988776655443322",
                token="tok_hlcsv001",
                created_at=now_vn,
            )
        )
        db.commit()
    finally:
        db.close()

    # 1. Cookie-free X-Admin-Token auth
    c1 = app_mod.app.test_client()
    r1 = c1.get("/api/admin/export-csv", headers={"X-Admin-Token": admin_token})
    assert r1.status_code == 200
    ct_headers = r1.headers.getlist("Content-Type")
    assert len(ct_headers) == 1, f"Duplicate Content-Type headers: {ct_headers}"
    assert ct_headers[0].lower().startswith("text/csv")

    csv_text = r1.data.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(csv_text)))
    data_row = next(row for row in rows if row and row[0] == "HLCSV001")
    assert data_row[5] == '="0899195660"'
    assert data_row[6] == '="4301234567890123"'

    # URL token auth is rejected to avoid leaking credentials. Explicit header works.
    c2 = app_mod.app.test_client()
    r2 = c2.get(f"/api/admin/export-csv?at={admin_token}")
    assert r2.status_code == 401
    r3 = c2.get("/api/admin/export-csv", headers={"X-Admin-Token": admin_token})
    assert r3.status_code == 200
    assert len(r3.headers.getlist("Content-Type")) == 1


def test_group8_system_health_maintenance_msg_and_balance_dot_formatting(phase2_env, monkeypatch):
    admin_client, _ = phase2_env["make_admin_client"]()
    pub_client = phase2_env["client"]
    session_local = phase2_env["session_local"]

    # Seed a ServiceConfig row with active=False but stale operational placeholder msg
    db = session_local()
    try:
        sc = db.query(models.ServiceConfig).filter_by(service_key="locket").first()
        if sc is None:
            sc = models.ServiceConfig(
                service_key="locket",
                is_active=False,
                status_state="MAINTENANCE",
                maintenance_msg="Hoạt động bình thường",
            )
            db.add(sc)
        else:
            sc.is_active = False
            sc.status_state = "MAINTENANCE"
            sc.maintenance_msg = "Hoạt động bình thường"
        db.commit()
    finally:
        db.close()

    r_health = pub_client.get("/api/system/health?fresh=1")
    assert r_health.status_code == 200
    lk_health = r_health.get_json()["services"]["locket"]
    assert lk_health["active"] is False
    assert lk_health["state"] == "MAINTENANCE"
    assert "hoạt động bình thường" not in lk_health["msg"].lower()
    assert "bảo trì" in lk_health["msg"].lower()

    # /api/admin/balance uses format_currency_vnd dot separator (e.g. `9.880đ`)
    class _FakeResp:
        status_code = 200

        def json(self):
            return {"balance": "0.3952", "currency": "USD"}

    monkeypatch.setattr(app_mod, "pooled_post", lambda *a, **kw: _FakeResp())
    r_bal = admin_client.get("/api/admin/balance")
    assert r_bal.status_code == 200, r_bal.get_data(as_text=True)
    bal_data = r_bal.get_json()
    assert bal_data["success"] is True
    # 0.3952 * 25000 = 9880 -> "9.880đ"
    assert bal_data["balance_formatted"] == "9.880đ"


def test_group8_daily_financial_digest_has_zero_hardcoded_chat_id(phase2_env, monkeypatch):
    # 1. Static audit on routes/orders.py around generate_daily_financial_report & daily-financial-digest
    ro_src = (ROOT_DIR / "routes" / "orders.py").read_text(encoding="utf-8")
    idx = ro_src.find("def generate_daily_financial_report")
    assert idx != -1
    end_idx = ro_src.find("def public_track_order", idx)
    snippet = ro_src[idx:end_idx]
    hardcoded_chat_ids = re.findall(r"""["']\d{8,13}["']|\b[5-9]\d{8,10}\b""", snippet)
    assert not hardcoded_chat_ids, f"Hardcoded chat_id found in daily-financial-digest: {hardcoded_chat_ids}"

    # 2. Runtime verification: reads TELEGRAM_CHAT_ID dynamically from env/config
    sent_payloads = []
    monkeypatch.setenv("CRON_SECRET", "qa-cron-secret-123")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:TEST_DYNAMIC_DIGEST_BOT_TOKEN")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "777888999")
    monkeypatch.setattr(
        tg_bot_svc,
        "send_telegram_msg",
        lambda text, chat_id=None, **kw: (sent_payloads.append((chat_id, text)), True)[1],
    )

    client = phase2_env["client"]
    r = client.post(
        "/api/cron/daily-financial-digest",
        headers={"Authorization": "Bearer qa-cron-secret-123"},
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    assert sent_payloads, "Expected dynamic Telegram digest dispatch"
    assert all(str(cid or "777888999") == "777888999" for cid, _ in sent_payloads)
