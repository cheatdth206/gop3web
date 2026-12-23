import json
import socket
import urllib.parse

import pytest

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


REQUIRED_UNIFIED_KEYS = (
    "ok",
    "success",
    "raw_input",
    "clean_url",
    "canonical_url",
    "resolved_url",
    "detected_platform",
    "platform",
    "link_kind",
    "type",
    "object_id",
    "extracted_id",
    "id",
    "public_status",
    "status",
    "is_public",
    "platform_mismatch",
    "service_kind_mismatch",
    "preview",
    "message",
)


def _assert_unified_schema(d: dict):
    for key in REQUIRED_UNIFIED_KEYS:
        assert key in d, f"Missing unified schema key {key!r} in {d}"
    assert d["platform"] == d["detected_platform"]
    assert d["type"] == d["link_kind"]
    assert d["extracted_id"] == d["object_id"]
    assert d["id"] == d["object_id"]
    assert isinstance(d["preview"], dict)
    for pk in ("title", "author", "description", "thumbnail"):
        assert pk in d["preview"]
    assert d["detected_platform"] not in ("x", "ig", "fb")


def _stub_public_dns(monkeypatch):
    def _fake_dns(host, port, *a, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    monkeypatch.setattr(orders_routes.socket, "getaddrinfo", _fake_dns)
    monkeypatch.setattr(ld.socket, "getaddrinfo", _fake_dns)


def _universal_mock_http_get(url: str, **kw):
    """Deterministic offline mock server covering all 9 social platforms & shortlinks."""
    u = str(url or "")
    u_low = u.lower()

    # --- Shortlink / share redirects ---
    if "fb.watch/ljzphqhanx" in u_low:
        return _FakeResp(302, "", headers={"Location": "https://www.facebook.com/watch/?v=4651961468420355"})
    if "facebook.com/share/p/1sharecode" in u_low:
        return _FakeResp(
            302, "", headers={"Location": "https://www.facebook.com/100092597023081/posts/pfbid0ShareResolved123/"}
        )
    if "vt.tiktok.com/zsj123" in u_low:
        return _FakeResp(302, "", headers={"Location": "https://www.tiktok.com/@dthcreator/video/7345678901234567891"})
    if "vm.tiktok.com/zm8xyz" in u_low:
        return _FakeResp(302, "", headers={"Location": "https://www.tiktok.com/@dthcreator/video/7345678901234567892"})
    if "instagram.com/share/reel/abc999" in u_low:
        return _FakeResp(302, "", headers={"Location": "https://www.instagram.com/reel/C9ShareReel999/"})
    if "s.shopee.vn/xyz" in u_low:
        return _FakeResp(302, "", headers={"Location": "https://shopee.vn/ao-thun-nam-i.111.222"})
    if "vn.shp.ee/abc" in u_low:
        return _FakeResp(302, "", headers={"Location": "https://shopee.vn/tai-nghe-pro-i.333.444"})
    if "t.co/xshort1" in u_low:
        return _FakeResp(302, "", headers={"Location": "https://x.com/dth_official/status/1800000000000000555"})

    # --- YouTube ---
    if "youtube.com/oembed" in u_low:
        if "privatevid" in u_low:
            return _FakeResp(401, "Unauthorized")
        return _FakeResp(
            200,
            json.dumps(
                {
                    "title": "Official Video Title",
                    "author_name": "DTH Channel",
                    "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                }
            ),
            headers={"Content-Type": "application/json"},
        )
    if "youtube.com/@" in u_low or "youtube.com/channel/" in u_low:
        return _FakeResp(
            200,
            '<html><head><meta property="og:title" content="DTH Channel" />'
            '<meta property="og:image" content="https://yt3.googleusercontent.com/yt_avatar=s900" /></head><body>ok</body></html>',
        )

    # --- TikTok ---
    if "tiktok.com/oembed" in u_low:
        return _FakeResp(
            200,
            json.dumps(
                {
                    "type": "video",
                    "author_name": "DTH Creator",
                    "title": "Clip TikTok Public",
                    "thumbnail_url": "https://p16-sign.tiktokcdn.com/thumb.jpg",
                }
            ),
            headers={"Content-Type": "application/json"},
        )
    if "tiktok.com/@" in u_low:
        return _FakeResp(
            200,
            '<html><head><meta property="og:title" content="DTH Creator (@dthcreator)" /></head>'
            '<body><script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">'
            '{"__DEFAULT_SCOPE__":{"webapp.user-detail":{"userInfo":{"user":{"uniqueId":"dthcreator","nickname":"DTH Creator","privateAccount":false}}}}}'
            "</script></body></html>",
        )

    # --- Facebook ---
    if "facebook.com" in u_low:
        if "lockedtest" in u_low:
            return _FakeResp(
                200,
                '<html><body><script>{"initialRouteInfo":{"route":{"name":"CometErrorRoot","privacy":true}}}</script></body></html>',
            )
        return _FakeResp(
            200,
            '<html><head><meta property="og:title" content="DTH Official Facebook" />'
            '<meta property="og:description" content="Bài viết công khai trên Facebook" />'
            '<meta property="og:image" content="https://scontent.fhan2-1.fna.fbcdn.net/v/t39/real.jpg" /></head><body>ok</body></html>',
        )

    # --- Instagram ---
    if "instagram.com" in u_low:
        # Public post mocks must carry metadata bound to the requested shortcode.
        parts = urllib.parse.urlparse(str(url)).path.strip("/").split("/")
        if len(parts) >= 2 and parts[-2] in ("p", "reel", "reels", "tv"):
            kind = "reel" if parts[-2] == "reels" else parts[-2]
            canonical = f"https://www.instagram.com/{kind}/{parts[-1]}/"
            return _FakeResp(200,
                '<html><head><meta property="og:title" content="Public Instagram post" />'
                '<meta property="og:description" content="Public QA Instagram content" />'
                '<meta property="og:image" content="https://scontent.cdninstagram.com/v/ig.jpg" />'
                f'<meta property="og:url" content="{canonical}" /></head><body>Public content</body></html>')
        if "/embed/captioned/" in u_low:
            return _FakeResp(
                200,
                '<html><body><span class="UsernameText">dth_ig</span>'
                '<div class="Caption">Ảnh Instagram Công khai!</div>'
                '<img src="https://scontent.cdninstagram.com/v/ig.jpg" /></body></html>',
            )
        return _FakeResp(
            200,
            '<html><head><meta property="og:title" content="DTH IG (@dth_ig)" />'
            '<meta property="og:description" content="15K Followers, 10 Following, 80 Posts" /></head>'
            '<body>{"is_private":false}</body></html>',
        )

    # --- Threads ---
    if "threads.com" in u_low or "threads.net" in u_low:
        return _FakeResp(
            200,
            '<html><head><meta property="og:title" content="Mark Zuckerberg (@zuck) on Threads" />'
            '<meta property="og:description" content="Public Threads update" /></head><body>ok</body></html>',
        )

    # --- Twitter / X ---
    if "publish.twitter.com/oembed" in u_low:
        return _FakeResp(
            200,
            json.dumps({"author_name": "DTH X", "html": "<blockquote><p>Public X Post</p></blockquote>"}),
            headers={"Content-Type": "application/json"},
        )

    # --- Telegram ---
    if "t.me" in u_low or "telegram." in u_low:
        if "?embed=1" in u_low:
            return _FakeResp(
                200,
                '<div class="tgme_widget_message"><a class="tgme_widget_message_owner_name">DTH News</a>'
                '<div class="tgme_widget_message_text">Public Telegram Post</div></div>',
            )
        return _FakeResp(
            200,
            '<div class="tgme_page_wrap"><div class="tgme_page_title">DTH News</div>'
            '<div class="tgme_page_extra">12 500 subscribers</div></div>',
        )

    # --- Shopee ---
    if "shopee.vn" in u_low:
        if "waf403" in u_low:
            return _FakeResp(403, "Forbidden WAF")
        return _FakeResp(
            200,
            '<html><head><meta property="og:title" content="Áo Thun Nam Cotton Cao Cấp" /></head><body>ok</body></html>',
        )

    return _FakeResp(200, "<html><body>ok</body></html>")


@pytest.fixture(autouse=True)
def _reset_cache():
    ld.clear_link_doctor_cache()
    yield
    ld.clear_link_doctor_cache()


# 40 deterministic link samples across ALL 9 services!
UNIVERSAL_35PLUS_CASES = [
    # --- 1. Facebook (5) ---
    (
        "fb_pfbid_post",
        "https://www.facebook.com/100092597023081/posts/pfbid02PZ1yFPbJELv2vWizDRTz8f2C5AcAwinMCnqTwUArZgbGew2xDt9Z67zRZp9vim9ul/?",
        "facebook",
        "Tăng Like Bài Viết Facebook",
        "facebook",
        "post",
        "pfbid02PZ1yFPbJELv2vWizDRTz8f2C5AcAwinMCnqTwUArZgbGew2xDt9Z67zRZp9vim9ul",
        "PUBLIC",
        True,
    ),
    (
        "fb_watch_short",
        "https://fb.watch/LjzPHQHAnX/?",
        "facebook",
        "Tăng View Video Facebook",
        "facebook",
        "video",
        "4651961468420355",
        "PUBLIC",
        True,
    ),
    (
        "fb_share_post",
        "https://www.facebook.com/share/p/1ShareCode/",
        "facebook",
        "Tăng Like Bài Viết Facebook",
        "facebook",
        "post",
        "pfbid0ShareResolved123",
        "PUBLIC",
        True,
    ),
    (
        "fb_reel",
        "https://www.facebook.com/reel/987654321012345/",
        "facebook",
        "Tăng View Reels Facebook",
        "facebook",
        "video",
        "987654321012345",
        "PUBLIC",
        True,
    ),
    (
        "fb_profile_php_id",
        "https://www.facebook.com/profile.php?id=100049886283791",
        "facebook",
        "Tăng Follow Facebook",
        "facebook",
        "profile",
        "100049886283791",
        "PUBLIC",
        True,
    ),
    # --- 2. TikTok (7 incl. noisy Vietnamese copy-paste) ---
    (
        "tt_vt_short",
        "https://vt.tiktok.com/ZSj123/",
        "tiktok",
        "Tăng Tim Video TikTok",
        "tiktok",
        "video",
        "7345678901234567891",
        "PUBLIC",
        True,
    ),
    (
        "tt_vm_short",
        "https://vm.tiktok.com/ZM8xyz/",
        "tiktok",
        "Tăng View Video TikTok",
        "tiktok",
        "video",
        "7345678901234567892",
        "PUBLIC",
        True,
    ),
    (
        "tt_video_full",
        "https://www.tiktok.com/@dthcreator/video/7345678901234567893",
        "tiktok",
        "Tăng Tim Video TikTok",
        "tiktok",
        "video",
        "7345678901234567893",
        "PUBLIC",
        True,
    ),
    (
        "tt_photo_full",
        "https://www.tiktok.com/@dthcreator/photo/7345678901234567894",
        "tiktok",
        "Tăng Tim TikTok",
        "tiktok",
        "video",
        "7345678901234567894",
        "PUBLIC",
        True,
    ),
    (
        "tt_live",
        "https://www.tiktok.com/@dthcreator/live",
        "tiktok",
        "Tăng Mắt Live TikTok",
        "tiktok",
        "live",
        "dthcreator",
        "PUBLIC",
        True,
    ),
    (
        "tt_profile",
        "https://www.tiktok.com/@dthcreator",
        "tiktok",
        "Tăng Follow TikTok",
        "tiktok",
        "profile",
        "dthcreator",
        "PUBLIC",
        True,
    ),
    (
        "tt_noisy_vn_paste",
        "Xem ngay video này https://vt.tiktok.com/ZSj123/ cực hay",
        "tiktok",
        "Tăng Tim Video TikTok",
        "tiktok",
        "video",
        "7345678901234567891",
        "PUBLIC",
        True,
    ),
    # --- 3. YouTube (5) ---
    (
        "yt_watch",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "youtube",
        "Tăng View Video YouTube",
        "youtube",
        "video",
        "dQw4w9WgXcQ",
        "PUBLIC",
        True,
    ),
    (
        "yt_youtu_be_si",
        "https://youtu.be/dQw4w9WgXcQ?si=abc123track",
        "youtube",
        "Tăng Like Video YouTube",
        "youtube",
        "video",
        "dQw4w9WgXcQ",
        "PUBLIC",
        True,
    ),
    (
        "yt_shorts",
        "https://www.youtube.com/shorts/AbCdEf12345",
        "youtube",
        "Tăng View YouTube Shorts",
        "youtube",
        "video",
        "AbCdEf12345",
        "PUBLIC",
        True,
    ),
    (
        "yt_live",
        "https://www.youtube.com/live/XyZ98765432",
        "youtube",
        "Tăng View Live YouTube",
        "youtube",
        "video",
        "XyZ98765432",
        "PUBLIC",
        True,
    ),
    (
        "yt_channel_handle",
        "https://www.youtube.com/@DTHChannel",
        "youtube",
        "Tăng Sub Kênh YouTube",
        "youtube",
        "profile",
        "DTHChannel",
        "PUBLIC",
        True,
    ),
    # --- 4. Instagram (7) ---
    (
        "ig_post",
        "https://www.instagram.com/p/C9PostCode1/",
        "instagram",
        "Tăng Tim Bài Viết Instagram",
        "instagram",
        "post",
        "C9PostCode1",
        "PUBLIC",
        True,
    ),
    (
        "ig_reel",
        "https://www.instagram.com/reel/C9ReelCode1/",
        "instagram",
        "Tăng View Reels Instagram",
        "instagram",
        "video",
        "C9ReelCode1",
        "PUBLIC",
        True,
    ),
    (
        "ig_user_post",
        "https://www.instagram.com/dth_ig/p/C9UserPost2/",
        "instagram",
        "Tăng Tim Bài Viết Instagram",
        "instagram",
        "post",
        "C9UserPost2",
        "PUBLIC",
        True,
    ),
    (
        "ig_user_reel",
        "https://www.instagram.com/dth_ig/reel/C9UserReel2/",
        "instagram",
        "Tăng View Reels Instagram",
        "instagram",
        "video",
        "C9UserReel2",
        "PUBLIC",
        True,
    ),
    (
        "ig_share_reel",
        "https://www.instagram.com/share/reel/abc999",
        "instagram",
        "Tăng View Reels Instagram",
        "instagram",
        "video",
        "C9ShareReel999",
        "PUBLIC",
        True,
    ),
    (
        "ig_story",
        "https://www.instagram.com/stories/dth_ig/3456789012345678901/",
        "instagram",
        "Tăng View Story Instagram",
        "instagram",
        "story",
        "3456789012345678901",
        "PUBLIC",
        True,
    ),
    (
        "ig_profile_igsh",
        "https://www.instagram.com/dth_ig?igsh=MzRlODBiNWFlZA==",
        "instagram",
        "Tăng Follow Instagram",
        "instagram",
        "profile",
        "dth_ig",
        "PUBLIC",
        True,
    ),
    # --- 5. Threads (3) ---
    (
        "th_com_post",
        "https://www.threads.com/@zuck/post/C8ComPost1",
        "threads",
        "Tăng Like Bài Viết Threads",
        "threads",
        "post",
        "C8ComPost1",
        "PUBLIC",
        True,
    ),
    (
        "th_net_post",
        "https://www.threads.net/@zuck/post/C8NetPost2",
        "threads",
        "Tăng Like Bài Viết Threads",
        "threads",
        "post",
        "C8NetPost2",
        "PUBLIC",
        True,
    ),
    (
        "th_com_profile",
        "https://www.threads.com/@zuck",
        "threads",
        "Tăng Follow Threads",
        "threads",
        "profile",
        "zuck",
        "PUBLIC",
        True,
    ),
    # --- 6. Twitter / X (4 incl. t.co; strictly detected_platform == "twitter") ---
    (
        "tw_x_status",
        "https://x.com/dth_official/status/1800000000000000123",
        "twitter",
        "Tăng Like X",
        "twitter",
        "post",
        "1800000000000000123",
        "PUBLIC",
        True,
    ),
    (
        "tw_twitter_status",
        "https://twitter.com/dth_official/status/1800000000000000456",
        "twitter",
        "Tăng Like X",
        "twitter",
        "post",
        "1800000000000000456",
        "PUBLIC",
        True,
    ),
    (
        "tw_x_profile",
        "https://x.com/dth_official",
        "twitter",
        "Tăng Follow X",
        "twitter",
        "profile",
        "dth_official",
        "PUBLIC",
        True,
    ),
    (
        "tw_tco_short",
        "https://t.co/xshort1",
        "twitter",
        "Tăng Like X",
        "twitter",
        "post",
        "1800000000000000555",
        "PUBLIC",
        True,
    ),
    # --- 7. Telegram (3) ---
    (
        "tg_post",
        "https://t.me/dthnews/123",
        "telegram",
        "Tăng View Bài Viết Telegram",
        "telegram",
        "post",
        "dthnews/123",
        "PUBLIC",
        True,
    ),
    (
        "tg_channel",
        "https://t.me/dthnews",
        "telegram",
        "Tăng Member Kênh Telegram",
        "telegram",
        "profile",
        "dthnews",
        "PUBLIC",
        True,
    ),
    (
        "tg_private_invite",
        "https://t.me/+privatehash999",
        "telegram",
        "Tăng Member Kênh Telegram",
        "telegram",
        "private_invite",
        "privatehash999",
        "PRIVATE_OR_LOCKED",
        False,
    ),
    # --- 8. Shopee (5 incl. noisy Vietnamese copy-paste) ---
    (
        "sp_dash_i",
        "https://shopee.vn/sp-i.111.222",
        "shopee",
        "Tăng Tim Sản Phẩm Shopee",
        "shopee",
        "post",
        "111_222",
        "PUBLIC",
        True,
    ),
    (
        "sp_product_path",
        "https://shopee.vn/product/111/222",
        "shopee",
        "Tăng Tim Sản Phẩm Shopee",
        "shopee",
        "post",
        "111_222",
        "PUBLIC",
        True,
    ),
    (
        "sp_s_short",
        "https://s.shopee.vn/xyz",
        "shopee",
        "Tăng Tim Sản Phẩm Shopee",
        "shopee",
        "post",
        "111_222",
        "PUBLIC",
        True,
    ),
    (
        "sp_vn_shpee",
        "https://vn.shp.ee/abc",
        "shopee",
        "Tăng Tim Sản Phẩm Shopee",
        "shopee",
        "post",
        "333_444",
        "PUBLIC",
        True,
    ),
    (
        "sp_noisy_vn_paste",
        "Mua hàng Shopee https://s.shopee.vn/xyz",
        "shopee",
        "Tăng Tim Sản Phẩm Shopee",
        "shopee",
        "post",
        "111_222",
        "PUBLIC",
        True,
    ),
    # --- 9. Locket (1) ---
    (
        "locket_cam",
        "https://locket.cam/dth206",
        "locket",
        "Nâng Cấp Locket Gold",
        "locket",
        "profile",
        "dth206",
        "PUBLIC",
        True,
    ),
]


@pytest.mark.parametrize(
    "case_id,raw_input,sel_plat,svc_name,exp_plat,exp_kind,exp_oid,exp_pub_status,exp_is_public",
    UNIVERSAL_35PLUS_CASES,
    ids=[c[0] for c in UNIVERSAL_35PLUS_CASES],
)
def test_universal_9_services_link_doctor_and_extract_id(
    monkeypatch,
    case_id,
    raw_input,
    sel_plat,
    svc_name,
    exp_plat,
    exp_kind,
    exp_oid,
    exp_pub_status,
    exp_is_public,
):
    _stub_public_dns(monkeypatch)
    monkeypatch.setattr(orders_routes.requests, "get", _universal_mock_http_get)
    client = app_mod.app.test_client()

    # 1. POST /api/smm/link-doctor
    r_ld = client.post(
        "/api/smm/link-doctor",
        json={
            "url": raw_input,
            "selected_platform": sel_plat,
            "service_name": svc_name,
            "force_refresh": True,
        },
    )
    assert r_ld.status_code == 200, (case_id, r_ld.get_data(as_text=True))
    d_ld = r_ld.get_json()
    _assert_unified_schema(d_ld)
    assert d_ld["ok"] is True and d_ld["success"] is True
    assert d_ld["detected_platform"] == exp_plat
    assert d_ld["link_kind"] == exp_kind
    assert d_ld["object_id"] == exp_oid, (case_id, d_ld)
    assert d_ld["public_status"] == exp_pub_status, (case_id, d_ld)
    assert d_ld["is_public"] is exp_is_public

    # 2. GET /api/smm/extract-id?url=...
    qs = urllib.parse.urlencode({"url": raw_input, "platform": sel_plat})
    r_ex = client.get(f"/api/smm/extract-id?{qs}")
    assert r_ex.status_code == 200, (case_id, r_ex.get_data(as_text=True))
    d_ex = r_ex.get_json()
    _assert_unified_schema(d_ex)
    assert d_ex["ok"] is True and d_ex["success"] is True
    assert d_ex["detected_platform"] == exp_plat
    assert d_ex["link_kind"] == exp_kind
    assert d_ex["object_id"] == exp_oid


def test_universal_edge_cases_privacy_unverified_at_handles_schemeless_and_ssrf(monkeypatch):
    _stub_public_dns(monkeypatch)
    monkeypatch.setattr(orders_routes.requests, "get", _universal_mock_http_get)
    client = app_mod.app.test_client()

    # 1. PRIVATE_OR_LOCKED -> is_public is False across link-doctor AND check-public
    locked_fb = "https://www.facebook.com/100049886283791/posts/pfbid0LockedTest999/"
    r_lock_ld = client.post(
        "/api/smm/link-doctor",
        json={"url": locked_fb, "selected_platform": "facebook", "service_name": "Tăng Like Facebook", "force_refresh": True},
    )
    assert r_lock_ld.status_code == 200
    d_lock = r_lock_ld.get_json()
    _assert_unified_schema(d_lock)
    assert d_lock["public_status"] == "PRIVATE_OR_LOCKED"
    assert d_lock["status"] == "PRIVATE_OR_LOCKED"
    assert d_lock["is_public"] is False

    r_lock_cp = client.get(f"/api/smm/check-public?url={urllib.parse.quote(locked_fb, safe='')}")
    assert r_lock_cp.status_code == 200
    d_lock_cp = r_lock_cp.get_json()
    assert d_lock_cp["public_status"] == "PRIVATE_OR_LOCKED"
    assert d_lock_cp["is_public"] is False

    # 2. UNVERIFIED (Shopee 403 WAF) -> is_public is True (never blocks checkout!)
    waf_shopee = "https://shopee.vn/waf403-item-i.555.666"
    r_unv_ld = client.post(
        "/api/smm/link-doctor",
        json={"url": waf_shopee, "selected_platform": "shopee", "service_name": "Tăng Tim Shopee", "force_refresh": True},
    )
    assert r_unv_ld.status_code == 200
    d_unv = r_unv_ld.get_json()
    _assert_unified_schema(d_unv)
    assert d_unv["public_status"] == "UNVERIFIED"
    assert d_unv["status"] == "UNVERIFIED"
    assert d_unv["is_public"] is True

    r_unv_cp = client.get(f"/api/smm/check-public?url={urllib.parse.quote(waf_shopee, safe='')}")
    assert r_unv_cp.status_code == 200
    d_unv_cp = r_unv_cp.get_json()
    assert d_unv_cp["public_status"] == "UNVERIFIED"
    assert d_unv_cp["is_public"] is True

    # 3. @username + default_platform / is_follow_service=True
    for raw_handle, plat, expected_oid in [
        ("@dthcreator", "tiktok", "dthcreator"),
        ("dthcreator", "tiktok", "dthcreator"),
        ("@zuck", "threads", "zuck"),
        ("@dth_official", "twitter", "dth_official"),
        ("@dth206", "locket", "dth206"),
    ]:
        r_h = client.post(
            "/api/smm/link-doctor",
            json={
                "url": raw_handle,
                "selected_platform": plat,
                "service_name": f"Tăng Follow {plat}",
                "is_follow_service": True,
                "force_refresh": True,
            },
        )
        assert r_h.status_code == 200, (raw_handle, plat)
        d_h = r_h.get_json()
        _assert_unified_schema(d_h)
        assert d_h["detected_platform"] == plat
        assert d_h["link_kind"] == "profile"
        assert d_h["object_id"] == expected_oid

    # 4. Protocol-less URLs (t.me/tenkenh, youtu.be/..., threads.com/@user, locket.cam/dth206)
    for bare_url, plat, exp_kind, exp_oid in [
        ("t.me/dthnews", "telegram", "profile", "dthnews"),
        ("youtu.be/dQw4w9WgXcQ", "youtube", "video", "dQw4w9WgXcQ"),
        ("threads.com/@zuck", "threads", "profile", "zuck"),
        ("locket.cam/dth206", "locket", "profile", "dth206"),
    ]:
        r_b = client.get(f"/api/smm/extract-id?url={urllib.parse.quote(bare_url, safe='')}")
        assert r_b.status_code == 200, bare_url
        d_b = r_b.get_json()
        _assert_unified_schema(d_b)
        assert d_b["clean_url"].startswith("https://")
        assert d_b["detected_platform"] == plat
        assert d_b["link_kind"] == exp_kind
        assert d_b["object_id"] == exp_oid

    # 5. Strict SSRF blocking (IPv4 loopback/RFC1918/link-local + IPv6 ::1 / fc00::1) -> HTTP 400, ok is False
    ssrf_urls = [
        "http://127.0.0.1/admin",
        "http://192.168.1.1/router",
        "http://10.0.0.1/internal",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/secret",
        "http://[fc00::1]/private",
        "file:///etc/passwd",
        "https://evil-tiktok.com/@spoof",
    ]
    for bad in ssrf_urls:
        r1 = client.post("/api/smm/link-doctor", json={"url": bad, "selected_platform": "tiktok"})
        assert r1.status_code == 400, (bad, r1.status_code, r1.get_data(as_text=True))
        assert r1.get_json()["ok"] is False

        r2 = client.get(f"/api/smm/extract-id?url={urllib.parse.quote(bad, safe='')}")
        assert r2.status_code == 400, (bad, r2.status_code, r2.get_data(as_text=True))
        assert r2.get_json()["ok"] is False

        r3 = client.get(f"/api/smm/check-public?url={urllib.parse.quote(bad, safe='')}")
        assert r3.status_code == 400, (bad, r3.status_code, r3.get_data(as_text=True))
        assert r3.get_json()["is_public"] is False
