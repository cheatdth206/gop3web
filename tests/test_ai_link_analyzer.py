"""Tests for Feature 75: Public Link Analyzer -> AI Buff Recommendations (/phan-tich-link)."""

from __future__ import annotations

import json
from pathlib import Path

import app as app_mod
from config.features import DEFAULT_FEATURES, is_feature_enabled
from services.ai_common import InMemoryRateLimiter
from services.ai_link_analyzer import (
    FileBackedUrlCache,
    analyze_public_link,
    validate_social_url,
)


def test_link_analyzer_feature_flag_defaults_false(monkeypatch):
    assert DEFAULT_FEATURES["ai_link_buff_analyzer"] is False
    monkeypatch.delenv("FEATURE_AI_LINK_BUFF_ANALYZER", raising=False)
    assert is_feature_enabled("ai_link_buff_analyzer") is False

    client = app_mod.app.test_client()
    assert client.get("/phan-tich-link").status_code == 404
    assert client.post("/api/ai/analyze-link", json={"url": "https://www.tiktok.com/@dthub/video/123"}).status_code == 404


def test_ssrf_and_invalid_urls_rejected_cleanly():
    for bad in (
        "",
        "http://127.0.0.1:8080/admin",
        "http://169.254.169.254/latest/meta-data",
        "https://evil.example.com/tiktok.com",
        "file:///etc/passwd",
    ):
        info, err = validate_social_url(bad)
        assert info is None and err

    good, err = validate_social_url("https://www.tiktok.com/@dthub/video/7400000001?is_from_webapp=1")
    assert err is None
    assert good["platform"] == "tiktok"
    assert good["canonical_url"] == "https://www.tiktok.com/@dthub/video/7400000001"


def test_tiktok_oembed_preview_3_recommendations_and_24h_file_cache(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    cache = FileBackedUrlCache(file_path=tmp_path / "url_cache.json")
    limiter = InMemoryRateLimiter(max_requests=20)
    get_calls: list[str] = []

    def fake_oembed_get(url: str, timeout: float):
        get_calls.append(url)
        assert url.startswith("https://www.tiktok.com/oembed?url=")
        return (
            200,
            "application/json",
            json.dumps(
                {
                    "title": "Review quán ăn vặt ngon rẻ Sài Gòn #food",
                    "author_name": "mint.anvat",
                    "thumbnail_url": "https://p16-sign.tiktokcdn.com/thumb.jpg",
                },
                ensure_ascii=False,
            ),
        )

    res1, st1 = analyze_public_link(
        "https://www.tiktok.com/@mint.anvat/video/7400123456?sender_device=pc",
        client_key="test:la1",
        http_get=fake_oembed_get,
        rate_limiter=limiter,
        url_cache=cache,
    )
    assert st1 == 200
    assert res1["ok"] is True
    assert res1["cached"] is False
    assert res1["preview"]["source"] == "oembed"
    assert res1["preview"]["author"] == "mint.anvat"
    assert res1["preview"]["thumbnail"].startswith("https://")
    assert len(res1["recommendations"]) == 3
    for rec in res1["recommendations"]:
        assert rec["title"] and rec["reason"]
    assert [r["order_url"] for r in res1["recommendations"]] == [
        "/dat-hang/tang-view-tiktok?src=ai_analyzer",
        "/dat-hang/tang-follow-tiktok?src=ai_analyzer",
        "/?tab=mxh&platform=tiktok&action=like&src=ai_analyzer",
    ]
    assert res1["risk_warning"]
    assert len(get_calls) == 1

    # Second call for same URL hits 24h JSON file cache (zero extra HTTP fetch!)
    res2, st2 = analyze_public_link(
        "https://www.tiktok.com/@mint.anvat/video/7400123456?utm_source=zalo",
        client_key="test:la1",
        http_get=fake_oembed_get,
        rate_limiter=limiter,
        url_cache=cache,
    )
    assert st2 == 200
    assert res2["cached"] is True
    assert len(get_calls) == 1
    assert (tmp_path / "url_cache.json").is_file()


def test_og_fallback_and_broken_link_friendly_error(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    cache = FileBackedUrlCache(file_path=tmp_path / "url_cache_og.json")
    limiter = InMemoryRateLimiter(max_requests=20)

    # 1. OG Tag fallback with public follower/like stats in description
    def fake_og_get(url: str, timeout: float):
        if "oembed" in url:
            raise RuntimeError("oEmbed unavailable")
        html_doc = (
            '<html><head>'
            '<meta property="og:title" content="Shop Thời Trang Gen Z | Facebook">'
            '<meta property="og:description" content="12.5K Likes, 3.2K Followers — Áo thun unisex chuẩn form">'
            '<meta property="og:image" content="https://scontent.example.com/cover.jpg">'
            '</head></html>'
        )
        return 200, "text/html", html_doc

    res_og, st_og = analyze_public_link(
        "https://www.facebook.com/shopthoitranggenz",
        client_key="test:og",
        http_get=fake_og_get,
        rate_limiter=limiter,
        url_cache=cache,
    )
    assert st_og == 200
    assert res_og["preview"]["source"] == "og_tags"
    assert res_og["preview"]["stats"].get("likes") == "12.5K"
    assert res_og["preview"]["stats"].get("followers") == "3.2K"
    assert len(res_og["recommendations"]) == 3

    # 2. Broken / blocked link -> friendly 422 error ("không đọc được"), never crashes!
    def fake_broken_get(url: str, timeout: float):
        raise RuntimeError("HTTP 403 Forbidden")

    res_bad, st_bad = analyze_public_link(
        "https://www.tiktok.com/@private_broken_user/video/999999",
        client_key="test:og",
        http_get=fake_broken_get,
        rate_limiter=limiter,
        url_cache=cache,
    )
    assert st_bad == 422
    assert res_bad["ok"] is False
    assert "không đọc được" in res_bad["error"].lower()


def test_http_page_and_api_gating_when_enabled(monkeypatch):
    monkeypatch.setenv("FEATURE_AI_LINK_BUFF_ANALYZER", "true")
    client = app_mod.app.test_client()

    page = client.get("/phan-tich-link")
    assert page.status_code == 200
    html_body = page.get_data(as_text=True)
    assert 'id="laUrlInput"' in html_body
    assert 'id="laResultLayout"' in html_body
    assert 'id="btnCopyAnalysis"' in html_body
    assert "js/ai_link_analyzer.js" in html_body

    # Invalid domain returns friendly 400
    r_bad = client.post("/api/ai/analyze-link", json={"url": "https://not-a-social-site.invalid/abc"})
    assert r_bad.status_code == 400
    assert r_bad.get_json()["ok"] is False
