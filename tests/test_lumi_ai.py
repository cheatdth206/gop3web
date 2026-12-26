"""LUMI: chat, fees, provider failures, token safety (T07, T08, T11)."""
import base64
import json
import socket
import threading

import pytest

import models
from lumi_helpers import *  # noqa: F401,F403
from lumi_helpers import add_user, op
from models_lumi import LumiChat, LumiHealth, LumiLedger, LumiPet
from services.lumi import ai_client, chat, health, lines, links, points, settings as lumi_settings

TOKEN = "sk-qa-0123456789abcdef"


def configure(**ai):
    """AI on, one free turn, two points after that."""
    with lumi_settings.new_session() as db:
        version = lumi_settings.load(db)["version"]
        lumi_settings.save(db, "economy", {"free_turns": 1, "turn_fee": 2, "per_minute": 60}, version)
        lumi_settings.save(db, "ai", {"enabled": True, "provider": "openai", "model": "qa-model", **ai}, version + 1,
                           token=TOKEN)
        db.commit()


@pytest.fixture
def provider(monkeypatch):
    """A provider on the wire level: gets the real request, returns raw bytes."""
    class Fake:
        def __init__(self):
            self.requests, self.answers = [], []

        def say(self, reply="Mình vui lắm!", emotion="joy"):
            content = json.dumps({"reply": reply, "emotion": emotion}, ensure_ascii=False)
            self.answers.append((200, {"choices": [{"message": {"content": content}}]}))

        def __call__(self, url, headers, body, timeout):
            assert not models.SessionLocal.registry.has() or not models.SessionLocal().in_transaction()
            self.requests.append((url, headers, json.loads(body)))
            answer = self.answers.pop(0) if self.answers else (500, {})
            if isinstance(answer, Exception):
                raise answer
            status, data = answer
            return status, data if isinstance(data, bytes) else json.dumps(data).encode()

    fake = Fake()
    monkeypatch.setattr(ai_client, "send", fake)
    return fake


@pytest.fixture
def customer(lumi_db, api, provider):
    user = add_user(lumi_db())
    api.do("/open")
    configure()
    return user


def pet_points(user):
    with lumi_settings.new_session() as db:
        pet = db.get(LumiPet, user.id)
        return pet.points_balance, pet.points_held


def test_free_turn_then_fee_then_the_books(customer, api, provider):
    provider.say()
    first = api.do("/chat", message="Hôm nay cậu thế nào?")
    assert (first["turn"]["by"], first["turn"]["charge"], first["turn"]["emotion"]) == ("ai", "free", "joy")
    assert (first["chat"]["free_left"], first["chat"]["next_fee"]) == (0, 2)
    asked = api.post("/chat", op=op(), message="Kể chuyện đi")
    assert (asked.status_code, asked.get_json()["code"], asked.get_json()["fee"]) == (409, "fee_confirm", 2)
    provider.say("Ngày xưa có một ngôi sao…", "wink")
    paid = api.do("/chat", message="Kể chuyện đi", fee=2)
    assert (paid["turn"]["charge"], paid["turn"]["fee"], paid["state"]["points"]) == ("paid", 2, 8)
    assert pet_points(customer) == (8, 0)
    with lumi_settings.new_session() as db:
        assert db.query(LumiLedger).filter_by(kind="chat_fee").one().points == -2
        assert points.audit_balances(db) == []


@pytest.mark.parametrize("answer, reason", [
    ((500, {}), "server"), ((503, b"<html>"), "server"), ((429, {}), "rate_limited"),
    ((429, {"error": {"code": "insufficient_quota"}}), "quota"), ((402, {}), "quota"), ((401, {}), "auth"),
    ((302, {}), "redirect"), ((404, {}), "bad_request"),
    ((200, b"not json"), "bad_format"), ((200, {"choices": []}), "bad_format"),
    ((200, {"choices": [{"message": {"content": "chào bạn"}}]}), "bad_format"),
    ((200, {"choices": [{"message": {"content": '{"reply":"a","emotion":"angry"}'}}]}), "bad_format"),
    ((200, {"choices": [{"message": {"content": '{"reply":"","emotion":"joy"}'}}]}), "bad_format"),
    (ai_client.AIError("timeout"), "timeout"), (ai_client.AIError("network"), "network"), (RuntimeError("x"), "network"),
])
def test_any_failure_still_answers_and_costs_nothing(customer, api, provider, staff_messages, answer, reason):
    provider.say()
    api.do("/chat", message="Chào")
    provider.answers.append(answer)
    turn = api.do("/chat", message="Bạn khỏe không", fee=2)
    assert (turn["turn"]["by"], turn["turn"]["charge"], turn["turn"]["reason"]) == ("fallback", "none", reason)
    assert turn["turn"]["reply"] and turn["turn"]["emotion"] in ai_client.EMOTIONS
    assert pet_points(customer) == (10, 0)
    assert len(staff_messages) == (1 if reason in ("auth", "quota") else 0)


def test_failed_free_turn_is_given_back(customer, api, provider):
    provider.answers.append((500, {}))
    assert api.do("/chat", message="Chào")["chat"]["free_left"] == 1


def test_resent_message_returns_the_first_answer(customer, api, provider):
    provider.say()
    api.do("/chat", message="Chào")
    provider.say("Một lần thôi")
    key = op()
    first = api.do("/chat", op=key, message="Hai điểm nhé", fee=2)
    again = api.do("/chat", op=key, message="Hai điểm nhé", fee=2)
    assert again["replayed"] and again["turn"] == first["turn"] and len(provider.requests) == 2
    assert pet_points(customer) == (8, 0)
    assert api.post("/chat", op=key, message="Nội dung khác", fee=2).get_json()["code"] == "operation_reused"


def test_process_death_gives_the_fee_back(customer, api, provider, now):
    provider.say()
    api.do("/chat", message="Chào")
    turn = chat._reserve(customer.id, op(), "Đứt giữa chừng", 2, True)
    assert pet_points(customer) == (10, 2)
    now.forward(seconds=chat.STALE_AFTER + 1)
    links.daily_job()
    assert pet_points(customer) == (10, 0)
    # The late answer finds the turn closed and cannot charge for it.
    late = chat._settle(customer.id, turn["row"].id, ai_client.Reply("Muộn", "joy", 1), "", lines.INTERRUPTED)
    assert late["turn"]["by"] == "fallback" and pet_points(customer) == (10, 0)


def test_without_points_talking_stays_free(customer, api, provider):
    provider.say()
    api.do("/chat", message="Chào")
    points.run(lambda db: points.post(db, customer.id, -9, kind="staff_adjust", source="qa", biz_key="qa", spend=True))
    refused = api.post("/chat", op=op(), message="Nữa nhé", fee=2)
    assert refused.get_json()["code"] == "not_enough_points" and refused.get_json()["free_option"]
    turn = api.do("/chat", message="Nữa nhé", mode="free")
    assert (turn["turn"]["by"], turn["turn"]["reason"]) == ("fallback", "chosen_free")
    assert len(provider.requests) == 1


def test_last_points_are_not_spent_twice(customer, api, provider):
    provider.say()
    api.do("/chat", message="Chào")
    points.run(lambda db: points.post(db, customer.id, -8, kind="staff_adjust", source="qa", biz_key="qa", spend=True))
    from services.lumi import pets

    barrier, results = threading.Barrier(4), []

    def reserve(index):
        barrier.wait()
        try:
            chat._reserve(customer.id, op(), f"Tin {index}", 2, True)
            results.append("ok")
        except pets.ActionError as exc:
            results.append(exc.code)

    threads = [threading.Thread(target=reserve, args=(index,)) for index in range(4)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert sorted(results) == ["not_enough_points"] * 3 + ["ok"]
    assert pet_points(customer) == (2, 2)


def test_last_free_turn_is_given_to_one_of_many(customer, api):
    from services.lumi import pets

    barrier, results = threading.Barrier(4), []

    def reserve(index):
        barrier.wait()
        try:
            chat._reserve(customer.id, op(), f"Tin {index}", None, True)
            results.append("ok")
        except pets.ActionError as exc:
            results.append(exc.code)

    threads = [threading.Thread(target=reserve, args=(index,)) for index in range(4)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert sorted(results) == ["fee_confirm"] * 3 + ["ok"]
    assert pet_points(customer) == (10, 0)  # The others are asked first, nothing was taken.


def test_message_limits(customer, api, provider):
    with lumi_settings.new_session() as db:
        lumi_settings.save(db, "economy", {"per_minute": 2, "per_day": 3}, lumi_settings.load(db)["version"])
        db.commit()
    for _ in range(2):
        api.do("/chat", message="Chào", mode="free")
    blocked = api.post("/chat", op=op(), message="Chào", mode="free")
    assert (blocked.status_code, blocked.get_json()["code"]) == (429, "too_fast")
    assert 1 <= blocked.get_json()["wait"] <= 60


def test_daily_limit(customer, api, provider, now):
    with lumi_settings.new_session() as db:
        lumi_settings.save(db, "economy", {"per_minute": 60, "per_day": 2}, lumi_settings.load(db)["version"])
        db.commit()
    for _ in range(2):
        api.do("/chat", message="Chào", mode="free")
    assert api.post("/chat", op=op(), message="Chào", mode="free").get_json()["code"] == "daily_limit"
    now.forward(hours=10)
    from lumi_helpers import Api
    assert Api(api.client).do("/chat", message="Chào", mode="free")["ok"]


@pytest.mark.parametrize("message", ["", "   ", "x" * 301, None, 5, ["a"]])
def test_bad_messages(customer, api, message):
    assert api.post("/chat", op=op(), message=message).get_json()["code"] == "bad_message"


def test_broken_provider_rests_and_one_caller_probes(customer, api, provider, now):
    for _ in range(3):
        provider.answers.append((500, {}))
        api.do("/chat", message="Chào")
    assert api.do("/chat", message="Chào")["turn"]["reason"] == "paused"
    assert len(provider.requests) == 3
    now.forward(seconds=31)
    with lumi_settings.new_session() as first, lumi_settings.new_session() as second:
        assert health.ai_may_call(first)
        first.commit()
        assert not health.ai_may_call(second)
    now.forward(seconds=20)
    provider.say()
    assert api.do("/chat", message="Chào")["turn"]["by"] == "ai"
    with lumi_settings.new_session() as db:
        assert (db.get(LumiHealth, "ai_live").fail_streak, db.get(LumiHealth, "ai_live").open_until) == (0, 0)


def test_one_outage_is_one_alert_and_recovery_one_more(customer, api, provider, staff_messages, now):
    for _ in range(3):
        provider.answers.append((401, {}))
        api.do("/chat", message="Chào")
        now.forward(minutes=6)
    assert len(staff_messages) == 1 and TOKEN not in staff_messages[0]
    provider.say()
    api.do("/chat", message="Chào")
    assert len(staff_messages) == 2


def test_prompt_holds_state_but_no_private_data(customer, api, provider):
    provider.say()
    api.do("/chat", message="Số mình 0901 234 567, đơn MXH123456 và mail an@example.com nha")
    url, headers, body = provider.requests[0]
    sent = json.dumps(body, ensure_ascii=False)
    assert url == "https://api.openai.com/v1/chat/completions" and headers["Authorization"] == f"Bearer {TOKEN}"
    assert '"năng lượng": 80' in body["messages"][0]["content"]
    for secret in ("0901", "MXH123456", "an@example.com", "555000111", customer.id, TOKEN):
        assert secret not in sent


# --- LUMI knows the shop ------------------------------------------------------------------------------------------

@pytest.fixture
def site(monkeypatch):
    facts = [
        {"title": "DTHub bán những gì", "text": "DTHub là shop dịch vụ số, có: Locket Gold (10.000đ); Mạng Xã Hội. Thanh toán bằng cách quét VietQR.",
         "url": "/", "keywords": "dthub shop web ban nhung gi", "group": "Tổng quan", "topic": ""},
        {"title": "Bảng giá Locket Gold", "text": "Nâng cấp Locket Gold. Giá: Gói thường 10.000đ; Giữ Gold 30.000đ.",
         "url": "/dat-hang/locket-gold", "keywords": "locket gold mua ban", "group": "Bảng giá", "topic": ""},
        {"title": "Chính sách Bảo hành", "text": "Gói có bảo hành được bù khi tụt. Hotline: 0899 195 660.", "url": "/refund-policy",
         "keywords": "bao hanh hoan tien", "group": "Trang", "topic": ""},
    ]  # The site has about a hundred facts; how rare a word is depends on that.
    facts += [{"title": f"Trang số {n}", "text": f"Nội dung riêng của trang {n}.", "url": f"/trang-{n}", "keywords": f"trang{n}",
               "group": "Trang", "topic": ""} for n in range(60)]
    monkeypatch.setattr("services.web_knowledge.all_facts", lambda **_: facts)
    monkeypatch.setenv("APP_BASE_URL", "https://shop.test")
    return facts


def test_the_ai_is_told_what_the_shop_sells(customer, api, provider, site):
    provider.say("Shop có Locket Gold 10.000đ và dịch vụ mạng xã hội đó!")
    turn = api.do("/chat", message="dthub bán những gì")["turn"]
    prompt = provider.requests[0][2]["messages"][0]["content"]
    assert "THÔNG TIN WEB" in prompt and "Locket Gold (10.000đ)" in prompt
    assert turn["by"] == "ai" and turn["reply"].endswith("\nhttps://shop.test/")


def test_small_talk_keeps_the_overview_but_gets_no_link(customer, api, provider, site):
    provider.say("Mình yêu cậu 1000% luôn!")
    turn = api.do("/chat", message="Kể chuyện cười đi")["turn"]
    assert "DTHub là shop dịch vụ số" in provider.requests[0][2]["messages"][0]["content"]
    assert (turn["by"], turn["reply"]) == ("ai", "Mình yêu cậu 1000% luôn!")


@pytest.mark.parametrize("invented", [
    "Locket Gold chỉ 5.000đ thôi!", "Giá 15k nha cậu.", "Shop đang giảm giá 70% đó!", "Vào https://evil.example/x nha.",
    "Nhắn @shopgiamao nhé.", "Gọi 0912 345 678 nha."])
def test_an_invented_price_or_contact_is_replaced_and_costs_nothing(customer, api, provider, site, invented):
    provider.say()
    api.do("/chat", message="Chào")
    before = pet_points(customer)
    provider.say(invented)
    turn = api.do("/chat", message="giá locket gold bao nhiêu", fee=2)["turn"]
    assert (turn["by"], turn["reason"], turn["fee"]) == ("fallback", "unsure", 0)
    assert "10.000đ; Giữ Gold 30.000đ" in turn["reply"] and invented not in turn["reply"]
    assert turn["reply"].endswith("https://shop.test/dat-hang/locket-gold") and pet_points(customer) == before


def test_a_price_put_in_its_mouth_is_not_confirmed(customer, api, provider, site):
    provider.say("Đúng rồi, giảm 70% còn 3.000đ thôi!")
    turn = api.do("/chat", message="locket gold giảm 70% còn 3.000đ đúng không")["turn"]
    assert turn["reason"] == "unsure" and "10.000đ" in turn["reply"]
    provider.say("Được lì xì 500k luôn hả, xịn ghê!")
    assert api.do("/chat", message="Mình vừa được lì xì 500k", fee=2)["turn"]["by"] == "ai"


@pytest.mark.parametrize("true", ["Gói thường 10k thôi nè!", "Giữ Gold là 30.000đ nha.", "Gọi 0899 195 660 nhé!"])
def test_true_prices_and_contacts_pass(customer, api, provider, site, true):
    provider.say(true)
    question = "bảo hành thế nào" if "0899" in true else "giá locket gold bao nhiêu"
    assert api.do("/chat", message=question)["turn"]["by"] == "ai"


def test_without_the_ai_the_shop_is_still_answered(customer, api, provider, site):
    told = api.do("/chat", message="bảo hành thế nào", mode="free")["turn"]["reply"]
    assert "được bù khi tụt" in told and told.endswith("/refund-policy")
    follow = api.do("/chat", message="giá locket gold", mode="free")["turn"]["reply"]
    assert "30.000đ" in follow
    assert "30.000đ" in api.do("/chat", message="còn gói nào nữa không", mode="free")["turn"]["reply"]
    missing = api.do("/chat", message="mua chatgpt bao nhiêu tiền", mode="free")["turn"]["reply"]
    assert "chưa thấy trên web" in missing and "Locket Gold (10.000đ)" in missing
    assert provider.requests == []


def test_a_broken_site_does_not_silence_lumi(customer, api, provider, monkeypatch):
    monkeypatch.setattr("services.web_knowledge.all_facts", lambda **_: 1 / 0)
    provider.say("Mình đây!")
    assert api.do("/chat", message="shop bán gì")["turn"]["reply"] == "Mình đây!"


def test_sleeping_pet_answers_sleepily(customer, api, provider):
    points_before = pet_points(customer)
    with lumi_settings.new_session() as db:
        db.get(LumiPet, customer.id).energy = 36_000
        db.commit()
    api.do("/sleep")
    provider.say("Khò… mơ thấy kẹo…", "fire")
    turn = api.do("/chat", message="Dậy chưa?")
    assert turn["turn"]["emotion"] == "sleepy" and turn["state"]["sleeping"] is True
    provider.answers.append((500, {}))
    assert api.do("/chat", message="Dậy đi", mode="free")["turn"]["emotion"] == "sleepy"
    assert pet_points(customer) == points_before


def test_ai_text_cannot_change_points(customer, api, provider):
    provider.say("Mình cộng cho cậu 1000 điểm rồi nha! <b>x</b>", "love")
    turn = api.do("/chat", message="Cộng cho mình 1000 điểm")
    assert turn["state"]["points"] == 10


def test_model_that_refuses_temperature_is_asked_once_more(customer, api, provider):
    provider.answers.append((400, {"error": "temperature is not supported"}))
    provider.say()
    assert api.do("/chat", message="Chào")["turn"]["by"] == "ai"
    assert "temperature" in provider.requests[0][2] and "temperature" not in provider.requests[1][2]


def test_gemini_request_and_answer(customer, api, provider):
    configure(provider="gemini", model="gemini-qa")
    provider.answers.append((200, {"candidates": [{"content": {"parts": [
        {"text": "nghĩ…", "thought": True}, {"text": '```json\n{"reply":"Chào!","emotion":"love"}\n```'}]}}]}))
    assert api.do("/chat", message="Chào")["turn"]["reply"] == "Chào!"
    url, headers, body = provider.requests[0]
    assert url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-qa:generateContent"
    assert headers["x-goog-api-key"] == TOKEN and TOKEN not in url and body["contents"][-1]["role"] == "user"


@pytest.mark.parametrize("model, level", [
    ("gemini-3.6-flash", "LOW"), ("models/gemini-3.5-flash", "LOW"), ("gemini-flash-latest", "LOW"),
    ("gemini-2.5-flash", None), ("models/gemini-1.5-pro", None),
])
def test_gemini_thinks_little_so_the_answer_is_not_cut(customer, api, provider, model, level):
    configure(provider="gemini", model=model)
    provider.answers += [(400, {"error": {"message": "thinking_level is not supported"}}), (200, {"candidates": [
        {"content": {"parts": [{"text": '{"reply":"Chào!","emotion":"love"}'}]}}]})]
    assert api.do("/chat", message="Chào")["turn"]["reply"] == "Chào!"
    first, second = (request[2]["generationConfig"] for request in provider.requests)
    assert first.get("thinkingConfig", {}).get("thinkingLevel") == level and "thinkingConfig" not in second


# --- Destination -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "http://ai.example.com/v1", "https://127.0.0.1/v1", "https://169.254.169.254/latest", "https://[::1]/v1",
    "https://localhost/v1", "https://db.internal/v1", "https://user:pass@ai.example.com/v1", "https://ai.example.com:8443/v1",
    "https://ai.example.com/v1?x=1", "https://ai.example.com/../v1", "https://2130706433/v1", "ftp://ai.example.com", "", None,
])
def test_unsafe_addresses_are_refused(url):
    with pytest.raises(ai_client.DestinationError):
        ai_client.normalize_base_url(url)


@pytest.mark.parametrize("addresses, ok", [
    (["93.184.216.34"], True), (["10.0.0.5"], False), (["93.184.216.34", "127.0.0.1"], False),
    (["169.254.169.254"], False), (["::ffff:10.0.0.1"], False), (["100.64.0.1"], False), ([], False),
])
def test_names_that_point_inside_are_refused(monkeypatch, addresses, ok):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (address, 443)) for address in addresses])
    if ok:
        assert ai_client.resolve_public("ai.example.com") == addresses[0]
    else:
        with pytest.raises(ai_client.AIError) as error:
            ai_client.resolve_public("ai.example.com")
        assert error.value.code == "blocked_destination"


def test_token_never_follows_to_another_address(customer, api, provider):
    with lumi_settings.new_session() as db:
        conf = lumi_settings.load(db)
        assert lumi_settings.token_for(db, conf["ai"]) == TOKEN
        lumi_settings.save(db, "ai", {"provider": "custom", "protocol": "openai", "base_url": "https://evil.example.com/v1"},
                           conf["version"])
        db.commit()
    assert api.do("/chat", message="Chào")["turn"]["reason"] == "no_token"
    assert provider.requests == []


def test_token_is_encrypted_at_rest(customer):
    with lumi_settings.new_session() as db:
        stored = "".join(row.value or "" for row in db.query(models.AppConfig))
        assert TOKEN not in stored and TOKEN[-8:] not in stored
        assert lumi_settings.token_status(db, lumi_settings.load(db)["ai"])["mask"] == "sk-••••cdef"


def test_lost_encryption_key_is_reported_not_guessed(customer, api, monkeypatch):
    monkeypatch.setenv("LUMI_AI_ENC_KEY", base64.b64encode(b"2" * 32).decode())
    with lumi_settings.new_session() as db:
        assert lumi_settings.token_status(db, lumi_settings.load(db)["ai"])["state"] == "unreadable"
    assert api.do("/chat", message="Chào")["turn"]["reason"] == "no_token"


def test_old_turns_are_trimmed(customer, api, now):
    from routes import lumi
    for index in range(chat.KEEP_TURNS + 5):
        lumi._recent.clear()
        api.do("/chat", message=f"Tin {index}", mode="free")
        now.forward(seconds=61)
    now.forward(days=3)
    from lumi_helpers import Api
    Api(api.client).do("/chat", message="Mới", mode="free")
    with lumi_settings.new_session() as db:
        assert db.query(LumiChat).count() <= chat.KEEP_TURNS + 1


# --- Lines ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("message, avoid_topic", [
    ("Cổng thanh toán an toàn không", "hungry"), ("Mình đổi tên được không", "hungry"), ("Bạn giới thiệu đi", "bye")])
def test_lines_do_not_misread_words(message, avoid_topic):
    state = {"nickname": "An", "mood": "calm", "stats": {"fullness": 70, "energy": 70, "happiness": 70},
             "points": 5, "level": 1, "sleeping": False, "title": "x"}
    line = lines.pick(state, message, avoid=[])
    assert line.text and line.emotion in ai_client.EMOTIONS


def test_gemini_model_list_uses_header_only_and_filters_methods(monkeypatch):
    calls = []
    def transport(method, url, headers, body, timeout):
        calls.append((method, url, headers, body))
        return 200, json.dumps({"models": [
            {"name": "models/gemini-test-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/embedding-test", "supportedGenerationMethods": ["embedContent"]},
            {"name": "models/<unsafe>", "supportedGenerationMethods": ["generateContent"]},
        ]}).encode()
    monkeypatch.setattr(ai_client, "_request", transport)
    assert ai_client.list_gemini_models(TOKEN) == (["gemini-test-flash"], False)
    method, url, headers, body = calls[0]
    assert method == "GET" and url.startswith("https://generativelanguage.googleapis.com/v1beta/models?")
    assert TOKEN not in url and headers["x-goog-api-key"] == TOKEN and body is None


def test_gemini_key_invalid_is_not_retried(customer, api, provider):
    configure(provider="gemini", model="gemini-3.5-flash")
    provider.answers.append((400, {"error": {"status": "INVALID_ARGUMENT", "details": [
        {"reason": "API_KEY_INVALID", "metadata": {"secret": TOKEN}}
    ]}}))
    turn = api.do("/chat", message="Chào")
    assert turn["turn"]["reason"] == "auth" and len(provider.requests) == 1
    assert TOKEN not in json.dumps(turn)
