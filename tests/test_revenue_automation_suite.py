"""
End-to-end verification suite for the 5 DTHub Revenue & Automation Features:
1. Contextual Tool-to-Order Upsell across 17 free tools & Home URL prefill
2. Customer Self-Claim for Unmatched Bank Transfers (100% auto-match + 1-touch Admin queue)
3. Automated Service Reopen & Stock=0 Restock Alerts via @huonglyai_bot & Email
4. Instant Account Release from Stock Vault -> Chợ Premium + Automated Warranty Replacement
5. 3-Day Pre-Expiry Timed Premium Renewal Reminder + Auto RefundVoucher (/admin/vouchers)
"""
from __future__ import annotations

from datetime import timedelta
import secrets
import time
import uuid

import pytest

import app as app_mod
import models
from services import fulfillment, revenue_automation, tg_shop_stock_service
from services.order_lookup_service import WHITELIST_KEYS
from utils import now_gmt7


@pytest.fixture()
def client():
    app_mod.app.config["TESTING"] = True
    models.init_db()
    revenue_automation.reset_self_claim_rate_limits()
    with app_mod.app.test_client() as c:
        yield c


def _login_admin(client):
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_logged_in"] = True
        sess["admin_role"] = "owner"
        sess["admin_username"] = "test_owner"
        sess["admin_expires_at"] = time.time() + 3600
        sess["admin_2fa_passed"] = True


def _cleanup_test_records(*, order_ids=(), trans_ids=(), prod_ids=(), cat_ids=(), phones=()):
    db = models.SessionLocal()
    try:
        if order_ids:
            db.query(models.PaymentSelfClaim).filter(models.PaymentSelfClaim.order_code.in_(list(order_ids))).delete(synchronize_session=False)
            db.query(models.SupportTicket).filter(models.SupportTicket.order_code.in_(list(order_ids))).delete(synchronize_session=False)
            db.query(models.RefundVoucher).filter(models.RefundVoucher.order_code.in_(list(order_ids))).delete(synchronize_session=False)
            db.query(models.Order).filter(models.Order.order_id.in_(list(order_ids))).delete(synchronize_session=False)
        if trans_ids:
            db.query(models.PaymentSelfClaim).filter(models.PaymentSelfClaim.bank_ft_code.in_(list(trans_ids))).delete(synchronize_session=False)
            db.query(models.UnmatchedTransaction).filter(models.UnmatchedTransaction.trans_id.in_(list(trans_ids))).delete(synchronize_session=False)
        if prod_ids:
            keys = [f"stock_product:{pid}" for pid in prod_ids]
            db.query(models.MaintenanceAlert).filter(models.MaintenanceAlert.service_key.in_(keys)).delete(synchronize_session=False)
            db.query(models.DigitalStockItem).filter(models.DigitalStockItem.product_id.in_(list(prod_ids))).delete(synchronize_session=False)
            db.query(models.DigitalStockProduct).filter(models.DigitalStockProduct.id.in_(list(prod_ids))).delete(synchronize_session=False)
        if cat_ids:
            db.query(models.DigitalStockCategory).filter(models.DigitalStockCategory.id.in_(list(cat_ids))).delete(synchronize_session=False)
        if phones:
            db.query(models.PaymentSelfClaim).filter(models.PaymentSelfClaim.zalo_phone.in_(list(phones))).delete(synchronize_session=False)
            db.query(models.MaintenanceAlert).filter(models.MaintenanceAlert.zalo_phone.in_(list(phones))).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


# ==============================================================================
# 1. Contextual Tool-to-Order Upsell & Prefill Routes
# ==============================================================================
def test_feature1_contextual_upsell_script_and_prefill_routes(client):
    for url in (
        "/?tab=hotlike&uid=1879586756&src=tool_upsell",
        "/?tab=locket&user=dth206&src=tool_upsell",
        "/?tab=mxh&platform=tiktok&prefill=https://www.tiktok.com/@dth206",
        "/lay-uid-facebook-tiktok",
        "/tao-anh-the-locket-lien-quan",
        "/kiem-tra-shadowban-tiktok",
    ):
        resp = client.get(url)
        assert resp.status_code == 200, f"Unexpected {resp.status_code} on {url}"
        html = resp.get_data(as_text=True)
        assert "revenue_automation_ui.js" in html


# ==============================================================================
# 2. Customer Self-Claim for Unmatched Bank Transfers
# ==============================================================================
def test_feature2_payment_self_claim_auto_match_and_admin_one_touch(client, monkeypatch):
    sfx = uuid.uuid4().hex[:6].upper()
    oid_auto = f"HLSC1{sfx}"
    oid_manual = f"HLSC2{sfx}"
    ft_auto = f"FTAUTO{sfx}"
    tx_manual = f"BANKTX{sfx}"
    ft_customer_typed = f"FTUSER{sfx}"
    phone_auto = "0911222333"
    phone_manual = "0944555666"

    # Stub fulfillment network calls so reconciliation settles cleanly offline
    monkeypatch.setattr(fulfillment, "fulfill_single_order", lambda oid: {"ok": True, "order_id": oid})

    db = models.SessionLocal()
    try:
        db.add(models.Order(
            order_id=oid_auto,
            service_type="hotlike",
            uid="1879586756",
            package_name="Tăng 1000 Hot LQ",
            amount=45000,
            status="PENDING",
            zalo=phone_auto,
            token=f"tok_{secrets.token_hex(12)}",
        ))
        db.add(models.UnmatchedTransaction(
            trans_id=ft_auto,
            amount=45000,
            description="CHUYEN KHOAN QUEN GHI MA",
            status="PENDING",
        ))

        db.add(models.Order(
            order_id=oid_manual,
            service_type="hotlike",
            uid="1879586757",
            package_name="Tăng 2000 Hot LQ",
            amount=85000,
            status="PENDING",
            zalo=phone_manual,
            token=f"tok_{secrets.token_hex(12)}",
        ))
        db.add(models.UnmatchedTransaction(
            trans_id=tx_manual,
            amount=85000,
            description="NGUYEN VAN A CK",
            status="PENDING",
        ))
        db.commit()
    finally:
        db.close()

    try:
        # Render /tra-cuu and confirm self-claim UI exists
        page = client.get("/tra-cuu")
        assert page.status_code == 200
        assert "Chuyển khoản quên ghi mã đơn?" in page.get_data(as_text=True)

        # Case A: Exact FT + exact amount -> 100% auto-reconcile
        tiny_png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        res_auto = client.post("/api/public/payment-self-claim", json={
            "amount": 45000,
            "bank_ft_code": ft_auto,
            "zalo_phone": phone_auto,
            "receipt_image_data": tiny_png,
        })
        assert res_auto.status_code == 200
        body_auto = res_auto.get_json()
        assert body_auto["ok"] is True
        assert body_auto["auto_matched"] is True
        assert body_auto["status"] == "AUTO_MATCHED"
        assert body_auto["order_code"] == oid_auto

        db_check = models.SessionLocal()
        try:
            utx = db_check.query(models.UnmatchedTransaction).filter_by(trans_id=ft_auto).first()
            ord_row = db_check.query(models.Order).filter_by(order_id=oid_auto).first()
            assert utx.status == "MATCHED"
            assert utx.matched_order_id == oid_auto
            assert ord_row.status in ("PAID", "PROCESSING", "COMPLETED")
        finally:
            db_check.close()

        # Case B: Customer enters internal FT ref different from bank trans_id -> pairs candidate for 1-touch Admin approval
        res_pend = client.post("/api/public/payment-self-claim", json={
            "amount": 85000,
            "bank_ft_code": ft_customer_typed,
            "zalo_phone": phone_manual,
            "receipt_image_data": tiny_png,
        })
        assert res_pend.status_code == 201
        body_pend = res_pend.get_json()
        assert body_pend["ok"] is True
        assert body_pend["auto_matched"] is False
        assert body_pend["status"] == "PENDING_REVIEW"
        assert body_pend["has_candidate_pair"] is True
        assert body_pend["order_code"] == oid_manual
        claim_code_pend = body_pend["claim_code"]

        # Admin lists pending self-claims and approves in 1 touch
        _login_admin(client)
        list_res = client.get(
            "/api/admin/self-claims?status=PENDING_REVIEW",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert list_res.status_code == 200
        claims_list = list_res.get_json()["claims"]
        matched_claim = next(c for c in claims_list if c["claim_code"] == claim_code_pend)
        claim_id = matched_claim["id"]
        assert matched_claim["candidate_trans_id"] == tx_manual
        assert matched_claim["order_code"] == oid_manual

        app_res = client.post(
            f"/api/admin/self-claims/{claim_id}/approve",
            json={},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert app_res.status_code == 200
        assert app_res.get_json()["ok"] is True

        db_check2 = models.SessionLocal()
        try:
            utx2 = db_check2.query(models.UnmatchedTransaction).filter_by(trans_id=tx_manual).first()
            claim2 = db_check2.get(models.PaymentSelfClaim, claim_id)
            assert utx2.status == "MATCHED"
            assert claim2.status == "APPROVED"
        finally:
            db_check2.close()
    finally:
        _cleanup_test_records(
            order_ids=[oid_auto, oid_manual],
            trans_ids=[ft_auto, tx_manual, ft_customer_typed],
            phones=[phone_auto, phone_manual],
        )


# ==============================================================================
# 3. Automated Reopen & Out-of-Stock Restock Alerts (Telegram + Email)
# ==============================================================================
def test_feature3_restock_and_reopen_alerts_telegram_and_email(client, monkeypatch):
    sent_emails = []
    sent_tg = []

    def _fake_email(to_email, subject, text_body, html_body=""):
        sent_emails.append({"to": to_email, "subject": subject, "body": text_body})
        return {"ok": True, "sent": True, "provider": "mock"}

    monkeypatch.setattr(revenue_automation, "send_transactional_email", _fake_email)
    import services.telegram_customer_service as tg_cust
    monkeypatch.setattr(
        tg_cust,
        "get_customer_bot_config",
        lambda db=None: {"token": "123456:FAKE_TOKEN", "bot_username": "huonglyai_bot"},
    )
    monkeypatch.setattr(
        tg_cust,
        "send_customer_message",
        lambda cid, txt, **kw: (sent_tg.append({"chat_id": str(cid), "text": txt}) or True, ""),
    )

    db = models.SessionLocal()
    cat_id = None
    prod_id = None
    try:
        cat = models.DigitalStockCategory(name_vi=f"Cat Restock {uuid.uuid4().hex[:4]}", is_active=True)
        db.add(cat)
        db.flush()
        cat_id = int(cat.id)

        prod = models.DigitalStockProduct(
            category_id=cat_id,
            name_vi="Netflix 4K Ultra 1 Tháng",
            price_vnd=65000,
            premium_service_key="netflix:nf_test_restock",
            is_active=True,
        )
        db.add(prod)
        db.commit()
        prod_id = int(prod.id)
    finally:
        db.close()

    try:
        # 1. Stock is 0 initially
        avail_res = client.get("/api/public/stock-availability")
        assert avail_res.status_code == 200
        by_key = avail_res.get_json()["by_premium_key"]
        assert by_key["netflix:nf_test_restock"]["available_stock"] == 0
        assert by_key["netflix:nf_test_restock"]["in_stock"] is False

        # 2. Customer subscribes with both Email and Telegram chat_id
        sub_res = client.post("/api/public/restock-alert", json={
            "product_id": prod_id,
            "email": "subscriber@example.com",
            "telegram_chat_id": "77889900",
        })
        assert sub_res.status_code in (200, 201)
        assert sub_res.get_json()["ok"] is True

        # 3. Admin imports stock -> triggers notify_stock_product_restocked automatically
        imp_res = tg_shop_stock_service.bulk_import_stock_items(prod_id, "nf1@mail.com|Pass123")
        assert imp_res["ok"] is True
        assert imp_res["available_stock"] == 1

        assert any(e["to"] == "subscriber@example.com" for e in sent_emails)
        assert any(t["chat_id"] == "77889900" for t in sent_tg)
    finally:
        _cleanup_test_records(prod_ids=[prod_id] if prod_id else (), cat_ids=[cat_id] if cat_id else ())


# ==============================================================================
# 4. Instant Stock Vault -> Chợ Premium Release + Automated Warranty Replacement
# ==============================================================================
def test_feature4_stock_vault_instant_premium_release_and_warranty(client, monkeypatch):
    monkeypatch.setattr(revenue_automation, "send_transactional_email", lambda *a, **k: {"ok": True, "sent": True})

    sfx = uuid.uuid4().hex[:6].upper()
    oid = f"PRVAULT{sfx}"
    buyer_phone = "0977888999"
    prem_key = f"spotify:sp_{sfx.lower()}"

    db = models.SessionLocal()
    cat_id = None
    prod_id = None
    try:
        cat = models.DigitalStockCategory(name_vi=f"Cat Vault {sfx}", is_active=True)
        db.add(cat)
        db.flush()
        cat_id = int(cat.id)

        prod = models.DigitalStockProduct(
            category_id=cat_id,
            name_vi="Spotify Individual 1 Tháng",
            price_vnd=49000,
            warranty_desc="Bảo hành 30 ngày 1 đổi 1",
            premium_service_key=prem_key,
            is_active=True,
        )
        db.add(prod)
        db.commit()
        prod_id = int(prod.id)
    finally:
        db.close()

    try:
        # Load 2 accounts into Stock Vault (1 initial + 1 backup for warranty)
        tg_shop_stock_service.bulk_import_stock_items(
            prod_id,
            f"sp_initial_{sfx}@mail.com|Secret1\nsp_warranty_{sfx}@mail.com|Secret2",
        )

        # Create PAID Chợ Premium order
        db2 = models.SessionLocal()
        try:
            ord_obj = models.Order(
                order_id=oid,
                service_type="premium",
                uid="buyer@gmail.com",
                package_name="Spotify Premium - Gói 1 Tháng",
                amount=49000,
                status="PAID",
                zalo=buyer_phone,
                token=f"tok_{secrets.token_hex(12)}",
            )
            ord_obj.set_extra("platform", "spotify")
            ord_obj.set_extra("package_id", f"sp_{sfx.lower()}")
            ord_obj.set_extra("duration", "1 tháng")
            db2.add(ord_obj)
            db2.commit()
        finally:
            db2.close()

        # Fulfill order -> must instantly claim first account from Stock Vault!
        f_res = fulfillment.fulfill_single_order(oid)
        assert f_res["ok"] is True
        assert f_res["status"] == "COMPLETED"
        assert f_res.get("auto_vault") is True

        # Lookup via /api/tra-cuu -> verify strict WHITELIST_KEYS invariant + top-level premium_delivery
        lk_res = client.post("/api/tra-cuu", json={"order_code": oid, "phone": buyer_phone})
        assert lk_res.status_code == 200
        lk_body = lk_res.get_json()
        assert set(lk_body["order"].keys()) == set(WHITELIST_KEYS)
        pd = lk_body["premium_delivery"]
        assert pd["has_delivery"] is True
        assert pd["delivery_info"] == f"sp_initial_{sfx}@mail.com|Secret1"
        assert pd["can_claim_warranty"] is True
        assert pd["warranty_max"] == 1
        assert pd["warranty_used"] == 0

        # 1st Warranty Claim -> auto-dispenses backup account from Stock Vault!
        w1 = client.post("/api/public/orders/warranty-claim", json={
            "order_code": oid,
            "phone": buyer_phone,
            "reason": "Tài khoản báo sai mật khẩu đăng nhập",
        })
        assert w1.status_code == 200
        w1_body = w1.get_json()
        assert w1_body["ok"] is True
        assert w1_body["resolution"] == "auto_replaced"
        assert w1_body["new_delivery_info"] == f"sp_warranty_{sfx}@mail.com|Secret2"
        assert w1_body["warranty_used"] == 1

        # 2nd Warranty Claim (quota 1/1 exhausted) -> opens SupportTicket in /admin/inbox!
        w2 = client.post("/api/public/orders/warranty-claim", json={
            "order_code": oid,
            "phone": buyer_phone,
            "reason": "Cần hỗ trợ đăng nhập lại trên thiết bị thứ 2",
        })
        assert w2.status_code == 200
        w2_body = w2.get_json()
        assert w2_body["ok"] is True
        assert w2_body["resolution"] == "ticket_created"
        assert str(w2_body["ticket_code"]).startswith("TK")
    finally:
        _cleanup_test_records(
            order_ids=[oid],
            prod_ids=[prod_id] if prod_id else (),
            cat_ids=[cat_id] if cat_id else (),
            phones=[buyer_phone],
        )


# ==============================================================================
# 5. 3-Day Pre-Expiry Timed Premium Renewal Reminder + Auto RefundVoucher
# ==============================================================================
def test_feature5_premium_renewal_reminder_generates_active_voucher_idempotently(client, monkeypatch):
    sent_emails = []
    monkeypatch.setattr(
        revenue_automation,
        "send_transactional_email",
        lambda to_e, subj, body, html_body="": (sent_emails.append((to_e, subj, body)) or {"ok": True, "sent": True}),
    )

    sfx = uuid.uuid4().hex[:6].upper()
    oid = f"PRRENEW{sfx}"
    buyer_phone = "0966111222"
    exp_in_2_days = (now_gmt7() + timedelta(days=2)).isoformat()

    db = models.SessionLocal()
    try:
        ord_obj = models.Order(
            order_id=oid,
            service_type="premium",
            uid="canva_user@example.com",
            package_name="Canva Pro - Gói 3 Tháng",
            amount=120000,
            status="COMPLETED",
            zalo=buyer_phone,
            token=f"tok_{secrets.token_hex(12)}",
            created_at=now_gmt7() - timedelta(days=88),
        )
        ord_obj.set_extra("platform", "canva")
        ord_obj.set_extra("package_id", "cv_3m")
        ord_obj.set_extra("duration", "3 tháng")
        ord_obj.set_extra("premium_expires_at", exp_in_2_days)
        db.add(ord_obj)
        db.commit()
    finally:
        db.close()

    try:
        _login_admin(client)
        run1 = client.post(
            "/api/admin/premium-renewals/run",
            json={"days_before": 3},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert run1.status_code == 200
        b1 = run1.get_json()
        assert b1["ok"] is True
        assert b1["reminded_count"] >= 1
        assert b1["vouchers_created"] >= 1

        # Verify voucher exists in refund_vouchers with 10% of 120,000 = 12,000đ & bound to buyer_phone
        db_v = models.SessionLocal()
        try:
            v = db_v.query(models.RefundVoucher).filter_by(order_code=oid).first()
            assert v is not None
            assert v.code.startswith("GH")
            assert v.status == "ACTIVE"
            assert v.amount == 12000
            assert v.initial_amount == 12000
            assert v.bound_target == buyer_phone
            v_code = v.code
        finally:
            db_v.close()

        # Verify email contained the generated GH voucher code & 1-click renewal URL
        matching_emails = [e for e in sent_emails if e[0] == "canva_user@example.com"]
        assert len(matching_emails) == 1
        assert v_code in matching_emails[0][2]
        assert f"voucher={v_code}" in matching_emails[0][2]

        # Run 2nd time -> must be strictly idempotent (no duplicate voucher or email for oid)
        run2 = client.post(
            "/api/admin/premium-renewals/run",
            json={"days_before": 3},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert run2.status_code == 200
        matching_emails_after = [e for e in sent_emails if e[0] == "canva_user@example.com"]
        assert len(matching_emails_after) == 1
    finally:
        _cleanup_test_records(order_ids=[oid], phones=[buyer_phone])
