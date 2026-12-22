"""Tests for Feature 74: AI Channel Naming + Bio + Avatar Concept Generator (/dat-ten-kenh-ai)."""

from __future__ import annotations

import json
import re

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.ai_channel_naming import (
    MAX_BIO_CHARS,
    MAX_NAME_CHARS,
    generate_channel_naming,
)
from services.ai_common import InMemoryHashCache, InMemoryRateLimiter

HANDLE_RE = re.compile(r"^[a-z0-9._]{3,20}$")


def test_naming_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["ai_channel_naming_tool"] is False
    monkeypatch.delenv("FEATURE_AI_CHANNEL_NAMING_TOOL", raising=False)
    assert is_feature_enabled("ai_channel_naming_tool") is False

    client = app_mod.app.test_client()
    assert client.get("/dat-ten-kenh-ai").status_code == 404
    assert client.post("/api/ai/channel-naming", json={"niche": "Review đồ ăn vặt"}).status_code == 404


def test_10_unique_names_5_bios_3_avatars_and_zero_repeat_on_regenerate(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    limiter = InMemoryRateLimiter(max_requests=20)
    cache = InMemoryHashCache()

    # Batch 1
    res1, st1 = generate_channel_naming(
        {
            "niche": "Review đồ ăn vặt Sài Gòn",
            "style": "catchy",
            "required_keyword": "mint",
            "audience_gender": "female",
            "audience_age": "18-24",
            "exclude_names": [],
        },
        client_key="test:nm1",
        rate_limiter=limiter,
        cache=cache,
    )
    assert st1 == 200
    names1 = [n["handle"] for n in res1["names"]]
    assert len(names1) == 10
    assert len(set(names1)) == 10, "Duplicate handle in batch 1!"
    for entry in res1["names"]:
        assert len(entry["handle"]) <= MAX_NAME_CHARS
        assert HANDLE_RE.match(entry["handle"]), f"Bad handle format: {entry['handle']}"
        assert "mint" in entry["handle"]
        assert entry["status"] == "needs_check"
        assert entry["status_label"] == "Cần kiểm tra"

    assert len(res1["bios"]) == 5
    for b in res1["bios"]:
        assert 10 <= len(b["text"]) <= MAX_BIO_CHARS
        assert "**" not in b["text"]

    assert len(res1["avatar_concepts"]) == 3
    for av in res1["avatar_concepts"]:
        assert av["title"] and av["description"]

    # Batch 2 ("Tạo lại 10 cái khác" with exclude_names=names1) -> ZERO repeats!
    res2, st2 = generate_channel_naming(
        {
            "niche": "Review đồ ăn vặt Sài Gòn",
            "style": "catchy",
            "required_keyword": "mint",
            "audience_gender": "female",
            "audience_age": "18-24",
            "exclude_names": names1,
        },
        client_key="test:nm1",
        rate_limiter=limiter,
        cache=cache,
    )
    assert st2 == 200
    names2 = [n["handle"] for n in res2["names"]]
    assert len(names2) == 10
    assert len(set(names2)) == 10
    assert set(names1).isdisjoint(set(names2)), f"Repeated names across regenerate: {set(names1) & set(names2)}"


def test_llm_dedup_and_custom_username_availability_checker(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "SERVER_SECRET_NAMING_KEY")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    # Simulate an LLM that accidentally returns duplicates & an excluded handle -> backend MUST dedup & backfill to 10 unique!
    def fake_gemini_post(url, headers, body, timeout):
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "names": ["oldhandle", "game.pro", "game.pro", "aov.chill", "aov.vip"],
                                        "bios": ["Leo rank Liên Quân mỗi tối. Bấm follow xem highlight ngay!"],
                                        "avatar_concepts": [{"title": "Logo Gaming", "description": "Nền tối tím neon với chữ AOV cách điệu."}],
                                    },
                                    ensure_ascii=False,
                                )
                            }
                        ]
                    }
                }
            ]
        }

    def fake_checker(handle: str) -> str:
        return "taken" if handle == "game.pro" else "available"

    res, st = generate_channel_naming(
        {"niche": "Liên Quân Mobile", "style": "pro", "exclude_names": ["oldhandle"]},
        client_key="test:nm_llm",
        http_post=fake_gemini_post,
        availability_checker=fake_checker,
        rate_limiter=InMemoryRateLimiter(max_requests=10),
        cache=InMemoryHashCache(),
    )
    assert st == 200
    handles = [n["handle"] for n in res["names"]]
    assert len(handles) == 10
    assert len(set(handles)) == 10
    assert "oldhandle" not in handles
    status_by_handle = {n["handle"]: n["status"] for n in res["names"]}
    assert status_by_handle["game.pro"] == "taken"
    assert status_by_handle["aov.chill"] == "available"


def test_naming_http_routes_and_rate_limit(monkeypatch):
    monkeypatch.setenv("FEATURE_AI_CHANNEL_NAMING_TOOL", "true")
    monkeypatch.setenv("AI_RATE_LIMIT_PER_MIN", "2")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    from services import ai_channel_naming as mod

    mod.NAMING_RATE_LIMITER.reset()
    mod.NAMING_CACHE.clear()

    client = app_mod.app.test_client()
    page = client.get("/dat-ten-kenh-ai")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'id="nmNiche"' in html
    assert 'id="btnRegenerateNames"' in html
    assert "Tạo lại 10 cái khác" in html
    assert "js/ai_channel_naming.js" in html

    assert client.post("/api/ai/channel-naming", json={"niche": "a"}).status_code == 400

    r1 = client.post(
        "/api/ai/channel-naming",
        json={"niche": "Skincare học sinh", "style": "minimal"},
        headers={"X-Forwarded-For": "203.0.113.74"},
    )
    assert r1.status_code == 200
    assert len(r1.get_json()["names"]) == 10

    r2 = client.post(
        "/api/ai/channel-naming",
        json={"niche": "Skincare học sinh", "style": "minimal"},
        headers={"X-Forwarded-For": "203.0.113.74"},
    )
    assert r2.status_code == 200
    assert r2.get_json()["cached"] is True

    r3 = client.post(
        "/api/ai/channel-naming",
        json={"niche": "Thể hình tại nhà", "style": "pro"},
        headers={"X-Forwarded-For": "203.0.113.74"},
    )
    assert r3.status_code == 429
    assert r3.headers.get("Retry-After")
