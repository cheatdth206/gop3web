"""Tests for Item G (PWA manifest, SW rules, offline page, Web Push subscribe + 404/410 dead-endpoint pruning)."""

from __future__ import annotations

import json
import re
import secrets
from pathlib import Path

import app as app_mod
import models
from services.web_push import hash_endpoint, notify_order_status_changed, notify_review_reply

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_manifest_webmanifest_valid_and_complete():
    client = app_mod.app.test_client()
    resp = client.get("/manifest.webmanifest")
    assert resp.status_code == 200
    assert "application/manifest+json" in resp.content_type
    data = json.loads(resp.get_data(as_text=True))

    for key in ("id", "name", "short_name", "start_url", "scope", "display", "orientation", "theme_color", "background_color", "icons", "screenshots"):
        assert key in data, f"Missing manifest field: {key}"
    assert data["display"] == "standalone"

    sizes = {i["sizes"] for i in data["icons"]}
    purposes = {i.get("purpose", "") for i in data["icons"]}
    assert "192x192" in sizes and "512x512" in sizes
    assert "maskable" in purposes
    factors = {s.get("form_factor") for s in data["screenshots"]}
    assert {"narrow", "wide"}.issubset(factors)

    # Confirm all referenced icon and screenshot PNGs actually exist on disk
    for asset in data["icons"] + data["screenshots"]:
        rel = asset["src"].lstrip("/")
        assert (PROJECT_ROOT / rel).is_file(), f"Missing PWA asset: {rel}"


def test_offline_page_and_service_worker_never_cache_guards():
    client = app_mod.app.test_client()
    off = client.get("/offline")
    assert off.status_code == 200
    off_html = off.get_data(as_text=True)
    assert "ngoại tuyến" in off_html.lower()
    assert re.search(r'<body[^>]*style="box-sizing:border-box;', off_html)
    assert re.search(r'<main[^>]*style="box-sizing:border-box;', off_html)

    sw = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
    for must_bypass in ("'/admin'", "'/api/auth'", "'/api/auth/zalo'", "set-cookie", "API_TIMEOUT_MS = 3000", "IMAGE_MAX_ENTRIES", "IMAGE_MAX_AGE_MS", "'/offline'"):
        assert must_bypass in sw, f"Missing SW guard/config: {must_bypass}"


def test_web_push_subscribe_dedup_and_dead_endpoint_pruning(monkeypatch):
    client = app_mod.app.test_client()
    ep_live = f"https://fcm.googleapis.com/fcm/send/live_{secrets.token_hex(8)}"
    ep_dead = f"https://fcm.googleapis.com/fcm/send/dead_{secrets.token_hex(8)}"

    # Reject non-HTTPS endpoint
    r_bad = client.post(
        "/api/push/subscribe",
        json={"endpoint": "http://insecure.local/push", "keys": {"p256dh": "A" * 32, "auth": "B" * 16}},
    )
    assert r_bad.status_code == 400

    # Subscribe two endpoints + verify idempotent upsert on duplicate endpoint
    for ep in (ep_live, ep_live, ep_dead):
        r = client.post(
            "/api/push/subscribe",
            json={"endpoint": ep, "keys": {"p256dh": "P256DH_KEY_" + "A" * 24, "auth": "AUTH_KEY_123456"}},
        )
        assert r.status_code == 200

    # Mock transport: live returns 201, dead returns 410 Gone -> must auto-delete dead from DB
    monkeypatch.setenv("VAPID_PUBLIC_KEY", "TEST_VAPID_PUB")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "TEST_VAPID_PRIV")

    def fake_transport(sub, payload_json, vapid_cfg):
        return 410 if sub.endpoint == ep_dead else 201

    res1 = notify_order_status_changed("ORD123", "Hoàn tất", transport=fake_transport)
    assert res1["ok"] is True
    assert res1["sent"] >= 1
    assert res1["pruned_dead"] >= 1

    # Confirm dead endpoint was removed and live endpoint remains
    db = models.SessionLocal()
    try:
        assert db.get(models.PushSubscription, hash_endpoint(ep_dead)) is None
        assert db.get(models.PushSubscription, hash_endpoint(ep_live)) is not None
    finally:
        db.close()

    # Scenario #2: review reply push
    res2 = notify_review_reply("ORD123", transport=fake_transport)
    assert res2["ok"] is True
    assert res2["sent"] >= 1

    # Unsubscribe live endpoint cleanly
    r_unsub = client.post("/api/push/unsubscribe", json={"endpoint": ep_live})
    assert r_unsub.status_code == 200


def test_sw_registration_in_shared_ux_script_and_local_gzip_compression(monkeypatch):
    import gzip

    ux_js = (PROJECT_ROOT / "static" / "js" / "ux_upgrade.js").read_text(encoding="utf-8")
    assert "navigator.serviceWorker.register" in ux_js
    assert "/static/sw.js" in ux_js

    # Public routes /tra-cuu, /danh-gia, /dang-nhap all include ux_upgrade.js (activating SW on direct landing)
    client = app_mod.app.test_client()
    for path in ("/tra-cuu", "/danh-gia", "/dang-nhap"):
        html = client.get(path).get_data(as_text=True)
        assert "js/ux_upgrade.js" in html

    # Gzip compression active locally when Accept-Encoding: gzip is advertised, and skipped without it or on Vercel
    monkeypatch.delenv("VERCEL", raising=False)
    r_plain = client.get("/danh-gia")
    assert r_plain.status_code == 200
    assert "Content-Encoding" not in r_plain.headers
    assert "Vary" not in r_plain.headers

    r_gz = client.get("/danh-gia", headers={"Accept-Encoding": "gzip, deflate"})
    assert r_gz.status_code == 200
    assert r_gz.headers.get("Content-Encoding") == "gzip"
    assert "Accept-Encoding" in (r_gz.headers.get("Vary") or "")
    assert len(r_gz.data) < len(r_plain.data)
    assert "Đánh Giá" in gzip.decompress(r_gz.data).decode("utf-8")

    # Static CSS also compresses locally when Accept-Encoding: gzip is sent
    r_css_gz = client.get("/static/css/style.css", headers={"Accept-Encoding": "gzip"})
    assert r_css_gz.status_code == 200
    assert r_css_gz.headers.get("Content-Encoding") == "gzip"
    assert len(r_css_gz.data) < 120_000

    # RFC 9110: 206 Partial Content MUST NOT be gzipped (would corrupt Content-Range)
    r_206 = client.get("/static/css/style.css", headers={"Accept-Encoding": "gzip", "Range": "bytes=0-1023"})
    assert r_206.status_code == 206
    assert "Content-Encoding" not in r_206.headers
    assert len(r_206.data) == 1024

    # RFC 9110: Accept-Encoding: gzip;q=0 MUST NOT receive gzip encoding
    r_q0 = client.get("/danh-gia", headers={"Accept-Encoding": "gzip;q=0, identity;q=1"})
    assert r_q0.status_code == 200
    assert "Content-Encoding" not in r_q0.headers

    # Theme head preload URL must match @font-face URL in tokens.css (no double font download)
    theme_head = (PROJECT_ROOT / "templates" / "partials" / "theme_head.html").read_text(encoding="utf-8")
    tokens_css = (PROJECT_ROOT / "static" / "css" / "tokens.css").read_text(encoding="utf-8")
    assert "fonts/noto-serif-vietnamese.woff2')" in theme_head
    assert 'url("/static/fonts/noto-serif-vietnamese.woff2")' in tokens_css

    # On Vercel, Flask skips app-level gzip so Edge CDN handles Brotli/gzip with 0 Vary
    monkeypatch.setenv("VERCEL", "1")
    r_vercel = client.get("/danh-gia", headers={"Accept-Encoding": "gzip"})
    assert r_vercel.status_code == 200
    assert "Content-Encoding" not in r_vercel.headers
