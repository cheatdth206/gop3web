"""Tests for Feature 90: Offline-First Customer Handbook (/so-tay & /so-tay/*)."""

from __future__ import annotations

import json
from pathlib import Path

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.customer_handbook import HANDBOOK_BUILD_REV, HANDBOOK_CACHE_NAME, load_customer_handbook

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_handbook_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["offline_customer_handbook"] is False
    monkeypatch.delenv("FEATURE_OFFLINE_CUSTOMER_HANDBOOK", raising=False)
    assert is_feature_enabled("offline_customer_handbook") is False

    client = app_mod.app.test_client()
    assert client.get("/so-tay").status_code == 404
    assert client.get("/so-tay/dat-don").status_code == 404

    # /offline hides handbook CTA while flag is off
    off_html = client.get("/offline").get_data(as_text=True)
    assert 'href="/so-tay"' not in off_html

    monkeypatch.setenv("FEATURE_OFFLINE_CUSTOMER_HANDBOOK", "true")
    assert is_feature_enabled("offline_customer_handbook") is True


def test_static_handbook_json_and_illustrations_exist():
    json_path = PROJECT_ROOT / "content" / "customer_handbook.json"
    assert json_path.is_file()
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    slugs = [s["slug"] for s in raw["sections"]]
    assert slugs == ["dat-don", "quet-vietqr", "tra-cuu-don", "checklist-buff", "faq", "ho-tro"]

    hb = load_customer_handbook()
    assert hb["cache_name"] == HANDBOOK_CACHE_NAME
    for sec in hb["sections"]:
        img = sec.get("image")
        if img:
            rel = img["src"].lstrip("/")
            assert (PROJECT_ROOT / rel).is_file(), f"Missing handbook image: {rel}"


def test_handbook_routes_and_offline_page_link_when_enabled(monkeypatch):
    monkeypatch.setenv("FEATURE_OFFLINE_CUSTOMER_HANDBOOK", "true")
    client = app_mod.app.test_client()

    r = client.get("/so-tay")
    assert r.status_code == 200
    assert "public" in (r.headers.get("Cache-Control") or "")
    assert r.headers.get("X-Handbook-Revision")
    html = r.get_data(as_text=True)

    for expected in (
        "Hướng dẫn đặt đơn nhanh",
        "Cách quét VietQR đối soát tự động",
        "Cách tra cứu &amp; theo dõi tiến độ đơn",
        "Checklist chọn gói buff an toàn &amp; chuẩn nhất",
        "Câu hỏi thường gặp",
        "Hotline &amp; Kênh hỗ trợ chính thức",
        "Đang offline — nội dung đã lưu sẵn",
        "Lưu sổ tay để dùng offline",
        'id="btnSaveHandbookOffline"',
        'id="handbookOfflineBadge"',
        "/static/images/handbook/order-flow.svg",
        "/static/images/handbook/vietqr-guide.svg",
        "/static/images/handbook/order-track.svg",
        "js/handbook_offline.js",
        "js/ux_upgrade.js",
    ):
        assert expected in html, f"Missing expected handbook markup: {expected}"

    # Sub-route /so-tay/<slug> works and unknown slug returns 404
    r_sub = client.get("/so-tay/quet-vietqr")
    assert r_sub.status_code == 200
    assert "Cách quét VietQR đối soát tự động" in r_sub.get_data(as_text=True)
    assert client.get("/so-tay/khong-ton-tai").status_code == 404

    # /offline provides link back to /so-tay when feature enabled
    off = client.get("/offline")
    assert off.status_code == 200
    off_html = off.get_data(as_text=True)
    assert 'href="/so-tay"' in off_html
    assert "Sổ tay" in off_html


def test_service_worker_handbook_precache_and_cache_first_rules():
    sw = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
    for token in (
        f"HANDBOOK_BUILD_REV = '{HANDBOOK_BUILD_REV}'",
        "HANDBOOK_CACHE",
        "HANDBOOK_PRECACHE_URLS",
        "'/so-tay'",
        "'/so-tay/dat-don'",
        "'/so-tay/quet-vietqr'",
        "'/static/images/handbook/order-flow.svg'",
        "isHandbookRoute",
        "handbookCacheFirst",
        "offlineFallbackResponse",
    ):
        assert token in sw, f"Missing SW handbook rule: {token}"
