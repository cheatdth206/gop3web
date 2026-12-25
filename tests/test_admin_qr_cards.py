"""Tests for Feature 83: Printable A6 QR Catalog Cards (/admin/qr-cards & /dat-hang/<slug>)."""

from __future__ import annotations

import base64
import io

from PIL import Image

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.qr_catalog_cards import generate_qr_png_data_url, get_qr_catalog_services


def test_qr_cards_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["admin_qr_cards"] is False
    monkeypatch.delenv("FEATURE_ADMIN_QR_CARDS", raising=False)
    assert is_feature_enabled("admin_qr_cards") is False

    monkeypatch.setenv("FEATURE_ADMIN_QR_CARDS", "true")
    assert is_feature_enabled("admin_qr_cards") is True


def test_qr_png_data_url_is_high_contrast_black_on_white_with_quiet_zone():
    data_url = generate_qr_png_data_url("https://dth206.vercel.app/dat-hang/tang-hot-lien-quan?src=qr")
    assert data_url.startswith("data:image/png;base64,")
    raw = base64.b64decode(data_url.split(",", 1)[1])
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    w, h = img.size
    assert w == h and w >= 300

    # Strict high contrast: ONLY pure black and pure white pixels (no background image / noise)
    colors = {c for _, c in img.getcolors(maxcolors=256) or []}
    assert colors == {(0, 0, 0), (255, 255, 255)}, f"Unexpected QR colors: {colors}"

    # Verify white quiet-zone border on all 4 corners
    for pt in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        assert img.getpixel(pt) == (255, 255, 255)


def test_admin_qr_cards_auth_and_feature_flag_gating(monkeypatch):
    client = app_mod.app.test_client()

    # Unauthenticated -> redirects HTML to /admin/login, 401 on API
    monkeypatch.setenv("FEATURE_ADMIN_QR_CARDS", "true")
    r_unauth = client.get("/admin/qr-cards")
    assert r_unauth.status_code == 302
    assert "/admin/login" in (r_unauth.headers.get("Location") or "")
    assert client.post("/api/admin/qr-cards/generate", json={}).status_code == 401

    # Authenticated admin session, flag False -> 404 on both route & API
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-qr-admin")
    assert client.post("/api/admin/login", json={"password": "qa-qr-admin"}).status_code == 200
    check = client.get("/api/admin/check-auth")
    assert check.status_code == 200
    headers = {"X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": check.get_json()["csrf_token"]}
    monkeypatch.delenv("FEATURE_ADMIN_QR_CARDS", raising=False)
    assert client.get("/admin/qr-cards").status_code == 404
    assert client.post("/api/admin/qr-cards/generate", json={}, headers=headers).status_code == 404

    # Authenticated admin, flag True -> 200 with full A6 print sheet + checkboxes + buttons
    monkeypatch.setenv("FEATURE_ADMIN_QR_CARDS", "true")
    r_ok = client.get("/admin/qr-cards")
    assert r_ok.status_code == 200
    assert "no-store" in (r_ok.headers.get("Cache-Control") or "")
    html = r_ok.get_data(as_text=True)

    for expected in (
        "Thẻ QR Catalog In Dán",
        "Chọn tất cả",
        "Xem trước",
        "Tải PDF",
        "Quét để đặt ngay",
        "size: 105mm 148mm;",
        "width: 54mm;",
        "grid-template-columns: repeat(2, minmax(0, 1fr));",
        "window.print()",
        "data:image/png;base64,",
        "/dat-hang/tang-hot-lien-quan?src=qr",
    ):
        assert expected in html, f"Missing expected content in /admin/qr-cards: {expected}"

    # API generation filters by selected slugs cleanly
    r_api = client.post(
        "/api/admin/qr-cards/generate",
        json={"slugs": ["tang-hot-lien-quan", "locket-gold"]},
        headers=headers,
    )
    assert r_api.status_code == 200
    payload = r_api.get_json()
    assert payload["ok"] is True
    assert payload["count"] == 2
    slugs = {c["slug"] for c in payload["cards"]}
    assert slugs == {"tang-hot-lien-quan", "locket-gold"}
    for card in payload["cards"]:
        assert card["order_url"].endswith(f"/dat-hang/{card['slug']}?src=qr")
        assert card["qr_data_url"].startswith("data:image/png;base64,")


def test_dat_hang_slug_routes_resolve_for_every_qr_catalog_item():
    client = app_mod.app.test_client()
    items = get_qr_catalog_services(include_qr=False)
    assert len(items) >= 5

    for item in items:
        resp = client.get(item["order_path"])
        assert resp.status_code in (200, 302), f"Broken QR target {item['order_path']}: {resp.status_code}"
        if resp.status_code == 302:
            loc = resp.headers.get("Location") or ""
            assert "src=qr" in loc

    assert client.get("/dat-hang/khong-ton-tai-slug-xyz?src=qr").status_code == 404
