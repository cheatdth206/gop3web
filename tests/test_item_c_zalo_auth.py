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


def test_auth_css_has_zero_hex():
    css = (PROJECT_ROOT / "static" / "css" / "auth.css").read_text(encoding="utf-8")
    clean = re.sub(r"/\*[\s\S]*?\*/", "", css)
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b", clean) == []


def test_zalo_start_returns_302_with_pkce_s256_and_httponly_cookie(monkeypatch):
    _reset_auth_rate_limits()
    monkeypatch.setenv("ZALO_APP_ID", "test_app_123")
    monkeypatch.setenv("ZALO_APP_SECRET", "super_secret_do_not_leak")
    monkeypatch.setenv("ZALO_REDIRECT_URI", "https://dth206.vercel.app/api/auth/zalo/callback")

    client = app_mod.app.test_client()
    resp = client.get("/api/auth/zalo?next=/track")
    assert resp.status_code == 302
    loc = resp.headers["Location"]
    parsed = urlparse(loc)
    assert parsed.scheme == "https"
    assert parsed.netloc == "oauth.zaloapp.com"
    assert parsed.path == "/v4/permission"
    qs = parse_qs(parsed.query)
    assert qs["app_id"] == ["test_app_123"]
    assert qs["redirect_uri"] == ["https://dth206.vercel.app/api/auth/zalo/callback"]
    assert qs["code_challenge_method"] == ["S256"]
    assert len(qs["state"][0]) == 64
    assert len(qs["code_challenge"][0]) >= 40
    set_cookie = resp.headers.get("Set-Cookie", "")
    assert "dth_zalo_pkce=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=Lax" in set_cookie
    assert "super_secret_do_not_leak" not in loc
    assert "super_secret_do_not_leak" not in set_cookie


def test_zalo_callback_wrong_state_returns_400_unified_error(monkeypatch):
    _reset_auth_rate_limits()
    monkeypatch.setenv("ZALO_APP_ID", "test_app_123")
    monkeypatch.setenv("ZALO_APP_SECRET", "super_secret_do_not_leak")
    monkeypatch.setenv("ZALO_REDIRECT_URI", "https://dth206.vercel.app/api/auth/zalo/callback")

    client = app_mod.app.test_client()
    resp = client.get("/api/auth/zalo/callback?code=fake&state=wrong")
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["ok"] is False
    assert body["error"] == UNIFIED_LOGIN_ERROR


def test_zalo_callback_user_cancel_redirects_gracefully_no_500():
    _reset_auth_rate_limits()
    client = app_mod.app.test_client()
    resp = client.get("/api/auth/zalo/callback?error=access_denied")
    assert resp.status_code == 302
    assert "/dang-nhap?error=cancelled" in resp.headers["Location"]


def test_zalo_full_flow_session_rotation_open_redirect_and_replay_rejection(monkeypatch):
    _reset_auth_rate_limits()
    monkeypatch.setenv("ZALO_APP_ID", "test_app_123")
    monkeypatch.setenv("ZALO_APP_SECRET", "super_secret_do_not_leak")
    monkeypatch.setenv("ZALO_REDIRECT_URI", "https://dth206.vercel.app/api/auth/zalo/callback")
    monkeypatch.setenv("SESSION_COOKIE_NAME", "dth_session")

    def fake_exchange(self, code: str, code_verifier: str) -> AuthIdentity:
        assert len(code_verifier) >= 43
        return AuthIdentity(
            provider="zalo",
            external_id="zalo_uid_998877",
            display_name="Nguyễn Văn A",
            avatar_url="https://s120-ava-talk.zadn.vn/demo.jpg",
        )

    monkeypatch.setattr(ZaloAuthProvider, "exchange_code", fake_exchange)

    client = app_mod.app.test_client()
    # Try open-redirect attack in ?next= -> must fall back to /tai-khoan
    start = client.get("/api/auth/zalo?next=https://evil.example/steal")
    assert start.status_code == 302
    state = parse_qs(urlparse(start.headers["Location"]).query)["state"][0]

    code_ok = f"valid_code_{secrets.token_hex(6)}"
    # First callback succeeds -> 302 to /tai-khoan + httpOnly shared session cookie
    cb1 = client.get(f"/api/auth/zalo/callback?code={code_ok}&state={state}")
    assert cb1.status_code == 302
    assert cb1.headers["Location"].endswith("/tai-khoan")
    sc = "\n".join(cb1.headers.getlist("Set-Cookie"))
    assert f"{get_session_cookie_name()}=" in sc
    assert "HttpOnly" in sc

    # Verify authenticated /api/auth/me & /tai-khoan
    me = client.get("/api/auth/me").get_json()
    assert me["authenticated"] is True
    assert me["user"]["display_name"] == "Nguyễn Văn A"
    assert me["user"]["provider"] == "zalo"

    acct = client.get("/tai-khoan")
    assert acct.status_code == 200
    assert "Nguyễn Văn A" in acct.get_data(as_text=True)

    # Second callback with SAME code/state MUST be rejected (400 replay guard)
    cb2 = client.get(f"/api/auth/zalo/callback?code={code_ok}&state={state}")
    assert cb2.status_code == 400
    assert cb2.get_json()["error"] == UNIFIED_LOGIN_ERROR

    # Even with a brand new state, replaying the SAME authorization code MUST be rejected (400)
    start2 = client.get("/api/auth/zalo?next=/tai-khoan")
    state2 = parse_qs(urlparse(start2.headers["Location"]).query)["state"][0]
    cb_replay_code = client.get(f"/api/auth/zalo/callback?code={code_ok}&state={state2}")
    assert cb_replay_code.status_code == 400


def test_zalo_upstream_timeout_returns_503_unified_message(monkeypatch):
    _reset_auth_rate_limits()
    monkeypatch.setenv("ZALO_APP_ID", "test_app_123")
    monkeypatch.setenv("ZALO_APP_SECRET", "super_secret_do_not_leak")
    monkeypatch.setenv("ZALO_REDIRECT_URI", "https://dth206.vercel.app/api/auth/zalo/callback")

    def boom(self, code: str, code_verifier: str):
        raise AuthProviderError("zalo_token_network_error", status_code=503)

    monkeypatch.setattr(ZaloAuthProvider, "exchange_code", boom)

    client = app_mod.app.test_client()
    start = client.get("/api/auth/zalo")
    state = parse_qs(urlparse(start.headers["Location"]).query)["state"][0]
    cb = client.get(f"/api/auth/zalo/callback?code=code_503_{secrets.token_hex(6)}&state={state}")
    assert cb.status_code == 503
    assert cb.get_json()["error"] == UNIFIED_LOGIN_ERROR


def test_magic_link_dev_fallback_one_time_and_no_secret_in_client_assets(monkeypatch):
    _reset_auth_rate_limits()
    monkeypatch.delenv("EMAIL_PROVIDER_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.setenv("ZALO_APP_SECRET", "SENTINEL_ZALO_SECRET_NEVER_EXPOSE")

    client = app_mod.app.test_client()
    # Login page renders cleanly, NEVER exposes "Chế độ dev", hides unconfigured email form, and NEVER leaks ZALO_APP_SECRET
    login_html = client.get("/dang-nhap").get_data(as_text=True)
    assert "Đăng nhập bằng Zalo" in login_html
    assert "Chế độ dev" not in login_html
    assert 'id="magicLinkForm"' not in login_html
    assert "SENTINEL_ZALO_SECRET_NEVER_EXPOSE" not in login_html

    # On production without mail provider, magic-link API returns 503 without leaking dev_mode/console
    monkeypatch.setenv("VERCEL", "1")
    req_prod = client.post("/api/auth/magic-link/request", json={"email": "prod@example.com"})
    assert req_prod.status_code == 503
    prod_json = req_prod.get_json()
    assert prod_json["ok"] is False
    assert "dev_mode" not in prod_json
    assert "console" not in str(prod_json).lower()
    monkeypatch.delenv("VERCEL", raising=False)

    # Request magic link in local dev -> friendly message without leaking dev_mode/console
    req = client.post("/api/auth/magic-link/request", json={"email": "tester@example.com"})
    assert req.status_code == 200
    req_json = req.get_json()
    assert req_json["ok"] is True
    assert "dev_mode" not in req_json
    assert "console" not in req_json["message"].lower()

    # When a real email provider (e.g. Resend/SMTP) is configured, login page shows email form cleanly without dev pill
    monkeypatch.setenv("EMAIL_PROVIDER_API_KEY", "re_test_key_123456")
    login_html_enabled = client.get("/dang-nhap").get_data(as_text=True)
    assert 'id="magicLinkForm"' in login_html_enabled
    assert "Chế độ dev" not in login_html_enabled
    assert 'inputmode="email"' in login_html_enabled
    assert 'autocapitalize="none"' in login_html_enabled
    assert 'autocorrect="off"' in login_html_enabled
    assert 'spellcheck="false"' in login_html_enabled
    assert 'id="dthMobileStickyBar"' not in login_html_enabled
    monkeypatch.delenv("EMAIL_PROVIDER_API_KEY", raising=False)

    # Ensure raw token is NOT stored unhashed in DB (only SHA256 64-hex hash)
    db = models.SessionLocal()
    try:
        row = db.query(models.AuthMagicLink).filter(models.AuthMagicLink.email == "tester@example.com").order_by(models.AuthMagicLink.created_at.desc()).first()
        assert row is not None
        assert len(row.token_hash) == 64
        # Mint known token to test verify + 1-time replay guard
        known = f"test_known_magic_token_{secrets.token_hex(8)}"
        row.token_hash = hashlib.sha256(known.encode("utf-8")).hexdigest()
        db.commit()
    finally:
        db.close()

    v1 = client.get(f"/api/auth/magic-link/verify?token={known}")
    assert v1.status_code == 302
    assert client.get("/api/auth/me").get_json()["authenticated"] is True

    # Replay same magic link token fails
    v2 = client.get(f"/api/auth/magic-link/verify?token={known}", headers={"Accept": "application/json"})
    assert v2.status_code == 400

    # Logout clears session
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").get_json()["authenticated"] is False

    # Verify static JS/CSS bundle has zero occurrences of ZALO_APP_SECRET
    for folder in ("static/js", "static/css"):
        for f in (PROJECT_ROOT / folder).rglob("*"):
            if f.is_file():
                assert "ZALO_APP_SECRET" not in f.read_text(encoding="utf-8", errors="ignore")


def test_pkce_row_deleted_after_callback_control_chars_sanitized_and_logout_clears_lookup(monkeypatch):
    from services.auth_session import sanitize_next_path

    assert sanitize_next_path("/\t/evil.com") == "/tai-khoan"
    assert sanitize_next_path("/\r\n/evil.com") == "/tai-khoan"
    assert sanitize_next_path("/tra-cuu?order=ABC123") == "/tra-cuu?order=ABC123"

    _reset_auth_rate_limits()
    monkeypatch.setenv("ZALO_APP_ID", "test_app_123")
    monkeypatch.setenv("ZALO_APP_SECRET", "super_secret_do_not_leak")
    monkeypatch.setenv("ZALO_REDIRECT_URI", "https://dth206.vercel.app/api/auth/zalo/callback")

    def fake_exchange(self, code: str, code_verifier: str) -> AuthIdentity:
        return AuthIdentity(provider="zalo", external_id="zalo_uid_pkce_del", display_name="PKCE Cleanup")

    monkeypatch.setattr(ZaloAuthProvider, "exchange_code", fake_exchange)

    client = app_mod.app.test_client()
    start = client.get("/api/auth/zalo")
    state = parse_qs(urlparse(start.headers["Location"]).query)["state"][0]
    code_ok = f"pkce_del_{secrets.token_hex(6)}"
    cb = client.get(f"/api/auth/zalo/callback?code={code_ok}&state={state}")
    assert cb.status_code == 302

    # C1(b): Temporary PKCE row MUST be deleted from DB after callback
    db = models.SessionLocal()
    try:
        assert db.get(models.AuthOAuthPkce, state) is None
    finally:
        db.close()

    # Logout MUST clear both session cookie and dth_lookup_sess cookie
    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    sc = "\n".join(logout.headers.getlist("Set-Cookie"))
    assert "dth_lookup_sess=" in sc


def test_zalo_callback_browser_html_error_and_19_digit_string_preservation(monkeypatch):
    _reset_auth_rate_limits()
    real_app_id = "3398422790171357923"  # 19 digits (> JS Number.MAX_SAFE_INTEGER)
    monkeypatch.setenv("ZALO_APP_ID", real_app_id)
    monkeypatch.setenv("ZALO_APP_SECRET", "sentinel_secret_z6_never_leak")
    monkeypatch.setenv("ZALO_REDIRECT_URI", "https://dth206.vercel.app/api/auth/zalo/callback")

    client = app_mod.app.test_client()

    # 1. Start endpoint preserves exact 19-digit string app_id
    r_start = client.get("/api/auth/zalo")
    assert r_start.status_code == 302
    qs = parse_qs(urlparse(r_start.headers["Location"]).query)
    assert qs["app_id"] == [real_app_id]

    # 2. Browser Accept: text/html on wrong state renders login.html with unified error & retry CTA (exact HTTP 400)
    r_html_400 = client.get(
        "/api/auth/zalo/callback?code=fake&state=wrong",
        headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
    )
    assert r_html_400.status_code == 400
    assert "text/html" in (r_html_400.content_type or "")
    html_400 = r_html_400.get_data(as_text=True)
    assert UNIFIED_LOGIN_ERROR in html_400
    assert "Thử lại" in html_400
    assert "sentinel_secret_z6_never_leak" not in html_400

    # 3. Two 19-digit zalo_ids differing only in the last digit MUST stay distinct (no float rounding overwrite)
    uid_a = "3398422790171357923"
    uid_b = "3398422790171357924"
    created_ids = []
    try:
        for uid, name in ((uid_a, "Tester A"), (uid_b, "Tester B")):
            def _mk_exchange(_uid=uid, _name=name):
                def _fn(self, code: str, code_verifier: str) -> AuthIdentity:
                    return AuthIdentity(provider="zalo", external_id=_uid, display_name=_name)
                return _fn

            monkeypatch.setattr(ZaloAuthProvider, "exchange_code", _mk_exchange())
            c = app_mod.app.test_client()
            st_r = c.get("/api/auth/zalo")
            st = parse_qs(urlparse(st_r.headers["Location"]).query)["state"][0]
            cb = c.get(f"/api/auth/zalo/callback?code=code19_{secrets.token_hex(6)}&state={st}")
            assert cb.status_code == 302
            me = c.get("/api/auth/me").get_json()
            assert me["authenticated"] is True
            assert me["user"]["display_name"] == name
            created_ids.append(me["user"]["id"])

        assert len(set(created_ids)) == 2
        db = models.SessionLocal()
        try:
            row_a = db.query(models.AuthUser).filter(models.AuthUser.zalo_id == uid_a).first()
            row_b = db.query(models.AuthUser).filter(models.AuthUser.zalo_id == uid_b).first()
            assert row_a is not None and row_b is not None
            assert row_a.id != row_b.id
            assert row_a.zalo_id == uid_a and row_b.zalo_id == uid_b
        finally:
            db.close()
    finally:
        db_clean = models.SessionLocal()
        try:
            db_clean.query(models.AuthSession).filter(models.AuthSession.user_id.in_(created_ids)).delete(synchronize_session=False)
            db_clean.query(models.AuthUser).filter(models.AuthUser.zalo_id.in_([uid_a, uid_b])).delete(synchronize_session=False)
            db_clean.commit()
        finally:
            db_clean.close()


def test_load_local_env_file_loads_env_local_without_overriding_environ(tmp_path, monkeypatch):
    import config_manager as cm

    fake_mod_file = tmp_path / "config_manager.py"
    fake_mod_file.write_text("# stub", encoding="utf-8")
    (tmp_path / ".env.local").write_text("TEST_LOCAL_KEY=from_local\nTEST_SHARED_KEY=local_wins\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TEST_ENV_KEY=from_env\nTEST_SHARED_KEY=env_loses\n", encoding="utf-8")

    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("TEST_LOCAL_KEY", "already_set")
    monkeypatch.delenv("TEST_SHARED_KEY", raising=False)
    monkeypatch.delenv("TEST_ENV_KEY", raising=False)
    monkeypatch.setattr(cm, "__file__", str(fake_mod_file))

    assert cm.load_local_env_file() is True
    assert cm.os.environ["TEST_LOCAL_KEY"] == "already_set"
    assert cm.os.environ["TEST_SHARED_KEY"] == "local_wins"
    assert cm.os.environ["TEST_ENV_KEY"] == "from_env"


def test_zalo_start_unconfigured_renders_html_error_for_browser_and_json_for_api(monkeypatch):
    _reset_auth_rate_limits()
    monkeypatch.delenv("ZALO_APP_ID", raising=False)
    monkeypatch.delenv("ZALO_REDIRECT_URI", raising=False)

    client = app_mod.app.test_client()
    r_html = client.get(
        "/api/auth/zalo?next=/tra-cuu",
        headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
    )
    assert r_html.status_code == 503
    assert "text/html" in (r_html.content_type or "")
    body_html = r_html.get_data(as_text=True)
    assert UNIFIED_LOGIN_ERROR in body_html
    assert "Thử lại" in body_html

    r_api = client.get("/api/auth/zalo", headers={"Accept": "application/json"})
    assert r_api.status_code == 503
    assert r_api.get_json()["error"] == UNIFIED_LOGIN_ERROR


def test_auth_css_enforces_border_box_preventing_card_overflow():
    css = (PROJECT_ROOT / "static" / "css" / "auth.css").read_text(encoding="utf-8")
    assert ".dth-auth-page *" in css
    assert "box-sizing: border-box;" in css
    # Ensure both .dth-auth-card and .dth-zalo-btn explicitly declare border-box even if mounted standalone
    card_block = re.search(r"\.dth-auth-card\s*\{([^}]+)\}", css)
    zalo_block = re.search(r"\.dth-zalo-btn\s*\{([^}]+)\}", css)
    assert card_block is not None and "box-sizing: border-box;" in card_block.group(1)
    assert zalo_block is not None and "box-sizing: border-box;" in zalo_block.group(1)


def test_auth_css_prevents_horizontal_overflow_for_long_emails_and_orders():
    css = (PROJECT_ROOT / "static" / "css" / "auth.css").read_text(encoding="utf-8")
    hdr_div = re.search(r"\.dth-auth-header\s*>\s*div\s*\{([^}]+)\}", css)
    assert hdr_div is not None and "flex-wrap: wrap;" in hdr_div.group(1)

    ident_div = re.search(r"\.dth-profile-ident\s*>\s*div\s*\{([^}]+)\}", css)
    assert ident_div is not None and "min-width: 0;" in ident_div.group(1)

    order_list = re.search(r"\.dth-order-list\s*\{([^}]+)\}", css)
    assert order_list is not None and "grid-template-columns: minmax(0, 1fr);" in order_list.group(1)

    title_blk = re.search(r"\.dth-auth-title\s*\{([^}]+)\}", css)
    assert title_blk is not None and "overflow-wrap: anywhere;" in title_blk.group(1)

    order_item = re.search(r"\.dth-order-item\s*\{([^}]+)\}", css)
    assert order_item is not None and "overflow-wrap: anywhere;" in order_item.group(1)


def test_zalo_exchange_code_sends_appsecret_proof_and_pkce_43_alnum(monkeypatch):
    import hmac as _hmac
    from routes.auth import _generate_pkce_pair
    import services.auth_providers as ap

    verifier, challenge = _generate_pkce_pair()
    assert len(verifier) == 43
    assert re.fullmatch(r"[A-Za-z0-9]{43}", verifier) is not None
    assert len(challenge) == 43
    assert "=" not in challenge

    captured = {}

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    def fake_post(url, *, headers=None, data=None, timeout=None):
        captured["post_url"] = url
        captured["post_headers"] = dict(headers or {})
        captured["post_data"] = dict(data or {})
        return _FakeResp(200, {"access_token": "zalo_tok_test_123", "expires_in": 90000})

    def fake_get(url, *, params=None, headers=None, timeout=None):
        captured["get_url"] = url
        captured["get_params"] = dict(params or {})
        captured["get_headers"] = dict(headers or {})
        return _FakeResp(
            200,
            {
                "error": 0,
                "id": "3398422790171357999",
                "name": "Zalo Live User",
                "picture": {"data": {"url": "https://s120-ava-talk.zadn.vn/u.jpg"}},
            },
        )

    monkeypatch.setattr(ap.requests, "post", fake_post)
    monkeypatch.setattr(ap.requests, "get", fake_get)

    provider = ZaloAuthProvider(
        app_id="3398422790171357923",
        app_secret="test_app_secret_xyz",
        redirect_uri="https://dth206.vercel.app/api/auth/zalo/callback",
    )
    ident = provider.exchange_code(code="code_abc", code_verifier=verifier)
    assert ident.provider == "zalo"
    assert ident.external_id == "3398422790171357999"
    assert ident.display_name == "Zalo Live User"
    assert ident.avatar_url == "https://s120-ava-talk.zadn.vn/u.jpg"

    assert captured["post_url"] == ap.ZALO_TOKEN_URL
    assert captured["post_headers"]["secret_key"] == "test_app_secret_xyz"
    assert captured["post_data"]["code_verifier"] == verifier
    assert captured["post_data"]["grant_type"] == "authorization_code"

    expected_proof = _hmac.new(
        b"test_app_secret_xyz", b"zalo_tok_test_123", hashlib.sha256
    ).hexdigest()
    assert captured["get_url"] == ap.ZALO_PROFILE_URL
    assert captured["get_headers"]["access_token"] == "zalo_tok_test_123"
    assert captured["get_headers"]["appsecret_proof"] == expected_proof


def test_zalo_proxy_env_and_geo_501_fallback_and_dual_pkce_cookie(monkeypatch):
    import pytest
    import services.auth_providers as ap
    from services.auth_session import PKCE_COOKIE_NAME, sign_pkce_cookie

    calls = []

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    def fake_post(url, *, headers=None, data=None, timeout=None):
        return _FakeResp(200, {"access_token": "tok_501_test"})

    def fake_get_501_then_id(url, *, params=None, headers=None, timeout=None, proxies=None):
        calls.append((url, dict(params or {}), proxies))
        if (params or {}).get("fields") == "id,name,picture":
            return _FakeResp(200, {"error": -501, "message": "Personal information is limited due to IP address not inside Vietnam"})
        return _FakeResp(200, {"error": 0, "id": "9998887776665554443"})

    monkeypatch.setattr(ap.requests, "post", fake_post)
    monkeypatch.setattr(ap.requests, "get", fake_get_501_then_id)

    provider = ZaloAuthProvider(
        app_id="3398422790171357923",
        app_secret='"quoted_secret"',
        redirect_uri="https://dth206.vercel.app/api/auth/zalo/callback",
        http_proxy="http://user:pass@vn-proxy.example:8080",
    )
    ident = provider.exchange_code(code="c1", code_verifier="A" * 43)
    assert ident.external_id == "9998887776665554443"
    assert ident.display_name == "Thành viên Zalo"
    assert calls[0][2] == {"http": "http://user:pass@vn-proxy.example:8080", "https": "http://user:pass@vn-proxy.example:8080"}
    assert calls[1][1] == {"fields": "id"}

    # When both full and minimal fields return -501 -> raises zalo_profile_geo_blocked (503)
    def fake_get_always_501(url, *, params=None, headers=None, timeout=None, proxies=None):
        return _FakeResp(200, {"error": -501, "message": "IP not inside Vietnam"})

    monkeypatch.setattr(ap.requests, "get", fake_get_always_501)
    with pytest.raises(AuthProviderError) as exc_info:
        provider.exchange_code(code="c2", code_verifier="B" * 43)
    assert exc_info.value.code == "zalo_profile_geo_blocked"
    assert exc_info.value.status_code == 503

    # Dual-cookie collision test (stale Partitioned cookie sent before fresh Lax cookie in Opera/Chromium)
    _reset_auth_rate_limits()
    monkeypatch.setenv("ZALO_APP_ID", "3398422790171357923")
    monkeypatch.setenv("ZALO_APP_SECRET", "dual_cookie_secret")
    monkeypatch.setenv("ZALO_REDIRECT_URI", "https://dth206.vercel.app/api/auth/zalo/callback")

    def fake_exchange(self, code: str, code_verifier: str) -> AuthIdentity:
        return AuthIdentity(provider="zalo", external_id="zalo_dual_cookie_uid", display_name="Dual Cookie OK")

    monkeypatch.setattr(ZaloAuthProvider, "exchange_code", fake_exchange)
    client = app_mod.app.test_client()
    start = client.get("/api/auth/zalo?next=/tra-cuu?order=DTH1,2")
    assert start.status_code == 302
    fresh_state = parse_qs(urlparse(start.headers["Location"]).query)["state"][0]
    fresh_cookie_hdr = start.headers.get("Set-Cookie", "")
    fresh_val = fresh_cookie_hdr.split(f"{PKCE_COOKIE_NAME}=", 1)[1].split(";", 1)[0]
    stale_val = sign_pkce_cookie("stale_state_000", "S" * 43, "/tai-khoan")
    cb = client.get(
        f"/api/auth/zalo/callback?code=dual_{secrets.token_hex(6)}&state={fresh_state}",
        headers={"Cookie": f"{PKCE_COOKIE_NAME}={stale_val}; {PKCE_COOKIE_NAME}={fresh_val}"},
    )
    assert cb.status_code == 302
    assert cb.headers["Location"].endswith("/tra-cuu?order=DTH1,2")


def test_login_page_bundle_theme_tma_and_next_param_contracts(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.delenv("EMAIL_PROVIDER_API_KEY", raising=False)
    client = app_mod.app.test_client()

    # Valid internal ?next=/tra-cuu preserved, external ?next=https://evil.com falls back to /tai-khoan
    r_next = client.get("/dang-nhap?next=/tra-cuu")
    assert r_next.status_code == 200
    html = r_next.get_data(as_text=True)
    assert "/api/auth/zalo?next=/tra-cuu" in html
    assert "css/login_bundle.css" in html
    assert '<link rel="stylesheet" href="/static/css/theme-anime-giay.css' not in html
    assert "data-anime-paper-css=" in html
    assert "Chế độ dev" not in html
    assert 'id="dthMobileStickyBar"' not in html

    r_evil = client.get("/dang-nhap?next=https://evil.example/phish")
    assert "/api/auth/zalo?next=/tai-khoan" in r_evil.get_data(as_text=True)

    # Verify theme.js fixes: aria-pressed strictly dark, aria-label names current theme
    theme_js = (PROJECT_ROOT / "static" / "js" / "theme.js").read_text(encoding="utf-8")
    assert 'String(mode === "dark")' in theme_js
    assert "Giao diện hiện tại: Sáng" in theme_js
    assert "Giao diện hiện tại: Tối" in theme_js
    assert "Giao diện hiện tại: Giấy Anime" in theme_js

    # Verify tma_bridge.js fixes: timeout, retry button, fallback on failure, only hide Zalo when isInsideTma()
    tma_js = (PROJECT_ROOT / "static" / "js" / "tma_bridge.js").read_text(encoding="utf-8")
    assert "AbortController" in tma_js
    assert "btnTmaRetry" in tma_js
    assert "toggleZaloVisibility(inTma);" in tma_js
    assert "toggleZaloVisibility(false, { preserveTmaBox: true });" in tma_js



