"""Customer login by one-time code (email / Telegram bot) and email <-> Telegram linking.

Email and Telegram are always mocked: no test sends anything.
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta, timezone

import pytest

import app as app_mod
import models
from routes.auth import _reset_auth_rate_limits
from services import login_challenge as lc
from services.auth_providers import EmailCodeProvider

ORIGIN = {"Origin": "http://localhost"}


@pytest.fixture
def env(monkeypatch):
    """Configured email + customer bot, with an outbox for each instead of the network."""
    import services.telegram_customer_service as tcs

    class Env:
        mails: list = []
        messages: list = []

    Env.mails, Env.messages = [], []
    _reset_auth_rate_limits()
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("EMAIL_PROVIDER_API_KEY", "re_qa_fake_key")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_BOT_TOKEN", "123456:QA-FAKE-CUSTOMER-TOKEN")
    monkeypatch.setattr(EmailCodeProvider, "send_code",
                        lambda self, email, code: Env.mails.append((email, code)) or {"sent": True})
    monkeypatch.setattr(tcs, "send_customer_message",
                        lambda chat_id, text, **kw: Env.messages.append((str(chat_id), text)) or (True, ""))
    return Env


def _email():
    return f"qa_{secrets.token_hex(6)}@example.com"


def _chat():
    return str(10**9 + secrets.randbelow(10**9))


def _client():
    return app_mod.app.test_client()


def _post(client, path, body=None, headers=ORIGIN):
    _reset_auth_rate_limits()  # The per-IP limiter has its own test.
    return client.post(path, json=body or {}, headers=headers)


def _wrong(code):
    return f"{(int(code) + 1) % 1_000_000:06d}"


def _press_start(url_or_arg, chat, name="Khách QA"):
    from services.telegram_customer_service import process_customer_telegram_update

    arg = url_or_arg.split("start=", 1)[-1]
    return process_customer_telegram_update({
        "update_id": secrets.randbelow(10**9),
        "message": {"message_id": 1, "text": f"/start {arg}", "chat": {"id": int(chat), "type": "private"},
                    "from": {"id": int(chat), "first_name": name}},
    })


def _bot_code(env, chat):
    texts = [t for c, t in env.messages if c == chat and "<code>" in t]
    return re.search(r"<code>([0-9]{6})</code>", texts[-1]).group(1)


def _login_email(client, env, email):
    assert _post(client, "/api/auth/email-code/request", {"email": email}).status_code == 200
    r = _post(client, "/api/auth/code/verify", {"code": env.mails[-1][1]})
    assert r.status_code == 200, r.get_json()
    return client.get("/api/auth/me").get_json()["user"]["id"]


def _login_telegram(client, env, chat):
    url = _post(client, "/api/auth/telegram-code/start").get_json()["url"]
    assert _press_start(url, chat)["action"] == "login_code_sent"
    r = _post(client, "/api/auth/code/verify", {"code": _bot_code(env, chat)})
    assert r.status_code == 200, r.get_json()
    return client.get("/api/auth/me").get_json()["user"]["id"]


def _age_challenges(**where):
    """Move an identity's challenges back past the resend cooldown."""
    db = models.SessionLocal()
    try:
        db.query(models.AuthLoginChallenge).filter_by(**where).update(
            {"created_at": datetime.now(timezone.utc) - timedelta(minutes=5)})
        db.commit()
    finally:
        db.close()


def _signed_in(client):
    return client.get("/api/auth/me").get_json()["authenticated"]


# --- Email code ---------------------------------------------------------------------------------

def test_email_login_sends_a_code_and_no_link(env):
    client, email = _client(), _email()
    r = _post(client, "/api/auth/email-code/request", {"email": email.upper(), "next": "/tra-cuu"})
    assert r.status_code == 200
    sent_to, code = env.mails[-1]
    assert sent_to == email and re.fullmatch(r"[0-9]{6}", code)
    body = r.get_data(as_text=True)
    assert code not in body and email not in body  # masked address only
    assert not _signed_in(client)

    ok = _post(client, "/api/auth/code/verify", {"code": f"{code[:3]} {code[3:]}"})
    assert ok.get_json() == {"ok": True, "redirect": "/tra-cuu"}
    assert _signed_in(client)
    # One use only.
    assert _post(client, "/api/auth/code/verify", {"code": code}).status_code == 410


def test_email_body_carries_the_code_without_any_login_link():
    from services.auth_providers import _build_code_email_html, _build_code_email_text

    for body in (_build_code_email_html("042137", "a<b>@example.com"), _build_code_email_text("042137", "x@example.com")):
        assert "042137" in body and "10 phút" in body
        assert "token=" not in body and "/api/auth" not in body and "liên kết đăng nhập" not in body.lower()
    assert "a<b>@" not in _build_code_email_html("042137", "a<b>@example.com")


def test_code_is_stored_only_as_a_keyed_hash(env):
    client, email = _client(), _email()
    _post(client, "/api/auth/email-code/request", {"email": email})
    code = env.mails[-1][1]
    db = models.SessionLocal()
    try:
        row = db.query(models.AuthLoginChallenge).filter_by(email=email).one()
        assert code not in (row.code_hash, row.challenge_hash) and len(row.code_hash) == 64
        import hashlib
        assert row.code_hash != hashlib.sha256(code.encode()).hexdigest()
    finally:
        db.close()


def test_five_wrong_codes_burn_the_challenge(env):
    client, email = _client(), _email()
    _post(client, "/api/auth/email-code/request", {"email": email})
    code = env.mails[-1][1]
    for left in (4, 3, 2, 1):
        r = _post(client, "/api/auth/code/verify", {"code": _wrong(code)})
        assert r.status_code == 400 and f"còn {left} lần" in r.get_json()["error"]
    assert _post(client, "/api/auth/code/verify", {"code": _wrong(code)}).status_code == 410
    assert _post(client, "/api/auth/code/verify", {"code": code}).status_code == 410
    assert not _signed_in(client)


def test_expired_code_is_refused(env):
    client, email = _client(), _email()
    _post(client, "/api/auth/email-code/request", {"email": email})
    db = models.SessionLocal()
    try:
        db.query(models.AuthLoginChallenge).filter_by(email=email).update(
            {"expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)})
        db.commit()
    finally:
        db.close()
    assert _post(client, "/api/auth/code/verify", {"code": env.mails[-1][1]}).status_code == 410


def test_code_works_only_in_the_browser_that_asked(env):
    victim, attacker, email = _client(), _client(), _email()
    _post(victim, "/api/auth/email-code/request", {"email": email})
    assert _post(attacker, "/api/auth/code/verify", {"code": env.mails[-1][1]}).status_code == 410
    assert not _signed_in(attacker)


def test_resend_cooldown_and_hourly_cap_follow_the_address_not_the_browser(env):
    email = _email()
    assert _post(_client(), "/api/auth/email-code/request", {"email": email}).status_code == 200
    assert _post(_client(), "/api/auth/email-code/request", {"email": email}).status_code == 429
    for _ in range(lc.MAX_CODES_PER_HOUR - 1):
        _age_challenges(email=email)
        assert _post(_client(), "/api/auth/email-code/request", {"email": email}).status_code == 200
    _age_challenges(email=email)
    assert _post(_client(), "/api/auth/email-code/request", {"email": email}).status_code == 429
    assert len([m for m in env.mails if m[0] == email]) == lc.MAX_CODES_PER_HOUR


def test_new_code_replaces_the_old_one(env):
    client, email = _client(), _email()
    _post(client, "/api/auth/email-code/request", {"email": email})
    first_cookie = client.get_cookie(lc.CHALLENGE_COOKIE).value
    first_code = env.mails[-1][1]
    _age_challenges(email=email)
    _post(client, "/api/auth/email-code/request", {"email": email})
    old = _client()
    old.set_cookie(lc.CHALLENGE_COOKIE, first_cookie)
    assert _post(old, "/api/auth/code/verify", {"code": first_code}).status_code == 410
    assert _post(client, "/api/auth/code/verify", {"code": env.mails[-1][1]}).status_code == 200


def test_failed_delivery_reports_an_error_and_does_not_block_a_retry(env, monkeypatch):
    from services.auth_providers import AuthProviderError

    def _fail(self, email, code):
        raise AuthProviderError("email_send_failed", status_code=503)

    client, email = _client(), _email()
    with monkeypatch.context() as m:
        m.setattr(EmailCodeProvider, "send_code", _fail)
        assert _post(client, "/api/auth/email-code/request", {"email": email}).status_code == 503
    assert _post(client, "/api/auth/email-code/request", {"email": email}).status_code == 200


@pytest.mark.parametrize("path", ["/api/auth/email-code/request", "/api/auth/telegram-code/start", "/api/auth/code/verify",
                                  "/api/account/email-link", "/api/account/telegram-link", "/api/account/link/verify"])
def test_cross_site_and_non_json_requests_are_refused(env, path):
    client = _client()
    assert _post(client, path, headers={"Origin": "https://evil.example"}).status_code == 403
    assert _post(client, path, headers={}).status_code == 403
    assert client.post(path, data="code=123456", headers=ORIGIN).status_code == 403


def test_per_ip_rate_limits(env):
    client = _client()
    _reset_auth_rate_limits()
    codes = [client.post("/api/auth/email-code/request", json={"email": _email()}, headers=ORIGIN).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    codes = [client.post("/api/auth/code/verify", json={"code": "x"}, headers=ORIGIN).status_code for _ in range(21)]
    assert codes == [400] * 20 + [429]


def test_retired_magic_link_endpoints_no_longer_sign_in():
    client = _client()
    assert client.post("/api/auth/magic-link/request", json={"email": "a@example.com"}).status_code == 410
    r = client.get("/api/auth/magic-link/verify?token=" + "x" * 43)
    assert r.status_code == 302 and r.headers["Location"].endswith("/dang-nhap")
    assert not _signed_in(client)


# --- Telegram code ------------------------------------------------------------------------------

def test_telegram_login_end_to_end(env):
    client, chat = _client(), _chat()
    data = _post(client, "/api/auth/telegram-code/start", {"next": "/tra-cuu"}).get_json()
    arg = data["url"].split("start=")[1]
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,64}", arg)  # Telegram's limit on start payloads
    assert _post(client, "/api/auth/code/verify", {"code": "123456"}).status_code == 409  # Start not pressed yet

    result = _press_start(data["url"], chat, name="An")
    code = _bot_code(env, chat)
    assert code not in str(result)
    assert not _signed_in(client)
    assert _post(client, "/api/auth/code/verify", {"code": code}).get_json()["redirect"] == "/tra-cuu"
    user = client.get("/api/auth/me").get_json()["user"]
    assert user["provider"] == "telegram" and user["display_name"] == "An"
    again = _client()
    assert _login_telegram(again, env, chat) == user["id"]


def test_forwarded_bot_link_does_not_sign_the_sender_in(env):
    """An attacker sends their own bot link to a victim, who presses Start."""
    attacker, victim_chat = _client(), _chat()
    url = _post(attacker, "/api/auth/telegram-code/start").get_json()["url"]
    _press_start(url, victim_chat)
    assert not _signed_in(attacker)
    code = _bot_code(env, victim_chat)  # Only the victim's private chat shows it.
    assert _post(attacker, "/api/auth/code/verify", {"code": _wrong(code)}).status_code == 400
    assert not _signed_in(attacker)
    # A second Telegram account cannot take the link over.
    assert _press_start(url, _chat())["action"] == "login_code_rejected"


def test_pressing_start_again_replaces_the_code_and_is_capped(env):
    client, chat = _client(), _chat()
    url = _post(client, "/api/auth/telegram-code/start").get_json()["url"]
    assert [_press_start(url, chat)["action"] for _ in range(4)] == ["login_code_sent"] * 3 + ["login_code_rejected"]
    assert _post(client, "/api/auth/code/verify", {"code": _bot_code(env, chat)}).status_code == 200
    assert _press_start(url, chat)["action"] == "login_code_rejected"


def test_one_telegram_account_cannot_be_flooded_with_codes(env):
    chat = _chat()
    actions = []
    for _ in range(lc.MAX_CODES_PER_HOUR + 1):
        url = _post(_client(), "/api/auth/telegram-code/start").get_json()["url"]
        actions.append(_press_start(url, chat)["action"])
    assert actions == ["login_code_sent"] * lc.MAX_CODES_PER_HOUR + ["login_code_rejected"]


@pytest.mark.parametrize("arg", ["login_", "login_zz", "login_" + "0" * 32, "acct_" + "a" * 43])
def test_bot_refuses_unknown_and_retired_links(env, arg):
    assert _press_start(arg, _chat())["action"] == "login_code_rejected"


# --- Linking ------------------------------------------------------------------------------------

def _account(user_id):
    db = models.SessionLocal()
    try:
        return db.get(models.AuthUser, user_id)
    finally:
        db.close()


def _add_order(user_id):
    oid = "QA" + secrets.token_hex(5).upper()
    db = models.SessionLocal()
    try:
        db.add(models.Order(order_id=oid, service_type="mxh", token="qa_" + oid, amount=1000, user_id=user_id))
        db.commit()
    finally:
        db.close()
    return oid


def _order_owner(oid):
    db = models.SessionLocal()
    try:
        return db.get(models.Order, oid).user_id
    finally:
        db.close()


def _link_telegram(client, env, chat):
    url = _post(client, "/api/account/telegram-link").get_json()["url"]
    _press_start(url, chat)
    return _post(client, "/api/account/link/verify", {"code": _bot_code(env, chat)})


def _link_email(client, env, email):
    _age_challenges(email=email)
    assert _post(client, "/api/account/email-link", {"email": email}).status_code == 200
    return _post(client, "/api/account/link/verify", {"code": env.mails[-1][1]})


def test_email_account_links_telegram_then_either_login_opens_it(env):
    client, email, chat = _client(), _email(), _chat()
    uid = _login_email(client, env, email)
    name = _account(uid).display_name
    assert _link_telegram(client, env, chat).status_code == 200
    assert _login_telegram(_client(), env, chat) == uid
    assert _account(uid).display_name == name
    page = client.get("/tai-khoan").get_data(as_text=True)
    assert "Telegram: đã liên kết" in page and email not in page
    assert _post(client, "/api/account/telegram-link").get_json() == {"ok": True, "linked": True}


def test_telegram_account_links_email_then_either_login_opens_it(env):
    client, email, chat = _client(), _email(), _chat()
    uid = _login_telegram(client, env, chat)
    assert _link_email(client, env, email).status_code == 200
    _age_challenges(email=email)
    assert _login_email(_client(), env, email) == uid


@pytest.mark.parametrize("keep", ["email", "telegram"])
def test_linking_folds_the_customers_other_account_in(env, keep):
    email, chat = _email(), _chat()
    by_email, by_telegram = _client(), _client()
    email_uid, telegram_uid = _login_email(by_email, env, email), _login_telegram(by_telegram, env, chat)
    client, kept, old, old_client = ((by_email, email_uid, telegram_uid, by_telegram) if keep == "email"
                                     else (by_telegram, telegram_uid, email_uid, by_email))
    order = _add_order(old)
    r = _link_telegram(client, env, chat) if keep == "email" else _link_email(client, env, email)
    assert r.status_code == 200 and "gộp" in r.get_json()["message"]
    assert _order_owner(order) == kept
    assert _account(old) is None
    assert (_account(kept).email, _account(kept).telegram_id) == (email, chat)
    assert _signed_in(client) and not _signed_in(old_client)


def test_linking_never_takes_an_identity_from_a_fully_linked_account(env):
    owner, email, chat = _client(), _email(), _chat()
    owner_uid = _login_email(owner, env, email)
    assert _link_telegram(owner, env, chat).status_code == 200
    order = _add_order(owner_uid)
    other = _client()
    other_uid = _login_email(other, env, _email())
    r = _link_telegram(other, env, chat)
    assert r.status_code == 409 and r.get_json()["code"] == "conflict"
    assert _account(owner_uid).telegram_id == chat and _account(other_uid).telegram_id is None
    assert _order_owner(order) == owner_uid


def test_link_code_cannot_sign_in_and_needs_the_same_account(env):
    client, chat = _client(), _chat()
    _login_email(client, env, _email())
    url = _post(client, "/api/account/telegram-link").get_json()["url"]
    _press_start(url, chat)
    code = _bot_code(env, chat)
    assert _post(client, "/api/auth/code/verify", {"code": code}).status_code == 410  # wrong purpose
    db = models.SessionLocal()
    try:
        db.query(models.AuthLoginChallenge).filter_by(telegram_id=chat).update({"user_id": "usr_someone_else"})
        db.commit()
    finally:
        db.close()
    assert _post(client, "/api/account/link/verify", {"code": code}).status_code == 410


def test_linking_needs_a_session(env):
    for path, body in (("/api/account/email-link", {"email": _email()}), ("/api/account/telegram-link", {}),
                       ("/api/account/link/verify", {"code": "123456"})):
        assert _post(_client(), path, body).status_code == 401


# --- Pages --------------------------------------------------------------------------------------

def test_login_page_offers_only_configured_channels(env, monkeypatch):
    html = _client().get("/dang-nhap").get_data(as_text=True)
    assert 'id="btnTelegramLogin"' in html and 'id="emailCodeForm"' in html and "liên kết đăng nhập" not in html.lower()
    monkeypatch.delenv("CUSTOMER_TELEGRAM_BOT_TOKEN")
    import services.telegram_customer_service as tcs
    monkeypatch.setattr(tcs, "get_customer_bot_config", lambda db=None: {"has_token": False, "bot_username": "qa_shop_bot"})
    html = _client().get("/dang-nhap").get_data(as_text=True)
    assert 'id="btnTelegramLogin"' not in html and 'id="emailCodeForm"' in html
    assert _post(_client(), "/api/auth/telegram-code/start").status_code == 503


def test_login_page_reopens_the_code_step_after_reload(env):
    client = _client()
    url = _post(client, "/api/auth/telegram-code/start").get_json()["url"]
    assert url.split("start=")[1] in client.get("/dang-nhap").get_data(as_text=True)
    assert url.split("start=")[1] not in _client().get("/dang-nhap").get_data(as_text=True)


def test_login_flow_in_a_real_browser(env):
    from tests.browser_helpers import run_in_browser

    result = run_in_browser(r"""
      const page = await open(null, {viewport: {width: 390, height: 844}});
      const errors = []; page.on('pageerror', e => errors.push(String(e)));
      let verifyCalls = [];
      await page.route('**/api/auth/email-code/request', r => r.fulfill({json: {ok: true, channel: 'email', email: 'qa***@example.com', message: 'Đã gửi mã 6 số.', resend_after: 60}}));
      await page.route('**/api/auth/telegram-code/start', r => r.fulfill({json: {ok: true, channel: 'telegram', url: 'https://t.me/qa_shop_bot?start=login_x', bot: 'qa_shop_bot'}}));
      await page.route('**/api/auth/code/verify', r => {
        const code = r.request().postDataJSON().code; verifyCalls.push(code);
        return code === '111111' ? r.fulfill({json: {ok: true, redirect: '/tra-cuu'}}) : r.fulfill({status: 400, json: {ok: false, code: 'wrong', error: 'Mã chưa đúng. Bạn còn 4 lần thử.'}});
      });
      await page.goto(base + '/dang-nhap');
      const visible = s => page.locator(s).isVisible();
      const out = {codeHiddenFirst: !(await visible('#authCodeInput'))};
      await page.click('#btnEmailCodeSubmit');
      out.emptyFocus = await page.evaluate(() => document.activeElement.id);
      await page.click('#btnTelegramLogin');
      await page.waitForSelector('[data-code-bot]', {state: 'visible'});
      out.bot = await page.getAttribute('[data-code-bot]', 'href');
      out.botVisible = await visible('[data-code-bot]');
      await page.click('[data-code-back]');
      await page.fill('#loginEmailInput', 'qa@example.com');
      await page.click('#btnEmailCodeSubmit');
      await page.waitForSelector('#authCodeInput', {state: 'visible'});
      out.botHidden = !(await visible('[data-code-bot]'));
      out.focus = await page.evaluate(() => document.activeElement.id);
      out.resendDisabled = await page.isDisabled('[data-code-resend]');
      out.small = await page.$$eval('#loginCodeFlow :is(button,a,input)', els => els.filter(e => e.offsetParent).map(e => e.getBoundingClientRect().height).filter(h => h < 44));
      out.overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
      await page.locator('#authCodeInput').pressSequentially('222222');
      await page.waitForSelector('#authCodeInput[aria-invalid="true"]');
      out.error = await page.textContent('#authCodeFeedback');
      await page.locator('#authCodeInput').pressSequentially('111111');
      await page.waitForURL('**/tra-cuu');
      return {...out, verifyCalls, errors};
    """)
    assert result == {
        "codeHiddenFirst": True, "emptyFocus": "loginEmailInput", "bot": "https://t.me/qa_shop_bot?start=login_x",
        "botVisible": True, "botHidden": True, "focus": "authCodeInput", "resendDisabled": True, "small": [],
        "overflow": False, "error": "Mã chưa đúng. Bạn còn 4 lần thử.", "verifyCalls": ["222222", "111111"], "errors": [],
    }
