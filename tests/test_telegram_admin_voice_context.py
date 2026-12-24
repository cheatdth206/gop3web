"""Admin voice/context regressions: actual entry point, encrypted disposable DB."""
import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
from services import ai_common, telegram_admin_bot as bot
from services import telegram_conversation as chat
from services import telegram_payload_crypto as crypto
from services import telegram_admin_broadcast_commands as broadcast


@pytest.fixture
def memory(monkeypatch):
    engine=create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine,tables=[models.TelegramCustomerSession.__table__])
    factory=sessionmaker(bind=engine)
    monkeypatch.setattr(models,"SessionLocal",factory)
    monkeypatch.setenv("SESSION_SECRET","qa-primary-test-secret-"+"x"*40)
    monkeypatch.setattr(bot,"_is_admin",lambda v,cfg=None:str(v)=="111")
    monkeypatch.setattr(broadcast,"is_broadcast_command_or_state",lambda *a,**kw:False)
    monkeypatch.setattr(chat,"_LIMIT",ai_common.InMemoryRateLimiter(max_requests=12))
    sent=[]
    monkeypatch.setattr(bot,"tg_send_message",lambda cid,text,**kw:sent.append(text) or {"ok":True})
    yield factory,sent
    engine.dispose()


def test_actual_admin_capability_sad_ack_then_followup_preserves_context(memory,monkeypatch):
    factory,sent=memory
    captured=[]
    monkeypatch.setattr(ai_common,"get_telegram_ai_provider_config",lambda:{"provider":"gemini","model":"gemini-qa","api_key":"synthetic-only"})
    def fake(**kwargs):
        captured.append(kwargs)
        return {"reply":"Ừ, mình nghe. Bạn muốn bắt đầu từ chuyện nào?"}
    monkeypatch.setattr(ai_common,"call_llm_structured_json",fake)
    def ask(text):
        result=bot.process_telegram_message({"text":text,"from":{"id":111},"chat":{"id":111,"type":"private"}},cfg={})
        assert result["handled"] and result["ok"]
        return sent[-1]
    capability=ask("bạn có thể làm gì?")
    for word in ("doanh thu","lợi nhuận","đơn lỗi","giao dịch chưa khớp","Zalo","giá Locket","tâm sự","không tự duyệt"):
        assert word in capability
    sad=ask("hôm nay tôi buồn")
    assert "Mình nghe đây" in sad and "chuyện gì" in sad and "Chào bạn" not in sad
    ack=ask("ok")
    assert "kể tiếp" in ack and "Chào" not in ack and "trợ lý" not in ack
    assert not captured
    assert len(chat._admin_history("111"))==6
    response=ask("mình muốn nói chuyện tiếp")
    assert "chuyện nào" in response and len(captured)==1
    messages=captured[0]["messages"]
    assert any(m["role"]=="user" and "hôm nay tôi buồn" in m["content"] for m in messages)
    assert any(m["role"]=="assistant" and "kể tiếp" in m["content"] for m in messages)
    assert any(m["role"]=="user" and m["content"]=="ok" for m in messages)
    assert messages[-1]=={"role":"user","content":"mình muốn nói chuyện tiếp"}
    assert all(messages[i]["role"]!=messages[i+1]["role"] for i in range(len(messages)-1))
    with factory() as db:
        row=db.query(models.TelegramCustomerSession).filter_by(chat_id="admin_ai:111").one()
        assert "tôi buồn" not in row.draft_json and "kể tiếp" not in row.draft_json
        assert db.query(models.TelegramCustomerSession).filter_by(chat_id="111").first() is None
    assert len(chat._admin_history("111"))==6


def test_admin_context_uses_strong_alternate_and_recovers_bad_cipher(memory,monkeypatch):
    factory,_=memory
    monkeypatch.setenv("SESSION_SECRET","too-short")
    monkeypatch.setenv("HMAC_SECRET_KEY","qa-strong-fallback-"+"x"*40)
    # Existing unrelated workflow cipher behavior is not changed.
    with pytest.raises(RuntimeError):
        crypto.telegram_cipher(b"other-purpose")
    chat._admin_history("111",[{"role":"user","content":"mình buồn"},{"role":"assistant","content":"Mình nghe đây."}])
    assert chat._admin_history("111")[0]["content"]=="mình buồn"
    with factory() as db:
        row=db.query(models.TelegramCustomerSession).filter_by(chat_id="admin_ai:111").one()
        draft=row.get_draft()
        draft["admin_conversation"]["cipher"]="invalid-old-key-cipher"
        draft["admin_conversation"]["expires"]=time.time()+120
        row.set_draft(draft);db.commit()
    assert chat._admin_history("111")==[]
    chat._admin_history("111",[{"role":"user","content":"chuyện mới"},{"role":"assistant","content":"Mình nghe."}])
    assert chat._admin_history("111")[0]["content"]=="chuyện mới"


def test_admin_no_plaintext_when_key_missing_and_no_repeated_greeting(memory,monkeypatch):
    factory,sent=memory
    monkeypatch.setenv("SESSION_SECRET","short")
    monkeypatch.delenv("HMAC_SECRET_KEY",raising=False)
    monkeypatch.delenv("SECRET_KEY",raising=False)
    monkeypatch.setattr(chat,"_generate",lambda *a,**kw:pytest.fail("Pure acknowledgment must not call AI"))
    reply=chat.admin_chat("ok","111")
    assert "Mình nghe đây" in reply and "Chào" not in reply
    with factory() as db:
        assert db.query(models.TelegramCustomerSession).filter_by(chat_id="admin_ai:111").first() is None


def test_history_sanitizes_and_combines_one_sided_old_turns():
    turns=chat._provider_turns([{"role":"assistant","content":"old greeting"},
        {"role":"user","content":"hello hung@example.com"},{"role":"user","content":"tiếp"},
        {"role":"assistant","content":"token abc123"},{"role":"assistant","content":"mình nghe"}],"nói tiếp")
    assert turns[0]["role"]=="user" and turns[0]["content"]=="hello [ẩn]\ntiếp"
    assert "hung@example.com" not in str(turns) and "abc123" not in str(turns)
    assert [x["role"] for x in turns]==["user","assistant","user"]


def test_customer_ack_is_short_and_still_scope_bounded(monkeypatch):
    monkeypatch.setattr(chat,"_generate",lambda *a,**kw:pytest.fail("Acknowledgement/out-of-scope should stay local"))
    reply=chat.customer_chat("ok",{"platform":"tiktok"},"222")
    assert "chọn gói" in reply and "Chào" not in reply
    out=chat.customer_chat("thời tiết sao",{},"222")
    assert "DTHub" in out and "dịch vụ" in out


def test_safe_intent_only_complete_phrases_and_valid_followup():
    from services.telegram_price_consult import safe_intent_text
    assert safe_intent_text("thời tiết sao") == ""
    assert safe_intent_text("mình nói chuyện thời tiết") == ""
    assert safe_intent_text("thời tiết sao", {"platform":"tiktok"}) == ""
    assert safe_intent_text("tiết") == ""
    assert safe_intent_text("tiết kiệm") == "tiet kiem"
    assert "tiet kiem" in safe_intent_text("gói tiết kiệm TikTok")
    assert "tu van" in safe_intent_text("tư vấn thêm", {"platform":"tiktok"})
    assert safe_intent_text("xin chào Hùng hung@example.com @private_handle") == "xin chao"
