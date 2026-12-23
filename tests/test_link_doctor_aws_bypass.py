import json
import socket
from pathlib import Path

import pytest
import requests

import app as app_mod
import routes.orders as orders_routes
import services.link_doctor as ld


class _FakeResp:
    def __init__(self, status_code: int = 200, text: str = "", headers: dict | None = None):
        self.status_code = status_code
        self._body = text.encode("utf-8") if isinstance(text, str) else bytes(text or b"")
        self.headers = dict(headers or {"Content-Type": "text/html; charset=utf-8"})
        self.closed = False

    def iter_content(self, chunk_size: int = 8192):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i : i + chunk_size]

    def close(self):
        self.closed = True


def _stub_public_dns(monkeypatch):
    def _fake_dns(host, port, *a, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    monkeypatch.setattr(orders_routes.socket, "getaddrinfo", _fake_dns)
    monkeypatch.setattr(ld.socket, "getaddrinfo", _fake_dns)


@pytest.fixture(autouse=True)
def _reset_cache():
    ld.clear_link_doctor_cache()
    yield
    ld.clear_link_doctor_cache()


def _assert_no_vendor_leak(raw_resp_text: str):
    low = (raw_resp_text or "").lower()
    for token in ("tikwm", "fxtwitter", "noembed"):
        assert token not in low, f"Forbidden vendor token {token!r} leaked in response: {raw_resp_text}"


# ==============================================================================
# 1. TIKTOK AWS WAF BYPASS (MEDIA API, RATE-LIMIT -> EMBED V2, LOCKED, ZERO LEAK)
# ==============================================================================
def test_tiktok_aws_bypass_media_api_public_and_zero_vendor_leak(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    def _mock_get(url, **kw):
        ua = str((kw.get("headers") or {}).get("User-Agent") or "")
        assert "python-requests" not in ua.lower()
        if "tiktok.com/oembed" in url:
            return _FakeResp(403, "AWS WAF Blocked")
        if "tikwm.com/api/" in url:
            return _FakeResp(
                200,
                json.dumps(
                    {
                        "code": 0,
                        "msg": "success",
                        "data": {
                            "id": "7707270352010890516",
                            "title": "Clip cực hài siêu cuốn #xuhuong",
                            "cover": "https://p16-sign-sg.tiktokcdn.com/cover123.jpeg",
                            "author": {
                                "unique_id": "dungdeptraidouyin123",
                                "nickname": "Cậu Bé Hài Dón",
                            },
                        },
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
        return _FakeResp(403, "WAF")

    monkeypatch.setattr(orders_routes.requests, "get", _mock_get)
    r = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://vt.tiktok.com/ZSsWgeWnM/",
            "selected_platform": "tiktok",
            "service_name": "Tăng Tim Video TikTok",
            "force_refresh": True,
        },
    )
    assert r.status_code == 200
    raw_txt = r.get_data(as_text=True)
    _assert_no_vendor_leak(raw_txt)
    d = r.get_json()
    assert d["status"] == "PUBLIC"
    assert d["public_status"] == "PUBLIC"
    assert d["is_public"] is True
    assert d["object_id"] == "7707270352010890516"
    assert d["extracted_id"] == "7707270352010890516"
    assert d["id"] == "7707270352010890516"
    assert d["canonical_url"] == "https://www.tiktok.com/@dungdeptraidouyin123/video/7707270352010890516"
    assert d["probe_source"] == "tiktok_media_api"
    assert d["preview"]["author"] == "@dungdeptraidouyin123"
    assert d["preview"]["title"]
    assert d["preview"]["thumbnail"].startswith("https://p16-sign-sg.tiktokcdn.com/")


def test_tiktok_rate_limit_fallback_to_embed_v2_and_private_corroboration(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # Case 2: media API rate-limited (-1 Free Api Limit) + oEmbed 403 -> embed/v2 returns valid PUBLIC (NOT locked!)
    def _mock_rl_then_embed_v2(url, **kw):
        if "tikwm.com/api/" in url:
            return _FakeResp(
                200,
                json.dumps({"code": -1, "msg": "Free Api Limit: 1 request/second."}),
                headers={"Content-Type": "application/json"},
            )
        if "vt.tiktok.com/" in url:
            return _FakeResp(
                302, "", headers={"Location": "https://www.tiktok.com/@/video/7707270352010890516"}
            )
        if "tiktok.com/oembed" in url:
            return _FakeResp(403, "Forbidden")
        if "tiktok.com/embed/v2/7707270352010890516" in url:
            return _FakeResp(
                200,
                '<html><body><script>{"videoData":{"id":"7707270352010890516","authorUniqueId":"dungdeptraidouyin123","desc":"Video TikTok embed v2 hợp lệ!","cover":"https://p16-sign.tiktokcdn.com/v2.jpg"}}</script></body></html>',
            )
        return _FakeResp(403, "WAF")

    monkeypatch.setattr(orders_routes.requests, "get", _mock_rl_then_embed_v2)
    r_pub = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://vt.tiktok.com/ZSsWgeWnM/",
            "selected_platform": "tiktok",
            "service_name": "Tăng View Video TikTok",
            "force_refresh": True,
        },
    )
    assert r_pub.status_code == 200
    _assert_no_vendor_leak(r_pub.get_data(as_text=True))
    d_pub = r_pub.get_json()
    assert d_pub["status"] == "PUBLIC"
    assert d_pub["is_public"] is True
    assert d_pub["probe_source"] == "tiktok_embed_v2"
    assert d_pub["object_id"] == "7707270352010890516"

    # Case 3: Locked/deleted video (media API non-rate-limit -1 + oEmbed 404 / embed/v2 unavailable) -> PRIVATE_OR_LOCKED
    ld.clear_link_doctor_cache()

    def _mock_private_video(url, **kw):
        if "tikwm.com/api/" in url:
            return _FakeResp(
                200,
                json.dumps({"code": -1, "msg": "Url parsing is failed! Please check url."}),
                headers={"Content-Type": "application/json"},
            )
        if "tiktok.com/oembed" in url:
            return _FakeResp(404, '{"message":"Not Found"}')
        if "tiktok.com/embed/v2/" in url:
            return _FakeResp(200, "<html><body><div>Video currently unavailable</div></body></html>")
        return _FakeResp(404, "Not Found")

    monkeypatch.setattr(orders_routes.requests, "get", _mock_private_video)
    r_priv = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.tiktok.com/@lockeduser/video/7000000000000000999",
            "selected_platform": "tiktok",
            "service_name": "Tăng Tim Video TikTok",
            "force_refresh": True,
        },
    )
    assert r_priv.status_code == 200
    _assert_no_vendor_leak(r_priv.get_data(as_text=True))
    d_priv = r_priv.get_json()
    assert d_priv["status"] == "PRIVATE_OR_LOCKED"
    assert d_priv["public_status"] == "PRIVATE_OR_LOCKED"
    assert d_priv["is_public"] is False

    # Case 3b: Vietnamese TelegramBot not-found discovery card + non-WAF oEmbed 200 stub (media API timeout) -> PRIVATE_OR_LOCKED
    ld.clear_link_doctor_cache()

    def _mock_vi_tg_not_found(url, **kw):
        ua = str((kw.get("headers") or {}).get("User-Agent") or "")
        if "tikwm.com" in url:
            raise requests.exceptions.Timeout("media api slow")
        if "tiktok.com/oembed" in url:
            return _FakeResp(
                200,
                json.dumps({"version": "1.0", "type": "video", "html": "<iframe></iframe>"}),
                headers={"Content-Type": "application/json"},
            )
        if "TelegramBot" in ua:
            return _FakeResp(
                200,
                '<html><head><meta property="og:title" content="Truy cập TikTok để khám phá video!" />'
                '<meta property="og:image" content="https://lf16-tiktok-common.ibytedtos.com/obj/tiktok-web-common-sg/mtact/static/images/tiktok-logo/poster-square.png" />'
                "</head><body></body></html>",
            )
        return _FakeResp(200, "<html><body>spa shell</body></html>")

    monkeypatch.setattr(orders_routes.requests, "get", _mock_vi_tg_not_found)
    r_vi_nf = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.tiktok.com/@tiktok/video/1111111111111111111",
            "selected_platform": "tiktok",
            "service_name": "Tăng Tim Video TikTok",
            "force_refresh": True,
        },
    )
    assert r_vi_nf.status_code == 200
    _assert_no_vendor_leak(r_vi_nf.get_data(as_text=True))
    d_vi_nf = r_vi_nf.get_json()
    assert d_vi_nf["status"] == "PRIVATE_OR_LOCKED"
    assert d_vi_nf["is_public"] is False
    assert d_vi_nf["probe_source"] == "tiktok_telegram_crawler"


def test_tiktok_vendor_exception_zero_leak_and_profile_user_api(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # Case 4: Exception containing https://www.tikwm.com/... must NEVER leak vendor URL/name
    def _mock_vendor_exc(url, **kw):
        if "tikwm.com" in url:
            raise requests.exceptions.ConnectionError(
                "HTTPSConnectionPool(host='www.tikwm.com', port=443): Max retries exceeded with url: /api/?url=test"
            )
        return _FakeResp(403, "WAF")

    monkeypatch.setattr(orders_routes.requests, "get", _mock_vendor_exc)
    r_ex = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.tiktok.com/@dthcreator/video/7707270352010890516",
            "selected_platform": "tiktok",
            "service_name": "Tăng Tim TikTok",
            "force_refresh": True,
        },
    )
    assert r_ex.status_code == 200
    _assert_no_vendor_leak(r_ex.get_data(as_text=True))
    assert r_ex.get_json()["status"] == "UNVERIFIED"

    # Case 5a: Profile secret=True -> PRIVATE_OR_LOCKED
    ld.clear_link_doctor_cache()

    def _mock_prof_private(url, **kw):
        if "tikwm.com/api/user/info" in url:
            return _FakeResp(
                200,
                json.dumps({"code": 0, "data": {"user": {"uniqueId": "priv_acc", "secret": True}}}),
                headers={"Content-Type": "application/json"},
            )
        return _FakeResp(403, "WAF")

    monkeypatch.setattr(orders_routes.requests, "get", _mock_prof_private)
    r_p1 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.tiktok.com/@priv_acc", "selected_platform": "tiktok", "service_name": "Tăng Follow TikTok"},
    )
    assert r_p1.status_code == 200
    _assert_no_vendor_leak(r_p1.get_data(as_text=True))
    assert r_p1.get_json()["status"] == "PRIVATE_OR_LOCKED"
    assert r_p1.get_json()["is_public"] is False

    # Case 5b: Profile secret=False -> PUBLIC with preview + tiktok_user_api
    ld.clear_link_doctor_cache()

    def _mock_prof_public(url, **kw):
        if "tikwm.com/api/user/info" in url:
            return _FakeResp(
                200,
                json.dumps(
                    {
                        "code": 0,
                        "data": {
                            "user": {
                                "uniqueId": "dth_public",
                                "nickname": "DTH Public",
                                "signature": "Kênh chính chủ",
                                "avatarLarger": "https://p16-sign.tiktokcdn.com/avatar.jpg",
                                "secret": False,
                            }
                        },
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
        return _FakeResp(403, "WAF")

    monkeypatch.setattr(orders_routes.requests, "get", _mock_prof_public)
    r_p2 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.tiktok.com/@dth_public", "selected_platform": "tiktok", "service_name": "Tăng Follow TikTok"},
    )
    assert r_p2.status_code == 200
    _assert_no_vendor_leak(r_p2.get_data(as_text=True))
    d_p2 = r_p2.get_json()
    assert d_p2["status"] == "PUBLIC"
    assert d_p2["probe_source"] == "tiktok_user_api"
    assert d_p2["preview"]["author"] == "@dth_public"

    # Case 5c: Profile code=-1 + 10221/404 -> PRIVATE_OR_LOCKED
    ld.clear_link_doctor_cache()

    def _mock_prof_missing(url, **kw):
        if "tikwm.com/api/user/info" in url:
            return _FakeResp(200, json.dumps({"code": -1, "msg": "user not found"}), headers={"Content-Type": "application/json"})
        return _FakeResp(
            200,
            '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">{"__DEFAULT_SCOPE__":{"webapp.user-detail":{"statusCode":10221}}}</script>',
        )

    monkeypatch.setattr(orders_routes.requests, "get", _mock_prof_missing)
    r_p3 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.tiktok.com/@missing_acc_999", "selected_platform": "tiktok", "service_name": "Tăng Follow TikTok"},
    )
    assert r_p3.status_code == 200
    _assert_no_vendor_leak(r_p3.get_data(as_text=True))
    assert r_p3.get_json()["status"] == "PRIVATE_OR_LOCKED"


# ==============================================================================
# 2. THREADS, INSTAGRAM, TWITTER/X, YOUTUBE AWS WAF BYPASS
# ==============================================================================
def test_threads_instagram_twitter_youtube_aws_waf_bypass(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # --- Threads /embed PUBLIC vs Post unavailable PRIVATE_OR_LOCKED ---
    def _threads_embed_ok(url, **kw):
        if url.endswith("/embed"):
            return _FakeResp(
                200,
                '<html><body><span class="HeaderUsername">zuck</span>'
                '<div class="BodyTextContainer">Threads embed public post content!</div></body></html>',
            )
        return _FakeResp(403, "WAF")

    monkeypatch.setattr(orders_routes.requests, "get", _threads_embed_ok)
    r_th1 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.threads.com/@zuck/post/C8EmbedOk", "selected_platform": "threads", "service_name": "Tăng Like Threads"},
    )
    assert r_th1.status_code == 200
    assert r_th1.get_json()["status"] == "PUBLIC"
    assert r_th1.get_json()["probe_source"] == "threads_embed"

    ld.clear_link_doctor_cache()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(200, "<html><body>Post unavailable</body></html>") if url.endswith("/embed") else _FakeResp(403, "WAF"),
    )
    r_th2 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.threads.net/@priv/post/C8Gone", "selected_platform": "threads", "service_name": "Tăng Like Threads"},
    )
    assert r_th2.status_code == 200
    assert r_th2.get_json()["status"] == "PRIVATE_OR_LOCKED"

    # --- Instagram access restriction is unverified; never attempt a crawler bypass. ---
    ld.clear_link_doctor_cache()

    ig_user_agents = []
    def _ig_tg_crawler_ok(url, **kw):
        ua = str((kw.get("headers") or {}).get("User-Agent") or "")
        ig_user_agents.append(ua)
        if "TelegramBot" in ua:
            return _FakeResp(
                200,
                '<html><head><meta property="og:title" content="DTH Shop (@dth_ig) • Instagram" />'
                '<meta property="og:description" content="Ảnh đẹp công khai!" />'
                '<meta property="og:image" content="https://scontent.cdninstagram.com/v/p1.jpg" /></head><body></body></html>',
            )
        return _FakeResp(403, "WAF")

    monkeypatch.setattr(orders_routes.requests, "get", _ig_tg_crawler_ok)
    r_ig1 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.instagram.com/p/C9TgBypass/", "selected_platform": "instagram", "service_name": "Tăng Tim Instagram"},
    )
    assert r_ig1.status_code == 200
    assert r_ig1.get_json()["status"] == "UNVERIFIED"
    assert ig_user_agents and not any("TelegramBot" in ua for ua in ig_user_agents)

    ld.clear_link_doctor_cache()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(200, '<div class="EmbedIsBroken">The link you followed may be broken</div>')
        if "/embed/captioned/" in url
        else _FakeResp(403, "WAF"),
    )
    r_ig2 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.instagram.com/p/C9Broken/", "selected_platform": "instagram", "service_name": "Tăng Tim Instagram"},
    )
    assert r_ig2.status_code == 200
    assert r_ig2.get_json()["status"] == "UNVERIFIED"

    # --- Twitter / X: oEmbed 500 -> fxtwitter 200 PUBLIC (zero vendor leak!) + 404/protected + profile ---
    ld.clear_link_doctor_cache()

    def _x_fx_public(url, **kw):
        if "publish.twitter.com" in url:
            return _FakeResp(500, "Upstream error")
        if "api.fxtwitter.com/status/1800000000000000777" in url:
            return _FakeResp(
                200,
                json.dumps(
                    {
                        "code": 200,
                        "tweet": {
                            "text": "Hello from public X post!",
                            "author": {"name": "DTH X", "screen_name": "dth_x", "protected": False, "avatar_url": "https://pbs.twimg.com/a.jpg"},
                        },
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
        return _FakeResp(500, "err")

    monkeypatch.setattr(orders_routes.requests, "get", _x_fx_public)
    r_x1 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://x.com/dth_x/status/1800000000000000777", "selected_platform": "twitter", "service_name": "Tăng Like X"},
    )
    assert r_x1.status_code == 200
    _assert_no_vendor_leak(r_x1.get_data(as_text=True))
    d_x1 = r_x1.get_json()
    assert d_x1["status"] == "PUBLIC"
    assert d_x1["detected_platform"] == "twitter"
    assert d_x1["probe_source"] == "twitter_fx_api"

    # X protected -> PRIVATE_OR_LOCKED
    ld.clear_link_doctor_cache()

    def _x_fx_protected(url, **kw):
        if "publish.twitter.com" in url:
            return _FakeResp(500, "err")
        if "api.fxtwitter.com/status/" in url:
            return _FakeResp(
                200,
                json.dumps({"code": 200, "tweet": {"text": "Hidden", "author": {"screen_name": "lock_x", "protected": True}}}),
                headers={"Content-Type": "application/json"},
            )
        return _FakeResp(404, "Not found")

    monkeypatch.setattr(orders_routes.requests, "get", _x_fx_protected)
    r_x2 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://x.com/lock_x/status/1800000000000000888", "selected_platform": "twitter", "service_name": "Tăng Like X"},
    )
    assert r_x2.status_code == 200
    _assert_no_vendor_leak(r_x2.get_data(as_text=True))
    assert r_x2.get_json()["status"] == "PRIVATE_OR_LOCKED"

    # X profile via api.fxtwitter.com/<user>
    ld.clear_link_doctor_cache()

    def _x_fx_profile(url, **kw):
        if "publish.twitter.com" in url:
            return _FakeResp(429, "Rate limit")
        if "api.fxtwitter.com/dth_x" in url:
            return _FakeResp(
                200,
                json.dumps({"code": 200, "user": {"name": "DTH X", "screen_name": "dth_x", "description": "Official X", "protected": False}}),
                headers={"Content-Type": "application/json"},
            )
        return _FakeResp(404, "Not found")

    monkeypatch.setattr(orders_routes.requests, "get", _x_fx_profile)
    r_x3 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://x.com/dth_x", "selected_platform": "twitter", "service_name": "Tăng Follow X"},
    )
    assert r_x3.status_code == 200
    _assert_no_vendor_leak(r_x3.get_data(as_text=True))
    assert r_x3.get_json()["status"] == "PUBLIC"
    assert r_x3.get_json()["probe_source"] == "twitter_fx_api"

    # --- YouTube: youtube.com/oembed 403/429 -> noembed 200 PUBLIC (zero vendor leak!) vs 401/404 PRIVATE_OR_LOCKED ---
    for yt_block_code in (403, 429):
        ld.clear_link_doctor_cache()

        def _yt_noembed_ok(url, _bc=yt_block_code, **kw):
            if "youtube.com/oembed" in url:
                return _FakeResp(_bc, "AWS Challenge")
            if "noembed.com/embed" in url:
                return _FakeResp(
                    200,
                    json.dumps(
                        {
                            "title": "Public YouTube Via Fallback",
                            "author_name": "Rick Astley",
                            "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                        }
                    ),
                    headers={"Content-Type": "application/json"},
                )
            return _FakeResp(500, "err")

        monkeypatch.setattr(orders_routes.requests, "get", _yt_noembed_ok)
        r_yt1 = client.post(
            "/api/smm/link-doctor",
            json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "selected_platform": "youtube", "service_name": "Tăng View YouTube"},
        )
        assert r_yt1.status_code == 200
        _assert_no_vendor_leak(r_yt1.get_data(as_text=True))
        d_yt1 = r_yt1.get_json()
        assert d_yt1["status"] == "PUBLIC"
        assert d_yt1["probe_source"] == "youtube_oembed_fallback"

    for yt_priv_code in (401, 404):
        ld.clear_link_doctor_cache()
        monkeypatch.setattr(
            orders_routes.requests,
            "get",
            lambda url, _pc=yt_priv_code, **kw: _FakeResp(_pc, "Private/Not Found")
            if "youtube.com/oembed" in url
            else _FakeResp(200, json.dumps({"error": "404 Not Found"})),
        )
        r_yt2 = client.post(
            "/api/smm/link-doctor",
            json={"url": "https://www.youtube.com/watch?v=00000000000", "selected_platform": "youtube", "service_name": "Tăng View YouTube"},
        )
        assert r_yt2.status_code == 200
        _assert_no_vendor_leak(r_yt2.get_data(as_text=True))
        assert r_yt2.get_json()["status"] == "PRIVATE_OR_LOCKED"


# ==============================================================================
# 3. ANTI-SSRF INTERNAL API BOUNDARY & VERCEL SIN1 CONFIG CHECK
# ==============================================================================
def test_anti_ssrf_internal_probe_domains_rejected_and_vercel_sin1_config(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # Direct user input to internal probe API domains MUST be rejected with HTTP 400 INVALID
    for forbidden_url in (
        "https://www.tikwm.com/api/?url=https://vt.tiktok.com/ZSsWgeWnM/",
        "https://tikwm.com/api/user/info?unique_id=tiktok",
        "https://api.fxtwitter.com/status/1800000000000000123",
        "https://noembed.com/embed?url=https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    ):
        ok_allowed, _ = ld.is_allowed_social_url(forbidden_url)
        assert ok_allowed is False, f"is_allowed_social_url must reject internal host: {forbidden_url}"

        r = client.post(
            "/api/smm/link-doctor",
            json={"url": forbidden_url, "selected_platform": "tiktok"},
        )
        assert r.status_code == 400, (forbidden_url, r.status_code, r.get_data(as_text=True))
        d = r.get_json()
        assert d["ok"] is False
        assert d["status"] == "INVALID"

    # Verify gop3web/vercel.json is valid JSON and configured with regions: ["sin1"]
    vercel_path = Path(app_mod.__file__).resolve().parent / "vercel.json"
    cfg = json.loads(vercel_path.read_text(encoding="utf-8"))
    assert isinstance(cfg.get("regions"), list)
    assert "sin1" in cfg["regions"]
    assert cfg["regions"] == ["sin1"]
