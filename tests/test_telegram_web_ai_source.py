"""Explicit Telegram web-provider opt-in; synthetic keys and no external calls."""
import json
from types import SimpleNamespace

import pytest

from services import ai_common, ai_provider_settings
from services import ai_admin_assistant as admin
from services import ai_telegram_classifier as classifier
from services import telegram_conversation as conversation


ENV = {"provider":"gemini","model":"gemini-3.8-flash","api_key":"synthetic-env-key"}
WEB = {"provider":"openai","model":"gpt-4o-mini","api_key":"synthetic-web-key"}


@pytest.fixture
def config(monkeypatch):
    monkeypatch.delenv("DTH_TELEGRAM_AI_SOURCE", raising=False)
    monkeypatch.setenv("AI_PROVIDER","gemini")
    monkeypatch.setattr(ai_common,"get_ai_provider_config",lambda: dict(ENV))
    monkeypatch.setattr(ai_common,"get_env_ai_provider_config",lambda: dict(ENV))
    monkeypatch.setattr(ai_provider_settings,"read_override",lambda: dict(WEB))
    monkeypatch.setattr(ai_provider_settings,"storage_ready",lambda: True)
    monkeypatch.setattr(conversation,"_LIMIT",ai_common.InMemoryRateLimiter(max_requests=20))
    monkeypatch.setattr(admin,"_MODEL_LIMITER",ai_common.InMemoryRateLimiter(max_requests=20))
    monkeypatch.setattr(classifier,"CLASSIFY_RATE_LIMITER",ai_common.InMemoryRateLimiter(max_requests=20))
    monkeypatch.setattr(classifier,"TELEGRAM_CLASSIFY_RATE_LIMITER",ai_common.InMemoryRateLimiter(max_requests=20))
    monkeypatch.setattr(classifier,"CLASSIFY_CACHE",ai_common.InMemoryHashCache())
    monkeypatch.setattr(classifier,"TELEGRAM_CLASSIFY_CACHE",ai_common.InMemoryHashCache())


def fake_response(url, payload):
    data=json.dumps(payload)
    if "googleapis.com" in url:
        return {"candidates":[{"content":{"parts":[{"text":data}]}}]}
    return {"choices":[{"message":{"content":data}}]}


def test_default_env_only_and_explicit_shared_source(config, monkeypatch):
    assert ai_common.telegram_ai_source()=="env"
    assert ai_common.get_telegram_ai_provider_config()==ENV
    assert ai_provider_settings.public_status(ENV)["telegram_ai_source"]=="env"
    monkeypatch.setenv("DTH_TELEGRAM_AI_SOURCE","web")
    assert ai_common.get_telegram_ai_provider_config()==WEB
    meta=ai_provider_settings.public_status(ENV)
    assert meta["telegram_ai_source"]=="web" and meta["provider"]=="openai" and meta["source"]=="admin"
    assert WEB["api_key"] not in str(meta) and ENV["api_key"] not in str(meta)
    monkeypatch.setenv("DTH_TELEGRAM_AI_SOURCE","unexpected")
    assert ai_common.get_telegram_ai_provider_config()==ENV


def test_both_natural_chat_roles_use_shared_web_model_and_not_env(config,monkeypatch):
    monkeypatch.setenv("DTH_TELEGRAM_AI_SOURCE","web")
    calls=[]
    def post(url, headers, body, timeout):
        calls.append((url,headers,body))
        assert url=="https://api.openai.com/v1/chat/completions"
        assert headers["Authorization"]=="Bearer "+WEB["api_key"]
        assert body["model"]==WEB["model"]
        return fake_response(url,{"reply":"Mình có thể tư vấn dịch vụ DTHub."})
    for role in ("admin","customer"):
        assert conversation._generate(role,"tu van goi",[],role,http_post=post)=="Mình có thể tư vấn dịch vụ DTHub."
    assert len(calls)==2
    assert ENV["api_key"] not in str(calls)


def test_admin_operational_classifier_uses_same_web_provider(config,monkeypatch):
    monkeypatch.setenv("DTH_TELEGRAM_AI_SOURCE","web")
    calls=[]
    def call(**kwargs):
        calls.append(kwargs)
        assert kwargs["provider"]==WEB["provider"] and kwargs["api_key"]==WEB["api_key"] and kwargs["model"]==WEB["model"]
        return {"intent":"overview"}
    monkeypatch.setattr(ai_common,"call_llm_structured_json",call)
    assert admin._intent_from_model("tình hình hôm nay")== "overview"
    assert len(calls)==1
    assert admin._intent_from_model("khách 0900000000")== "unknown"
    assert len(calls)==1


def test_customer_classifier_opt_in_only_on_telegram_and_no_pii(config,monkeypatch):
    # The public HTTP classifier retains its existing environment source.
    monkeypatch.setenv("DTH_TELEGRAM_AI_SOURCE","web")
    monkeypatch.setattr(classifier,"get_ai_provider_config",lambda: dict(ENV))
    seen=[]
    def post(url,headers,body,timeout):
        seen.append((url,headers,body))
        return fake_response(url,{"intent":"khac","order_id":None,"urgency":1,"summary":"chào"})
    out, code=classifier.classify_customer_message("xin chào",client_key="public-qa",http_post=post)
    assert code==200 and out["model"]==ENV["model"]
    assert seen[-1][1]["x-goog-api-key"]==ENV["api_key"]
    out, code=classifier.classify_customer_message("xin chào",client_key="tg:111",telegram=True,http_post=post)
    assert code==200 and out["model"]==WEB["model"] and not out["cached"]
    assert seen[-1][1]["Authorization"]=="Bearer "+WEB["api_key"]
    # Actual bot entry point passes only the safe words, same classifier source.
    monkeypatch.setattr(conversation,"customer_chat",lambda *a,**kw:"Mình có thể tư vấn DTHub.")
    classifier.TELEGRAM_CLASSIFY_CACHE.clear()
    before=len(seen)
    classifier.handle_classified_telegram_message(None,SimpleNamespace(),"222",
        "xin chào Hùng mail hung@example.com @private_handle",send_fn=lambda *a: None,http_post=post)
    assert len(seen)==before+1
    assert seen[-1][1]["Authorization"]=="Bearer "+WEB["api_key"]
    assert all(secret not in str(seen[-1][2]) for secret in ("hung@example.com","private_handle","Hùng"))


def test_corrupt_web_config_fails_closed_for_all_telegram_paths(config,monkeypatch):
    monkeypatch.setenv("DTH_TELEGRAM_AI_SOURCE","web")
    def unreadable():
        raise ai_provider_settings.AISettingsError("private error")
    monkeypatch.setattr(ai_provider_settings,"read_override",unreadable)
    def forbidden(*a,**kw):
        pytest.fail("Corrupt shared config must not send to any provider")
    monkeypatch.setattr(ai_common,"get_env_ai_provider_config",forbidden)
    monkeypatch.setattr(ai_common,"call_llm_structured_json",forbidden)
    assert ai_common.get_telegram_ai_provider_config()["provider"]=="storage_error"
    assert conversation._generate("admin","hello",[],"qa",http_post=forbidden)==""
    assert conversation._generate("customer","tu van",[],"qa",http_post=forbidden)==""
    assert admin._intent_from_model("tinh hinh hom nay")=="unknown"
    result, status=classifier.classify_customer_message("xin chào",telegram=True,http_post=forbidden)
    assert status==200 and result["intent"]=="khac"
    assert result["model"]=="catalog-grounding-v1"
    meta=ai_provider_settings.public_status(ENV)
    assert meta["telegram_ai_source"]=="web" and meta["connection_status"]=="storage_error"
    assert "private error" not in str(meta)
