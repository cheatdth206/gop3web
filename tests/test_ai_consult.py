"""Tests for Feature 70: AI Package Consultant grounded in live pricing catalog (/api/ai/consult)."""

from __future__ import annotations

import json

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.ai_common import InMemoryHashCache, InMemoryRateLimiter
from services.ai_consult import (
    MAX_REPLY_WORDS,
    build_consult_system_prompt,
    build_live_pricing_catalog,
    consult_packages,
    validate_consult_output,
)


def test_ai_consult_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["ai_package_consultant"] is False
    monkeypatch.delenv("FEATURE_AI_PACKAGE_CONSULTANT", raising=False)
    assert is_feature_enabled("ai_package_consultant") is False

    client = app_mod.app.test_client()
    resp = client.post("/api/ai/consult", json={"message": "ngân sách 200k muốn lên 1k follow"})
    assert resp.status_code == 404

    home_html = client.get("/").get_data(as_text=True)
    assert 'id="dthAiConsultRoot"' not in home_html
    assert "js/ai_consult.js" not in home_html


def test_live_pricing_catalog_and_system_prompt_rules():
    catalog = build_live_pricing_catalog()
    services = catalog["services"]
    slugs = {s["slug"] for s in services}
    assert {"tang-follow-tiktok", "tang-view-tiktok", "tang-hot-lien-quan", "locket-gold", "tang-like-facebook"}.issubset(slugs)

    # Zero internal cost/partner keys leaked
    dumped = json.dumps(catalog, ensure_ascii=False).lower()
    for forbidden in ("autonhanh", "tangtim", "cost_price", "provider_id", "api_key"):
        assert forbidden not in dumped

    prompt = build_consult_system_prompt(catalog)
    assert "tang-follow-tiktok" in prompt
    assert "120 từ" in prompt
    assert '"mình"' in prompt
    assert "KHÔNG bịa giá" in prompt
    assert "KHÔNG hứa giảm giá" in prompt
    assert '"suggestSlug"' in prompt


def test_consult_200k_1k_follow_and_out_of_scope_refusal(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    limiter = InMemoryRateLimiter(max_requests=20, window_seconds=60.0)
    cache = InMemoryHashCache(ttl_seconds=60.0)

    # 1. Budget 200k + 1k follow -> real catalog package + exact slug tang-follow-tiktok
    res1, status1 = consult_packages(
        "ngân sách 200k muốn lên 1k follow",
        client_key="test:ip1",
        rate_limiter=limiter,
        cache=cache,
    )
    assert status1 == 200
    assert res1["ok"] is True
    assert res1["suggestSlug"] == "tang-follow-tiktok"
    assert res1["suggestService"]["order_url"] == "/dat-hang/tang-follow-tiktok"
    assert "mình" in res1["reply"].lower()
    assert len(res1["reply"].split()) <= MAX_REPLY_WORDS
    assert res1["cached"] is False

    # Same question hits input-hash cache
    res1_cached, status1_cached = consult_packages(
        "Ngân sách 200k muốn lên 1k follow",
        client_key="test:ip1",
        rate_limiter=limiter,
        cache=cache,
    )
    assert status1_cached == 200
    assert res1_cached["cached"] is True
    assert res1_cached["suggestSlug"] == "tang-follow-tiktok"

    # 2. Out-of-scope question -> polite Vietnamese refusal + suggestSlug None
    res2, status2 = consult_packages(
        "Viết giúp mình code Python giải phương trình bậc 2",
        client_key="test:ip1",
        rate_limiter=limiter,
        cache=cache,
    )
    assert status2 == 200
    assert res2["suggestSlug"] is None
    assert "ngoài phạm vi" in res2["reply"].lower()
    assert len(res2["reply"].split()) <= MAX_REPLY_WORDS


def test_llm_structured_output_and_hallucinated_slug_guard(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "SECRET_SERVER_KEY_NEVER_EXPOSE")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    captured_headers: dict[str, str] = {}

    def fake_gemini_post(url: str, headers: dict[str, str], body: dict, timeout: float):
        assert "gemini-2.0-flash" in url
        assert "SECRET_SERVER_KEY_NEVER_EXPOSE" not in url  # key strictly in header, never query URL
        captured_headers.update(headers)
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "reply": "Với ngân sách 200k, mình gợi ý gói Tăng Follow TikTok trong bảng giá hiện tại nhé.",
                                        "suggestSlug": "tang-follow-tiktok",
                                    },
                                    ensure_ascii=False,
                                )
                            }
                        ]
                    }
                }
            ]
        }

    res, status = consult_packages(
        "ngân sách 200k muốn lên 1k follow",
        client_key="test:gemini",
        http_post=fake_gemini_post,
        rate_limiter=InMemoryRateLimiter(max_requests=10),
        cache=InMemoryHashCache(),
    )
    assert status == 200
    assert captured_headers.get("x-goog-api-key") == "SECRET_SERVER_KEY_NEVER_EXPOSE"
    assert res["suggestSlug"] == "tang-follow-tiktok"
    assert res["model"] == "gemini-2.0-flash"

    # Hallucinated slug must be stripped to None
    catalog = build_live_pricing_catalog()
    sanitized = validate_consult_output(
        {"reply": "Mình gợi ý gói siêu ảo.", "suggestSlug": "goi-bia-khong-ton-tai"},
        catalog,
    )
    assert sanitized["suggestSlug"] is None
    assert sanitized["suggestService"] is None


def test_sse_streaming_rate_limit_and_widget_html_when_enabled(monkeypatch):
    monkeypatch.setenv("FEATURE_AI_PACKAGE_CONSULTANT", "true")
    monkeypatch.setenv("AI_RATE_LIMIT_PER_MIN", "2")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    from services import ai_consult as mod

    mod.CONSULT_RATE_LIMITER.reset()
    mod.CONSULT_CACHE.clear()

    client = app_mod.app.test_client()

    # Floating chat widget rendered on public pages when enabled
    html = client.get("/").get_data(as_text=True)
    assert 'id="dthAiConsultRoot"' in html
    assert 'id="btnOpenAiConsult"' in html
    assert html.count("data-ai-starter=") == 4
    assert "js/ai_consult.js" in html

    # SSE stream response
    r1 = client.post(
        "/api/ai/consult",
        json={"message": "ngân sách 200k muốn lên 1k follow"},
        headers={"Accept": "text/event-stream", "X-Forwarded-For": "203.0.113.70"},
    )
    assert r1.status_code == 200
    assert "text/event-stream" in (r1.content_type or "")
    body = r1.get_data(as_text=True)
    assert "event: delta" in body
    assert "event: meta" in body
    assert "event: done" in body
    assert '"suggestSlug": "tang-follow-tiktok"' in body

    # 2nd request passes, 3rd triggers HTTP 429 rate limit
    r2 = client.post(
        "/api/ai/consult?format=json",
        json={"message": "Nâng cấp Locket Gold giá bao nhiêu?"},
        headers={"X-Forwarded-For": "203.0.113.70"},
    )
    assert r2.status_code == 200
    assert r2.get_json()["suggestSlug"] == "locket-gold"

    r3 = client.post(
        "/api/ai/consult?format=json",
        json={"message": "Tăng hot liên quân giá sao?"},
        headers={"X-Forwarded-For": "203.0.113.70"},
    )
    assert r3.status_code == 429
    assert r3.headers.get("Retry-After")
