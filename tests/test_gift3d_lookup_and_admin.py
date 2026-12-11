import secrets
from datetime import timedelta
from pathlib import Path

import models
from app import app


REPO_ROOT = Path(__file__).resolve().parent.parent


def _cleanup_db_records(order_ids=(), gift_tokens=(), batch_codes=()):
    db = models.SessionLocal()
    try:
        db.rollback()
        for tok in gift_tokens:
            if not tok:
                continue
            gift = db.query(models.GiftLink).filter_by(gift_token=tok).first()
            if gift is not None:
                db.delete(gift)
        for oid in order_ids:
            if not oid:
                continue
            order = db.get(models.Order, oid)
            if order is not None:
                db.delete(order)
        if hasattr(models, "CartBatch"):
            for bcode in batch_codes:
                if not bcode:
                    continue
                batch = db.get(models.CartBatch, bcode)
                if batch is not None:
                    db.delete(batch)
        db.commit()
    finally:
        db.close()


def test_unpaid_gift3d_lookup_and_track_hides_gift_link_and_buyer_zalo(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dth206.vercel.app")
    oid = f"LKGUNP{secrets.token_hex(3).upper()}"
    tok = f"gft_{secrets.token_urlsafe(16)}"
    buyer_phone = f"0961{secrets.randbelow(900000) + 100000}"
    now_dt = models.now_gmt7()

    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Giữ Gold Vĩnh Viễn)",
                username="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo=buyer_phone,
                token=f"tok_{secrets.token_hex(8)}",
                amount=30000,
                status="PENDING",
                partner_status="WAITING",
                created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15),
            )
        )
        db.add(
            models.GiftLink(
                gift_token=tok,
                order_code=oid,
                service_code="locket",
                package_name="Locket Gold VIP (Giữ Gold Vĩnh Viễn)",
                quantity=1,
                sender_name="Nguoi Tang Bi Mat",
                wish_message="Chuc mung sinh nhat!",
                claim_status="WAITING_PAYMENT",
                created_at=now_dt,
            )
        )
        db.commit()
    finally:
        db.close()

    try:
        client = app.test_client()

        r_lookup = client.get(f"/api/orders/lookup?q={oid}")
        assert r_lookup.status_code == 200
        raw_json = r_lookup.get_data(as_text=True)
        payload = r_lookup.get_json()
        assert payload["ok"] is True
        orders = payload["orders"]
        assert len(orders) == 1
        item = orders[0]

        assert item["order_id"] == oid
        assert item["is_gift"] is True
        assert item["gift_url"] is None
        assert item["gift_status"] == "waiting_payment"
        assert item["gift_claim_status"] == "WAITING_PAYMENT"
        assert item["gift_claimed_at"] is None
        assert item.get("zalo") is None
        assert item.get("zalo_masked") is None
        assert "gift_token" not in item
        assert tok not in raw_json
        assert f"/gift/{tok}" not in raw_json
        assert buyer_phone not in raw_json

        r_track = client.get(f"/track/{oid}")
        assert r_track.status_code == 200
        html = r_track.get_data(as_text=True)
        assert f"/gift/{tok}" not in html
        assert tok not in html
        assert buyer_phone not in html
        assert "Link quà tặng sẽ tự động hiển thị tại đây ngay sau khi đơn được xác nhận thanh toán." in html

        # POST /api/orders/lookup uses the exact same unpaid guard
        r_post = client.post("/api/orders/lookup", json={"query": oid})
        assert r_post.status_code == 200
        post_raw = r_post.get_data(as_text=True)
        post_item = r_post.get_json()["orders"][0]
        assert post_item["gift_url"] is None
        assert post_item["gift_status"] == "waiting_payment"
        assert "gift_token" not in post_item
        assert tok not in post_raw
        assert f"/gift/{tok}" not in post_raw
    finally:
        _cleanup_db_records(order_ids=[oid], gift_tokens=[tok])


def test_paid_gift3d_waiting_claim_lookup_and_track_exposes_full_url(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dth206.vercel.app")
    oid = f"LKGRDY{secrets.token_hex(3).upper()}"
    tok = f"gft_{secrets.token_urlsafe(16)}"
    buyer_phone = f"0962{secrets.randbelow(900000) + 100000}"
    now_dt = models.now_gmt7()
    expected_url = f"https://dth206.vercel.app/gift/{tok}"

    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Giữ Gold Vĩnh Viễn)",
                username="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo=buyer_phone,
                token=f"tok_{secrets.token_hex(8)}",
                amount=30000,
                status="PAID",
                partner_status="GIFT_READY",
                paid_at=now_dt,
                created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15),
            )
        )
        db.add(
            models.GiftLink(
                gift_token=tok,
                order_code=oid,
                service_code="locket",
                package_name="Locket Gold VIP (Giữ Gold Vĩnh Viễn)",
                quantity=1,
                sender_name="Ban Than",
                wish_message="Mo hop qua nhe!",
                claim_status="READY",
                created_at=now_dt,
            )
        )
        db.commit()
    finally:
        db.close()

    try:
        client = app.test_client()

        r_lookup = client.get(f"/api/orders/lookup?q={oid}")
        assert r_lookup.status_code == 200
        raw_json = r_lookup.get_data(as_text=True)
        orders = r_lookup.get_json()["orders"]
        assert len(orders) == 1
        item = orders[0]

        assert item["order_id"] == oid
        assert item["is_gift"] is True
        assert item["gift_url"] == expected_url
        assert item["gift_status"] == "waiting_claim"
        assert item["gift_claim_status"] == "READY"
        assert item["gift_claimed_at"] is None
        assert item["is_gift_waiting_claim"] is True
        assert item["show_locket_vip_config"] is False
        assert item.get("zalo") is None
        assert item.get("zalo_masked") is None
        assert buyer_phone not in raw_json

        r_track = client.get(f"/track/{oid}")
        assert r_track.status_code == 200
        html = r_track.get_data(as_text=True)
        assert expected_url in html
        assert "Link Quà Tặng 3D" in html
        assert "Sao chép link quà" in html
        assert "Mở hộp quà" in html
        assert "Chờ người nhận mở quà" in html
        assert buyer_phone not in html
    finally:
        _cleanup_db_records(order_ids=[oid], gift_tokens=[tok])


def test_claimed_gift3d_lookup_and_track_keeps_gift_url_and_claimed_at(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dth206.vercel.app")
    oid = f"LKGCLM{secrets.token_hex(3).upper()}"
    tok = f"gft_{secrets.token_urlsafe(16)}"
    buyer_phone = f"0963{secrets.randbelow(900000) + 100000}"
    now_dt = models.now_gmt7()
    expected_url = f"https://dth206.vercel.app/gift/{tok}"

    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Giữ Gold Vĩnh Viễn)",
                username="locket_receiver_99",
                target="locket_receiver_99",
                zalo=buyer_phone,
                token=f"tok_{secrets.token_hex(8)}",
                amount=30000,
                status="COMPLETED",
                partner_status="SUCCESS",
                paid_at=now_dt - timedelta(minutes=5),
                completed_at=now_dt,
                created_at=now_dt - timedelta(minutes=10),
                expires_at=now_dt + timedelta(minutes=15),
            )
        )
        db.add(
            models.GiftLink(
                gift_token=tok,
                order_code=oid,
                service_code="locket",
                package_name="Locket Gold VIP (Giữ Gold Vĩnh Viễn)",
                quantity=1,
                sender_name="Nguoi Gui Vui Tinh",
                wish_message="Chuc ban vui ve!",
                claim_status="CLAIMED",
                claimed_target="locket_receiver_99",
                claimed_at=now_dt,
                created_at=now_dt - timedelta(minutes=10),
            )
        )
        db.commit()
    finally:
        db.close()

    try:
        client = app.test_client()

        r_lookup = client.get(f"/api/orders/lookup?q={oid}")
        assert r_lookup.status_code == 200
        raw_json = r_lookup.get_data(as_text=True)
        orders = r_lookup.get_json()["orders"]
        assert len(orders) == 1
        item = orders[0]

        assert item["order_id"] == oid
        assert item["is_gift"] is True
        assert item["gift_url"] == expected_url
        assert item["gift_status"] == "claimed"
        assert item["gift_claim_status"] == "CLAIMED"
        assert isinstance(item["gift_claimed_at"], str)
        assert item["gift_claimed_at"].strip() != ""
        assert item.get("zalo") is None
        assert item.get("zalo_masked") is None
        assert buyer_phone not in raw_json

        r_track = client.get(f"/track/{oid}")
        assert r_track.status_code == 200
        html = r_track.get_data(as_text=True)
        assert expected_url in html
        assert "Link Quà Tặng 3D" in html
        assert "Sao chép link quà" in html
        assert "Mở hộp quà" in html
        assert "Đã mở quà" in html
        assert item["gift_claimed_at"] in html
        assert buyer_phone not in html
    finally:
        _cleanup_db_records(order_ids=[oid], gift_tokens=[tok])


def test_cart_batch_and_phone_lookup_gift3d_visibility_rules(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dth206.vercel.app")
    batch_code = f"CARTG{secrets.token_hex(3).upper()}"
    oid_unpaid = f"{batch_code}-1"
    oid_paid = f"{batch_code}-2"
    oid_claimed = f"{batch_code}-3"
    tok_unpaid = f"gft_{secrets.token_urlsafe(16)}"
    tok_paid = f"gft_{secrets.token_urlsafe(16)}"
    tok_claimed = f"gft_{secrets.token_urlsafe(16)}"
    buyer_phone = f"0964{secrets.randbelow(900000) + 100000}"
    now_dt = models.now_gmt7()
    expected_paid_url = f"https://dth206.vercel.app/gift/{tok_paid}"
    expected_claimed_url = f"https://dth206.vercel.app/gift/{tok_claimed}"

    db = models.SessionLocal()
    try:
        db.add(
            models.CartBatch(
                batch_code=batch_code,
                zalo=buyer_phone,
                total_amount=90000,
                amount_formatted="90.000đ",
                status="PROCESSING",
                item_count=3,
                created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15),
            )
        )
        db.add_all([
            models.Order(
                order_id=oid_unpaid,
                batch_code=batch_code,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Quà chưa thanh toán)",
                username="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo=buyer_phone,
                token=f"tok_{secrets.token_hex(8)}",
                amount=30000,
                status="PENDING",
                partner_status="WAITING",
                created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15),
            ),
            models.Order(
                order_id=oid_paid,
                batch_code=batch_code,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Quà đã thanh toán)",
                username="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo=buyer_phone,
                token=f"tok_{secrets.token_hex(8)}",
                amount=30000,
                status="PAID",
                partner_status="GIFT_READY",
                paid_at=now_dt,
                created_at=now_dt,
                expires_at=now_dt + timedelta(minutes=15),
            ),
            models.Order(
                order_id=oid_claimed,
                batch_code=batch_code,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Quà đã mở)",
                username="batch_gift_receiver",
                target="batch_gift_receiver",
                zalo=buyer_phone,
                token=f"tok_{secrets.token_hex(8)}",
                amount=30000,
                status="COMPLETED",
                partner_status="SUCCESS",
                paid_at=now_dt - timedelta(minutes=5),
                completed_at=now_dt,
                created_at=now_dt - timedelta(minutes=10),
                expires_at=now_dt + timedelta(minutes=15),
            ),
        ])
        db.add_all([
            models.GiftLink(
                gift_token=tok_unpaid,
                order_code=oid_unpaid,
                service_code="locket",
                package_name="Locket Gold VIP (Quà chưa thanh toán)",
                quantity=1,
                sender_name="Ban A",
                wish_message="Chua thanh toan",
                claim_status="WAITING_PAYMENT",
                created_at=now_dt,
            ),
            models.GiftLink(
                gift_token=tok_paid,
                order_code=oid_paid,
                service_code="locket",
                package_name="Locket Gold VIP (Quà đã thanh toán)",
                quantity=1,
                sender_name="Ban B",
                wish_message="Da thanh toan",
                claim_status="READY",
                created_at=now_dt,
            ),
            models.GiftLink(
                gift_token=tok_claimed,
                order_code=oid_claimed,
                service_code="locket",
                package_name="Locket Gold VIP (Quà đã mở)",
                quantity=1,
                sender_name="Ban C",
                wish_message="Da mo qua",
                claim_status="CLAIMED",
                claimed_target="batch_gift_receiver",
                claimed_at=now_dt,
                created_at=now_dt - timedelta(minutes=10),
            ),
        ])
        db.commit()
    finally:
        db.close()

    try:
        client = app.test_client()

        r_batch = client.get(f"/api/orders/lookup?q={batch_code}")
        assert r_batch.status_code == 200
        raw_batch = r_batch.get_data(as_text=True)
        batch_data = r_batch.get_json()
        assert batch_data["is_cart_batch"] is True
        batch_obj = batch_data["orders"][0]
        assert batch_obj.get("zalo") is None
        assert batch_obj.get("zalo_masked") is None
        assert tok_unpaid not in raw_batch
        assert f"/gift/{tok_unpaid}" not in raw_batch
        assert buyer_phone not in raw_batch

        for list_key in ("items", "orders"):
            child_list = batch_obj[list_key]
            by_id = {c["order_id"]: c for c in child_list}

            unpaid_child = by_id[oid_unpaid]
            assert unpaid_child["is_gift"] is True
            assert unpaid_child["gift_url"] is None
            assert unpaid_child["gift_status"] == "waiting_payment"
            assert "gift_token" not in unpaid_child
            assert unpaid_child.get("zalo") is None

            paid_child = by_id[oid_paid]
            assert paid_child["is_gift"] is True
            assert paid_child["gift_url"] == expected_paid_url
            assert paid_child["gift_status"] == "waiting_claim"
            assert paid_child["gift_claim_status"] == "READY"
            assert paid_child.get("zalo") is None

            claimed_child = by_id[oid_claimed]
            assert claimed_child["is_gift"] is True
            assert claimed_child["gift_url"] == expected_claimed_url
            assert claimed_child["gift_status"] == "claimed"
            assert claimed_child["gift_claim_status"] == "CLAIMED"
            assert isinstance(claimed_child["gift_claimed_at"], str)
            assert claimed_child["gift_claimed_at"].strip() != ""
            assert claimed_child.get("zalo") is None

        r_phone = client.get(f"/api/orders/lookup?q={buyer_phone}")
        assert r_phone.status_code == 200
        raw_phone = r_phone.get_data(as_text=True)
        phone_data = r_phone.get_json()
        assert phone_data["is_phone_summary"] is True
        assert len(phone_data["orders"]) >= 3
        for summary_row in phone_data["orders"]:
            assert summary_row.get("is_summary") is True
            assert summary_row.get("gift_url") is None
            assert summary_row.get("gift_token") is None
            assert summary_row.get("gift_status") is None
        assert tok_unpaid not in raw_phone
        assert tok_paid not in raw_phone
        assert tok_claimed not in raw_phone
        assert f"/gift/{tok_unpaid}" not in raw_phone
        assert f"/gift/{tok_paid}" not in raw_phone
        assert f"/gift/{tok_claimed}" not in raw_phone
    finally:
        _cleanup_db_records(
            order_ids=[oid_unpaid, oid_paid, oid_claimed],
            gift_tokens=[tok_unpaid, tok_paid, tok_claimed],
            batch_codes=[batch_code],
        )


def test_admin_orders_gift3d_fields_for_unpaid_paid_and_claimed(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dth206.vercel.app")
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-pw-gift3d-verify")

    unauth_client = app.test_client()
    r_unauth = unauth_client.get("/api/admin/orders?service=locket&order_type=gift")
    assert r_unauth.status_code == 401
    assert r_unauth.is_json

    oid_unpaid = f"LKAU{secrets.token_hex(3).upper()}"
    oid_ready = f"LKAR{secrets.token_hex(3).upper()}"
    oid_claimed = f"LKAC{secrets.token_hex(3).upper()}"
    tok_unpaid = f"gft_{secrets.token_urlsafe(16)}"
    tok_ready = f"gft_{secrets.token_urlsafe(16)}"
    tok_claimed = f"gft_{secrets.token_urlsafe(16)}"
    now_dt = models.now_gmt7()

    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=oid_unpaid,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP",
                username="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo="0965111222",
                token=f"tok_{secrets.token_hex(8)}",
                amount=30000,
                status="PENDING",
                partner_status="WAITING",
                created_at=now_dt,
            ),
            models.Order(
                order_id=oid_ready,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP",
                username="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo="0965111333",
                token=f"tok_{secrets.token_hex(8)}",
                amount=30000,
                status="PAID",
                partner_status="GIFT_READY",
                paid_at=now_dt,
                created_at=now_dt,
            ),
            models.Order(
                order_id=oid_claimed,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP",
                username="claimed_locket_user",
                target="claimed_locket_user",
                zalo="0965111444",
                token=f"tok_{secrets.token_hex(8)}",
                amount=30000,
                status="COMPLETED",
                partner_status="SUCCESS",
                paid_at=now_dt - timedelta(minutes=5),
                completed_at=now_dt,
                created_at=now_dt - timedelta(minutes=10),
            ),
        ])
        db.add_all([
            models.GiftLink(
                gift_token=tok_unpaid,
                order_code=oid_unpaid,
                service_code="locket",
                package_name="Locket Gold VIP",
                quantity=1,
                sender_name="Sender Unpaid",
                wish_message="Chờ thanh toán",
                claim_status="WAITING_PAYMENT",
                created_at=now_dt,
            ),
            models.GiftLink(
                gift_token=tok_ready,
                order_code=oid_ready,
                service_code="locket",
                package_name="Locket Gold VIP",
                quantity=1,
                sender_name="Sender Ready",
                wish_message="Chờ mở quà",
                claim_status="READY",
                created_at=now_dt,
            ),
            models.GiftLink(
                gift_token=tok_claimed,
                order_code=oid_claimed,
                service_code="locket",
                package_name="Locket Gold VIP",
                quantity=1,
                sender_name="Sender Claimed",
                wish_message="Đã mở quà",
                claim_status="CLAIMED",
                claimed_target="claimed_locket_user",
                claimed_at=now_dt,
                created_at=now_dt - timedelta(minutes=10),
            ),
        ])
        db.commit()

        admin_client = app.test_client()
        r_login = admin_client.post("/api/admin/login", json={"password": "test-admin-pw-gift3d-verify"})
        assert r_login.status_code == 200

        r_gift = admin_client.get("/api/admin/orders?service=locket&order_type=gift")
        assert r_gift.status_code == 200
        d_gift = r_gift.get_json()
        assert d_gift["ok"] is True
        by_oid = {o["order_id"]: o for o in d_gift["orders"]}

        row_unpaid = by_oid[oid_unpaid]
        assert row_unpaid["is_gift"] is True
        assert row_unpaid["gift_token"] == tok_unpaid
        assert row_unpaid["gift_url"] == f"/gift/{tok_unpaid}"
        assert row_unpaid["gift_full_url"] == f"https://dth206.vercel.app/gift/{tok_unpaid}"
        assert row_unpaid["claim_status"] == "WAITING_PAYMENT"
        assert row_unpaid["gift_status"] == "waiting_payment"
        assert row_unpaid["gift_claimed_at"] is None

        row_ready = by_oid[oid_ready]
        assert row_ready["is_gift"] is True
        assert row_ready["gift_token"] == tok_ready
        assert row_ready["gift_url"] == f"/gift/{tok_ready}"
        assert row_ready["gift_full_url"] == f"https://dth206.vercel.app/gift/{tok_ready}"
        assert row_ready["claim_status"] == "READY"
        assert row_ready["gift_status"] == "waiting_claim"
        assert row_ready["gift_claimed_at"] is None

        row_claimed = by_oid[oid_claimed]
        assert row_claimed["is_gift"] is True
        assert row_claimed["gift_token"] == tok_claimed
        assert row_claimed["gift_url"] == f"/gift/{tok_claimed}"
        assert row_claimed["gift_full_url"] == f"https://dth206.vercel.app/gift/{tok_claimed}"
        assert row_claimed["claim_status"] == "CLAIMED"
        assert row_claimed["gift_status"] == "claimed"
        assert isinstance(row_claimed["gift_claimed_at"], str)
        assert row_claimed["gift_claimed_at"].strip() != ""
        assert row_claimed["claimed_target"] == "claimed_locket_user"
    finally:
        db.close()
        _cleanup_db_records(
            order_ids=[oid_unpaid, oid_ready, oid_claimed],
            gift_tokens=[tok_unpaid, tok_ready, tok_claimed],
        )


def test_gift3d_ui_and_stylesheet_markup_contracts():
    app_js = (REPO_ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
    track_html = (REPO_ROOT / "templates" / "track.html").read_text(encoding="utf-8")
    admin_core_js = (REPO_ROOT / "static" / "js" / "admin_core.js").read_text(encoding="utf-8")
    locket_js = (REPO_ROOT / "static" / "js" / "admin" / "locket.js").read_text(encoding="utf-8")
    style_css = (REPO_ROOT / "static" / "css" / "style.css").read_text(encoding="utf-8")
    admin_css = (REPO_ROOT / "static" / "css" / "admin.css").read_text(encoding="utf-8")

    for marker in (
        "buildLookupGiftLinkCardHtml",
        "Link Quà Tặng 3D",
        "Sao chép link quà",
        "Mở hộp quà",
        "Link quà tặng sẽ tự động hiển thị tại đây ngay sau khi đơn được xác nhận thanh toán.",
        "data-copied-label",
    ):
        assert marker in app_js

    for marker in (
        "Link Quà Tặng 3D",
        "Sao chép link quà",
        "Mở hộp quà",
        "Link quà tặng sẽ tự động hiển thị tại đây ngay sau khi đơn được xác nhận thanh toán.",
        "buildTrackGiftCardHtml",
        "word-break: break-all",
    ):
        assert marker in track_html

    for marker in (
        "buildFullGiftUrl",
        "renderGiftMetaHtml",
        "Gift 3D",
        "Copy link quà",
        "Mở hộp quà",
        "order-detail-gift-box",
    ):
        assert marker in admin_core_js

    for marker in (
        "buildFullGiftUrl",
        "Copy link quà",
        "Mở hộp quà",
        "Chờ người nhận mở quà",
        "o.gift_token",
        "o.gift_url",
    ):
        assert marker in locket_js

    for marker in (
        ".dth-lookup-gift-card",
        ".dth-lookup-gift-url",
        "word-break: break-all",
        "padding-bottom: 104px;",
    ):
        assert marker in style_css

    for marker in (
        ".gift-link-inline",
        ".btn-copy-gift-mini",
        ".order-detail-gift-box",
        ".order-detail-gift-url",
        "word-break: break-all",
    ):
        assert marker in admin_css
