"""LUMI: /admin/lumi (T09) and the messages that verification sends."""
import json

import pytest

import models
from admin_helpers import login_admin
from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import add_order, add_user, op
from models_growth_security import AdminAuditLog
from models_lumi import LumiOutbox, LumiPet
from services.lumi import ai_client, settings as lumi_settings

PASSWORD = "Test-Only-Admin-Pass-2026"
TOKEN = "sk-qa-0123456789abcdef"


@pytest.fixture
def staff_client(api, monkeypatch):
    import app as app_mod

    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    return login_admin(app_mod.app.test_client(), PASSWORD)


@pytest.fixture
def ask(monkeypatch):
    calls = []

    def fake(ai, token, system, messages, timeout=8):
        calls.append((ai, token))
        if token != TOKEN:
            raise ai_client.AIError("auth", 401)
        return ai_client.Reply("Chào shop!", "joy", 321)

    monkeypatch.setattr(ai_client, "ask", fake)
    return calls


def post(client, path, **body):
    response = client.post("/api/admin/lumi" + path, json=body)
    return response.status_code, response.get_json()


def config(client):
    return client.get("/api/admin/lumi/config").get_json()["config"]


def test_everything_needs_the_admin_session(api):
    import app as app_mod

    routes = [rule for rule in app_mod.app.url_map.iter_rules() if rule.rule.startswith("/api/admin/lumi")]
    assert len(routes) == 38  # 13 of them: pets, gifts, quests, quiz answers and invitations; 11: backup tokens and the adventure
    for rule in routes:
        path = (rule.rule.replace("<section>", "ai").replace("<int:case_id>", "1")
                .replace("<int:referral_id>", "1").replace("<int:key_id>", "1").replace("<int:gift_id>", "1")
                .replace("<int:clan_id>", "1").replace("<user_id>", "usr_x"))
        method = "POST" if "POST" in rule.methods else "GET"
        assert api.client.open(path, method=method, json={}).status_code in (401, 403), rule.rule
    assert api.client.get("/admin/lumi").status_code in (302, 401)


def test_writes_need_the_csrf_token(staff_client):
    response = staff_client.post("/api/admin/lumi/config/economy", json={"values": {"rate": 9}, "version": 0},
                                 headers={"X-Admin-CSRF": "wrong"})
    assert response.status_code in (400, 401, 403)
    assert config(staff_client)["economy"]["rate"] == 2


def test_page_and_menu_follow_the_switch(staff_client, monkeypatch):
    page = staff_client.get("/admin/lumi")
    html = page.get_data(as_text=True)
    assert page.status_code == 200 and "Kiểm tra kết nối token" in html and 'href="/admin/lumi"' in html
    assert "no-store" in page.headers["Cache-Control"]
    monkeypatch.setenv("FEATURE_LUMI_PET", "0")
    assert staff_client.get("/admin/lumi").status_code == 404
    assert 'href="/admin/lumi"' not in staff_client.get("/admin/settings").get_data(as_text=True)


def test_token_lifecycle(staff_client, ask):
    values = {"enabled": True, "provider": "openai", "model": "qa-model"}
    status, body = post(staff_client, "/config/ai", values=values, version=0, token=TOKEN)
    assert status in (400, 401, 403) and not body["ok"]
    assert config(staff_client)["token"]["state"] == "missing"
    status, body = post(staff_client, "/config/ai", values=values, version=0, token=TOKEN, password=PASSWORD)
    assert status == 200 and body["config"]["token"] == {
        "state": "saved", "mask": "sk-••••cdef", "message": "", "storage_ready": True}
    status, body = post(staff_client, "/config/ai", values={"model": "qa-2"}, version=1)  # Blank keeps it.
    assert body["config"]["token"]["state"] == "saved" and body["config"]["ai"]["model"] == "qa-2"
    for path in ("/config", "/overview"):
        assert TOKEN not in staff_client.get("/api/admin/lumi" + path).get_data(as_text=True)
    assert TOKEN not in staff_client.get("/admin/lumi").get_data(as_text=True)
    db = models.SessionLocal()
    rows = db.query(AdminAuditLog).filter_by(entity="lumi").all()
    assert rows and not any(TOKEN in f"{row.before_json}{row.after_json}" for row in rows)
    assert post(staff_client, "/config/ai", values={"enabled": True}, version=2, delete_token=True,
                password=PASSWORD)[0] == 400
    status, body = post(staff_client, "/config/ai", values={"enabled": False}, version=2, delete_token=True, password=PASSWORD)
    assert status == 200 and body["config"]["token"]["state"] == "missing"


def test_shop_consultant_keeps_its_own_ai(staff_client, ask):
    """T09: saving, changing and deleting the token of LUMI leaves the sales chat as it was."""
    from services import ai_common

    def own():
        return [ai_common.get_env_ai_provider_config(), ai_common.get_combo_ai_provider_config(), ai_common.get_telegram_ai_provider_config()]

    before = own()
    values = {"enabled": True, "provider": "openai", "model": "qa-model"}
    for body in ({"values": values, "version": 0, "token": TOKEN, "password": PASSWORD},
                 {"values": {"provider": "gemini", "model": "qa-g", "enabled": False}, "version": 1, "token": TOKEN + "2", "password": PASSWORD},
                 {"values": {"enabled": False}, "version": 2, "delete_token": True, "password": PASSWORD}):
        assert post(staff_client, "/config/ai", **body)[0] == 200
        assert own() == before


def test_draft_test_calls_the_provider_and_saves_nothing(staff_client, ask):
    values = {"provider": "openai", "model": "draft-model"}
    result = post(staff_client, "/ai/test", values=values, token=TOKEN)[1]["result"]
    assert (result["success"], result["latency_ms"], result["model"], result["is_saved_config"]) == (True, 321, "draft-model", False)
    assert result["target"] == "https://api.openai.com/v1"
    assert config(staff_client)["ai"]["model"] == "" and config(staff_client)["token"]["state"] == "missing"
    overview = staff_client.get("/api/admin/lumi/overview").get_json()["overview"]
    assert (overview["draft_health"]["state"], overview["ai_health"]["state"]) == ("ok", "unchecked")
    failed = post(staff_client, "/ai/test", values=values, token="sk-wrong-token-0000")[1]["result"]
    assert (failed["success"], failed["error_code"], failed["status"]) == (False, "auth", 401)
    assert "sk-wrong" not in json.dumps(failed)
    for _ in range(3):
        post(staff_client, "/ai/test", values=values, token=TOKEN)
    assert post(staff_client, "/ai/test", values=values, token=TOKEN)[0] == 429
    assert len(ask) == 5


def test_saved_token_is_not_sent_to_a_draft_address(staff_client, ask):
    post(staff_client, "/config/ai", values={"provider": "openai", "model": "m"}, version=0, token=TOKEN, password=PASSWORD)
    draft = {"provider": "custom", "protocol": "openai", "base_url": "https://other.example.com/v1", "model": "m"}
    post(staff_client, "/ai/test", values=draft)
    assert ask[-1][1] == ""
    post(staff_client, "/ai/test", values={})
    assert ask[-1][1] == TOKEN
    assert staff_client.get("/api/admin/lumi/overview").get_json()["overview"]["ai_health"]["state"] == "ok"


@pytest.mark.parametrize("section, values", [
    ("economy", {"rate": -1}), ("economy", {"rate": "2; drop"}), ("economy", {"free_turns": 1.5}), ("economy", {"per_minute": 0}),
    ("prices", {"locket_candy": 0}), ("prices", {"nope": 5}), ("ai", {"temperature": 3}), ("ai", {"temperature": float("nan")}),
    ("ai", {"max_tokens": 1}), ("ai", {"provider": "custom", "base_url": "http://127.0.0.1/v1"}), ("ai", {"enabled": True}),
    ("persona", {"name": ""}), ("persona", {"system_prompt": "x" * 2001}), ("access", {"mode": "x"}),
    ("access", {"pilot_ids": "@an"}), ("secret", {"x": 1}),
])
def test_bad_settings_are_refused_whole(staff_client, section, values):
    before = config(staff_client)
    status, body = post(staff_client, f"/config/{section}", values=values, version=0)
    assert status == 400 and body["msg"]
    assert config(staff_client) == before


def test_two_admins_cannot_overwrite_each_other(staff_client):
    assert post(staff_client, "/config/economy", values={"rate": 3}, version=0)[0] == 200
    status, body = post(staff_client, "/config/economy", values={"rate": 4}, version=0)
    assert status == 409 and body["conflict"]
    assert config(staff_client)["economy"]["rate"] == 3


def test_changed_price_reaches_the_shop(staff_client, lumi_db, api):
    add_user(lumi_db())
    api.do("/open")
    post(staff_client, "/config/prices", values={"locket_candy": 7}, version=0)
    shop = api.get("/shop").get_json()["items"]
    assert next(item for item in shop if item["code"] == "locket_candy")["price"] == 7


def test_operations_screen(staff_client, lumi_db, api, monkeypatch):
    db = lumi_db()
    user = add_user(db)
    add_order(db, "MXH9001", 25_000, user=user)
    found = staff_client.get("/api/admin/lumi/customers?q=MXH9001").get_json()
    assert (found["order"]["expected"], found["order"]["recorded"]) == (50, 50)
    assert found["customers"][0]["balance"] == 60 and found["customers"][0]["books_agree"]
    assert staff_client.get("/api/admin/lumi/customers?q=555000111").get_json()["customers"][0]["user_id"] == user.id
    entries = staff_client.get(f"/api/admin/lumi/ledger?user={user.id}").get_json()["entries"]
    assert [entry["points"] for entry in entries] == [50, 10]
    key = op()
    status, body = post(staff_client, "/points/adjust", user=user.id, points=5, reason="Tặng sinh nhật", op=key)
    assert (status, body["balance"], body["replayed"]) == (200, 65, False)
    assert post(staff_client, "/points/adjust", user=user.id, points=5, reason="Tặng sinh nhật", op=key)[1]["replayed"]
    preview = post(staff_client, "/sync/preview", scope="all")[1]["preview"]
    assert preview["recorded"] == 1 and preview["eligible"] == 0
    assert post(staff_client, "/sync/run", scope="all", confirm="guess")[0] == 400
    assert post(staff_client, "/sync/run", scope="all", confirm=preview["confirm"])[1]["result"]["points"] == 0
    overview = staff_client.get("/api/admin/lumi/overview").get_json()["overview"]
    assert (overview["pets"], overview["points_available"], overview["books_wrong"]) == (1, 65, 0)
    audit = [row.action for row in models.SessionLocal().query(AdminAuditLog).filter_by(entity="lumi")]
    assert audit.count("points") == 1 and "sync" in audit


def test_unknown_searches_find_nothing(staff_client):
    for query in ("", "%", "_", "x' OR 1=1 --", "ORD-NOPE"):
        body = staff_client.get("/api/admin/lumi/customers", query_string={"q": query}).get_json()
        assert body["ok"] and body["customers"] == [] and body["order"] is None


# --- What a verification sends -----------------------------------------------------------------------------------

def test_verification_sends_one_card_and_opens_one_menu(lumi_db, now, telegram):
    db = lumi_db()
    user = add_user(db, name="<b>An</b>")
    card, = telegram.of("sendMessage")
    assert card["chat_id"] == 555000111 and "&lt;b&gt;" in card["text"] and "<b>An</b>" not in card["text"]
    button = card["reply_markup"]["inline_keyboard"][0][0]
    assert button["web_app"] == {"url": "https://dth206.vercel.app/lumi"}
    menu, = telegram.of("setChatMenuButton")
    assert menu["chat_id"] == 555000111 and menu["menu_button"]["type"] == "web_app"
    user.display_name = "An"
    db.commit()
    assert len(telegram.of("sendMessage")) == 1


def test_bot_outage_keeps_the_pet_and_sends_later(lumi_db, now, telegram, staff_client):
    telegram.fail = (0, "timed out")
    user = add_user(lumi_db(), telegram_id="555000333")
    assert len(telegram.calls) == 1  # It stops at the first sign of an outage.
    with lumi_settings.new_session() as db:
        assert db.get(LumiPet, user.id).points_balance == 10
        assert db.query(LumiOutbox).filter(LumiOutbox.status != "sent").count() == 2
    telegram.fail = None
    status, body = post(staff_client, "/messages/retry")
    assert status == 200 and body["sent"] == 2
    with lumi_settings.new_session() as db:
        assert db.get(LumiPet, user.id).points_balance == 10


def test_customer_who_blocked_the_bot_is_not_retried_forever(lumi_db, now, telegram):
    telegram.fail = (403, "Forbidden: bot was blocked by the user")
    add_user(lumi_db(), telegram_id="555000444")
    with lumi_settings.new_session() as db:
        assert {row.status for row in db.query(LumiOutbox)} == {"failed"}


# --- Unlinking from the account page --------------------------------------------------------------------------------

def signed_in(client, monkeypatch, user):
    import routes.auth as auth_mod

    monkeypatch.setattr(auth_mod, "get_current_user", lambda: {"id": user.id})
    return client


def unlink(client, body=None, origin="http://localhost"):
    return client.post("/api/account/telegram-unlink", json=body or {}, headers={"Origin": origin})


def test_unlink_route(lumi_db, api, telegram, monkeypatch):
    db = lumi_db()
    only = add_user(db, telegram_id="555000555")
    assert unlink(api.client, {"confirm": True}).status_code == 401
    signed_in(api.client, monkeypatch, only)
    assert unlink(api.client, {"confirm": True}, origin="https://evil.example").status_code == 403
    assert unlink(api.client).status_code == 400
    refused = unlink(api.client, {"confirm": True})
    assert (refused.status_code, refused.get_json()["code"]) == (409, "only_login")
    both = add_user(models.SessionLocal(), email="an@example.com")
    signed_in(api.client, monkeypatch, both)
    assert unlink(api.client, {"confirm": True}).status_code == 200
    assert api.get("/state").get_json()["code"] == "not_verified"
    assert telegram.of("setChatMenuButton")[-1]["menu_button"] == {"type": "default"}


def test_gemini_model_list_uses_draft_key_and_saves_nothing(staff_client, monkeypatch):
    calls = []
    def fake(token):
        calls.append(token)
        return ["gemini-test-flash", "gemini-test-pro"], False
    monkeypatch.setattr(ai_client, "list_gemini_models", fake)
    before = config(staff_client)
    status, response = post(staff_client, "/ai/gemini-models", values={"provider": "gemini"}, token=TOKEN)
    assert status == 200 and response["result"]["models"] == ["gemini-test-flash", "gemini-test-pro"]
    assert config(staff_client) == before and calls == [TOKEN] and TOKEN not in json.dumps(response)
    assert post(staff_client, "/ai/gemini-models", values={"provider": "custom", "protocol": "gemini", "base_url": "https://other.example.com"}, token=TOKEN)[0] == 400
    assert calls == [TOKEN]


def test_gemini_auth_error_gives_safe_specific_guidance(staff_client, monkeypatch):
    def fake(*args, **kwargs):
        raise ai_client.AIError("auth", 400, "API_KEY_INVALID")
    monkeypatch.setattr(ai_client, "ask", fake)
    _, response = post(staff_client, "/ai/test", values={"provider": "gemini", "model": "gemini-3.5-flash"}, token=TOKEN)
    result = response["result"]
    assert result["error_code"] == "auth" and result["provider_reason"] == "API_KEY_INVALID"
    assert "Google AI Studio" in result["message"] and TOKEN not in json.dumps(result)
