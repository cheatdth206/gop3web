from types import SimpleNamespace
from services import ai_admin_assistant as admin
from services import ai_telegram_classifier as customer
from services import telegram_conversation as conversation
from services.telegram_price_consult import parse_price_request, consult_mxh_price


def test_admin_plain_and_slash_budget_conversation(monkeypatch):
    monkeypatch.setattr(conversation, "_admin_history", lambda *a: [])
    monkeypatch.setattr(conversation, "_generate", lambda *a, **kw: "")
    sent = []
    for msg in ("tôi có 20k nên mua gì", "/ai tôi có 20k nên mua gì"):
        out = admin.handle_admin_ai_message({"text":msg,"from":{"id":111},"chat":{"id":111,"type":"private"}}, {}, is_admin=lambda *a: True, send_message=lambda cid, reply: sent.append(reply) or {"ok":True})
        assert out["handled"]
    assert all("20.000" in text and "ngân sách" in text for text in sent)


def test_admin_general_provider_and_private_guard(monkeypatch):
    monkeypatch.setattr(conversation, "_admin_history", lambda *a: [])
    seen = []
    monkeypatch.setattr(conversation, "_generate", lambda role, signal, *a, **kw: seen.append(signal) or "Mình gợi ý đọc sách hoặc đi bộ.")
    sent = []
    msg = {"text":"gợi ý việc làm cuối tuần","from":{"id":111},"chat":{"id":111,"type":"private"}}
    assert admin.handle_admin_ai_message(msg, {}, is_admin=lambda *a: True, send_message=lambda cid, reply: sent.append(reply) or {"ok":True})["handled"]
    assert seen and "đọc sách" in sent[-1]
    msg["chat"]["type"] = "group"
    assert not admin.handle_admin_ai_message(msg, {}, is_admin=lambda *a: True, send_message=lambda *a: None)["is_admin"]
    assert len(seen) == 1


def test_secret_redaction_and_no_private_history():
    assert conversation.safe_general_text("token abc123") == ""
    cleaned = conversation.safe_general_text("chào 0900000000 @private_name someone@example.com")
    assert "0900000000" not in cleaned and "private_name" not in cleaned and "example.com" not in cleaned


def test_customer_budget_context_clarifies_then_quotes():
    ask = parse_price_request("tôi có 20k nên mua gì")
    assert ask["budget_vnd"] == 20000 and ask["platform"] is None
    reply = consult_mxh_price(ask, base_url="https://dth206.vercel.app")
    assert "20.000đ" in reply["reply"] and "TikTok" in reply["reply"]
    next_ask = parse_price_request("TikTok", ask)
    assert next_ask["platform"] == "tiktok" and next_ask["budget_vnd"] == 20000
    final = parse_price_request("tim", next_ask)
    assert final["action"] == "like" and final["budget_vnd"] == 20000


def test_customer_chat_warm_and_bound_when_ai_unavailable(monkeypatch):
    monkeypatch.setattr(conversation, "_generate", lambda *a, **kw: "")
    monkeypatch.setattr(customer, "classify_customer_message", lambda *a, **kw: ({"intent":"khac"},200))
    sent=[]
    out=customer.handle_classified_telegram_message(None, SimpleNamespace(), "111", "xin chào", send_fn=lambda c,r: sent.append(r))
    assert "Chào bạn" in out["reply"]
    out=customer.handle_classified_telegram_message(None, SimpleNamespace(), "111", "thời tiết sao", send_fn=lambda c,r: sent.append(r))
    assert "DTHub" in out["reply"] and "dịch vụ" in out["reply"]
