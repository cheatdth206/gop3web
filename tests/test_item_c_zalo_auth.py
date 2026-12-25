"""Comprehensive security & E2E tests for Item C (Zalo Login OAuth v4 + Shared Session)."""

from __future__ import annotations

import hashlib
import re
import secrets
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import app as app_mod
import models
from routes.auth import UNIFIED_LOGIN_ERROR, _reset_auth_rate_limits
from services.auth_providers import AuthIdentity, AuthProviderError, ZaloAuthProvider
from services.auth_session import get_session_cookie_name

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ORIGIN = {"Origin": "http://localhost"}


def test_auth_css_has_zero_hex():
    css = (PROJECT_ROOT / "static" / "css" / "auth.css").read_text(encoding="utf-8")
    clean = re.sub(r"/\*[\s\S]*?\*/", "", css)
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b", clean) == []


def test_zalo_routes_disabled_and_redirect_gracefully(monkeypatch):
    _reset_auth_rate_limits()
    client = app_mod.app.test_client()

    # Browser redirect to /dang-nhap?next=...
    r_start = client.get("/api/auth/zalo?next=/track")
    assert r_start.status_code == 302
    assert r_start.headers["Location"].endswith("/dang-nhap?next=%2Ftrack")

    # API JSON returns 410 Gone
    r_api = client.get("/api/auth/zalo", headers={"Accept": "application/json"})
    assert r_api.status_code == 410
    assert r_api.get_json()["ok"] is False

    r_cb = client.get("/api/auth/zalo/callback?code=fake&state=wrong")
    assert r_cb.status_code == 302
    assert r_cb.headers["Location"].endswith("/dang-nhap")

    r_cb_api = client.get("/api/auth/zalo/callback?code=fake&state=wrong", headers={"Accept": "application/json"})
    assert r_cb_api.status_code == 410
    assert r_cb_api.get_json()["ok"] is False


def test_email_code_dev_fallback_one_time_and_no_secret_in_client_assets(monkeypatch):
    _reset_auth_rate_limits()
    monkeypatch.delenv("EMAIL_PROVIDER_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.setenv("ZALO_APP_SECRET", "SENTINEL_ZALO_SECRET_NEVER_EXPOSE")

    client = app_mod.app.test_client()
    # Login page renders cleanly, NEVER exposes "Chế độ dev", removes Zalo login, and NEVER leaks ZALO_APP_SECRET
    login_html = client.get("/dang-nhap").get_data(as_text=True)
    assert "Đăng nhập bằng Zalo" not in login_html
    assert "btnZaloLogin" not in login_html
    assert "Chế độ dev" not in login_html
    assert 'id="emailCodeForm"' not in login_html
    assert "SENTINEL_ZALO_SECRET_NEVER_EXPOSE" not in login_html

    # On production without mail provider, the code API returns 503 without leaking dev_mode/console
    monkeypatch.setenv("VERCEL", "1")
    req_prod = client.post("/api/auth/email-code/request", json={"email": "prod@example.com"}, headers=ORIGIN)
    assert req_prod.status_code == 503
    prod_json = req_prod.get_json()
    assert prod_json["ok"] is False
    assert "dev_mode" not in prod_json
    assert "console" not in str(prod_json).lower()
    monkeypatch.delenv("VERCEL", raising=False)

    # Request a code in local dev -> friendly message without leaking dev_mode/console
    from services import auth_providers
    sent = []
    monkeypatch.setattr(auth_providers.logger, "info", lambda msg, *args: sent.append(args))
    email = f"tester_{secrets.token_hex(6)}@example.com"
    req = client.post("/api/auth/email-code/request", json={"email": email}, headers=ORIGIN)
    assert req.status_code == 200
    req_json = req.get_json()
    assert req_json["ok"] is True
    assert "dev_mode" not in req_json
    assert "console" not in req_json["message"].lower()

    # When a real email provider (e.g. Resend/SMTP) is configured, login page shows email form cleanly without dev pill
    monkeypatch.setenv("EMAIL_PROVIDER_API_KEY", "re_test_key_123456")
    login_html_enabled = client.get("/dang-nhap").get_data(as_text=True)
    assert 'id="emailCodeForm"' in login_html_enabled
    assert "Chế độ dev" not in login_html_enabled
    assert 'inputmode="email"' in login_html_enabled
    assert 'autocapitalize="none"' in login_html_enabled
    assert 'autocorrect="off"' in login_html_enabled
    assert 'spellcheck="false"' in login_html_enabled
    assert 'id="dthMobileStickyBar"' in login_html_enabled
    monkeypatch.delenv("EMAIL_PROVIDER_API_KEY", raising=False)

    # Ensure the code is NOT stored in clear in DB (only a 64-hex keyed hash)
    code = sent[-1][1]
    assert re.fullmatch(r"[0-9]{6}", code) and code not in str(req_json)
    db = models.SessionLocal()
    try:
        row = db.query(models.AuthLoginChallenge).filter_by(email=email).one()
        assert len(row.code_hash) == 64 and code not in row.code_hash
    finally:
        db.close()

    v1 = client.post("/api/auth/code/verify", json={"code": code}, headers=ORIGIN)
    assert v1.status_code == 200
    assert client.get("/api/auth/me").get_json()["authenticated"] is True

    # Replay of the same code fails
    assert client.post("/api/auth/code/verify", json={"code": code}, headers=ORIGIN).status_code == 410

    # Logout clears session
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").get_json()["authenticated"] is False

    # Verify static JS/CSS bundle has zero occurrences of ZALO_APP_SECRET
    for folder in ("static/js", "static/css"):
        for f in (PROJECT_ROOT / folder).rglob("*"):
            if f.is_file():
                assert "ZALO_APP_SECRET" not in f.read_text(encoding="utf-8", errors="ignore")


def test_code_email_template_and_login_bundle(monkeypatch):
    from services.auth_providers import _build_code_email_html, _build_code_email_text

    html_body = _build_code_email_html("042137", "user+<tag>@example.com")
    text_body = _build_code_email_text("042137", "user+test@example.com")
    assert "Mã đăng nhập" in html_body
    assert "042137" in html_body and "042137" in text_body
    assert "Hiệu lực 10 phút" in html_body
    assert "<tag>" not in html_body
    assert "&lt;tag&gt;" in html_body
    assert "DTHub" in text_body

    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.delenv("EMAIL_PROVIDER_API_KEY", raising=False)
    client = app_mod.app.test_client()

    r_next = client.get("/dang-nhap?next=/tra-cuu")
    assert r_next.status_code == 200
    html = r_next.get_data(as_text=True)
    assert "Đăng nhập bằng Zalo" not in html
    assert "btnZaloLogin" not in html
    assert "css/login_bundle.css" in html
    assert '<link rel="stylesheet" href="/static/css/theme-anime-giay.css' not in html
    assert "data-anime-paper-css=" in html
    assert "Chế độ dev" not in html
    assert 'id="dthMobileStickyBar"' in html

    # Verify theme.js fixes: aria-pressed strictly dark, aria-label names current theme
    theme_js = (PROJECT_ROOT / "static" / "js" / "theme.js").read_text(encoding="utf-8")
    assert 'String(mode === "dark")' in theme_js
    assert "Chuyển sang giao diện sáng" in theme_js
    assert "Chuyển sang giao diện tối" in theme_js
    assert "Chuyển sang giao diện giấy Anime" in theme_js
    assert 'button.setAttribute("aria-label", actionLabel)' in theme_js
    assert "button.dataset.themeState = mode" in theme_js

    # Verify tma_bridge.js fixes: timeout, retry button, fallback on failure, only hide Zalo when isInsideTma()
    tma_js = (PROJECT_ROOT / "static" / "js" / "tma_bridge.js").read_text(encoding="utf-8")
    assert "AbortController" in tma_js
    assert "btnTmaRetry" in tma_js
    assert "toggleZaloVisibility(inTma);" in tma_js
    assert "toggleZaloVisibility(false, { preserveTmaBox: true });" in tma_js



