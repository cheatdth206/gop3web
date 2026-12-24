"""Live screenshot regressions; isolated DB/provider fixtures, no external traffic."""
import datetime as dt
import io
from urllib.error import HTTPError

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
from services import ai_admin_assistant as admin
from services import ai_telegram_classifier as classifier
from services import telegram_conversation as conversation
from services import telegram_price_consult as prices
from services import ai_common


@pytest.fixture
def localdb(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine, tables=[models.Order.__table__, models.TelegramCustomerSession.__table__])
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(models, "SessionLocal", factory)
    yield factory
    engine.dispose()


def test_real_admin_sales_phrases_use_today_canonical_money_and_services(localdb, monkeypatch):
    now = dt.datetime(2026, 12, 25, 0, 15, tzinfo=models.VN_TZ)
    monkeypatch.setattr(models, "now_gmt7", lambda: now)
    start = now.replace(hour=0, minute=0)
    def add(db, key, service, status, amount, created, paid=None, extra=None):
        order = models.Order(order_id=key, service_type=service, package_name="PRIVATE TEST CUSTOMER",
                             token=key+"token", amount=amount, cost_amount=10, status=status,
                             created_at=created, paid_at=paid, zalo="0900000000")
        if extra:
            import json
            order.extra_data = json.dumps(extra)
        db.add(order)
    with localdb() as db:
        add(db,"TTA001","mxh","PAID",10000,start-dt.timedelta(minutes=5),start)
        add(db,"TTA002","mxh","PROCESSING",7000,start+dt.timedelta(minutes=1),start+dt.timedelta(minutes=1),{"cash_paid_amount":5000,"voucher_used_amount":2000})
        add(db,"LKA003","locket","COMPLETED",3000,start+dt.timedelta(minutes=1),start+dt.timedelta(minutes=2))
        add(db,"TTA004","mxh","PENDING",8000,start+dt.timedelta(minutes=2))
        add(db,"TTA005","mxh","PARTIAL_PAID",4000,start+dt.timedelta(minutes=3))
        add(db,"TTA006","mxh","PAID",92000,start-dt.timedelta(minutes=2),start-dt.timedelta(minutes=1))
        add(db,"TTA007","mxh","CANCELLED",50000,start+dt.timedelta(minutes=4))
        db.commit()
    def no_ai(*a, **kw):
        raise AssertionError("Known admin sales question must not call AI")
    monkeypatch.setattr(conversation, "admin_chat", no_ai)
    monkeypatch.setattr(admin, "_intent_from_model", no_ai)
    sent = []
    for phrase in ("hôm nay bán được gì rồi", "nay bán được bao nhiêu", "/ai hôm nay bán dịch vụ gì"):
        result=admin.handle_admin_ai_message({"text":phrase,"from":{"id":111},"chat":{"id":111,"type":"private"}}, {}, is_admin=lambda *a: True, send_message=lambda c,r: sent.append(r) or {"ok":True})
        assert result["handled"]
        reply = sent[-1]
        assert "25/12/2026" in reply and "GMT+7" in reply
        assert "Đơn đã thanh toán: <b>3</b>" in reply
        assert "Thực thu: <b>18.000đ</b>" in reply and "Voucher: 2.000đ" in reply
        assert "chờ tiền: <b>1</b>" in reply and "Thanh toán thiếu: <b>1</b>" in reply
        assert "Mạng xã hội: 2 đơn" in reply and "Locket: 1 đơn" in reply
        assert "PRIVATE TEST CUSTOMER" not in reply and "0900000000" not in reply and "92.000" not in reply
    assert admin._local_intent("tôi có thể bán được gì") == "unknown"


def test_budget_followup_ins_real_session_and_quote(localdb, monkeypatch):
    from utils import compute_mxh_unit_and_total
    cfg={"services":[{"service_id":"QA42","tangtim_service_id":42,"platform":"instagram","action":"like",
        "name":"Instagram Likes QA","price_per_unit":3.5,"min":100,"max":5000}]}
    real_consult = prices.consult_mxh_price
    def quote(cfg, item, **kw):
        assert kw["quote_only"] is True
        assert item["service_id"] == "QA42"
        return compute_mxh_unit_and_total(cfg["services"][0], cfg, item["quantity"])
    monkeypatch.setattr(prices,"consult_mxh_price",lambda request, **kw: real_consult(request,cfg=cfg,quote_fn=quote,**kw))
    monkeypatch.setattr(conversation,"_generate",lambda *a,**kw: pytest.fail("Known price consult must not invoke AI"))
    with localdb() as db:
        row=models.TelegramCustomerSession(chat_id="111",state="IDLE")
        row.set_draft({})
        db.add(row);db.commit()
        def ask(message):
            return classifier.handle_classified_telegram_message(db,row,"111",message,send_fn=lambda *a: None)
        first=ask("tôi có 20k nên mua gì")
        assert first["status"]=="clarify" and "20.000đ" in first["reply"]
        db.expire_all()
        second=ask("ins")
        assert second["status"]=="clarify" and "Instagram" in second["reply"] and "20.000đ" in second["reply"]
        assert prices.get_context(row)["budget_vnd"]==20000
        final=ask("tim")
        assert final["status"]=="rate" and final["order_url"].endswith("service_id=QA42")
        assert "Instagram" in final["reply"] and "3,5đ/lượt" in final["reply"]
        assert prices.get_context(row)["budget_vnd"]==20000


@pytest.mark.parametrize("alias", ["ins", "ig", "insta", "Instagram"])
def test_alias_boundary_and_no_context(alias):
    request=prices.parse_price_request(alias)
    assert request["platform"]=="instagram" and request["action"] is None
    ctx={"budget_vnd":20000}
    assert prices.parse_price_request("inside",ctx) is None
    assert prices.parse_price_request("insulin",ctx) is None
    assert prices.parse_price_request("original",ctx) is None


def test_ai_http_error_only_logs_safe_diagnostics_and_does_not_retry_quota(monkeypatch,caplog):
    monkeypatch.setenv("AI_PROVIDER","gemini")
    monkeypatch.setattr(ai_common,"get_ai_provider_config",lambda: {"provider":"gemini","api_key":"SECRET-QA-KEY","model":"gemini-3.8-flash"})
    monkeypatch.setattr(conversation,"_LIMIT",ai_common.InMemoryRateLimiter(max_requests=20))
    calls=[]
    def fail(url, headers, body, timeout):
        calls.append(timeout)
        raise HTTPError("https://example.test/SECRET-QA-KEY",429,"PRIVATE-QA-PAYLOAD",{},io.BytesIO(b"RAW-PRIVATE-BODY"))
    with caplog.at_level("WARNING"):
        assert conversation._generate("admin","PRIVATE-QA-QUESTION",[],"qa",http_post=fail)==""
    assert calls==[4.0]
    assert "provider=gemini model=gemini-3.8-flash status=429 error_type=HTTPError" in caplog.text
    for private in ("SECRET-QA-KEY","PRIVATE-QA-PAYLOAD","RAW-PRIVATE-BODY","PRIVATE-QA-QUESTION","example.test"):
        assert private not in caplog.text


def test_ai_one_bounded_same_provider_retry_and_no_unrequested_provider(monkeypatch,caplog):
    monkeypatch.setenv("AI_PROVIDER","gemini")
    monkeypatch.setattr(conversation,"_LIMIT",ai_common.InMemoryRateLimiter(max_requests=20))
    monkeypatch.setattr(ai_common,"get_ai_provider_config",lambda: {"provider":"gemini","api_key":"key-for-qa","model":"gemini-3.8-flash"})
    calls=[]
    def flaky(url,headers,body,timeout):
        calls.append((url,headers["x-goog-api-key"],timeout))
        if len(calls)==1:
            raise HTTPError(url,503,"temporary",{},None)
        return {"candidates":[{"content":{"parts":[{"text":'{"reply":"Mình đang nghe bạn."}'}]}}]}
    assert conversation._generate("admin","chào bạn",[],"qa",http_post=flaky)=="Mình đang nghe bạn."
    assert len(calls)==2 and calls[0][:2]==calls[1][:2] and [c[2] for c in calls]==[4.0,3.0]
    assert "status=503" in caplog.text and "key-for-qa" not in caplog.text
    monkeypatch.setattr(ai_common,"get_ai_provider_config",lambda: {"provider":"openai","api_key":"other-qa-key","model":"gpt-4o-mini"})
    assert conversation._generate("admin","hello",[],"qa",http_post=lambda *a: pytest.fail("must not use other provider"))==""


def test_probe_existing_configs_same_key_no_fallback_or_secret_response(monkeypatch):
    from services import ai_provider_settings as settings
    env={"provider":"gemini","model":"gemini-3.8-flash","api_key":"qa-env-key-only"}
    override={"provider":"gemini","model":"gemini-3.5-flash-lite","api_key":"qa-current-key-only"}
    monkeypatch.setenv("AI_PROVIDER","gemini")
    monkeypatch.setattr(settings,"read_override",lambda: override)
    calls=[]
    def ok(url,headers,body,timeout):
        calls.append((url,headers["x-goog-api-key"],body,timeout))
        return {"candidates":[{"content":{"parts":[{"text":'{"ok":true}'}]}}]}
    env_result=settings.probe_provider_connection("env",env,http_post=ok)
    current_result=settings.probe_provider_connection("current",env,http_post=ok)
    assert env_result["source"]=="env" and current_result["source"]=="admin"
    assert env_result["connection_status"]==current_result["connection_status"]=="verified"
    assert calls[0][1]=="qa-env-key-only" and calls[1][1]=="qa-current-key-only"
    assert all(c[2]["contents"][0]["parts"][0]["text"]=="Connection test only." and c[3]==4.0 for c in calls)
    def fail(url,headers,body,timeout):
        raise HTTPError(url,404,"secret-response",{},io.BytesIO(b"private provider error"))
    result=settings.probe_provider_connection("env",env,http_post=fail)
    assert result["connection_status"]=="failed" and result["http_status"]==404
    assert result["error_type"]=="HTTPError" and result["model"]=="gemini-3.8-flash"
    assert "qa-env-key" not in str(result) and "secret-response" not in str(result) and "private provider error" not in str(result)
    monkeypatch.setattr(settings,"read_override",lambda: (_ for _ in ()).throw(settings.AISettingsError("private")))
    result=settings.probe_provider_connection("current",env,http_post=lambda *a: pytest.fail("no fallback"))
    assert result["connection_status"]=="storage_error" and "private" not in str(result)


def test_admin_strict_webhook_setup_keeps_pending_and_verifies_url(monkeypatch):
    import services.telegram_admin_bot as tg
    monkeypatch.setenv("DTH_TELEGRAM_ENV_ONLY","1")
    monkeypatch.setenv("DTH_TELEGRAM_ENV_MIGRATION","0")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN","synthetic-admin-token")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET","synthetic_admin_secret")
    monkeypatch.setenv("CUSTOMER_TELEGRAM_WEBHOOK_SECRET","synthetic_customer_secret")
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS","111")
    monkeypatch.setenv("PUBLIC_BASE_URL","https://dth206.vercel.app")
    import services.telegram_bot
    monkeypatch.setattr(services.telegram_bot,"get_allowed_telegram_admin_ids",lambda cfg: {"111"})
    calls=[]
    def call(method,payload=None,**kwargs):
        calls.append((method,payload))
        if method=="getWebhookInfo":
            return {"ok":True,"result":{"url":"https://dth206.vercel.app/api/telegram/webhook"}}
        return {"ok":True,"result":True}
    monkeypatch.setattr(tg,"tg_api_call",call)
    monkeypatch.setattr(tg,"_save_cfg",lambda *a,**kw: None)
    monkeypatch.setattr(services.telegram_bot,"get_telegram_bot_username",lambda: "qa_admin_bot")
    result=tg.setup_telegram_webhook_and_commands("https://dth206.vercel.app",{})
    assert result["ok"]
    assert calls[0][0]=="setWebhook" and calls[0][1]["drop_pending_updates"] is False
    assert calls[0][1]["secret_token"]=="synthetic_admin_secret"
    assert any(method=="getWebhookInfo" for method,_ in calls)
    calls.clear()
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET")
    assert not tg.setup_telegram_webhook_and_commands("https://dth206.vercel.app",{})["ok"]
    assert not calls
