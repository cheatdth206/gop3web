"""QA report 2026-12-25, BUG-05: a Facebook *post* package accepted a personal-profile link.

`POST /api/mxh/order` with service 5634 ("Like 👍", category "FaceBook - Like Bài Viết")
and `https://www.facebook.com/profile.php?id=…` created an order: the check only compared
the domain. Packages that act on a post (like / comment / share) now need a link that
points at a post, video, reel or photo; follow / member / monthly packages still take profiles.
"""
import copy

import pytest

from utils import validate_mxh_link_platform

POST_LIKE = {"id": "5634", "service_id": 5634, "name": "Like 👍", "platform": "facebook", "action": "like",
             "category": "FaceBook - Like Bài Viết | Việt"}
POST_COMMENT = {"id": "54552", "service_id": 54552, "name": "Bình Luận [ Việt ]", "platform": "facebook",
                "action": "comment", "category": "FaceBook - Bình Luận"}
POST_SHARE = {"id": "23121", "service_id": 23121, "name": "Share Vip S1", "platform": "facebook", "action": "share",
              "category": "FaceBook - Share | Bài Viết"}
FOLLOW = {"id": "3227", "service_id": 3227, "name": "Theo Dõi [ Việt ]", "platform": "facebook", "action": "follow",
          "category": "FaceBook - Tăng Theo Dõi"}
MONTHLY_LIKE = {"id": "134046", "service_id": 134046, "name": "Vip Like Việt | 1 Tháng | 5 Bài/ngày",
                "platform": "facebook", "action": "like", "category": "Gói Tháng All Nền Tảng - Like Tháng | FaceBook"}
TIKTOK_LIKE = {"id": "3234", "service_id": 3234, "name": "Tim Việt", "platform": "tiktok", "action": "like",
               "category": "Tik Tok - Tăng Tim"}

PROFILE_LINKS = [
    "https://www.facebook.com/profile.php?id=100000000",
    "https://m.facebook.com/profile.php?id=100000000",
    "https://web.facebook.com/profile.php?id=100000000&sk=photos",
    "https://www.facebook.com/some.username",
    "https://www.facebook.com/some.username/",
    "https://www.facebook.com/some.username/videos",
    "https://www.facebook.com/people/Some-Name/100000000/",
    "https://www.facebook.com/",
    "facebook.com/some.username",
    "someusername",  # a bare name has no dot, so it is not read as a domain
]

POST_LINKS = [
    "https://www.facebook.com/some.username/posts/pfbid02AbCdEf",
    "https://www.facebook.com/100000000/posts/200000000",
    "https://www.facebook.com/permalink.php?story_fbid=200000000&id=100000000",
    "https://m.facebook.com/story.php?story_fbid=200000000&id=100000000",
    "https://www.facebook.com/photo/?fbid=200000000",
    "https://www.facebook.com/photo.php?fbid=200000000&set=a.1",
    "https://www.facebook.com/some.username/photos/a.1/200000000/",
    "https://www.facebook.com/some.username/videos/200000000",
    "https://www.facebook.com/reel/200000000",
    "https://www.facebook.com/watch/?v=200000000",
    "https://www.facebook.com/share/p/1AbCdEfGh/",
    "https://www.facebook.com/share/v/1AbCdEfGh/",
    "https://www.facebook.com/share/r/1AbCdEfGh/",
    "https://www.facebook.com/groups/300000000/posts/200000000/",
    "https://www.facebook.com/groups/300000000/permalink/200000000/",
    "https://www.facebook.com/stories/100000000/UzpfSVNDOjEyMw==/",
    "https://fb.watch/abCdEf/",
    "https://fb.me/abCdEf",
    "https://www.facebook.com/some.username/posts/pfbid02AbCdEf?comment_id=1&utm_source=x",
    "200000000000000",  # a bare post id ("mua bằng uid")
]


@pytest.mark.parametrize("service", [POST_LIKE, POST_COMMENT, POST_SHARE], ids=["like", "comment", "share"])
@pytest.mark.parametrize("link", PROFILE_LINKS)
def test_post_packages_reject_profile_links(service, link):
    ok, msg = validate_mxh_link_platform(link, service)
    assert not ok, link
    assert "bài viết" in msg and "trang cá nhân" in msg


@pytest.mark.parametrize("service", [POST_LIKE, POST_COMMENT, POST_SHARE], ids=["like", "comment", "share"])
@pytest.mark.parametrize("link", POST_LINKS)
def test_post_packages_still_accept_every_post_shape(service, link):
    assert validate_mxh_link_platform(link, service) == (True, "")


@pytest.mark.parametrize("service", [FOLLOW, MONTHLY_LIKE], ids=["follow", "monthly-like"])
@pytest.mark.parametrize("link", PROFILE_LINKS[:5] + ["https://www.facebook.com/people/Some-Name/100000000/"])
def test_profile_packages_keep_accepting_profile_links(service, link):
    assert validate_mxh_link_platform(link, service) == (True, "")


def test_other_platforms_and_the_domain_check_are_unchanged():
    assert validate_mxh_link_platform("https://www.tiktok.com/@someone", TIKTOK_LIKE) == (True, "")
    ok, msg = validate_mxh_link_platform("https://www.tiktok.com/@someone/video/1", POST_LIKE)
    assert not ok and "TikTok" in msg
    ok, _ = validate_mxh_link_platform("https://example.com/post/1", POST_LIKE)
    assert not ok


def _cfg():
    row = copy.deepcopy(POST_LIKE)
    row.update({"price_per_unit": 36.4, "price_per_1k": 36400, "min": 50, "max": 50000, "active": True,
                "admin_disabled": False, "is_maintenance": False, "upstream_available": True})
    return {"services_enabled": {"mxh": True}, "tangtim": {"enabled": True}, "services": [row], "featured_packages": []}


def test_order_endpoint_returns_400_for_the_reported_profile_link(monkeypatch):
    import app as app_mod

    def no_write(*a, **k):
        pytest.fail("a profile link reached pricing / an order write")

    cfg = _cfg()
    monkeypatch.setattr(app_mod, "load_config", lambda: copy.deepcopy(cfg))
    monkeypatch.setattr(app_mod, "_lookup_app_idempotent_order", lambda *a, **k: None)
    monkeypatch.setattr(app_mod, "_enforce_public_order_guards", lambda *a, **k: ("127.0.0.1", None))
    monkeypatch.setattr(app_mod, "_check_firewall_after_target_extract", lambda *a, **k: None)
    monkeypatch.setattr(app_mod, "get_services_enabled", lambda *a: cfg["services_enabled"])
    monkeypatch.setattr(app_mod, "_is_mxh_service_publicly_available", lambda *a, **k: True)
    monkeypatch.setattr(app_mod, "compute_mxh_unit_and_total", no_write)
    monkeypatch.setattr(app_mod, "generate_order_id", no_write)
    monkeypatch.setattr("services.tangtim_client.is_mxh_service_tangtim_ready", lambda *a, **k: True)
    body = {"service_id": "5634", "link": "https://www.facebook.com/profile.php?id=100000000", "quantity": 1000,
            "zalo": "0912345678", "privacy_consent": True}
    with app_mod.app.test_request_context("/api/mxh/order", method="POST", json=body):
        resp = app_mod.app.make_response(app_mod.create_mxh_order())
    assert resp.status_code == 400
    data = resp.get_json()
    assert data["success"] is False and "trang cá nhân" in data["msg"]
