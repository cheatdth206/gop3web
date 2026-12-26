"""Customer bot answers from the website's own content; staff bot turns sentences into real admin commands.

No network, no real bot, no real AI: model calls are replaced, commands are captured.
"""
from types import SimpleNamespace

import pytest

from services import ai_admin_assistant as admin
from services import ai_telegram_classifier as customer
from services import telegram_admin_agent as agent
from services import telegram_conversation as conversation
from services import web_knowledge

FACTS = [
    {"title": "LUMI-DTH: lượt chat và điểm", "url": "/lumi", "group": "LUMI", "keywords": "lumi thu cung diem chat ai luot nhan free mien phi mot ngay moi ngay",
     "text": "Mỗi ngày có 5 lượt chat AI miễn phí; từ lượt thứ 6 mỗi lượt tốn 2 điểm. Tối đa 120 tin mỗi ngày."},
    {"title": "Đặt dịch vụ tại DTHub có cần cung cấp mật khẩu tài khoản không?", "url": "/so-tay/faq", "group": "Sổ tay", "keywords": "",
     "text": "Tuyệt đối KHÔNG. Chỉ cần UID hoặc đường dẫn công khai, không hỏi mật khẩu hay mã OTP."},
    {"title": "Tăng view TikTok", "url": "/dich-vu/tang-view-tiktok", "group": "Dịch vụ", "keywords": "tang view tiktok", "text": "Tăng lượt xem TikTok."},
]


@pytest.fixture(autouse=True)
def _site_facts(monkeypatch):
    monkeypatch.setattr(web_knowledge, "all_facts", lambda **kw: FACTS)
    monkeypatch.setattr(conversation, "_generate", lambda *a, **kw: "")
    monkeypatch.setattr(conversation, "_admin_history", lambda *a, **kw: [])
    # No provider key: the answer must come from the facts themselves.
    monkeypatch.setattr("services.ai_common.get_telegram_ai_provider_config", lambda: {"provider": "", "api_key": "", "model": ""})


# --- customer bot ----------------------------------------------------------------------------------

def _ask(text):
    sent = []
    out = customer.handle_classified_telegram_message(None, SimpleNamespace(), "111", text, send_fn=lambda c, r: sent.append(r))
    return out, sent


def test_lumi_question_is_answered_not_turned_into_a_price_question():
    out, sent = _ask("mỗi ngày có bao nhiêu lượt nhắn với lumi free")
    assert out["action"] == "ai_site_answer"
    assert "5 lượt" in sent[0] and "Bạn muốn xem giá dịch vụ nào" not in sent[0]


def test_password_question_with_a_sensitive_word_is_still_answered_locally():
    out, sent = _ask("đặt dịch vụ có cần mật khẩu không")
    assert out["action"] == "ai_site_answer" and "KHÔNG" in sent[0]


def test_platform_and_action_price_questions_still_use_live_prices(monkeypatch):
    called = []
    monkeypatch.setattr("services.telegram_price_consult.consult_mxh_price",
                        lambda req, **kw: called.append(req) or {"reply": "bảng giá thật", "status": "ok"})
    monkeypatch.setattr(customer, "_rule_based_classify", lambda t: {"intent": "khac", "order_id": None, "urgency": 1, "summary": ""})
    out, _ = _ask("giá tim tiktok")
    assert called and out["action"] == "ai_price_reply"


def test_unknown_topic_falls_back_to_bounded_chat():
    out, sent = _ask("thời tiết hôm nay thế nào")
    assert out["action"] == "ai_other_reply"


def test_model_answer_with_invented_numbers_or_links_is_rejected(monkeypatch):
    found = FACTS[:1]
    assert web_knowledge.grounded("Mỗi ngày có 5 lượt miễn phí, thêm lượt tốn 2 điểm.", found, "lumi")
    assert not web_knowledge.grounded("Mỗi ngày có 50 lượt miễn phí.", found, "lumi")
    assert not web_knowledge.grounded("Xem https://evil.example/x để biết thêm", found, "lumi")
    assert web_knowledge.grounded("Xem thêm tại /lumi nhé", found, "lumi")


def test_identifiers_never_reach_the_model(monkeypatch):
    sent_to_model = []
    monkeypatch.setattr("services.ai_common.get_telegram_ai_provider_config",
                        lambda: {"provider": "gemini", "api_key": "fake", "model": "gemini-x"})
    monkeypatch.setattr("services.ai_common.call_llm_structured_json",
                        lambda **kw: sent_to_model.append(kw) or {"reply": "Mỗi ngày có 5 lượt chat AI miễn phí."})
    result = web_knowledge.answer("lumi free mỗi ngày bao nhiêu lượt, sdt 0912345678 mail a@b.com")
    assert result["source"] == "ai"
    blob = str(sent_to_model)
    assert "0912345678" not in blob and "a@b.com" not in blob


# --- staff bot -------------------------------------------------------------------------------------

@pytest.mark.parametrize("sentence,command", [
    ("duyệt đơn CS12AB34 giúp mình", "/duyet CS12AB34"),
    ("hủy đơn TT998877 nhé", "/huy TT998877"),
    ("đẩy lại đơn HL445566", "/day HL445566"),
    ("hoàn thành đơn LK123456", "/hoanthanh LK123456"),
    ("tìm đơn 0987654321", "/tim 0987654321"),
    ("cho mình xem thống kê", "/stats"),
    ("bật popup lên", "/popup_on"),
    ("giftcode DTH206 cộng 10 lượt", "/giftcode DTH206 +10"),
])
def test_sentences_become_the_matching_admin_command(sentence, command):
    plan = agent.plan_from_rules(sentence)
    assert plan and not plan["missing"]
    assert (agent.COMMANDS[plan["command"]][0] + (" " + plan["arg"] if plan["arg"] else "")) == command
    assert agent.valid(plan["command"], plan["arg"])


def test_questions_about_orders_are_not_treated_as_orders_to_act_on():
    assert agent.plan_from_rules("hôm nay duyệt bao nhiêu đơn rồi?") is None
    assert agent.plan_from_rules("sao đơn bị hủy nhiều thế") is None


def test_missing_code_is_asked_for_instead_of_guessing():
    plan = agent.plan_from_rules("hủy đơn giúp mình")
    assert plan["command"] == "cancel" and plan["missing"] == "mã đơn"


def test_command_arguments_are_validated():
    assert not agent.valid("approve", "CS1; DROP TABLE")
    assert not agent.valid("approve", "")
    assert not agent.valid("stats", "extra")
    assert not agent.valid("not-a-command", "x")


def _msg(text):
    return {"text": text, "from": {"id": 111}, "chat": {"id": 111, "type": "private"}, "message_id": 7, "date": 1}


def test_change_request_runs_the_real_command_which_owns_the_confirmation():
    sent, ran = [], []
    out = admin.handle_admin_ai_message(_msg("duyệt đơn CS12AB34 giúp mình"), {}, is_admin=lambda *a: True,
                                        send_message=lambda c, r: sent.append(r) or {"ok": True},
                                        run_command=lambda m: ran.append(m) or {"ok": True})
    assert out["handled"] and out["action"] == "admin_agent_command"
    assert ran and ran[0]["text"] == "/duyet CS12AB34" and ran[0]["chat"]["id"] == 111
    assert "Xác nhận" in sent[0]


def test_agent_command_goes_through_the_two_step_confirmation_check():
    from services.telegram_admin_intents import message_requires_confirmation
    for name, (slash, pattern, mutates, _) in agent.COMMANDS.items():
        sample = {"text": slash + (" CS12AB34 +5" if pattern else "")}
        if slash in ("/giftcode",):
            sample = {"text": "/giftcode DTH206 +5"}
        if slash == "/popup":
            sample = {"text": "/popup Xin chào"}
        if slash in ("/bank", "/sync", "/popup_on", "/popup_off", "/popup_clear") or mutates:
            assert message_requires_confirmation(sample, None), name


def test_reading_questions_still_use_the_old_assistant(monkeypatch):
    sent = []
    monkeypatch.setattr(admin, "answer_admin_question", lambda *a, **kw: "Doanh thu hôm nay: 1.000đ")
    out = admin.handle_admin_ai_message(_msg("doanh thu hôm nay"), {}, is_admin=lambda *a: True,
                                        send_message=lambda c, r: sent.append(r) or {"ok": True}, run_command=lambda m: {"ok": True})
    assert sent == ["Doanh thu hôm nay: 1.000đ"] and out["handled"]


def test_model_plan_only_sees_placeholders_and_cannot_pick_outside_the_catalog(monkeypatch):
    seen = []
    monkeypatch.setattr("services.ai_common.get_telegram_ai_provider_config",
                        lambda: {"provider": "gemini", "api_key": "fake", "model": "gemini-x"})

    def fake(**kw):
        seen.append(kw)
        return {"reply": "Ok mở đơn nhé", "command": "order", "arg": "{C1}"}
    monkeypatch.setattr("services.ai_common.call_llm_structured_json", fake)
    plan = agent.plan_from_model("coi giùm tình hình cái CS12AB34 xem sao", [])
    assert plan["command"] == "order" and plan["arg"] == "CS12AB34"
    assert "CS12AB34" not in str(seen[0]["messages"])
    monkeypatch.setattr("services.ai_common.call_llm_structured_json", lambda **kw: {"reply": "x", "command": "rm -rf", "arg": ""})
    assert agent.plan_from_model("làm gì đó", [])["command"] == "none"


def test_plain_chat_and_site_questions_reach_the_conversation():
    sent = []
    out = admin.handle_admin_ai_message(_msg("lumi mỗi ngày chat miễn phí mấy lượt vậy"), {}, is_admin=lambda *a: True,
                                        send_message=lambda c, r: sent.append(r) or {"ok": True}, run_command=lambda m: {"ok": True})
    assert out["handled"] and "5 lượt" in sent[0]


def test_non_admin_and_group_chats_get_nothing():
    ran = []
    msg = _msg("duyệt đơn CS12AB34")
    msg["chat"]["type"] = "group"
    out = admin.handle_admin_ai_message(msg, {}, is_admin=lambda *a: True, send_message=lambda *a: None, run_command=lambda m: ran.append(m))
    assert not out["is_admin"] and not ran
    out = admin.handle_admin_ai_message(_msg("duyệt đơn CS12AB34"), {}, is_admin=lambda *a: False, send_message=lambda *a: None, run_command=lambda m: ran.append(m))
    assert not out["is_admin"] and not ran


def test_model_planner_is_not_called_for_plain_chat(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "plan_from_model", lambda *a, **kw: calls.append(a) or None)
    assert agent.handle(_msg("gợi ý việc làm cuối tuần"), "gợi ý việc làm cuối tuần", send_message=lambda *a: None, run_command=None) is None
    assert not calls
    agent.handle(_msg("coi giùm cái CS12AB34"), "coi giùm cái CS12AB34", send_message=lambda *a: None, run_command=None)
    assert calls


def test_sentence_reaches_the_real_confirmation_and_nothing_runs_before_the_tap(monkeypatch):
    """Through the real admin handler: the sentence only produces a confirmation card."""
    import services.telegram_admin_bot as bot
    import telegram_helpers as helpers

    monkeypatch.setenv("SESSION_SECRET", "s" * 64)  # fake key so the confirmation can be sealed
    monkeypatch.setattr(bot, "_is_admin", lambda *a, **kw: True)
    sent, approved = [], []
    monkeypatch.setattr(bot, "tg_send_message", lambda chat, text, **kw: sent.append(text) or {"ok": True})
    monkeypatch.setattr(bot, "_action_order_approve", lambda code: approved.append(code) or (True, "ok"))
    monkeypatch.setattr(bot, "_render_order_detail", lambda code, banner="": (f"detail {code}", {"inline_keyboard": []}))
    monkeypatch.setattr(bot, "is_cart_batch_code", lambda *a, **kw: False)
    monkeypatch.setattr(bot, "_get_cfg", lambda: {})

    message = _msg("duyệt đơn CS12AB34 giúp mình")
    first, tokens = helpers._capture_intents(lambda: bot.process_telegram_message(message, cfg={}))
    assert first.get("confirmation_required") is True, first
    assert not approved, "nothing may run before the admin taps Confirm"
    assert len(tokens) == 1
    assert any("Xác nhận" in text or "xác nhận" in text for text in sent)
    helpers._press_confirm(tokens, 111, {})
    assert approved == ["CS12AB34"]
