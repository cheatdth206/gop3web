"""Comprehensive security tests for Item F (Telegram Mini App HMAC-SHA256 + Shared Session)."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import urlencode

import app as app_mod
import models
from routes.tma_auth import reset_tma_rate_limits
from services.auth_session import get_session_cookie_name


def _sign_init_data(bot_token: str, user_dict: dict, auth_date: int) -> str:
    params = {
        "auth_date": str(auth_date),
        "query_id": f"AAH{secrets.token_hex(6)}",
        "user": json.dumps(user_dict, separators=(",", ":")),
    }
    data_check_string = "\n".join(f"{k}={params[k]}" for k in sorted(params.keys()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    h = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    params["hash"] = h
    return urlencode(params)


def test_tma_rejects_fake_expired_and_unsafe_init_data(monkeypatch):
    reset_tma_rate_limits()
    bot_token = "123456:ABC-DEF-TEST-TOKEN"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    client = app_mod.app.test_client()

    # 1. Fake / tampered hash -> 401
    r_fake = client.post(
        "/api/auth/telegram",
        json={"initData": f"auth_date={int(time.time())}&user=%7B%22id%22%3A99%7D&hash={'0' * 64}"},
    )
    assert r_fake.status_code == 401

    # 2. Expired (> 86400s) even with valid signature -> 401
    expired_init = _sign_init_data(bot_token, {"id": 445566, "first_name": "Old"}, int(time.time()) - 90000)
    r_exp = client.post("/api/auth/telegram", json={"initData": expired_init})
    assert r_exp.status_code == 401

    # 3. Client passing initDataUnsafe / user_id without valid initData -> 401
    r_unsafe = client.post("/api/auth/telegram", json={"user_id": "999", "initDataUnsafe": {"user": {"id": 999}}})
    assert r_unsafe.status_code == 401


def test_tma_valid_login_issues_shared_item_c_session_and_blocks_replay(monkeypatch):
    reset_tma_rate_limits()
    bot_token = "999888:TEST-VALID-BOT-TOKEN"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.setenv("SESSION_COOKIE_NAME", "dth_session")

    tg_uid = 700000 + int(secrets.token_hex(2), 16)
    valid_init = _sign_init_data(
        bot_token,
        {"id": tg_uid, "first_name": "Minh", "last_name": "TMA", "username": "minhtma"},
        int(time.time()),
    )

    client = app_mod.app.test_client()
    r_ok = client.post("/api/auth/telegram", json={"initData": valid_init})
    assert r_ok.status_code == 200
    body = r_ok.get_json()
    assert body["ok"] is True
    assert body["user"]["provider"] == "telegram"
    assert "token" not in body  # Never emit bearer token for localStorage

    # Must set EXACT same shared session cookie as Item C
    sc = r_ok.headers.get("Set-Cookie", "")
    assert f"{get_session_cookie_name()}=" in sc
    assert "HttpOnly" in sc

    # Verify /api/auth/me (Item C endpoint) recognizes the shared session seamlessly
    me = client.get("/api/auth/me").get_json()
    assert me["authenticated"] is True
    assert me["user"]["provider"] == "telegram"
    assert me["user"]["session_provider"] == "telegram"
    assert me["user"]["display_name"] == "Minh TMA"

    # Confirm row lives in THE single shared auth_sessions table
    db = models.SessionLocal()
    try:
        sess_row = db.query(models.AuthSession).filter(models.AuthSession.user_id == me["user"]["id"]).first()
        assert sess_row is not None
        assert sess_row.provider == "telegram"
    finally:
        db.close()

    # Replaying the EXACT same initData MUST be rejected with 401
    r_replay = client.post("/api/auth/telegram", json={"initData": valid_init})
    assert r_replay.status_code == 401


def test_tma_rejects_non_ascii_64_char_hash_with_401_not_500(monkeypatch):
    reset_tma_rate_limits()
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:ABC-DEF-TEST-TOKEN")
    client = app_mod.app.test_client()
    r = client.post(
        "/api/auth/telegram",
        json={"initData": f"auth_date={int(time.time())}&user=%7B%22id%22%3A1%7D&hash=" + ("à" * 64)},
    )
    assert r.status_code == 401
    assert r.get_json()["ok"] is False


def test_tma_hides_all_data_zalo_only_triggers_across_pages():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    bridge = (root / "static" / "js" / "tma_bridge.js").read_text(encoding="utf-8")
    assert "[data-zalo-only]" in bridge
    assert 'a[href^="/dang-nhap"]' in bridge

    client = app_mod.app.test_client()
    for path in ("/", "/tra-cuu", "/tra-cuu?order=ORD999"):
        html = client.get(path).get_data(as_text=True)
        assert "data-zalo-only" in html, f"Missing data-zalo-only tag on {path}"
    login_html = client.get("/dang-nhap").get_data(as_text=True)
    assert "btnZaloLogin" not in login_html
