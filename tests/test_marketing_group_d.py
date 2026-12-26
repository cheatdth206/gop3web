"""Comprehensive test suite for Group D — Marketing & Content (#133–#144)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app as app_mod
import models
from models_growth_security import (
    BlogPost,
    CommissionRecord,
    CtvCode,
    MarketingLead,
    OnboardingQueue,
    ReferralTree,
    RewardCoupon,
    ServiceOrderReview,
    ShareEvent,
    ShortLink,
    ensure_growth_security_tables,
    reset_growth_security_tables_cache,
)
from routes.admin import issue_admin_auth_token
from services.affiliate_v2 import (
    bind_referral_parent,
    calculate_order_commissions,
    cancel_order_commissions,
    get_affiliate_dashboard_data,
    get_ctv_stats_summary,
    record_ctv_click,
)
from services.marketing_blog import (
    LIVE_PRICING_TOKEN,
    generate_blog_draft_for_service,
    reset_blog_ai_state,
)
from services.marketing_growth import (
    apply_reward_coupon,
    enqueue_onboarding_for_user,
    get_monthly_bestsellers,
    get_service_stock_status,
    opt_out_onboarding,
    process_onboarding_queue,
    reset_growth_runtime_state,
    shift_out_of_quiet_hours_vn,
    submit_verified_order_review,
)
from utils import now_gmt7


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    db_file = tmp_path / "group_d_test.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    monkeypatch.setattr(models, "engine", eng)
    monkeypatch.setattr(models, "SessionLocal", Session)
    models.Base.metadata.create_all(bind=eng)
    reset_growth_security_tables_cache()
    ensure_growth_security_tables(bind_engine=eng, force=True)
    reset_blog_ai_state()
    reset_growth_runtime_state()
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-pass-123")
    monkeypatch.setenv("HMAC_SECRET_KEY", "test-hmac-secret-key-xyz")
    monkeypatch.setenv("FEATURE_AI_SEO_BLOG_GENERATOR", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")

    client = app_mod.app.test_client()
    token = issue_admin_auth_token()
    headers = {"X-Admin-Token": token}
    yield client, headers, Session
    eng.dispose()


def _create_order(Session, order_id: str, service_type: str = "tang-follow-tiktok", amount: int = 100000, status: str = "completed", phone: str = "0912345678", username: str = "buyer1", created_at=None, user_id=None):
    db = Session()
    try:
        dt = created_at or now_gmt7()
        od = models.Order(
            order_id=order_id,
            service_type=service_type,
            package_id="pkg1",
            package_type="standard",
            package_name="Gói Test",
            amount=amount,
            amount_formatted=f"{amount:,}đ",
            status=status,
            zalo=phone,
            username=username,
            user_id=user_id,
            code=order_id,
            token=f"tok_{order_id}",
            created_at=dt,
            updated_at=dt,
        )
        db.add(od)
        db.commit()
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #133 — AI SEO Blog Generator
# ---------------------------------------------------------------------------
def test_133_blog_generate_publish_live_price_and_sitemap(isolated_env, monkeypatch):
    client, headers, Session = isolated_env

    call_count = {"n": 0}

    def fake_post(url, hdrs, body, timeout):
        call_count["n"] += 1
        assert timeout <= 11.0
        assert body["generationConfig"]["maxOutputTokens"] == 2400
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "title": "Hướng dẫn tăng follow TikTok an toàn tại DTHub",
                                        "metaDescription": "Tìm hiểu quy trình tăng follow TikTok an toàn, bảng giá minh bạch tại DTHub.",
                                        "outline": ["Giới thiệu", "Bảng giá", "Lưu ý"],
                                        "contentMd": (
                                            "## Giới thiệu dịch vụ\n"
                                            "Đây là bài hướng dẫn chi tiết cho khách hàng muốn lên top 100% và rẻ nhất.\n\n"
                                            "### Các bước thực hiện\n"
                                            "- Chọn gói phù hợp\n- Thanh toán VietQR tự động\n\n"
                                            f"{LIVE_PRICING_TOKEN}"
                                        ),
                                    },
                                    ensure_ascii=False,
                                )
                            }
                        ]
                    }
                }
            ]
        }

    # Generate via service with mock HTTP post (also verifies 7-day cache)
    payload1, st1 = generate_blog_draft_for_service("tang-follow-tiktok", admin_key="adm1", http_post=fake_post)
    assert st1 == 200 and payload1["ok"] is True
    assert payload1["post"]["status"] == "draft"
    assert payload1["post"]["slug"] != "tang-follow-tiktok"
    assert "lên top 100%" not in payload1["post"]["content_md"].lower()
    assert call_count["n"] == 1

    # Second call hits cache (no second API call)
    payload2, st2 = generate_blog_draft_for_service("tang-follow-tiktok", admin_key="adm1", http_post=fake_post)
    assert st2 == 200 and payload2["cached"] is True
    assert call_count["n"] == 1

    post_id = payload1["post"]["id"]
    slug = payload1["post"]["slug"]

    # Draft is NOT publicly visible
    r_draft = client.get(f"/blog/{slug}")
    assert r_draft.status_code == 404

    # Admin approves/publishes -> visible publicly with Article JSON-LD + live table
    r_pub = client.post(f"/api/admin/blog/posts/{post_id}/publish", headers=headers)
    assert r_pub.status_code == 200 and r_pub.get_json()["post"]["status"] == "published"

    r_live = client.get(f"/blog/{slug}")
    assert r_live.status_code == 200
    body_html = r_live.get_data(as_text=True)
    assert '"@type": "Article"' in body_html
    assert "BreadcrumbList" in body_html
    assert "blog-price-table" in body_html

    # Appears in /sitemap.xml and on /dich-vu/tang-follow-tiktok related articles
    r_sm = client.get("/sitemap.xml")
    assert f"/blog/{slug}" in r_sm.get_data(as_text=True)

    r_svc = client.get("/dich-vu/tang-follow-tiktok")
    assert r_svc.status_code == 200
    assert "Bài Viết Liên Quan" in r_svc.get_data(as_text=True)


def test_133_blog_ai_error_does_not_create_empty_draft(isolated_env, monkeypatch):
    _, _, Session = isolated_env

    def broken_post(url, hdrs, body, timeout):
        raise TimeoutError("Gemini 8s timeout")

    payload, status = generate_blog_draft_for_service("tang-follow-tiktok", admin_key="adm2", http_post=broken_post)
    assert status == 503 and payload["ok"] is False
    db = Session()
    try:
        assert db.query(BlogPost).count() == 0
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #134 — Campaign Landing Pages + A/B 50/50 + Quick Order
# ---------------------------------------------------------------------------
def test_134_landing_page_crud_ab_and_quick_order(isolated_env):
    client, headers, Session = isolated_env

    r = client.post(
        "/api/admin/landing-pages",
        headers=headers,
        json={
            "slug": "sale-tet-tiktok",
            "service_slug": "tang-follow-tiktok",
            "headline": "Ưu đãi TikTok A",
            "subheadline": "Nhanh chóng và minh bạch",
            "bullets": ["Tự động 24/7", "Hỗ trợ Zalo nhanh"],
            "faq": [{"q": "Có cần mật khẩu không?", "a": "Không cần mật khẩu."}],
            "cta_text": "Đặt ưu đãi ngay",
            "utm_default": "utm_source=fb&utm_campaign=tet",
            "variants": ["Ưu đãi TikTok A", "Ưu đãi TikTok B"],
        },
    )
    assert r.status_code == 201
    lp_id = r.get_json()["landing"]["id"]

    # Render public landing page -> noindex + canonical to service + A/B cookie set
    rv = client.get("/lp/sale-tet-tiktok")
    assert rv.status_code == 200
    assert "noindex" in rv.headers.get("X-Robots-Tag", "")
    html = rv.get_data(as_text=True)
    assert 'rel="canonical"' in html and "/dich-vu/tang-follow-tiktok" in html
    assert "Ưu đãi TikTok" in html

    # Log CTA click & submit quick order without login
    assert client.post("/api/lp/sale-tet-tiktok/click", json={"variant": "A"}).status_code == 200
    ro = client.post(
        "/api/lp/sale-tet-tiktok/order",
        json={"name": "Nguyễn Văn An", "phone": "0912345678", "note": "Cần gấp", "variant": "A", "utm": "utm_source=ads"},
    )
    assert ro.status_code == 201
    od_data = ro.get_json()
    assert od_data["status"] == "cho_xac_nhan"
    assert "lp:sale-tet-tiktok" in od_data["source"]

    # Stats reflect view, CTA click, order
    rs = client.get(f"/api/admin/landing-pages/{lp_id}/stats", headers=headers)
    st = rs.get_json()["stats"]
    assert st["views"] >= 1 and st["cta_clicks"] >= 1 and st["orders"] == 1

    # Duplicate landing page
    rdup = client.post(f"/api/admin/landing-pages/{lp_id}/duplicate", headers=headers)
    assert rdup.status_code == 201
    assert rdup.get_json()["landing"]["slug"].startswith("sale-tet-tiktok-copy")


# ---------------------------------------------------------------------------
# #135 — 2-Tier Affiliate Tree, Anti-Cycle, Anti-Fraud, Cancel -> Cancelled
# ---------------------------------------------------------------------------
def test_135_two_tier_affiliate_and_fraud_protection(isolated_env):
    client, headers, Session = isolated_env

    # Set rule: L1=10%, L2=3%, cap=50000
    r_rule = client.post(
        "/api/admin/affiliate/rules",
        headers=headers,
        json={"level1_pct": 10.0, "level2_pct": 3.0, "max_per_order": 50000},
    )
    assert r_rule.status_code == 201

    # Build chain A -> B -> C
    db = Session()
    try:
        db.add(ReferralTree(user_id="user_A", ref_code="REFA001", parent_user_id=None, level=1, phone_normalized="0901111111"))
        db.commit()
    finally:
        db.close()

    res_b, st_b = bind_referral_parent("user_B", "REFA001", phone="0902222222", client_ip="1.1.1.2")
    assert st_b == 200 and res_b["parent_user_id"] == "user_A"
    code_b = res_b["ref_code"]

    res_c, st_c = bind_referral_parent("user_C", code_b, phone="0903333333", client_ip="1.1.1.3")
    assert st_c == 200 and res_c["parent_user_id"] == "user_B"

    # Block self-referral & cycle A -> C
    _, st_self = bind_referral_parent("user_A", "REFA001")
    assert st_self == 400
    _, st_cycle = bind_referral_parent("user_A", res_c["ref_code"])
    assert st_cycle == 400

    # C completes order 200,000 -> B gets L1 (20,000), A gets L2 (6,000)
    calc = calculate_order_commissions(
        order_id="ORD-AFF-1",
        buyer_user_id="user_C",
        order_amount=200000,
        order_status="completed",
        buyer_phone="0903333333",
        buyer_ip="1.1.1.3",
    )
    assert calc["ok"] is True and len(calc["records"]) == 2
    by_user = {r["user_id"]: r for r in calc["records"]}
    assert by_user["user_B"]["level"] == 1 and by_user["user_B"]["amount"] == 20000
    assert by_user["user_A"]["level"] == 2 and by_user["user_A"]["amount"] == 6000

    # Idempotent: recalculating same order does NOT duplicate rows
    calculate_order_commissions(order_id="ORD-AFF-1", buyer_user_id="user_C", order_amount=200000, order_status="completed")
    db = Session()
    try:
        assert db.query(CommissionRecord).filter(CommissionRecord.order_id == "ORD-AFF-1").count() == 2
    finally:
        db.close()

    # Cancel order -> both lines become cancelled
    assert cancel_order_commissions("ORD-AFF-1") == 2
    dash_b = get_affiliate_dashboard_data("user_B")
    assert dash_b["summary"]["total"] == 0

    # Anti-fraud: same phone as referrer -> amount 0, status suspect
    fraud_calc = calculate_order_commissions(
        order_id="ORD-AFF-FRAUD",
        buyer_user_id="user_C",
        order_amount=100000,
        order_status="completed",
        buyer_phone="0902222222",  # same as user_B
        buyer_ip="9.9.9.9",
    )
    b_row = [r for r in fraud_calc["records"] if r["user_id"] == "user_B"][0]
    assert b_row["fraud_flag"] is True and b_row["amount"] == 0 and b_row["status"] == "suspect"

    # CSV export works
    rcsv = client.get("/api/admin/affiliate/commissions?format=csv", headers=headers)
    assert rcsv.status_code == 200 and rcsv.data.startswith(b"\xef\xbb\xbf")


# ---------------------------------------------------------------------------
# #136 — CTV Codes + First-Touch Cookie + Anti-Self-Click
# ---------------------------------------------------------------------------
def test_136_ctv_code_click_and_attribution(isolated_env):
    client, headers, Session = isolated_env

    r = client.post(
        "/api/admin/ctv",
        headers=headers,
        json={"owner_name": "Nguyễn An", "code": "AN1234", "owner_user_id": "ctv_an", "owner_ip": "10.0.0.99"},
    )
    assert r.status_code == 201 and r.get_json()["ctv"]["code"] == "AN1234"

    # Owner self-click ignored
    assert record_ctv_click("AN1234", client_ip="10.0.0.99") is False
    # External IP counts once per day (second click same IP same day ignored)
    assert record_ctv_click("AN1234", client_ip="203.0.113.5") is True
    assert record_ctv_click("AN1234", client_ip="203.0.113.5") is False

    # First-touch cookie via /r/AN1234
    rr = client.get("/r/AN1234", headers={"X-Forwarded-For": "203.0.113.6"})
    assert rr.status_code == 302
    assert "dth_ref=AN1234" in rr.headers.get("Set-Cookie", "")

    # Order attribution
    calculate_order_commissions(
        order_id="ORD-CTV-1",
        buyer_user_id="buyer_x",
        order_amount=150000,
        order_status="completed",
        ctv_code="AN1234",
    )
    stats = get_ctv_stats_summary(code="AN1234")
    assert stats["codes"][0]["clicks"] == 2
    assert stats["codes"][0]["orders"] == 1
    assert stats["codes"][0]["revenue"] == 150000


# ---------------------------------------------------------------------------
# #137 — Share Card 1080x1080 PNG & #138 Short Links + Printable A4 + #143 Share Events
# ---------------------------------------------------------------------------
def test_137_138_143_share_card_short_links_and_share_events(isolated_env):
    client, headers, Session = isolated_env

    # #137 Valid slug -> 1080x1080 PNG with 1-day cache header
    r_png = client.get("/api/share-card/tang-follow-tiktok?style=dark")
    assert r_png.status_code == 200
    assert r_png.mimetype == "image/png"
    assert "max-age=86400" in r_png.headers.get("Cache-Control", "")
    im = Image.open(BytesIO(r_png.data))
    assert im.size == (1080, 1080)

    # Unknown slug -> 404
    assert client.get("/api/share-card/khong-ton-tai-xyz").status_code == 404

    # #138 Short link creation -> 302 with UTM -> anti double-count via cookie
    r_sl = client.post(
        "/api/admin/short-links",
        headers=headers,
        json={"service_slug": "tang-follow-tiktok"},
    )
    assert r_sl.status_code == 201
    code = r_sl.get_json()["link"]["code"]
    assert len(code) == 6

    r_redir1 = client.get(f"/r/{code}")
    assert r_redir1.status_code == 302
    assert "/dich-vu/tang-follow-tiktok" in r_redir1.headers["Location"]
    assert "utm_source=qr" in r_redir1.headers["Location"]

    # Second visit in same session cookie does NOT double count
    client.get(f"/r/{code}")
    db = Session()
    try:
        sl = db.query(ShortLink).filter(ShortLink.code == code).first()
        assert sl.clicks == 1
    finally:
        db.close()

    # Printable A4 HTML and PDF download
    assert client.get("/in-ma").status_code == 200
    r_pdf = client.get("/api/admin/short-links/print.pdf", headers=headers)
    assert r_pdf.status_code == 200 and r_pdf.data.startswith(b"%PDF")

    # #143 Share event logging
    r_sh = client.post("/api/share-events", json={"slug": "tang-follow-tiktok", "channel": "telegram"})
    assert r_sh.status_code == 200
    db = Session()
    try:
        assert db.query(ShareEvent).filter(ShareEvent.channel == "telegram").count() == 1
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #139 — Leads Popup (Validation, Honeypot, Dedup 30d, Rate Limit 3/hr)
# ---------------------------------------------------------------------------
def test_139_leads_capture_dedup_honeypot_and_admin_csv(isolated_env):
    client, headers, Session = isolated_env

    # Invalid email rejected
    r_bad = client.post("/api/leads", json={"contact_type": "email", "contact": "not-an-email"})
    assert r_bad.status_code == 400

    # Valid email saved
    r_ok = client.post(
        "/api/leads",
        json={"contact_type": "email", "contact": "khach@example.com", "name": "Khách A", "source_page": "/"},
        headers={"X-Forwarded-For": "198.51.100.1"},
    )
    assert r_ok.status_code == 201

    # Duplicate within 30 days rejected with friendly message
    r_dup = client.post(
        "/api/leads",
        json={"contact_type": "email", "contact": "khach@example.com"},
        headers={"X-Forwarded-For": "198.51.100.2"},
    )
    assert r_dup.status_code == 409 and r_dup.get_json()["duplicate"] is True

    # Honeypot silently ignored without creating DB row
    r_hp = client.post(
        "/api/leads",
        json={"contact_type": "email", "contact": "bot@example.com", "website": "http://spam.bot"},
        headers={"X-Forwarded-For": "198.51.100.3"},
    )
    assert r_hp.status_code == 200
    db = Session()
    try:
        assert db.query(MarketingLead).count() == 1
    finally:
        db.close()

    # Rate limit: 3/hr per IP -> 4th request returns 429
    for i in range(3):
        client.post(
            "/api/leads",
            json={"contact_type": "zalo", "contact": f"091234560{i}"},
            headers={"X-Forwarded-For": "198.51.100.99"},
        )
    r_rl = client.post(
        "/api/leads",
        json={"contact_type": "zalo", "contact": "0912345699"},
        headers={"X-Forwarded-For": "198.51.100.99"},
    )
    assert r_rl.status_code == 429

    # Admin CSV export
    rcsv = client.get("/api/admin/leads?format=csv", headers=headers)
    assert rcsv.status_code == 200 and "khach@example.com" in rcsv.data.decode("utf-8-sig")


# ---------------------------------------------------------------------------
# #140 — Onboarding Welcome Drip (Quiet Hours VN, Cron, Stop on Completed Order)
# ---------------------------------------------------------------------------
def test_140_onboarding_drip_quiet_hours_and_order_skip(isolated_env):
    _, _, Session = isolated_env

    # 23:30 VN (16:30 UTC) -> shifted to 08:00 VN next day (01:00 UTC)
    late_vn_utc = datetime(2026, 12, 20, 16, 30, tzinfo=timezone.utc)
    shifted = shift_out_of_quiet_hours_vn(late_vn_utc)
    assert shifted.astimezone(timezone(timedelta(hours=7))).hour == 8

    # Enqueue at 10:00 VN (03:00 UTC)
    start_utc = datetime(2026, 12, 20, 3, 0, tzinfo=timezone.utc)
    ids = enqueue_onboarding_for_user(user_id="u_new_1", chat_id="999001", now_utc=start_utc)
    assert len(ids) == 4

    sent_msgs = []
    # Run cron 10 minutes later (10:10 VN) -> sends Step 0
    res0 = process_onboarding_queue(
        now_utc=start_utc + timedelta(minutes=10),
        telegram_sender=lambda cid, msg: sent_msgs.append((cid, msg)) or True,
    )
    assert res0["sent"] == 1 and len(sent_msgs) == 1

    # Simulate completed order by user -> remaining steps (1,2,3) auto-skipped
    _create_order(Session, "ORD-ONB-1", username="u_new_1", status="completed")
    res1 = process_onboarding_queue(now_utc=start_utc + timedelta(days=2))
    assert res1["skipped"] >= 1
    db = Session()
    try:
        statuses = {r.step: r.status for r in db.query(OnboardingQueue).filter(OnboardingQueue.recipient_key == "u_new_1").all()}
        assert statuses[0] == "sent"
        assert statuses[1] == "skipped"
        assert statuses[2] == "skipped"
        assert statuses[3] == "skipped"
    finally:
        db.close()


# ---------------------------------------------------------------------------
# #141 — Monthly Bestsellers & #142 Real Service Stock Slots
# ---------------------------------------------------------------------------
def test_141_142_bestsellers_and_real_stock_slots(isolated_env):
    client, headers, Session = isolated_env

    # Empty state -> "Đang cập nhật"
    r_empty = client.get("/bang-xep-hang")
    assert r_empty.status_code == 200 and "Đang cập nhật" in r_empty.get_data(as_text=True)

    # Create 6 completed orders for tiktok, 2 for locket, 3 cancelled for locket (cancelled ignored)
    for i in range(6):
        _create_order(Session, f"ORD-BS-T{i}", service_type="tang-follow-tiktok", amount=50000, status="completed")
    for i in range(2):
        _create_order(Session, f"ORD-BS-L{i}", service_type="locket-gold", amount=90000, status="completed")
    for i in range(3):
        _create_order(Session, f"ORD-BS-C{i}", service_type="locket-gold", amount=90000, status="cancelled")

    reset_growth_runtime_state()
    bs = get_monthly_bestsellers(month_offset=0, min_display_orders=5)
    assert bs["items"][0]["service_slug"] == "tang-follow-tiktok"
    assert bs["items"][0]["hide_exact_count"] is False
    assert bs["items"][1]["service_slug"] == "locket-gold"
    assert bs["items"][1]["hide_exact_count"] is True  # < 5 threshold hides exact count

    # #142 Unconfigured service returns None (hidden completely)
    assert get_service_stock_status("tang-follow-tiktok") is None

    # Configure total_slots=10 with auto_from_orders=True -> 6 completed orders => remaining 4
    r_st = client.post(
        "/api/admin/service-stock",
        headers=headers,
        json={"slug": "tang-follow-tiktok", "total_slots": 10, "auto_from_orders": True},
    )
    assert r_st.status_code == 200
    stock = r_st.get_json()["stock"]
    assert stock["remaining"] == 4 and "Chỉ còn 4 suất" in stock["message"]


# ---------------------------------------------------------------------------
# #144 — Verified Order Review + Reward Coupon + AggregateRating >= 3
# ---------------------------------------------------------------------------
def test_144_verified_review_coupon_and_aggregate_rating(isolated_env):
    client, headers, Session = isolated_env

    # Pending order cannot be reviewed
    _create_order(Session, "ORD-REV-PEND", service_type="tang-follow-tiktok", status="pending", user_id="u_rev")
    res_p, st_p = submit_verified_order_review(
        order_id="ORD-REV-PEND",
        user_id="u_rev",
        rating=5,
        content="Dịch vụ chạy rất nhanh và hỗ trợ nhiệt tình lắm luôn!",
    )
    assert st_p == 400

    # Completed orders -> submit 3 reviews (max 2 coupons/month enforced)
    coupon_codes = []
    review_ids = []
    for idx in range(3):
        oid = f"ORD-REV-OK-{idx}"
        _create_order(Session, oid, service_type="tang-follow-tiktok", status="completed", user_id="u_rev")
        res, st = submit_verified_order_review(
            order_id=oid,
            user_id="u_rev",
            rating=5,
            content=f"Trải nghiệm đơn số {idx} cực kỳ hài lòng, xử lý rất nhanh!",
        )
        assert st == 201 and res["review"]["status"] == "pending"
        review_ids.append(res["review"]["id"])
        if res["coupon"]:
            coupon_codes.append(res["coupon"]["code"])

    assert len(coupon_codes) == 2  # anti-spam max 2 reward coupons per month

    # Apply coupon on next order (5% off 100,000 = 5,000 -> 95,000)
    app_res, app_st = apply_reward_coupon(coupon_codes[0], 100000, consume=True)
    assert app_st == 200 and app_res["discount"] == 5000 and app_res["final_amount"] == 95000
    # Second use of single-use coupon rejected
    _, app_st2 = apply_reward_coupon(coupon_codes[0], 100000, consume=True)
    assert app_st2 == 400

    # Approve all 3 reviews -> AggregateRating appears on service page JSON-LD
    for rid in review_ids:
        assert client.patch(f"/api/admin/service-reviews/{rid}", headers=headers, json={"status": "approved"}).status_code == 200

    r_svc = client.get("/dich-vu/tang-follow-tiktok")
    assert r_svc.status_code == 200
    assert "AggregateRating" in r_svc.get_data(as_text=True)


def test_blog_uses_admin_ai_override(isolated_env, monkeypatch):
    _, _, Session = isolated_env
    from services.ai_common import get_env_ai_provider_config
    from services.ai_provider_settings import update_override
    monkeypatch.setenv("DTH_AI_CONFIG_ENC_KEY", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    update_override("gemini", "gemini-3.5-flash-lite", "QA_BLOG_ONLY_CONFIGURED_KEY", get_env_ai_provider_config())
    calls = []
    def fake_post(url, hdrs, body, timeout):
        assert "gemini-3.5-flash-lite:generateContent" in url
        assert hdrs["x-goog-api-key"] == "QA_BLOG_ONLY_CONFIGURED_KEY"
        assert timeout <= 11 and body["generationConfig"]["maxOutputTokens"] == 2400
        calls.append(True)
        return {"candidates":[{"content":{"parts":[{"text":json.dumps({
            "title":"QA Hướng dẫn", "metaDescription":"QA description",
            "outline":["Giới thiệu"], "contentMd":"## Giới thiệu\n" + "Nội dung thử nghiệm. " * 15
        })}]}}]}
    data, status = generate_blog_draft_for_service("tang-follow-tiktok", admin_key="qa-admin-override", http_post=fake_post)
    assert status == 200 and calls and data["post"]["status"] == "draft"
    assert "QA_BLOG_ONLY_CONFIGURED_KEY" not in json.dumps(data)
    monkeypatch.setenv("DTH_AI_CONFIG_ENC_KEY","invalid")
    data, status = generate_blog_draft_for_service("tang-follow-tiktok", admin_key="qa-admin-override", http_post=fake_post)
    assert status == 503 and len(calls) == 1
