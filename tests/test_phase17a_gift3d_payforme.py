"""
Phase 17A — Track 1C Regression Tests:
- Pay-For-Me (/api/pay-for-me/create, /pay/<token>, /api/pay-for-me/<token>/status)
  for both single Order and CartBatch, strict PII & provider zero-leak, live PAID sync.
- 3D Gift Riddle & Time-Lock Verification (POST /api/gift/<token>/verify-riddle).
- Static CSS & JS Asset Invariants (gift_3d_pay.css, gift_3d_card.js, pay_for_me.js).
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import scoped_session, sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_mod
import config_manager
import models
from routes import pay_for_me as pfm_mod

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_gift_entry_redirects_to_existing_giftcode_tab():
    response = app_mod.app.test_client().get("/gift")

    assert response.status_code == 302
    # Both aliases render the GiftCode service tab; follow the redirect to verify it.
    from urllib.parse import urlsplit, parse_qs
    dest = urlsplit(response.headers["Location"])
    assert dest.path in ("/", "/home")
    assert parse_qs(dest.query)["tab"] == ["giftcode"]
    assert app_mod.app.test_client().get(response.headers["Location"], follow_redirects=True).status_code == 200


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    """Run every test on a clean isolated SQLite DB with zero ResourceWarning."""
    db_file = tmp_path / "phase17a_track1c.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    temp_engine = models.build_db_engine(db_url)
    with temp_engine.connect() as conn:
        conn.execute(text("PRAGMA journal_mode=WAL"))
        conn.execute(text("PRAGMA busy_timeout=15000"))
        conn.commit()
    temp_session_local = scoped_session(
        sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=temp_engine)
    )

    orig_engine = models.engine
    orig_session_local = models.SessionLocal
    orig_init = models._DB_INITIALIZED

    monkeypatch.setattr(models, "engine", temp_engine)
    monkeypatch.setattr(models, "SessionLocal", temp_session_local)
    monkeypatch.setattr(models, "_DB_INITIALIZED", False)
    monkeypatch.setattr(
        config_manager,
        "load_config",
        lambda: {
            "payment": {
                "bank_id": "970454",
                "bank_name": "BVBank",
                "account_number": "900123456789",
                "account_name": "DTH SERVICES TEST",
            }
        },
    )

    models.init_db()
    app_mod.invalidate_runtime_caches()
    app_mod.app.config["TESTING"] = True
    try:
        yield temp_session_local
    finally:
        try:
            temp_session_local.remove()
        except Exception:
            pass
        temp_engine.dispose()
        models.engine = orig_engine
        models.SessionLocal = orig_session_local
        models._DB_INITIALIZED = orig_init
        app_mod.invalidate_runtime_caches()


# ==============================================================================
# 1. PAY-FOR-ME SINGLE ORDER & CART BATCH + STRICT ZERO PII / PROVIDER LEAK
# ==============================================================================
def test_pay_for_me_single_order_privacy_and_live_paid_sync(isolated_db):
    now_vn = models.now_gmt7()
    buyer_phone = "0912000661"  # not the shop's public support number, which the shared footer shows
    secret_uid = "9988776655"
    db = isolated_db()
    try:
        order = models.Order(
            order_id="HL17PAY01",
            service_type="hotlike",
            package_name="Hot Lửa autonhanh VIP",
            quantity=3000,
            amount=30000,
            status="PENDING",
            zalo=buyer_phone,
            target=secret_uid,
            token="tok_hl17pay01",
            expires_at=now_vn + timedelta(minutes=25),
            created_at=now_vn,
        )
        db.add(order)
        db.commit()
    finally:
        db.close()

    client = app_mod.app.test_client()

    # 1. Create Pay-For-Me link
    res = client.post(
        "/api/pay-for-me/create",
        json={
            "order_code": "#hl17pay01",
            "zalo": buyer_phone,
            "is_cart": False,
            "sender_alias": "Mèo Con",
            "message": "Trả hộ anh đơn Liên Quân nhé!",
        },
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["ok"] is True and body["success"] is True
    token = body["token"]
    assert token and len(token) >= 16
    assert body["url"] == f"/pay/{token}"
    assert body["full_url"].endswith(f"/pay/{token}")
    assert "no-store" in res.headers.get("Cache-Control", "")

    # Calling create again reuses same token cleanly
    res_reuse = client.post(
        "/api/pay-for-me/create",
        json={"order_code": "HL17PAY01", "zalo": buyer_phone, "is_cart": False, "sender_alias": "Mèo Con"},
    )
    assert res_reuse.status_code == 200
    assert res_reuse.get_json()["token"] == token

    # 2. GET /pay/<token> HTML — ZERO buyer phone, ZERO UID, ZERO provider names
    html_res = client.get(f"/pay/{token}")
    assert html_res.status_code == 200
    assert "no-store" in html_res.headers.get("Cache-Control", "")
    html_text = html_res.get_data(as_text=True)
    assert "Mèo Con" in html_text
    assert "Trả hộ anh đơn Liên Quân nhé!" in html_text
    assert "30.000đ" in html_text
    assert "900123456789" in html_text
    assert "HL17PAY01" in html_text
    for forbidden in (buyer_phone, "091****661", secret_uid, "autonhanh", "tangtim", "tikwm"):
        assert forbidden.lower() not in html_text.lower(), f"Leaked {forbidden} in /pay HTML"

    # 3. GET /api/pay-for-me/<token>/status — initially PENDING, ZERO PII
    st_res = client.get(f"/api/pay-for-me/{token}/status")
    assert st_res.status_code == 200
    assert "no-store" in st_res.headers.get("Cache-Control", "")
    st_raw = st_res.get_data(as_text=True)
    for forbidden in (buyer_phone, "091****661", secret_uid, "autonhanh", "tangtim", "tikwm"):
        assert forbidden.lower() not in st_raw.lower(), f"Leaked {forbidden} in status JSON"

    st_data = st_res.get_json()
    assert st_data["ok"] is True
    assert st_data["is_paid"] is False
    assert st_data["is_expired"] is False
    assert st_data["status"] == "PENDING"
    assert st_data["amount"] == 30000
    assert st_data["bank_info"]["account_number"] == "900123456789"
    assert st_data["bank_info"]["transfer_content"] == "HL17PAY01"
    assert "img.vietqr.io" in st_data["qr_url"]

    # 4. Simulate bank payment -> Order transitions to PAID -> status auto-syncs is_paid=True
    db = isolated_db()
    try:
        ord_obj = db.get(models.Order, "HL17PAY01")
        ord_obj.status = "PAID"
        db.commit()
    finally:
        db.close()

    st_paid = client.get(f"/api/pay-for-me/{token}/status").get_json()
    assert st_paid["is_paid"] is True
    assert st_paid["is_expired"] is False
    assert st_paid["status"] == "PAID"


def test_pay_for_me_cart_batch_and_error_guards(isolated_db):
    now_vn = models.now_gmt7()
    buyer_phone = "0912345678"
    secret_link = "https://www.tiktok.com/@secret_buyer_acc/video/123456789"
    db = isolated_db()
    try:
        batch = models.CartBatch(
            batch_code="CART17PFM1",
            zalo=buyer_phone,
            total_amount=55000,
            amount_formatted="55.000đ",
            status="PENDING",
            bank_name="BVBank",
            account_number="900123456789",
            account_name="DTH SERVICES TEST",
            item_count=2,
            expires_at=now_vn + timedelta(minutes=20),
            created_at=now_vn,
        )
        c1 = models.Order(
            order_id="CART17PFM1-1",
            batch_code="CART17PFM1",
            service_type="locket",
            package_name="Locket Gold Vĩnh Viễn",
            quantity=1,
            amount=30000,
            status="PENDING",
            zalo=buyer_phone,
            target="secret_locket_user",
            token="tok_c1",
            created_at=now_vn,
        )
        c2 = models.Order(
            order_id="CART17PFM1-2",
            batch_code="CART17PFM1",
            service_type="mxh",
            package_name="Follow TikTok tangtim Siêu Tốc",
            quantity=500,
            amount=25000,
            status="PENDING",
            zalo=buyer_phone,
            target=secret_link,
            token="tok_c2",
            created_at=now_vn,
        )
        cancelled_order = models.Order(
            order_id="HL17CANC1",
            service_type="hotlike",
            package_name="Hot Lửa",
            quantity=1000,
            amount=10000,
            status="CANCELLED",
            zalo=buyer_phone,
            token="tok_canc",
            created_at=now_vn,
        )
        db.add_all([batch, c1, c2, cancelled_order])
        db.commit()
    finally:
        db.close()

    client = app_mod.app.test_client()

    # Nonexistent / cancelled guards
    assert client.post("/api/pay-for-me/create", json={"order_code": "DOESNOTEXIST", "zalo": buyer_phone}).status_code == 403
    assert client.post("/api/pay-for-me/create", json={"order_code": "HL17CANC1", "zalo": buyer_phone}).status_code == 400
    assert client.get("/pay/invalid_token_xyz").status_code == 404
    assert client.get("/api/pay-for-me/invalid_token_xyz/status").status_code == 404

    # Create for CART batch
    res = client.post(
        "/api/pay-for-me/create",
        json={
            "order_code": "CART17PFM1",
            "zalo": buyer_phone,
            "is_cart": True,
            "sender_alias": "Bé Bơ",
            "message": "Cảm ơn bạn thân!",
        },
    )
    assert res.status_code == 200
    tok = res.get_json()["token"]

    st_res = client.get(f"/api/pay-for-me/{tok}/status")
    assert st_res.status_code == 200
    raw = st_res.get_data(as_text=True)
    for forbidden in (buyer_phone, "secret_locket_user", "secret_buyer_acc", "tangtim", "autonhanh"):
        assert forbidden.lower() not in raw.lower()
    st_data = st_res.get_json()
    assert st_data["is_cart"] is True
    assert st_data["amount"] == 55000
    assert len(st_data["items_preview"]) == 2
    assert st_data["is_paid"] is False

    # Mark CartBatch PAID -> status immediately reflects is_paid=True
    db = isolated_db()
    try:
        b = db.get(models.CartBatch, "CART17PFM1")
        b.status = "PAID"
        db.commit()
    finally:
        db.close()

    st_paid = client.get(f"/api/pay-for-me/{tok}/status").get_json()
    assert st_paid["is_paid"] is True
    assert st_paid["status"] == "PAID"


# ==============================================================================
# 2. 3D GIFT RIDDLE & TIME-LOCK VERIFICATION (/api/gift/<token>/verify-riddle)
# ==============================================================================
def test_gift_riddle_verify_normalization_and_wrong_answer_403(isolated_db):
    now_vn = models.now_gmt7()
    expected_hash = models.hash_gift_riddle_answer("Hà Nội 2026")
    db = isolated_db()
    try:
        gift = models.GiftLink(
            gift_token="gift_riddle_tok_01",
            order_code="LK17GIFT01",
            service_code="locket",
            package_name="Locket Gold Vĩnh Viễn",
            quantity=1,
            sender_name="Người Bí Ẩn",
            wish_message="Chúc mừng sinh nhật!",
            card_theme="birthday",
            music_box_enabled=True,
            riddle_question="Chúng ta gặp nhau lần đầu ở thành phố nào năm 2026?",
            riddle_answer_hash=expected_hash,
            unlock_at=now_vn - timedelta(minutes=5),  # already unlocked
            claim_status="READY",
        )
        db.add(gift)
        db.commit()
    finally:
        db.close()

    client = app_mod.app.test_client()

    # Wrong answer -> 403
    r_wrong = client.post("/api/gift/gift_riddle_tok_01/verify-riddle", json={"answer": "Sài Gòn"})
    assert r_wrong.status_code == 403
    wrong_data = r_wrong.get_json()
    assert wrong_data["ok"] is False and wrong_data["unlocked"] is False
    assert wrong_data["code"] == "WRONG_RIDDLE_ANSWER"
    assert expected_hash not in r_wrong.get_data(as_text=True)

    # Empty answer -> 403
    r_empty = client.post("/api/gift/gift_riddle_tok_01/verify-riddle", json={"answer": "   "})
    assert r_empty.status_code == 403

    # Correct answer with messy casing & extra spaces -> 200 unlocked + valid proof
    r_ok = client.post(
        "/api/gift/gift_riddle_tok_01/verify-riddle",
        json={"answer": "   hÀ   nỘi   2026  "},
    )
    assert r_ok.status_code == 200
    assert "no-store" in r_ok.headers.get("Cache-Control", "")
    ok_data = r_ok.get_json()
    assert ok_data["ok"] is True and ok_data["unlocked"] is True
    assert ok_data["unlock_proof"]
    assert pfm_mod.verify_riddle_unlock_proof("gift_riddle_tok_01", expected_hash, ok_data["unlock_proof"]) is True
    assert expected_hash not in r_ok.get_data(as_text=True)

    # Nonexistent gift -> 404
    assert client.post("/api/gift/nonexistent_gift/verify-riddle", json={"answer": "x"}).status_code == 404


def test_gift_future_unlock_at_blocks_before_time_423(isolated_db):
    now_vn = models.now_gmt7()
    future_unlock = now_vn + timedelta(hours=3)
    expected_hash = models.hash_gift_riddle_answer("bí mật")
    db = isolated_db()
    try:
        gift = models.GiftLink(
            gift_token="gift_timelock_01",
            order_code="LK17LOCK01",
            service_code="locket",
            package_name="Locket Gold",
            quantity=1,
            sender_name="Crush",
            wish_message="Đợi đúng 0h nhé!",
            card_theme="confess",
            music_box_enabled=True,
            riddle_question="Mật khẩu bí mật?",
            riddle_answer_hash=expected_hash,
            unlock_at=future_unlock,
            claim_status="READY",
        )
        db.add(gift)
        db.commit()
    finally:
        db.close()

    client = app_mod.app.test_client()

    # Even with the RIGHT riddle answer, future unlock_at MUST block with 423 + countdown info
    res = client.post("/api/gift/gift_timelock_01/verify-riddle", json={"answer": "bí mật"})
    assert res.status_code == 423
    data = res.get_json()
    assert data["ok"] is False and data["unlocked"] is False
    assert data["is_locked_by_time"] is True
    assert data["code"] == "LOCKED_BY_TIME"
    assert data["unlock_at_iso"]
    assert data["seconds_remaining"] > 10000
    assert expected_hash not in res.get_data(as_text=True)


def test_pay_for_me_expired_and_gift_without_riddle(isolated_db):
    now_vn = models.now_gmt7()
    db = isolated_db()
    try:
        expired_order = models.Order(
            order_id="HL17EXP01",
            service_type="hotlike",
            package_name="Hot Lửa",
            quantity=1000,
            amount=10000,
            status="PENDING",
            zalo="0988777666",
            token="tok_exp1",
            expires_at=now_vn - timedelta(minutes=10),
            created_at=now_vn - timedelta(minutes=40),
        )
        open_gift = models.GiftLink(
            gift_token="gift_no_riddle_01",
            order_code="LK17OPEN01",
            service_code="locket",
            package_name="Locket Gold",
            quantity=1,
            sender_name="Bestie",
            wish_message="Tặng cậu nè!",
            card_theme="bestie",
            music_box_enabled=True,
            riddle_question="",
            riddle_answer_hash="",
            unlock_at=None,
            claim_status="READY",
        )
        db.add_all([expired_order, open_gift])
        db.commit()
    finally:
        db.close()

    client = app_mod.app.test_client()
    r = client.post(
        "/api/pay-for-me/create",
        json={"order_code": "HL17EXP01", "zalo": "0988777666", "sender_alias": "Minh"},
    )
    assert r.status_code == 200
    tok = r.get_json()["token"]

    st = client.get(f"/api/pay-for-me/{tok}/status").get_json()
    assert st["is_paid"] is False
    assert st["is_expired"] is True

    rg = client.post("/api/gift/gift_no_riddle_01/verify-riddle", json={})
    assert rg.status_code == 200
    assert rg.get_json()["unlocked"] is True
    assert rg.get_json()["unlock_proof"]


# ==============================================================================
# 3. STATIC CSS & ASSET INVARIANTS (gift_3d_pay.css, gift_3d_card.js, pay_for_me.js)
# ==============================================================================
def test_gift_3d_pay_css_invariants_and_themes():
    css_path = PROJECT_ROOT / "static" / "css" / "gift_3d_pay.css"
    css = css_path.read_text(encoding="utf-8")
    css_no_comments = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)

    # Balanced braces
    assert css_no_comments.count("{") == css_no_comments.count("}") and css_no_comments.count("{") > 40

    # Zero background-attachment: fixed & zero backdrop-filter on scrollable cards
    assert "background-attachment: fixed" not in css_no_comments.lower()
    assert "backdrop-filter" not in css_no_comments.lower()

    # All 4 themes + prefers-reduced-motion + [hidden] override present
    for required in (
        ".g3d-theme-birthday",
        ".g3d-theme-confess",
        ".g3d-theme-apology",
        ".g3d-theme-bestie",
        "prefers-reduced-motion: reduce",
        '[data-theme="dark"]',
        ".g3d-gate-box[hidden]",
        ".pfm-qr-section[hidden]",
        "display: none !important",
    ):
        assert required in css_no_comments, f"Missing {required} in gift_3d_pay.css"

    # Zero undefined var(--*)
    defined = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", css_no_comments))
    used = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", css_no_comments))
    undefined = sorted(used - defined)
    assert undefined == [], f"Undefined CSS vars in gift_3d_pay.css: {undefined}"


def test_pay_for_me_uses_order_column_qr_url_even_without_config_account(isolated_db, monkeypatch):
    """Regression: Order.qr_url column must be honored even if local config lacks account_number."""
    monkeypatch.setattr(config_manager, "load_config", lambda: {"payment": {}})
    now_vn = models.now_gmt7()
    stored_qr = "https://img.vietqr.io/image/970454-QA000000000001-compact2.png?amount=25000&addInfo=HL17QRCOL"
    db = isolated_db()
    try:
        order = models.Order(
            order_id="HL17QRCOL",
            service_type="hotlike",
            package_name="Hot Lửa VIP",
            quantity=2500,
            amount=25000,
            status="PENDING",
            zalo="0909888777",
            target="55667788",
            token="tok_hl17qrcol",
            qr_url=stored_qr,
            expires_at=now_vn + timedelta(minutes=25),
            created_at=now_vn,
        )
        db.add(order)
        db.commit()
    finally:
        db.close()

    client = app_mod.app.test_client()
    r_create = client.post(
        "/api/pay-for-me/create",
        json={"order_code": "HL17QRCOL", "zalo": "0909888777", "sender_alias": "An"},
    )
    assert r_create.status_code == 200
    tok = r_create.get_json()["token"]

    st = client.get(f"/api/pay-for-me/{tok}/status").get_json()
    assert st["qr_url"] == stored_qr

    html = client.get(f"/pay/{tok}").get_data(as_text=True)
    assert 'id="pfmQrImg"' in html
    assert "pfm-qr-fallback" not in html
    assert "970454-QA000000000001" in html
