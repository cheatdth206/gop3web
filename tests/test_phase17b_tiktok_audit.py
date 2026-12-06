# -*- coding: utf-8 -*-
"""
Phase 17B — Track 2C Tests:
  Bác Sĩ Chấm Điểm Sức Khỏe Kênh TikTok 0–100 (/cham-diem-kenh-tiktok & /api/tools/tiktok-channel-audit)
All HTTP calls are mocked (0 external network, 0 ResourceWarning, 0 writes to real DB).
"""

import re
import time
from pathlib import Path

import pytest
import requests

from app import app
from routes.tiktok_audit import reset_tiktok_audit_rate_limit
import services.tiktok_audit_service as audit_svc
from services.tiktok_audit_service import (
    extract_tiktok_username,
    score_tiktok_channel_metrics,
)

ROOT_DIR = Path(__file__).resolve().parent.parent


class _FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text

    def json(self):
        return self._payload


@pytest.fixture(autouse=True)
def _clean_rate_limit(monkeypatch):
    reset_tiktok_audit_rate_limit()
    # Avoid real wall-clock sleeps during unit tests
    monkeypatch.setattr(audit_svc.time, "sleep", lambda _s: None)
    yield
    reset_tiktok_audit_rate_limit()


def test_score_healthy_vs_weak_tiktok_channel():
    now_ts = int(time.time())

    # Healthy channel: > 6% Tim/View (8%), strong comment/share, regular cadence, consistent views
    healthy_profile = {
        "username": "healthy_creator",
        "nickname": "Healthy Creator",
        "follower_count": 125000,
        "heart_count": 2400000,
        "video_count": 88,
        "verified": True,
    }
    healthy_videos = [
        {
            "video_id": f"73000000000000000{i}",
            "title": f"Clip chất lượng #{i}",
            "create_time": now_ts - i * 86400,
            "play_count": 20000 + i * 500,
            "digg_count": 1700 + i * 40,  # ~8.5% Tim/View
            "comment_count": 130,         # ~0.65% Comment/View
            "share_count": 110,           # ~0.55% Share/View
        }
        for i in range(6)
    ]

    healthy_report = score_tiktok_channel_metrics(healthy_profile, healthy_videos)
    assert healthy_report["health_score"] >= 85
    assert healthy_report["grade_label"] == "Xuất sắc"
    assert healthy_report["metrics"]["like_rate_pct"] > 6.0
    assert all(b["code"] != "low_like_rate" for b in healthy_report["bottlenecks"])
    assert healthy_report["recommended_boost"]["missing_likes_exact"] == 0
    assert healthy_report["recommended_boost"]["cta_url"].startswith("/?tab=mxh&platform=tiktok&action=like&link=")

    # Weak channel: < 3% Tim/View (exactly 1.5%: 750 likes / 50,000 views)
    weak_profile = {
        "username": "weak_shop_vn",
        "nickname": "Weak Shop",
        "follower_count": 1200,
        "heart_count": 3200,
        "video_count": 12,
    }
    weak_videos = [
        {
            "video_id": f"73111111111111111{i}",
            "title": f"Video ít tương tác #{i}",
            "create_time": now_ts - i * 7 * 86400,  # ~1 post/week
            "play_count": 10000,
            "digg_count": 150,   # 1.5% Tim/View (< 3% bottleneck!)
            "comment_count": 5,  # 0.05%
            "share_count": 2,    # 0.02%
        }
        for i in range(5)
    ]

    weak_report = score_tiktok_channel_metrics(weak_profile, weak_videos)
    assert weak_report["health_score"] < 45
    assert weak_report["grade_label"] == "Cần cấp cứu tương tác"
    assert weak_report["metrics"]["like_rate_pct"] == 1.5

    bn_codes = {b["code"] for b in weak_report["bottlenecks"]}
    assert "low_like_rate" in bn_codes
    assert "low_comment_rate" in bn_codes
    assert "low_share_rate" in bn_codes

    # Target >= 5% on 50,000 views = 2,500 likes; current = 750 -> missing exact = 1,750 likes!
    boost = weak_report["recommended_boost"]
    assert boost["missing_likes_exact"] == 1750
    assert boost["recommended_likes"] >= 1750
    assert boost["cta_url"].startswith("/?tab=mxh&platform=tiktok&action=like&link=")
    assert "tiktok.com%2F%40weak_shop_vn%2Fvideo%2F" in boost["cta_url"]


def test_extract_tiktok_username_and_reject_malicious_inputs():
    assert extract_tiktok_username("@DTH_Official") == "dth_official"
    assert extract_tiktok_username("shop.vn_2026") == "shop.vn_2026"
    assert extract_tiktok_username("https://www.tiktok.com/@Creator.VN?lang=vi") == "creator.vn"
    assert (
        extract_tiktok_username("https://www.tiktok.com/@Creator_VN/video/7345678901234567890")
        == "creator_vn"
    )
    assert extract_tiktok_username("m.tiktok.com/@MobileUser/") == "mobileuser"

    client = app.test_client()
    malicious_inputs = [
        "",
        "   ",
        "javascript:alert(1)",
        "<script>alert(1)</script>",
        "https://evil.example/@victim",
        "data:text/html,<svg/onload=alert(1)>",
        "https://www.tiktok.com/discover",
        "a",
        "bad..user",
        "user with spaces",
    ]
    for bad in malicious_inputs:
        with pytest.raises(ValueError):
            extract_tiktok_username(bad)
        r = client.post("/api/tools/tiktok-channel-audit", json={"username": bad})
        assert r.status_code == 400, f"Expected 400 for input {bad!r}, got {r.status_code}"
        assert r.get_json()["ok"] is False


def test_tiktok_audit_page_and_api_success_zero_partner_leak(monkeypatch):
    client = app.test_client()

    # 1) HTML page check
    r_page = client.get("/cham-diem-kenh-tiktok")
    assert r_page.status_code == 200
    html = r_page.get_data(as_text=True)
    for expected in (
        "ttAuditForm",
        "ttGaugeArc",
        "ttVideosTable",
        "tool_tiktok_audit.js",
        'data-label="Tim / View"',
        "application/ld+json",
    ):
        assert expected in html, f"Missing {expected} in /cham-diem-kenh-tiktok"

    lower_html = html.lower()
    for forbidden in ("tikwm", "autonhanh", "tangtim"):
        assert forbidden not in lower_html, f"Forbidden provider '{forbidden}' found in HTML"

    tpl_src = (ROOT_DIR / "templates" / "tool_tiktok_audit.html").read_text(encoding="utf-8")
    js_src = (ROOT_DIR / "static" / "js" / "tool_tiktok_audit.js").read_text(encoding="utf-8")
    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    assert not emoji_re.search(tpl_src), "Raw Unicode emoji found in templates/tool_tiktok_audit.html"
    assert not emoji_re.search(js_src), "Raw Unicode emoji found in static/js/tool_tiktok_audit.js"
    assert "backdrop-filter" not in tpl_src

    # 2) Mock upstream response containing dirty internal partner tokens to prove strict sanitization
    now_ts = int(time.time())

    def fake_pooled_get(url, **kwargs):
        if "user/info" in url:
            return _FakeResponse(
                200,
                {
                    "code": 0,
                    "data": {
                        "user": {
                            "uniqueId": "demo_channel",
                            "nickname": "Demo TikWM AutoNhanh TangTim",
                            "avatarLarger": "https://www.tikwm.com/avatar/leak.jpg",
                            "signature": "Bio test tikwm.com",
                            "verified": False,
                        },
                        "stats": {
                            "followerCount": 15000,
                            "followingCount": 50,
                            "heartCount": 120000,
                            "videoCount": 25,
                        },
                    },
                },
            )
        return _FakeResponse(
            200,
            {
                "code": 0,
                "data": {
                    "videos": [
                        {
                            "video_id": "7355555555555555551",
                            "title": "Test video tikwm autonhanh tangtim",
                            "cover": "https://www.tikwm.com/cover/leak.jpg",
                            "create_time": now_ts - 86400,
                            "play_count": 10000,
                            "digg_count": 200,
                            "comment_count": 10,
                            "share_count": 5,
                        },
                        {
                            "video_id": "7355555555555555552",
                            "title": "Clip thứ hai",
                            "cover": "https://p16-sign-va.tiktokcdn.com/cover2.jpg",
                            "create_time": now_ts - 3 * 86400,
                            "play_count": 8000,
                            "digg_count": 160,
                            "comment_count": 8,
                            "share_count": 4,
                        },
                    ]
                },
            },
        )

    monkeypatch.setattr(audit_svc, "pooled_get", fake_pooled_get)

    r_api = client.post(
        "/api/tools/tiktok-channel-audit",
        json={"username": "https://www.tiktok.com/@demo_channel"},
    )
    assert r_api.status_code == 200
    assert "no-store" in r_api.headers.get("Cache-Control", "")

    body_lower = r_api.get_data(as_text=True).lower()
    for forbidden in ("tikwm", "autonhanh", "tangtim"):
        assert forbidden not in body_lower, f"Leaked '{forbidden}' in /api/tools/tiktok-channel-audit response!"

    payload = r_api.get_json()
    assert payload["ok"] is True
    assert payload["profile"]["username"] == "demo_channel"
    assert payload["profile"]["avatar_url"] == ""  # dirty third-party domain stripped
    assert payload["metrics"]["like_rate_pct"] == 2.0
    assert any(b["code"] == "low_like_rate" for b in payload["bottlenecks"])
    assert payload["recommended_boost"]["missing_likes_exact"] == 540  # 5% of 18000 = 900; 900 - 360 = 540


def test_tiktok_audit_upstream_timeout_errors_and_rate_limit(monkeypatch):
    client = app.test_client()

    # 1) Upstream timeout -> 503 with ZERO provider leakage
    def raise_timeout(url, **kwargs):
        raise requests.Timeout("Connection to https://www.tikwm.com/api timed out")

    monkeypatch.setattr(audit_svc, "pooled_get", raise_timeout)
    r_to = client.post("/api/tools/tiktok-channel-audit", json={"username": "@timeout_user"})
    assert r_to.status_code == 503
    assert "tikwm" not in r_to.get_data(as_text=True).lower()
    assert r_to.get_json()["ok"] is False

    # 2) Upstream connection error -> 502 with ZERO provider leakage
    def raise_conn(url, **kwargs):
        raise requests.ConnectionError("DNS error resolving tikwm.com")

    monkeypatch.setattr(audit_svc, "pooled_get", raise_conn)
    r_ce = client.post("/api/tools/tiktok-channel-audit", json={"username": "@conn_err_user"})
    assert r_ce.status_code == 502
    assert "tikwm" not in r_ce.get_data(as_text=True).lower()

    # 3) Upstream user not found -> 404
    monkeypatch.setattr(
        audit_svc,
        "pooled_get",
        lambda url, **kwargs: _FakeResponse(200, {"code": -1, "msg": "user not found"}),
    )
    r_404 = client.post("/api/tools/tiktok-channel-audit", json={"username": "@ghost_user_999"})
    assert r_404.status_code == 404
    assert r_404.get_json()["ok"] is False

    # 4) Rate limit triggers 429 cleanly after max requests/min
    reset_tiktok_audit_rate_limit()
    for _ in range(12):
        r_ok = client.post("/api/tools/tiktok-channel-audit", json={"username": "@ghost_user_999"})
        assert r_ok.status_code == 404
    r_rl = client.post("/api/tools/tiktok-channel-audit", json={"username": "@ghost_user_999"})
    assert r_rl.status_code == 429
    assert r_rl.get_json()["ok"] is False


def test_tiktok_audit_rate_limit_retry_and_html_hydration_fallback(monkeypatch):
    """Scenario 2: Rate-limit retry (1 req/sec) + Tier-2 Direct TikTok HTML Hydration fallback."""
    client = app.test_client()
    calls = []
    sleeps = []
    monkeypatch.setattr(audit_svc.time, "sleep", lambda sec: sleeps.append(sec))

    rehydration_json = (
        '{"__DEFAULT_SCOPE__":{"webapp.user-detail":{"statusCode":0,"userInfo":{'
        '"user":{"uniqueId":"hydrated_creator","nickname":"Hydrated Pro","avatarLarger":"https://p16-sign-va.tiktokcdn.com/av.jpg","signature":"Creator VN","verified":true,"privateAccount":false},'
        '"stats":{"followerCount":24500,"followingCount":80,"heartCount":185000,"videoCount":42}'
        '}}}}'
    )
    rehydration_html = f'<html><head><script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">{rehydration_json}</script></head></html>'

    def fake_get(url, **kwargs):
        calls.append(url)
        if "tiktok.com/@" in url:
            return _FakeResponse(200, text=rehydration_html)
        # Tier-1 returns rate-limit on all attempts -> must retry with 1.25s sleep then fallback to Tier-2 HTML
        return _FakeResponse(200, {"code": -1, "msg": "Free Api Limit: 1 request/second"})

    monkeypatch.setattr(audit_svc, "pooled_get", fake_get)

    r = client.post("/api/tools/tiktok-channel-audit", json={"username": "@hydrated_creator"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] is True
    assert body["scoring_mode"] == "profile_overview"
    assert "tổng quan hồ sơ kênh" in body["audit_note"].lower()
    assert body["profile"]["username"] == "hydrated_creator"
    assert body["profile"]["follower_count"] == 24500
    assert body["profile"]["video_count"] == 42
    assert 25 <= body["health_score"] <= 95
    assert any(s >= 1.2 for s in sleeps), f"Expected 1.25s retry sleep, got {sleeps}"
    assert any("tiktok.com/@hydrated_creator" in u for u in calls)

    # Second call within 5 minutes must be served from RAM TTL cache (0 new outbound calls)
    call_count_before = len(calls)
    r_cached = client.post("/api/tools/tiktok-channel-audit", json={"username": "https://www.tiktok.com/@hydrated_creator"})
    assert r_cached.status_code == 200
    assert len(calls) == call_count_before


def test_tiktok_audit_zero_video_channel_returns_200_starter_score_and_follow_cta(monkeypatch):
    """Scenario 3: Channel exists with 0 public videos -> HTTP 200, score 18-35, 1k Follow Live CTA."""
    client = app.test_client()

    rehydration_json = (
        '{"__DEFAULT_SCOPE__":{"webapp.user-detail":{"statusCode":0,"userInfo":{'
        '"user":{"uniqueId":"newbie_shop_vn","nickname":"Newbie Shop","avatarLarger":"https://p16-sign-va.tiktokcdn.com/newbie.jpg","signature":"Shop mới","verified":false,"privateAccount":false},'
        '"stats":{"followerCount":120,"followingCount":15,"heartCount":0,"videoCount":0}'
        '}}}}'
    )
    rehydration_html = f'<html><script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">{rehydration_json}</script></html>'

    def fake_get(url, **kwargs):
        if "user/posts" in url:
            return _FakeResponse(200, {"code": 0, "data": {"videos": []}})
        if "user/info" in url:
            return _FakeResponse(
                200,
                {
                    "code": 0,
                    "data": {
                        "user": {
                            "uniqueId": "newbie_shop_vn",
                            "nickname": "Newbie Shop",
                            "avatarLarger": "https://p16-sign-va.tiktokcdn.com/newbie.jpg",
                            "signature": "Shop mới",
                            "privateAccount": False,
                        },
                        "stats": {"followerCount": 120, "followingCount": 15, "heartCount": 0, "videoCount": 0},
                    },
                },
            )
        return _FakeResponse(200, text=rehydration_html)

    monkeypatch.setattr(audit_svc, "pooled_get", fake_get)

    r = client.post("/api/tools/tiktok-channel-audit", json={"username": "@newbie_shop_vn"})
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert data["scoring_mode"] == "starter_empty"
    assert 18 <= data["health_score"] <= 35
    assert data["profile"]["nickname"] == "Newbie Shop"
    assert data["profile"]["follower_count"] == 120
    assert any("1.000 Follow" in b["title"] for b in data["bottlenecks"])
    boost = data["recommended_boost"]
    assert boost["is_starter_or_empty"] is True
    assert boost["cta_url"].startswith("/?tab=mxh&platform=tiktok&action=follow&link=")
    assert "1.000 Follow" in boost["primary_cta_label"]


def test_tiktok_audit_not_found_status_10202_and_short_video_url_resolution(monkeypatch):
    """Scenario 4: Non-existent channel (10202) -> friendly HTTP 404 + vt.tiktok.com short video URL works."""
    client = app.test_client()

    # 4a) TikTok statusCode 10202 -> HTTP 404 with friendly Vietnamese guidance
    not_found_html = (
        '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">'
        '{"__DEFAULT_SCOPE__":{"webapp.user-detail":{"statusCode":10202}}}'
        "</script>"
    )

    def fake_not_found(url, **kwargs):
        if "tiktok.com/@" in url:
            return _FakeResponse(200, text=not_found_html)
        return _FakeResponse(200, {"code": -1, "msg": "user not found"})

    monkeypatch.setattr(audit_svc, "pooled_get", fake_not_found)

    r404 = client.post("/api/tools/tiktok-channel-audit", json={"username": "@khong_ton_tai_999"})
    assert r404.status_code == 404
    err_msg = r404.get_json()["msg"]
    assert "@khong_ton_tai_999" in err_msg
    assert "link video TikTok" in err_msg
    assert "tikwm" not in err_msg.lower()

    # 4b) Short video link (vt.tiktok.com) resolves author & scores cleanly
    now_ts = int(time.time())

    def fake_short_video(url, **kwargs):
        if "url=" in url:
            return _FakeResponse(
                200,
                {
                    "code": 0,
                    "data": {
                        "id": "7399999999999999999",
                        "title": "Clip viral bán hàng",
                        "create_time": now_ts - 3600,
                        "play_count": 50000,
                        "digg_count": 3200,
                        "comment_count": 210,
                        "share_count": 150,
                        "author": {"unique_id": "shortlink_creator", "nickname": "Shortlink Creator"},
                    },
                },
            )
        if "user/posts" in url:
            return _FakeResponse(200, {"code": 0, "data": {"videos": []}})
        if "user/info" in url:
            return _FakeResponse(
                200,
                {
                    "code": 0,
                    "data": {
                        "user": {"uniqueId": "shortlink_creator", "nickname": "Shortlink Creator"},
                        "stats": {"followerCount": 9500, "heartCount": 88000, "videoCount": 14},
                    },
                },
            )
        return _FakeResponse(404)

    monkeypatch.setattr(audit_svc, "pooled_get", fake_short_video)
    r_vid = client.post("/api/tools/tiktok-channel-audit", json={"username": "https://vt.tiktok.com/ZSY998877/"})
    assert r_vid.status_code == 200
    vid_data = r_vid.get_json()
    assert vid_data["ok"] is True
    assert vid_data["profile"]["username"] == "shortlink_creator"
    assert vid_data["analyzed_videos_count"] == 1
    assert vid_data["metrics"]["like_rate_pct"] == 6.4
