import json
import socket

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
def _reset_ld_cache():
    ld.clear_link_doctor_cache()
    yield
    ld.clear_link_doctor_cache()


# ==============================================================================
# 1. YOUTUBE (watch, youtu.be, shorts, live, music, @handle, channel/UC...)
# ==============================================================================
def test_platform_1_youtube_all_variants(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    video_urls = [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ?si=track123", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/AbCdEf12345", "AbCdEf12345"),
        ("https://www.youtube.com/live/XyZ98765432", "XyZ98765432"),
        ("https://music.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ]
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(
            200,
            json.dumps(
                {
                    "title": "Never Gonna Give You Up",
                    "author_name": "Rick Astley",
                    "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                }
            ),
            headers={"Content-Type": "application/json"},
        ),
    )
    for url, expected_id in video_urls:
        ld.clear_link_doctor_cache()
        r = client.post(
            "/api/smm/link-doctor",
            json={"url": url, "selected_platform": "youtube", "service_name": "Tăng View Video YouTube"},
        )
        assert r.status_code == 200, url
        d = r.get_json()
        assert d["status"] == "PUBLIC", (url, d)
        assert d["detected_platform"] == "youtube"
        assert d["link_kind"] == "video"
        assert d["extracted_id"] == expected_id
        assert d["preview"]["author"] == "Rick Astley"

    # Video 401 / 403 / 404 -> PRIVATE_OR_LOCKED
    for code in (401, 403, 404):
        ld.clear_link_doctor_cache()
        monkeypatch.setattr(orders_routes.requests, "get", lambda url, _c=code, **kw: _FakeResp(_c, "Denied"))
        r_p = client.post(
            "/api/smm/link-doctor",
            json={
                "url": "https://www.youtube.com/watch?v=PrivateVid1",
                "selected_platform": "youtube",
                "service_name": "Tăng View YouTube",
            },
        )
        assert r_p.status_code == 200
        assert r_p.get_json()["status"] == "PRIVATE_OR_LOCKED"

    # Video timeout -> UNVERIFIED
    ld.clear_link_doctor_cache()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda *a, **kw: (_ for _ in ()).throw(requests.exceptions.Timeout("YT slow")),
    )
    r_to = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://youtu.be/TimeoutVid1",
            "selected_platform": "youtube",
            "service_name": "Tăng View YouTube",
        },
    )
    assert r_to.status_code == 200
    assert r_to.get_json()["status"] == "UNVERIFIED"
    assert r_to.get_json()["degraded"] is True

    # Channel /@handle & /channel/UC... -> PUBLIC with yt3.googleusercontent.com vs 404 PRIVATE_OR_LOCKED
    for ch_url in ("https://www.youtube.com/@DTHOfficial", "https://www.youtube.com/channel/UC1234567890abcdef"):
        ld.clear_link_doctor_cache()
        monkeypatch.setattr(
            orders_routes.requests,
            "get",
            lambda url, **kw: _FakeResp(
                200,
                '<html><head><meta property="og:title" content="DTH Official Channel" />'
                '<meta property="og:image" content="https://yt3.googleusercontent.com/avatar123=s900" /></head><body>ok</body></html>',
            ),
        )
        r_ch = client.post(
            "/api/smm/link-doctor",
            json={"url": ch_url, "selected_platform": "youtube", "service_name": "Tăng Sub Kênh YouTube"},
        )
        assert r_ch.status_code == 200
        d_ch = r_ch.get_json()
        assert d_ch["status"] == "PUBLIC"
        assert d_ch["link_kind"] == "profile"
        assert d_ch["preview"]["title"] == "DTH Official Channel"

    ld.clear_link_doctor_cache()
    monkeypatch.setattr(orders_routes.requests, "get", lambda url, **kw: _FakeResp(404, "Not Found"))
    r_ch404 = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.youtube.com/@DoesNotExist999",
            "selected_platform": "youtube",
            "service_name": "Tăng Sub Kênh YouTube",
        },
    )
    assert r_ch404.status_code == 200
    assert r_ch404.get_json()["status"] == "PRIVATE_OR_LOCKED"


# ==============================================================================
# 2. TIKTOK (shortlinks, oEmbed, rehydration 10222/10216/10204, profile)
# ==============================================================================
def test_platform_2_tiktok_all_variants(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # Shortlinks vm/vt.tiktok.com & /t/ hop-by-hop -> canonical video + oEmbed 200 PUBLIC
    canon_vid = "https://www.tiktok.com/@dthcreator/video/7345678901234567890"
    for short_u in (
        "https://vm.tiktok.com/ZM8abc123/",
        "https://vt.tiktok.com/ZSYdef456/",
        "https://www.tiktok.com/t/ZTRghi789/",
    ):
        ld.clear_link_doctor_cache()

        def _tt_short(url, **kw):
            if "oembed" in url:
                return _FakeResp(
                    200,
                    json.dumps(
                        {
                            "type": "video",
                            "author_name": "DTH Creator",
                            "title": "Clip Triệu View",
                            "thumbnail_url": "https://p16-sign.tiktokcdn.com/thumb.jpg",
                        }
                    ),
                    headers={"Content-Type": "application/json"},
                )
            if any(h in url for h in ("vm.tiktok.com", "vt.tiktok.com", "/t/")):
                return _FakeResp(302, "", headers={"Location": canon_vid})
            return _FakeResp(200, "<html></html>")

        monkeypatch.setattr(orders_routes.requests, "get", _tt_short)
        r = client.post(
            "/api/smm/link-doctor",
            json={"url": short_u, "selected_platform": "tiktok", "service_name": "Tăng Tim Video TikTok"},
        )
        assert r.status_code == 200, short_u
        d = r.get_json()
        assert d["status"] == "PUBLIC", (short_u, d)
        assert d["canonical_url"] == canon_vid
        assert d["extracted_id"] == "7345678901234567890"

    # oEmbed 404 + __UNIVERSAL_DATA_FOR_REHYDRATION__ statusCode 10222 / 10216 / 10204 -> specific PRIVATE_OR_LOCKED
    for sc_code, expected_hint in [
        (10222, "10222"),
        (10216, "10216"),
        (10204, "10204"),
    ]:
        ld.clear_link_doctor_cache()

        def _tt_rehyd(url, _sc=sc_code, **kw):
            if "oembed" in url:
                return _FakeResp(404, '{"message":"Not Found"}')
            payload = {"__DEFAULT_SCOPE__": {"webapp.video-detail": {"statusCode": _sc}}}
            return _FakeResp(
                200,
                f'<html><body><script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">{json.dumps(payload)}</script></body></html>',
            )

        monkeypatch.setattr(orders_routes.requests, "get", _tt_rehyd)
        r_r = client.post(
            "/api/smm/link-doctor",
            json={"url": canon_vid, "selected_platform": "tiktok", "service_name": "Tăng Tim Video TikTok"},
        )
        assert r_r.status_code == 200
        d_r = r_r.get_json()
        assert d_r["status"] == "PRIVATE_OR_LOCKED"
        assert d_r["probe_source"] == "tiktok_rehydration"
        assert expected_hint in d_r["message"]

    # Profile privateAccount:true, statusCode 10221, privateAccount:false, WAF opaque -> UNVERIFIED
    prof_u = "https://www.tiktok.com/@dthcreator"
    for case_name, html_doc, expected_st in [
        (
            "private_true",
            '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">{"__DEFAULT_SCOPE__":{"webapp.user-detail":{"userInfo":{"user":{"uniqueId":"dthcreator","privateAccount":true}}}}}</script>',
            "PRIVATE_OR_LOCKED",
        ),
        (
            "not_found_10221",
            '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">{"__DEFAULT_SCOPE__":{"webapp.user-detail":{"statusCode":10221}}}</script>',
            "PRIVATE_OR_LOCKED",
        ),
        (
            "public_false",
            '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">{"__DEFAULT_SCOPE__":{"webapp.user-detail":{"userInfo":{"user":{"uniqueId":"dthcreator","nickname":"DTH","privateAccount":false}}}}}</script>',
            "PUBLIC",
        ),
        ("waf_opaque", "<html><body>Please verify captcha</body></html>", "UNVERIFIED"),
    ]:
        ld.clear_link_doctor_cache()
        monkeypatch.setattr(orders_routes.requests, "get", lambda url, _h=html_doc, **kw: _FakeResp(200, _h))
        r_p = client.post(
            "/api/smm/link-doctor",
            json={"url": prof_u, "selected_platform": "tiktok", "service_name": "Tăng Follow TikTok"},
        )
        assert r_p.status_code == 200, case_name
        assert r_p.get_json()["status"] == expected_st, (case_name, r_p.get_json())


# ==============================================================================
# 3. FACEBOOK (facebook.com, fb.watch, fb.com, login unwrap, OG priority, plugins)
# ==============================================================================
def test_platform_3_facebook_all_variants(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # fb.com + Positive OG Priority -> 1 call, 0 plugins
    calls = []

    def _fb_og(url, **kw):
        calls.append(url)
        assert kw.get("cookies") == {}
        return _FakeResp(
            200,
            '<html><head><meta property="og:title" content="DTH Shop" />'
            '<meta property="og:description" content="Khuyến mãi dịch vụ tự động 24/7" /></head><body>ok</body></html>',
        )

    monkeypatch.setattr(orders_routes.requests, "get", _fb_og)
    r1 = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://fb.com/100049886283791/posts/pfbid0FbComTest/?fbclid=123",
            "selected_platform": "facebook",
            "service_name": "Tăng Like Bài Viết Facebook",
        },
    )
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["status"] == "PUBLIC"
    assert len(calls) == 1

    # fb.watch -> /login.php?next=... -> video.php embeds -> PUBLIC
    ld.clear_link_doctor_cache()

    def _fb_watch_login(url, **kw):
        if "fb.watch/Demo1" in url:
            return _FakeResp(
                302,
                "",
                headers={
                    "Location": "https://www.facebook.com/login.php?next=https%3A%2F%2Fwww.facebook.com%2Fwatch%2F%3Fv%3D4651961468420355"
                },
            )
        if "plugins/video.php" in url:
            return _FakeResp(200, '<html><body><div class="fb_video">Public Facebook Video Content Here</div></body></html>')
        if "plugins/post.php" in url:
            return _FakeResp(200, '<html><body><div class="_1q3v">no longer available</div></body></html>')
        return _FakeResp(200, "<html><body>Facebook</body></html>")

    monkeypatch.setattr(orders_routes.requests, "get", _fb_watch_login)
    r2 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://fb.watch/Demo1/?", "selected_platform": "facebook", "service_name": "Tăng View Video Facebook"},
    )
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2["status"] == "PUBLIC"
    assert d2["extracted_id"] == "4651961468420355"

    # AWS pure login wall across all probes -> UNVERIFIED
    ld.clear_link_doctor_cache()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(
            302,
            "",
            headers={"Location": "https://www.facebook.com/login/?next=https%3A%2F%2Fwww.facebook.com%2Fwatch%2F%3Fv%3D4651961468420355"},
        ),
    )
    r3 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://fb.watch/DemoLogin/?", "selected_platform": "facebook", "service_name": "Tăng View Video Facebook"},
    )
    assert r3.status_code == 200
    assert r3.get_json()["status"] == "UNVERIFIED"


# ==============================================================================
# 4. THREADS (BOTH threads.net AND threads.com)
# ==============================================================================
def test_platform_4_threads_net_and_com(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # Post & Profile PUBLIC across both domains
    for u, svc, expected_kind in [
        ("https://www.threads.net/@zuck/post/C8TestPost1", "Tăng Like Bài Viết Threads", "post"),
        ("https://www.threads.com/@zuck/post/C8TestPost2", "Tăng Like Bài Viết Threads", "post"),
        ("https://www.threads.net/@zuck", "Tăng Follow Threads", "profile"),
        ("https://www.threads.com/@zuck", "Tăng Follow Threads", "profile"),
    ]:
        ld.clear_link_doctor_cache()
        monkeypatch.setattr(
            orders_routes.requests,
            "get",
            lambda url, **kw: _FakeResp(
                200,
                '<html><head><meta property="og:title" content="Mark Zuckerberg (@zuck) on Threads" />'
                '<meta property="og:description" content="Building the future of social media." /></head><body>ok</body></html>',
            ),
        )
        r = client.post("/api/smm/link-doctor", json={"url": u, "selected_platform": "threads", "service_name": svc})
        assert r.status_code == 200, u
        d = r.get_json()
        assert d["status"] == "PUBLIC", (u, d)
        assert d["detected_platform"] == "threads"
        assert d["link_kind"] == expected_kind
        assert d["preview"]["author"] == "@zuck"

    # Private / Unavailable markers + 404 -> PRIVATE_OR_LOCKED
    for resp_obj in (
        _FakeResp(200, '<html><body><script>{"is_private":true}</script></body></html>'),
        _FakeResp(200, "<html><body>This profile is private</body></html>"),
        _FakeResp(200, "<html><body>Trang cá nhân này ở chế độ riêng tư</body></html>"),
        _FakeResp(404, "Not Found"),
    ):
        ld.clear_link_doctor_cache()
        monkeypatch.setattr(orders_routes.requests, "get", lambda url, _r=resp_obj, **kw: _r)
        r_p = client.post(
            "/api/smm/link-doctor",
            json={"url": "https://www.threads.com/@private_user", "selected_platform": "threads", "service_name": "Tăng Follow Threads"},
        )
        assert r_p.status_code == 200
        assert r_p.get_json()["status"] == "PRIVATE_OR_LOCKED"

    # Login wall -> UNVERIFIED
    ld.clear_link_doctor_cache()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(302, "", headers={"Location": "https://www.threads.com/login"}),
    )
    r_u = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.threads.com/@zuck/post/C8LoginWall", "selected_platform": "threads", "service_name": "Tăng Like Threads"},
    )
    assert r_u.status_code == 200
    assert r_u.get_json()["status"] == "UNVERIFIED"


# ==============================================================================
# 5. INSTAGRAM (instagram.com, instagr.am, embed/captioned, profile, story)
# ==============================================================================
def test_platform_5_instagram_embed_profile_and_story(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # Post / Reel embed PUBLIC (via instagr.am short domain too!)
    for u, svc, expected_kind in [
        ("https://www.instagram.com/p/C9PublicCode1/", "Tăng Tim Bài Viết Instagram", "post"),
        ("https://instagr.am/reel/C9PublicReel1/", "Tăng View Reels Instagram", "video"),
    ]:
        ld.clear_link_doctor_cache()

        def _ig_embed_ok(url, **kw):
            return _FakeResp(
                200,
                '<html><head>'
                f'<meta property="og:url" content="{url}"/>'
                '<meta property="og:title" content="DTH Official on Instagram"/>'
                '<meta property="og:description" content="Ảnh check-in cùng DTH"/>'
                '<meta property="og:image" content="https://scontent.cdninstagram.com/v/photo.jpg"/>'
                '</head></html>',
            )

        monkeypatch.setattr(orders_routes.requests, "get", _ig_embed_ok)
        r = client.post("/api/smm/link-doctor", json={"url": u, "selected_platform": "instagram", "service_name": svc})
        assert r.status_code == 200
        d = r.get_json()
        assert d["status"] == "PUBLIC", (u, d)
        assert d["detected_platform"] == "instagram"
        assert d["link_kind"] == expected_kind
        assert d["probe_source"] == "ig_content_public_metadata"

    # Broken/unavailable content does not prove a private account
    ld.clear_link_doctor_cache()

    def _ig_embed_broken(url, **kw):
        if "/embed/captioned/" in url:
            return _FakeResp(200, '<html><body><div class="EmbedIsBroken">The link you followed may be broken</div></body></html>')
        return _FakeResp(200, "<html><head><title>Instagram</title></head><body></body></html>")

    monkeypatch.setattr(orders_routes.requests, "get", _ig_embed_broken)
    r_br = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.instagram.com/p/C9BrokenPost/", "selected_platform": "instagram", "service_name": "Tăng Tim Instagram"},
    )
    assert r_br.status_code == 200
    assert r_br.get_json()["status"] == "UNVERIFIED"

    # Profile: is_private:true -> PRIVATE_OR_LOCKED; Followers OG -> PUBLIC; /accounts/login/ -> UNVERIFIED
    ig_prof = "https://www.instagram.com/dth_shop/"
    for case_name, resp_obj, expected_st in [
        ("private", _FakeResp(200, '<html><body>{"is_private":true}</body></html>'), "PRIVATE_OR_LOCKED"),
        (
            "public_followers",
            _FakeResp(
                200,
                '<html><head><meta property="og:title" content="DTH Shop (@dth_shop)" />'
                '<meta property="og:description" content="12K Followers, 50 Following, 120 Posts - See Instagram photos" /></head><body></body></html>',
            ),
            "PUBLIC",
        ),
        ("login_wall", _FakeResp(302, "", headers={"Location": "https://www.instagram.com/accounts/login/"}), "UNVERIFIED"),
    ]:
        ld.clear_link_doctor_cache()
        monkeypatch.setattr(orders_routes.requests, "get", lambda url, _r=resp_obj, **kw: _r)
        r_p = client.post(
            "/api/smm/link-doctor",
            json={"url": ig_prof, "selected_platform": "instagram", "service_name": "Tăng Follow Instagram"},
        )
        assert r_p.status_code == 200, case_name
        assert r_p.get_json()["status"] == expected_st, (case_name, r_p.get_json())

    # Story classification -> link_kind == "story"
    ld.clear_link_doctor_cache()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(302, "", headers={"Location": "https://www.instagram.com/accounts/login/"}),
    )
    r_st = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.instagram.com/stories/dth_shop/3456789012345678901/",
            "selected_platform": "instagram",
            "service_name": "Tăng View Story Instagram",
        },
    )
    assert r_st.status_code == 200
    assert r_st.get_json()["link_kind"] == "story"


# ==============================================================================
# 6. TWITTER / X (oEmbed, syndication fallback, x <-> twitter alias)
# ==============================================================================
def test_platform_6_twitter_x_oembed_syndication_and_alias(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # Alias normalization: x <-> twitter across x.com / twitter.com / mobile.twitter.com
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(
            200,
            json.dumps({"author_name": "Elon Musk", "html": "<blockquote><p>Hello X world!</p></blockquote>"}),
            headers={"Content-Type": "application/json"},
        ),
    )
    for u, sel_plat in [
        ("https://x.com/elonmusk/status/1800000000000000001", "twitter"),
        ("https://twitter.com/elonmusk/status/1800000000000000002", "x"),
        ("https://mobile.twitter.com/elonmusk/status/1800000000000000003", "twitter"),
    ]:
        ld.clear_link_doctor_cache()
        r = client.post("/api/smm/link-doctor", json={"url": u, "selected_platform": sel_plat, "service_name": "Tăng Like X"})
        assert r.status_code == 200
        d = r.get_json()
        assert d["status"] == "PUBLIC", (u, d)
        assert d["detected_platform"] == "twitter"
        assert d["preview"]["author"] == "Elon Musk"

    # oEmbed 403 / 404 -> PRIVATE_OR_LOCKED
    for code in (403, 404):
        ld.clear_link_doctor_cache()
        monkeypatch.setattr(orders_routes.requests, "get", lambda url, _c=code, **kw: _FakeResp(_c, "Forbidden"))
        r_p = client.post(
            "/api/smm/link-doctor",
            json={"url": "https://x.com/locked/status/1800000000000000009", "selected_platform": "twitter", "service_name": "Tăng Like X"},
        )
        assert r_p.status_code == 200
        assert r_p.get_json()["status"] == "PRIVATE_OR_LOCKED"

    # Syndication fallback: 200 PUBLIC, TweetTombstone / protected -> PRIVATE_OR_LOCKED, 429 -> UNVERIFIED
    tweet_u = "https://x.com/user/status/1800000000000000111"
    for case_name, syn_resp, expected_st in [
        (
            "syn_public",
            _FakeResp(200, json.dumps({"text": "Public tweet via syndication", "user": {"name": "DTH X"}})),
            "PUBLIC",
        ),
        (
            "syn_tombstone",
            _FakeResp(200, json.dumps({"__typename": "TweetTombstone", "tombstone": {"text": "Protected"}})),
            "PRIVATE_OR_LOCKED",
        ),
        (
            "syn_protected",
            _FakeResp(200, json.dumps({"text": "Hidden", "user": {"name": "Lock", "protected": True}})),
            "PRIVATE_OR_LOCKED",
        ),
        ("syn_429", _FakeResp(429, "Too Many Requests"), "UNVERIFIED"),
    ]:
        ld.clear_link_doctor_cache()

        def _x_fallback(url, _sr=syn_resp, **kw):
            if "publish.twitter.com" in url:
                return _FakeResp(429, "Rate limited")
            return _sr

        monkeypatch.setattr(orders_routes.requests, "get", _x_fallback)
        r_s = client.post(
            "/api/smm/link-doctor",
            json={"url": tweet_u, "selected_platform": "x", "service_name": "Tăng Like X"},
        )
        assert r_s.status_code == 200, case_name
        assert r_s.get_json()["status"] == expected_st, (case_name, r_s.get_json())

    # Profile oEmbed 200 / 404 / 429
    for code, body, expected_st in [
        (200, json.dumps({"author_name": "DTH Profile", "html": "<a>Tweets</a>"}), "PUBLIC"),
        (404, "Not Found", "PRIVATE_OR_LOCKED"),
        (429, "Too Many Requests", "UNVERIFIED"),
    ]:
        ld.clear_link_doctor_cache()
        monkeypatch.setattr(orders_routes.requests, "get", lambda url, _c=code, _b=body, **kw: _FakeResp(_c, _b))
        r_pr = client.post(
            "/api/smm/link-doctor",
            json={"url": "https://x.com/dth_official", "selected_platform": "twitter", "service_name": "Tăng Follow X"},
        )
        assert r_pr.status_code == 200
        assert r_pr.get_json()["status"] == expected_st


# ==============================================================================
# 7. TELEGRAM (t.me/+..., joinchat, public channel, ?embed=1 post)
# ==============================================================================
def test_platform_7_telegram_private_invite_channel_and_post(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # Private invite links -> zero network calls, link_kind=="private_invite", PRIVATE_OR_LOCKED + exact notice
    net_calls = []
    monkeypatch.setattr(orders_routes.requests, "get", lambda url, **kw: (net_calls.append(url), _FakeResp(200, ""))[1])
    for inv_u in ("https://t.me/+AbCdEfGhIjK", "https://telegram.me/joinchat/AAAAAE_test123", "https://telegram.dog/+XyZ987"):
        ld.clear_link_doctor_cache()
        r = client.post(
            "/api/smm/link-doctor",
            json={"url": inv_u, "selected_platform": "telegram", "service_name": "Tăng Member Kênh Telegram"},
        )
        assert r.status_code == 200
        d = r.get_json()
        assert d["status"] == "PRIVATE_OR_LOCKED"
        assert d["link_kind"] == "private_invite"
        assert "t.me/tenkenh" in d["message"]
        assert len(net_calls) == 0

    # Public channel -> PUBLIC vs missing tgme_page_extra -> PRIVATE_OR_LOCKED
    ld.clear_link_doctor_cache()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(
            200,
            '<div class="tgme_page_wrap"><div class="tgme_page_title">Telegram News</div>'
            '<div class="tgme_page_extra">9 000 000 subscribers</div></div>',
        ),
    )
    r_ch = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://t.me/telegram", "selected_platform": "telegram", "service_name": "Tăng Member Kênh Telegram"},
    )
    assert r_ch.status_code == 200
    d_ch = r_ch.get_json()
    assert d_ch["status"] == "PUBLIC"
    assert "Telegram News" in d_ch["preview"]["title"]

    ld.clear_link_doctor_cache()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(200, '<div class="tgme_page_wrap"><div class="tgme_page_title">If you have Telegram...</div></div>'),
    )
    r_no = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://t.me/nonexistent_chan_999", "selected_platform": "telegram", "service_name": "Tăng Member Telegram"},
    )
    assert r_no.status_code == 200
    assert r_no.get_json()["status"] == "PRIVATE_OR_LOCKED"

    # Public post ?embed=1 -> PUBLIC vs "Post not found" -> PRIVATE_OR_LOCKED
    ld.clear_link_doctor_cache()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(
            200,
            '<div class="tgme_widget_message"><a class="tgme_widget_message_owner_name">Telegram News</a>'
            '<div class="tgme_widget_message_text">Big update released today!</div></div>',
        ),
    )
    r_post = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://t.me/telegram/250", "selected_platform": "telegram", "service_name": "Tăng View Bài Viết Telegram"},
    )
    assert r_post.status_code == 200
    assert r_post.get_json()["status"] == "PUBLIC"

    ld.clear_link_doctor_cache()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(200, '<div class="tgme_widget_message_error">Post not found</div>'),
    )
    r_pnf = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://t.me/telegram/9999999", "selected_platform": "telegram", "service_name": "Tăng View Bài Viết Telegram"},
    )
    assert r_pnf.status_code == 200
    assert r_pnf.get_json()["status"] == "PRIVATE_OR_LOCKED"


# ==============================================================================
# 8. SHOPEE (shopee.vn, vn.shp.ee, shp.ee, s.shopee.vn, WAF/CAPTCHA -> UNVERIFIED)
# ==============================================================================
def test_platform_8_shopee_shortlinks_product_profile_and_waf_unverified(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()
    canon_prod = "https://shopee.vn/Tai-nghe-Bluetooth-Pro-i.123456.78901234"

    # Shortlink hop-by-hop resolve + non-generic og:title -> PUBLIC (product)
    for short_u in ("https://vn.shp.ee/AbCdEf1", "https://shp.ee/XyZ1234", "https://s.shopee.vn/9fGhIjK"):
        ld.clear_link_doctor_cache()

        def _sp_resolve(url, **kw):
            if any(h in url for h in ("vn.shp.ee", "shp.ee", "s.shopee.vn")):
                return _FakeResp(302, "", headers={"Location": canon_prod})
            return _FakeResp(
                200,
                '<html><head><meta property="og:title" content="Tai nghe Bluetooth Pro Chính Hãng" /></head><body>ok</body></html>',
            )

        monkeypatch.setattr(orders_routes.requests, "get", _sp_resolve)
        r = client.post(
            "/api/smm/link-doctor",
            json={"url": short_u, "selected_platform": "shopee", "service_name": "Tăng Tim Sản Phẩm Shopee"},
        )
        assert r.status_code == 200, short_u
        d = r.get_json()
        assert d["status"] == "PUBLIC", (short_u, d)
        assert d["detected_platform"] == "shopee"
        assert d["link_kind"] == "post"
        assert d["canonical_url"] == canon_prod

    # Shop profile + 403 / CAPTCHA -> ALWAYS UNVERIFIED (NEVER falsely PRIVATE_OR_LOCKED!)
    for resp_obj, url_in, svc_in, exp_kind in [
        (_FakeResp(403, "Access Denied"), canon_prod, "Tăng Tim Sản Phẩm Shopee", "post"),
        (_FakeResp(200, "<html><body>verify/captcha Are you a robot</body></html>"), "https://shopee.vn/dth_official_store", "Tăng Follow Shop Shopee", "profile"),
    ]:
        ld.clear_link_doctor_cache()
        monkeypatch.setattr(orders_routes.requests, "get", lambda url, _r=resp_obj, **kw: _r)
        r_u = client.post(
            "/api/smm/link-doctor",
            json={"url": url_in, "selected_platform": "shopee", "service_name": svc_in},
        )
        assert r_u.status_code == 200
        d_u = r_u.get_json()
        assert d_u["status"] == "UNVERIFIED", d_u
        assert d_u["detected_platform"] == "shopee"
        assert d_u["link_kind"] == exp_kind


# ==============================================================================
# 9. CROSS-PLATFORM MISMATCH, GOAL MISMATCH, SSRF INITIAL & REDIRECTS, CACHE
# ==============================================================================
def test_cross_platform_mismatch_goal_mismatch_ssrf_and_cache_force_refresh(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # Cross-platform MISMATCH -> 0 outbound HTTP calls
    net_calls = []
    monkeypatch.setattr(orders_routes.requests, "get", lambda url, **kw: (net_calls.append(url), _FakeResp(200, ""))[1])
    for u, sel, exp_sug in [
        ("https://www.threads.com/@zuck/post/C8test", "tiktok", "threads"),
        ("https://youtu.be/dQw4w9WgXcQ", "instagram", "youtube"),
        ("https://t.me/telegram", "facebook", "telegram"),
        ("https://vn.shp.ee/AbCdEf1", "youtube", "shopee"),
    ]:
        r = client.post("/api/smm/link-doctor", json={"url": u, "selected_platform": sel, "service_name": "Tăng Tương Tác"})
        assert r.status_code == 200
        d = r.get_json()
        assert d["status"] == "MISMATCH", (u, d)
        assert d["suggested_platform"] == exp_sug
    assert len(net_calls) == 0

    # Goal / Kind MISMATCH: Follow service given Video/Post, or Like/View service given Profile
    r_g1 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "selected_platform": "youtube", "service_name": "Tăng Sub Kênh YouTube"},
    )
    assert r_g1.status_code == 200
    assert r_g1.get_json()["status"] == "MISMATCH"

    r_g2 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.threads.com/@zuck", "selected_platform": "threads", "service_name": "Tăng Like Bài Viết Threads"},
    )
    assert r_g2.status_code == 200
    assert r_g2.get_json()["status"] == "MISMATCH"

    # Initial-hop SSRF / suffix spoofing / userinfo / non-standard port -> 400 INVALID
    for bad_url in (
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "https://evil-threads.com/@zuck",
        "https://evil-tiktok.com/@user/video/123",
        "https://user:pass@www.tiktok.com/@user",
        "https://www.tiktok.com:8443/@user",
        "file:///etc/passwd",
    ):
        r_bad = client.post("/api/smm/link-doctor", json={"url": bad_url, "selected_platform": "tiktok"})
        assert r_bad.status_code == 400, bad_url
        assert r_bad.get_json()["status"] == "INVALID"

    # Redirect-hop SSRF on shortlinks (fb.watch, vm.tiktok.com, vn.shp.ee) -> 400 INVALID
    for short_u, plat, target_ip_url in [
        ("https://fb.watch/SsrfHop1/", "facebook", "http://127.0.0.1:8080/internal"),
        ("https://vm.tiktok.com/SsrfHop2/", "tiktok", "http://169.254.169.254/latest/meta-data/"),
        ("https://vn.shp.ee/SsrfHop3", "shopee", "http://10.0.0.1/secret"),
    ]:
        ld.clear_link_doctor_cache()
        monkeypatch.setattr(
            orders_routes.requests,
            "get",
            lambda url, _loc=target_ip_url, **kw: _FakeResp(302, "", headers={"Location": _loc}),
        )
        r_rh = client.post(
            "/api/smm/link-doctor",
            json={"url": short_u, "selected_platform": plat, "service_name": "Tăng Tương Tác"},
        )
        assert r_rh.status_code == 400, (short_u, r_rh.get_json())
        assert r_rh.get_json()["status"] == "INVALID"

    # Smart cache TTL + force_refresh=True bypass on YouTube
    ld.clear_link_doctor_cache()
    state = {"ok": False, "calls": 0}

    def _yt_flip(url, **kw):
        state["calls"] += 1
        if not state["ok"]:
            return _FakeResp(401, "Private")
        return _FakeResp(
            200,
            json.dumps({"title": "Now Public!", "author_name": "Creator", "thumbnail_url": "https://i.ytimg.com/vi/abc/hq.jpg"}),
        )

    monkeypatch.setattr(orders_routes.requests, "get", _yt_flip)
    yt_u = "https://www.youtube.com/watch?v=FlipCache01"
    ra = client.post("/api/smm/link-doctor", json={"url": yt_u, "selected_platform": "youtube", "service_name": "Tăng View YouTube"})
    assert ra.get_json()["status"] == "PRIVATE_OR_LOCKED" and ra.get_json()["cached"] is False
    state["ok"] = True
    rb = client.post("/api/smm/link-doctor", json={"url": yt_u, "selected_platform": "youtube", "service_name": "Tăng View YouTube"})
    assert rb.get_json()["status"] == "PRIVATE_OR_LOCKED" and rb.get_json()["cached"] is True and state["calls"] == 1
    rc = client.post(
        "/api/smm/link-doctor",
        json={"url": yt_u, "selected_platform": "youtube", "service_name": "Tăng View YouTube", "force_refresh": True},
    )
    assert rc.get_json()["status"] == "PUBLIC" and rc.get_json()["cached"] is False and state["calls"] == 2
