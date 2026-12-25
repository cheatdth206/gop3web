"""Synthetic Admin provider settings tests. No live API calls."""
import json

import pytest

import app as app_mod
import models
from services.ai_common import get_combo_ai_provider_config, get_env_ai_provider_config
from services.ai_provider_settings import CONFIG_KEY, AISettingsError, read_override, update_override

QA_KEY = "QA_SYNTHETIC_PROVIDER_KEY_ONLY"
ENC_KEY = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
AUTH_HEADER = {"X-Requested-With": "XMLHttpRequest", "Origin": "http://localhost"}


@pytest.fixture(autouse=True)
def isolated_provider(monkeypatch):
    monkeypatch.setenv("DTH_AI_CONFIG_ENC_KEY", ENC_KEY)
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-test-owner")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    update_override("env", None, None, get_env_ai_provider_config())
    yield
    update_override("env", None, None, get_env_ai_provider_config())


def authenticated():
    client = app_mod.app.test_client()
    assert client.post("/api/admin/login", json={"password": "qa-test-owner"}).status_code == 200
    check = client.get("/api/admin/check-auth")
    assert check.status_code == 200
    return client, {**AUTH_HEADER, "X-Admin-CSRF": check.get_json()["csrf_token"]}


def test_requires_admin_and_reauthentication_and_csrf():
    client = app_mod.app.test_client()
    assert client.get("/api/admin/ai-provider").status_code == 401
    payload = {"provider": "openai", "model": "gpt-4o-mini", "api_key": QA_KEY}
    assert client.post("/api/admin/ai-provider", json=payload, headers=AUTH_HEADER).status_code == 401
    client, headers = authenticated()
    assert client.post("/api/admin/ai-provider", json=payload, headers=headers).status_code == 400
    payload["password"] = "wrong"
    assert client.post("/api/admin/ai-provider", json=payload, headers=headers).status_code == 403
    payload["password"] = "qa-test-owner"
    assert client.post("/api/admin/ai-provider", json=payload, headers={**headers, "Origin": "https://invalid.example"}).status_code == 403
    assert read_override() is None


def test_encrypted_storage_and_override_reset(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "QA_SYNTHETIC_ENV_KEY")
    client, headers = authenticated()
    assert get_combo_ai_provider_config()["provider"] == "gemini"
    payload = {"provider": "openai", "model": "gpt-4o-mini", "api_key": QA_KEY,
               "password": "qa-test-owner"}
    response = client.post("/api/admin/ai-provider", json=payload, headers=headers)
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["connection_status"] == "not_verified"
    assert QA_KEY not in response.get_data(as_text=True)
    get_response = client.get("/api/admin/ai-provider")
    assert get_response.get_json()["source"] == "admin"
    assert "no-store" in get_response.headers["Cache-Control"]
    assert QA_KEY not in get_response.get_data(as_text=True)
    db = models.SessionLocal.session_factory()
    try:
        row = db.get(models.AppConfig, CONFIG_KEY)
        assert row.value.startswith("enc:v1:")
        assert QA_KEY not in row.value
    finally:
        db.close()
    assert get_combo_ai_provider_config()["api_key"] == QA_KEY
    payload["model"], payload["api_key"] = "gpt-4o", ""
    assert client.post("/api/admin/ai-provider", json=payload, headers=headers).status_code == 200
    assert get_combo_ai_provider_config()["api_key"] == QA_KEY
    payload["provider"] = "env"
    assert client.post("/api/admin/ai-provider", json=payload, headers=headers).status_code == 400
    payload["confirm_reset"] = True
    assert client.post("/api/admin/ai-provider", json=payload, headers=headers).status_code == 200
    assert get_combo_ai_provider_config()["provider"] == "gemini"


def test_storage_fail_closed_and_validation(monkeypatch):
    with pytest.raises(AISettingsError):
        update_override("gemini", "../../bad", QA_KEY, get_env_ai_provider_config())
    with pytest.raises(AISettingsError):
        update_override("gemini", "gemini-2.0-flash", "abc\r\nbad", get_env_ai_provider_config())
    monkeypatch.setenv("DTH_AI_CONFIG_ENC_KEY", "invalid")
    with pytest.raises(AISettingsError):
        update_override("gemini", "gemini-2.0-flash", QA_KEY, get_env_ai_provider_config())
    assert read_override() is None
    monkeypatch.setenv("DTH_AI_CONFIG_ENC_KEY", ENC_KEY)
    update_override("gemini", "gemini-2.0-flash", QA_KEY, get_env_ai_provider_config())
    monkeypatch.setenv("DTH_AI_CONFIG_ENC_KEY", "invalid")
    monkeypatch.setenv("OPENAI_API_KEY", "QA_SYNTHETIC_ENV_KEY")
    assert get_combo_ai_provider_config()["provider"] == "storage_error"
    assert not get_combo_ai_provider_config()["api_key"]


def test_combo_uses_saved_provider_and_price_is_not_ai_controlled():
    from services.ai_combo_builder import build_combo_recommendations
    from services.ai_common import InMemoryHashCache, InMemoryRateLimiter
    update_override("openai", "gpt-4o-mini", QA_KEY, get_env_ai_provider_config())
    called = []
    def fake_post(url, headers, body, timeout):
        assert url == "https://api.openai.com/v1/chat/completions"
        assert headers["Authorization"] == "Bearer " + QA_KEY
        assert body["model"] == "gpt-4o-mini"
        called.append(True)
        return {"choices": [{"message": {"content": json.dumps({"explanations": [{
            "comboId": "combo_saving", "explanation": "Gợi ý QA", "runOrder": "QA thứ tự",
            "price": 1
        }]})}}]}
    result, status = build_combo_recommendations(
        {"budget": 200000, "platform": "tiktok", "goal": "follow", "timeframe": "natural"},
        client_key="qa:admin-ai", http_post=fake_post, rate_limiter=InMemoryRateLimiter(),
        cache=InMemoryHashCache())
    assert status == 200 and called and result["ai_status"] == "ok"
    assert QA_KEY not in json.dumps(result)
    for combo in result["combos"]:
        assert 1 < combo["total_vnd"] <= 200000
        assert sum(item["total_vnd"] for item in combo["items"]) == combo["total_vnd"]


def test_consult_shares_admin_provider_retries_failed_calls_and_never_exposes_key():
    from services.ai_consult import consult_packages, iter_consult_sse_events
    from services.ai_common import InMemoryHashCache, InMemoryRateLimiter
    update_override("gemini", "gemini-3.5-flash-lite", QA_KEY, get_env_ai_provider_config())
    cache = InMemoryHashCache()
    limiter = InMemoryRateLimiter(max_requests=10)
    calls = []
    def synthetic_post(url, headers, body, timeout):
        assert url.endswith("/gemini-3.5-flash-lite:generateContent")
        assert headers["x-goog-api-key"] == QA_KEY and QA_KEY not in url
        calls.append(True)
        if len(calls) == 1:
            raise TimeoutError("synthetic provider timeout")
        return {"candidates":[{"content":{"parts":[{"text":json.dumps({
            "reply":"Mình gợi ý gói lượt xem TikTok theo bảng giá hiện tại.",
            "suggestSlug":"tang-view-tiktok"
        })}]}}]}
    opts = dict(client_key="qa:shared-consult", http_post=synthetic_post,
                rate_limiter=limiter, cache=cache)
    failed, code = consult_packages("Gợi ý gói view TikTok", **opts)
    assert code == 200 and failed["ai_status"] == "error"
    assert failed["model"] == "catalog-grounding-fallback"
    result, code = consult_packages("Gợi ý gói view TikTok", **opts)
    assert code == 200 and result["ai_status"] == "ok" and not result["cached"]
    assert result["model"] == "gemini-3.5-flash-lite" and len(calls) == 2
    assert QA_KEY not in json.dumps(result)
    assert QA_KEY not in "".join(iter_consult_sse_events(result))
    assert '"ai_status": "ok"' in "".join(iter_consult_sse_events(result))


def test_connection_probe_requires_auth_and_password_and_never_saves(monkeypatch):
    from services import ai_provider_settings as settings
    seen=[]
    monkeypatch.setattr(settings,"probe_provider_connection",lambda source,cfg: seen.append(source) or {
        "connection_status":"failed","provider":"gemini","model":"gemini-3.8-flash",
        "http_status":404,"error_type":"HTTPError","source":"env"})
    monkeypatch.setattr(settings,"update_override",lambda *a: pytest.fail("probe cannot persist settings"))
    payload={"action":"test","source":"env","password":"qa-test-owner","api_key":"discard-this-draft","prompt":"discard private prompt"}
    # Teardown fixture uses update_override imported directly, not patched module function.
    anonymous=app_mod.app.test_client()
    assert anonymous.post("/api/admin/ai-provider",json=payload,headers=AUTH_HEADER).status_code==401
    client, headers=authenticated()
    assert client.post("/api/admin/ai-provider",json={**payload,"password":""},headers=headers).status_code==400
    assert client.post("/api/admin/ai-provider",json={**payload,"password":"wrong"},headers=headers).status_code==403
    assert client.post("/api/admin/ai-provider",json=payload,headers={**headers,"Origin":"https://invalid.example"}).status_code==403
    assert client.post("/api/admin/ai-provider",json={**payload,"source":"bad"},headers=headers).status_code==400
    assert not seen
    res=client.post("/api/admin/ai-provider",json=payload,headers=headers)
    assert res.status_code==200 and res.json["http_status"]==404 and seen==["env"]
    assert "no-store" in res.headers["Cache-Control"]
    assert "discard-this-draft" not in res.get_data(as_text=True) and "qa-test-owner" not in res.get_data(as_text=True)
    assert read_override() is None
