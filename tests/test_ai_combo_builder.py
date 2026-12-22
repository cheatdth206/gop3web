"""Tests for Feature 71: Budget Combo Builder (Knapsack Step 1 + Graceful AI Step 2)."""

from __future__ import annotations

import json

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.ai_combo_builder import (
    MAX_EXPLANATION_WORDS,
    build_combo_recommendations,
    solve_budget_combos,
)
from services.ai_common import InMemoryHashCache, InMemoryRateLimiter


def test_combo_builder_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["ai_budget_combo_builder"] is False
    monkeypatch.delenv("FEATURE_AI_BUDGET_COMBO_BUILDER", raising=False)
    assert is_feature_enabled("ai_budget_combo_builder") is False

    client = app_mod.app.test_client()
    assert client.get("/goi-y-combo").status_code == 404
    assert client.post("/api/ai/combo-builder", json={"budget": 200000, "platform": "tiktok", "goal": "follow"}).status_code == 404


def test_step1_knapsack_never_exceeds_budget_across_all_platforms_and_goals():
    budgets = (50_000, 80_000, 150_000, 200_000, 500_000, 1_500_000, 5_000_000)
    platforms = ("tiktok", "instagram", "youtube", "facebook")
    goals = ("follow", "like", "view", "comment")

    for plat in platforms:
        for goal in goals:
            for budget in budgets:
                combos, _ = solve_budget_combos(
                    budget_vnd=budget,
                    platform=plat,
                    goal=goal,
                    timeframe="natural",
                )
                assert 1 <= len(combos) <= 3, f"Expected 1..3 combos for {plat}/{goal}/{budget}"
                for c in combos:
                    summed = sum(int(i["total_vnd"]) for i in c["items"])
                    assert summed == c["total_vnd"]
                    assert c["total_vnd"] <= budget, f"Combo {c['id']} exceeded budget {budget}: {c['total_vnd']}"
                    assert c["remaining_vnd"] == budget - c["total_vnd"]
                    assert c["remaining_vnd"] >= 0


def test_step2_ai_explanation_and_graceful_fallback_when_ai_errors(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "SERVER_ONLY_TEST_KEY")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    # Case A: AI succeeds -> attaches <= 100-word explanation & run order without altering prices
    def fake_ok_post(url, headers, body, timeout):
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "explanations": [
                                            {
                                                "comboId": "combo_saving",
                                                "explanation": "Mình chọn gói tập trung đúng mục tiêu follow để tối ưu từng đồng ngân sách của bạn.",
                                                "runOrder": "Chạy follow trước, sau đó đăng 1 video mới để giữ tương tác đều.",
                                            },
                                            {
                                                "comboId": "combo_balanced",
                                                "explanation": "Combo cân bằng giữa follow và lượt xem giúp chỉ số kênh lên tự nhiên hơn.",
                                                "runOrder": "Chạy view trước 2 giờ rồi kích hoạt gói follow chính.",
                                            },
                                            {
                                                "comboId": "combo_max",
                                                "explanation": "Gói toàn diện tận dụng sát ngân sách cho tốc độ tăng trưởng cao nhất.",
                                                "runOrder": "Chạy view trước, tiếp theo là like và cuối cùng là follow.",
                                            },
                                        ]
                                    },
                                    ensure_ascii=False,
                                )
                            }
                        ]
                    }
                }
            ]
        }

    res_ok, st_ok = build_combo_recommendations(
        {"budget": 200000, "platform": "tiktok", "goal": "follow", "timeframe": "natural"},
        client_key="test:cb_ok",
        http_post=fake_ok_post,
        rate_limiter=InMemoryRateLimiter(max_requests=10),
        cache=InMemoryHashCache(),
    )
    assert st_ok == 200
    assert res_ok["ai_status"] == "ok"
    assert len(res_ok["combos"]) >= 2
    for c in res_ok["combos"]:
        assert c["total_vnd"] <= 200_000
        if c["ai_explanation"]:
            total_words = len(f"{c['ai_explanation']} {c['ai_run_order'] or ''}".split())
            assert total_words <= MAX_EXPLANATION_WORDS

    # Case B: AI raises error (timeout / 500) -> STILL returns 200 with full combos, only missing explanation!
    def fake_error_post(url, headers, body, timeout):
        raise RuntimeError("Upstream 503 Service Unavailable")

    res_err, st_err = build_combo_recommendations(
        {"budget": 200000, "platform": "tiktok", "goal": "follow", "timeframe": "natural"},
        client_key="test:cb_err",
        http_post=fake_error_post,
        rate_limiter=InMemoryRateLimiter(max_requests=10),
        cache=InMemoryHashCache(),
    )
    assert st_err == 200
    assert res_err["ok"] is True
    assert res_err["ai_status"] == "error"
    assert len(res_err["combos"]) >= 2
    for c in res_err["combos"]:
        assert c["total_vnd"] <= 200_000
        assert c["ai_explanation"] is None
        assert c["ai_run_order"] is None


def test_combo_builder_http_routes_validation_and_rate_limit(monkeypatch):
    monkeypatch.setenv("FEATURE_AI_BUDGET_COMBO_BUILDER", "true")
    monkeypatch.setenv("AI_RATE_LIMIT_PER_MIN", "2")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    from services import ai_combo_builder as mod

    mod.COMBO_RATE_LIMITER.reset()
    mod.COMBO_CACHE.clear()

    client = app_mod.app.test_client()

    # GET /goi-y-combo renders form slider 50k-5tr & script
    page = client.get("/goi-y-combo")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'id="cbBudgetRange"' in html
    assert 'min="50000"' in html
    assert 'max="5000000"' in html
    assert "js/ai_combo_builder.js" in html

    # Out-of-range budget -> 400
    r_bad = client.post("/api/ai/combo-builder", json={"budget": 10000, "platform": "tiktok", "goal": "follow"})
    assert r_bad.status_code == 400

    # Valid POST + cache hit + 3rd request hits 429
    r1 = client.post(
        "/api/ai/combo-builder",
        json={"budget": 300000, "platform": "ig", "goal": "like", "timeframe": "fast"},
        headers={"X-Forwarded-For": "203.0.113.71"},
    )
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["ok"] is True
    assert d1["cached"] is False
    assert all(c["total_vnd"] <= 300_000 for c in d1["combos"])

    r2 = client.post(
        "/api/ai/combo-builder",
        json={"budget": 300000, "platform": "instagram", "goal": "like", "timeframe": "fast"},
        headers={"X-Forwarded-For": "203.0.113.71"},
    )
    assert r2.status_code == 200
    assert r2.get_json()["cached"] is True

    r3 = client.post(
        "/api/ai/combo-builder",
        json={"budget": 500000, "platform": "facebook", "goal": "comment", "timeframe": "steady"},
        headers={"X-Forwarded-For": "203.0.113.71"},
    )
    assert r3.status_code == 429
    assert r3.headers.get("Retry-After")
