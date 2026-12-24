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


def test_price_card_long_service_name_conditions_and_short_safe_link():
    from services.telegram_price_consult import consult_mxh_price
    from utils import compute_mxh_unit_and_total
    cfg = {"services":[{"service_id":"123","tangtim_service_id":123,"platform":"tiktok","action":"like",
        "name":"TikTok Likes Tây S3 ~ Cheapest ~ 2k/Days ~ Lên từ từ trong ngày & <gói>",
        "price_per_unit":15.75,"min":50,"max":200}]}
    def quote(cfg, item, **kwargs):
        assert kwargs["quote_only"]
        return compute_mxh_unit_and_total(cfg["services"][0],cfg,item["quantity"])
    result=consult_mxh_price({"platform":"tiktok","action":"like","quantity":None},base_url="https://dth206.vercel.app",cfg=cfg,quote_fn=quote)
    reply=result["reply"]
    assert "TikTok Likes Tây S3" in reply
    assert "15,75đ/lượt" in reply and "15.750đ/1.000 lượt" in reply
    assert "Tối thiểu 50 • tối đa 200 lượt" in reply and "VietQR tối thiểu 2.000đ" in reply
    assert "50 lượt: <b>1.000đ</b>" in reply and "Mã gói: <code>123</code>" in reply
    assert "Lên từ từ trong ngày" in reply and "<gói>" not in reply
    assert '<a href="https://dth206.vercel.app/?tab=mxh&amp;service_id=123">Xem gói trên DTHub →</a>' in reply
    assert result["order_url"] == "https://dth206.vercel.app/?tab=mxh&service_id=123"


def test_customer_empathy_is_local_and_service_bounded(monkeypatch):
    seen = []
    monkeypatch.setattr(conversation, "_generate", lambda *a, **kw: seen.append(a) or "")
    for text in ("mình buồn vì video ít người xem", "mình lo mất tiền"):
        out = customer.handle_classified_telegram_message(None, SimpleNamespace(), "111", text, send_fn=lambda *a: None)
        assert out["action"] == "ai_other_reply" and "Mình hiểu" in out["reply"]
    assert not seen
    assert conversation.customer_concern_reply("mình buồn vì chuyện gia đình", {}) == ""
    assert conversation.customer_concern_reply("mình lo vì đơn hàng chưa chạy", {"platform":"tiktok"}) == ""


def test_admin_context_namespace_encryption_and_expiry(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    import models, time
    engine=create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine,tables=[models.TelegramCustomerSession.__table__])
    factory=sessionmaker(bind=engine)
    monkeypatch.setattr(models,"SessionLocal",factory)
    monkeypatch.setenv("SESSION_SECRET","qa-only-secret-"+"x"*40)
    conversation._admin_history("111",[{"role":"user","content":"gợi ý cuối tuần"}])
    db=factory()
    try:
        row=db.query(models.TelegramCustomerSession).filter_by(chat_id="admin_ai:111").one()
        assert "gợi ý cuối tuần" not in row.draft_json
        assert db.query(models.TelegramCustomerSession).filter_by(chat_id="111").first() is None
        assert conversation._admin_history("111")[0]["content"] == "gợi ý cuối tuần"
        draft=row.get_draft()
        draft["admin_conversation"]["expires"]=time.time()-1
        row.set_draft(draft)
        db.commit()
        assert conversation._admin_history("111") == []
        db.expire_all()
        assert row.get_draft() == {}
    finally:
        db.close()
        engine.dispose()
