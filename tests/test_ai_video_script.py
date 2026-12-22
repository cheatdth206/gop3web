"""Tests for Feature 73: AI 15-Second Short Video Script Generator (/kich-ban-video-15s)."""

from __future__ import annotations

import json

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.ai_common import InMemoryHashCache, InMemoryRateLimiter
from services.ai_video_script import (
    compute_script_timing,
    generate_video_script_15s,
)


def test_video_script_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["ai_video_script_15s"] is False
    monkeypatch.delenv("FEATURE_AI_VIDEO_SCRIPT_15S", raising=False)
    assert is_feature_enabled("ai_video_script_15s") is False

    client = app_mod.app.test_client()
    assert client.get("/kich-ban-video-15s").status_code == 404
    assert client.post("/api/ai/video-script-15s", json={"product": "Locket Gold iOS vĩnh viễn"}).status_code == 404


def test_all_styles_and_voice_modes_return_4_beats_4_fields_under_15s(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    expected_ranges = ["0–3s", "3–7s", "7–12s", "12–15s"]
    for style in ("review", "trend", "story", "pov"):
        for has_vo in (True, False):
            res, status = generate_video_script_15s(
                {
                    "product": "Gói nâng cấp Locket Gold iOS vĩnh viễn không cần iCloud",
                    "platform": "tiktok",
                    "style": style,
                    "has_voiceover": has_vo,
                },
                client_key=f"test:{style}:{has_vo}",
                rate_limiter=InMemoryRateLimiter(max_requests=20),
                cache=InMemoryHashCache(),
            )
            assert status == 200
            assert res["ok"] is True
            beats = res["beats"]
            assert [b["time_range"] for b in beats] == expected_ranges
            for b in beats:
                for field in ("visual", "voiceover", "on_screen_text", "audio"):
                    assert isinstance(b.get(field), str) and len(b[field].strip()) > 0
            timing = res["timing"]
            assert timing["words_per_second"] == 2.5
            assert timing["estimated_seconds"] <= 15.0
            assert timing["exceeds_15s"] is False
            assert timing["warning"] is None
            if not has_vo:
                assert timing["total_words"] == 0


def test_timing_warning_triggers_when_voiceover_exceeds_15_seconds(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "SERVER_ONLY_VS_KEY")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    # 45 words total -> 45 / 2.5 = 18.0s > 15s -> must set exceeds_15s=True + warning
    long_line = "Đây là một câu lời thoại khá dài để kiểm tra cảnh báo vượt quá thời lượng đọc mười lăm giây."
    beats_long = [
        {"time_range": "0–3s", "visual": "Cận cảnh sản phẩm", "voiceover": long_line, "on_screen_text": "HOOK TO", "audio": "Beat mạnh"},
        {"time_range": "3–7s", "visual": "Mở hộp", "voiceover": long_line, "on_screen_text": "Chi tiết", "audio": "ASMR"},
        {"time_range": "7–12s", "visual": "Dùng thử", "voiceover": long_line, "on_screen_text": "Hiệu quả", "audio": "Cao trào"},
        {"time_range": "12–15s", "visual": "Chốt đơn", "voiceover": "Bấm giỏ hàng ngay hôm nay.", "on_screen_text": "Đặt ngay", "audio": "SFX pop"},
    ]
    timing = compute_script_timing(beats_long, has_voiceover=True)
    assert timing["exceeds_15s"] is True
    assert timing["estimated_seconds"] > 15.0
    assert timing["warning"] and "15 giây" in timing["warning"]

    # Also verify via mocked Gemini structured JSON call
    def fake_gemini_post(url, headers, body, timeout):
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {"title": "Kịch bản test vượt 15s", "beats": beats_long},
                                    ensure_ascii=False,
                                )
                            }
                        ]
                    }
                }
            ]
        }

    res, st = generate_video_script_15s(
        {"product": "Áo khoác gió chống nước 2 lớp", "platform": "reels", "style": "pov", "has_voiceover": True},
        client_key="test:over15",
        http_post=fake_gemini_post,
        rate_limiter=InMemoryRateLimiter(max_requests=10),
        cache=InMemoryHashCache(),
    )
    assert st == 200
    assert res["timing"]["exceeds_15s"] is True
    assert res["timing"]["warning"] is not None


def test_http_routes_export_controls_and_rate_limit(monkeypatch):
    monkeypatch.setenv("FEATURE_AI_VIDEO_SCRIPT_15S", "true")
    monkeypatch.setenv("AI_RATE_LIMIT_PER_MIN", "2")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    from services import ai_video_script as mod

    mod.SCRIPT_RATE_LIMITER.reset()
    mod.SCRIPT_CACHE.clear()

    client = app_mod.app.test_client()
    page = client.get("/kich-ban-video-15s")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'id="btnCopyFullScript"' in html
    assert 'id="btnDownloadScriptTxt"' in html
    assert 'id="vsTimingWarning"' in html
    assert "js/ai_video_script.js" in html

    # Validation rejects short product
    assert client.post("/api/ai/video-script-15s", json={"product": "áo"}).status_code == 400

    # 1st miss, 2nd cache hit, 3rd hits 429
    r1 = client.post(
        "/api/ai/video-script-15s",
        json={"product": "Tai nghe bluetooth chống ồn pin 30h", "platform": "tiktok", "style": "review", "has_voiceover": True},
        headers={"X-Forwarded-For": "203.0.113.73"},
    )
    assert r1.status_code == 200
    assert r1.get_json()["cached"] is False

    r2 = client.post(
        "/api/ai/video-script-15s",
        json={"product": "Tai nghe bluetooth chống ồn pin 30h", "platform": "tiktok", "style": "review", "has_voiceover": True},
        headers={"X-Forwarded-For": "203.0.113.73"},
    )
    assert r2.status_code == 200
    assert r2.get_json()["cached"] is True

    r3 = client.post(
        "/api/ai/video-script-15s",
        json={"product": "Bàn phím cơ mini 68 phím", "platform": "shorts", "style": "trend", "has_voiceover": False},
        headers={"X-Forwarded-For": "203.0.113.73"},
    )
    assert r3.status_code == 429
    assert r3.headers.get("Retry-After")
