"""Tests for Feature 84: Bank App Deep Links, Full-Screen VietQR, and /don-hang/<id>?token=xxx Share Links."""

from __future__ import annotations

import secrets

import app as app_mod
import models
from config.bank_deeplinks import BANK_DEEPLINKS, IOS_FALLBACK_TIMEOUT_MS, get_bank_deeplinks
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.order_lookup_service import (
    WHITELIST_KEYS,
    build_order_share_token,
    build_order_share_url,
    reset_lookup_rate_limits,
    verify_order_share_token,
)


def test_deeplink_feature_flag_and_bank_registry(monkeypatch):
    assert DEFAULT_FEATURES["bank_and_order_deeplinks"] is False
    monkeypatch.delenv("FEATURE_BANK_AND_ORDER_DEEPLINKS", raising=False)
    assert is_feature_enabled("bank_and_order_deeplinks") is False

    monkeypatch.setenv("FEATURE_BANK_AND_ORDER_DEEPLINKS", "true")
    assert is_feature_enabled("bank_and_order_deeplinks") is True

    assert IOS_FALLBACK_TIMEOUT_MS == 800
    banks = get_bank_deeplinks()
    assert len(banks) >= 5
    by_id = {b["id"]: b for b in banks}
    assert by_id["vietcombank"]["ios_scheme"] == "vietcombank://"
    assert by_id["mbbank"]["ios_scheme"] == "mbbank://"
    for b in banks:
        assert b["ios_scheme"].endswith("://")
        assert b["ios_store_url"].startswith("https://apps.apple.com/")
        assert b["android_store_url"].startswith("https://play.google.com/")
        assert b["android_intent_url"].startswith("intent://#Intent;")
        assert f"package={b['android_package']};" in b["android_intent_url"]
        assert "S.browser_fallback_url=" in b["android_intent_url"]


def test_don_hang_tokenized_share_link_and_deeplink_ui(monkeypatch):
    models.init_db(force=True)
    reset_lookup_rate_limits()
    oid = f"DL{secrets.token_hex(4).upper()}"
    raw_tok = secrets.token_hex(16)

    db = models.SessionLocal()
    try:
        order = models.Order(
            order_id=oid,
            service_type="hotlike",
            package_name="Gói 5.000 Hot Liên Quân",
            amount=50000,
            status="PENDING",
            zalo="0912345678",
            token=raw_tok,
            qr_url=f"https://img.vietqr.io/image/970454-0912345678-compact2.png?amount=50000&addInfo={oid}",
        )
        db.add(order)
        db.commit()

        share_tok = build_order_share_token(order)
        assert len(share_tok) == 32
        assert share_tok != raw_tok
        assert verify_order_share_token(order, share_tok) is True
        assert verify_order_share_token(order, "wrong-token-1234567890") is False

        share_url = build_order_share_url(order, "https://dth206.vercel.app")
        assert share_url == f"https://dth206.vercel.app/don-hang/{oid}?token={share_tok}"

        client = app_mod.app.test_client()

        # Flag False -> token MUST NOT unlock SSR order and deep-link UI stays hidden
        monkeypatch.delenv("FEATURE_BANK_AND_ORDER_DEEPLINKS", raising=False)
        r_off = client.get(f"/don-hang/{oid}?token={share_tok}")
        assert r_off.status_code == 200
        html_off = r_off.get_data(as_text=True)
        assert "Gói 5.000 Hot Liên Quân" not in html_off
        assert "bank_deeplinks.js" not in html_off

        # Flag True -> invalid token still does NOT unlock (no sequential ID leakage)
        monkeypatch.setenv("FEATURE_BANK_AND_ORDER_DEEPLINKS", "true")
        r_bad = client.get(f"/don-hang/{oid}?token=invalid_token_abcdef123456")
        assert r_bad.status_code == 200
        assert "Gói 5.000 Hot Liên Quân" not in r_bad.get_data(as_text=True)

        # Flag True + valid share token -> opens directly (e.g. from Telegram) with OG preview + deep-link buttons
        r_ok = client.get(f"/don-hang/{oid}?token={share_tok}")
        assert r_ok.status_code == 200
        assert "no-store" in (r_ok.headers.get("Cache-Control") or "")
        html_ok = r_ok.get_data(as_text=True)
        for expected in (
            f"Đơn hàng #{oid}",
            "Gói 5.000 Hot Liên Quân",
            'property="og:title"',
            "Mở app ngân hàng",
            "Mở VietQR",
            "Chia sẻ link đơn",
            "Tải ảnh QR",
            "bank_deeplinks.js",
            f"/don-hang/{oid}?token={share_tok}",
        ):
            assert expected in html_ok, f"Missing '{expected}' in /don-hang/{oid}?token=..."

        # Lookup API keeps WHITELIST_KEYS strictly intact on `order` and exposes sibling `share_url` + `qr_url`
        r_api = client.post("/api/tra-cuu", json={"order_code": oid, "phone": "0912345678"})
        assert r_api.status_code == 200
        body = r_api.get_json()
        assert set(body["order"].keys()) == set(WHITELIST_KEYS)
        assert "token" not in body["order"]
        assert body["share_url"].endswith(f"/don-hang/{oid}?token={share_tok}")
        assert body["qr_url"].startswith("https://img.vietqr.io/")

        db.delete(order)
        db.commit()
    finally:
        db.close()
