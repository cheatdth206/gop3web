# -*- coding: utf-8 -*-
"""
Phase 4 Verification Suite: UX Polish, Catalog SSOT, Growth Rewards & 24/7 Assistant
Covers:
  1. Single Source of Truth (`services/catalog_registry.py`):
     - >= 12 tools (12 core + /kiem-tra-shadowban-tiktok + /tinh-thu-nhap-kenh + 2 SEO tools = 16)
     - Synced to /, /blog (zero "6 Công Cụ" in HTML/schema/llms.txt), /llms.txt, /status, /sitemap.xml
     - Toggling `chungsuc` and `premium` off/on hides/shows consistently across /, /status, /api/system/status, /blog
  2. Verified Reviews + 3%-5% (2,000d - 10,000d) RefundVoucher + Community Badges:
     - `POST /api/public/verified-reviews` & `POST /api/public/reviews` on COMPLETED order
     - Strictly 100% idempotent voucher issuance (`issue_review_reward_voucher`)
     - `/danh-gia?order=<id>` pre-fill & community badges (Người tiên phong, Chuyên gia đánh giá, Đại sứ giới thiệu)
     - `start_count` snapshot & `review_url` on COMPLETED orders (`/api/order/create`, status, lookup, `/track/<id>`)
  3. MaintenanceAlert & Auto Reopen Notification:
     - `POST /api/public/maintenance-alert` -> `maintenance_alerts` PENDING + idempotency
     - Admin turning off maintenance triggers `notify_maintenance_reopen_for_service` via mocked Customer Bot -> NOTIFIED
  4. 24/7 Service Assistant & Notifications:
     - `POST /api/public/assistant`, `GET /api/public/assistant/faq`, `GET /api/public/notifications`
     - Live DB/config pricing, Locket guide, warranty policy, safe order lookup
     - ZERO leaks of full Zalo phone, internal partners (`autonhanh`/`tangtim`/`tikwm`/`thueapibank`), tokens, or cost
     - `can_escalate_ticket: True`
  5. HTTP 200 & Static Safety:
     - `/kiem-tra-shadowban-tiktok` + `POST /api/tools/shadowban-check` (1K Shop & 10K Creator milestones)
     - `/tinh-thu-nhap-kenh` + `POST /api/tools/channel-income`
     - 5 `/dich-vu/<slug>` landing pages + 404 unknown slug + Service & FAQPage JSON-LD
     - `/static/sw.js` (`Service-Worker-Allowed: /`, bypass `/admin`, `/api`, `/pay`, `/gift`)
     - Zero `tg://` in public HTML responses
"""

from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
import re
import time
import xml.etree.ElementTree as ET

import pytest
from admin_helpers import seed_admin_session
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

import app as app_mod
import config_manager as cfg_mod
import models
import routes.admin as admin_routes
import routes.orders as orders_routes
import routes.seo as seo_routes
import services.anti_abuse as anti_abuse_svc
import services.catalog_registry as catalog_registry
import services.growth_rewards as growth_rewards
import services.telegram_customer_service as cust_bot_svc
from utils import now_gmt7


ROOT_DIR = Path(__file__).resolve().parent.parent


def _build_seed_config() -> dict:
    return {
        "payment": {
            "bank_id": "970454",
            "bank_name": "BVBank",
            "account_number": "99998888",
            "account_name": "DTH SHOP",
            "thueapibank": {"enabled": True},
        },
        "services_enabled": {
            "hotlike": True,
            "chungsuc": True,
            "locket": True,
            "mxh": True,
            "premium": True,
            "top": True,
        },
        "hotlike_services": {
            "balance_alert_threshold": 2000,
            "fire": {
                "enabled": True,
                "name": "Tăng Hot Lửa Liên Quân",
                "min_quantity": 2000,
                "mother_price_per_thousand": 1000,
                "markup_percent": 100,
                "sale_price_per_thousand": 2000,
            },
            "moment": {
                "enabled": True,
                "name": "Tăng Tim Khoảnh Khắc",
                "min_quantity": 1000,
                "mother_price_per_thousand": 800,
                "markup_percent": 100,
                "sale_price_per_thousand": 2000,
            },
        },
        "chungsuc_packages": {
            "full_3_ruong": {"name": "Full 3 Rương SSS", "price": 20000, "turns": 342},
        },
        "packages": {
            "full_3_ruong": {"name": "Full 3 Rương SSS", "price": 20000, "turns": 342},
        },
        "locket_packages": {
            "no_dns": {"name": "Locket Gold Cơ Bản", "price": 15000},
            "with_dns": {"name": "Locket Gold Vĩnh Viễn (Kèm DNS)", "price": 35000},
        },
        "locket_price": 35000,
        "services": [
            {
                "service_id": "tt_view_101",
                "name": "[autonhanh] Tăng View TikTok Siêu Tốc | Bảo Hành 30 ngày",
                "platform": "tiktok",
                "category": "TikTok View",
                "min": 1000,
                "max": 500000,
                "price_per_unit": 15.0,
                "rate": 15000.0,
                "enabled": True,
                "active": True,
                "is_active": True,
                "is_maintenance": False,
            },
            {
                "service_id": "fb_like_202",
                "name": "Tăng Like Facebook Bài Viết Giá Rẻ",
                "platform": "facebook",
                "category": "Facebook Like",
                "min": 100,
                "max": 100000,
                "price_per_unit": 25.0,
                "rate": 25000.0,
                "enabled": True,
                "active": True,
                "is_active": True,
                "is_maintenance": False,
            },
        ],
        "premium_services": {
            "chatgpt": {
                "name": "ChatGPT Plus",
                "active": True,
                "packages": {
                    "1m": {"id": "1m", "name": "1 Tháng", "price": 69000},
                },
            }
        },
        "sale_campaign": {
            "enabled": False,
            "discount_percent": 0,
        },
    }


def _extract_json_ld_blocks(html_text: str) -> list[dict]:
    blocks: list[dict] = []
    for raw in re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html_text or "",
        flags=re.IGNORECASE | re.DOTALL,
    ):
        cleaned = raw.strip()
        if not cleaned:
            continue
        parsed = json.loads(cleaned)
        if isinstance(parsed, list):
            blocks.extend(item for item in parsed if isinstance(item, dict))
        elif isinstance(parsed, dict):
            graph = parsed.get("@graph")
            if isinstance(graph, list):
                blocks.extend(item for item in graph if isinstance(item, dict))
            else:
                blocks.append(parsed)
    return blocks


def _login_admin(client) -> None:
    seed_admin_session(client)


@pytest.fixture()
def qa_env(tmp_path, monkeypatch):
    """Isolated SQLite temp DB + in-memory config sandbox (zero writes to repo DB/config)."""
    db_file = tmp_path / "test_ux_polish_growth.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _pragmas(conn, _rec):
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=10000")
        cur.close()

    sess_local = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=eng))
    monkeypatch.setattr(models, "engine", eng)
    monkeypatch.setattr(models, "SessionLocal", sess_local)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))

    models.Base.metadata.create_all(bind=eng)

    cfg_holder = {"data": _build_seed_config()}

    def _load_cfg():
        return app_mod._apply_config_defaults(deepcopy(cfg_holder["data"]))

    def _save_cfg(new_cfg, sync_github=True):  # noqa: ARG001
        if isinstance(new_cfg, dict):
            cfg_holder["data"] = deepcopy(new_cfg)
        app_mod.invalidate_runtime_caches()
        return True

    monkeypatch.setattr(app_mod, "load_config", _load_cfg)
    monkeypatch.setattr(app_mod, "save_config", _save_cfg)
    monkeypatch.setattr(cfg_mod, "load_config", _load_cfg)
    monkeypatch.setattr(cfg_mod, "save_config", _save_cfg)
    monkeypatch.setattr(cfg_mod.config_manager, "load", _load_cfg)
    monkeypatch.setattr(cfg_mod.config_manager, "load_config", _load_cfg)
    monkeypatch.setattr(cfg_mod.config_manager, "get_data", _load_cfg)
    monkeypatch.setattr(cfg_mod.config_manager, "save", lambda sync_github=False: True)
    monkeypatch.setattr(cfg_mod.config_manager, "save_config", _save_cfg)
    monkeypatch.setattr(admin_routes, "_load_admin_cfg", _load_cfg)
    monkeypatch.setattr(admin_routes, "_save_admin_cfg", lambda c: _save_cfg(c))
    monkeypatch.setattr(orders_routes, "_load_live_checkout_config", _load_cfg)

    # Zero outbound HTTP in status/orders helpers
    monkeypatch.setattr(
        app_mod,
        "_get_public_hotlike_service_status",
        lambda force_refresh=False, allow_remote=False: {
            "service_code": "FOLLOWHOT",
            "is_maintenance": False,
            "reason": "",
        },
    )
    monkeypatch.setattr(
        orders_routes,
        "get_autonanh_service_status",
        lambda code="FOLLOWHOT", force_refresh=False: {
            "service_code": code,
            "is_maintenance": False,
            "reason": "",
        },
    )
    monkeypatch.setattr(orders_routes, "check_upstream_balance_guard", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(
        orders_routes,
        "create_zalopay_qr",
        lambda amount, order_id: {
            "qr_url": f"https://img.vietqr.io/image/970454-99998888-compact2.png?amount={amount}&addInfo={order_id}",
            "bank_name": "BVBank",
            "bank_number": "99998888",
            "bank_holder_name": "DTH SHOP",
        },
    )
    monkeypatch.setattr(orders_routes, "fetch_and_sync_zalopay_bank", lambda force=False: None)
    monkeypatch.setattr(orders_routes, "notify_new_order", lambda *a, **kw: True)
    monkeypatch.setattr(app_mod, "get_deleted_order_ids", lambda: set())

    app_mod.invalidate_runtime_caches()
    seo_routes.reset_seo_tools_rate_limits()
    anti_abuse_svc.reset_anti_abuse_state()

    app_mod.app.config["TESTING"] = True
    client = app_mod.app.test_client()
    try:
        yield {
            "client": client,
            "session_factory": sess_local,
            "cfg_holder": cfg_holder,
            "tmp_path": tmp_path,
        }
    finally:
        app_mod.invalidate_runtime_caches()
        seo_routes.reset_seo_tools_rate_limits()
        anti_abuse_svc.reset_anti_abuse_state()
        sess_local.remove()
        eng.dispose()


# ==============================================================================
# 1. SINGLE SOURCE OF TRUTH (catalog_registry -> /, /blog, /status, /sitemap.xml)
# ==============================================================================


def test_ssot_catalog_registry_syncs_across_home_blog_status_llms_and_sitemap(qa_env):
    client = qa_env["client"]

    tools = catalog_registry.get_free_tools_catalog(active_only=True)
    core_tools = catalog_registry.get_free_tools_catalog(active_only=True, core_only=True)
    studio_tools = catalog_registry.get_free_tools_catalog(active_only=True, studio_only=True)
    total_count = catalog_registry.get_free_tools_count(active_only=True)

    assert len(tools) >= 12
    assert len(core_tools) == 12
    assert total_count == len(tools) >= 14
    tool_urls = {t["url"] for t in tools}
    assert "/kiem-tra-shadowban-tiktok" in tool_urls
    assert "/tinh-thu-nhap-kenh" in tool_urls
    assert {t["url"] for t in studio_tools} >= {"/kiem-tra-shadowban-tiktok", "/tinh-thu-nhap-kenh"}

    # 1. Homepage /
    r_home = client.get("/")
    assert r_home.status_code == 200
    home_html = r_home.get_data(as_text=True)
    studio_count = len(studio_tools)
    assert studio_count == 17  # current catalog includes the UID and public-link tools
    assert 'id="toolsStudioTabs"' in home_html
    assert f'data-tools-count="{total_count}"' in home_html
    assert f"Free Tools ({total_count})" in home_html
    assert "/kiem-tra-shadowban-tiktok" in home_html
    assert "/tinh-thu-nhap-kenh" in home_html
    assert "tg://" not in home_html.lower()

    # 2. /blog (ZERO "6 Công Cụ" in HTML or JSON-LD schema)
    r_blog = client.get("/blog")
    assert r_blog.status_code == 200
    blog_html = r_blog.get_data(as_text=True)
    assert not re.search(r"(?<!\d)6\s+công\s+cụ", blog_html, flags=re.IGNORECASE), "Found stale '6 Công Cụ' on /blog"
    assert f"{total_count} Công Cụ Miễn Phí" in blog_html
    assert "/kiem-tra-shadowban-tiktok" in blog_html
    assert "/tinh-thu-nhap-kenh" in blog_html
    blog_schemas = _extract_json_ld_blocks(blog_html)
    assert blog_schemas
    for blk in blog_schemas:
        assert not re.search(r"(?<!\d)6\s+công\s+cụ", json.dumps(blk, ensure_ascii=False), flags=re.IGNORECASE)

    # 3. /llms.txt (ZERO "6 Công Cụ")
    r_llms = client.get("/llms.txt")
    assert r_llms.status_code == 200
    llms_txt = r_llms.get_data(as_text=True)
    assert not re.search(r"(?<!\d)6\s+công\s+cụ", llms_txt, flags=re.IGNORECASE), "Found stale '6 Công Cụ' in /llms.txt"
    assert "/kiem-tra-shadowban-tiktok" in llms_txt
    assert "/tinh-thu-nhap-kenh" in llms_txt

    # 4. /status (unified SSOT total_count across /, /blog, /status)
    r_status = client.get("/status")
    assert r_status.status_code == 200
    status_html = r_status.get_data(as_text=True)
    assert f'id="statusFreeToolsCount">{total_count}<' in status_html

    # 5. /sitemap.xml
    r_map = client.get("/sitemap.xml")
    assert r_map.status_code == 200
    xml_txt = r_map.get_data(as_text=True)
    root = ET.fromstring(xml_txt)
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = {el.text for el in root.findall("sm:url/sm:loc", ns) if el.text}
    assert any(u.endswith("/kiem-tra-shadowban-tiktok") for u in locs)
    assert any(u.endswith("/tinh-thu-nhap-kenh") for u in locs)
    for slug in (
        "tang-view-tiktok",
        "tang-follow-tiktok",
        "locket-gold",
        "tang-hot-lien-quan",
        "tang-like-facebook",
    ):
        assert any(u.endswith(f"/dich-vu/{slug}") for u in locs), f"Missing /dich-vu/{slug} in sitemap.xml"


def test_ssot_toggling_chungsuc_and_premium_syncs_across_all_surfaces(qa_env):
    client = qa_env["client"]
    _login_admin(client)

    # Disable chungsuc & premium via admin API
    r_off = client.post(
        "/api/admin/services-toggle",
        json={"chungsuc": False, "premium": False},
    )
    assert r_off.status_code == 200
    assert r_off.get_json()["services_enabled"]["chungsuc"] is False
    assert r_off.get_json()["services_enabled"]["premium"] is False

    # 1. / hides tab-chungsuc and tab-premium
    home_off = client.get("/").get_data(as_text=True)
    assert 'id="tab-chungsuc"' not in home_off
    assert 'id="tab-premium"' not in home_off

    # 2. /api/system/status omits CHUNGSUC and sets premium=None
    r_sys_off = client.get("/api/system/status")
    assert r_sys_off.status_code == 200
    sys_off = r_sys_off.get_json()
    assert sys_off["services_enabled"]["chungsuc"] is False
    assert sys_off["services_enabled"]["premium"] is False
    assert sys_off["premium"] is None
    assert "CHUNGSUC" not in {s["code"] for s in sys_off["services"]}
    cat_map_off = {c["key"]: c for c in sys_off["services_catalog"]}
    assert cat_map_off["chungsuc"]["enabled"] is False
    assert cat_map_off["premium"]["enabled"] is False

    # 3. /status bootstrap reflects disabled flags
    status_off = client.get("/status").get_data(as_text=True)
    boot_match_off = re.search(
        r'<script id="statusBootstrapConfig" type="application/json">(.*?)</script>',
        status_off,
        flags=re.DOTALL,
    )
    assert boot_match_off
    boot_off = json.loads(boot_match_off.group(1))
    assert boot_off["services_enabled"]["chungsuc"] is False
    assert boot_off["services_enabled"]["premium"] is False

    # 4. /blog hides chungsuc & premium articles
    blog_off = client.get("/blog").get_data(as_text=True)
    assert "/chung-suc-lien-quan-ss-sss" not in blog_off
    assert "/tai-khoan-premium-netflix-spotify-canva" not in blog_off

    # Re-enable chungsuc & premium via admin API
    r_on = client.post(
        "/api/admin/services-toggle",
        json={"chungsuc": True, "premium": True},
    )
    assert r_on.status_code == 200
    assert r_on.get_json()["services_enabled"]["chungsuc"] is True
    assert r_on.get_json()["services_enabled"]["premium"] is True

    home_on = client.get("/").get_data(as_text=True)
    assert 'id="tab-chungsuc"' in home_on
    assert 'id="tab-premium"' in home_on

    r_sys_on = client.get("/api/system/status")
    assert r_sys_on.status_code == 200
    sys_on = r_sys_on.get_json()
    assert sys_on["services_enabled"]["chungsuc"] is True
    assert sys_on["services_enabled"]["premium"] is True
    assert isinstance(sys_on["premium"], dict) and sys_on["premium"]["code"] == "PREMIUM"
    assert "CHUNGSUC" in {s["code"] for s in sys_on["services"]}

    status_on = client.get("/status").get_data(as_text=True)
    boot_match_on = re.search(
        r'<script id="statusBootstrapConfig" type="application/json">(.*?)</script>',
        status_on,
        flags=re.DOTALL,
    )
    assert boot_match_on
    boot_on = json.loads(boot_match_on.group(1))
    assert boot_on["services_enabled"]["chungsuc"] is True
    assert boot_on["services_enabled"]["premium"] is True

    blog_on = client.get("/blog").get_data(as_text=True)
    assert "/chung-suc-lien-quan-ss-sss" in blog_on
    assert "/tai-khoan-premium-netflix-spotify-canva" in blog_on


# ==============================================================================
# 2. VERIFIED REVIEWS, REWARD VOUCHER (2k-10k IDEMPOTENT), BADGES & START_COUNT
# ==============================================================================


def test_verified_reviews_and_public_reviews_issue_idempotent_reward_voucher(qa_env):
    client = qa_env["client"]
    SessionLocal = qa_env["session_factory"]

    db = SessionLocal()
    try:
        db.add(models.Order(
            order_id="HLVOUCH01",
            service_type="hotlike",
            package_name="Tăng 5.000 Hot Lửa",
            amount=100000,  # 5% -> 5,000d
            status="COMPLETED",
            zalo="0912345678",
            token="tok_v1",
            created_at=now_gmt7() - timedelta(hours=2),
            completed_at=now_gmt7() - timedelta(hours=1),
        ))
        db.add(models.Order(
            order_id="TTLOW02",
            service_type="mxh",
            package_name="1.000 Tim TikTok",
            amount=10000,  # 5% = 500 -> clamped to 2,000d min
            status="COMPLETED",
            zalo="0988776655",
            token="tok_v2",
            created_at=now_gmt7() - timedelta(hours=2),
            completed_at=now_gmt7() - timedelta(hours=1),
        ))
        db.add(models.Order(
            order_id="PRHIGH03",
            service_type="premium",
            package_name="ChatGPT Plus 1 Năm",
            amount=500000,  # 5% = 25,000 -> clamped to 10,000d max
            status="COMPLETED",
            zalo="0977112233",
            token="tok_v3",
            created_at=now_gmt7() - timedelta(hours=2),
            completed_at=now_gmt7() - timedelta(hours=1),
        ))
        db.add(models.Order(
            order_id="TTPAID04",
            service_type="mxh",
            package_name="1.000 View TikTok",
            amount=50000,
            status="PAID",  # Not COMPLETED -> no reward voucher
            zalo="0966554433",
            token="tok_v4",
            created_at=now_gmt7() - timedelta(hours=1),
        ))
        db.commit()
    finally:
        db.close()

    # A. /api/public/verified-reviews on COMPLETED order -> 5,000d voucher
    r_ver = client.post(
        "/api/public/verified-reviews",
        json={
            "order_code": "HLVOUCH01",
            "zalo_last4": "5678",
            "rating": 5,
            "comment": "Tăng Hot Liên Quân cực nhanh, tự động hoàn toàn!",
        },
    )
    assert r_ver.status_code == 201
    d_ver = r_ver.get_json()
    assert d_ver["ok"] is True
    rv1 = d_ver["reward_voucher"]
    assert rv1 is not None
    assert rv1["code"].startswith("RVW")
    assert 2000 <= rv1["amount"] <= 10000
    assert rv1["amount"] == 5000
    assert rv1["pct"] == 5
    assert rv1["already_issued"] is False

    # Duplicate submit on /api/public/verified-reviews -> 409, still 1 voucher
    r_ver_dup = client.post(
        "/api/public/verified-reviews",
        json={
            "order_code": "HLVOUCH01",
            "zalo_last4": "5678",
            "rating": 5,
            "comment": "Gửi lại lần 2 để test trùng!",
        },
    )
    assert r_ver_dup.status_code == 409

    # Calling helper directly again -> 100% idempotent
    db = SessionLocal()
    try:
        ord1 = db.get(models.Order, "HLVOUCH01")
        rv1_again = growth_rewards.issue_review_reward_voucher(db, ord1, 5)
        assert rv1_again is not None
        assert rv1_again["code"] == rv1["code"]
        assert rv1_again["amount"] == rv1["amount"]
        assert rv1_again["already_issued"] is True
        v_rows_1 = db.query(models.RefundVoucher).filter(models.RefundVoucher.order_id == "HLVOUCH01").all()
        assert len(v_rows_1) == 1
        assert v_rows_1[0].status == "ACTIVE"
    finally:
        db.close()

    # B. /api/public/reviews on COMPLETED low-amount order -> clamped to 2,000d
    r_pub_low = client.post(
        "/api/public/reviews",
        json={
            "order_id": "TTLOW02",
            "zalo_last4": "6655",
            "rating": 5,
            "comment": "Tim lên đều, hỗ trợ tốt.",
        },
    )
    assert r_pub_low.status_code == 201
    d_low = r_pub_low.get_json()
    assert d_low["ok"] is True
    assert d_low["reward_voucher"]["amount"] == 2000
    assert d_low["reward_voucher"]["pct"] == 5
    assert d_low["reward_voucher"]["already_issued"] is False

    # Duplicate submit on /api/public/reviews -> 409
    r_pub_dup = client.post(
        "/api/public/reviews",
        json={
            "order_id": "TTLOW02",
            "zalo_last4": "6655",
            "rating": 5,
            "comment": "Gửi trùng lần 2.",
        },
    )
    assert r_pub_dup.status_code == 409

    # C. /api/public/reviews on COMPLETED high-amount order (3 stars -> 3%, clamped at 10,000d)
    r_pub_high = client.post(
        "/api/public/reviews",
        json={
            "order_id": "PRHIGH03",
            "zalo_last4": "2233",
            "rating": 3,
            "comment": "Ổn nhưng cần cải thiện thêm tốc độ phản hồi.",
        },
    )
    assert r_pub_high.status_code == 201
    d_high = r_pub_high.get_json()
    assert d_high["reward_voucher"]["pct"] == 3
    assert d_high["reward_voucher"]["amount"] == 10000

    # D. Non-COMPLETED order on /api/public/reviews -> NO reward_voucher; on verified-reviews -> 400
    r_paid_ver = client.post(
        "/api/public/verified-reviews",
        json={"order_code": "TTPAID04", "zalo_last4": "4433", "rating": 5, "comment": "Đang chạy."},
    )
    assert r_paid_ver.status_code == 400
    r_paid_pub = client.post(
        "/api/public/reviews",
        json={"order_id": "TTPAID04", "zalo_last4": "4433", "rating": 5, "comment": "Đang chạy rất mượt."},
    )
    assert r_paid_pub.status_code == 201
    assert r_paid_pub.get_json()["reward_voucher"] is None

    db = SessionLocal()
    try:
        for oid in ("HLVOUCH01", "TTLOW02", "PRHIGH03"):
            ord_obj = db.get(models.Order, oid)
            res_dup = growth_rewards.issue_review_reward_voucher(db, ord_obj, 5)
            assert res_dup["already_issued"] is True
            cnt = db.query(models.RefundVoucher).filter(models.RefundVoucher.order_id == oid).count()
            assert cnt == 1
        assert db.query(models.RefundVoucher).filter(models.RefundVoucher.order_id == "TTPAID04").count() == 0
    finally:
        db.close()


def test_danh_gia_prefill_order_and_community_badges(qa_env):
    client = qa_env["client"]
    SessionLocal = qa_env["session_factory"]

    db = SessionLocal()
    try:
        # Early pioneer + Ambassador + Expert reviewer (detailed >= 60 chars and 2 orders)
        db.add(models.Order(
            order_id="HLPIONEER1",
            service_type="hotlike",
            package_name="Tăng Hot Liên Quân",
            amount=50000,
            status="COMPLETED",
            zalo="0901234567",
            token="tok_b1",
            created_at=now_gmt7() - timedelta(days=5),
            completed_at=now_gmt7() - timedelta(days=4),
        ))
        db.add(models.Order(
            order_id="TTEXPERT2",
            service_type="mxh",
            package_name="Tăng View TikTok",
            amount=30000,
            status="COMPLETED",
            zalo="0901234567",
            token="tok_b2",
            created_at=now_gmt7() - timedelta(days=3),
            completed_at=now_gmt7() - timedelta(days=2),
        ))
        db.add(models.AffiliateAccount(
            zalo_phone="0901234567",
            ref_code="REF0901",
            referred_orders_count=3,
            clicks_count=12,
            total_commission_earned=15000,
        ))
        db.add(models.Review(
            order_id="HLPIONEER1",
            service_type="hotlike",
            rating=5,
            comment="Trải nghiệm quá tuyệt vời, hệ thống tự động xử lý cực kỳ nhanh chóng và uy tín!",
            customer_name="090***567",
            created_at=now_gmt7() - timedelta(days=4),
        ))
        db.add(models.VerifiedReview(
            order_code="TTEXPERT2",
            service_name="Tăng View TikTok",
            rating=5,
            comment="Dịch vụ tăng view rất tự nhiên, kiểm tra đơn và nhận voucher thưởng cực kỳ minh bạch!",
            masked_buyer="090***567",
            is_approved=True,
            created_at=now_gmt7() - timedelta(days=2),
        ))
        db.commit()
    finally:
        db.close()

    # Check GET /danh-gia?order=#hlpioneer1 -> pre-filled order_id & 3 community badges displayed
    app_mod.invalidate_runtime_caches()
    r_page = client.get("/danh-gia?order=%23hlpioneer1")
    assert r_page.status_code == 200
    html = r_page.get_data(as_text=True)
    assert 'data-prefill-order="HLPIONEER1"' in html
    assert 'id="revOrderId"' in html
    assert 'value="HLPIONEER1"' in html
    for badge_label in ("Người tiên phong", "Chuyên gia đánh giá", "Đại sứ giới thiệu"):
        assert badge_label in html
    assert "tg://" not in html.lower()

    # Check GET /api/public/verified-reviews returns badges + badge_summary
    r_api = client.get("/api/public/verified-reviews")
    assert r_api.status_code == 200
    data = r_api.get_json()
    assert data["ok"] is True
    assert data["badge_summary"]["pioneer_count"] >= 1
    assert data["badge_summary"]["reviewer_expert_count"] >= 1
    assert data["badge_summary"]["referral_ambassador_count"] >= 1
    assert data["reviews"]
    labels = {b["label"] for b in data["reviews"][0]["badges"]}
    assert {"Người tiên phong", "Chuyên gia đánh giá", "Đại sứ giới thiệu"}.issubset(labels)


def test_order_start_count_snapshot_and_review_url_on_completed(qa_env):
    client = qa_env["client"]
    SessionLocal = qa_env["session_factory"]

    r_create = client.post(
        "/api/order/create",
        json={
            "privacy_consent": True,
            "service_type": "mxh",
            "service_id": "tt_view_101",
            "link": "https://www.tiktok.com/@creator/video/7400011223344",
            "quantity": 1000,
            "zalo": "0912345999",
            "start_count": 12345,
        },
    )
    assert r_create.status_code == 200, r_create.get_data(as_text=True)
    created = r_create.get_json()
    assert created["success"] is True
    oid = created["order_id"]
    assert created["start_count"] == 12345

    # While PENDING: start_count present, can_review is False, no review_url
    r_stat_pend = client.get(f"/api/orders/{oid}/status")
    assert r_stat_pend.status_code == 200
    d_pend = r_stat_pend.get_json()
    assert d_pend["start_count"] == 12345
    assert d_pend["can_review"] is False
    assert not d_pend.get("review_url")

    # Transition order to COMPLETED in DB
    db = SessionLocal()
    try:
        order = db.get(models.Order, oid)
        assert order is not None
        assert order.start_count == 12345
        order.status = "COMPLETED"
        order.partner_status = "SUCCESS"
        order.delivered = 1000
        order.remains = 0
        order.completed_at = now_gmt7()
        db.commit()
    finally:
        db.close()

    # Check status API, lookup API, and /track/<order_id> HTML
    r_stat_done = client.get(f"/api/orders/{oid}/status")
    assert r_stat_done.status_code == 200
    d_done = r_stat_done.get_json()
    assert d_done["start_count"] == 12345
    assert d_done["can_review"] is True
    assert d_done["review_url"] == f"/danh-gia?order={oid}"
    assert d_done["order"]["start_count"] == 12345
    assert d_done["order"]["review_url"] == f"/danh-gia?order={oid}"

    r_lookup = client.get(f"/api/orders/lookup?q={oid}")
    assert r_lookup.status_code == 200
    lookup_items = r_lookup.get_json()["orders"]
    assert len(lookup_items) == 1
    assert lookup_items[0]["start_count"] == 12345
    assert lookup_items[0]["can_review"] is True
    assert lookup_items[0]["review_url"] == f"/danh-gia?order={oid}"

    r_track = client.get(f"/track/{oid}")
    assert r_track.status_code == 200
    track_html = r_track.get_data(as_text=True)
    assert f"/danh-gia?order={oid}" in track_html
    assert "tg://" not in track_html.lower()


# ==============================================================================
# 3. MAINTENANCE ALERT & AUTO REOPEN NOTIFICATION
# ==============================================================================


def test_maintenance_alert_idempotent_and_admin_reopen_notifies_via_bot(qa_env, monkeypatch):
    client = qa_env["client"]
    SessionLocal = qa_env["session_factory"]
    _login_admin(client)

    # Put MXH in maintenance via Admin toggle
    r_maint_on = client.post("/api/admin/services-toggle", json={"mxh": False})
    assert r_maint_on.status_code == 200

    # Subscribe to maintenance alert (creates 1 PENDING row)
    r_sub1 = client.post(
        "/api/public/maintenance-alert",
        json={
            "service_key": "mxh",
            "telegram_chat_id": "777888999",
            "zalo_phone": "0912345678",
            "telegram_username": "@vipbuyer",
        },
    )
    assert r_sub1.status_code == 201
    d_sub1 = r_sub1.get_json()
    assert d_sub1["ok"] is True
    assert d_sub1["status"] == "PENDING"
    assert d_sub1["created"] is True
    assert d_sub1["already_subscribed"] is False
    assert d_sub1["bot_link"].startswith("https://t.me/")

    # Duplicate subscribe -> idempotent (200, already_subscribed=True, still 1 DB row)
    r_sub2 = client.post(
        "/api/public/maintenance-alert",
        json={
            "service_key": "mxh",
            "telegram_chat_id": "777888999",
            "zalo_phone": "0912345678",
        },
    )
    assert r_sub2.status_code == 200
    d_sub2 = r_sub2.get_json()
    assert d_sub2["id"] == d_sub1["id"]
    assert d_sub2["created"] is False
    assert d_sub2["already_subscribed"] is True
    assert d_sub2["status"] == "PENDING"

    db = SessionLocal()
    try:
        rows = db.query(models.MaintenanceAlert).filter_by(service_key="mxh").all()
        assert len(rows) == 1
        assert rows[0].status == "PENDING"
    finally:
        db.close()

    # Configure mock Customer Bot & capture outbound messages
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", "999999:MOCK_CUSTOMER_BOT_TOKEN")
    sent_messages: list[dict] = []

    def _mock_send_customer_message(chat_id, text, reply_markup=None, parse_mode="HTML", timeout=8.0):
        sent_messages.append({
            "chat_id": str(chat_id),
            "text": str(text),
            "reply_markup": reply_markup,
            "parse_mode": parse_mode,
        })
        return True, "ok"

    monkeypatch.setattr(cust_bot_svc, "send_customer_message", _mock_send_customer_message)

    # Admin reopens MXH -> auto triggers notify_maintenance_reopen_for_service -> status NOTIFIED
    r_reopen = client.post("/api/admin/services-toggle", json={"mxh": True})
    assert r_reopen.status_code == 200
    assert r_reopen.get_json()["services_enabled"]["mxh"] is True

    assert len(sent_messages) == 1
    assert sent_messages[0]["chat_id"] == "777888999"
    assert "hoạt động trở lại" in sent_messages[0]["text"].lower()
    assert "tg://" not in json.dumps(sent_messages[0], ensure_ascii=False).lower()

    db = SessionLocal()
    try:
        row_after = db.query(models.MaintenanceAlert).filter_by(id=d_sub1["id"]).first()
        assert row_after is not None
        assert row_after.status == "NOTIFIED"
        assert row_after.notified_at is not None
    finally:
        db.close()

    # Also verify per-service /api/admin/service/<service_id>/toggle-maintenance reopen path
    cfg_data = qa_env["cfg_holder"]["data"]
    cfg_data["services"][0]["is_maintenance"] = True
    qa_env["cfg_holder"]["data"] = cfg_data

    r_sub_srv = client.post(
        "/api/public/maintenance-alert",
        json={"service_key": "tt_view_101", "telegram_chat_id": "555666777"},
    )
    assert r_sub_srv.status_code == 201

    r_srv_reopen = client.post("/api/admin/service/tt_view_101/toggle-maintenance")
    assert r_srv_reopen.status_code == 200
    assert r_srv_reopen.get_json()["is_maintenance"] is False
    assert any(m["chat_id"] == "555666777" for m in sent_messages)


# ==============================================================================
# 4. 24/7 ASSISTANT API & NOTIFICATIONS (ZERO PII / PARTNER / TOKEN / COST LEAK)
# ==============================================================================


def test_assistant_and_notifications_live_pricing_guides_and_strict_secret_redaction(qa_env):
    client = qa_env["client"]
    SessionLocal = qa_env["session_factory"]

    secret_zalo = "0987654321"
    secret_token = "tok_ultra_secret_98765"
    db = SessionLocal()
    try:
        db.add(models.Order(
            order_id="TTASSIST88",
            service_type="mxh",
            package_name="[autonhanh] Buff View tangtim tikwm thueapibank",
            amount=45000,
            cost_amount=12345,
            status="COMPLETED",
            partner_order_id="AN_INTERNAL_9988",
            partner_status="SUCCESS",
            zalo=secret_zalo,
            quantity=3000,
            delivered=3000,
            remains=0,
            start_count=7890,
            token=secret_token,
            created_at=now_gmt7() - timedelta(hours=3),
            paid_at=now_gmt7() - timedelta(hours=2),
            completed_at=now_gmt7() - timedelta(hours=1),
        ))
        models.save_popup_announcement(
            enabled=True,
            title="Bảo trì định kỳ autonhanh",
            content="Hệ thống tangtim nâng cấp xong lúc 22h",
            db=db,
        )
        db.commit()
    finally:
        db.close()

    # 1. GET /api/public/assistant/faq
    r_faq = client.get("/api/public/assistant/faq")
    assert r_faq.status_code == 200
    d_faq = r_faq.get_json()
    assert d_faq["ok"] is True
    assert len(d_faq["faqs"]) >= 5
    pricing = d_faq["pricing_summary"]
    assert any(p["price"] == 35000 for p in pricing["locket"])
    assert any(p["min_quantity"] == 2000 for p in pricing["hotlike"])
    assert pricing["mxh"]
    faq_raw = r_faq.get_data(as_text=True).lower()
    for forbidden in ("autonhanh", "tangtim", "tikwm", "thueapibank", "mother_price", "cost_amount", "api_token"):
        assert forbidden not in faq_raw

    # 2. POST /api/public/assistant — Locket Gold Guide, Warranty Policy, Live Pricing
    for msg_text, expected_intent, expected_snippet in (
        ("Hướng dẫn cài Locket Gold DNS Shadowrocket", "locket_gold", "35.000"),
        ("Chính sách bảo hành hoàn tiền như thế nào?", "warranty_refund", "/refund-policy"),
        ("Cho mình xin bảng giá dịch vụ", "pricing_overview", "Locket Gold"),
    ):
        r_a = client.post("/api/public/assistant", json={"message": msg_text})
        assert r_a.status_code == 200
        d_a = r_a.get_json()
        assert d_a["ok"] is True
        assert d_a["intent"] == expected_intent
        assert d_a["can_escalate_ticket"] is True
        assert expected_snippet in d_a["reply"]
        assert d_a["bot_link"].startswith("https://t.me/")

    # 3. POST /api/public/assistant — Safe Order Lookup (#TTASSIST88)
    r_ord = client.post(
        "/api/public/assistant",
        json={"message": "Kiểm tra giúp mình đơn #TTASSIST88"},
        headers={"X-Order-Token": secret_token},  # the buyer; a stranger gets no order data
    )
    assert r_ord.status_code == 200
    d_ord = r_ord.get_json()
    assert d_ord["ok"] is True
    assert d_ord["intent"] == "order_status"
    assert d_ord["can_escalate_ticket"] is True
    summary = d_ord["order_summary"]
    assert summary["order_code"] == "TTASSIST88"
    assert summary["start_count"] == 7890
    assert summary["can_review"] is True
    assert summary["review_url"] == "/danh-gia?order=TTASSIST88"
    assert summary["masked_zalo"] and secret_zalo not in summary["masked_zalo"]

    raw_ord_resp = r_ord.get_data(as_text=True)
    raw_ord_low = raw_ord_resp.lower()
    for forbidden_secret in (
        secret_zalo,
        secret_token,
        "12345",
        "an_internal_9988",
        "autonhanh",
        "tangtim",
        "tikwm",
        "thueapibank",
        "cost_amount",
        "partner_order_id",
        "api_token",
    ):
        assert forbidden_secret not in raw_ord_low, f"Leaked {forbidden_secret!r} in assistant order response"

    # 4. GET /api/public/notifications?orders=TTASSIST88
    r_notif = client.get("/api/public/notifications?orders=TTASSIST88", headers={"X-Order-Token": secret_token})
    assert r_notif.status_code == 200
    d_notif = r_notif.get_json()
    assert d_notif["ok"] is True
    assert d_notif["count"] >= 2
    assert any(u["order_code"] == "TTASSIST88" and u["review_url"] == "/danh-gia?order=TTASSIST88" for u in d_notif["order_updates"])
    raw_notif_low = r_notif.get_data(as_text=True).lower()
    for forbidden_secret in (
        secret_zalo,
        secret_token,
        "12345",
        "autonhanh",
        "tangtim",
        "tikwm",
        "thueapibank",
    ):
        assert forbidden_secret not in raw_notif_low, f"Leaked {forbidden_secret!r} in notifications"


# ==============================================================================
# 5. HTTP 200 TOOLS, 5 SERVICE LANDING PAGES, SW.JS SAFETY & ZERO tg://
# ==============================================================================


def test_viral_tools_shadowban_and_channel_income(qa_env):
    client = qa_env["client"]

    # 1. GET /kiem-tra-shadowban-tiktok
    r_sb_page = client.get("/kiem-tra-shadowban-tiktok")
    assert r_sb_page.status_code == 200
    sb_html = r_sb_page.get_data(as_text=True)
    assert "Shadowban" in sb_html
    assert "tg://" not in sb_html.lower()
    sb_types = {b.get("@type") for b in _extract_json_ld_blocks(sb_html)}
    assert "WebApplication" in sb_types
    assert "FAQPage" in sb_types

    # POST /api/tools/shadowban-check (manual mode: 400 followers, 180 avg_views, 3 avg_likes)
    r_sb_api = client.post(
        "/api/tools/shadowban-check",
        json={
            "manual_mode": True,
            "followers": 400,
            "avg_views": 180,
            "avg_likes": 3,
        },
    )
    assert r_sb_api.status_code == 200
    d_sb = r_sb_api.get_json()
    assert d_sb["ok"] is True
    assert d_sb["tiktok_shop_milestone"]["target_followers"] == 1000
    assert d_sb["tiktok_shop_milestone"]["missing_followers"] == 600
    assert d_sb["tiktok_shop_milestone"]["unlocked"] is False
    assert d_sb["monetization_milestone"]["target_followers"] == 10000
    assert d_sb["monetization_milestone"]["missing_followers"] == 9600
    assert d_sb["monetization_milestone"]["target_views_30d"] == 100000
    assert 0 <= d_sb["shadowban_risk_score"] <= 100
    assert d_sb["is_shadowban_suspected"] is True

    # 2. GET /tinh-thu-nhap-kenh
    r_inc_page = client.get("/tinh-thu-nhap-kenh")
    assert r_inc_page.status_code == 200
    inc_html = r_inc_page.get_data(as_text=True)
    assert "RPM" in inc_html
    assert "tg://" not in inc_html.lower()
    inc_types = {b.get("@type") for b in _extract_json_ld_blocks(inc_html)}
    assert "WebApplication" in inc_types
    assert "FAQPage" in inc_types

    # POST /api/tools/channel-income
    r_inc_api = client.post(
        "/api/tools/channel-income",
        json={
            "platform": "tiktok",
            "niche": "tech",
            "followers": 25000,
            "avg_views": 20000,
            "videos_per_month": 15,
            "avg_likes": 1200,
            "avg_comments": 80,
            "avg_shares": 40,
        },
    )
    assert r_inc_api.status_code == 200
    d_inc = r_inc_api.get_json()
    assert d_inc["ok"] is True
    assert d_inc["engagement"]["engagement_rate_pct"] > 0
    assert d_inc["rpm"]["monthly_max_vnd"] >= d_inc["rpm"]["monthly_min_vnd"] > 0
    assert d_inc["booking"]["monthly_max_vnd"] >= d_inc["booking"]["monthly_min_vnd"] > 0
    assert d_inc["total"]["monthly_max_vnd"] >= d_inc["total"]["monthly_min_vnd"] > 0


@pytest.mark.parametrize(
    "slug",
    [
        "tang-view-tiktok",
        "tang-follow-tiktok",
        "locket-gold",
        "tang-hot-lien-quan",
        "tang-like-facebook",
    ],
)
def test_five_service_landing_pages_http_200_with_service_and_faq_schema(qa_env, slug):
    client = qa_env["client"]
    resp = client.get(f"/dich-vu/{slug}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "tg://" not in html.lower()
    blocks = _extract_json_ld_blocks(html)
    types = {b.get("@type") for b in blocks}
    assert "Product" not in types, "Digital services must not be classified as physical retail products"
    assert "Service" in types, f"/dich-vu/{slug} missing Service JSON-LD"
    assert "FAQPage" in types, f"/dich-vu/{slug} missing FAQPage JSON-LD"
    assert "BreadcrumbList" in types
    service = next(b for b in blocks if b.get("@type") == "Service")
    assert service["brand"]["name"] == "DTHub"
    assert service["serviceType"]
    assert service["url"].endswith(f"/dich-vu/{slug}")
    assert service["offers"]["priceCurrency"] == "VND"
    assert int(service["offers"]["price"]) > 0
    assert "shippingDetails" not in service["offers"]
    assert "hasMerchantReturnPolicy" not in service["offers"]
    assert "review" not in service
    assert "aggregateRating" not in service


def test_unknown_service_landing_404_and_sw_js_and_zero_tg_scheme(qa_env):
    client = qa_env["client"]

    # Unknown slug -> 404
    r_404 = client.get("/dich-vu/khong-ton-tai-slug-xyz")
    assert r_404.status_code == 404

    # /static/sw.js -> 200 + Service-Worker-Allowed: / + bypass sensitive routes
    r_sw = client.get("/static/sw.js")
    assert r_sw.status_code == 200
    assert r_sw.headers.get("Service-Worker-Allowed") == "/"
    assert "must-revalidate" in (r_sw.headers.get("Cache-Control") or "")
    sw_body = r_sw.get_data(as_text=True)
    for bypass_prefix in ("'/admin'", "'/api'", "'/pay'", "'/gift'"):
        assert bypass_prefix in sw_body, f"/static/sw.js missing bypass prefix {bypass_prefix}"
    assert "shouldBypassRequest" in sw_body

    # Zero tg:// across major public HTML pages
    for path in ("/", "/blog", "/status", "/danh-gia", "/dac-quyen-vip"):
        r_pub = client.get(path)
        assert r_pub.status_code == 200
        assert "tg://" not in r_pub.get_data(as_text=True).lower(), f"Found tg:// on {path}"
