"""Threads link recognition, package-kind inference and real follower/like scanning (no real network)."""

from __future__ import annotations

import socket

import pytest

import app as app_mod
import routes.orders as orders_routes
import services.link_doctor as ld


class _FakeResp:
    def __init__(self, status_code: int = 200, text: str = "", headers: dict | None = None):
        self.status_code = status_code
        self._body = text.encode("utf-8")
        self.headers = dict(headers or {"Content-Type": "text/html; charset=utf-8"})

    def iter_content(self, chunk_size: int = 8192):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i : i + chunk_size]

    def close(self):
        pass


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    def _fake_dns(host, port, *a, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    monkeypatch.setattr(orders_routes.socket, "getaddrinfo", _fake_dns)
    monkeypatch.setattr(ld.socket, "getaddrinfo", _fake_dns)
    monkeypatch.delenv("RAPIDAPI_KEY", raising=False)
    ld.clear_link_doctor_cache()
    yield
    ld.clear_link_doctor_cache()


PROFILE_OG = (
    '<html><head><meta property="og:title" content="Chan Gnkiee (@chan.gnkiee__) \u2022 Threads, Say more" />'
    '<meta property="og:description" content="1,234 Followers \u2022 12 Threads \u2022 Hello. See the latest conversations with @chan.gnkiee__." />'
    '<meta property="og:image" content="https://scontent.cdninstagram.com/v/chan.jpg" /></head><body></body></html>'
)


# ------------------------------------------------------------------------------
# 1. Parser: threads.com + threads.net, POST checked before PROFILE
# ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "kind", "username", "code"),
    [
        ("https://www.threads.com/@chan.gnkiee__", "profile", "chan.gnkiee__", None),
        ("  https://www.threads.net/@chan.gnkiee__/?hl=vi  ", "profile", "chan.gnkiee__", None),
        ("https://threads.com/@dth206._?igshid=abc", "profile", "dth206._", None),
        ("https://www.threads.com/@chan.gnkiee__/post/DAbc123xyz?xmt=AQGz123", "post", "chan.gnkiee__", "DAbc123xyz"),
        ("https://www.threads.net/@chan.gnkiee__/post/DAbc123xyz", "post", "chan.gnkiee__", "DAbc123xyz"),
        ("https://www.threads.net/@chan.gnkiee__/post/DAbc123xyz/media?utm_source=x", "post", "chan.gnkiee__", "DAbc123xyz"),
        ("https://www.threads.com/t/DAbc123xyz", "post", None, "DAbc123xyz"),
        ("https://m.threads.net/post/DAbc123xyz/", "post", None, "DAbc123xyz"),
        ("https://www.threads.com/login", "unknown", None, None),
        ("https://www.threads.com/@bad..name", "unknown", None, None),
    ],
)
def test_parse_threads_url(raw, kind, username, code):
    p = ld.parse_threads_url(raw)
    assert p["link_type"] == kind
    assert p["username"] == username
    assert p["post_code"] == code
    if kind == "post":
        assert p["label"] == "Threads \u2022 B\u00e0i vi\u1ebft"
        assert p["object_id"] == code
    if kind == "profile":
        assert p["label"] == "Threads \u2022 Trang c\u00e1 nh\u00e2n"
        assert p["object_id"] == username


def test_bare_handle_and_classifier_object_id():
    assert ld.parse_threads_url("@chan.gnkiee__", allow_bare_handle=True)["username"] == "chan.gnkiee__"
    assert ld.parse_threads_url("chan.gnkiee__", allow_bare_handle=True)["link_type"] == "profile"
    import urllib.parse as up

    post_u = "https://www.threads.com/@chan.gnkiee__/post/DAbc123xyz"
    assert ld.classify_link_kind("threads", up.urlparse(post_u)) == "post"
    assert ld.extract_social_object_id(post_u, "threads") == "DAbc123xyz"
    assert ld.extract_social_object_id("https://www.threads.com/@chan.gnkiee__", "threads") == "chan.gnkiee__"
    assert ld.extract_clean_url("@chan.gnkiee__", default_platform="threads") == "https://www.threads.com/@chan.gnkiee__"


# ------------------------------------------------------------------------------
# 2. Package kind priority: explicit > UI group > name keywords
# ------------------------------------------------------------------------------
def test_infer_expected_kind_priority():
    test_pkg = "Test c\u1ea5m d\u00f9ng ( d\u00f9ng m\u1ea5t ti\u1ec1n \u0103n ban kh\u00f4ng h\u1ed7 tr\u1ee3 )"
    assert ld._ld_infer_expected_kind(service_name=test_pkg)[0] == ""
    assert ld._ld_infer_expected_kind(service_name=test_pkg, selected_group="follow")[0] == "profile"
    assert ld._ld_infer_expected_kind(service_name="T\u0103ng Follow Threads", selected_group="like")[0] == "post_or_video"
    assert ld._ld_infer_expected_kind(service_name="T\u0103ng Like", selected_group="like", target_type="profile")[0] == "profile"
    assert ld._ld_infer_expected_kind(service_name="T\u0103ng Like B\u00e0i Vi\u1ebft Threads")[0] == "post_or_video"
    assert ld._ld_infer_expected_kind(service_name="Timeline Boost")[0] == ""  # no substring false positive


# ------------------------------------------------------------------------------
# 3. Required test case 1: profile + Follow group (package "Test c\u1ea5m d\u00f9ng...")
# ------------------------------------------------------------------------------
def test_case1_profile_with_follow_group_scans_real_followers(monkeypatch):
    calls = []

    def _get(url, **kw):
        calls.append(url)
        return _FakeResp(200, PROFILE_OG)

    monkeypatch.setattr(orders_routes.requests, "get", _get)
    client = app_mod.app.test_client()
    r = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.threads.com/@chan.gnkiee__",
            "selected_platform": "threads",
            "selected_category": "test c\u1ea5m d\u00f9ng",
            "selected_group": "follow",
            "service_name": "Test c\u1ea5m d\u00f9ng ( d\u00f9ng m\u1ea5t ti\u1ec1n \u0103n ban kh\u00f4ng h\u1ed7 tr\u1ee3 )",
        },
    )
    assert r.status_code == 200
    d = r.get_json()
    assert d["status"] == "PUBLIC", d
    assert d["service_kind_mismatch"] is False
    assert d["link_kind"] == "profile"
    assert d["extracted_id"] == "chan.gnkiee__"
    assert d["lookup_status"] == "found"
    assert d["followerCount"] == 1234
    assert d["fullName"] == "Chan Gnkiee"
    assert d["isPrivate"] is False
    assert d["avatarUrl"] == "https://scontent.cdninstagram.com/v/chan.jpg"
    assert d["link_label"] == "Threads \u2022 Trang c\u00e1 nh\u00e2n"
    assert calls  # scanned


# ------------------------------------------------------------------------------
# 4. Required test case 2: profile + Like group -> mismatch (0 network)
# ------------------------------------------------------------------------------
def test_case2_profile_with_like_group_shows_mismatch(monkeypatch):
    monkeypatch.setattr(
        orders_routes.requests, "get", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("no network on mismatch"))
    )
    client = app_mod.app.test_client()
    r = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.threads.com/@chan.gnkiee__",
            "selected_platform": "threads",
            "selected_group": "like",
            "service_name": "T\u0103ng Tim B\u00e0i Vi\u1ebft Threads",
        },
    )
    d = r.get_json()
    assert d["status"] == "MISMATCH"
    assert d["service_kind_mismatch"] is True
    assert d["link_kind"] == "profile"
    assert "trang c\u00e1 nh\u00e2n (Profile)" in d["message"]

    # Reverse direction: Follow group + post link -> mismatch for post
    r2 = client.post(
        "/api/smm/link-doctor",
        json={
            "url": "https://www.threads.com/@chan.gnkiee__/post/DAbc123xyz",
            "selected_platform": "threads",
            "selected_group": "follow",
            "service_name": "Test c\u1ea5m d\u00f9ng",
        },
    )
    d2 = r2.get_json()
    assert d2["status"] == "MISMATCH"
    assert d2["link_kind"] == "post"
    assert d2["canonical_url"].startswith("https://www.threads.com/@chan.gnkiee__/post/DAbc123xyz")


# ------------------------------------------------------------------------------
# 5. Required test cases 3 & 4: post links (with ?xmt, threads.net, /t/)
# ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "post_url",
    [
        "https://www.threads.com/@chan.gnkiee__/post/DAbc123xyz?xmt=AQGz123",
        "https://www.threads.net/@chan.gnkiee__/post/DAbc123xyz",
        "https://www.threads.com/t/DAbc123xyz",
    ],
)
def test_case3_4_post_links_detected_as_post(monkeypatch, post_url):
    post_og = (
        '<html><head><meta property="og:title" content="Chan Gnkiee (@chan.gnkiee__) on Threads" />'
        '<meta property="og:description" content="B\u00e0i vi\u1ebft c\u00f4ng khai h\u00f4m nay" /></head>'
        '<body><script>{"like_count": 87}</script></body></html>'
    )
    monkeypatch.setattr(orders_routes.requests, "get", lambda url, **kw: _FakeResp(200, post_og))
    client = app_mod.app.test_client()
    r = client.post(
        "/api/smm/link-doctor",
        json={"url": post_url, "selected_platform": "threads", "selected_group": "like", "service_name": "T\u0103ng Like Threads"},
    )
    d = r.get_json()
    assert d["status"] == "PUBLIC", d
    assert d["link_kind"] == "post"
    assert d["extracted_id"] == "DAbc123xyz"
    assert d["link_label"] == "Threads \u2022 B\u00e0i vi\u1ebft"
    assert d["postCode"] == "DAbc123xyz"
    assert d["likeCount"] == 87


def test_post_without_public_like_count_never_fakes_number(monkeypatch):
    post_og = (
        '<html><head><meta property="og:title" content="Chan (@chan.gnkiee__) on Threads" />'
        '<meta property="og:description" content="N\u1ed9i dung b\u00e0i vi\u1ebft" /></head><body></body></html>'
    )
    monkeypatch.setattr(orders_routes.requests, "get", lambda url, **kw: _FakeResp(200, post_og))
    client = app_mod.app.test_client()
    d = client.post(
        "/api/smm/link-doctor",
        json={"url": "https://www.threads.com/t/DAbc123xyz", "selected_platform": "threads", "selected_group": "like"},
    ).get_json()
    assert d["status"] == "PUBLIC"
    assert d["likeCount"] is None


# ------------------------------------------------------------------------------
# 6. Private / not_found / rate_limited statuses
# ------------------------------------------------------------------------------
def test_threads_private_not_found_and_rate_limited(monkeypatch):
    client = app_mod.app.test_client()
    body_json = {"url": "https://www.threads.com/@chan.gnkiee__", "selected_platform": "threads", "selected_group": "follow"}

    monkeypatch.setattr(
        orders_routes.requests,
        "get",
        lambda url, **kw: _FakeResp(200, "<html><body>This profile is private</body></html>"),
    )
    d_priv = client.post("/api/smm/link-doctor", json=body_json).get_json()
    assert d_priv["status"] == "PRIVATE_OR_LOCKED"
    assert d_priv["lookup_status"] == "found"
    assert d_priv["isPrivate"] is True
    assert d_priv["can_order"] is False

    ld.clear_link_doctor_cache()
    monkeypatch.setattr(orders_routes.requests, "get", lambda url, **kw: _FakeResp(404, "Not Found"))
    d_nf = client.post("/api/smm/link-doctor", json=body_json).get_json()
    assert d_nf["lookup_status"] == "not_found"

    ld.clear_link_doctor_cache()
    monkeypatch.setattr(orders_routes.requests, "get", lambda url, **kw: _FakeResp(429, "Too Many Requests"))
    d_rl = client.post("/api/smm/link-doctor", json=body_json).get_json()
    assert d_rl["status"] == "UNVERIFIED"
    assert d_rl["lookup_status"] == "rate_limited"
    assert "Threads \u0111ang t\u1ea1m gi\u1edbi h\u1ea1n ki\u1ec3m tra t\u1ef1 \u0111\u1ed9ng" in d_rl["message"]
    assert d_rl["is_public"] is True


def test_threads_success_cached_180s_and_force_refresh(monkeypatch):
    calls = {"n": 0}

    def _get(url, **kw):
        calls["n"] += 1
        return _FakeResp(200, PROFILE_OG)

    monkeypatch.setattr(orders_routes.requests, "get", _get)
    client = app_mod.app.test_client()
    body_json = {"url": "https://www.threads.com/@chan.gnkiee__", "selected_platform": "threads", "selected_group": "follow"}
    client.post("/api/smm/link-doctor", json=body_json)
    assert list(ld._LINK_DOCTOR_CACHE.values())[0]["ttl"] == 180.0
    n_first = calls["n"]
    assert client.post("/api/smm/link-doctor", json=body_json).get_json()["cached"] is True
    assert calls["n"] == n_first
    client.post("/api/smm/link-doctor?force_refresh=1", json={**body_json, "forceRefresh": True})
    assert calls["n"] > n_first


def test_frontend_has_no_fake_45_120_and_threads_com_support():
    with open("static/js/vip_client_suite.js", encoding="utf-8") as fh:
        vip_js = fh.read()
    assert "baseEst" not in vip_js
    assert "\u0110ang \u1ea9n / --" in vip_js
    with open("static/js/app.js", encoding="utf-8") as fh:
        app_js = fh.read()
    assert "threads\\.(?:com|net)" in app_js
    assert "Chuy\u1ec3n sang nh\u00f3m g\u00f3i Tim / Like b\u00e0i vi\u1ebft" in app_js
    assert "T\u1ef1 l\u1ea5y trang c\u00e1 nh\u00e2n @" in app_js
    assert "selected_group: targetCtx.group" in app_js
