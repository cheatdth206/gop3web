"""Regression for actual Telegram 'giá locket hiện tại' chats; no partner calls."""
import copy
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
from routes import orders
from services import ai_admin_assistant as admin
from services import ai_telegram_classifier as classifier
from services import telegram_admin_bot as admin_bot
from services import telegram_customer_service as customer_bot
from services import telegram_conversation as conversation
from services import telegram_price_consult as prices


@pytest.fixture
def qa(monkeypatch):
    engine=create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine,tables=[models.Order.__table__,models.ServiceConfig.__table__,
        models.TelegramCustomerSession.__table__])
    factory=sessionmaker(bind=engine)
    monkeypatch.setattr(models,"SessionLocal",factory)
    cfg={"locket_pricing":{
        "with_dns":{"name":"Gold & DNS <VIP>","price":34000,"sale_enabled":True,"sale_price":25000,"cost_price":9876},
        "no_dns":{"name":"Gold cơ bản","price":18000},
        "disabled":{"name":"DO NOT SHOW DISABLED","price":99999,"active":False},
        "maint":{"name":"DO NOT SHOW MAINT","price":95999,"is_maintenance":True},
        "missing":{"name":"DO NOT SHOW FALLBACK"},
        "invalid":{"name":"DO NOT SHOW INVALID","price":"bad"},
    },"services_enabled":{"locket":True}}
    monkeypatch.setattr(orders.config_manager,"load_config",lambda: cfg)
    monkeypatch.setattr(customer_bot,"_ensure_wallet_user_safe",lambda *a,**kw:(SimpleNamespace(is_banned=False),"vi"))
    monkeypatch.setattr(customer_bot,"_sync_broadcast_subscriber_safe",lambda *a,**kw:None)
    sent=[]
    monkeypatch.setattr(customer_bot,"send_customer_message",lambda chat,reply,**kw:sent.append(reply) or {"ok":True})
    monkeypatch.setattr(admin_bot,"tg_send_message",lambda chat,reply,**kw:sent.append(reply) or {"ok":True})
    monkeypatch.setattr(admin_bot,"_is_admin",lambda v,cfg=None:str(v)=="111")
    from services import telegram_admin_broadcast_commands as broadcast
    monkeypatch.setattr(broadcast,"is_broadcast_command_or_state",lambda *a,**kw:False)
    yield factory,cfg,sent
    engine.dispose()


def msg(text,id=111):
    return {"from":{"id":id},"chat":{"id":id,"type":"private"},"text":text}


def test_real_admin_plain_and_slash_and_customer_entry_price_quote(qa,monkeypatch):
    factory,cfg,sent=qa
    def forbidden(*a,**kw):
        pytest.fail("Known real price query must not use LLM or generic catalog")
    monkeypatch.setattr(admin,"_intent_from_model",forbidden)
    monkeypatch.setattr(conversation,"admin_chat",forbidden)
    monkeypatch.setattr(conversation,"customer_chat",forbidden)
    monkeypatch.setattr(classifier,"classify_customer_message",forbidden)
    monkeypatch.setattr(classifier,"build_live_pricing_catalog",forbidden)
    for text in ("giá locket hiện tại","/ai giá locket hiện tại"):
        out=admin_bot.process_telegram_message(msg(text),cfg={})
        assert out["handled"] and out["ok"]
        assert "18.000đ" in sent[-1] and "25.000đ" in sent[-1]
    # Customer price stays deterministic even when conversational AI is switched off.
    monkeypatch.setenv("DTH_CUSTOMER_AI_CHAT_ENABLED","false")
    with factory() as db:
        out=customer_bot.process_customer_telegram_update({"update_id":901,"message":msg("giá locket hiện tại",222)},db=db)
        assert out["handled"] and out["action"]=="ai_price_reply"
        assert out["status"]=="rate" and out["order_url"].endswith("/dat-hang/locket-gold")
        assert db.query(models.Order).count()==0
    assert len(sent)==3
    for reply in sent:
        assert "Bảng giá Locket Gold hiện tại" in reply
        assert "Gold &amp; DNS &lt;VIP&gt;" in reply and "Gold cơ bản" in reply
        assert "18.000đ" in reply and "25.000đ" in reply
        assert "34.000đ" not in reply and "9876" not in reply and "9.876" not in reply
        assert "DO NOT SHOW" not in reply and "30.000đ" not in reply and "10.000đ" not in reply
        assert "chưa áp VIP/mã giảm giá" in reply and "dat-hang/locket-gold" in reply


@pytest.mark.parametrize("catalog_key",["locket_packages","locket_pricing","payment_locket_packages","payment_packages"])
def test_all_canonical_catalog_sources_price(qa,catalog_key):
    factory,cfg,sent=qa
    catalog={"special":{"name":"Gói thật","price":17000}}
    if catalog_key.startswith("payment_"):
        live={"payment":{catalog_key.removeprefix("payment_"):catalog}}
    else:
        live={catalog_key:catalog}
    result=prices.consult_locket_price(cfg=live,base_url="https://dth206.vercel.app")
    assert result["status"]=="rate" and "17.000đ" in result["reply"]


def test_disabled_maintenance_and_no_valid_price_never_invent(qa):
    factory,cfg,sent=qa
    cfg["services_enabled"]["locket"]=False
    stopped=prices.consult_locket_price()
    assert stopped["status"]=="maintenance" and stopped["order_url"] is None
    assert "18.000" not in stopped["reply"]
    cfg["services_enabled"]["locket"]=True
    with factory() as db:
        db.add(models.ServiceConfig(service_key="locket",is_active=True,status_state="MAINTENANCE"))
        db.commit()
    assert prices.consult_locket_price()["status"]=="maintenance"
    with factory() as db:
        db.query(models.ServiceConfig).delete();db.commit()
    for catalog in ({},{"with_dns":{"name":"fake no price"}},{"no_dns":{"price":0}},
                    {"no_dns":{"price":"500.000"}},{"with_dns":{"price":30000,"is_maintenance":True}},
                    {"no_dns":{"price":20000,"enabled":False}}):
        cfg["locket_pricing"]=catalog
        result=prices.consult_locket_price()
        assert result["status"]=="unavailable" and result["order_url"] is None
        assert "30.000" not in result["reply"] and "10.000" not in result["reply"]


def test_greeting_finance_mutation_and_complaint_lookup_guards(qa,monkeypatch):
    factory,cfg,sent=qa
    calls=[]
    monkeypatch.setattr(prices,"consult_locket_price",lambda **kw:pytest.fail("Guarded turn must not receive a price quote"))
    monkeypatch.setattr(conversation,"_admin_history",lambda *a:[])
    monkeypatch.setattr(conversation,"_generate",lambda *a,**kw:"Chào bạn!")
    assert admin_bot.process_telegram_message(msg("hi"),cfg={})["handled"]
    assert "Chào bạn" in sent[-1]
    monkeypatch.setattr(admin,"_finance",lambda *a: calls.append("finance") or "FINANCE")
    assert admin_bot.process_telegram_message(msg("giá vốn locket hôm nay"),cfg={})["handled"]
    assert sent[-1]=="FINANCE" and calls==["finance"]
    assert admin_bot.process_telegram_message(msg("/ai sửa giá locket"),cfg={})["handled"]
    assert "chỉ đọc dữ liệu" in sent[-1]
    monkeypatch.setattr(classifier,"_lookup_order_for_reply",lambda *a,**kw:calls.append("lookup") or None)
    def ticket(*a,**kwargs):
        calls.append("ticket")
        return {"ticket_code":"TKQA0001","admin_notified":True}
    with factory() as db:
        result=classifier.handle_classified_telegram_message(db,SimpleNamespace(zalo_phone=""),"222","đơn Locket chưa lên, giá bao nhiêu",
             send_fn=lambda *a:None,upsert_ticket_fn=ticket)
        assert result["action"]=="ai_complaint_ticket" and "ticket" in calls
        result=classifier.handle_classified_telegram_message(db,SimpleNamespace(zalo_phone=""),"222","kiểm tra đơn LKQA1234",
             send_fn=lambda *a:None)
        assert result["action"]=="ai_order_lookup_missing" and "lookup" in calls


def test_high_cost_non_loss_floor_matches_checkout_not_nominal_promo(qa):
    _,cfg,_=qa
    cfg["locket_pricing"]["with_dns"]["cost_price"]=98765
    canonical=orders.calculate_cart_item_server(cfg,{"service_type":"locket","package_id":"with_dns"},vip_pct=0,quote_only=True)
    assert canonical["amount"]==113580
    result=prices.consult_locket_price()
    assert result["status"]=="rate" and "113.580đ" in result["reply"]
    assert "25.000đ" not in result["reply"] and "98.765" not in result["reply"] and "98765" not in result["reply"]
