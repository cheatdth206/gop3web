import base64
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.parse
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod
import routes.admin as admin_routes


def _build_tg_webapp_init_data(bot_token: str, user_dict: dict, auth_date: int | None = None, extra: dict | None = None) -> str:
    """Build a cryptographically valid Telegram Mini App initData string per official spec."""
    ts = int(time.time()) if auth_date is None else int(auth_date)
    fields = {
        "auth_date": str(ts),
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "user": json.dumps(user_dict, separators=(",", ":")),
    }
    if extra:
        fields.update({str(k): str(v) for k, v in extra.items()})
    data_check_string = "\n".join(f"{k}={fields[k]}" for k in sorted(fields.keys()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    sig_hex = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    pairs = list(fields.items()) + [("hash", sig_hex)]
    return urllib.parse.urlencode(pairs)


def test_layer1_chips_cookie_on_https_and_lax_fallback_on_local_http(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "test-iframe-pw-1")
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)

    # Local HTTP fallback -> SameSite=Lax, HttpOnly, NO Secure, NO Partitioned
    local_client = app_mod.app.test_client()
    res_local = local_client.post("/api/admin/login", json={"password": "test-iframe-pw-1"})
    assert res_local.status_code == 200
    local_cookies = res_local.headers.getlist("Set-Cookie")
    assert local_cookies
    joined_local = " | ".join(local_cookies)
    assert "HttpOnly" in joined_local
    assert "SameSite=Lax" in joined_local
    assert "Partitioned" not in joined_local
    assert "; Secure" not in joined_local

    # Standalone HTTPS is Secure, HttpOnly and Lax, not CHIPS.
    https_client = app_mod.app.test_client()
    res_https = https_client.post(
        "/api/admin/login",
        json={"password": "test-iframe-pw-1"},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert res_https.status_code == 200
    https_cookies = res_https.headers.getlist("Set-Cookie")
    assert https_cookies
    joined_https = " | ".join(https_cookies)
    assert "HttpOnly" in joined_https
    assert "Secure" in joined_https
    assert "SameSite=Lax" in joined_https
    assert "Partitioned" not in joined_https

    # Vercel standalone login is also first-party Lax.
    monkeypatch.setenv("VERCEL", "1")
    vercel_client = app_mod.app.test_client()
    res_vercel = vercel_client.post("/api/admin/login", json={"password": "test-iframe-pw-1"})
    assert res_vercel.status_code == 200
    joined_vercel = " | ".join(res_vercel.headers.getlist("Set-Cookie"))
    assert "SameSite=Lax" in joined_vercel
    assert "Secure" in joined_vercel
    assert "Partitioned" not in joined_vercel

    # No X-Frame-Options blocking iframe embedding on /admin* routes
    for path in ("/admin", "/admin/settings"):
        r = vercel_client.get(path, headers={"X-Forwarded-Proto": "https"})
        assert r.status_code == 200
        assert "X-Frame-Options" not in r.headers
        assert {directive.strip() for directive in r.headers["Content-Security-Policy"].split(";")} == {
            "object-src 'none'", "base-uri 'self'", "form-action 'self'",
            "frame-ancestors 'self' https://web.telegram.org",
        }


def test_layer2_signed_admin_token_lifecycle_and_cookie_free_access(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "test-iframe-pw-2")
    monkeypatch.delenv("VERCEL", raising=False)

    login_client = app_mod.app.test_client()
    res = login_client.post("/api/admin/login", json={"password": "test-iframe-pw-2"})
    assert res.status_code == 200
    body = res.get_json()
    assert body["success"] is True
    token = body.get("admin_token")
    assert isinstance(token, str) and "." in token

    with app_mod.app.app_context():
        assert admin_routes.verify_admin_auth_token(token) is True
        payload = admin_routes.verify_admin_auth_token(token, return_payload=True)
        assert payload["sub"] == "admin"
        assert 0 < (payload["exp"] - payload["iat"]) <= 28800

        # Tampered token rejected
        p_b64, s_b64 = token.split(".", 1)
        tampered_sig = s_b64[:-1] + ("A" if s_b64[-1] != "A" else "B")
        assert admin_routes.verify_admin_auth_token(f"{p_b64}.{tampered_sig}") is False
        assert admin_routes.verify_admin_auth_token("not.a.valid.token") is False
        assert admin_routes.verify_admin_auth_token("") is False

        # Forged expired token rejected even with valid HMAC signature
        now_ts = int(time.time())
        expired_payload = json.dumps(
            {"v": 1, "sub": "admin", "iat": now_ts - 3600, "exp": now_ts - 10, "nonce": "abc"},
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        exp_b64 = base64.urlsafe_b64encode(expired_payload).decode("ascii").rstrip("=")
        exp_sig = base64.urlsafe_b64encode(
            hmac.new(admin_routes._get_admin_token_secret(), exp_b64.encode("ascii"), hashlib.sha256).digest()
        ).decode("ascii").rstrip("=")
        assert admin_routes.verify_admin_auth_token(f"{exp_b64}.{exp_sig}") is False

        # Forged >8h TTL token rejected even with valid HMAC signature
        over_ttl_payload = json.dumps(
            {"v": 1, "sub": "admin", "iat": now_ts, "exp": now_ts + 28800 + 3600, "nonce": "def"},
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        over_b64 = base64.urlsafe_b64encode(over_ttl_payload).decode("ascii").rstrip("=")
        over_sig = base64.urlsafe_b64encode(
            hmac.new(admin_routes._get_admin_token_secret(), over_b64.encode("ascii"), hashlib.sha256).digest()
        ).decode("ascii").rstrip("=")
        assert admin_routes.verify_admin_auth_token(f"{over_b64}.{over_sig}") is False

    # Completely cookie-less client (simulating Safari/Opera iframe blocking all cookies)
    cookieless = app_mod.app.test_client()
    assert cookieless.get("/api/admin/check-auth").status_code == 401
    assert cookieless.get("/api/admin/stats").status_code == 401

    # 1) X-Admin-Token header
    r_hdr = cookieless.get("/api/admin/check-auth", headers={"X-Admin-Token": token})
    assert r_hdr.status_code == 200
    assert r_hdr.get_json()["is_admin"] is True
    assert r_hdr.get_json()["expires_at"] is not None

    r_stats = cookieless.get("/api/admin/stats", headers={"X-Admin-Token": token})
    assert r_stats.status_code == 200

    # 2) Authorization: Bearer <token>
    r_bearer = cookieless.get("/api/admin/check-auth", headers={"Authorization": f"Bearer {token}"})
    assert r_bearer.status_code == 200
    assert r_bearer.get_json()["ok"] is True

    # URL-carried bearer credentials are intentionally rejected, even when valid.
    r_dash = cookieless.get(f"/admin?at={urllib.parse.quote(token, safe='')}")
    assert r_dash.status_code == 302
    r_settings = cookieless.get(f"/admin/settings?at={urllib.parse.quote(token, safe='')}")
    assert r_settings.status_code == 302
    r_csv = cookieless.get(f"/api/admin/export-csv?at={urllib.parse.quote(token, safe='')}")
    assert r_csv.status_code == 401

    # Invalid token query param stays blocked
    r_bad_dash = cookieless.get("/admin?at=invalid.token")
    assert r_bad_dash.status_code == 302
    assert "/admin/login" in (r_bad_dash.headers.get("Location") or "")
    r_bad_dash_page = cookieless.get("/admin?at=invalid.token", follow_redirects=True)
    assert r_bad_dash_page.status_code == 200
    assert "adminLoginForm" in r_bad_dash_page.get_data(as_text=True)

    r_bad_sub = cookieless.get("/admin/settings?at=invalid.token")
    assert r_bad_sub.status_code == 302
    assert "/admin/login" in (r_bad_sub.headers.get("Location") or "")
    assert "next=/admin/settings" in (r_bad_sub.headers.get("Location") or "")


def test_layer3_telegram_webapp_zero_touch_login_and_security(monkeypatch):
    bot_token = "123456789:TEST_BOT_TOKEN_SECRET_XYZ"
    admin_tg_id = 777888999
    stranger_tg_id = 111222333

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", str(admin_tg_id))
    monkeypatch.delenv("ADMIN_TELEGRAM_IDS", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)

    # 1) Missing initData -> 400
    client = app_mod.app.test_client()
    assert client.post("/api/admin/telegram/webapp-login", json={}).status_code == 400

    # 2) Valid official Telegram Admin initData -> 200 + CHIPS cookie on HTTPS + admin_token
    valid_init = _build_tg_webapp_init_data(
        bot_token,
        {"id": admin_tg_id, "first_name": "Admin", "username": "dth_admin"},
    )
    res_ok = client.post(
        "/api/admin/telegram/webapp-login",
        json={"initData": valid_init},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert res_ok.status_code == 200
    data_ok = res_ok.get_json()
    assert data_ok["success"] is True
    assert data_ok["user_id"] == str(admin_tg_id)
    assert isinstance(data_ok["admin_token"], str) and "." in data_ok["admin_token"]

    set_cookies = " | ".join(res_ok.headers.getlist("Set-Cookie"))
    assert "SameSite=None" in set_cookies
    assert "Secure" in set_cookies
    assert "Partitioned" in set_cookies

    # Returned token works immediately on a brand-new cookie-less client
    fresh_client = app_mod.app.test_client()
    assert fresh_client.get(
        "/api/admin/stats",
        headers={"X-Admin-Token": data_ok["admin_token"]},
    ).status_code == 200

    # Telegram login also binds the two credentials to the same session.
    from routes import admin as admin_auth
    with client.session_transaction() as sess:
        cookie_sid = sess["admin_sid"]
    payload = admin_auth.verify_admin_auth_token(data_ok["admin_token"], return_payload=True)
    assert payload["sid"] == cookie_sid

    # 3) Tampered hash -> 401
    bad_sig_init = valid_init[:-1] + ("0" if valid_init[-1] != "0" else "1")
    res_tampered = app_mod.app.test_client().post(
        "/api/admin/telegram/webapp-login",
        json={"initData": bad_sig_init},
    )
    assert res_tampered.status_code == 401

    # 4) Expired auth_date (> 24h) -> 401
    expired_init = _build_tg_webapp_init_data(
        bot_token,
        {"id": admin_tg_id, "first_name": "Admin"},
        auth_date=int(time.time()) - (24 * 60 * 60 + 120),
    )
    res_expired = app_mod.app.test_client().post(
        "/api/admin/telegram/webapp-login",
        json={"initData": expired_init},
    )
    assert res_expired.status_code == 401

    # 5) Far-future auth_date -> 401
    future_init = _build_tg_webapp_init_data(
        bot_token,
        {"id": admin_tg_id, "first_name": "Admin"},
        auth_date=int(time.time()) + 3600,
    )
    res_future = app_mod.app.test_client().post(
        "/api/admin/telegram/webapp-login",
        json={"initData": future_init},
    )
    assert res_future.status_code == 401

    # 6) Valid signature but non-admin stranger user.id -> 403
    stranger_init = _build_tg_webapp_init_data(
        bot_token,
        {"id": stranger_tg_id, "first_name": "Stranger"},
    )
    res_stranger = app_mod.app.test_client().post(
        "/api/admin/telegram/webapp-login",
        json={"initData": stranger_init},
    )
    assert res_stranger.status_code == 403


def test_frontend_templates_and_admin_core_security_hygiene():
    login_html = (ROOT_DIR / "templates" / "admin_login.html").read_text(encoding="utf-8")
    base_html = (ROOT_DIR / "templates" / "admin" / "base.html").read_text(encoding="utf-8")
    admin_core_js = (ROOT_DIR / "static" / "js" / "admin_core.js").read_text(encoding="utf-8")

    # Telegram Mini App SDK embedded + ready/expand invoked
    loader = (ROOT_DIR / "static" / "js" / "admin_telegram.js").read_text(encoding="utf-8")
    assert "https://telegram.org/js/telegram-web-app.js" not in login_html + base_html
    assert "admin_telegram.js" in login_html and "admin_telegram.js" in base_html
    assert "https://telegram.org/js/telegram-web-app.js" in loader and "script.async = true" in loader
    assert "hasSignal()" in loader and "app?.ready?.()" in loader and "app?.expand?.()" in loader

    # Zero-touch login endpoint & signed token stored ONLY in sessionStorage (never raw password)
    assert "/api/admin/telegram/webapp-login" in login_html
    assert "dth_admin_token" in login_html
    assert "sessionStorage" in login_html
    assert "localStorage.setItem(\"admin_password" not in login_html
    assert "sessionStorage.setItem(\"admin_password" not in login_html
    assert "localStorage.setItem('dth_admin_token" not in login_html
    assert "localStorage.setItem(\"dth_admin_token" not in login_html

    # admin_core.js attaches X-Admin-Token, preserves ?at= on internal navigation, clears on logout/401
    assert "X-Admin-Token" in admin_core_js
    assert "dth_admin_token" in admin_core_js
    assert "clearAdminToken()" in admin_core_js
    assert "appendAdminTokenToUrl" in admin_core_js
    assert "logged_out=1" in admin_core_js


def test_password_webapp_opt_in_requires_verified_telegram_admin(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-password")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "111:QA_ONLY_TOKEN")
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "12345")
    headers = {"X-Forwarded-Proto": "https", "Origin": "https://localhost", "X-Requested-With": "XMLHttpRequest"}
    for init_data, expected in (
        ("fabricated", False),
        (_build_tg_webapp_init_data("111:QA_ONLY_TOKEN", {"id": 99999}), False),
        (_build_tg_webapp_init_data("111:QA_ONLY_TOKEN", {"id": 12345}), True),
    ):
        c = app_mod.app.test_client()
        r = c.post("/api/admin/login", json={"password": "qa-password", "initData": init_data}, headers=headers)
        assert r.status_code == 200
        cookies = " | ".join(r.headers.getlist("Set-Cookie"))
        assert ("Partitioned" in cookies) == expected
        assert ("SameSite=None" in cookies) == expected
        assert c.get("/api/admin/check-auth").status_code == 200


def test_admin_cookie_csrf_rejects_forged_header_and_wrong_scheme(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-password")
    c = app_mod.app.test_client()
    assert c.post("/api/admin/login", json={"password": "qa-password"}).status_code == 200
    # A garbage token header must not bypass cookie CSRF.
    assert c.post("/api/admin/logout", headers={"Origin": "http://localhost", "X-Admin-Token": "fake"}).status_code == 403
    # An HTTP origin cannot issue a request to HTTPS even with correct host.
    assert c.post("/api/admin/logout", headers={"Origin": "http://localhost", "X-Forwarded-Proto": "https", "X-Requested-With": "XMLHttpRequest"}).status_code == 403
    assert c.get("/api/admin/check-auth").status_code == 200
    assert app_mod.app.test_client().post("/api/admin/logout").status_code == 401
    # Same-origin cookie mutations now also require the session-bound token.
    csrf_resp = c.get("/api/admin/check-auth")
    assert csrf_resp.status_code == 200 and "no-store" in csrf_resp.headers["Cache-Control"]
    csrf = csrf_resp.get_json()["csrf_token"]
    assert isinstance(csrf, str) and len(csrf) == 64
    assert c.post("/api/admin/logout", headers={"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest"}).status_code == 403
    assert c.post("/api/admin/logout", headers={"Origin": "http://localhost", "X-Requested-With": "XMLHttpRequest", "X-Admin-CSRF": csrf}).status_code == 200


def test_verified_telegram_password_2fa_preserves_cookie_context(monkeypatch):
    import services.security_auth as security
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-password")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "111:QA_ONLY_TOKEN")
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "12345")
    monkeypatch.setattr(security, "is_admin_2fa_enabled", lambda *_: True)
    monkeypatch.setattr(security, "issue_admin_otp", lambda **_: ({"ok": True, "delivered": True}, 200))
    import routes.security_suite as security_routes
    monkeypatch.setattr(security_routes, "verify_admin_otp_or_backup", lambda **_: ({"ok": True, "method": "otp"}, 200))
    c = app_mod.app.test_client()
    hdr = {"X-Forwarded-Proto": "https", "Origin": "https://localhost", "X-Requested-With": "XMLHttpRequest"}
    launch = _build_tg_webapp_init_data("111:QA_ONLY_TOKEN", {"id": 12345})
    assert c.post("/api/admin/telegram/webapp-login", json={"initData": launch}, headers=hdr).status_code == 403
    pending = c.post("/api/admin/login", json={"password": "qa-password", "initData": launch}, headers=hdr)
    assert pending.status_code == 202 and "Partitioned" in pending.headers["Set-Cookie"]
    assert c.get("/api/admin/check-auth").status_code == 401
    r = c.post("/api/admin/2fa/verify", json={"code": "123456"}, headers=hdr)
    assert r.status_code == 200 and "Partitioned" in r.headers["Set-Cookie"]
    assert c.get("/api/admin/check-auth").status_code == 200
    from routes import admin as admin_auth
    with c.session_transaction() as sess:
        cookie_sid = sess["admin_sid"]
    payload = admin_auth.verify_admin_auth_token(r.get_json()["admin_token"], return_payload=True)
    assert payload["sid"] == cookie_sid and payload["2fa"] is True
