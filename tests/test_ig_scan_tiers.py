import sys
import types

import pytest

from services import ig_scan


class FakeResponse:
    def __init__(self, status_code=200, body="", url="", headers=None):
        self.status_code = status_code
        self.text = body
        self.url = url
        self.headers = headers or {}


@pytest.fixture(autouse=True)
def block_real_network(monkeypatch):
    def _blocked(*args, **kwargs):
        raise AssertionError("Real network access is forbidden in Instagram tests")

    monkeypatch.setattr(sys.modules["socket"], "getaddrinfo", _blocked)
    monkeypatch.setattr(sys.modules["socket"], "socket", _blocked)
    ig_scan.clear_ig_scan_cache()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("instagram.com/test_user/?igsh=abc", {"kind": "profile", "username": "test_user"}),
        ("https://www.instagram.com/Test_User/reels/", {"kind": "profile", "username": "test_user"}),
        ("http://m.instagram.com/Test.User/tagged/?utm_source=x", {"kind": "profile", "username": "test.user"}),
        ("https://instagram.com/p/AbC123/?igsh=1", {"kind": "post", "shortcode": "AbC123"}),
        ("instagram.com/reel/Reel123/", {"kind": "reel", "shortcode": "Reel123"}),
        ("instagram.com/tv/Tv123/", {"kind": "post", "shortcode": "Tv123"}),
        ("instagram.com/test_user/p/AbC123/", {"kind": "post", "shortcode": "AbC123"}),
        ("instagram.com/test_user/reel/Reel123/", {"kind": "reel", "shortcode": "Reel123"}),
        ("instagram.com/share/reel/Reel123/", {"kind": "reel", "shortcode": "Reel123"}),
        ("https://www.instagram.com/accounts/login/", {"kind": "unsupported"}),
        ("instagram.com/stories/test_user/", {"kind": "unsupported"}),
        ("instagram.com/explore/", {"kind": "unsupported"}),
        ("https://example.com/test_user/", {"kind": "unsupported"}),
        ("instagram.com/bad user/", {"kind": "unsupported"}),
    ],
)
def test_parse_instagram_url(raw, expected):
    result = ig_scan.parse_instagram_url(raw)
    assert result["kind"] == expected["kind"]
    if "username" in expected:
        assert result["username"] == expected["username"]
    if "shortcode" in expected:
        assert result["shortcode"] == expected["shortcode"]


def _mock_curl(monkeypatch, responder):
    module = types.ModuleType("curl_cffi")
    requests_module = types.SimpleNamespace(request=responder)
    module.requests = requests_module
    monkeypatch.setitem(sys.modules, "curl_cffi", module)


def test_tier1_public_and_private(monkeypatch):
    def responder(method, url, **kwargs):
        username = "public_user" if "public_user" in url else "private_user"
        return FakeResponse(
            200,
            '{"user":{"username":"%s","is_private":%s,"full_name":"Test Name","edge_followed_by":{"count":1200},"edge_follow":{"count":34},"is_verified":true}}'
            % (username, "false" if username == "public_user" else "true"),
            url,
        )

    _mock_curl(monkeypatch, responder)
    public = ig_scan.scan_instagram_profile("public_user")
    assert public.status == "public"
    assert public.followers == 1200
    assert public.following == 34
    assert public.is_verified is True

    ig_scan.clear_ig_scan_cache()
    private = ig_scan.scan_instagram_profile("private_user")
    assert private.status == "private"


def test_missing_is_private_parse_error_goes_to_tier2(monkeypatch):
    calls = []

    def responder(method, url, **kwargs):
        calls.append(url)
        if "/api/v1/" in url:
            return FakeResponse(200, '{"user":{"username":"test_user","full_name":"Test"}}', url)
        if url.endswith("/embed/"):
            return FakeResponse(
                200,
                '<html><script>{"is_private": false}</script></html>',
                url,
            )
        return FakeResponse(200, "<html></html>", url)

    _mock_curl(monkeypatch, responder)
    result = ig_scan.scan_instagram_profile("test_user")
    assert result.status == "public"
    assert result.source_tier == 2
    assert any(url.endswith("/embed/") for url in calls)


def test_login_wall_and_redirect_fall_to_embed(monkeypatch):
    def responder(method, url, **kwargs):
        if "/api/v1/" in url:
            return FakeResponse(
                302,
                "",
                "https://www.instagram.com/accounts/login/",
                {"location": "/accounts/login/"},
            )
        if url.endswith("/embed/"):
            return FakeResponse(200, '<html><script>"is_private": false</script></html>', url)
        return FakeResponse(403, "<html><form><input name=password></form></html>", url)

    _mock_curl(monkeypatch, responder)
    result = ig_scan.scan_instagram_profile("test_user")
    assert result.status == "public"
    assert result.source_tier == 2


def test_tier3_counts_without_public_conclusion(monkeypatch):
    def responder(method, url, **kwargs):
        if "/api/v1/" in url:
            return FakeResponse(403, "login_required", url)
        if url.endswith("/embed/"):
            return FakeResponse(403, "<html><form>login password</form></html>", url)
        return FakeResponse(
            200,
            '<html><head><meta property="og:title" content="Test (@test_user)"><meta property="og:description" content="1.2M Followers, 340 Following"></head></html>',
            url,
        )

    _mock_curl(monkeypatch, responder)
    result = ig_scan.scan_instagram_profile("test_user")
    assert result.status == "unknown"
    assert result.source_tier == 3
    assert result.followers == 1_200_000
    assert result.following == 340


def test_i_host_fallback(monkeypatch):
    calls = []

    def responder(method, url, **kwargs):
        calls.append(url)
        if "www.instagram.com/api/" in url:
            return FakeResponse(403, "login_required", url)
        if "i.instagram.com/api/" in url:
            return FakeResponse(
                200,
                '{"user":{"username":"test_user","is_private":false,"edge_followed_by":{"count":5},"edge_follow":{"count":2}}}',
                url,
            )
        return FakeResponse(403, "blocked", url)

    _mock_curl(monkeypatch, responder)
    result = ig_scan.scan_instagram_profile("test_user")
    assert result.status == "public"
    assert any("i.instagram.com" in url for url in calls)


def test_cache_hit_and_lru(monkeypatch):
    calls = {"count": 0}

    def responder(method, url, **kwargs):
        calls["count"] += 1
        if "/api/v1/" in url:
            return FakeResponse(
                200,
                '{"user":{"username":"test_user","is_private":false,"edge_followed_by":{"count":5},"edge_follow":{"count":2}}}',
                url,
            )
        return FakeResponse(403, "blocked", url)

    _mock_curl(monkeypatch, responder)
    first = ig_scan.scan_instagram_profile("test_user")
    second = ig_scan.scan_instagram_profile("test_user")
    assert first.status == "public"
    assert second.cached is True
    assert calls["count"] >= 1


@pytest.mark.parametrize("status_code,reason", [(429, "rate_limited"), (403, "blocked")])
def test_all_tiers_blocked(monkeypatch, status_code, reason):
    def responder(method, url, **kwargs):
        return FakeResponse(status_code, "blocked", url)

    _mock_curl(monkeypatch, responder)
    result = ig_scan.scan_instagram_profile("test_user")
    assert result.status == "unknown"
    assert result.reason in (reason, "login_wall", "blocked")


def test_secrets_not_in_result_or_exception(monkeypatch, caplog):
    monkeypatch.setenv("IG_PROXY_URL", "http://secret-user:secret-pass@proxy.example")
    monkeypatch.setenv("IG_COOKIE", "sessionid=TOP_SECRET_COOKIE")

    def responder(method, url, **kwargs):
        raise RuntimeError("network failure")

    _mock_curl(monkeypatch, responder)
    result = ig_scan.scan_instagram_profile("test_user")
    rendered = str(result.to_dict())
    assert "secret-user" not in rendered
    assert "TOP_SECRET_COOKIE" not in rendered
    assert "secret-user" not in caplog.text
    assert "TOP_SECRET_COOKIE" not in caplog.text


def test_not_found_is_explicit(monkeypatch):
    def responder(method, url, **kwargs):
        return FakeResponse(404, "Not Found", url)

    _mock_curl(monkeypatch, responder)
    result = ig_scan.scan_instagram_profile("missing_user")
    assert result.status == "not_found"
    assert result.reason == "not_found"
