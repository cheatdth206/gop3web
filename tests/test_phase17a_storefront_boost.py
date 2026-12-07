"""Phase 17A — Track 1D: Storefront Conversion Kit test suite.

Covers:
1. GET /api/public/trending-packages (24h top-5 + auto-fallback 7d when < 3 packages in 24h)
2. Strict exclusion of 0đ GiftCode orders, PENDING/CANCELLED orders, phone PII, & internal providers
3. GET /api/public/bundles (active-only, sort_order ordering, stripped partner/cost/provider fields)
4. Vercel Edge CDN cache headers (Cache-Control: public, 0 Set-Cookie, 0 Vary)
5. Static asset contracts (storefront_boost.css braces/0 undef var/0 backdrop-filter + 12 seeding topics >= 200 lines)
"""

from __future__ import annotations

import json
import os
import re
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import scoped_session, sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod
import models

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    """Isolated temporary SQLite DB with zero ResourceWarning teardown."""
    db_file = tmp_path / "phase17a_storefront_boost.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    temp_engine = models.build_db_engine(db_url)
    with temp_engine.connect() as conn:
        conn.execute(text("PRAGMA journal_mode=WAL"))
        conn.execute(text("PRAGMA busy_timeout=15000"))
        conn.commit()
    temp_session_local = scoped_session(
        sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=temp_engine)
    )

    orig_engine = models.engine
    orig_session_local = models.SessionLocal
    orig_init = models._DB_INITIALIZED

    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session_local)
    monkeypatch.setattr(models, "_DB_INITIALIZED", False)

    models.init_db()
    app_mod.invalidate_runtime_caches()
    app_mod.app.config["TESTING"] = True
    try:
        yield temp_session_local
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


def _seed_order(
    db,
    *,
    order_id: str,
    service_type: str,
    package_id: str,
    package_name: str,
    amount: int,
    status: str = "PAID",
    zalo: str = "0987654321",
    hours_ago: float = 2.0,
    extra: dict | None = None,
):
    ts = models.now_gmt7() - timedelta(hours=hours_ago)
    o = models.Order(
        order_id=order_id,
        service_type=service_type,
        package_id=package_id,
        package_type=package_id,
        package_name=package_name,
        amount=amount,
        amount_formatted=models.format_currency_vnd(amount),
        status=status,
        zalo=zalo,
        token=uuid.uuid4().hex,
        extra_data=json.dumps(extra) if extra else None,
        created_at=ts,
        paid_at=ts if status in ("PAID", "PROCESSING", "COMPLETED", "DONE") else None,
    )
    db.add(o)
    return o


def test_trending_packages_24h_top5_excludes_giftcode_pii_and_providers(isolated_db):
    db = isolated_db()
    try:
        # Seed 6 paid packages within last 24h with distinct counts (7, 5, 4, 3, 2, 1)
        specs = [
            ("mxh", "tt_fl_100", "Tăng Follow TikTok TangTim VIP 0987654321", 25000, 7, {"platform": "tiktok"}),
            ("hotlike", "hl_500", "Tăng Độ Hot AutoNhanh 500 Tim", 18000, 5, None),
            ("locket", "lk_gold", "Locket Gold Vĩnh Viễn", 30000, 4, None),
            ("mxh", "fb_like_500", "Tăng Like Facebook Bài Viết", 15000, 3, {"platform": "facebook"}),
            ("chungsuc", "cs_10", "Chung Sức 10 Lượt Siêu Tốc", 12000, 2, None),
            ("premium", "prem_gpt", "ChatGPT Plus 1 Tháng TikWM", 99000, 1, None),
        ]
        seq = 1
        for stype, pkg_id, pkg_name, amt, count, extra in specs:
            for _ in range(count):
                _seed_order(
                    db,
                    order_id=f"ORD{seq:04d}",
                    service_type=stype,
                    package_id=pkg_id,
                    package_name=pkg_name,
                    amount=amt,
                    status="COMPLETED" if seq % 2 == 0 else "PAID",
                    zalo="0912345678",
                    hours_ago=3.0,
                    extra=extra,
                )
                seq += 1

        # Seed noise that MUST be excluded: 0đ GiftCode orders, is_giftcode=True, PENDING & CANCELLED
        for i in range(10):
            _seed_order(
                db,
                order_id=f"GC2026{i:03d}",
                service_type="locket",
                package_id="gc_free",
                package_name="GiftCode Miễn Phí",
                amount=0,
                status="COMPLETED",
                hours_ago=1.0,
                extra={"is_giftcode": True},
            )
            _seed_order(
                db,
                order_id=f"GCF{i:03d}",
                service_type="hotlike",
                package_id="gc_flagged",
                package_name="GiftCode Flagged",
                amount=10000,
                status="DONE",
                hours_ago=1.0,
                extra={"is_giftcode": True},
            )
            _seed_order(
                db,
                order_id=f"PND{i:03d}",
                service_type="mxh",
                package_id="pending_spam",
                package_name="Pending Unpaid Pkg",
                amount=50000,
                status="PENDING",
                hours_ago=1.0,
            )
        db.commit()
    finally:
        db.close()

    with app_mod.app.test_client() as client:
        resp = client.get("/api/public/trending-packages")
        assert resp.status_code == 200
        body_text = resp.get_data(as_text=True)
        data = resp.get_json()

        assert data["ok"] is True
        assert data["success"] is True
        assert data["window"] == "24h"
        assert len(data["items"]) == 5

        # Ranked strictly descending by paid order count (excluding 6th package & all noise)
        counts = [it["order_count"] for it in data["items"]]
        assert counts == [7, 5, 4, 3, 2]
        assert [it["rank"] for it in data["items"]] == [1, 2, 3, 4, 5]

        # Verify fields & platform/tab mapping
        first = data["items"][0]
        assert first["service_type"] == "mxh"
        assert first["target_tab"] == "mxh"
        assert first["platform"] == "tiktok"
        assert first["sample_price"] == 25000

        second = data["items"][1]
        assert second["service_type"] == "hotlike"
        assert second["target_tab"] == "hotlike"

        # Zero phone PII & zero internal provider names anywhere in payload
        low = body_text.lower()
        for forbidden in ("autonhanh", "tangtim", "tikwm", "0912345678", "0987654321", "giftcode", "pending_spam"):
            assert forbidden not in low

        # Edge cache headers: public Cache-Control, 0 Set-Cookie, 0 Vary
        assert "public" in (resp.headers.get("Cache-Control") or "").lower()
        assert "Set-Cookie" not in resp.headers
        assert "Vary" not in resp.headers


def test_trending_packages_auto_fallback_7d_when_under_3_in_24h(isolated_db):
    db = isolated_db()
    try:
        # Only 2 distinct packages in last 24h -> must trigger fallback to 7d
        _seed_order(db, order_id="T24A", service_type="hotlike", package_id="hl_a", package_name="Tăng Hot 100", amount=10000, status="PAID", hours_ago=4)
        _seed_order(db, order_id="T24B", service_type="locket", package_id="lk_a", package_name="Locket Gold", amount=20000, status="DONE", hours_ago=6)

        # 3 packages from 3 days ago (inside 7d window)
        for i in range(4):
            _seed_order(db, order_id=f"T3DA{i}", service_type="mxh", package_id="threads_fl", package_name="Tăng Follow Threads", amount=15000, status="COMPLETED", hours_ago=72, extra={"platform": "threads"})
        for i in range(3):
            _seed_order(db, order_id=f"T3DB{i}", service_type="chungsuc", package_id="cs_5", package_name="Chung Sức 5 Lượt", amount=8000, status="PROCESSING", hours_ago=96)
        for i in range(2):
            _seed_order(db, order_id=f"T3DC{i}", service_type="premium", package_id="yt_prem", package_name="YouTube Premium", amount=49000, status="PAID", hours_ago=120)

        # 1 stale package from 14 days ago (outside 7d window — must be excluded)
        for i in range(10):
            _seed_order(db, order_id=f"OLD{i}", service_type="mxh", package_id="old_pkg", package_name="Gói Cũ 14 Ngày", amount=12000, status="COMPLETED", hours_ago=14 * 24)
        db.commit()
    finally:
        db.close()

    with app_mod.app.test_client() as client:
        resp = client.get("/api/public/trending-packages")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["ok"] is True
        assert data["window"] == "7d"
        assert len(data["items"]) == 5
        pkg_ids = [it["package_id"] for it in data["items"]]
        assert "old_pkg" not in pkg_ids
        assert pkg_ids[0] == "threads_fl"
        assert data["items"][0]["platform"] == "threads"
        assert data["items"][0]["order_count"] == 4


def test_trending_packages_excludes_test_locket_draft_inactive_and_backfills_to_5(isolated_db):
    db = isolated_db()
    try:
        # Disable chungsuc globally in ServiceConfig to verify inactive service exclusion
        svc_cs = db.query(models.ServiceConfig).filter_by(service_key="chungsuc").first()
        if svc_cs is None:
            svc_cs = models.ServiceConfig(service_key="chungsuc", is_active=False, status_state="MAINTENANCE")
            db.add(svc_cs)
        else:
            svc_cs.is_active = False

        # High-volume noise & inactive packages that MUST be 100% blocked
        noise_specs = [
            ("locket", "lk_test_01", "Test Locket", 30000, 15, None),
            ("mxh", "pkg_nhap", "Gói Nháp TikTok VIP", 20000, 12, {"platform": "tiktok"}),
            ("hotlike", "demo_hl", "Demo Tăng Độ Hot", 15000, 10, None),
            ("mxh", "sample_ig", "Sample Follow Instagram", 18000, 9, {"platform": "instagram"}),
            ("premium", "inactive_yt", "YouTube Gói Tắt", 45000, 8, {"is_active": False}),
            ("chungsuc", "cs_disabled", "Chung Sức Đang Tắt", 12000, 7, None),
        ]
        seq = 1
        for stype, pid, pname, amt, cnt, extra in noise_specs:
            for _ in range(cnt):
                _seed_order(
                    db,
                    order_id=f"NOISE{seq:03d}",
                    service_type=stype,
                    package_id=pid,
                    package_name=pname,
                    amount=amt,
                    status="COMPLETED",
                    hours_ago=2.0,
                    extra=extra,
                )
                seq += 1

        # Seed only 2 genuine active packages (1 in 24h, 1 in 7d) -> must smartly backfill up to 5 real active packages
        for i in range(5):
            _seed_order(
                db,
                order_id=f"REAL24_{i}",
                service_type="locket",
                package_id="locket_gold_real",
                package_name="Nâng Cấp Locket Gold Trọn Đời",
                amount=30000,
                status="PAID",
                hours_ago=3.0,
            )
        for i in range(3):
            _seed_order(
                db,
                order_id=f"REAL7D_{i}",
                service_type="mxh",
                package_id="tt_follow_real",
                package_name="Tăng Follow TikTok Thật",
                amount=25000,
                status="COMPLETED",
                hours_ago=72.0,
                extra={"platform": "tiktok"},
            )
        db.commit()
    finally:
        db.close()

    with app_mod.app.test_client() as client:
        resp = client.get("/api/public/trending-packages?fresh=1")
        assert resp.status_code == 200
        raw_text = resp.get_data(as_text=True).lower()
        data = resp.get_json()

        assert data["ok"] is True
        assert len(data["items"]) == 5
        assert [it["rank"] for it in data["items"]] == [1, 2, 3, 4, 5]

        # Zero test / draft / demo / sample / inactive items leaked in package_id or package_name
        for blocked_term in ("test locket", "lk_test_01", "pkg_nhap", "demo_hl", "sample_ig", "sample follow", "inactive_yt", "cs_disabled"):
            assert blocked_term not in raw_text
        for it in data["items"]:
            combined = f"{it.get('package_id', '')} {it.get('package_name', '')}".lower()
            for kw in ("test", "nháp", "demo", "sample"):
                assert kw not in combined

        # Disabled service_type ("chungsuc") must not appear in either orders or catalog backfill
        assert all(it["service_type"] != "chungsuc" for it in data["items"])

        # Top 2 must be the genuine ordered packages in rank order
        assert data["items"][0]["package_id"] == "locket_gold_real"
        assert data["items"][0]["order_count"] == 5
        assert data["items"][1]["package_id"] == "tt_follow_real"
        assert data["items"][1]["order_count"] == 3

        # Deduplicated package names across all 5 slots
        seen_pairs = {(it["service_type"], it["package_name"].lower()) for it in data["items"]}
        assert len(seen_pairs) == 5


def test_public_bundles_active_only_sorted_and_hides_providers(isolated_db):
    db = isolated_db()
    try:
        b1 = models.ServiceBundle(
            slug="combo-streamer-vip",
            title="Combo Streamer VIP AutoNhanh",
            description="Tiết kiệm 25% chạy TikTok TangTim và Tăng Hot cực mượt",
            items_json=json.dumps([
                {
                    "service_type": "mxh",
                    "package_id": "tt_fl_500",
                    "package_name": "500 Follow TikTok TangTim",
                    "quantity": 500,
                    "unit_price": 30000,
                    "provider": "tangtim",
                    "partner_service_id": "999",
                    "cost_price": 12000,
                    "link_required": True,
                },
                {
                    "service_type": "hotlike",
                    "package_id": "hl_1000",
                    "package_name": "1000 Độ Hot AutoNhanh",
                    "quantity": 1000,
                    "unit_price": 20000,
                    "provider_name": "autonhanh",
                    "cost_amount": 8000,
                    "uid_required": True,
                },
            ]),
            promo_price=38000,
            original_price=50000,
            is_active=True,
            sort_order=2,
        )
        b2 = models.ServiceBundle(
            slug="combo-locket-mxh",
            title="Combo Locket + TikTok Starter",
            description="Gói khởi đầu siêu tiết kiệm",
            items_json=json.dumps([
                {
                    "service_type": "locket",
                    "package_id": "with_dns",
                    "package_name": "Locket Gold + DNS",
                    "quantity": 1,
                    "unit_price": 30000,
                    "username_required": True,
                }
            ]),
            promo_price=25000,
            original_price=30000,
            is_active=True,
            sort_order=1,
        )
        b_inactive = models.ServiceBundle(
            slug="combo-hidden-draft",
            title="Combo Nháp Không Hiện",
            description="Ẩn với khách",
            items_json="[]",
            promo_price=10000,
            original_price=20000,
            is_active=False,
            sort_order=0,
        )
        db.add_all([b1, b2, b_inactive])
        db.commit()
    finally:
        db.close()

    with app_mod.app.test_client() as client:
        resp = client.get("/api/public/bundles")
        assert resp.status_code == 200
        raw_body = resp.get_data(as_text=True)
        data = resp.get_json()

        assert data["ok"] is True
        assert data["success"] is True
        assert data["count"] == 2
        bundles = data["bundles"]
        assert [b["slug"] for b in bundles] == ["combo-locket-mxh", "combo-streamer-vip"]

        # Savings math verified
        streamer = bundles[1]
        assert streamer["promo_price"] == 38000
        assert streamer["original_price"] == 50000
        assert streamer["savings"] == 12000
        assert streamer["discount_pct"] == 24

        # Zero provider / partner / cost leakage in keys or strings
        low = raw_body.lower()
        for forbidden in ("autonhanh", "tangtim", "tikwm", "partner_service_id", "cost_price", "cost_amount", "combo-hidden-draft"):
            assert forbidden not in low

        # Edge cache headers: public Cache-Control, 0 Set-Cookie, 0 Vary
        assert "public" in (resp.headers.get("Cache-Control") or "").lower()
        assert "Set-Cookie" not in resp.headers
        assert "Vary" not in resp.headers


def test_storefront_boost_static_assets_contract():
    css_path = PROJECT_ROOT / "static" / "css" / "storefront_boost.css"
    seeding_path = PROJECT_ROOT / "static" / "js" / "seeding_scripts.js"
    clipboard_path = PROJECT_ROOT / "static" / "js" / "smart_clipboard.js"
    trending_path = PROJECT_ROOT / "static" / "js" / "trending_packages.js"

    for p in (css_path, seeding_path, clipboard_path, trending_path):
        assert p.is_file(), f"Missing asset: {p}"

    css_txt = css_path.read_text(encoding="utf-8")
    clean_css = re.sub(r"/\*.*?\*/", "", css_txt, flags=re.S)
    assert css_txt.count("/*") == css_txt.count("*/")
    assert clean_css.count("{") == clean_css.count("}")
    depth = 0
    for ch in clean_css:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            assert depth >= 0
    assert depth == 0

    defined_vars = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", clean_css))
    used_vars = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", clean_css))
    assert used_vars - defined_vars == set(), f"Undefined CSS vars: {used_vars - defined_vars}"
    assert "backdrop-filter" not in clean_css.lower()
    assert not re.search(r"background-attachment\s*:\s*fixed", clean_css, flags=re.I)

    seeding_txt = seeding_path.read_text(encoding="utf-8")
    assert "window.DthSeedingScripts" in seeding_txt or "global.DthSeedingScripts" in seeding_txt
    topic_ids = re.findall(r'\bid:\s*"([a-z0-9_]+)"', seeding_txt)
    assert len(topic_ids) == 12, f"Expected 12 seeding topics, got {len(topic_ids)}"

    # Wave 3 Storefront DOM contract: #dthTrendingPackagesMount removed while SmartClipboard & Bundles stay active
    index_html = (PROJECT_ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    assert 'id="dthTrendingPackagesMount"' not in index_html
    assert 'id="dthSmartClipboardMount"' in index_html
    assert 'id="dthBundlesShowcaseMount"' in index_html

    trending_txt = trending_path.read_text(encoding="utf-8")
    assert 'fetch("/api/public/trending-packages"' not in trending_txt
    assert "mountBundles" in trending_txt and "/api/public/bundles" in trending_txt
