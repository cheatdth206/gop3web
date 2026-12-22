"""Tests for Feature 85: Dynamic 1200x630 Open Graph PNG images (/api/og) & metadata."""

from __future__ import annotations

import io
import json
from pathlib import Path

from PIL import Image

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.og_image import OG_HEIGHT, OG_MAX_TEXT_LEN, OG_WIDTH, sanitize_og_text

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_dynamic_og_feature_flag_and_sanitizer(monkeypatch):
    assert DEFAULT_FEATURES["dynamic_og_image"] is False
    monkeypatch.delenv("FEATURE_DYNAMIC_OG_IMAGE", raising=False)
    assert is_feature_enabled("dynamic_og_image") is False

    monkeypatch.setenv("FEATURE_DYNAMIC_OG_IMAGE", "true")
    assert is_feature_enabled("dynamic_og_image") is True

    # Sanitizer strips HTML tags, control chars, escapes unsafe chars, and caps at 90 chars
    dirty = "<script>alert(1)</script>Tăng   Độ Hot\n\tLiên Quân & Buff TikTok " + ("siêu tốc " * 20)
    clean = sanitize_og_text(dirty)
    assert "<script>" not in clean
    assert len(clean) <= OG_MAX_TEXT_LEN
    assert clean.endswith("…")
    assert "&amp;" in clean


def test_api_og_endpoint_gating_png_dimensions_and_cache_headers(monkeypatch):
    client = app_mod.app.test_client()

    # Flag False -> 404
    monkeypatch.delenv("FEATURE_DYNAMIC_OG_IMAGE", raising=False)
    assert client.get("/api/og?title=Test").status_code == 404

    # Flag True -> 200 valid 1200x630 PNG with Edge Cache headers
    monkeypatch.setenv("FEATURE_DYNAMIC_OG_IMAGE", "true")
    long_title = "Tăng Độ Hot Liên Quân Mobile & Thả Tim Khoảnh Khắc Siêu Tốc Theo UID Tự Động 24/7 Giá Rẻ Nhất 2026"
    resp = client.get(
        "/api/og",
        query_string={
            "title": long_title,
            "subtitle": "Bảo hành minh bạch, thanh toán VietQR tự động 24/7 tại DTHub.",
            "price": "Từ 3.200đ",
            "type": "service",
        },
    )
    assert resp.status_code == 200
    assert resp.content_type == "image/png"
    cc = resp.headers.get("Cache-Control") or ""
    assert "s-maxage=86400" in cc
    assert "stale-while-revalidate" in cc
    assert "Set-Cookie" not in resp.headers
    assert "Vary" not in resp.headers

    img = Image.open(io.BytesIO(resp.data))
    assert img.size == (OG_WIDTH, OG_HEIGHT)
    assert img.format == "PNG"
    # Verify non-empty rendered image (> 15KB for rich 1200x630 gradient + text + price card)
    assert len(resp.data) > 15_000


def test_dynamic_og_metadata_wired_across_service_order_and_tool_pages(monkeypatch):
    client = app_mod.app.test_client()
    routes_to_check = [
        ("/dich-vu/tang-hot-lien-quan", "type=service"),
        ("/dich-vu/locket-gold", "type=service"),
        ("/tra-cuu", "type=order"),
        ("/track", "type=order"),
        ("/kiem-tra-shadowban-tiktok", "type=tool"),
        ("/tinh-thu-nhap-kenh", "type=tool"),
        ("/cham-diem-kenh-tiktok", "type=tool"),
    ]

    # Flag False -> static fallback image, no /api/og
    monkeypatch.delenv("FEATURE_DYNAMIC_OG_IMAGE", raising=False)
    for path, _ in routes_to_check:
        r_off = client.get(path)
        assert r_off.status_code == 200
        html_off = r_off.get_data(as_text=True)
        assert "/api/og?" not in html_off

    # Flag True -> /api/og?... + 1200x630 + twitter:card summary_large_image
    monkeypatch.setenv("FEATURE_DYNAMIC_OG_IMAGE", "true")
    for path, expected_type in routes_to_check:
        r_on = client.get(path)
        assert r_on.status_code == 200
        html_on = r_on.get_data(as_text=True)
        assert "/api/og?" in html_on, f"Missing /api/og on {path}"
        assert expected_type in html_on, f"Missing {expected_type} on {path}"
        assert 'name="twitter:card" content="summary_large_image"' in html_on, f"Missing summary_large_image on {path}"
        assert 'property="og:image:width" content="1200"' in html_on
        assert 'property="og:image:height" content="630"' in html_on


def test_vercel_json_configures_edge_cache_for_api_og():
    cfg = json.loads((PROJECT_ROOT / "vercel.json").read_text(encoding="utf-8"))
    og_rules = [r for r in cfg.get("headers", []) if r.get("source") == "/api/og"]
    assert len(og_rules) == 1
    cc = {h["key"].lower(): h["value"] for h in og_rules[0]["headers"]}.get("cache-control", "")
    assert "s-maxage=86400" in cc
    assert "stale-while-revalidate" in cc
