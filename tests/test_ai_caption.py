"""Tests for Feature 72: AI Sales Caption Generator (/viet-caption-ai & POST /api/ai/caption)."""

from __future__ import annotations

import json
import re

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.ai_caption import (
    DailyQuotaTracker,
    SHORT_MAX_CHARS,
    generate_sales_captions,
    strip_markdown_artifacts,
)
from services.ai_common import InMemoryHashCache


def test_caption_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["ai_sales_caption_tool"] is False
    monkeypatch.delenv("FEATURE_AI_SALES_CAPTION_TOOL", raising=False)
    assert is_feature_enabled("ai_sales_caption_tool") is False

    client = app_mod.app.test_client()
    assert client.get("/viet-caption-ai").status_code == 404
    assert client.post("/api/ai/caption", json={"description": "Áo thun cotton 250gsm form boxy cực đẹp"}).status_code == 404


def test_input_validation_blocks_empty_and_short_descriptions():
    for bad in ("", "   ", "ngắn quá", "123456789"):
        res, status = generate_sales_captions(
            {"description": bad, "platform": "tiktok", "tone": "funny"},
            user_key="test:val",
            quota_tracker=DailyQuotaTracker(free_limit=10),
            cache=InMemoryHashCache(),
        )
        assert status == 400
        assert res["ok"] is False


def test_three_distinct_captions_plain_text_short_limit_and_emoji_toggle(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    # 1. Short <= 100 chars, no emoji, 3 distinct hooks & CTAs, zero markdown
    res_short, st_short = generate_sales_captions(
        {
            "description": "Áo thun cotton 250gsm form boxy không xù lông giá 159k",
            "platform": "tiktok",
            "tone": "funny",
            "use_emoji": False,
            "length": "short",
        },
        user_key="test:short",
        quota_tracker=DailyQuotaTracker(free_limit=10),
        cache=InMemoryHashCache(),
    )
    assert st_short == 200
    caps = res_short["captions"]
    assert len(caps) == 3
    openings = {" ".join(c["text"].split()[:3]) for c in caps}
    endings = {" ".join(c["text"].split()[-3:]) for c in caps}
    assert len(openings) == 3, f"Expected 3 distinct openings, got {openings}"
    assert len(endings) == 3, f"Expected 3 distinct CTAs/endings, got {endings}"
    for c in caps:
        assert len(c["text"]) <= SHORT_MAX_CHARS
        assert "**" not in c["text"] and "##" not in c["text"] and "```" not in c["text"]
        assert not re.search(r"[\U0001F300-\U0001FAFF]", c["text"])
    assert res_short["hashtags"].startswith("#")
    assert len(res_short["hashtags"].split()) >= 4

    # 2. Markdown stripping helper removes all markdown artifacts cleanly
    dirty = "## **Siêu phẩm** _hot_ `2026` — [Xem ngay](https://example.com)\n- Giảm giá mạnh"
    clean = strip_markdown_artifacts(dirty, allow_emoji=False)
    assert "**" not in clean and "##" not in clean and "`" not in clean and "https://" not in clean
    assert "Siêu phẩm hot 2026" in clean


def test_free_10_per_day_limit_and_vip_unlimited(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    tracker = DailyQuotaTracker(free_limit=10)
    cache = InMemoryHashCache()

    # Free user: 10 allowed, 11th returns 429
    for i in range(10):
        res, st = generate_sales_captions(
            {
                "description": f"Kem chống nắng nâng tông tự nhiên kiềm dầu mẫu {i}",
                "platform": "shopee",
                "tone": "gentle",
                "use_emoji": True,
                "length": "medium",
            },
            user_key="ip:198.51.100.1",
            vip_override={"is_vip": False, "tier_name": "Miễn phí", "discount_pct": 0},
            quota_tracker=tracker,
            cache=cache,
        )
        assert st == 200
        assert res["quota"]["remaining_today"] == 9 - i

    res_blocked, st_blocked = generate_sales_captions(
        {
            "description": "Kem chống nắng nâng tông tự nhiên kiềm dầu mẫu 11",
            "platform": "shopee",
            "tone": "gentle",
        },
        user_key="ip:198.51.100.1",
        vip_override={"is_vip": False, "tier_name": "Miễn phí", "discount_pct": 0},
        quota_tracker=tracker,
        cache=cache,
    )
    assert st_blocked == 429
    assert res_blocked["quota"]["remaining_today"] == 0

    # VIP user: unlimited (> 12 requests all return 200 with remaining_today=None)
    for i in range(12):
        res_vip, st_vip = generate_sales_captions(
            {
                "description": f"Gói dịch vụ tăng tương tác kênh uy tín phiên bản {i}",
                "platform": "facebook",
                "tone": "professional",
            },
            user_key="u:vip-99",
            vip_override={"is_vip": True, "tier_name": "VIP Gold", "discount_pct": 10},
            quota_tracker=tracker,
            cache=cache,
        )
        assert st_vip == 200
        assert res_vip["quota"]["is_vip"] is True
        assert res_vip["quota"]["limit_per_day"] is None
        assert res_vip["quota"]["remaining_today"] is None


def test_llm_strips_markdown_and_http_routes_when_enabled(monkeypatch):
    monkeypatch.setenv("FEATURE_AI_SALES_CAPTION_TOOL", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "SERVER_SECRET_CAPTION_KEY")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    def fake_llm_post(url, headers, body, timeout):
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "captions": [
                                            {"angle": "Mở bài trực diện", "text": "**Bật mí** mẫu áo thun 250gsm siêu mát! Bấm giỏ hàng ngay!"},
                                            {"angle": "Kể chuyện", "text": "## Trải nghiệm 1 tuần mặc áo boxy: không nhăn, không xù. Nhắn tin liền nhé!"},
                                            {"angle": "Tạo khan hiếm", "text": "Chỉ còn ít suất freeship hôm nay cho áo thun boxy 159k. Lưu bài để đặt ngay!"},
                                        ],
                                        "hashtags": "#aothunboxy #tiktokshop #thoitrangnam #freeship #reviewthat",
                                    },
                                    ensure_ascii=False,
                                )
                            }
                        ]
                    }
                }
            ]
        }

    res, st = generate_sales_captions(
        {"description": "Áo thun cotton 250gsm form boxy giá 159k freeship", "platform": "tiktok", "tone": "hype", "length": "medium"},
        user_key="test:llm_cap",
        http_post=fake_llm_post,
        quota_tracker=DailyQuotaTracker(free_limit=10),
        cache=InMemoryHashCache(),
    )
    assert st == 200
    assert len(res["captions"]) == 3
    for c in res["captions"]:
        assert "**" not in c["text"] and "##" not in c["text"]

    # HTTP GET /viet-caption-ai renders UI form + notebook + script
    client = app_mod.app.test_client()
    page = client.get("/viet-caption-ai")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'id="capDescription"' in html
    assert 'id="btnRegenerateCaption"' in html
    assert "Sổ tay caption đã lưu" in html
    assert "js/ai_caption.js" in html

    # HTTP POST rejects < 10 chars with 400
    r_bad = client.post("/api/ai/caption", json={"description": "ngắn"})
    assert r_bad.status_code == 400
