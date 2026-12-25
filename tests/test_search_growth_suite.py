import json
import os
import re
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest
from admin_helpers import arm_admin_csrf
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod
import models
from services.indexnow import INDEXNOW_ENDPOINT, get_indexnow_key
from services.seo_pages import get_all_static_pages, get_all_tool_pages


TOOL_SLUGS = [
    "/tai-video-tiktok-khong-logo",
    "/kiem-tra-do-hot-lien-quan",
    "/lay-uid-facebook-tiktok",
    "/kiem-tra-link-cong-khai",
    "/tao-ma-qr-ca-nhan-doi-mau",
    "/tao-anh-the-locket-lien-quan",
]


@pytest.fixture
def client():
    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as test_client:
        yield test_client


def _extract_json_ld_blocks(html_text: str) -> list:
    blocks = []
    for raw in re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        raw_clean = raw.strip()
        if not raw_clean:
            continue
        parsed = json.loads(raw_clean)
        if isinstance(parsed, list):
            blocks.extend(parsed)
        elif isinstance(parsed, dict):
            if "@graph" in parsed and isinstance(parsed["@graph"], list):
                blocks.extend(parsed["@graph"])
            else:
                blocks.append(parsed)
    return blocks


def _assert_edge_1h_headers(resp, path_label: str):
    assert resp.status_code == 200, f"{path_label} returned {resp.status_code}"
    cc = resp.headers.get("Cache-Control", "")
    assert "public" in cc, f"{path_label} missing 'public' in Cache-Control: {cc!r}"
    assert "s-maxage=120" in cc, f"{path_label} missing 's-maxage=120': {cc!r}"
    assert "stale-while-revalidate=600" in cc, f"{path_label} missing SWR 600: {cc!r}"
    assert "no-store" not in cc
    assert resp.headers.get("Set-Cookie") is None
    assert not resp.headers.getlist("Set-Cookie")
    vary = resp.headers.get("Vary", "")
    assert "cookie" not in vary.lower(), f"{path_label} leaked Vary: Cookie ({vary!r})"
    assert vary == "", f"{path_label} should not emit Vary header, got {vary!r}"


def _login_admin(client, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "qa-phase13-admin-secret")
    resp = client.post("/api/admin/login", json={"password": "qa-phase13-admin-secret"})
    assert resp.status_code == 200
    arm_admin_csrf(client)
    return resp


# ==============================================================================
# 1. PUBLIC SEARCH GROWTH ROUTES: EDGE 1h CACHE, 0 SET-COOKIE, 0 VARY: COOKIE
# ==============================================================================


@pytest.mark.parametrize(
    "path",
    TOOL_SLUGS + ["/blog", "/danh-gia", "/uy-tin", "/llms.txt", "/sitemap.xml"],
)
def test_search_growth_public_routes_edge_1h_headers_no_cookie_no_vary(client, path):
    resp = client.get(path)
    _assert_edge_1h_headers(resp, path)


@pytest.mark.parametrize("tool_path", TOOL_SLUGS)
def test_six_tool_led_seo_pages_live_box_software_app_and_faq_schema(client, tool_path):
    resp = client.get(tool_path)
    _assert_edge_1h_headers(resp, tool_path)
    body = resp.get_data(as_text=True)

    assert "seo-live-tool-box" in body, f"{tool_path} missing .seo-live-tool-box"
    schemas = _extract_json_ld_blocks(body)
    types = [s.get("@type") for s in schemas if isinstance(s, dict)]
    assert "SoftwareApplication" in types, f"{tool_path} missing SoftwareApplication schema: {types}"
    assert "FAQPage" in types, f"{tool_path} missing FAQPage schema: {types}"

    sw_app = next(s for s in schemas if isinstance(s, dict) and s.get("@type") == "SoftwareApplication")
    offers = sw_app.get("offers") or {}
    assert str(offers.get("price")) == "0", f"{tool_path} SoftwareApplication price != '0': {offers}"
    assert offers.get("priceCurrency") == "VND", f"{tool_path} SoftwareApplication currency != 'VND': {offers}"


def test_all_15_static_seo_articles_render_200_with_edge_cache_and_schemas(client):
    static_pages = get_all_static_pages()
    assert len(static_pages) == 15

    for page in static_pages:
        path = f"/{page['slug']}"
        resp = client.get(path)
        _assert_edge_1h_headers(resp, path)
        body = resp.get_data(as_text=True)
        schemas = _extract_json_ld_blocks(body)
        types = [s.get("@type") for s in schemas if isinstance(s, dict)]
        assert "Article" in types, f"{path} missing Article schema: {types}"
        assert "FAQPage" in types, f"{path} missing FAQPage schema: {types}"


def test_sitemap_xml_llms_txt_and_indexnow_key_verification(client):
    # 1. IndexNow valid key file & invalid key 404
    key = get_indexnow_key()
    assert re.match(r"^[A-Za-z0-9-]{8,128}$", key)

    resp_key = client.get(f"/{key}.txt")
    _assert_edge_1h_headers(resp_key, f"/{key}.txt")
    assert resp_key.get_data(as_text=True).strip() == key

    resp_bad = client.get("/deadbeef0000wrongkey9999aaaa1111.txt")
    assert resp_bad.status_code == 404

    resp_404 = client.get("/khong-ton-tai-bai-viet-seo-qa-999999")
    assert resp_404.status_code == 404

    # 2. /sitemap.xml valid XML containing all 6 tools + 15 static articles + /blog + /danh-gia
    resp_sm = client.get("/sitemap.xml")
    _assert_edge_1h_headers(resp_sm, "/sitemap.xml")
    assert "xml" in (resp_sm.content_type or "").lower()
    root = ET.fromstring(resp_sm.get_data(as_text=True))
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text.strip() for el in root.findall("sm:url/sm:loc", ns) if el.text]
    assert len(locs) >= 25

    for slug in [p["slug"] for p in get_all_tool_pages()] + [p["slug"] for p in get_all_static_pages()]:
        assert any(loc.endswith(f"/{slug}") for loc in locs), f"Slug /{slug} missing from /sitemap.xml"
    assert any(loc.endswith("/blog") for loc in locs)
    assert any(loc.endswith("/danh-gia") for loc in locs)

    # 3. /llms.txt plain text with brand overview, zero-password commitment, 6 tools, 15 static pages
    resp_llms = client.get("/llms.txt")
    _assert_edge_1h_headers(resp_llms, "/llms.txt")
    assert "text/plain" in (resp_llms.content_type or "").lower()
    llms_text = resp_llms.get_data(as_text=True)
    assert "DTHub" in llms_text
    assert "mật khẩu" in llms_text.lower() or "otp" in llms_text.lower()
    for slug in [p["slug"] for p in get_all_tool_pages()] + [p["slug"] for p in get_all_static_pages()]:
        assert f"/{slug}" in llms_text, f"Slug /{slug} missing from /llms.txt"


# ==============================================================================
# 2. VERIFIED REVIEWS (/danh-gia & POST /api/public/reviews)
# ==============================================================================


def test_verified_reviews_zero_state_no_fake_aggregate_rating_and_submission_flow(client):
    models.init_db()
    app_mod.reset_public_review_rate_limit()

    test_order_id = "QA13REV9981"
    saved_reviews = []
    saved_other = []
    db = models.SessionLocal()
    try:
        # Back up any pre-existing Review rows so we can strictly verify 0-review state
        for r in db.query(models.Review).all():
            saved_reviews.append({
                "order_id": r.order_id,
                "service_type": r.service_type,
                "rating": r.rating,
                "comment": r.comment,
                "customer_name": r.customer_name,
                "created_at": r.created_at,
            })
        # The public summary also reads these two tables (rows may come from other tests).
        for model in (models.VerifiedReview, models.OrderPhotoReview):
            for row in db.query(model).all():
                saved_other.append((model, {c.key: getattr(row, c.key) for c in model.__table__.columns}))
            db.query(model).delete(synchronize_session=False)
        db.query(models.Review).delete(synchronize_session=False)
        db.commit()
        app_mod.invalidate_runtime_caches()

        # A. With 0 reviews, /danh-gia MUST NOT emit aggregateRating in JSON-LD
        resp_zero = client.get("/danh-gia")
        _assert_edge_1h_headers(resp_zero, "/danh-gia (0 reviews)")
        zero_html = resp_zero.get_data(as_text=True)
        zero_schemas = _extract_json_ld_blocks(zero_html)
        for sc in zero_schemas:
            assert "aggregateRating" not in sc, f"Fake aggregateRating emitted with 0 reviews: {sc}"

        # B. Create a COMPLETED order owned by 0912345678
        db.query(models.Order).filter(models.Order.order_id == test_order_id).delete(synchronize_session=False)
        order = models.Order(
            order_id=test_order_id,
            service_type="mxh",
            target="https://www.tiktok.com/@dthqa/video/1234567890",
            package_name="Tăng Tim TikTok QA",
            quantity=500,
            amount=15000,
            status="COMPLETED",
            zalo="0912345678",
            token="qa13-review-token-9981",
        )
        db.add(order)
        db.commit()

        # C. Wrong last 4 Zalo digits -> 403 Forbidden
        resp_wrong = client.post(
            "/api/public/reviews",
            json={
                "order_id": test_order_id,
                "zalo_last4": "9999",
                "rating": 5,
                "comment": "Giả mạo đánh giá",
            },
            headers={"X-Vercel-Forwarded-For": "198.51.100.71"},
        )
        assert resp_wrong.status_code == 403
        assert resp_wrong.get_json()["ok"] is False

        # D. Correct order_id + last 4 Zalo digits -> 201 Created
        resp_ok = client.post(
            "/api/public/reviews",
            json={
                "order_id": test_order_id,
                "zalo_last4": "5678",
                "rating": 5,
                "comment": "Đơn chạy nhanh, uy tín tuyệt đối!",
            },
            headers={"X-Vercel-Forwarded-For": "198.51.100.71"},
        )
        assert resp_ok.status_code == 201
        ok_data = resp_ok.get_json()
        assert ok_data["ok"] is True
        assert ok_data["review"]["rating"] == 5
        assert "0912345678" not in ok_data["review"]["zalo_masked"]
        assert "***" in ok_data["review"]["zalo_masked"]

        # E. Duplicate submission for same order -> 409 Conflict
        resp_dup = client.post(
            "/api/public/reviews",
            json={
                "order_id": test_order_id,
                "zalo_last4": "5678",
                "rating": 5,
                "comment": "Spam lần 2",
            },
            headers={"X-Vercel-Forwarded-For": "198.51.100.71"},
        )
        assert resp_dup.status_code == 409

        # F. /danh-gia now renders masked review + genuine aggregateRating in Organization JSON-LD
        resp_with = client.get("/danh-gia")
        _assert_edge_1h_headers(resp_with, "/danh-gia (>=1 review)")
        with_html = resp_with.get_data(as_text=True)
        assert "Đơn chạy nhanh, uy tín tuyệt đối!" in with_html
        assert "0912345678" not in with_html  # full phone must never leak publicly
        assert "***" in with_html

        with_schemas = _extract_json_ld_blocks(with_html)
        org = next((s for s in with_schemas if isinstance(s, dict) and s.get("@type") == "Organization"), None)
        assert org is not None, f"Missing Organization schema: {with_schemas}"
        agg = org.get("aggregateRating")
        assert isinstance(agg, dict), f"Missing aggregateRating when total_reviews >= 1: {org}"
        assert int(agg.get("reviewCount") or agg.get("ratingCount") or 0) >= 1
        assert float(agg["ratingValue"]) == 5.0
    finally:
        # Clean up test Review + test Order and restore any pre-existing reviews
        db.rollback()
        db.query(models.Review).filter(models.Review.order_id == test_order_id).delete(synchronize_session=False)
        db.query(models.Order).filter(models.Order.order_id == test_order_id).delete(synchronize_session=False)
        for item in saved_reviews:
            db.add(models.Review(**item))
        for model, values in saved_other:
            db.add(model(**values))
        db.commit()
        db.close()
        app_mod.invalidate_runtime_caches()


# ==============================================================================
# 3. ADMIN SEO STUDIO (/admin/seo & /api/admin/seo/*)
# ==============================================================================


def test_admin_seo_endpoints_require_authentication(client):
    assert client.get("/api/admin/seo/overview").status_code == 401
    assert client.post("/api/admin/seo/articles", json={"h1_title": "Test"}).status_code == 401
    assert client.post("/api/admin/seo/settings", json={"google_site_verification": "abc"}).status_code == 401
    assert client.post("/api/admin/seo/ping-indexnow", json={}).status_code == 401


def test_admin_seo_cms_crud_xss_sanitization_sitemap_llms_and_indexnow(client, monkeypatch):
    _login_admin(client, monkeypatch)

    # 1. Admin SEO HTML page & overview API
    page_resp = client.get("/admin/seo")
    assert page_resp.status_code == 200
    page_html = page_resp.get_data(as_text=True)
    assert 'id="seoArticleForm"' in page_html
    assert 'id="seoScoreMeter"' in page_html
    assert 'id="seoUrlsTable"' in page_html

    ov_resp = client.get("/api/admin/seo/overview")
    assert ov_resp.status_code == 200
    ov = ov_resp.get_json()
    assert ov["ok"] is True
    assert len(ov["tool_pages"]) == 6
    assert len(ov["static_pages"]) == 15

    # 2. Reserved & built-in slug rejection -> 400
    for reserved in ("admin", "privacy", "blog", "danh-gia", "tai-video-tiktok-khong-logo"):
        r_res = client.post(
            "/api/admin/seo/articles",
            json={"h1_title": "Reserved Test", "slug": reserved, "category": "mxh"},
        )
        assert r_res.status_code == 400, f"Reserved slug {reserved!r} was not rejected with 400"

    # 3. Create dynamic SEO article with Vietnamese H1 & XSS payload -> 201
    created_id = None
    expected_slug = "huong-dan-tang-tim-tiktok-an-toan-qa-phase-13"
    xss_html = (
        '<h2>1. Quy trình an toàn</h2>'
        '<p>DTH Portal hỗ trợ tăng tim TikTok tự động không cần mật khẩu.</p>'
        '<script>alert("xss-p13")</script>'
        '<img src=x onerror=alert("img-xss")>'
        '<a href="javascript:alert(1)">Link doc hai</a>'
        '<a href="https://dth206.vercel.app/privacy">Chính sách</a>'
    )
    try:
        r_create = client.post(
            "/api/admin/seo/articles",
            json={
                "h1_title": "Hướng Dẫn Tăng Tim TikTok An Toàn QA Phase 13",
                "category": "mxh",
                "primary_keyword": "tăng tim tiktok",
                "meta_title": "Hướng Dẫn Tăng Tim TikTok An Toàn QA Phase 13 | DTH Portal",
                "meta_description": "Hướng dẫn chi tiết cách tăng tim TikTok an toàn, không cần mật khẩu, bảo hành minh bạch tại DTH Portal 2026.",
                "content_html": xss_html,
                "faqs": [
                    {"q": "Tăng tim TikTok có cần mật khẩu không?", "a": "Tuyệt đối không, chỉ cần dán link video công khai."},
                    {"q": "Bao lâu thì đơn bắt đầu chạy?", "a": "Hệ thống tự động chạy ngay sau khi xác nhận VietQR."},
                ],
                "cta_label": "Tăng Tim TikTok Ngay",
                "cta_url": "/?tab=mxh",
                "is_published": True,
            },
        )
        assert r_create.status_code == 201, f"Create failed: {r_create.get_json()}"
        created = r_create.get_json()
        assert created["ok"] is True
        art = created["article"]
        created_id = art["id"]
        assert art["slug"] == expected_slug

        # Sanitization verified in API payload
        assert "<script" not in art["content_html"].lower()
        assert "onerror" not in art["content_html"].lower()
        assert "javascript:" not in art["content_html"].lower()

        # Duplicate slug rejected with 409
        r_dup = client.post(
            "/api/admin/seo/articles",
            json={
                "h1_title": "Hướng Dẫn Tăng Tim TikTok An Toàn QA Phase 13",
                "category": "mxh",
            },
        )
        assert r_dup.status_code == 409

        # Live GET /<slug> -> 200, Edge 1h cache, H1, FAQPage JSON-LD, 0 XSS payloads
        r_live = client.get(f"/{expected_slug}")
        _assert_edge_1h_headers(r_live, f"/{expected_slug}")
        live_html = r_live.get_data(as_text=True)
        assert "Hướng Dẫn Tăng Tim TikTok An Toàn QA Phase 13" in live_html
        assert 'alert("xss-p13")' not in live_html
        assert "onerror=" not in live_html.lower()
        assert "javascript:alert" not in live_html.lower()
        live_schemas = _extract_json_ld_blocks(live_html)
        assert "FAQPage" in [s.get("@type") for s in live_schemas if isinstance(s, dict)]

        # Appears in /sitemap.xml and /llms.txt
        sm_xml = client.get("/sitemap.xml").get_data(as_text=True)
        assert f"/{expected_slug}" in sm_xml
        llms_txt = client.get("/llms.txt").get_data(as_text=True)
        assert f"/{expected_slug}" in llms_txt

        # 4. PUT /api/admin/seo/articles/<id> updates cleanly
        r_upd = client.put(
            f"/api/admin/seo/articles/{created_id}",
            json={
                "h1_title": "Hướng Dẫn Tăng Tim TikTok Đã Cập Nhật QA 13",
                "slug": expected_slug,
                "category": "mxh",
                "content_html": "<h2>Cập nhật</h2><p>Nội dung mới sạch</p><script>bad()</script>",
                "is_published": True,
            },
        )
        assert r_upd.status_code == 200
        upd_html = client.get(f"/{expected_slug}").get_data(as_text=True)
        assert "Hướng Dẫn Tăng Tim TikTok Đã Cập Nhật QA 13" in upd_html
        assert "<script>bad()</script>" not in upd_html

        # 5. POST /api/admin/seo/ping-indexnow (mock requests.post)
        posted_calls = []

        class _FakeResp:
            status_code = 200
            text = "OK"

        def _fake_post(url, *args, **kwargs):
            posted_calls.append({"url": url, "json": kwargs.get("json"), "headers": kwargs.get("headers")})
            return _FakeResp()

        monkeypatch.setattr(requests, "post", _fake_post)
        r_ping = client.post("/api/admin/seo/ping-indexnow", json={})
        assert r_ping.status_code == 200
        ping_data = r_ping.get_json()
        assert ping_data["ok"] is True
        assert ping_data["submitted_count"] >= 25
        assert len(posted_calls) == 1
        assert posted_calls[0]["url"] == INDEXNOW_ENDPOINT
        sent_payload = posted_calls[0]["json"]
        assert sent_payload["key"] == get_indexnow_key()
        assert sent_payload["keyLocation"].endswith(f"/{get_indexnow_key()}.txt")
        assert any(u.endswith(f"/{expected_slug}") for u in sent_payload["urlList"])

        # 6. DELETE /api/admin/seo/articles/<id> -> 200 and route returns 404
        r_del = client.delete(f"/api/admin/seo/articles/{created_id}")
        assert r_del.status_code == 200
        assert r_del.get_json()["ok"] is True
        created_id = None
        assert client.get(f"/{expected_slug}").status_code == 404
    finally:
        if created_id is not None:
            db = models.SessionLocal()
            try:
                db.query(models.SeoArticle).filter(models.SeoArticle.id == created_id).delete(synchronize_session=False)
                db.commit()
            finally:
                db.close()
            app_mod.invalidate_runtime_caches()


def test_admin_seo_gsc_and_bing_verification_meta_injected_globally_without_cookies(client, monkeypatch):
    _login_admin(client, monkeypatch)
    orig = app_mod.get_seo_verification_settings()
    orig_gsc = orig.get("google_site_verification", "")
    orig_bing = orig.get("bing_site_verification", "")

    test_gsc = "qa-p13-gsc-verify-98765"
    test_bing = "qa-p13-bing-verify-54321"
    try:
        r_save = client.post(
            "/api/admin/seo/settings",
            json={
                "google_site_verification": test_gsc,
                "bing_site_verification": test_bing,
            },
        )
        assert r_save.status_code == 200
        data = r_save.get_json()
        assert data["ok"] is True
        assert data["google_site_verification"] == test_gsc
        assert data["bing_site_verification"] == test_bing

        # Use a clean anonymous client to confirm 0 Set-Cookie & 0 Vary on public pages
        anon = app_mod.app.test_client()
        for pub_path in ("/", "/blog", "/danh-gia", "/privacy", "/tai-video-tiktok-khong-logo"):
            r = anon.get(pub_path)
            assert r.status_code == 200
            html_body = r.get_data(as_text=True)
            assert f'<meta name="google-site-verification" content="{test_gsc}">' in html_body, (
                f"Missing GSC meta on {pub_path}"
            )
            assert f'<meta name="msvalidate.01" content="{test_bing}">' in html_body, (
                f"Missing Bing meta on {pub_path}"
            )
            assert r.headers.get("Set-Cookie") is None
            assert "cookie" not in (r.headers.get("Vary") or "").lower()
    finally:
        app_mod.save_seo_verification_settings(orig_gsc, orig_bing)
        app_mod.invalidate_runtime_caches()


def test_permanent_gsc_html_file_default_meta_extraction_and_ua_cache_bypass(client, monkeypatch):
    default_token = "roR6hohrk0RCmp9QMoIUBCkUXWcSdOekoDpkd6OhdR0"

    # 1. Permanent GSC HTML file verification endpoint (200 OK, exact body, text/html; charset=utf-8)
    r_file = client.get("/google70aa8656fc0d4244.html")
    assert r_file.status_code == 200
    ct = (r_file.headers.get("Content-Type") or "").lower()
    assert "text/html" in ct and "charset=utf-8" in ct
    assert r_file.get_data(as_text=True) == "google-site-verification: google70aa8656fc0d4244.html"

    # Confirm Vercel catch-all routes /google70aa8656fc0d4244.html to Flask (immune to static excludeFiles)
    vercel_cfg = json.loads((Path(__file__).resolve().parents[1] / "vercel.json").read_text(encoding="utf-8"))
    catch_all = vercel_cfg["rewrites"][-1]
    assert re.match(rf"^{catch_all['source']}$", "/google70aa8656fc0d4244.html") is not None
    home_header_rule = next(r for r in vercel_cfg["headers"] if r.get("source") == "/")
    assert any(
        m.get("type") == "header"
        and str(m.get("key") or "").lower() == "user-agent"
        and "Google-Site-Verification" in str(m.get("value") or "")
        for m in home_header_rule.get("missing", [])
    )

    _login_admin(client, monkeypatch)
    orig = app_mod.get_seo_verification_settings()
    orig_gsc = orig.get("google_site_verification", "")
    orig_bing = orig.get("bing_site_verification", "")
    try:
        # 2. Empty DB setting -> always outputs permanent default token inside <head> before <body>
        app_mod.save_seo_verification_settings("", "")
        anon = app_mod.app.test_client()
        r_home = anon.get("/")
        assert r_home.status_code == 200
        body = r_home.get_data(as_text=True)
        head_only = body.split("</head>", 1)[0]
        expected_meta = f'<meta name="google-site-verification" content="{default_token}">'
        assert expected_meta in head_only

        # 3. User-Agent containing Google-Site-Verification bypasses old home edge cache
        r_gsc_ua = anon.get(
            "/",
            headers={"User-Agent": "Mozilla/5.0 (compatible; Google-Site-Verification/1.0)"},
        )
        assert r_gsc_ua.status_code == 200
        cc_gsc = (r_gsc_ua.headers.get("Cache-Control") or "").lower()
        assert "no-store" in cc_gsc and "s-maxage" not in cc_gsc
        assert expected_meta in r_gsc_ua.get_data(as_text=True)

        # 4. Admin pasting full <meta ... content="ABC" /> tag auto-extracts exact token
        r_meta_save = client.post(
            "/api/admin/seo/settings",
            json={
                "google_site_verification": '<meta name="google-site-verification" content="ABC_MetaTag-2026" />',
                "bing_site_verification": "<meta content='BING_Tag-99' name='msvalidate.01'>",
            },
        )
        assert r_meta_save.status_code == 200
        saved_json = r_meta_save.get_json()
        assert saved_json["ok"] is True
        assert saved_json["google_site_verification"] == "ABC_MetaTag-2026"
        assert saved_json["bing_site_verification"] == "BING_Tag-99"

        r_home_custom = anon.get("/")
        assert r_home_custom.status_code == 200
        custom_body = r_home_custom.get_data(as_text=True)
        assert '<meta name="google-site-verification" content="ABC_MetaTag-2026">' in custom_body
        assert '<meta name="msvalidate.01" content="BING_Tag-99">' in custom_body
    finally:
        restored_gsc = "" if orig_gsc == default_token else orig_gsc
        app_mod.save_seo_verification_settings(restored_gsc, orig_bing)
        app_mod.invalidate_runtime_caches()
