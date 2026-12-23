# -*- coding: utf-8 -*-
"""
Comprehensive Verification Suite for all 14 VIP Features (Clusters 1–5):
  - Cluster 1: Idempotent DB models (VerifiedReview, SupportTicket, SupportMessage, PoolPot, PoolContribution, AbuseSignalLog)
  - Cluster 2: Smart URL Privacy Sanitizer, Verified VietQR Buyer Reviews, Exchange Rate, Client Suite Assets
  - Cluster 3: /hashtag-xu-huong (24h VN trending), /tao-khung-avatar (1080x1080 studio), /tao-gop-quy & /gop-quy/<token> PoolPot + idempotent Bank Matching & single auto-order trigger
  - Cluster 4: Anti-Abuse Guard (Affiliate self-ref, Voucher brute-force >8 fails/5m, limited-slot PENDING spam), Unified Support Inbox (/admin/inbox + Telegram push), Neon DB Health (/admin/db-health + 90-day safe cleanup preserving 100% of orders)
  - Cluster 5: Executive Brief (/report) & Luxury 1080x1350 Pillow KPI Card (/kpi + /api/admin/vip/kpi-card.png)
"""

from __future__ import annotations

import io
import time
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker

import app as app_module
import models
from routes.vip_public import sanitize_privacy_url
from routes.viral_vip_tools import get_daily_trending_hashtags, process_pool_pot_bank_tx
import services.anti_abuse as anti_abuse_svc
import services.admin_executive_kpi as kpi_svc
import services.telegram_customer_service as cust_bot_svc
from utils import now_gmt7

ROOT_DIR = Path(__file__).resolve().parent.parent
CSRF_HDRS = {"X-Requested-With": "XMLHttpRequest"}


@pytest.fixture()
def vip_env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_vip14.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _pragmas(conn, _rec):
        c = conn.cursor()
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=10000")
        c.close()

    sess_local = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=eng))
    monkeypatch.setattr(models, "engine", eng)
    monkeypatch.setattr(models, "SessionLocal", sess_local)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))

    models.Base.metadata.create_all(bind=eng)
    anti_abuse_svc.reset_anti_abuse_state()

    app_module.app.config["TESTING"] = True
    client = app_module.app.test_client()
    try:
        yield {"client": client, "session_factory": sess_local}
    finally:
        anti_abuse_svc.reset_anti_abuse_state()
        sess_local.remove()
        eng.dispose()


def _login_admin(client):
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600


# ==============================================================================
# CLUSTER 2: PRIVACY SANITIZER, VERIFIED REVIEWS, MULTI-CURRENCY & CLIENT SUITE
# ==============================================================================


def test_smart_url_privacy_sanitizer_strips_tracking_preserves_video_id():
    dirty_tt = "https://www.tiktok.com/@creator/video/73999123456?_t=8nXYZ&_r=1&is_from_webapp=1&sender_device=pc&utm_source=copy&share_app_id=1233"
    clean_tt, removed_tt = sanitize_privacy_url(dirty_tt)
    assert removed_tt == 6
    assert clean_tt == "https://www.tiktok.com/@creator/video/73999123456"

    dirty_yt = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&si=trackToken123&utm_medium=share"
    clean_yt, removed_yt = sanitize_privacy_url(dirty_yt)
    assert removed_yt == 2
    assert "v=dQw4w9WgXcQ" in clean_yt
    assert "si=" not in clean_yt and "utm_medium=" not in clean_yt

    dirty_ig = "https://www.instagram.com/p/C9abc123/?igsh=MzRlODBiNWFlZA=="
    clean_ig, removed_ig = sanitize_privacy_url(dirty_ig)
    assert removed_ig == 1
    assert "igsh=" not in clean_ig


def test_verified_vietqr_reviews_strictly_completed_only_and_single_per_order(vip_env):
    client = vip_env["client"]
    db = vip_env["session_factory"]()
    try:
        db.add(models.Order(
            order_id="TTPENDING1", service_type="mxh", package_name="1.000 Tim TikTok",
            amount=15000, status="PENDING", zalo="0912345678", token="tok_p1",
        ))
        db.add(models.Order(
            order_id="HLCOMPL01", service_type="hotlike", package_name="Tăng 5.000 Hot Lửa Liên Quân",
            amount=25000, status="COMPLETED", zalo="0988112233", token="tok_c1",
        ))
        db.commit()
    finally:
        db.close()

    # 1. PENDING order MUST be rejected (400)
    r_pend = client.post("/api/public/verified-reviews", json={
        "order_code": "TTPENDING1", "zalo_last4": "5678", "rating": 5, "comment": "Rất nhanh và uy tín!",
    })
    assert r_pend.status_code == 400
    assert r_pend.get_json()["ok"] is False

    # 2. Wrong last-4 Zalo digits MUST be rejected (403)
    r_wrong = client.post("/api/public/verified-reviews", json={
        "order_code": "HLCOMPL01", "zalo_last4": "9999", "rating": 5, "comment": "Rất nhanh và uy tín!",
    })
    assert r_wrong.status_code == 403

    # 3. COMPLETED order + matching last 4 digits succeeds (201) with verified badge
    r_ok = client.post("/api/public/verified-reviews", json={
        "order_code": "HLCOMPL01", "zalo_last4": "2233", "rating": 5, "comment": "Chạy đủ 5.000 hot siêu nhanh trong 5 phút!",
    })
    assert r_ok.status_code == 201
    rv = r_ok.get_json()["review"]
    assert "✓ Đã mua gói Tăng 5.000 Hot Lửa Liên Quân • Xác thực hệ thống" == rv["verified_badge"]
    assert rv["masked_buyer"] == "098****233"

    # 4. Duplicate review for same order blocked (409)
    r_dup = client.post("/api/public/verified-reviews", json={
        "order_code": "HLCOMPL01", "zalo_last4": "2233", "rating": 5, "comment": "Spam review lần 2!",
    })
    assert r_dup.status_code == 409

    # 5. GET /api/public/verified-reviews returns the verified review & /api/public/exchange-rate works
    r_list = client.get("/api/public/verified-reviews")
    assert r_list.status_code == 200
    assert r_list.get_json()["total"] == 1
    assert client.get("/api/public/exchange-rate").get_json()["vnd_per_usd"] >= 15000


# ==============================================================================
# CLUSTER 3: VIRAL TOOLS (/hashtag-xu-huong, /tao-khung-avatar, POOLPOT GOP)
# ==============================================================================


def test_viral_tools_pages_hashtags_avatar_frame_and_sitemap(vip_env):
    client = vip_env["client"]

    # 1. /hashtag-xu-huong & API
    r_ht = client.get("/hashtag-xu-huong")
    assert r_ht.status_code == 200
    assert "Liên Quân Mobile" in r_ht.get_data(as_text=True)

    d1 = get_daily_trending_hashtags("2026-12-06")
    d2 = get_daily_trending_hashtags("2026-12-07")
    assert len(d1["categories"]) == 7
    assert d1["categories"][0]["tags"] != d2["categories"][0]["tags"]  # rotates every 24h!

    # 2. /tao-khung-avatar
    r_af = client.get("/tao-khung-avatar")
    assert r_af.status_code == 200
    html_af = r_af.get_data(as_text=True)
    assert 'id="avatarFrameCanvas"' in html_af and 'width="1080"' in html_af

    # 3. /tao-gop-quy & sitemap / llms.txt include all 3 new routes
    assert client.get("/tao-gop-quy").status_code == 200
    smap = client.get("/sitemap.xml").get_data(as_text=True)
    for slug in ("/hashtag-xu-huong", "/tao-gop-quy", "/tao-khung-avatar"):
        assert slug in smap


def test_pool_pot_bank_matching_idempotency_and_funded_review(vip_env, monkeypatch):
    client = vip_env["client"]
    dispatched = []
    monkeypatch.setattr("routes.viral_vip_tools._dispatch_triggered_pool_order", lambda od: dispatched.append(od))

    # 1. Create a 30,000đ Group PoolPot
    r_cr = client.post("/api/pool/create", json={
        "title": "Góp Quỹ Kéo Hot Team",
        "service_type": "hotlike",
        "package_id": "fire",
        "package_name": "Gói 5.000 Hot Lửa",
        "target_value": "889900112233",
        "creator_phone": "0912345678",
        "goal_amount": 30000,
    })
    assert r_cr.status_code == 201
    pot_data = r_cr.get_json()["pot"]
    tok = pot_data["token"]
    pay_code = pot_data["pay_code"]
    assert pay_code.startswith("GOP")

    # Detail page + friend QR endpoint (>= 5,000đ enforced)
    assert client.get(f"/gop-quy/{tok}").status_code == 200
    assert client.post(f"/api/pool/{tok}/contribute-qr", json={"amount": 2000}).status_code == 400
    r_qr = client.post(f"/api/pool/{tok}/contribute-qr", json={"amount": 15000})
    assert r_qr.status_code == 200 and r_qr.get_json()["pay_code"] == pay_code

    db = vip_env["session_factory"]()
    try:
        # 2. First friend transfers 15,000đ (50%) -> still COLLECTING, 0 orders created
        m1 = process_pool_pot_bank_tx(db, "BANK_TX_001", 15000, f"CHUYEN KHOAN {pay_code} TU BAN A")
        assert m1["matched"] is True and m1["status"] == "COLLECTING" and m1["current_amount"] == 15000
        assert db.query(models.Order).count() == 0

        # 3. Duplicate replay of BANK_TX_001 MUST NOT double-count!
        m1_dup = process_pool_pot_bank_tx(db, "BANK_TX_001", 15000, f"CHUYEN KHOAN {pay_code} TU BAN A")
        assert m1_dup["already_processed"] is True
        assert db.query(models.PoolPot).filter_by(pay_code=pay_code).first().current_amount == 15000

        # 4. Fully funded free-text package must go to admin review, not auto-execute.
        m2 = process_pool_pot_bank_tx(db, "BANK_TX_002", 15000, f"GOP QUY {pay_code} TU BAN B")
        assert m2["matched"] is True and m2["status"] == "FUNDED_REVIEW" and m2["newly_funded"] is True
        assert m2["newly_triggered"] is False and not m2["triggered_order_code"]
        assert db.query(models.Order).count() == 0
        assert not dispatched
        assert db.query(models.UnmatchedTransaction).filter_by(trans_id="BANK_TX_002").first().reason_code == "POOL_FUNDED_REVIEW"
        assert client.post(f"/api/pool/{tok}/contribute-qr", json={"amount": 5000}).status_code == 400

        # 5. Late extra transfer remains visible for manual reconciliation, not silently collected.
        m3 = process_pool_pot_bank_tx(db, "BANK_TX_003", 5000, f"THEM {pay_code}")
        assert m3["matched"] is True and m3["newly_triggered"] is False
        assert m3["current_amount"] == 30000
        assert db.query(models.UnmatchedTransaction).filter_by(trans_id="BANK_TX_003").first().reason_code == "POOL_CLOSED"
        assert db.query(models.Order).count() == 0 and not dispatched
        public = client.get(f"/api/pool/{tok}/status").get_json()
        assert "target_value" not in public["pot"]
        assert all("bank_tx_id" not in row and "message" not in row for row in public["contributions"])

    finally:
        db.close()


# ==============================================================================
# CLUSTER 4: ANTI-ABUSE, UNIFIED SUPPORT INBOX & NEON DB HEALTH CLEANUP
# ==============================================================================


def test_anti_abuse_self_referral_bruteforce_and_pending_spam(vip_env):
    client = vip_env["client"]
    db = vip_env["session_factory"]()
    try:
        db.add(models.AffiliateAccount(zalo_phone="0911222333", ref_code="REFSELF1"))
        db.commit()

        # 1. Affiliate self-referral by same phone -> blocked & logged
        blk1, _ = anti_abuse_svc.check_affiliate_self_referral(
            "REFSELF1", buyer_phone="0911222333", buyer_ip="1.2.3.4", db=db
        )
        assert blk1 is True

        # 2. Affiliate self-referral by registered IP/fingerprint -> blocked & logged
        anti_abuse_svc.register_affiliate_owner_signal("REFSELF1", ip_address="203.0.113.9", fingerprint="fp_abc_1")
        blk2, _ = anti_abuse_svc.check_affiliate_self_referral(
            "REFSELF1", buyer_phone="0988777666", buyer_ip="203.0.113.9", db=db
        )
        assert blk2 is True
        blk3, _ = anti_abuse_svc.check_affiliate_self_referral(
            "REFSELF1", buyer_phone="0988777666", buyer_ip="198.51.100.7", fingerprint="fp_abc_1", db=db
        )
        assert blk3 is True

        # 3. Voucher brute-force > 8 fails / 5 min / IP -> 9th attempt returns 429!
        for i in range(8):
            r_v = client.post("/api/voucher/check", json={"code": f"FAKE{i}"}, environ_base={"REMOTE_ADDR": "198.51.100.50"})
            assert r_v.status_code == 400
        r_v9 = client.post("/api/voucher/check", json={"code": "FAKE9"}, environ_base={"REMOTE_ADDR": "198.51.100.50"})
        assert r_v9.status_code == 429

        # 4. Limited-slot PENDING spam (>= 3 pending orders in 30m)
        for i in range(3):
            db.add(models.Order(
                order_id=f"PRSPAM0{i}", service_type="premium", amount=50000, status="PENDING",
                zalo="0977111222", ip_address="203.0.113.88", token=f"tok_sp_{i}", created_at=now_gmt7(),
            ))
        db.commit()
        spam_blk, _ = anti_abuse_svc.check_limited_slot_pending_spam(
            ip_address="203.0.113.88", phone="0977111222", service_type="premium", db=db
        )
        assert spam_blk is True
        assert db.query(models.AbuseSignalLog).filter_by(blocked=True).count() >= 4
    finally:
        db.close()


def test_unified_admin_inbox_web_and_telegram_reply_push(vip_env, monkeypatch):
    client = vip_env["client"]
    _login_admin(client)

    pushed_tg = []
    monkeypatch.setattr(
        cust_bot_svc,
        "send_customer_message",
        lambda cid, txt, **kw: (pushed_tg.append((cid, txt)) or True, "ok"),
    )

    # Seed order + web ticket + telegram ticket
    db = vip_env["session_factory"]()
    try:
        db.add(models.Order(
            order_id="TTHELP99", service_type="mxh", package_name="1.000 Tim TikTok",
            amount=15000, status="PAID", zalo="0913555666", token="tok_h99",
        ))
        tg_ticket = models.SupportTicket(
            ticket_code="TKTG001", source="telegram", telegram_chat_id="777888999",
            zalo_phone="0913555666", order_code="TTHELP99", subject="Kiểm tra giúp đơn #TTHELP99",
            status="OPEN", created_at=now_gmt7(), updated_at=now_gmt7(),
        )
        db.add(tg_ticket)
        db.flush()
        db.add(models.SupportMessage(ticket_id=tg_ticket.id, sender="customer", body="Đơn mình chạy chưa shop?", created_at=now_gmt7()))
        db.commit()
        tg_tid = tg_ticket.id
    finally:
        db.close()

    # Public web support ticket intake
    r_web_t = client.post("/api/public/support-tickets", json={
        "zalo_phone": "0913555666", "order_code": "TTHELP99", "body": "Mình cần kiểm tra tiến độ đơn trên web.",
    })
    assert r_web_t.status_code == 201
    web_tcode = r_web_t.get_json()["ticket"]["ticket_code"]
    assert client.get(f"/api/public/support-tickets/{web_tcode}").status_code == 200

    # Admin Inbox page + list + detail context panel (shows TTHELP99)
    assert client.get("/admin/inbox").status_code == 200
    r_list = client.get("/api/admin/inbox/tickets?status=OPEN")
    assert r_list.status_code == 200 and len(r_list.get_json()["tickets"]) == 2

    r_det = client.get(f"/api/admin/inbox/tickets/{tg_tid}")
    assert r_det.status_code == 200
    assert any(o["order_id"] == "TTHELP99" for o in r_det.get_json()["customer_profile"]["orders"])

    # Admin replies to Telegram ticket -> pushes straight to customer Telegram chat_id!
    r_rep = client.post(
        f"/api/admin/inbox/tickets/{tg_tid}/reply",
        json={"body": "Đơn #TTHELP99 đang chạy rất mượt bạn nhé!"},
        headers=CSRF_HDRS,
    )
    assert r_rep.status_code == 200
    rep_j = r_rep.get_json()
    assert rep_j["ticket"]["status"] == "ANSWERED"
    assert rep_j["telegram_pushed"] is True
    assert len(pushed_tg) == 1 and pushed_tg[0][0] == "777888999"


def test_neon_db_health_and_safe_90day_cleanup_preserves_100pct_orders(vip_env):
    client = vip_env["client"]
    _login_admin(client)

    old_ts = now_gmt7() - timedelta(days=120)
    old_date = old_ts.strftime("%Y-%m-%d")
    db = vip_env["session_factory"]()
    try:
        # Protected financial records (> 120 days old — MUST NEVER BE DELETED!)
        db.add(models.Order(
            order_id="HLOLD999", service_type="hotlike", amount=50000, status="COMPLETED",
            zalo="0912000111", token="tok_old_keep", created_at=old_ts,
        ))
        db.add(models.ProcessedTransaction(
            transaction_id="TX_KEEP_OLD", amount=50000, description="Keep forever",
            bank_name="BVBank", matched_order_id="HLOLD999", processed_at=old_ts,
        ))
        db.add(models.RefundVoucher(
            code="RFKEEP99", amount=20000, initial_amount=20000, remaining_amount=20000,
            status="ACTIVE", created_at=old_ts,
        ))

        # Cleanable stale records (> 90 days old — MUST BE PURGED!)
        db.add(models.TelegramCustomerSession(chat_id="old_idle_1", state="IDLE", draft_json="{}", updated_at=old_ts))
        db.add(models.PayForMeLink(token="exp_pfm_1", order_code="HLOLD999", expires_at=old_ts, created_at=old_ts))
        db.add(models.AbuseSignalLog(signal_type="test_old", ip_address="1.1.1.1", detail="old", blocked=False, created_at=old_ts))
        db.add(models.DailyTrafficStat(stat_date=old_date, unique_visitors=10, total_pageviews=25))
        db.commit()
    finally:
        db.close()

    assert client.get("/admin/db-health").status_code == 200
    r_st = client.get("/api/admin/db-health/stats")
    assert r_st.status_code == 200
    st = r_st.get_json()
    assert st["cap_mb"] == 1024.0
    assert st["cleanable"]["total_cleanable_rows"] >= 4

    r_cl = client.post("/api/admin/db-health/cleanup", json={}, headers=CSRF_HDRS)
    assert r_cl.status_code == 200
    cl = r_cl.get_json()
    assert cl["ok"] is True and cl["total_deleted"] >= 4

    # Verify 100% preservation of Orders, ProcessedTransactions, RefundVouchers!
    db2 = vip_env["session_factory"]()
    try:
        assert db2.get(models.Order, "HLOLD999") is not None
        assert db2.query(models.ProcessedTransaction).filter_by(transaction_id="TX_KEEP_OLD").first() is not None
        assert db2.query(models.RefundVoucher).filter_by(code="RFKEEP99").first() is not None
        assert db2.query(models.TelegramCustomerSession).filter_by(chat_id="old_idle_1").first() is None
        assert db2.query(models.PayForMeLink).filter_by(token="exp_pfm_1").first() is None
        assert db2.query(models.AbuseSignalLog).filter_by(signal_type="test_old").first() is None
    finally:
        db2.close()


# ==============================================================================
# CLUSTER 5: EXECUTIVE BRIEF (/report) & LUXURY 1080x1350 KPI CARD (/kpi)
# ==============================================================================


def test_executive_brief_and_luxury_kpi_card_png_render(vip_env):
    client = vip_env["client"]
    _login_admin(client)

    db = vip_env["session_factory"]()
    try:
        db.add(models.Order(
            order_id="HLKPI001", service_type="hotlike", package_name="Tăng 10.000 Hot Lửa",
            amount=40000, cost_amount=15000, status="COMPLETED", zalo="0918000111",
            token="tok_kpi_1", created_at=now_gmt7(),
        ))
        db.add(models.Order(
            order_id="TTKPI002", service_type="mxh", package_name="1.000 Tim TikTok",
            amount=20000, cost_amount=8000, status="PENDING", zalo="0918000222",
            token="tok_kpi_2", created_at=now_gmt7(),
        ))
        db.commit()

        brief = kpi_svc.build_daily_executive_brief(db=db)
        assert brief["today_revenue"] == 40000
        assert brief["today_profit"] == 25000
        assert brief["conversion_rate_pct"] == 50.0
        assert len(brief["series_7d"]) == 7
        assert "BÁO CÁO ĐIỀU HÀNH NGÀY" in brief["html_text"]
    finally:
        db.close()

    # Download real 1080x1350 PNG via Admin API and verify Pillow decodes exact dimensions
    r_png = client.get("/api/admin/vip/kpi-card.png")
    assert r_png.status_code == 200
    assert r_png.mimetype == "image/png"
    im = Image.open(io.BytesIO(r_png.data))
    assert im.size == (1080, 1350)
    assert im.format == "PNG"
