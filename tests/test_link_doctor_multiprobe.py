import json
import socket

import pytest
import requests

import app as app_mod
import routes.orders as orders_routes


class _FakeHTTPResponse:
    def __init__(self, status_code: int = 200, text: str = "", headers: dict = None):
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
    def _fake_getaddrinfo(host, port, *a, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    monkeypatch.setattr(orders_routes.socket, "getaddrinfo", _fake_getaddrinfo)


@pytest.fixture(autouse=True)
def _clear_link_doctor_cache():
    orders_routes._LINK_DOCTOR_CACHE.clear()
    yield
    orders_routes._LINK_DOCTOR_CACHE.clear()


def test_facebook_multiprobe_public_private_og_fallback_unverified_and_ssrf(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()
    fb_post = "https://www.facebook.com/100049886283791/posts/pfbid0TestPublicPost12345/"

    # 1. Probe 1 (Resolver + OG) authentic PUBLIC -> early-stop in strictly 1 outbound HTTP call
    calls = []

    def _fb_probe1_og_public(url, **kw):
        calls.append(url)
        assert "facebookexternalhit" in kw.get("headers", {}).get("User-Agent", "")
        og_doc = """
        <html><head>
          <meta property="og:title" content="Nguyễn Văn A - Chia sẻ kinh nghiệm Leo Rank" />
          <meta property="og:description" content="Hướng dẫn chi tiết mẹo đánh rank hiệu quả nhất mùa này." />
          <meta property="og:image" content="https://scontent.xx.fbcdn.net/v/t39/real_cover.jpg" />
        </head><body>ok</body></html>
        """
        return _FakeHTTPResponse(200, og_doc)

    monkeypatch.setattr(orders_routes.requests, "get", _fb_probe1_og_public)
    r_og = client.post(
        "/api/smm/link-doctor",
        json={"url": fb_post, "selected_platform": "facebook", "service_name": "Tăng Like Bài Viết Facebook"},
    )
    assert r_og.status_code == 200
    d_og = r_og.get_json()
    assert d_og["status"] == "PUBLIC"
    assert d_og["probe_source"] == "fb_og"
    assert "Nguyễn Văn A" in d_og["preview"]["title"]
    assert d_og["extracted_id"] == "pfbid0TestPublicPost12345"
    assert d_og["canonical_url"] == fb_post
    assert d_og["cached"] is False
    assert len(calls) == 1

    # 2. Probe 1 inconclusive opaque shell -> parallel plugin post.php valid embed -> PUBLIC
    orders_routes._LINK_DOCTOR_CACHE.clear()
    calls.clear()

    def _fb_plugin_post_public(url, **kw):
        calls.append(url)
        if "facebook.com/plugins/post.php" in url:
            return _FakeHTTPResponse(
                200,
                """
                <html><head>
                  <meta property="og:title" content="DTH Official - Khuyến mãi tháng 12" />
                  <meta property="og:image" content="https://scontent.fhan2-1.fna.fbcdn.net/v/t39/real_photo.jpg" />
                </head><body>
                  <div class="userContentWrapper _5pcr" role="article">
                    <div class="_5pbx userContent">Bài viết công khai siêu hot tháng 12 từ DTH Services!</div>
                  </div>
                </body></html>
                """,
            )
        return _FakeHTTPResponse(200, "<html><body>Facebook</body></html>")

    monkeypatch.setattr(orders_routes.requests, "get", _fb_plugin_post_public)
    r = client.post(
        "/api/smm/link-doctor",
        json={"url": fb_post, "selected_platform": "facebook", "service_name": "Tăng Like Bài Viết Facebook"},
    )
    assert r.status_code == 200
    d = r.get_json()
    assert d["status"] == "PUBLIC"
    assert d["probe_source"] == "fb_plugin"
    assert d["extracted_id"] == "pfbid0TestPublicPost12345"
    assert any("facebook.com/plugins/post.php" in u for u in calls)

    # 3. Probe 1 opaque + BOTH post.php & video.php explicitly refuse (no SSR public) -> PRIVATE_OR_LOCKED
    orders_routes._LINK_DOCTOR_CACHE.clear()
    calls.clear()

    def _fb_both_plugins_refuse(url, **kw):
        calls.append(url)
        if "facebook.com/plugins/" in url:
            return _FakeHTTPResponse(
                200,
                """
                <html><body>
                  <div class="_1q3v">Bài viết trên Facebook này không còn nữa. Có thể bài viết đã bị gỡ hoặc cài đặt quyền riêng tư đã thay đổi.</div>
                </body></html>
                """,
            )
        return _FakeHTTPResponse(200, "<html><body>Facebook</body></html>")

    monkeypatch.setattr(orders_routes.requests, "get", _fb_both_plugins_refuse)
    r_priv = client.post(
        "/api/smm/link-doctor",
        json={"url": fb_post, "selected_platform": "facebook", "service_name": "Tăng Like Bài Viết Facebook"},
    )
    assert r_priv.status_code == 200
    d_priv = r_priv.get_json()
    assert d_priv["status"] == "PRIVATE_OR_LOCKED"
    assert d_priv["probe_source"] == "fb_plugin"
    assert any("plugins/post.php" in u for u in calls)
    assert any("plugins/video.php" in u for u in calls)

    # 4. Generic shell (default fb_icon_325x325.png), 403, 429 across probes -> UNVERIFIED (NEVER PUBLIC!)
    for case_name, probe_resp in [
        (
            "generic_shell",
            _FakeHTTPResponse(
                200,
                '<html><head><title>Facebook</title><meta property="og:title" content="Facebook" />'
                '<meta property="og:image" content="https://www.facebook.com/images/fb_icon_325x325.png" /></head>'
                "<body>Facebook</body></html>",
            ),
        ),
        ("http_403", _FakeHTTPResponse(403, "Forbidden")),
        ("http_429", _FakeHTTPResponse(429, "Too Many Requests")),
    ]:
        orders_routes._LINK_DOCTOR_CACHE.clear()
        monkeypatch.setattr(orders_routes.requests, "get", lambda url, _r=probe_resp, **kw: _r)
        r_u = client.post(
            "/api/smm/link-doctor",
            json={"url": fb_post, "selected_platform": "facebook", "service_name": "Tăng Like Bài Viết Facebook"},
        )
        assert r_u.status_code == 200, case_name
        d_u = r_u.get_json()
        assert d_u["status"] == "UNVERIFIED", f"{case_name} returned {d_u['status']} instead of UNVERIFIED"

    # 5. Facebook share-link redirecting to SSRF private/loopback target -> 400 INVALID
    orders_routes._LINK_DOCTOR_CACHE.clear()

    def _fb_ssrf_redirect(url, **kw):
        return _FakeHTTPResponse(302, "", headers={"Location": "http://127.0.0.1:8080/internal-admin"})

    monkeypatch.setattr(orders_routes.requests, "get", _fb_ssrf_redirect)
    r_ssrf = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.facebook.com/share/p/1AbCdEfGhI/",
            "selected_platform": "facebook",
            "service_name": "Tăng Like Bài Viết Facebook",
        },
    )
    assert r_ssrf.status_code == 400
    assert r_ssrf.get_json()["status"] == "INVALID"


def test_facebook_phase7_aws_redirects_video_on_pfbid_and_comet_ssr(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # 1. AWS IP: fb.watch -> 302 watch/?v=4651961468420355 -> 302 /login/?next=...
    #    post.php refuses while video.php embeds -> PUBLIC + canonical_url + extracted_id preserved!
    def _aws_hop_then_video_embed(url, **kw):
        if "fb.watch/LjzPHQHAnX" in url:
            return _FakeHTTPResponse(
                302, "", headers={"Location": "https://www.facebook.com/watch/?v=4651961468420355"}
            )
        if "facebook.com/watch/?v=4651961468420355" in url and "plugins/" not in url:
            return _FakeHTTPResponse(
                302,
                "",
                headers={
                    "Location": "https://www.facebook.com/login/?next=https%3A%2F%2Fwww.facebook.com%2Fwatch%2F%3Fv%3D4651961468420355"
                },
            )
        if "plugins/post.php" in url:
            return _FakeHTTPResponse(200, '<html><body><div class="_1q3v">This Facebook post is no longer available.</div></body></html>')
        if "plugins/video.php" in url:
            return _FakeHTTPResponse(
                200,
                '<html><head><meta property="og:title" content="Public Video Highlight" /></head>'
                '<body><div class="video_container"><video src="https://video.xx.fbcdn.net/v.mp4"></video>Public Video Highlight DTH</div></body></html>',
            )
        return _FakeHTTPResponse(200, "<html><body>Facebook</body></html>")

    monkeypatch.setattr(orders_routes.requests, "get", _aws_hop_then_video_embed)
    r_aws_ok = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://fb.watch/LjzPHQHAnX/?",
            "selected_platform": "facebook",
            "service_name": "Tăng View Video Facebook",
            "force_refresh": True,
        },
    )
    assert r_aws_ok.status_code == 200
    d_aws_ok = r_aws_ok.get_json()
    assert d_aws_ok["status"] == "PUBLIC"
    assert d_aws_ok["probe_source"] == "fb_plugin_video"
    assert d_aws_ok["canonical_url"] == "https://www.facebook.com/watch/?v=4651961468420355"
    assert d_aws_ok["extracted_id"] == "4651961468420355"
    assert d_aws_ok["link_kind"] == "video"

    # 2. Pure AWS /login/?next=... on ALL probes -> honest UNVERIFIED (NEVER falsely PRIVATE_OR_LOCKED)
    orders_routes._LINK_DOCTOR_CACHE.clear()

    def _aws_pure_login_wall(url, **kw):
        return _FakeHTTPResponse(
            302,
            "",
            headers={
                "Location": "https://www.facebook.com/login/?next=https%3A%2F%2Fwww.facebook.com%2Fwatch%2F%3Fv%3D4651961468420355"
            },
        )

    monkeypatch.setattr(orders_routes.requests, "get", _aws_pure_login_wall)
    r_login = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://fb.watch/LjzPHQHAnX/?",
            "selected_platform": "facebook",
            "service_name": "Tăng View Video Facebook",
            "force_refresh": True,
        },
    )
    assert r_login.status_code == 200
    d_login = r_login.get_json()
    assert d_login["status"] == "UNVERIFIED"
    assert d_login["canonical_url"] == "https://www.facebook.com/watch/?v=4651961468420355"
    assert d_login["extracted_id"] == "4651961468420355"

    # 3. Video-on-pfbid (post.php refuses, video.php embeds -> PUBLIC via OR gate)
    orders_routes._LINK_DOCTOR_CACHE.clear()
    pfbid_url = "https://www.facebook.com/100092597023081/posts/pfbid02PZ1yFPbJELv2vWizDRTz8f2C5AcAwinMCnqTwUArZgbGew2xDt9Z67zRZp9vim9ul/"

    def _video_on_pfbid(url, **kw):
        if "plugins/post.php" in url:
            return _FakeHTTPResponse(200, '<html><body><div class="_1q3v">Bài viết không khả dụng</div></body></html>')
        if "plugins/video.php" in url:
            return _FakeHTTPResponse(
                200,
                '<html><body><div class="fb_video">Video công khai trên pfbid bài viết!</div></body></html>',
            )
        return _FakeHTTPResponse(200, "<html><body>Facebook</body></html>")

    monkeypatch.setattr(orders_routes.requests, "get", _video_on_pfbid)
    r_vp = client.post(
        "/api/smm/link-doctor",
        json={"url": pfbid_url, "selected_platform": "facebook", "service_name": "Tăng Like Bài Viết Facebook"},
    )
    assert r_vp.status_code == 200
    d_vp = r_vp.get_json()
    assert d_vp["status"] == "PUBLIC"
    assert d_vp["probe_source"] == "fb_plugin_video"
    assert d_vp["extracted_id"] == "pfbid02PZ1yFPbJELv2vWizDRTz8f2C5AcAwinMCnqTwUArZgbGew2xDt9Z67zRZp9vim9ul"

    # 4. Comet SSR initialRouteInfo: is_age_gated:true -> PUBLIC vs privacy:true / deleted -> PRIVATE_OR_LOCKED
    for case_name, ssr_payload, expected_status, expected_source in [
        (
            "ssr_age_gated_public",
            '<html><body><script>{"initialRouteInfo":{"route":{"name":"CometAgeInappropriateLoggedOutErrorRoute","is_age_gated":true}}}</script></body></html>',
            "PUBLIC",
            "fb_ssr_age_gated",
        ),
        (
            "ssr_comet_privacy_locked",
            '<html><body><script>{"initialRouteInfo":{"route":{"name":"CometErrorRoot","privacy":true}}}</script></body></html>',
            "PRIVATE_OR_LOCKED",
            "fb_ssr",
        ),
        (
            "ssr_video_deleted_locked",
            '<html><body><script>{"initialRouteInfo":{"route":{"name":"VideoHomeVideoNotFoundRoot","is_age_gated":false}}}</script></body></html>',
            "PRIVATE_OR_LOCKED",
            "fb_ssr",
        ),
    ]:
        orders_routes._LINK_DOCTOR_CACHE.clear()

        def _make_ssr_fn(ssr_html):
            def _fn(url, **kw):
                hdrs = kw.get("headers") or {}
                if "plugins/" in url:
                    return _FakeHTTPResponse(200, '<html><body><div class="_1q3v">no longer available</div></body></html>')
                if hdrs.get("Sec-Fetch-Dest") == "document":
                    return _FakeHTTPResponse(200, ssr_html)
                return _FakeHTTPResponse(200, "<html><body>Facebook</body></html>")

            return _fn

        monkeypatch.setattr(orders_routes.requests, "get", _make_ssr_fn(ssr_payload))
        r_ssr = client.post(
            "/api/smm/link-doctor",
            json={"url": pfbid_url, "selected_platform": "facebook", "service_name": "Tăng Like Bài Viết Facebook"},
        )
        assert r_ssr.status_code == 200, case_name
        d_ssr = r_ssr.get_json()
        assert d_ssr["status"] == expected_status, f"{case_name}: {d_ssr}"
        assert d_ssr["probe_source"] == expected_source, f"{case_name}: {d_ssr}"


def test_tiktok_multiprobe_oembed_profiles_and_timeout(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()
    tt_vid = "https://www.tiktok.com/@dthcreator/video/7345678901234567890"
    tt_prof = "https://www.tiktok.com/@dthcreator"

    # 1. oEmbed 200 -> PUBLIC
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeHTTPResponse(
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
        ),
    )
    r_ok = client.post(
        "/api/smm/link-doctor",
        json={"url": tt_vid, "selected_platform": "tiktok", "service_name": "Tăng Tim TikTok"},
    )
    assert r_ok.status_code == 200
    d_ok = r_ok.get_json()
    assert d_ok["status"] == "PUBLIC"
    assert d_ok["preview"]["author"] == "DTH Creator"

    # 2. oEmbed 400 and 404 -> PRIVATE_OR_LOCKED
    for code in (400, 404):
        orders_routes._LINK_DOCTOR_CACHE.clear()
        monkeypatch.setattr(
            orders_routes.requests,
            "get",
            lambda url, _c=code, **kw: _FakeHTTPResponse(_c, '{"message":"Unavailable"}'),
        )
        r_p = client.post(
            "/api/smm/link-doctor",
            json={"url": tt_vid, "selected_platform": "tiktok", "service_name": "Tăng Tim TikTok"},
        )
        assert r_p.status_code == 200
        assert r_p.get_json()["status"] == "PRIVATE_OR_LOCKED"

    # 3. Profile privateAccount:true -> PRIVATE_OR_LOCKED
    orders_routes._LINK_DOCTOR_CACHE.clear()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeHTTPResponse(
            200, '<html><body><script>{"user":{"uniqueId":"dthcreator","privateAccount":true}}</script></body></html>'
        ),
    )
    r_pp = client.post(
        "/api/smm/link-doctor",
        json={"url": tt_prof, "selected_platform": "tiktok", "service_name": "Tăng Follow TikTok"},
    )
    assert r_pp.status_code == 200
    assert r_pp.get_json()["status"] == "PRIVATE_OR_LOCKED"

    # 4. Profile privateAccount:false -> PUBLIC
    orders_routes._LINK_DOCTOR_CACHE.clear()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeHTTPResponse(
            200,
            '<html><head><meta property="og:title" content="DTH Creator (@dthcreator)" /></head>'
            '<body><script>{"user":{"uniqueId":"dthcreator","nickname":"DTH Creator","privateAccount":false}}</script></body></html>',
        ),
    )
    r_pub = client.post(
        "/api/smm/link-doctor",
        json={"url": tt_prof, "selected_platform": "tiktok", "service_name": "Tăng Follow TikTok"},
    )
    assert r_pub.status_code == 200
    d_pub = r_pub.get_json()
    assert d_pub["status"] == "PUBLIC"
    assert d_pub["preview"]["author"] == "DTH Creator"

    # 5. Timeout -> UNVERIFIED
    orders_routes._LINK_DOCTOR_CACHE.clear()

    def _raise_timeout(*a, **kw):
        raise requests.exceptions.Timeout("TikTok slow")

    monkeypatch.setattr(orders_routes.requests, "get", _raise_timeout)
    r_to = client.post(
        "/api/smm/link-doctor",
        json={"url": tt_vid, "selected_platform": "tiktok", "service_name": "Tăng Tim TikTok"},
    )
    assert r_to.status_code == 200
    d_to = r_to.get_json()
    assert d_to["status"] == "UNVERIFIED"
    assert d_to["degraded"] is True


def test_youtube_and_instagram_multiprobe(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()
    yt_vid = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    ig_post = "https://www.instagram.com/p/C9AbCdEfGhI/"

    # YouTube oEmbed 200 -> PUBLIC
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeHTTPResponse(
            200,
            json.dumps(
                {
                    "title": "Official Music Video",
                    "author_name": "Artist Channel",
                    "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                }
            ),
            headers={"Content-Type": "application/json"},
        ),
    )
    r_yt_ok = client.post(
        "/api/smm/link-doctor",
        json={"url": yt_vid, "selected_platform": "youtube", "service_name": "Tăng View YouTube"},
    )
    assert r_yt_ok.status_code == 200
    d_yt_ok = r_yt_ok.get_json()
    assert d_yt_ok["status"] == "PUBLIC"
    assert d_yt_ok["preview"]["title"] == "Official Music Video"

    # YouTube oEmbed 401 / 403 / 404 -> PRIVATE_OR_LOCKED
    for code in (401, 403, 404):
        orders_routes._LINK_DOCTOR_CACHE.clear()
        monkeypatch.setattr(
            orders_routes.requests,
            "get",
            lambda url, _c=code, **kw: _FakeHTTPResponse(_c, "Unauthorized / Not Found"),
        )
        r_yt_priv = client.post(
            "/api/smm/link-doctor",
            json={"url": yt_vid, "selected_platform": "youtube", "service_name": "Tăng View YouTube"},
        )
        assert r_yt_priv.status_code == 200
        assert r_yt_priv.get_json()["status"] == "PRIVATE_OR_LOCKED"

    # YouTube timeout -> UNVERIFIED
    orders_routes._LINK_DOCTOR_CACHE.clear()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda *a, **kw: (_ for _ in ()).throw(requests.exceptions.Timeout("YT timeout")),
    )
    r_yt_to = client.post(
        "/api/smm/link-doctor",
        json={"url": yt_vid, "selected_platform": "youtube", "service_name": "Tăng View YouTube"},
    )
    assert r_yt_to.status_code == 200
    assert r_yt_to.get_json()["status"] == "UNVERIFIED"
    assert r_yt_to.get_json()["degraded"] is True

    # Instagram redirect to /accounts/login/ -> PRIVATE_OR_LOCKED
    orders_routes._LINK_DOCTOR_CACHE.clear()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeHTTPResponse(302, "", headers={"Location": "https://www.instagram.com/accounts/login/"}),
    )
    r_ig_login = client.post(
        "/api/smm/link-doctor",
        json={"url": ig_post, "selected_platform": "instagram", "service_name": "Tăng Tim Instagram"},
    )
    assert r_ig_login.status_code == 200
    assert r_ig_login.get_json()["status"] == "PRIVATE_OR_LOCKED"

    # Instagram generic empty shell -> UNVERIFIED (NEVER PUBLIC!)
    orders_routes._LINK_DOCTOR_CACHE.clear()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeHTTPResponse(
            200, '<html><head><title>Instagram</title><meta property="og:title" content="Instagram" /></head><body></body></html>'
        ),
    )
    r_ig_shell = client.post(
        "/api/smm/link-doctor",
        json={"url": ig_post, "selected_platform": "instagram", "service_name": "Tăng Tim Instagram"},
    )
    assert r_ig_shell.status_code == 200
    assert r_ig_shell.get_json()["status"] == "UNVERIFIED"


def test_smart_cache_ttls_force_refresh_and_instant_mismatch_zero_network(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()
    fb_post = "https://www.facebook.com/100049886283791/posts/pfbid0CacheForceRefreshTest/"

    # Verify per-status TTL constants
    assert orders_routes._LINK_DOCTOR_CACHE_TTL_BY_STATUS["PUBLIC"] == 120.0
    assert orders_routes._LINK_DOCTOR_CACHE_TTL_BY_STATUS["PRIVATE_OR_LOCKED"] == 15.0
    assert orders_routes._LINK_DOCTOR_CACHE_TTL_BY_STATUS["UNVERIFIED"] == 10.0

    # 1. Start PRIVATE_OR_LOCKED -> cached with 15s TTL
    state = {"public": False, "calls": 0}

    def _dynamic_fb(url, **kw):
        state["calls"] += 1
        if not state["public"]:
            return _FakeHTTPResponse(200, '<html><body><div class="_1q3v">Bài viết không khả dụng (cài đặt quyền riêng tư)</div></body></html>')
        return _FakeHTTPResponse(
            200,
            '<html><head><meta property="og:title" content="Bài viết vừa mở công khai" /></head>'
            '<body><div class="userContentWrapper _5pcr" role="article">Nội dung bài viết vừa được đổi sang chế độ Công khai!</div></body></html>',
        )

    monkeypatch.setattr(orders_routes.requests, "get", _dynamic_fb)

    r1 = client.post(
        "/api/smm/link-doctor",
        json={"url": fb_post, "selected_platform": "facebook", "service_name": "Tăng Like Bài Viết Facebook"},
    )
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["status"] == "PRIVATE_OR_LOCKED"
    assert d1["cached"] is False
    assert state["calls"] == 1

    # Verify cache entry has 15s TTL
    cached_entries = list(orders_routes._LINK_DOCTOR_CACHE.values())
    assert len(cached_entries) == 1
    assert cached_entries[0]["ttl"] == 15.0

    # Flip upstream to PUBLIC, call WITHOUT force_refresh -> still served from 15s cache
    state["public"] = True
    r2 = client.post(
        "/api/smm/link-doctor",
        json={"url": fb_post, "selected_platform": "facebook", "service_name": "Tăng Like Bài Viết Facebook"},
    )
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2["status"] == "PRIVATE_OR_LOCKED"
    assert d2["cached"] is True
    assert state["calls"] == 1

    # Call WITH force_refresh=True -> immediately bypasses cache and returns PUBLIC with 120s TTL!
    r3 = client.post(
        "/api/smm/link-doctor",
        json={
            "url": fb_post,
            "selected_platform": "facebook",
            "service_name": "Tăng Like Bài Viết Facebook",
            "force_refresh": True,
        },
    )
    assert r3.status_code == 200
    d3 = r3.get_json()
    assert d3["status"] == "PUBLIC"
    assert d3["cached"] is False
    assert state["calls"] == 2
    assert list(orders_routes._LINK_DOCTOR_CACHE.values())[0]["ttl"] == 120.0

    # Follow-up call WITHOUT force_refresh hits 120s PUBLIC cache
    r4 = client.post(
        "/api/smm/link-doctor",
        json={"url": fb_post, "selected_platform": "facebook", "service_name": "Tăng Like Bài Viết Facebook"},
    )
    assert r4.status_code == 200
    assert r4.get_json()["status"] == "PUBLIC"
    assert r4.get_json()["cached"] is True
    assert state["calls"] == 2

    # Instant MISMATCH short-circuit -> ZERO outbound HTTP calls!
    calls_before = state["calls"]
    r_mm = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.tiktok.com/@someone/video/7123456789012345678",
            "selected_platform": "facebook",
            "service_name": "Tăng Like Bài Viết Facebook",
        },
    )
    assert r_mm.status_code == 200
    assert r_mm.get_json()["status"] == "MISMATCH"
    assert state["calls"] == calls_before


def test_facebook_phase8_positive_og_priority_login_unwrap_discord_facebot_and_check_public(monkeypatch):
    _stub_public_dns(monkeypatch)
    client = app_mod.app.test_client()

    # 1. Positive OG Evidence Priority + tracking param stripping + quote-safe HTML unescape
    dirty_url = (
        "https://www.facebook.com/permalink.php"
        "?story_fbid=111&id=222&fbid=333&set=a.444&v=4651961468420355"
        "&mibextid=LQQJ4d&rdid=abc&share_url=https%3A%2F%2Ffb.com&fbclid=xyz&__cft__[0]=zzz&__tn__=k"
    )
    cleaned = orders_routes._ld_clean_social_url(dirty_url, "facebook")
    for keep_k in ("story_fbid=111", "id=222", "fbid=333", "set=a.444", "v=4651961468420355"):
        assert keep_k in cleaned, f"Missing preserved param {keep_k} in {cleaned}"
    for drop_k in ("mibextid", "rdid", "share_url", "fbclid", "__cft__", "__tn__"):
        assert drop_k not in cleaned, f"Tracking param {drop_k} leaked into {cleaned}"

    trailing_q = orders_routes._ld_clean_social_url(
        "https://www.facebook.com/100092597023081/posts/pfbid02PZ1yTest/?", "facebook"
    )
    assert not trailing_q.endswith("?")

    calls = []

    def _og_positive_priority(url, **kw):
        calls.append((url, kw.get("cookies"), kw.get("headers", {}).get("User-Agent", "")))
        assert kw.get("cookies") == {}
        assert "plugins/" not in url, f"Plugin must NOT be called when OG has positive proof: {url}"
        return _FakeHTTPResponse(
            200,
            """
            <html><head>
              <meta property="og:title" content="Dinh Tuan Hung&#039;s Official Post" />
              <meta property="og:description" content="Ngày 1-5 hàng tháng &#039;siêu sale&#039; giảm giá 50%!" />
              <meta property="og:image" content="https://scontent.fhan2-1.fna.fbcdn.net/v/t39/real_pic.jpg" />
            </head><body>ok</body></html>
            """,
        )

    monkeypatch.setattr(orders_routes.requests, "get", _og_positive_priority)
    r1 = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.facebook.com/100049886283791/posts/pfbid0PositiveOGTest123/?mibextid=abc&fbclid=999",
            "selected_platform": "facebook",
            "service_name": "Tăng Like Bài Viết Facebook",
            "force_refresh": True,
        },
    )
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["status"] == "PUBLIC"
    assert d1["probe_source"] == "fb_og"
    assert d1["preview"]["title"] == "Dinh Tuan Hung's Official Post"
    assert d1["preview"]["description"] == "Ngày 1-5 hàng tháng 'siêu sale' giảm giá 50%!"
    assert d1["preview"]["thumbnail"].startswith("https://scontent.")
    assert len(calls) == 1
    assert not any("plugins/" in c[0] for c in calls)

    # 2. Both /login.php?next=<encoded> AND /login/?next=<encoded> unwrap + immediate stateless fetch (twitter:title/description) -> PUBLIC
    for login_prefix in ("https://www.facebook.com/login.php?next=", "https://www.facebook.com/login/?next="):
        orders_routes._LINK_DOCTOR_CACHE.clear()
        unwrapped_target = "https://www.facebook.com/watch/?v=4651961468420355"
        encoded_target = "https%3A%2F%2Fwww.facebook.com%2Fwatch%2F%3Fv%3D4651961468420355"

        def _login_unwrap_then_twitter_meta(url, _lp=login_prefix, **kw):
            assert kw.get("cookies") == {}
            if "fb.watch/LoginUnwrap" in url:
                return _FakeHTTPResponse(302, "", headers={"Location": f"{_lp}{encoded_target}"})
            if url == unwrapped_target:
                return _FakeHTTPResponse(
                    200,
                    """
                    <html><head>
                      <meta name="twitter:title" content="Gia Bao - Clip Biển 6h Sáng" />
                      <meta name="twitter:description" content="Nay tắm biển từ 6h sáng cực chill cùng anh em!" />
                    </head><body>ok</body></html>
                    """,
                )
            return _FakeHTTPResponse(200, "<html><body>Facebook</body></html>")

        monkeypatch.setattr(orders_routes.requests, "get", _login_unwrap_then_twitter_meta)
        r_lu = client.post(
            "/api/smm/link-doctor",
            json={
                "url": "https://fb.watch/LoginUnwrap/?",
                "selected_platform": "facebook",
                "service_name": "Tăng View Video Facebook",
                "force_refresh": True,
            },
        )
        assert r_lu.status_code == 200, login_prefix
        d_lu = r_lu.get_json()
        assert d_lu["status"] == "PUBLIC", (login_prefix, d_lu)
        assert d_lu["canonical_url"] == unwrapped_target
        assert d_lu["extracted_id"] == "4651961468420355"
        assert "Gia Bao" in d_lu["preview"]["title"]
        assert "6h sáng" in d_lu["preview"]["description"]

    # 3. Discordbot/2.0 & FACEBOT fallback beating plugins/post.php + plugins/video.php refusal -> PUBLIC (NEVER vetoed!)
    fb_post = "https://www.facebook.com/100049886283791/posts/pfbid0DiscordFacebotFallbackTest/"
    for bot_ua_marker, trigger_login_wall in (("Discordbot/2.0", False), ("FACEBOT", True)):
        orders_routes._LINK_DOCTOR_CACHE.clear()

        def _bot_beats_plugins(url, _ua=bot_ua_marker, _lw=trigger_login_wall, **kw):
            ua = kw.get("headers", {}).get("User-Agent", "")
            if "plugins/" in url:
                return _FakeHTTPResponse(
                    200, '<html><body><div class="_1q3v">This Facebook post is no longer available.</div></body></html>'
                )
            if _ua.lower() in ua.lower():
                return _FakeHTTPResponse(
                    200,
                    """
                    <html><head>
                      <meta property="og:title" content="Chủ Shop DTH Official" />
                      <meta property="og:description" content="Bài viết công khai đọc qua crawler dự phòng!" />
                    </head><body>ok</body></html>
                    """,
                )
            if _lw and "facebookexternalhit" in ua:
                return _FakeHTTPResponse(
                    302,
                    "",
                    headers={"Location": "https://www.facebook.com/login/?next=https%3A%2F%2Fwww.facebook.com%2F100049886283791%2Fposts%2Fpfbid0DiscordFacebotFallbackTest%2F"},
                )
            return _FakeHTTPResponse(200, "<html><head><title>Facebook</title></head><body>Facebook</body></html>")

        monkeypatch.setattr(orders_routes.requests, "get", _bot_beats_plugins)
        r_bot = client.post(
            "/api/smm/link-doctor",
            json={
                "url": fb_post,
                "selected_platform": "facebook",
                "service_name": "Tăng Like Bài Viết Facebook",
                "force_refresh": True,
            },
        )
        assert r_bot.status_code == 200, bot_ua_marker
        d_bot = r_bot.get_json()
        assert d_bot["status"] == "PUBLIC", f"{bot_ua_marker} vetoed: {d_bot}"
        assert "Chủ Shop DTH Official" in d_bot["preview"]["title"]

    # 4. Negative guardrails: GENERIC_FB_TITLES, empty safe_image.php, fb_icon_325x325.png, unavailable warnings -> NEVER PUBLIC
    negative_htmls = [
        '<html><head><meta property="og:title" content="Log into Facebook" /></head><body></body></html>',
        '<html><head><meta property="og:title" content="Đăng nhập Facebook" /><meta property="og:image" content="https://www.facebook.com/images/fb_icon_325x325.png" /></head><body></body></html>',
        '<html><head><meta property="og:title" content="Facebook" /><meta property="og:image" content="https://external.xx.fbcdn.net/safe_image.php" /></head><body></body></html>',
        '<html><head><meta property="og:title" content="Real Name" /><meta property="og:description" content="Nội dung này hiện không khả dụng" /></head><body>Nội dung này hiện không khả dụng</body></html>',
        '<html><head><meta property="og:title" content="Real Name" /></head><body>This content isn\'t available right now</body></html>',
    ]
    for bad_html in negative_htmls:
        assert orders_routes.has_public_og_proof(bad_html) is False, f"False positive OG proof on: {bad_html}"

    # 5. /api/smm/check-public Facebook alignment (PUBLIC and PRIVATE_OR_LOCKED)
    orders_routes._LINK_DOCTOR_CACHE.clear()
    monkeypatch.setattr(orders_routes.requests, "get", _og_positive_priority)
    r_cp_pub = client.get(
        "/api/smm/check-public?url=https://www.facebook.com/100049886283791/posts/pfbid0CheckPublicOk/"
    )
    assert r_cp_pub.status_code == 200
    d_cp_pub = r_cp_pub.get_json()
    assert d_cp_pub["success"] is True
    assert d_cp_pub["is_public"] is True
    assert d_cp_pub["status"] == "PUBLIC"

    orders_routes._LINK_DOCTOR_CACHE.clear()
    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeHTTPResponse(
            200, '<html><body><script>{"initialRouteInfo":{"route":{"name":"CometErrorRoot","privacy":true}}}</script></body></html>'
        ),
    )
    r_cp_priv = client.get(
        "/api/smm/check-public?url=https://www.facebook.com/100049886283791/posts/pfbid0CheckPublicLocked/"
    )
    assert r_cp_priv.status_code == 200
    d_cp_priv = r_cp_priv.get_json()
    assert d_cp_priv["success"] is True
    assert d_cp_priv["is_public"] is False
    assert d_cp_priv["status"] == "PRIVATE_OR_LOCKED"
