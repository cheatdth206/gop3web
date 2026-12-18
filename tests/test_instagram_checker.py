from __future__ import annotations

import json
import logging
import socket
import sys
import time
import types

import pytest

import app as app_mod
import routes.orders as orders_routes
from services import instagram_checker as ic
from services import link_doctor as ld


class FakeCurlResponse:
    def __init__(
        self,
        status_code: int = 200,
        body: str | bytes = "",
        url: str = "",
        headers: dict[str, str] | None = None,
    ):
        self.status_code = status_code
        if isinstance(body, bytes):
            self.content = body
            self.text = body.decode("utf-8", errors="replace")
        else:
            self.text = body
            self.content = body.encode("utf-8")
        self.url = url
        self.headers = dict(headers or {})


@pytest.fixture(autouse=True)
def block_all_real_network(monkeypatch):
    """R7: Forbid any real DNS lookup or socket connection in every test."""

    def _forbid_network(*args, **kwargs):
        raise AssertionError(f"Real network call forbidden in test_instagram_checker: {args[:2]}")

    monkeypatch.setattr(socket, "socket", _forbid_network)
    monkeypatch.setattr(socket, "create_connection", _forbid_network)
    monkeypatch.setattr(socket, "getaddrinfo", _forbid_network)
    monkeypatch.setattr(ic, "_now", time.monotonic)
    ic.clear_instagram_cache()
    ld.clear_link_doctor_cache()
    yield
    ic.clear_instagram_cache()
    ld.clear_link_doctor_cache()


def _install_mock_curl(monkeypatch, responder):
    fake_mod = types.ModuleType("curl_cffi")
    fake_mod.requests = types.SimpleNamespace(request=responder)
    monkeypatch.setitem(sys.modules, "curl_cffi", fake_mod)


def _stub_ig_public_dns_for_route(monkeypatch):
    """Stub DNS strictly for allowlisted Instagram domains in Link Doctor route tests (sockets remain blocked)."""
    allowed = {"instagram.com", "www.instagram.com", "m.instagram.com", "i.instagram.com", "instagr.am", "www.instagr.am"}

    def _fake_dns(host, port, *args, **kwargs):
        h = str(host or "").strip().lower().rstrip(".")
        if h not in allowed:
            raise AssertionError(f"Unexpected DNS lookup for non-Instagram host: {h}")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("157.240.22.174", port or 443))]

    monkeypatch.setattr(orders_routes.socket, "getaddrinfo", _fake_dns)
    monkeypatch.setattr(ld.socket, "getaddrinfo", _fake_dns)


# ==============================================================================
# 1. URL PARSER MATRIX (0 network calls, K8 edge cases)
# ==============================================================================
@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        (
            "instagram.com/Cristiano/?igsh=NTc4MTIwNjQ2YQ==",
            {
                "valid": True,
                "kind": "profile",
                "username": "cristiano",
                "owner_username": None,
                "shortcode": None,
                "normalized_url": "https://www.instagram.com/cristiano/",
            },
        ),
        (
            "https://www.instagram.com/DTH.Shop_206?utm_source=ig_web_copy_link",
            {
                "valid": True,
                "kind": "profile",
                "username": "dth.shop_206",
                "normalized_url": "https://www.instagram.com/dth.shop_206/",
            },
        ),
        (
            "https://www.instagram.com/Test_User/reels/",
            {"valid": True, "kind": "profile", "username": "test_user", "normalized_url": "https://www.instagram.com/test_user/"},
        ),
        (
            "http://m.instagram.com/Test.User/tagged/?utm_medium=copy_link",
            {"valid": True, "kind": "profile", "username": "test.user", "normalized_url": "https://www.instagram.com/test.user/"},
        ),
        (
            "https://www.instagram.com/p/C9AbCdEf123/?igsh=xyz",
            {"valid": True, "kind": "post", "username": None, "shortcode": "C9AbCdEf123", "normalized_url": "https://www.instagram.com/p/C9AbCdEf123/"},
        ),
        (
            "https://www.instagram.com/reel/ReelCode_99/",
            {"valid": True, "kind": "reel", "username": None, "shortcode": "ReelCode_99", "normalized_url": "https://www.instagram.com/reel/ReelCode_99/"},
        ),
        (
            "https://www.instagram.com/reels/ReelsPlural88/",
            {"valid": True, "kind": "reel", "username": None, "shortcode": "ReelsPlural88", "normalized_url": "https://www.instagram.com/reel/ReelsPlural88/"},
        ),
        (
            "https://www.instagram.com/tv/IgTvCode77/",
            {"valid": True, "kind": "tv", "username": None, "shortcode": "IgTvCode77", "normalized_url": "https://www.instagram.com/tv/IgTvCode77/"},
        ),
        (
            "https://instagr.am/p/ShortDom123/",
            {"valid": True, "kind": "post", "username": None, "shortcode": "ShortDom123", "normalized_url": "https://www.instagram.com/p/ShortDom123/"},
        ),
        (
            "instagr.am/reel/ShortReel45/",
            {"valid": True, "kind": "reel", "username": None, "shortcode": "ShortReel45", "normalized_url": "https://www.instagram.com/reel/ShortReel45/"},
        ),
        (
            "https://www.instagram.com/some_owner/p/UserPost11/",
            {"valid": True, "kind": "post", "username": None, "owner_username": "some_owner", "shortcode": "UserPost11"},
        ),
        (
            "https://www.instagram.com/some_owner/reel/UserReel22/",
            {"valid": True, "kind": "reel", "username": None, "owner_username": "some_owner", "shortcode": "UserReel22"},
        ),
        (
            "https://www.instagram.com/some_owner/tv/UserTv33/",
            {"valid": True, "kind": "tv", "username": None, "owner_username": "some_owner", "shortcode": "UserTv33"},
        ),
        (
            "https://www.instagram.com/share/p/SharePost44/",
            {"valid": True, "kind": "post", "username": None, "shortcode": "SharePost44"},
        ),
        (
            "https://www.instagram.com/share/reel/ShareReel55/",
            {"valid": True, "kind": "reel", "username": None, "shortcode": "ShareReel55"},
        ),
        (
            "https://www.instagram.com/stories/story_owner/334455667788/",
            {"valid": False, "kind": "story", "username": "story_owner", "shortcode": "334455667788"},
        ),
        ("https://www.instagram.com/explore/", {"valid": False, "kind": "unsupported", "username": None}),
        ("https://www.instagram.com/accounts/login/", {"valid": False, "kind": "unsupported", "username": None}),
        ("https://www.instagram.com/reels/", {"valid": False, "kind": "unsupported", "username": None}),
        ("https://www.instagram.com/", {"valid": False, "kind": "unsupported", "username": None}),
        ("https://www.instagram.com/bad$username/", {"valid": False, "kind": "invalid", "username": None}),
        ("https://www.instagram.com/.../", {"valid": False, "kind": "invalid", "username": None}),
        ("https://www.instagram.com/a" + ("b" * 35) + "/", {"valid": False, "kind": "invalid", "username": None}),
        ("https://evil.example.com/cristiano/", {"valid": False, "kind": "invalid", "username": None}),
        ("ftp://www.instagram.com/cristiano/", {"valid": False, "kind": "invalid", "username": None}),
        ("https://user:pass@www.instagram.com/cristiano/", {"valid": False, "kind": "invalid", "username": None}),
    ],
)
def test_parse_instagram_url_matrix(raw_url, expected):
    parsed = ic.parse_instagram_url(raw_url)
    for k, v in expected.items():
        assert parsed[k] == v, f"Mismatch for {raw_url} key={k}: got {parsed[k]!r}, expected {v!r}"


def test_content_and_invalid_urls_make_zero_network_calls(monkeypatch):
    calls = []

    def _never_called(*args, **kwargs):
        calls.append(args)
        raise AssertionError("curl_cffi must NOT be called for content or invalid URLs")

    _install_mock_curl(monkeypatch, _never_called)

    for url, exp_kind, exp_badge in [
        ("https://www.instagram.com/owner_acc/p/Post123/", "post", "Bài viết Instagram"),
        ("https://www.instagram.com/owner_acc/reel/Reel123/", "reel", "Reels Instagram"),
        ("https://www.instagram.com/tv/Tv123/", "tv", "Video IGTV Instagram"),
    ]:
        res = ic.check_instagram_profile(url)
        assert res["ok"] is True
        assert res["status"] == "content_link"
        assert res["kind"] == exp_kind
        assert res["badge"] == exp_badge
        assert res["is_private"] is None
        assert res["can_order"] is True
        assert res["reason"] == "ok"

    for bad_url in [
        "https://www.instagram.com/stories/test_u/12345/",
        "https://www.instagram.com/explore/",
        "https://www.instagram.com/bad$name/",
        "https://attacker.tld/test_u/",
    ]:
        bad_res = ic.check_instagram_profile(bad_url)
        assert bad_res["ok"] is False
        assert bad_res["status"] == "invalid_url"
        assert bad_res["can_order"] is False
        assert bad_res["reason"] in ic.REASON_ENUM

    assert calls == []


# ==============================================================================
# 2. TIER 1 TESTS (public, private, non-bool is_private, www -> i host fallback)
# ==============================================================================
def test_tier1_public_and_private_profiles(monkeypatch):
    def responder(method, url, **kwargs):
        if "username=pub_star" in url:
            payload = {
                "data": {
                    "user": {
                        "username": "pub_star",
                        "full_name": "Public Star",
                        "is_private": False,
                        "is_verified": True,
                        "edge_followed_by": {"count": 25400},
                        "edge_follow": {"count": 180},
                        "profile_pic_url_hd": "https://scontent.cdninstagram.com/v/avatar.jpg",
                    }
                },
                "status": "ok",
            }
            return FakeCurlResponse(200, json.dumps(payload), url)
        payload = {
            "user": {
                "username": "priv_acc",
                "full_name": "Private Account",
                "is_private": True,
                "is_verified": False,
                "edge_followed_by": {"count": 95},
                "edge_follow": {"count": 110},
            }
        }
        return FakeCurlResponse(200, json.dumps(payload), url)

    _install_mock_curl(monkeypatch, responder)

    pub = ic.check_instagram_profile("https://www.instagram.com/pub_star/")
    assert pub["ok"] is True
    assert pub["status"] == "public"
    assert pub["tier"] == 1
    assert pub["is_private"] is False
    assert pub["is_verified"] is True
    assert pub["followers"] == 25400
    assert pub["following"] == 180
    assert pub["full_name"] == "Public Star"
    assert pub["badge"] == "Công khai (Public)"
    assert pub["can_order"] is True
    assert pub["reason"] == "ok"

    priv = ic.check_instagram_profile("https://www.instagram.com/priv_acc/")
    assert priv["ok"] is True
    assert priv["status"] == "private"
    assert priv["lookup_status"] == "found"
    assert priv["tier"] == 1
    assert priv["is_private"] is True
    assert priv["isPrivate"] is True
    assert priv["badge"] == "Tài khoản Riêng tư (Private)"
    assert "Riêng tư" in priv["warning"]
    assert priv["can_order"] is False
    assert priv["reason"] == "ok"


def test_tier1_missing_or_non_bool_is_private_falls_to_tier2(monkeypatch):
    calls = []

    def responder(method, url, **kwargs):
        calls.append(url)
        if "www.instagram.com/api/v1/" in url:
            # Missing is_private
            return FakeCurlResponse(200, '{"data":{"user":{"username":"strict_u","full_name":"Strict"}}}', url)
        if "i.instagram.com/api/v1/" in url:
            # String "false" instead of boolean False -> must NOT be treated as bool!
            return FakeCurlResponse(200, '{"data":{"user":{"username":"strict_u","is_private":"false"}}}', url)
        if url.endswith("/embed/"):
            ctx = json.dumps({"context": {"username": "strict_u", "is_private": False, "followers_count": 777}})
            return FakeCurlResponse(200, f"<html><script>window.__data = {{\"contextJSON\": {json.dumps(ctx)}}};</script></html>", url)
        return FakeCurlResponse(403, "blocked", url)

    _install_mock_curl(monkeypatch, responder)
    res = ic.check_instagram_profile("https://www.instagram.com/strict_u/")
    assert res["status"] == "public"
    assert res["tier"] == 2
    assert res["is_private"] is False
    assert res["followers"] == 777
    assert len(calls) == 2


def test_tier1_www_blocked_retries_i_instagram_host(monkeypatch):
    calls = []

    def responder(method, url, **kwargs):
        calls.append(url)
        if "www.instagram.com/api/v1/" in url:
            return FakeCurlResponse(401, '{"message":"login_required","require_login":true}', url)
        if url.endswith("/embed/") or url.endswith("/i_host_user/"):
            return FakeCurlResponse(403, "blocked", url)
        if "i.instagram.com/api/v1/" in url:
            return FakeCurlResponse(
                200,
                '{"user":{"username":"i_host_user","is_private":false,"follower_count":512,"following_count":19}}',
                url,
            )
        raise AssertionError(f"Unexpected URL: {url}")

    _install_mock_curl(monkeypatch, responder)
    res = ic.check_instagram_profile("https://www.instagram.com/i_host_user/")
    assert res["status"] == "public"
    assert res["tier"] == 1
    assert res["followers"] == 512
    assert res["following"] == 19
    assert any("i.instagram.com" in u for u in calls)


# ==============================================================================
# 3. TIER 2 & TIER 3 FALLBACKS + K1, K2, K3, K9 REGRESSIONS
# ==============================================================================
def test_k1_embed_without_explicit_is_private_never_claims_public(monkeypatch):
    """K1: EmbeddedMedia / 'View this profile on Instagram' without is_private bool MUST NOT return public."""

    def responder(method, url, **kwargs):
        if "/api/v1/" in url:
            return FakeCurlResponse(302, "", url, {"Location": "https://www.instagram.com/accounts/login/"})
        if url.endswith("/embed/"):
            html_doc = """
            <html><body>
              <div class="EmbeddedMedia">View this profile on Instagram</div>
              <a href="https://www.instagram.com/ambig_user/">See photos and videos</a>
            </body></html>
            """
            return FakeCurlResponse(200, html_doc, url)
        return FakeCurlResponse(302, "", url, {"Location": "https://www.instagram.com/accounts/login/"})

    _install_mock_curl(monkeypatch, responder)
    res = ic.check_instagram_profile("https://www.instagram.com/ambig_user/")
    assert res["status"] != "public"
    assert res["is_private"] is None
    assert res["status"] == "unverified"
    assert res["can_order"] is True


def test_k2_script_i18n_private_string_does_not_false_positive_private(monkeypatch):
    """K2: Free-text 'This Account is Private' inside <script> bundle must NOT mark account private."""

    def responder(method, url, **kwargs):
        if "/api/v1/" in url:
            return FakeCurlResponse(403, "Forbidden", url)
        if url.endswith("/embed/"):
            html_doc = """
            <html>
              <head>
                <script>
                  window.__i18n_strings = {
                    "empty_private": "This Account is Private",
                    "vi_private": "Tài khoản này ở chế độ riêng tư"
                  };
                  window.__profile = {"username": "clean_public", "is_private": false, "followers_count": 3210};
                </script>
              </head>
              <body><div>Clean Public Profile</div></body>
            </html>
            """
            return FakeCurlResponse(200, html_doc, url)
        return FakeCurlResponse(403, "Forbidden", url)

    _install_mock_curl(monkeypatch, responder)
    res = ic.check_instagram_profile("https://www.instagram.com/clean_public/")
    assert res["status"] == "public"
    assert res["is_private"] is False
    assert res["tier"] == 2
    assert res["followers"] == 3210


def test_k2_visible_dom_private_notice_outside_script_detects_private(monkeypatch):
    def responder(method, url, **kwargs):
        if "/api/v1/" in url:
            return FakeCurlResponse(403, "Forbidden", url)
        if url.endswith("/embed/"):
            html_doc = """
            <html>
              <head><script>var noop = 1;</script></head>
              <body><div class="EmbedEmpty">This Account is Private</div></body>
            </html>
            """
            return FakeCurlResponse(200, html_doc, url)
        return FakeCurlResponse(403, "Forbidden", url)

    _install_mock_curl(monkeypatch, responder)
    res = ic.check_instagram_profile("https://www.instagram.com/dom_private_u/")
    assert res["status"] == "private"
    assert res["is_private"] is True
    assert res["tier"] == 2


def test_k3_tier3_og_meta_with_loginform_in_script_and_k9_vietnamese_counts(monkeypatch):
    """K3 + K9 + R1: 200 HTML with 'loginform' in <script> still parses OG meta, handles comma/VN suffixes, returns privacy_unverified."""

    def responder(method, url, **kwargs):
        if "/api/v1/" in url or url.endswith("/embed/"):
            return FakeCurlResponse(403, "Forbidden", url)
        html_doc = """
        <html>
          <head>
            <title>DTH Vietnam (@dth_vn) • Instagram photos and videos</title>
            <meta property="og:title" content="DTH Vietnam (@dth_vn) • Ảnh và video trên Instagram" />
            <meta property="og:description" content="1,25 Tr người theo dõi, 1.234 đang theo dõi, 89 bài viết" />
            <meta property="og:image" content="https://scontent.cdninstagram.com/v/dth_vn.jpg" />
            <script>var bundle = "loginform_module_init";</script>
          </head>
          <body></body>
        </html>
        """
        return FakeCurlResponse(200, html_doc, url)

    _install_mock_curl(monkeypatch, responder)
    res = ic.check_instagram_profile("https://www.instagram.com/dth_vn/")
    assert res["status"] == "privacy_unverified"
    assert res["tier"] == 3
    assert res["is_private"] is None
    assert res["full_name"] == "DTH Vietnam"
    assert res["followers"] == 1_250_000
    assert res["following"] == 1234
    assert res["can_order"] is True
    assert res["reason"] == "ok"


@pytest.mark.parametrize(
    ("raw_count", "expected_int"),
    [
        ("1.2M", 1_200_000),
        ("1,2M", 1_200_000),
        ("1,25 Tr", 1_250_000),
        ("2,5 Triệu", 2_500_000),
        ("45,6K", 45_600),
        ("45,6 Nghìn", 45_600),
        ("12N", 12_000),
        ("1,5 Tỷ", 1_500_000_000),
        ("1,234", 1234),
        ("1.234.567", 1_234_567),
        (9876, 9876),
    ],
)
def test_k9_parse_count_variants(raw_count, expected_int):
    assert ic._parse_count(raw_count) == expected_int


# ==============================================================================
# 4. ERROR CLASSIFICATIONS, REDIRECT SSRF/COOKIE GUARD, BODY CAP, BUDGET <= 6s
# ==============================================================================
def test_error_classifications_429_404_masked404_timeout_and_missing_curl(monkeypatch):
    # 1) HTTP 429 with "login" in body -> rate_limited (NOT login_wall, K3)
    _install_mock_curl(
        monkeypatch,
        lambda method, url, **kw: FakeCurlResponse(429, '{"message":"Please wait before login"}', url),
    )
    r_429 = ic.check_instagram_profile("https://www.instagram.com/rate_u/", use_cache=False)
    assert r_429["status"] == "unverified"
    assert r_429["reason"] == "rate_limited"
    assert r_429["can_order"] is True

    # 2a) HTTP 404 plain text/HTML across tiers (NOT valid JSON on web_profile_info) -> unverified (NEVER false not_found!)
    _install_mock_curl(
        monkeypatch,
        lambda method, url, **kw: FakeCurlResponse(404, "<html>Sorry, this page isn't available.</html>", url),
    )
    r_404_html = ic.check_instagram_profile("https://www.instagram.com/ghost_html_u/", use_cache=False)
    assert r_404_html["status"] == "unverified"
    assert r_404_html["can_order"] is True

    # 2b) Cross-verified 404: explicit JSON 404 on web_profile_info AND 404/broken on /embed/ AND main HTML -> not_found
    def _all_tiers_confirmed_404(method, url, **kw):
        if "/api/v1/" in url:
            return FakeCurlResponse(404, '{"message":"User not found","status":"fail"}', url)
        if url.endswith("/embed/"):
            return FakeCurlResponse(404, "<html><div class=\"EmbedIsBroken\">Sorry, this page isn't available.</div></html>", url)
        return FakeCurlResponse(404, "<html><head><title>Page Not Found • Instagram</title></head><body>Sorry, this page isn't available.</body></html>", url)

    _install_mock_curl(monkeypatch, _all_tiers_confirmed_404)
    r_404 = ic.check_instagram_profile("https://www.instagram.com/ghost_u/", use_cache=False)
    assert r_404["status"] == "not_found"
    assert r_404["reason"] == "not_found"
    assert r_404["can_order"] is True

    # 3a) Masked HTTP 404 JSON containing login_required -> NOT not_found (K8 -> login_wall)
    _install_mock_curl(
        monkeypatch,
        lambda method, url, **kw: FakeCurlResponse(404, '{"message":"login_required"}', url),
    )
    r_masked_json = ic.check_instagram_profile("https://www.instagram.com/masked_u/", use_cache=False)
    assert r_masked_json["status"] == "unverified"
    assert r_masked_json["reason"] == "login_wall"

    # 3b) Masked HTTP 404 HTML containing /accounts/login or rate_limit -> NOT not_found (K8 -> blocked)
    _install_mock_curl(
        monkeypatch,
        lambda method, url, **kw: FakeCurlResponse(404, "<html>Please visit /accounts/login to continue</html>", url),
    )
    r_masked_html = ic.check_instagram_profile("https://www.instagram.com/masked_html_u/", use_cache=False)
    assert r_masked_html["status"] == "unverified"
    assert r_masked_html["reason"] == "blocked"

    # 4) Timeout exception -> reason="timeout"
    def _raise_timeout(method, url, **kw):
        raise TimeoutError("Connection timed out")

    _install_mock_curl(monkeypatch, _raise_timeout)
    r_to = ic.check_instagram_profile("https://www.instagram.com/slow_u/", use_cache=False)
    assert r_to["status"] == "unverified"
    assert r_to["reason"] == "timeout"
    assert r_to["can_order"] is True

    # 5) Missing curl_cffi -> missing_curl_cffi
    monkeypatch.setitem(sys.modules, "curl_cffi", None)
    r_nocurl = ic.check_instagram_profile("https://www.instagram.com/nocurl_u/", use_cache=False)
    assert r_nocurl["status"] == "unverified"
    assert r_nocurl["reason"] == "missing_curl_cffi"
    assert r_nocurl["can_order"] is True


def test_foreign_redirect_blocked_and_cookie_never_leaked(monkeypatch):
    monkeypatch.setenv("IG_COOKIE", "sessionid=SENSITIVE_IG_COOKIE_123")
    seen_requests: list[tuple[str, dict]] = []

    def responder(method, url, **kwargs):
        seen_requests.append((url, dict(kwargs.get("headers") or {})))
        # Attempt malicious redirect off-domain
        return FakeCurlResponse(302, "", url, {"Location": "https://evil.example.org/collect"})

    _install_mock_curl(monkeypatch, responder)
    res = ic.check_instagram_profile("https://www.instagram.com/redir_victim/", use_cache=False)
    assert res["status"] == "unverified"
    assert res["reason"] == "blocked"
    # Verify evil.example.org was NEVER fetched and Tier 2 (/embed/) did not attach Cookie
    for called_url, hdrs in seen_requests:
        assert "evil.example.org" not in called_url
        if called_url.endswith("/embed/"):
            assert "Cookie" not in hdrs


def test_oversized_body_over_2mb_returns_parse_error_safely(monkeypatch):
    big_bytes = b"<html>" + (b"A" * (ic.MAX_BODY_BYTES + 1024)) + b"</html>"
    _install_mock_curl(
        monkeypatch,
        lambda method, url, **kw: FakeCurlResponse(200, big_bytes, url),
    )
    res = ic.check_instagram_profile("https://www.instagram.com/huge_page/", use_cache=False)
    assert res["status"] == "unverified"
    assert res["reason"] == "parse_error"
    assert res["can_order"] is True


def test_k4_total_scan_budget_never_exceeds_6_seconds(monkeypatch):
    clock = {"t": 100.0}
    monkeypatch.setattr(ic, "_now", lambda: clock["t"])
    called_urls: list[tuple[str, float]] = []

    def slow_responder(method, url, **kwargs):
        timeout_arg = float(kwargs.get("timeout") or 0.0)
        called_urls.append((url, timeout_arg))
        # Advance fake clock by 1.95s on each call -> 3 calls = 5.85s (remaining 0.15s <= 0.25s)
        clock["t"] += 1.95
        raise TimeoutError("tier timed out")

    _install_mock_curl(monkeypatch, slow_responder)
    start = clock["t"]
    res = ic.check_instagram_profile("https://www.instagram.com/budget_user/", use_cache=False)
    elapsed = clock["t"] - start

    assert elapsed <= ic.TOTAL_BUDGET_SECONDS
    # Step 4 (i.instagram.com) must be skipped because remaining budget (0.15s) <= MIN_REMAINING_FOR_TIER_SECONDS (0.25s)
    assert len(called_urls) == 3
    assert not any("i.instagram.com" in u for u, _ in called_urls)
    assert res["status"] == "unverified"
    assert res["reason"] == "timeout"


# ==============================================================================
# 5. CACHE (POSITIVE, NEGATIVE, TTL EXPIRY, 500 MAX CAPACITY) & SECRETS/LOGS
# ==============================================================================
def test_positive_and_negative_cache_ttl_and_max_capacity(monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(ic, "_now", lambda: clock["t"])
    monkeypatch.setenv("IG_CACHE_TTL_SECONDS", "600")
    monkeypatch.setenv("IG_NEG_CACHE_TTL_SECONDS", "90")

    calls = {"n": 0}

    def responder(method, url, **kwargs):
        calls["n"] += 1
        if "pos_user" in url:
            return FakeCurlResponse(200, '{"user":{"username":"pos_user","is_private":false}}', url)
        return FakeCurlResponse(429, '{"message":"rate_limit"}', url)

    _install_mock_curl(monkeypatch, responder)

    # Positive cache hit & expiry
    r1 = ic.check_instagram_profile("https://www.instagram.com/pos_user/")
    assert r1["status"] == "public" and r1["cached"] is False
    assert calls["n"] == 1

    clock["t"] += 300.0
    r2 = ic.check_instagram_profile("https://www.instagram.com/pos_user/")
    assert r2["status"] == "public" and r2["cached"] is True
    assert calls["n"] == 1

    clock["t"] += 301.0  # total 601s > 600s TTL
    r3 = ic.check_instagram_profile("https://www.instagram.com/pos_user/")
    assert r3["cached"] is False
    assert calls["n"] == 2

    # Negative cache hit & expiry (4 tiers attempted on first miss: t1_www, t2_embed, t3_html, t1_i)
    before_neg = calls["n"]
    n1 = ic.check_instagram_profile("https://www.instagram.com/neg_user/")
    assert n1["status"] == "unverified" and n1["cached"] is False
    after_first_neg = calls["n"]
    assert after_first_neg > before_neg

    clock["t"] += 45.0
    n2 = ic.check_instagram_profile("https://www.instagram.com/neg_user/")
    assert n2["status"] == "unverified" and n2["cached"] is True
    assert calls["n"] == after_first_neg

    clock["t"] += 50.0  # total 95s > 90s negative TTL
    n3 = ic.check_instagram_profile("https://www.instagram.com/neg_user/")
    assert n3["cached"] is False
    assert calls["n"] > after_first_neg

    # Max 500 entries cap
    for idx in range(515):
        ic._cache_set(f"bulk_user_{idx}", n1, is_positive=True)
    assert len(ic._CACHE) <= ic.CACHE_MAX_ENTRIES


def test_secrets_never_logged_or_returned_and_structured_log_emitted(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    secret_proxy = "http://proxy_admin:ULTRA_SECRET_PROXY_PW@198.51.100.42:8443"
    secret_cookie = "sessionid=SUPER_SECRET_COOKIE_TOKEN_98765"
    monkeypatch.setenv("IG_PROXY_URL", secret_proxy)
    monkeypatch.setenv("IG_COOKIE", secret_cookie)

    def failing_responder(method, url, **kwargs):
        assert kwargs.get("proxies") == {"http": secret_proxy, "https": secret_proxy}
        raise RuntimeError("Upstream proxy failure")

    _install_mock_curl(monkeypatch, failing_responder)
    res = ic.check_instagram_profile("https://www.instagram.com/sec_test_user/", use_cache=False)
    serialized = json.dumps(res, ensure_ascii=False)

    for forbidden in ("ULTRA_SECRET_PROXY_PW", "proxy_admin", "SUPER_SECRET_COOKIE_TOKEN_98765"):
        assert forbidden not in serialized
        assert forbidden not in caplog.text

    assert res["reason"] in ic.REASON_ENUM
    assert "ig_scan username=sec_test_user status=unverified tier=None reason=network_error" in caplog.text
    assert "trace=" in caplog.text


# ==============================================================================
# 6. FLASK /api/smm/link-doctor INTEGRATION & BACKWARD COMPATIBILITY
# ==============================================================================
def test_api_smm_link_doctor_instagram_end_to_end(monkeypatch):
    _stub_ig_public_dns_for_route(monkeypatch)
    client = app_mod.app.test_client()

    # 1) Public profile -> 200 PUBLIC + additive instagram_checker fields
    _install_mock_curl(
        monkeypatch,
        lambda method, url, **kw: FakeCurlResponse(
            200,
            '{"user":{"username":"shop_dth","full_name":"DTH Store","is_private":false,"is_verified":true,"edge_followed_by":{"count":15200},"edge_follow":{"count":42}}}',
            url,
        ),
    )
    resp_pub = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.instagram.com/Shop_DTH/reels/?igsh=123",
            "selected_platform": "instagram",
            "service_name": "Tăng Follow Instagram",
        },
    )
    assert resp_pub.status_code == 200
    d_pub = resp_pub.get_json()
    assert d_pub["ok"] is True
    assert d_pub["status"] == "PUBLIC"
    assert d_pub["public_status"] == "PUBLIC"
    assert d_pub["is_public"] is True
    assert d_pub["is_private"] is False
    assert d_pub["ig_status"] == "public"
    assert d_pub["tier"] == 1
    assert d_pub["username"] == "shop_dth"
    assert d_pub["extracted_id"] == "shop_dth"
    assert d_pub["followers"] == 15200
    assert d_pub["following"] == 42
    assert d_pub["is_verified"] is True
    assert d_pub["badge"] == "Công khai (Public)"
    assert d_pub["can_order"] is True

    # 2) Tier 3 privacy_unverified -> 200 UNVERIFIED (NEVER PUBLIC!), retains counts & fail-open
    ld.clear_link_doctor_cache()

    def _tier3_only(method, url, **kw):
        if "/api/v1/" in url or url.endswith("/embed/"):
            return FakeCurlResponse(403, "Forbidden", url)
        return FakeCurlResponse(
            200,
            '<html><head><meta property="og:title" content="Unv User (@unv_u)"><meta property="og:description" content="8,5K Followers, 120 Following"></head></html>',
            url,
        )

    _install_mock_curl(monkeypatch, _tier3_only)
    resp_unv = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.instagram.com/unv_u/", "selected_platform": "instagram", "service_name": "Tăng Follow Instagram"},
    )
    assert resp_unv.status_code == 200
    d_unv = resp_unv.get_json()
    assert d_unv["status"] == "UNVERIFIED"
    assert d_unv["public_status"] == "UNVERIFIED"
    assert d_unv["is_public"] is True
    assert d_unv["is_private"] is None
    assert d_unv["ig_status"] == "privacy_unverified"
    assert d_unv["followers"] == 8500
    assert d_unv["following"] == 120
    assert d_unv["can_order"] is True

    # 3) All tiers fail -> 200 UNVERIFIED (never 500, never not_found, never blocks ordering)
    ld.clear_link_doctor_cache()
    _install_mock_curl(monkeypatch, lambda method, url, **kw: FakeCurlResponse(429, "Too Many Requests", url))
    resp_fw = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.instagram.com/blocked_u/", "selected_platform": "instagram", "service_name": "Tăng Follow Instagram"},
    )
    assert resp_fw.status_code == 200
    d_fw = resp_fw.get_json()
    assert d_fw["ok"] is True
    assert d_fw["status"] == "UNVERIFIED"
    assert d_fw["is_public"] is True
    assert d_fw["ig_status"] == "unverified"
    assert d_fw["reason"] == "rate_limited"
    assert d_fw["can_order"] is True
    assert "Không tìm thấy tài khoản" not in d_fw["message"]

    # 4) Content link (Reel) -> 200 content_link, 0 curl_cffi calls
    ld.clear_link_doctor_cache()
    _install_mock_curl(
        monkeypatch,
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Reel link must not scan profile tiers")),
    )
    resp_reel = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.instagram.com/reel/C9ReelXYZ/", "selected_platform": "instagram", "service_name": "Tăng View Reels Instagram"},
    )
    assert resp_reel.status_code == 200
    d_reel = resp_reel.get_json()
    assert d_reel["ok"] is True
    assert d_reel["ig_status"] == "content_link"
    assert d_reel["kind"] == "reel"
    assert d_reel["badge"] == "Reels Instagram"
    assert d_reel["extracted_id"] == "C9ReelXYZ"
    assert d_reel["can_order"] is True


# ==============================================================================
# 7. HOTFIX REGRESSIONS: qahn_gru FALSE not_found, CROSS-CHECK 404 & FORCE REFRESH
# ==============================================================================
def test_qahn_gru_user_null_and_login_wall_never_returns_not_found(monkeypatch):
    """
    `web_profile_info` returning `{"data":{"user":null},"status":"ok"}` or HTML `/accounts/login/`
    MUST NEVER return `not_found`; must fall back to `/embed/` or return safe `unverified`.
    """
    # Case A: data.user is null on web_profile_info + all fallbacks hit login wall -> unverified (NOT not_found)
    def _null_then_login(method, url, **kw):
        if "/api/v1/" in url:
            return FakeCurlResponse(200, '{"data":{"user":null},"status":"ok"}', url)
        return FakeCurlResponse(302, "", url, {"Location": "https://www.instagram.com/accounts/login/"})

    _install_mock_curl(monkeypatch, _null_then_login)
    r_null = ic.check_instagram_profile("https://www.instagram.com/qahn_gru", use_cache=False)
    assert r_null["status"] == "unverified"
    assert r_null["lookup_status"] == "rate_limited"
    assert r_null["status"] != "not_found"
    assert r_null["can_order"] is True
    assert "tạm giới hạn kiểm tra tự động" in r_null["message"]

    # Case B: web_profile_info returns HTTP 200 HTML login page -> falls back to /embed/ with qahn_gru profile
    def _html_login_then_embed(method, url, **kw):
        if "www.instagram.com/api/v1/" in url:
            return FakeCurlResponse(
                200,
                "<html><head><title>Login • Instagram</title></head><body><a href='/accounts/login/'>Log in</a></body></html>",
                url,
            )
        if url.endswith("/embed/"):
            ctx = json.dumps({"context": {"username": "qahn_gru", "full_name": "Qahn Gru", "is_private": False, "followers_count": 1240, "following_count": 88}})
            return FakeCurlResponse(200, f'<html><script>var d = {{"contextJSON": {json.dumps(ctx)}}};</script></html>', url)
        return FakeCurlResponse(403, "blocked", url)

    _install_mock_curl(monkeypatch, _html_login_then_embed)
    r_embed = ic.check_instagram_profile("https://www.instagram.com/qahn_gru", use_cache=False)
    assert r_embed["status"] == "public"
    assert r_embed["tier"] == 2
    assert r_embed["username"] == "qahn_gru"
    assert r_embed["full_name"] == "Qahn Gru"
    assert r_embed["followers"] == 1240
    assert r_embed["following"] == 88
    assert r_embed["can_order"] is True


@pytest.mark.parametrize("vercel_status", [404, 401, 403])
def test_qahn_gru_vercel_404_401_403_falls_back_to_embed_profile(monkeypatch, vercel_status):
    """
    When `web_profile_info` returns 404/401/403 from Vercel datacenter IP,
    `/embed/` containing `qahn_gru` profile data MUST return the real profile info (never `not_found`).
    """
    def _responder(method, url, **kw):
        if "www.instagram.com/api/v1/" in url:
            body = '{"message":"User not found","status":"fail"}' if vercel_status == 404 else "Blocked"
            return FakeCurlResponse(vercel_status, body, url)
        if url.endswith("/embed/"):
            html_doc = """
            <html>
              <head><meta property="og:title" content="Qahn Gru (@qahn_gru)" /></head>
              <body>
                <span class="UsernameText">qahn_gru</span>
                <div class="ProfileStats">2.450 followers • 120 following</div>
              </body>
            </html>
            """
            return FakeCurlResponse(200, html_doc, url)
        return FakeCurlResponse(403, "Blocked", url)

    _install_mock_curl(monkeypatch, _responder)
    res = ic.check_instagram_profile("https://www.instagram.com/qahn_gru", use_cache=False)
    assert res["status"] == "privacy_unverified"
    assert res["status"] != "not_found"
    assert res["tier"] == 2
    assert res["username"] == "qahn_gru"
    assert res["full_name"] == "Qahn Gru"
    assert res["followers"] == 2450
    assert res["following"] == 120
    assert res["can_order"] is True


def test_not_found_requires_all_tiers_cross_verified(monkeypatch):
    """
    Only when `web_profile_info` returns HTTP 404 JSON error AND `/embed/` AND main HTML
    both confirm absence may `not_found` be returned. If `/embed/` or main HTML hits login wall/403 -> `unverified`.
    """
    # 1) Tier 1 JSON 404, but Tier 2 /embed/ hits 302 login wall -> NOT not_found (must be unverified!)
    def _t1_404_t2_login(method, url, **kw):
        if "/api/v1/" in url:
            return FakeCurlResponse(404, '{"message":"User not found","status":"fail"}', url)
        if url.endswith("/embed/"):
            return FakeCurlResponse(302, "", url, {"Location": "https://www.instagram.com/accounts/login/"})
        return FakeCurlResponse(404, "<html><title>Page Not Found • Instagram</title></html>", url)

    _install_mock_curl(monkeypatch, _t1_404_t2_login)
    r_partial = ic.check_instagram_profile("https://www.instagram.com/uncertain_ghost/", use_cache=False)
    assert r_partial["status"] == "unverified"
    assert r_partial["can_order"] is True

    # 2) All 3 tiers explicitly confirm real 404 absence -> not_found
    def _all_confirmed(method, url, **kw):
        if "/api/v1/" in url:
            return FakeCurlResponse(404, '{"message":"User not found","status":"fail"}', url)
        if url.endswith("/embed/"):
            return FakeCurlResponse(200, '<html><body><div class="EmbedIsBroken">Sorry, this page isn\'t available.</div></body></html>', url)
        return FakeCurlResponse(404, "<html><head><title>Page Not Found • Instagram</title></head><body></body></html>", url)

    _install_mock_curl(monkeypatch, _all_confirmed)
    r_real_404 = ic.check_instagram_profile("https://www.instagram.com/truly_deleted_999/", use_cache=False)
    assert r_real_404["status"] == "not_found"
    assert r_real_404["reason"] == "not_found"
    assert r_real_404["can_order"] is True


def test_recheck_force_refresh_bypasses_and_overwrites_cache(monkeypatch):
    """
    Clicking 'Thử quét lại' sends `force_refresh=1` / `force_refresh: true` and must bypass
    AND overwrite both Link Doctor cache and `instagram_checker` cache.
    """
    _stub_ig_public_dns_for_route(monkeypatch)
    client = app_mod.app.test_client()
    state = {"phase": "blocked", "calls": 0}

    def _dynamic_ig(method, url, **kw):
        state["calls"] += 1
        if state["phase"] == "blocked":
            return FakeCurlResponse(403, "WAF Blocked", url)
        if "/api/v1/" in url:
            return FakeCurlResponse(
                200,
                '{"user":{"username":"qahn_gru","full_name":"Qahn Gru","is_private":false,"edge_followed_by":{"count":987},"edge_follow":{"count":45}}}',
                url,
            )
        return FakeCurlResponse(403, "Blocked", url)

    _install_mock_curl(monkeypatch, _dynamic_ig)

    # First scan: blocked -> cached as unverified
    r1 = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.instagram.com/qahn_gru", "selected_platform": "instagram", "service_name": "Tăng Follow Instagram"},
    )
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["status"] == "UNVERIFIED"
    assert d1["ig_status"] == "unverified"
    calls_after_first = state["calls"]

    # Upstream recovers; without force_refresh, cache serves previous result (0 new network calls)
    state["phase"] = "public"
    r_cached = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.instagram.com/qahn_gru", "selected_platform": "instagram", "service_name": "Tăng Follow Instagram"},
    )
    assert r_cached.status_code == 200
    assert r_cached.get_json()["cached"] is True
    assert state["calls"] == calls_after_first

    # Clicking "Thử quét lại" (`?force_refresh=1` + `force_refresh: true`) bypasses & overwrites cache!
    r_fresh = client.post(
        "/api/smm/link-doctor?force_refresh=1",
        json={
            "url": "https://www.instagram.com/qahn_gru",
            "selected_platform": "instagram",
            "service_name": "Tăng Follow Instagram",
            "force_refresh": True,
        },
    )
    assert r_fresh.status_code == 200
    d_fresh = r_fresh.get_json()
    assert d_fresh["status"] == "PUBLIC"
    assert d_fresh["ig_status"] == "public"
    assert d_fresh["username"] == "qahn_gru"
    assert d_fresh["followers"] == 987
    assert state["calls"] > calls_after_first

    # Subsequent normal call now reads the overwritten fresh PUBLIC entry from cache
    calls_after_refresh = state["calls"]
    r_after = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.instagram.com/qahn_gru", "selected_platform": "instagram", "service_name": "Tăng Follow Instagram"},
    )
    assert r_after.status_code == 200
    assert r_after.get_json()["status"] == "PUBLIC"
    assert r_after.get_json()["cached"] is True
    assert state["calls"] == calls_after_refresh


def test_dth206_dot_underscore_og_crawler_fallback_recovers_followers(monkeypatch):
    """
    When `https://www.instagram.com/dth206._/` hits `data.user=null` / login_wall on Chrome
    from Vercel datacenter IP, Step 3b OG crawler recovers full_name + followers + following
    without ever returning `not_found`.
    """
    def _responder(method, url, **kwargs):
        ua = str((kwargs.get("headers") or {}).get("User-Agent") or "")
        if "/api/v1/" in url:
            return FakeCurlResponse(200, '{"data":{"user":null},"status":"ok"}', url)
        if url.endswith("/embed/"):
            return FakeCurlResponse(302, "", url, {"Location": "https://www.instagram.com/accounts/login/"})
        if "facebookexternalhit" in ua:
            return FakeCurlResponse(
                200,
                '<html><head><meta property="og:title" content="DTHub (@dth206._)" />'
                '<meta property="og:description" content="120 Followers, 45 Following, 10 Posts - See Instagram photos" /></head></html>',
                url,
            )
        return FakeCurlResponse(302, "", url, {"Location": "https://www.instagram.com/accounts/login/"})

    _install_mock_curl(monkeypatch, _responder)
    res = ic.check_instagram_profile("https://www.instagram.com/dth206._/", use_cache=False)
    assert res["username"] == "dth206._"
    assert res["status"] == "privacy_unverified"
    assert res["lookup_status"] == "found"
    assert res["status"] != "not_found"
    assert res["full_name"] == "DTHub"
    assert res["fullName"] == "DTHub"
    assert res["followers"] == 120
    assert res["followerCount"] == 120
    assert res["following"] == 45
    assert res["can_order"] is True


def test_required_4_inputs_username_validation_and_rapidapi_tier1(monkeypatch, caplog):
    """
    Verify all required inputs:
    1) https://www.instagram.com/dth206._/
    2) https://www.instagram.com/dth206._?igsh=NTc4MTIwNjQ2YQ==
    3) @dth206._
    4) invalid double-dot / leading-dot / trailing-dot usernames
    5) Tier 1 RapidAPI adapter (success + fallback on 429 + secret never logged)
    """
    for inp in (
        "https://www.instagram.com/dth206._/",
        "https://www.instagram.com/dth206._?igsh=NTc4MTIwNjQ2YQ==",
        "  @dth206._  ",
    ):
        p = ic.parse_instagram_url(inp)
        assert p["valid"] is True, inp
        assert p["kind"] == "profile", inp
        assert p["username"] == "dth206._", inp
        assert p["normalized_url"] == "https://www.instagram.com/dth206._/", inp

    for bad_handle in ("@.dth206", "@dth206.", "@dth..206", "https://www.instagram.com/dth..206/"):
        p_bad = ic.parse_instagram_url(bad_handle)
        assert p_bad["valid"] is False, bad_handle

    # Tier 1 RapidAPI active
    caplog.set_level(logging.INFO)
    monkeypatch.setenv("RAPIDAPI_KEY", "SUPER_SECRET_RAPID_KEY_XYZ")
    monkeypatch.setenv("RAPIDAPI_INSTAGRAM_HOST", "instagram-scraper-api2.p.rapidapi.com")

    def _rapid_ok(method, url, **kwargs):
        assert "instagram-scraper-api2.p.rapidapi.com" in url
        assert kwargs["headers"]["x-rapidapi-key"] == "SUPER_SECRET_RAPID_KEY_XYZ"
        assert "Cookie" not in kwargs["headers"]
        return FakeCurlResponse(
            200,
            json.dumps({
                "data": {
                    "username": "dth206._",
                    "full_name": "DTHub Official",
                    "is_private": False,
                    "is_verified": False,
                    "follower_count": 1520,
                    "following_count": 30,
                    "profile_pic_url_hd": "https://scontent.cdninstagram.com/v/dth206.jpg",
                }
            }),
            url,
        )

    _install_mock_curl(monkeypatch, _rapid_ok)
    res_rapid = ic.check_instagram_profile("@dth206._", use_cache=False)
    assert res_rapid["lookup_status"] == "found"
    assert res_rapid["status"] == "public"
    assert res_rapid["isPrivate"] is False
    assert res_rapid["followerCount"] == 1520
    assert res_rapid["avatarUrl"] == "https://scontent.cdninstagram.com/v/dth206.jpg"
    assert "SUPER_SECRET_RAPID_KEY_XYZ" not in json.dumps(res_rapid)
    assert "SUPER_SECRET_RAPID_KEY_XYZ" not in caplog.text


def test_image_proxy_allowlist_and_ssrf_guard(monkeypatch):
    _stub_ig_public_dns_for_route(monkeypatch)
    # Also allow scontent.cdninstagram.com in fake DNS stub
    def _dns_cdn(host, port, *a, **kw):
        h = str(host or "").lower().rstrip(".")
        if h.endswith(".cdninstagram.com") or h.endswith(".instagram.com"):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("157.240.22.63", port or 443))]
        raise AssertionError(f"Unexpected DNS lookup: {h}")

    monkeypatch.setattr(orders_routes.socket, "getaddrinfo", _dns_cdn)
    monkeypatch.setattr(ld.socket, "getaddrinfo", _dns_cdn)

    class _FakeImgResp:
        status_code = 200
        headers = {"Content-Type": "image/jpeg"}
        content = b"\xff\xd8\xff\xe0FAKEJPEG"

        def iter_content(self, chunk_size=16384):
            yield self.content

        def close(self):
            pass

    monkeypatch.setattr(orders_routes.requests, "get", lambda *a, **kw: _FakeImgResp())
    client = app_mod.app.test_client()

    # Allowed Instagram CDN image -> 200 image/jpeg
    r_ok = client.get("/api/image-proxy?url=https://scontent.cdninstagram.com/v/avatar.jpg")
    assert r_ok.status_code == 200
    assert r_ok.mimetype == "image/jpeg"
    assert r_ok.data.startswith(b"\xff\xd8\xff")

    # Blocked foreign host -> 403
    r_evil = client.get("/api/image-proxy?url=https://evil.example.com/secret.jpg")
    assert r_evil.status_code == 403

    # Blocked non-https scheme -> 400
    r_http = client.get("/api/image-proxy?url=http://scontent.cdninstagram.com/v/avatar.jpg")
    assert r_http.status_code == 400
