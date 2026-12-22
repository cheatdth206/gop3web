"""Tests for Feature 86: Shared Web Share API component, secret URL stripping, Telegram/Zalo quick share."""

from __future__ import annotations

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.share_utils import (
    build_telegram_share_url,
    build_zalo_share_url,
    sanitize_share_url,
)


def test_web_share_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["web_share_api"] is False
    monkeypatch.delenv("FEATURE_WEB_SHARE_API", raising=False)
    assert is_feature_enabled("web_share_api") is False

    monkeypatch.setenv("FEATURE_WEB_SHARE_API", "true")
    assert is_feature_enabled("web_share_api") is True


def test_sanitize_share_url_strips_secret_tokens_and_pii():
    dirty = (
        "https://dth206.vercel.app/don-hang/HL2601"
        "?order=HL2601&token=secret_tok_123&access_token=abc&phone=0912345678&at=admin_tok&sig=deadbeef&src=qr"
        "#tgWebAppData=secret_payload"
    )
    clean = sanitize_share_url(dirty)
    assert "token=" not in clean
    assert "access_token=" not in clean
    assert "phone=" not in clean
    assert "at=" not in clean
    assert "sig=" not in clean
    assert "tgWebAppData" not in clean
    assert "order=HL2601" in clean
    assert "src=qr" in clean

    tg = build_telegram_share_url(dirty, "Xem đơn DTHub")
    assert tg.startswith("https://t.me/share/url?")
    assert "secret_tok_123" not in tg
    assert "0912345678" not in tg

    zalo = build_zalo_share_url(dirty, "Xem đơn DTHub")
    assert zalo.startswith("https://zalo.me/share?")
    assert "secret_tok_123" not in zalo
    assert "0912345678" not in zalo


def test_share_button_placed_across_service_order_lookup_and_tools(monkeypatch):
    client = app_mod.app.test_client()
    routes = (
        "/dich-vu/tang-hot-lien-quan",
        "/kiem-tra-shadowban-tiktok",
        "/tinh-thu-nhap-kenh",
        "/cham-diem-kenh-tiktok",
        "/tra-cuu",
        "/track",
    )

    # Flag False -> ShareButton & script hidden everywhere
    monkeypatch.delenv("FEATURE_WEB_SHARE_API", raising=False)
    for path in routes:
        r_off = client.get(path)
        assert r_off.status_code == 200
        html_off = r_off.get_data(as_text=True)
        assert "js/web_share.js" not in html_off
        assert 'data-dth-share-widget="1"' not in html_off

    # Flag True -> ShareButton + Telegram/Zalo links + web_share.js emitted cleanly
    monkeypatch.setenv("FEATURE_WEB_SHARE_API", "true")
    for path in ("/dich-vu/tang-hot-lien-quan", "/kiem-tra-shadowban-tiktok", "/tinh-thu-nhap-kenh", "/cham-diem-kenh-tiktok"):
        r_on = client.get(path)
        assert r_on.status_code == 200
        html_on = r_on.get_data(as_text=True)
        assert "js/web_share.js" in html_on
        assert 'data-dth-share-widget="1"' in html_on
        assert "https://t.me/share/url?" in html_on
        assert "https://zalo.me/share?" in html_on

    # Order lookup & track load web_share.js and wire dynamic share rendering
    for path in ("/tra-cuu", "/track"):
        r_ord = client.get(path)
        assert r_ord.status_code == 200
        assert "js/web_share.js" in r_ord.get_data(as_text=True)
