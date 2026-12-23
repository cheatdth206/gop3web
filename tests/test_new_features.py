import secrets
from datetime import timedelta

import models
from app import app
import app as app_module


def test_telegram_admin_inline_webhook_auth_and_actions(monkeypatch):
    import services.telegram_bot as tg_bot
    import services.partners as partners

    oid = f"HLTG{secrets.token_hex(3).upper()}"
    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="hotlike",
                package_id="fire",
                package_name="Hot lửa",
                amount=30000,
                status="PENDING",
                partner_status="WAITING",
                uid="9911223344",
                zalo="0911223344",
                ip_address="203.0.113.55",
                token=f"tok_{secrets.token_hex(6)}",
                created_at=models.now_gmt7(),
                expires_at=models.now_gmt7() + timedelta(minutes=15),
            )
        )
        db.commit()

        import services.telegram_admin_bot as tg_admin
        bot_token = secrets.token_urlsafe(24)
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
        monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
        monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "777888999")
        wh_secret = tg_admin.compute_telegram_webhook_secret(bot_token)
        monkeypatch.setattr(
            app_module,
            "load_config",
            lambda: {
                "telegram": {
                    "bot_token": bot_token,
                    "chat_id": "777888999",
                }
            },
        )

        tg_calls = []
        monkeypatch.setattr(
            tg_bot.requests,
            "post",
            lambda url, **kw: tg_calls.append((url, kw)) or type("R", (), {"status_code": 200, "json": lambda self: {"ok": True}, "text": "{}"})(),
        )
        monkeypatch.setattr(
            app_module.requests,
            "post",
            lambda url, **kw: tg_calls.append((url, kw)) or type("R", (), {"status_code": 200, "json": lambda self: {"ok": True}, "text": "{}"})(),
        )
        monkeypatch.setattr(partners, "autonhanh_process_order", lambda o, force=False: (True, {"id": "AN-OK"}))

        tg_bot.send_admin_order_alert(oid, "TEST ALERT", "Chi tiết đơn")
        assert any("sendMessage" in u and "adm:approve:" in str(k) for u, k in tg_calls)
        assert all(bot_token in u for u, _ in tg_calls)

        client = app.test_client()

        # Missing webhook secret -> HTTP 200 ignored even for admin sender
        r_no_sec = client.post(
            "/api/telegram/webhook",
            json={
                "callback_query": {
                    "id": "cb_nosec",
                    "from": {"id": 777888999},
                    "message": {"chat": {"id": 777888999}, "message_id": 9},
                    "data": f"adm:refund:{oid}",
                }
            },
        )
        assert r_no_sec.status_code == 200
        assert r_no_sec.get_json().get("ignored") is True
        db.expire_all()
        assert db.query(models.RefundVoucher).filter_by(order_id=oid).first() is None

        # Valid secret + unauthorized sender -> HTTP 200 ignored (no Telegram retry loop) and order stays PENDING
        r_bad_user = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={
                "callback_query": {
                    "id": "cb1",
                    "from": {"id": 123456},
                    "message": {"chat": {"id": 777888999}},
                    "data": f"adm:approve:{oid}",
                }
            },
        )
        assert r_bad_user.status_code == 200
        assert r_bad_user.get_json().get("ignored") is True
        db.expire_all()
        assert db.get(models.Order, oid).status == "PENDING"

        # Mock successful bank reconciliation before a legitimate refund/approval.
        paid_order = db.get(models.Order, oid)
        paid_order.status = "PAID"
        paid_order.paid_at = models.now_gmt7()
        db.commit()

        # Valid secret + admin refund callback -> issues voucher into refund_vouchers.
        r_ref = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={
                "callback_query": {
                    "id": "cb3",
                    "from": {"id": 777888999},
                    "message": {"chat": {"id": 777888999}, "message_id": 10},
                    "data": f"adm:refund:{oid}",
                }
            },
        )
        assert r_ref.status_code == 200
        db.expire_all()
        voucher = db.query(models.RefundVoucher).filter_by(order_id=oid).first()
        assert voucher is not None
        assert voucher.amount == 30000

        # Valid secret + admin approve callback -> approves & dispatches order.
        r_app = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={
                "callback_query": {
                    "id": "cb4",
                    "from": {"id": 777888999},
                    "message": {"chat": {"id": 777888999}, "message_id": 11},
                    "data": f"adm:approve:{oid}",
                }
            },
        )
        assert r_app.status_code == 200
        db.expire_all()
        updated = db.get(models.Order, oid)
        assert updated.status in ("PAID", "PROCESSING", "COMPLETED")
    finally:
        db.rollback()
        v = db.query(models.RefundVoucher).filter_by(order_id=oid).first()
        if v:
            db.delete(v)
        o = db.get(models.Order, oid)
        if o:
            db.delete(o)
        db.commit()
        db.close()


def test_telegram_webhook_accepts_customer_start_without_webhook_secret(monkeypatch):
    """Critical #5: Webhook is strictly fail-closed on invalid/missing secret; valid secret processes customer /start."""
    import services.telegram_admin_bot as tg_admin
    sent = []
    bot_token = secrets.token_urlsafe(24)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    wh_secret = tg_admin.compute_telegram_webhook_secret(bot_token)
    monkeypatch.setattr(
        app_module,
        "load_config",
        lambda: {"telegram": {"bot_token": bot_token, "chat_id": "777888999"}},
    )
    monkeypatch.setattr(app_module, "send_telegram_msg", lambda text, chat_id=None: sent.append((text, chat_id)) or True)

    # Wrong secret -> 200 ignored, nothing sent
    resp_bad = app.test_client().post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "ignored"},
        json={"message": {"from": {"id": 123456}, "chat": {"id": 55443322}, "text": "/start order_MISSING"}},
    )
    assert resp_bad.status_code == 200
    assert resp_bad.get_json() == {"ok": True, "ignored": True}
    assert sent == []

    # Valid secret -> processes customer /start and replies cleanly
    response = app.test_client().post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
        json={"message": {"from": {"id": 123456}, "chat": {"id": 55443322}, "text": "/start order_MISSING"}},
    )
    assert response.status_code == 200
    assert response.get_json()["ok"] is True
    assert sent and sent[0][1] == 55443322


def test_telegram_webhook_tracks_direct_order_codes_and_cart_children(monkeypatch):
    from services.telegram_bot import extract_telegram_order_code, build_telegram_start_param
    import services.telegram_admin_bot as tg_admin

    assert extract_telegram_order_code("/start order_lkz35dnq") == "LKZ35DNQ"
    assert extract_telegram_order_code("https://example.test/track/hl12345") == "HL12345"

    sent = []
    bot_token = secrets.token_urlsafe(24)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    wh_secret = tg_admin.compute_telegram_webhook_secret(bot_token)
    monkeypatch.setattr(app_module, "load_config", lambda: {"telegram": {}})
    monkeypatch.setattr(
        app_module,
        "send_telegram_msg",
        lambda text, chat_id=None: sent.append((str(text), str(chat_id))) or True,
    )

    orders = [
        models.Order(
            order_id="LKZ35DNQ",
            service_type="locket",
            package_name="Locket Gold",
            amount=20000,
            status="PAID",
            zalo="0901112222",
            token=f"tg_{secrets.token_hex(8)}",
            quantity=1,
            delivered=1,
            created_at=models.now_gmt7(),
        ),
        models.Order(
            order_id="HL12345",
            service_type="hotlike",
            package_name="Hotlike",
            amount=10000,
            status="PROCESSING",
            zalo="0903334444",
            token=f"tg_{secrets.token_hex(8)}",
            quantity=1000,
            delivered=250,
            created_at=models.now_gmt7(),
        ),
        models.Order(
            order_id="CSBATCH01",
            service_type="chungsuc",
            package_name="Chung Sức",
            amount=10000,
            status="PENDING",
            zalo="0905556666",
            token=f"tg_{secrets.token_hex(8)}",
            quantity=1,
            delivered=0,
            batch_code="CARTAB12345",
            created_at=models.now_gmt7(),
        ),
        models.Order(
            order_id="MXHBATCH01",
            service_type="mxh",
            package_name="MXH",
            amount=10000,
            status="PENDING",
            zalo="0905556666",
            token=f"tg_{secrets.token_hex(8)}",
            quantity=100,
            delivered=0,
            batch_code="CARTAB12345",
            created_at=models.now_gmt7(),
        ),
    ]
    order_ids = [order.order_id for order in orders]
    db = models.SessionLocal()
    try:
        for order_id in order_ids:
            existing = db.get(models.Order, order_id)
            if existing:
                db.delete(existing)
        db.commit()
        db.add_all(orders)
        db.commit()

        client = app.test_client()
        # Critical #7: Unverified bare order code must NOT bind telegram_chat_id
        r_unverified = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={"message": {"from": {"id": 99990001}, "chat": {"id": 99990001}, "text": "#LKZ35DNQ"}},
        )
        assert r_unverified.status_code == 200
        db.expire_all()
        assert db.get(models.Order, "LKZ35DNQ").telegram_chat_id is None

        # Verified via Zalo phone OR signed HMAC deep link binds cleanly
        for order_code, text_msg, chat_id in (
            ("LKZ35DNQ", "#LKZ35DNQ 0901112222", 55443322),
            ("HL12345", f"/start {build_telegram_start_param('HL12345')}", 66554433),
        ):
            response = client.post(
                "/api/telegram/webhook",
                headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
                json={
                    "message": {
                        "from": {"id": chat_id},
                        "chat": {"id": chat_id},
                        "text": text_msg,
                    }
                },
            )
            assert response.status_code == 200
            db.expire_all()
            order = db.get(models.Order, order_code)
            assert order.telegram_chat_id == str(chat_id)
            reply = sent[-1][0]
            assert order.order_id in reply
            assert order.status in reply
            assert "Tiến độ:" in reply
            assert "Bot đã bật theo dõi tự động." in reply

        cart_response = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={
                "message": {
                    "from": {"id": 77665544},
                    "chat": {"id": 77665544},
                    "text": "CARTAB12345 0905556666",
                }
            },
        )
        assert cart_response.status_code == 200
        db.expire_all()
        cart_orders = db.query(models.Order).filter_by(batch_code="CARTAB12345").all()
        assert len(cart_orders) == 2
        assert all(order.telegram_chat_id == "77665544" for order in cart_orders)
        assert "CSBATCH01" in sent[-1][0]
        assert "MXHBATCH01" in sent[-1][0]

    finally:
        db.rollback()
        for order_id in order_ids:
            existing = db.get(models.Order, order_id)
            if existing:
                db.delete(existing)
        db.commit()
        db.close()


def test_telegram_webhook_reports_unknown_order_without_crashing(monkeypatch):
    import services.telegram_admin_bot as tg_admin
    sent = []
    bot_token = secrets.token_urlsafe(24)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    wh_secret = tg_admin.compute_telegram_webhook_secret(bot_token)
    monkeypatch.setattr(app_module, "load_config", lambda: {"telegram": {}})
    monkeypatch.setattr(app_module, "send_telegram_msg", lambda text, chat_id=None: sent.append(text) or True)

    response = app.test_client().post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
        json={
            "message": {
                "from": {"id": 55443322},
                "chat": {"id": 55443322},
                "text": "HLNOTFOUND",
            }
        },
    )

    assert response.status_code == 200
    assert sent[-1] == (
        "Không tìm thấy mã đơn HLNOTFOUND. Vui lòng kiểm tra lại mã đơn "
        "(VD: HL..., LK..., CS...) và gửi lại."
    )


def test_telegram_webhook_guides_customer_on_empty_start(monkeypatch):
    import services.telegram_admin_bot as tg_admin
    sent = []
    bot_token = secrets.token_urlsafe(24)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    wh_secret = tg_admin.compute_telegram_webhook_secret(bot_token)
    monkeypatch.setattr(app_module, "load_config", lambda: {"telegram": {}})
    monkeypatch.setattr(
        app_module, "send_telegram_msg", lambda text, chat_id=None: sent.append(text) or True
    )

    response = app.test_client().post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
        json={
            "message": {
                "from": {"id": 55443322},
                "chat": {"id": 55443322},
                "text": "/start",
            }
        },
    )

    assert response.status_code == 200
    assert sent[-1] == (
        "Chào bạn! Hãy gửi trực tiếp mã đơn hàng "
        "(VD: HL..., LK..., CS...) vào đây để bot tự động theo dõi và báo tiến độ cho bạn."
    )


def test_telegram_admin_button_requires_admin_sender_not_admin_chat(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", secrets.token_urlsafe(24))
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "777888999")
    monkeypatch.setattr(
        app_module,
        "load_config",
        lambda: {"telegram": {"bot_token": secrets.token_urlsafe(24), "chat_id": "777888999"}},
    )
    monkeypatch.setattr(
        app_module.requests,
        "post",
        lambda *args, **kwargs: type("R", (), {"status_code": 200, "json": lambda self: {"ok": True}, "text": "{}"})(),
    )
    actions = []
    monkeypatch.setattr(app_module, "handle_admin_bank_scan", lambda: actions.append("bank") or "ran")

    response = app.test_client().post(
        "/api/telegram/webhook",
        json={
            "callback_query": {
                "id": "cb-unauthorized",
                "from": {"id": 123456},
                "message": {"chat": {"id": 777888999}},
                "data": "btn:bank",
            }
        },
    )

    assert response.status_code == 200
    assert actions == []

    response_command = app.test_client().post(
        "/api/telegram/webhook",
        json={"message": {"from": {"id": 123456}, "chat": {"id": 777888999}, "text": "/bank"}},
    )
    assert response_command.status_code == 200
    assert actions == []


def test_telegram_bot_username_is_resolved_and_cached_from_env_token(monkeypatch):
    import services.telegram_bot as tg_bot

    calls = []
    bot_token = secrets.token_urlsafe(24)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.setattr(
        tg_bot.requests,
        "get",
        lambda url, **kwargs: calls.append((url, kwargs))
        or type("R", (), {"status_code": 200, "json": lambda self: {"ok": True, "result": {"username": "actual_bot"}}})(),
    )

    assert tg_bot.get_telegram_bot_username() == "actual_bot"
    assert tg_bot.get_telegram_bot_username() == "actual_bot"
    assert len(calls) == 1
    assert calls[0][0] == f"https://api.telegram.org/bot{bot_token}/getMe"


def test_cart_batch_checkout_and_bank_reconciliation_activates_children(monkeypatch, mock_verified_locket_profiles):
    import config_manager
    import routes.orders as orders_routes
    import services.bank as bank_service
    import services.telegram_bot as tg_bot
    from locket_api import LocketAPI

    # Simulated Locket provider, not a network or deadline-dependent lookup.
    monkeypatch.setattr(LocketAPI, "resolve_uid", lambda self, username, **kwargs: "qa_test_uid_1234567890123456")

    test_cfg = {
        "payment": {"bank_id": "970454", "bank_name": "BVBank", "account_number": "9999", "account_name": "SHOP"},
        "locket_packages": {
            "with_dns": {"id": "with_dns", "name": "Giữ Gold", "price": 30000, "cost_price": 5000, "has_dns": True}
        },
        "hotlike_services": {
            "fire": {"enabled": True, "min_quantity": 2000, "markup_percent": 200, "mother_price_per_thousand": 5000}
        },
        "services_enabled": {"hotlike": True, "locket": True, "chungsuc": True, "mxh": True, "premium": True},
    }

    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: test_cfg)
    monkeypatch.setattr(orders_routes, "verify_turnstile", lambda t, ip: True)
    monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)
    monkeypatch.setattr(
        orders_routes,
        "get_autonanh_service_status",
        lambda code="FOLLOWHOT", force_refresh=False: {"is_maintenance": False, "reason": ""},
    )
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    fulfilled = []
    monkeypatch.setattr(
        bank_service,
        "autonhanh_process_order",
        lambda o: fulfilled.append(o["order_id"]) or (True, {"id": "AN-BATCH"}),
    )

    client = app.test_client()
    child_ids = []
    tx_id = f"cart-tx-{secrets.token_hex(5)}"
    try:
        res = client.post(
            "/api/cart/checkout",
            json={
                "privacy_consent": True,
                "zalo": "0933445566",
                "items": [
                    {"service_type": "locket", "username": "giftuser99", "package_type": "with_dns", "amount": 1},
                    {"service_type": "hotlike", "service_key": "fire", "uid": "1122334455", "quantity": 2000, "amount": 1},
                ],
            },
        )
        assert res.status_code == 200
        body = res.get_json()
        assert body["success"] is True
        batch_code = body["batch_code"]
        assert batch_code.startswith("CART")
        # Server ignored client price=1: 30000 + (2000*10) = 50000
        assert body["total_amount"] == 50000
        assert len(body["orders"]) == 2
        child_ids = [o["order_code"] for o in body["orders"]]
        assert batch_code in body["qr_url"]

        matched = bank_service.match_and_process_transactions([
            {
                "transaction_id": tx_id,
                "transferAmount": 50000,
                "description": f"Thanh toan {batch_code}",
            }
        ])
        assert set(child_ids).issubset(set(matched))
        assert child_ids[1] in fulfilled

        db = models.SessionLocal()
        try:
            for cid in child_ids:
                row = db.get(models.Order, cid)
                assert row is not None
                assert row.batch_code == batch_code
                if row.service_type == "locket":
                    assert row.status == "COMPLETED"
                    assert row.partner_status == "SUCCESS"
                else:
                    assert row.status in ("PAID", "PROCESSING", "COMPLETED")
        finally:
            db.close()
    finally:
        db = models.SessionLocal()
        try:
            for cid in child_ids:
                row = db.get(models.Order, cid)
                if row:
                    db.delete(row)
            pt = db.query(models.ProcessedTransaction).filter_by(transaction_id=tx_id).first()
            if pt:
                db.delete(pt)
            db.commit()
        finally:
            db.close()


def test_cart_gift_is_created_waiting_for_payment_and_becomes_ready(monkeypatch):
    import routes.orders as orders_routes
    import services.partners as partners
    import services.telegram_bot as tg_bot

    cfg = {
        "payment": {"bank_id": "970454", "bank_name": "BVBank", "account_number": "9999", "account_name": "SHOP"},
        "locket_packages": {"no_dns": {"name": "Không Giữ Gold", "price": 10000}},
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "mother_price_per_thousand": 1000,
                "markup_percent": 200,
            }
        },
        "services": [{"service_id": "mxh-1", "name": "Likes", "min": 10, "max": 1000, "price_per_unit": 10}],
        "services_enabled": {"locket": True},
    }
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: cfg)
    monkeypatch.setattr(
        orders_routes,
        "_create_payment_qr_details",
        lambda amount, order_id, *args: {
            "qr_url": "https://example.test/qr",
            "bank_name": "BVBank",
            "bank_number": "9999",
            "bank_holder_name": "SHOP",
        },
    )
    monkeypatch.setattr(orders_routes, "verify_turnstile", lambda token, ip: True)
    monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *args, **kwargs: (True, "ok"))
    pushed = []
    monkeypatch.setattr(partners, "autonhanh_process_order", lambda order, **kwargs: pushed.append(order["order_id"]) or (True, {}))
    monkeypatch.setattr(partners, "tangtim_process_order", lambda order: pushed.append(order["order_id"]) or (True, {}))

    client = app.test_client()
    order_ids = []
    gift_tokens = []
    try:
        response = client.post(
            "/api/cart/checkout",
            json={
                "privacy_consent": True,
                "zalo": "0933445566",
                "items": [
                    {"service_type": "hotlike", "service_key": "fire", "quantity": 2000, "is_gift": True},
                    {"service_type": "locket", "package_type": "no_dns", "is_gift": True},
                    {"service_type": "mxh", "service_id": "mxh-1", "quantity": 100, "is_gift": True},
                ],
            },
        )
        assert response.status_code == 200
        gift_orders = response.get_json()["orders"]
        order_ids = [gift_order["order_id"] for gift_order in gift_orders]
        gift_tokens = [gift_order["gift_token"] for gift_order in gift_orders]
        assert all(gift_order["gift_url"] == f"/gift/{gift_order['gift_token']}" for gift_order in gift_orders)
        assert all(gift_order["target"] == "GIFT_PENDING" for gift_order in gift_orders)

        db = models.SessionLocal()
        try:
            for order_id, gift_token in zip(order_ids, gift_tokens):
                order = db.get(models.Order, order_id)
                assert order.status == "PENDING"
                assert models.get_public_gift_info(db, gift_token)["claim_status"] == "WAITING_PAYMENT"
                order.status = "PAID"
            db.commit()
            for order_id in order_ids:
                order = db.get(models.Order, order_id)
                assert models.mark_gift_ready_by_order(db, order_id)
                assert models.is_gift_order(db, order)
        finally:
            db.close()

        for order_id in order_ids:
            paid_status = client.get(f"/api/orders/{order_id}/status").get_json()
            client_order = paid_status["order"]
            assert client_order["dns_link"] is None
            assert client_order["module_link"] is None
            assert "signed_module_url" not in client_order
            assert "shadowrocket_install_url" not in client_order

        batch_code = response.get_json()["batch_code"]
        paid_response = client.post("/api/order/confirm-paid", json={"order_id": batch_code})
        assert paid_response.status_code == 200
        assert pushed == []

        for gift_token, gift_order in zip(gift_tokens, gift_orders):
            if gift_order["service_type"] == "hotlike":
                # High #18: non-numeric Hotlike UID rejected with 400
                bad_claim = client.post(
                    f"/api/gift/{gift_token}/claim",
                    json={"target": "recipient_account"},
                )
                assert bad_claim.status_code == 400
                target_val = "1122334455"
            else:
                target_val = "recipient_account"
            claim = client.post(
                f"/api/gift/{gift_token}/claim",
                json={"target": target_val},
            )
            assert claim.status_code == 200
            assert claim.get_json()["success"] is True
            if gift_order["service_type"] == "locket":
                assert claim.get_json().get("dns_link") is None
                assert claim.get_json().get("module_link") is None
        assert set(pushed) == {order_ids[0], order_ids[2]}
        db = models.SessionLocal()
        try:
            lk_order = db.get(models.Order, order_ids[1])
            assert lk_order is not None
            assert lk_order.status == "COMPLETED"
            assert lk_order.partner_status == "SUCCESS"
        finally:
            db.close()

        locket_claim = client.post(
            f"/api/gift/{gift_tokens[1]}/claim",
            json={"target": "another_recipient"},
        )
        assert locket_claim.status_code == 409
        assert client.get(f"/api/gift/{gift_tokens[1]}").get_json()["claim_status"] == "CLAIMED"
    finally:
        db = models.SessionLocal()
        try:
            for gift_token in gift_tokens:
                gift = db.query(models.GiftLink).filter_by(gift_token=gift_token).first()
                if gift:
                    db.delete(gift)
            for order_id in order_ids:
                order = db.get(models.Order, order_id)
                if order:
                    db.delete(order)
            db.commit()
        finally:
            db.close()


def test_gift_link_hides_price_and_blocks_double_claim(monkeypatch):
    import routes.orders as orders_routes
    import services.telegram_bot as tg_bot

    test_cfg = {
        "payment": {"bank_id": "970454", "bank_name": "BVBank", "account_number": "9999", "account_name": "SHOP"},
        "locket_packages": {
            "with_dns": {"id": "with_dns", "name": "Giữ Gold", "price": 30000, "cost_price": 5000, "has_dns": True}
        },
        "services_enabled": {"locket": True},
    }
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: test_cfg)
    monkeypatch.setattr(orders_routes, "verify_turnstile", lambda t, ip: True)
    monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)
    monkeypatch.setattr(orders_routes, "notify_new_order", lambda o: None)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    client = app.test_client()
    oid = None
    gift_token = None
    try:
        r_create = client.post(
            "/api/order/create",
            json={
                "privacy_consent": True,
                "service_type": "locket",
                "package_type": "with_dns",
                "zalo": "0988112233",
                "is_gift": True,
                "sender_name": "Ban Bi Mat",
                "wish_message": "Chuc mung sinh nhat!",
            },
        )
        assert r_create.status_code == 200
        d = r_create.get_json()
        assert d["success"] is True
        oid = d["order_code"]
        gift_token = d["gift_token"]
        assert d["gift_url"].endswith(gift_token)

        # Public gift API & page never expose amount or order_code
        r_pub = client.get(f"/api/gift/{gift_token}")
        assert r_pub.status_code == 200
        pub_json = r_pub.get_json()
        assert "amount" not in pub_json
        assert "order_code" not in pub_json
        assert pub_json["sender_name"] == "Ban Bi Mat"
        assert pub_json["claim_status"] == "WAITING_PAYMENT"

        # Claim before payment -> 400
        r_early = client.post(f"/api/gift/{gift_token}/claim", json={"target": "alice_locket"})
        assert r_early.status_code == 400

        # Mark PAID -> gift becomes READY
        db = models.SessionLocal()
        try:
            o = db.get(models.Order, oid)
            o.status = "PAID"
            db.commit()
            assert models.mark_gift_ready_by_order(db, oid) is True
        finally:
            db.close()

        paid_status = client.get(f"/api/orders/{oid}/status").get_json()
        assert paid_status["order"]["dns_link"] is None
        assert paid_status["order"]["module_link"] is None
        assert "signed_module_url" not in paid_status["order"]
        assert "shadowrocket_install_url" not in paid_status["order"]

        # First claim succeeds
        r_claim1 = client.post(f"/api/gift/{gift_token}/claim", json={"username": "alice_locket"})
        assert r_claim1.status_code == 200
        assert r_claim1.get_json()["success"] is True
        assert r_claim1.get_json()["dns_link"]
        assert r_claim1.get_json()["module_link"]
        db = models.SessionLocal()
        try:
            claimed_lk = db.get(models.Order, oid)
            assert claimed_lk is not None
            assert claimed_lk.status == "COMPLETED"
            assert claimed_lk.partner_status == "SUCCESS"
        finally:
            db.close()

        # Second claim blocked -> 409
        r_claim2 = client.post(f"/api/gift/{gift_token}/claim", json={"username": "bob_locket"})
        assert r_claim2.status_code == 409
    finally:
        db = models.SessionLocal()
        try:
            if gift_token:
                gl = db.query(models.GiftLink).filter_by(gift_token=gift_token).first()
                if gl:
                    db.delete(gl)
            if oid:
                o = db.get(models.Order, oid)
                if o:
                    db.delete(o)
            db.commit()
        finally:
            db.close()


def test_system_status_page_and_five_groups(monkeypatch):
    import routes.orders as orders_routes

    orders_routes._STATUS_CACHE["ts"] = 0.0
    orders_routes._STATUS_CACHE["data"] = None
    monkeypatch.setattr(
        orders_routes,
        "get_autonanh_service_status",
        lambda code="FOLLOWHOT", force_refresh=False: {"is_maintenance": False, "reason": ""},
    )

    client = app.test_client()
    r_html = client.get("/status")
    assert r_html.status_code == 200

    r_api = client.get("/api/system/status")
    assert r_api.status_code == 200
    payload = r_api.get_json()
    codes = [s["code"] for s in payload["services"]]
    assert codes == ["CHUNGSUC", "HOTLIKE", "LOCKET", "MXH", "AUTOBANK"]
    for item in payload["services"]:
        assert str(item["state"]).lower() in ("operational", "degraded", "maintenance")
        assert item["avg_seconds_1h"] is None or isinstance(item["avg_seconds_1h"], (int, float))


def test_margin_guard_auto_raise_and_auto_pause(monkeypatch):
    import services.partners as partners

    alerts = []
    mem_cfg = {
        "margin_guard": {"enabled": True, "min_margin_pct": 20.0, "action_mode": "auto_raise", "round_step": 500},
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "markup_percent": 110,
                "mother_price_per_thousand": 5000,
                "sale_price_per_thousand": 8500,
            }
        },
    }
    monkeypatch.setattr(partners.config_manager, "load_config", lambda: mem_cfg)
    monkeypatch.setattr(partners.config_manager, "save_config", lambda c: mem_cfg.update(c) or True)
    monkeypatch.setattr(partners, "send_telegram_msg", lambda msg, **kw: alerts.append(msg) or (True, "ok"))

    # Cost jumped to 8000 while current sale price is 8500 (< 8000 * 1.2 = 9600) -> raised & rounded to 10000
    res_raise = partners.enforce_hotlike_margin_guard({"fire": 8000}, cfg=mem_cfg)
    assert res_raise["triggered_count"] == 1
    assert mem_cfg["hotlike_services"]["fire"]["sale_price_per_thousand"] == 10000
    assert mem_cfg["hotlike_services"]["fire"]["enabled"] is True
    assert len(alerts) == 1

    # Switch to auto_pause when cost spikes to 12000 (sale 10000 < 12000 * 1.2 = 14400)
    mem_cfg["margin_guard"]["action_mode"] = "auto_pause"
    res_pause = partners.enforce_hotlike_margin_guard({"fire": 12000}, cfg=mem_cfg)
    assert res_pause["triggered_count"] == 1
    assert mem_cfg["hotlike_services"]["fire"]["enabled"] is False
    assert len(alerts) == 2


def test_daily_digest_cron_requires_secret_and_reports_net_profit(monkeypatch):
    import routes.orders as orders_routes
    import services.partners as partners
    import services.telegram_bot as tg_bot

    oid = "DTHDIGEST01"
    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="locket",
                package_name="Giữ Gold",
                amount=30000,
                cost_amount=5000,
                status="COMPLETED",
                token=f"tok_{secrets.token_hex(6)}",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        monkeypatch.setenv("CRON_SECRET", "cron-digest-secret")
        monkeypatch.setattr(
            partners,
            "fetch_mother_balance_and_alert",
            lambda force=False: {"ok": True, "balance": 88000, "threshold": 2000, "low_balance": False, "alert_sent": False},
        )
        sent = []
        monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda msg, **kw: sent.append(msg) or (True, "ok"))

        client = app.test_client()
        r_unauth = client.post("/api/cron/daily-digest", headers={"Authorization": "Bearer wrong"})
        assert r_unauth.status_code in (401, 403)

        r_ok = client.post("/api/cron/daily-digest", headers={"Authorization": "Bearer cron-digest-secret"})
        assert r_ok.status_code == 200
        j = r_ok.get_json()
        assert j["ok"] is True
        assert j["summary"]["done_count"] >= 1
        assert j["summary"]["profit"] == j["summary"]["revenue"] - j["summary"]["cost"]
        assert len(sent) == 1
        assert "88,000 Xu" in sent[0]
    finally:
        o = db.get(models.Order, oid)
        if o:
            db.delete(o)
        db.commit()
        db.close()


def test_admin_refund_vouchers_lifecycle_and_margin_guard_run(monkeypatch):
    import time
    from copy import deepcopy
    import services.partners as partners

    # 1. Unauthenticated requests must return 401 JSON (never HTML redirect)
    anon = app.test_client()
    for method, url in (
        ("GET", "/api/admin/refund-vouchers"),
        ("POST", "/api/admin/refund-vouchers"),
        ("POST", "/api/admin/refund-vouchers/RFUNKNOWN01/revoke"),
        ("POST", "/api/admin/margin-guard/run"),
    ):
        resp = anon.open(url, method=method, json={})
        assert resp.status_code == 401
        assert resp.is_json

    client = app.test_client()
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600

    # 2. Margin Guard /api/admin/margin-guard/run
    mem_cfg = {
        "margin_guard": {"enabled": True, "min_margin_pct": 20, "action_mode": "auto_raise", "round_step": 500},
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "min_quantity": 2000,
                "markup_percent": 110,
                "mother_price_per_thousand": 8000,
                "sale_price_per_thousand": 8500,
            }
        },
        "keep_other": "yes",
    }
    monkeypatch.setattr(app_module, "load_config", lambda: deepcopy(mem_cfg))
    monkeypatch.setattr(app_module, "save_config", lambda c: (mem_cfg.clear() or mem_cfg.update(deepcopy(c)) or True))
    monkeypatch.setattr(partners, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    r_run = client.post("/api/admin/margin-guard/run", json={})
    assert r_run.status_code == 200
    run_data = r_run.get_json()
    assert run_data["ok"] is True
    assert run_data["triggered_count"] == 1
    assert mem_cfg["hotlike_services"]["fire"]["sale_price_per_thousand"] == 10000
    assert mem_cfg["keep_other"] == "yes"

    # 3. Refund Vouchers: create, filter/search, revoke ACTIVE, block revoke USED
    created_codes = []
    db = models.SessionLocal()
    try:
        r_create = client.post(
            "/api/admin/refund-vouchers",
            json={
                "amount": 25000,
                "order_code": "HLTEST999",
                "bound_target": "0988776655",
                "note": "Hoan loi don test",
            },
        )
        assert r_create.status_code == 201
        v_active = r_create.get_json()["voucher"]
        code_active = v_active["code"]
        created_codes.append(code_active)
        assert code_active.startswith("RF")
        assert v_active["status"] == "ACTIVE"
        assert v_active["amount"] == 25000
        assert v_active["bound_target"] == "0988776655"

        # Seed a USED voucher to test filtering & 409 block
        used_code = f"RFUSED{secrets.token_hex(3).upper()}"
        created_codes.append(used_code)
        db.add(
            models.RefundVoucher(
                code=used_code,
                order_id="HLUSED01",
                order_code="HLUSED01",
                amount=15000,
                status="USED",
                used_order_code="HLNEW01",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        r_list = client.get(f"/api/admin/refund-vouchers?status=ACTIVE&q={code_active}")
        assert r_list.status_code == 200
        l_json = r_list.get_json()
        assert any(v["code"] == code_active for v in l_json["vouchers"])
        assert l_json["stats"]["active_total_amount"] >= 25000

        # Revoke ACTIVE -> 200 REVOKED
        r_rev = client.post(f"/api/admin/refund-vouchers/{code_active}/revoke")
        assert r_rev.status_code == 200
        assert r_rev.get_json()["voucher"]["status"] == "REVOKED"

        # Block revoking USED -> 409
        r_rev_used = client.post(f"/api/admin/refund-vouchers/{used_code}/revoke")
        assert r_rev_used.status_code == 409
    finally:
        for c in created_codes:
            row = db.query(models.RefundVoucher).filter_by(code=c).first()
            if row:
                db.delete(row)
        db.commit()
        db.close()


def test_gift_payment_confirm_and_admin_approve_unlock_ready_without_premature_fulfillment(monkeypatch):
    import time
    import services.partners as partners
    import routes.payments as payments_routes

    oid_lk = f"LKGIFT{secrets.token_hex(3).upper()}"
    oid_hl = f"HLGIFT{secrets.token_hex(3).upper()}"
    tok_lk = ""
    tok_hl = ""

    submitted_hotlike = []
    monkeypatch.setattr(partners, "autonhanh_process_order", lambda o, force=False: submitted_hotlike.append((o.get("uid"), o.get("order_id"))) or (True, {"id": "AN-GIFT"}))
    monkeypatch.setattr(payments_routes, "fetch_and_sync_zalopay_bank", lambda force=False: {"status": "ok"})

    client = app.test_client()
    admin_c = app.test_client()
    with admin_c.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600

    db = models.SessionLocal()
    try:
        # 1. Locket gift order approved by Admin -> must become READY, show track gift badge, and NOT queue GIFT_PENDING
        db.add(
            models.Order(
                order_id=oid_lk,
                service_type="locket",
                package_type="with_dns",
                package_name="Giữ Gold (Vĩnh Viễn)",
                amount=30000,
                status="PAID",
                    paid_at=models.now_gmt7(),
                partner_status="WAITING",
                username="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo="0911223344",
                token=f"tok_{secrets.token_hex(6)}",
                created_at=models.now_gmt7(),
                expires_at=models.now_gmt7() + timedelta(minutes=15),
            )
        )
        db.commit()
        tok_lk = models.create_gift_record(db, oid_lk, "locket", 1, "Nguoi Tang", "Tang Locket Gold", package_name="Giữ Gold")

        r_adm = admin_c.post(f"/api/admin/order/{oid_lk}/approve", json={})
        assert r_adm.status_code == 200
        db.expire_all()
        o_lk_approved = db.get(models.Order, oid_lk)
        assert o_lk_approved is not None
        assert o_lk_approved.status == "PAID"
        assert o_lk_approved.partner_status == "GIFT_READY"
        assert o_lk_approved.target == "GIFT_PENDING"

        r_gift_lk = client.get(f"/api/gift/{tok_lk}")
        assert r_gift_lk.status_code == 200
        assert r_gift_lk.get_json()["claim_status"] == "READY"

        r_track = client.get(f"/track/{oid_lk}")
        assert r_track.status_code == 200
        track_html = r_track.get_data(as_text=True)
        assert "CHỜ NGƯỜI NHẬN MỞ QUÀ" in track_html
        assert "ĐANG XỬ LÝ HỆ THỐNG" not in track_html

        r_claim_lk = client.post(f"/api/gift/{tok_lk}/claim", json={"username": "nguoi_nhan_99"})
        assert r_claim_lk.status_code == 200
        db.expire_all()
        o_lk_claimed = db.get(models.Order, oid_lk)
        assert o_lk_claimed is not None
        assert o_lk_claimed.status == "COMPLETED"
        assert o_lk_claimed.partner_status == "SUCCESS"

        # 2. Simulate pre-existing bug: Hotlike gift order already PAID/PROCESSING with paid_at, while gift_links stuck at WAITING_PAYMENT
        db.add(
            models.Order(
                order_id=oid_hl,
                service_type="hotlike",
                package_id="fire",
                package_name="Hot lửa",
                amount=20000,
                status="PROCESSING",
                partner_status="WAITING",
                uid="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo="0922334455",
                paid_at=models.now_gmt7(),
                token=f"tok_{secrets.token_hex(6)}",
                created_at=models.now_gmt7(),
                expires_at=models.now_gmt7() + timedelta(minutes=15),
            )
        )
        db.commit()
        # Force WAITING_PAYMENT explicitly to reproduce stuck legacy state
        db.add(
            models.GiftLink(
                gift_token=(tok_hl := secrets.token_urlsafe(18)),
                order_code=oid_hl,
                service_code="hotlike",
                package_name="Hot lửa",
                quantity=2000,
                sender_name="Ban Than",
                wish_message="Chuc vui!",
                claim_status="WAITING_PAYMENT",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        # confirm-paid and /api/gift/<token> both auto-sync WAITING_PAYMENT -> READY and DO NOT submit GIFT_PENDING
        r_cp = client.post("/api/order/confirm-paid", json={"order_id": oid_hl})
        assert r_cp.status_code == 200
        assert submitted_hotlike == []

        r_gift_hl = client.get(f"/api/gift/{tok_hl}")
        assert r_gift_hl.status_code == 200
        assert r_gift_hl.get_json()["claim_status"] == "READY"

        r_lookup = client.get(f"/api/orders/lookup?q={oid_hl}")
        assert r_lookup.status_code == 200
        items = r_lookup.get_json()["orders"]
        assert any(it["order_code"] == oid_hl and "Chờ người nhận mở quà" in it["status_text"] for it in items)

        # Recipient claims with real UID -> NOW submits to partner once
        r_claim_hl = client.post(f"/api/gift/{tok_hl}/claim", json={"uid": "9988112233"})
        assert r_claim_hl.status_code == 200
        assert ("9988112233", oid_hl) in submitted_hotlike
    finally:
        for tok in (tok_lk, tok_hl):
            if tok:
                g = db.query(models.GiftLink).filter_by(gift_token=tok).first()
                if g:
                    db.delete(g)
        for oid in (oid_lk, oid_hl):
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        db.commit()
        db.close()


def test_gift_locket_mxh_and_hotlike_claim_e2e(monkeypatch):
    """
    (a) Locket Gold gift without username -> 200 + qr_url + gift_token -> approve -> claim with Username Locket.
    (b) MXH gift without link -> 200 + qr_url + gift_token -> approve -> claim with TikTok/FB URL.
    (c) Hotlike claim does not raise detached SQLAlchemy Session error.
    """
    import routes.orders as orders_routes
    import services.partners as partners
    import services.telegram_bot as tg_bot

    cfg = {
        "payment": {"bank_id": "970454", "bank_name": "BVBank", "account_number": "9999", "account_name": "SHOP"},
        "locket_packages": {
            "with_dns": {"id": "with_dns", "name": "Giữ Gold (Vĩnh Viễn)", "price": 30000, "has_dns": True},
            "no_dns": {"id": "no_dns", "name": "Không Giữ Gold", "price": 10000, "has_dns": False},
        },
        "services": [
            {"service_id": "tt-gift-1", "name": "Tim TikTok", "platform": "tiktok", "min": 100, "max": 10000, "price_per_unit": 10, "active": True}
        ],
        "services_enabled": {"locket": True, "mxh": True, "chungsuc": True, "hotlike": True},
    }
    monkeypatch.setattr(app_module, "load_config", lambda: cfg)
    monkeypatch.setattr(app_module, "save_orders", lambda orders: True)
    monkeypatch.setattr(app_module, "notify_new_order", lambda order: None)
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: cfg)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    pushed_mxh = []
    pushed_hl = []

    def fake_tangtim(order_dict):
        pushed_mxh.append((order_dict.get("link"), order_dict.get("order_id")))
        return True, {"order": "TT-999"}

    def fake_autonhanh(order_dict, force=False):
        # Simulate external DB session update + commit to ensure api_claim_gift never fails with detached instance
        s2 = models.SessionLocal()
        try:
            o2 = s2.get(models.Order, order_dict.get("order_id"))
            if o2:
                o2.partner_order_id = "AN-SESSION-TEST"
                s2.commit()
        finally:
            s2.close()
        pushed_hl.append((order_dict.get("uid"), order_dict.get("order_id")))
        return True, {"id": "AN-SESSION-TEST"}

    monkeypatch.setattr(partners, "tangtim_process_order", fake_tangtim)
    monkeypatch.setattr(partners, "autonhanh_process_order", fake_autonhanh)

    client = app.test_client()
    created_oids = []
    created_tokens = []
    db = models.SessionLocal()
    try:
        # (a) Locket Gold Gift without username
        r_lk = client.post(
            "/api/locket/order",
            json={
                "privacy_consent": True,
                "username": "",
                "package_type": "with_dns",
                "zalo": "0988112233",
                "is_gift": True,
                "sender_name": "Ban Than",
                "wish_message": "Tang Locket Gold nhe!",
            },
        )
        assert r_lk.status_code == 200
        d_lk = r_lk.get_json()
        assert d_lk["success"] is True
        assert d_lk.get("qr_url")
        assert d_lk.get("gift_token")
        assert d_lk.get("expires_at_ms") and d_lk.get("server_time_ms")
        created_oids.append(d_lk["order_code"])
        created_tokens.append(d_lk["gift_token"])

        o_lk = db.get(models.Order, d_lk["order_code"])
        o_lk.status = "PAID"
        o_lk.paid_at = models.now_gmt7()
        db.commit()

        r_claim_lk = client.post(f"/api/gift/{d_lk['gift_token']}/claim", json={"username": "receiver_locket_01"})
        assert r_claim_lk.status_code == 200
        claim_lk_json = r_claim_lk.get_json()
        assert claim_lk_json["claim_status"] == "CLAIMED"
        assert claim_lk_json.get("show_locket_vip_config") is True
        assert claim_lk_json.get("dns_url")
        db.expire_all()
        o_lk_claimed = db.get(models.Order, d_lk["order_code"])
        assert o_lk_claimed is not None
        assert o_lk_claimed.username == "receiver_locket_01"
        assert o_lk_claimed.status == "COMPLETED"
        assert o_lk_claimed.partner_status == "SUCCESS"

        # (b) MXH Gift without link
        r_mxh = client.post(
            "/api/mxh/order",
            json={
                "privacy_consent": True,
                "service_id": "tt-gift-1",
                "link": "",
                "quantity": 100,
                "zalo": "0988112233",
                "is_gift": True,
                "sender_name": "An Danh",
                "wish_message": "Tang 100 tim TikTok!",
            },
        )
        assert r_mxh.status_code == 200
        d_mxh = r_mxh.get_json()
        assert d_mxh["success"] is True
        assert d_mxh.get("qr_url")
        assert d_mxh.get("gift_token")
        created_oids.append(d_mxh["order_code"])
        created_tokens.append(d_mxh["gift_token"])

        o_mxh = db.get(models.Order, d_mxh["order_code"])
        o_mxh.status = "PAID"
        o_mxh.paid_at = models.now_gmt7()
        db.commit()
        assert pushed_mxh == []

        r_claim_mxh = client.post(
            f"/api/gift/{d_mxh['gift_token']}/claim",
            json={"link": "https://www.tiktok.com/@friend/video/1234567890"},
        )
        assert r_claim_mxh.status_code == 200
        assert r_claim_mxh.get_json()["claim_status"] == "CLAIMED"
        assert any("tiktok.com" in lk for lk, _ in pushed_mxh)

        # (c) Hotlike claim without detached session error
        hl_oid = f"HLCLM{secrets.token_hex(3).upper()}"
        created_oids.append(hl_oid)
        db.add(
            models.Order(
                order_id=hl_oid,
                service_type="hotlike",
                package_id="fire",
                package_name="Hot lửa (2.000 hot)",
                uid="GIFT_PENDING",
                code="GIFT_PENDING",
                target="GIFT_PENDING",
                token=secrets.token_hex(8),
                quantity=2000,
                amount=4000,
                status="PAID",
                partner_status="GIFT_READY",
                paid_at=models.now_gmt7(),
                created_at=models.now_gmt7(),
            )
        )
        db.commit()
        hl_tok = models.create_gift_record(db, hl_oid, "hotlike", 2000, "Sender", "Tang Hot", package_name="Hot lửa")
        created_tokens.append(hl_tok)

        r_claim_hl = client.post(f"/api/gift/{hl_tok}/claim", json={"uid": "123456789012"})
        assert r_claim_hl.status_code == 200
        assert r_claim_hl.get_json()["claim_status"] == "CLAIMED"
        assert ("123456789012", hl_oid) in pushed_hl
    finally:
        for tok in created_tokens:
            g = db.query(models.GiftLink).filter_by(gift_token=tok).first()
            if g:
                db.delete(g)
        for oid in created_oids:
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        db.commit()
        db.close()


def test_locket_vip_isolation_and_hl_prefix(monkeypatch):
    """
    (a) Legacy Hotlike order with LK... prefix -> show_locket_vip_config=False, no sgmodule/mobileconfig leak, 403 on downloads and 404/405 on removed restore.
    (b) Locket no_dns -> show_locket_vip_config=False & 403 on downloads.
    (c) Locket with_dns PAID/COMPLETED -> show_locket_vip_config=True & 200 on downloads.
    (d) New Hotlike order generates HL prefix.
    """
    import json
    from routes.orders import is_locket_vip_order

    monkeypatch.setenv("HMAC_SECRET_KEY", "test_hmac_secret_key_for_locket_vip_isolation_123456")

    oid_legacy_hl = "LKZ35DNQ"
    oid_lk_nodns = f"LKNODNS{secrets.token_hex(2).upper()}"
    oid_lk_vip = f"LKVIP{secrets.token_hex(3).upper()}"
    new_hl_oid = None

    db = models.SessionLocal()
    try:
        for old_id in (oid_legacy_hl, oid_lk_nodns, oid_lk_vip):
            ex = db.get(models.Order, old_id)
            if ex:
                db.delete(ex)
        db.commit()

        o_hl = models.Order(
            order_id=oid_legacy_hl,
            service_type="hotlike",
            package_id="fire",
            package_name="Hot lửa (2.000 hot)",
            uid="4300808049198193",
            code="4300808049198193",
            target="4300808049198193",
            quantity=2000,
            amount=6000,
            status="COMPLETED",
            token="tok_hl_legacy",
            dns_link="/download-config?u=leaked",
            module_link="https://example.test/dth.sgmodule",
            created_at=models.now_gmt7(),
        )
        o_nodns = models.Order(
            order_id=oid_lk_nodns,
            service_type="locket",
            package_id="no_dns",
            package_type="no_dns",
            package_name="Không Giữ Gold",
            username="nodns_user",
            amount=10000,
            status="COMPLETED",
            token="tok_nodns",
            created_at=models.now_gmt7(),
        )
        o_vip = models.Order(
            order_id=oid_lk_vip,
            service_type="locket",
            package_id="with_dns",
            package_type="with_dns",
            package_name="Giữ Gold (Vĩnh Viễn)",
            username="vip_gold_user",
            amount=30000,
            status="COMPLETED",
            token="tok_vip_gold",
            created_at=models.now_gmt7(),
        )
        db.add_all([o_hl, o_nodns, o_vip])
        db.commit()

        assert is_locket_vip_order(o_hl, db) is False
        assert is_locket_vip_order(o_nodns, db) is False
        assert is_locket_vip_order(o_vip, db) is True

        client = app.test_client()

        # (a) Legacy Hotlike LKZ35DNQ lookup & track
        r_hl_lk = client.get(f"/api/orders/lookup?q={oid_legacy_hl}")
        assert r_hl_lk.status_code == 200
        hl_item = r_hl_lk.get_json()["orders"][0]
        assert hl_item["show_locket_vip_config"] is False
        assert hl_item["dns_link"] is None
        assert hl_item["module_link"] is None
        assert "dth.sgmodule" not in json.dumps(hl_item)
        assert "mobileconfig" not in json.dumps(hl_item)

        r_hl_track = client.get(f"/track/{oid_legacy_hl}")
        assert r_hl_track.status_code == 200
        track_html = r_hl_track.get_data(as_text=True)
        assert "dth.sgmodule" not in track_html
        assert "LocketGold_VIP.mobileconfig" not in track_html
        assert "CẤU HÌNH & MODULE SHADOWROCKET" not in track_html

        # Unauthorized downloads / reup on Hotlike LK order -> 403
        assert client.get(f"/api/download/sgmodule?order_id={oid_legacy_hl}").status_code == 403
        assert client.get(f"/download-config?u=test&order_id={oid_legacy_hl}").status_code == 403
        assert client.get(f"/api/video/guide?type=shadowrocket&order_id={oid_legacy_hl}&token=tok_hl_legacy").status_code == 403
        assert client.post("/api/restore", json={"username": "test", "order_id": oid_legacy_hl}).status_code in (404, 405)

        # (b) Locket no_dns -> False & 403
        r_nd_lk = client.get(f"/api/orders/lookup?q={oid_lk_nodns}")
        assert r_nd_lk.get_json()["orders"][0]["show_locket_vip_config"] is False
        assert client.get(f"/api/download/sgmodule?order_id={oid_lk_nodns}").status_code == 403
        assert client.get(f"/download-config?u=nodns_user&order_id={oid_lk_nodns}").status_code == 403

        # (c) Locket with_dns paid -> True & 403 without token & 200 with valid order token
        r_vip_lk = client.get(f"/api/orders/lookup?q={oid_lk_vip}")
        vip_item = r_vip_lk.get_json()["orders"][0]
        assert vip_item["show_locket_vip_config"] is True
        assert vip_item.get("dns_link")
        assert client.get(f"/api/download/sgmodule?order_id={oid_lk_vip}").status_code == 403
        assert client.get(f"/download-config?u=vip_gold_user&order_id={oid_lk_vip}").status_code == 403
        with client.get(f"/api/download/sgmodule?order_id={oid_lk_vip}&token=tok_vip_gold") as r_sg:
            assert r_sg.status_code == 200
        with client.get(f"/download-config?u=vip_gold_user&order_id={oid_lk_vip}&token=tok_vip_gold") as r_dc:
            assert r_dc.status_code == 200

        # (d) New Hotlike order generates HL prefix
        hl_cfg = {
            "payment": {"bank_id": "970454", "bank_name": "BVBank", "account_number": "9999", "account_name": "SHOP"},
            "hotlike_services": {
                "fire": {"enabled": True, "min_quantity": 2000, "mother_price_per_thousand": 1000, "markup_percent": 100}
            },
        }
        monkeypatch.setattr(app_module, "load_config", lambda: hl_cfg)
        monkeypatch.setattr(app_module, "save_orders", lambda orders: True)
        monkeypatch.setattr(
            app_module,
            "get_autonanh_service_status",
            lambda sc, force_refresh=False: {"service_code": sc, "is_maintenance": False, "reason": ""},
        )
        monkeypatch.setattr(
            models,
            "get_hotlike_maintenance_state",
            lambda conn=None: {"fire_maintenance": False, "moment_maintenance": False, "chung_suc_maintenance": False, "fire_status": "ACTIVE", "moment_status": "ACTIVE", "chung_suc_status": "ACTIVE"},
        )
        r_new_hl = client.post(
            "/api/hotlike/create-order",
            json={"privacy_consent": True, "uid": "4300808049198199", "service_key": "fire", "quantity": 2000, "zalo": "0901234567"},
        )
        assert r_new_hl.status_code == 200
        new_hl_oid = r_new_hl.get_json()["order_code"]
        assert new_hl_oid.startswith("HL")
    finally:
        for oid in (oid_legacy_hl, oid_lk_nodns, oid_lk_vip, new_hl_oid):
            if oid:
                o = db.get(models.Order, oid)
                if o:
                    db.delete(o)
        db.commit()
        db.close()


def test_admin_qr_telegram_and_vip_tiers_api(monkeypatch):
    """
    (a) send_low_balance_alert_with_qr uses sendPhoto with VietQR URL when configured, falls back to sendMessage when missing.
    (b) GET/POST /api/admin/vip-tiers validates, sorts ascending, preserves unrelated config keys, and models.get_vip_discount reads live tiers.
    """
    import services.telegram_bot as tg_bot

    photo_calls = []
    msg_calls = []
    monkeypatch.setattr(tg_bot, "send_telegram_photo", lambda url, cap, chat_id=None, timeout=8: photo_calls.append((url, cap)) or (True, "ok"))
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda txt, reply_markup=None, chat_id=None, timeout=3: msg_calls.append(txt) or (True, "ok"))

    res_qr = tg_bot.send_low_balance_alert_with_qr(
        partner="autonhanh",
        balance=500,
        threshold=2000,
        force=True,
        partner_cfg={
            "bank_bin": "970422",
            "account_no": "123456789",
            "account_name": "NGUYEN VAN A",
            "transfer_memo": "napxu dth206",
            "topup_amount_vnd": 200000,
            "qr_image_url": "",
        },
    )
    assert res_qr["ok"] is True
    assert res_qr["method"] == "sendPhoto"
    assert "img.vietqr.io/image/970422-123456789-compact2.png" in res_qr["qr_url"]
    assert "amount=200000" in res_qr["qr_url"]
    assert len(photo_calls) == 1
    assert "<code>napxu dth206</code>" in photo_calls[0][1]

    res_fallback = tg_bot.send_low_balance_alert_with_qr(
        partner="autonhanh",
        balance=500,
        threshold=2000,
        force=True,
        partner_cfg={},
    )
    assert res_fallback["ok"] is True
    assert res_fallback["method"] == "sendMessage"
    assert res_fallback["qr_url"] is None
    assert len(msg_calls) == 1

    # Admin API VIP tiers + partner topup preserve other keys
    mem_cfg = {
        "unrelated_sentinel": {"keep": True},
        "payment": {"bank_id": "970454"},
        "vip_enabled": True,
        "vip_tiers": [],
    }
    monkeypatch.setattr(app_module, "load_config", lambda: mem_cfg)
    monkeypatch.setattr(app_module, "save_config", lambda c, sync_github=False: mem_cfg.clear() or mem_cfg.update(c) or True)

    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-pw-qr")
    client = app.test_client()
    assert client.post("/api/admin/login", json={"password": "test-admin-pw-qr"}).status_code == 200

    r_topup = client.post(
        "/api/admin/partner-topup",
        json={
            "partner_topup": {
                "autonhanh": {
                    "bank_bin": "970422",
                    "account_no": "99887766",
                    "account_name": "SHOP",
                    "transfer_memo": "nap dth",
                    "topup_amount_vnd": 150000,
                }
            }
        },
    )
    assert r_topup.status_code == 200
    assert mem_cfg["unrelated_sentinel"] == {"keep": True}
    assert mem_cfg["partner_topup"]["autonhanh"]["account_no"] == "99887766"

    # Invalid discount > 50 -> 400
    r_bad = client.post(
        "/api/admin/vip-tiers",
        json={"vip_tiers": [{"name": "VIP Quá Mức", "min_spent": 100000, "discount_pct": 80}]},
    )
    assert r_bad.status_code == 400

    # Valid unsorted tiers -> sorted ascending & live get_vip_discount computes new %
    r_vip = client.post(
        "/api/admin/vip-tiers",
        json={
            "vip_enabled": True,
            "vip_tiers": [
                {"name": "VIP Kim Cương", "min_spent": 500000, "discount_pct": 15},
                {"name": "VIP Đồng", "min_spent": 50000, "discount_pct": 7},
            ],
        },
    )
    assert r_vip.status_code == 200
    saved_tiers = r_vip.get_json()["vip_tiers"]
    assert [t["min_spent"] for t in saved_tiers] == [50000, 500000]
    assert mem_cfg["unrelated_sentinel"] == {"keep": True}

    oid_spent = f"HLVIP{secrets.token_hex(3).upper()}"
    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid_spent,
                service_type="hotlike",
                uid="777888999",
                zalo="0977888999",
                token=secrets.token_hex(8),
                amount=60000,
                status="COMPLETED",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()
        disc = models.get_vip_discount(db, phone="0977888999")
        assert disc["discount_pct"] == 7
        assert disc["tier_label"] == "VIP Đồng"

        # Disable VIP -> discount becomes 0
        mem_cfg["vip_enabled"] = False
        disc_off = models.get_vip_discount(db, phone="0977888999")
        assert disc_off["discount_pct"] == 0
    finally:
        o = db.get(models.Order, oid_spent)
        if o:
            db.delete(o)
        db.commit()
        db.close()


def test_admin_orders_split_normal_and_gift_with_401_guard(monkeypatch):
    """
    /api/admin/orders?order_type=normal returns only normal orders,
    ?order_type=gift returns only gift orders with is_gift & claim_status,
    and unauthenticated callers receive JSON 401.
    """
    unauth_client = app.test_client()
    r_unauth = unauth_client.get("/api/admin/orders?service=hotlike&order_type=gift")
    assert r_unauth.status_code == 401
    assert r_unauth.is_json

    oid_norm = f"HLNORM{secrets.token_hex(2).upper()}"
    oid_gift = f"HLGFT{secrets.token_hex(3).upper()}"
    tok_gift = None
    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=oid_norm,
                service_type="hotlike",
                package_name="Hot lửa (2.000 hot)",
                uid="111222333444",
                code="111222333444",
                zalo="0911222333",
                token=secrets.token_hex(8),
                amount=6000,
                status="PAID",
                created_at=models.now_gmt7(),
            ),
            models.Order(
                order_id=oid_gift,
                service_type="hotlike",
                package_name="Hot lửa (2.000 hot)",
                uid="GIFT_PENDING",
                code="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo="0911222444",
                token=secrets.token_hex(8),
                amount=6000,
                status="PAID",
                partner_status="GIFT_READY",
                paid_at=models.now_gmt7(),
                created_at=models.now_gmt7(),
            ),
        ])
        db.commit()
        tok_gift = models.create_gift_record(db, oid_gift, "hotlike", 2000, "Ban Tot", "Tang ne!", package_name="Hot lửa")

        monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-pw-gift")
        admin_client = app.test_client()
        assert admin_client.post("/api/admin/login", json={"password": "test-admin-pw-gift"}).status_code == 200

        r_norm = admin_client.get("/api/admin/orders?service=hotlike&order_type=normal")
        assert r_norm.status_code == 200
        d_norm = r_norm.get_json()
        norm_ids = [o["order_id"] for o in d_norm["orders"]]
        assert oid_norm in norm_ids
        assert oid_gift not in norm_ids
        assert all(o["is_gift"] is False for o in d_norm["orders"])
        assert d_norm["counts"]["normal"] >= 1
        assert d_norm["counts"]["gift"] >= 1

        r_gift = admin_client.get("/api/admin/orders?service=hotlike&order_type=gift")
        assert r_gift.status_code == 200
        d_gift = r_gift.get_json()
        gift_ids = [o["order_id"] for o in d_gift["orders"]]
        assert oid_gift in gift_ids
        assert oid_norm not in gift_ids
        gift_row = next(o for o in d_gift["orders"] if o["order_id"] == oid_gift)
        assert gift_row["is_gift"] is True
        assert gift_row["claim_status"] == "READY"
        assert gift_row["gift_token"] == tok_gift
        assert gift_row["sender_name"] == "Ban Tot"
        assert gift_row["wish_message"] == "Tang ne!"
    finally:
        if tok_gift:
            g = db.query(models.GiftLink).filter_by(gift_token=tok_gift).first()
            if g:
                db.delete(g)
        for oid in (oid_norm, oid_gift):
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        db.commit()
        db.close()


def test_telegram_webhook_unknown_code_and_empty_start_replies(monkeypatch):
    """Unknown order code -> friendly not-found reply (no crash); bare /start -> usage hint."""
    import services.telegram_admin_bot as tg_admin
    sent = []
    bot_token = secrets.token_urlsafe(24)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("TELEGRAM_ADMIN_CHAT_ID", raising=False)
    wh_secret = tg_admin.compute_telegram_webhook_secret(bot_token)
    monkeypatch.setattr(app_module, "load_config", lambda: {"telegram": {}})
    monkeypatch.setattr(
        app_module,
        "send_telegram_msg",
        lambda text, chat_id=None: sent.append((str(text), str(chat_id))) or True,
    )
    client = app.test_client()

    missing_code = f"HLNOPE{secrets.token_hex(3).upper()}"
    r_missing = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
        json={"message": {"from": {"id": 11223344}, "chat": {"id": 11223344}, "text": f"#{missing_code.lower()}"}},
    )
    assert r_missing.status_code == 200
    assert sent[-1][1] == "11223344"
    assert sent[-1][0] == (
        f"Không tìm thấy mã đơn {missing_code}. Vui lòng kiểm tra lại mã đơn "
        "(VD: HL..., LK..., CS...) và gửi lại."
    )

    r_start = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
        json={"message": {"from": {"id": 22334455}, "chat": {"id": 22334455}, "text": "/start"}},
    )
    assert r_start.status_code == 200
    assert sent[-1][1] == "22334455"
    assert sent[-1][0] == (
        "Chào bạn! Hãy gửi trực tiếp mã đơn hàng (VD: HL..., LK..., CS...) "
        "vào đây để bot tự động theo dõi và báo tiến độ cho bạn."
    )



def test_telegram_webhook_start_deep_link_lkiyg7j2_and_empty_start(monkeypatch, caplog):
    """
    Verify /api/telegram/webhook handles:
      - Signed "/start order_LKIYG7J2_<sig>" with valid webhook secret -> links telegram_chat_id & confirms tracking
      - Second different chat_id trying "/start@huonglyai_bot order_LKIYG7J2_<sig>" -> BLOCKED from overwriting telegram_chat_id (Critical #7)
      - Same owner chat_id re-sending -> confirms tracking immediately
      - "/start" -> returns usage hint
      - Non-200 Telegram sendMessage response logs status + body instead of failing silently
    """
    import logging
    from services.telegram_bot import extract_telegram_order_code, build_telegram_start_param
    import services.telegram_admin_bot as tg_admin

    assert extract_telegram_order_code("/start order_LKIYG7J2") == "LKIYG7J2"
    assert extract_telegram_order_code("/start@huonglyai_bot order_LKIYG7J2") == "LKIYG7J2"
    assert extract_telegram_order_code("order_LKIYG7J2") == "LKIYG7J2"
    assert extract_telegram_order_code("#lkiyg7j2") == "LKIYG7J2"
    assert extract_telegram_order_code("https://dth206.vercel.app/track/LKIYG7J2") == "LKIYG7J2"
    assert extract_telegram_order_code("/start") == ""

    oid = "LKIYG7J2"
    bot_token = secrets.token_urlsafe(24)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("TELEGRAM_ADMIN_CHAT_ID", raising=False)
    wh_secret = tg_admin.compute_telegram_webhook_secret(bot_token)
    monkeypatch.setattr(app_module, "load_config", lambda: {"telegram": {"enabled": False}})

    http_calls = []

    class FakeResp:
        def __init__(self, status_code=200, payload=None, text="ok"):
            self.status_code = status_code
            self._payload = payload if payload is not None else {"ok": status_code == 200}
            self.text = text

        def json(self):
            return self._payload

    def fake_post(url, json=None, timeout=6):
        http_calls.append((url, json))
        return FakeResp(200, {"ok": True}, '{"ok": true}')

    monkeypatch.setattr(app_module.requests, "post", fake_post)

    db = models.SessionLocal()
    try:
        old = db.get(models.Order, oid)
        if old:
            db.delete(old)
            db.commit()

        db.add(
            models.Order(
                order_id=oid,
                service_type="hotlike",
                package_name="Hot lửa (2.000 hot)",
                uid="9988776655",
                amount=12000,
                status="PROCESSING",
                token=f"tg_{secrets.token_hex(8)}",
                quantity=2000,
                delivered=500,
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        client = app.test_client()
        signed_param = build_telegram_start_param(oid)

        # 1. Signed "/start order_LKIYG7J2_<sig>" -> links chat_id and sends confirmation
        r1 = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={"message": {"from": {"id": 80112233}, "chat": {"id": 80112233}, "text": f"/start {signed_param}"}},
        )
        assert r1.status_code == 200
        db.expire_all()
        o1 = db.get(models.Order, oid)
        assert o1.telegram_chat_id == "80112233"
        assert len(http_calls) == 1
        assert bot_token in http_calls[-1][0]
        reply1 = http_calls[-1][1]["text"]
        assert oid in reply1
        assert "Đã liên kết theo dõi" in reply1
        assert "Hãy gửi trực tiếp mã đơn hàng" not in reply1

        # 2. Critical #7: Different chat_id trying to hijack already-bound order MUST be rejected (no overwrite!)
        r2_hijack = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={
                "message": {
                    "from": {"id": 80445566},
                    "chat": {"id": 80445566},
                    "text": f"/start@huonglyai_bot {signed_param}",
                }
            },
        )
        assert r2_hijack.status_code == 200
        db.expire_all()
        o2 = db.get(models.Order, oid)
        assert o2.telegram_chat_id == "80112233"
        assert "Không thể ghi đè" in http_calls[-1][1]["text"]

        # 2b. Same owner chat_id re-sending "/start@huonglyai_bot ..." confirms tracking cleanly
        r2 = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={
                "message": {
                    "from": {"id": 80112233},
                    "chat": {"id": 80112233},
                    "text": f"/start@huonglyai_bot {signed_param}",
                }
            },
        )
        assert r2.status_code == 200
        assert oid in http_calls[-1][1]["text"]
        assert "Đã liên kết theo dõi" in http_calls[-1][1]["text"]

        # 3. Bare "/start" -> replies with guidance hint
        r3 = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={"message": {"from": {"id": 80778899}, "chat": {"id": 80778899}, "text": "/start"}},
        )
        assert r3.status_code == 200
        assert "Hãy gửi trực tiếp mã đơn hàng" in http_calls[-1][1]["text"]

        # 4. Telegram error response logs HTTP status + body cleanly
        monkeypatch.setattr(
            app_module.requests,
            "post",
            lambda url, json=None, timeout=6: FakeResp(400, {"ok": False, "description": "Bad Request: chat not found"}, '{"ok":false,"description":"Bad Request: chat not found"}'),
        )
        with caplog.at_level(logging.ERROR):
            ok_err = app_module.send_telegram_msg("test fail log", chat_id="99999999")
        assert ok_err is False
        assert "400" in caplog.text and "chat not found" in caplog.text
    finally:
        db.rollback()
        o = db.get(models.Order, oid)
        if o:
            db.delete(o)
        db.commit()
        db.close()


def test_gift_locket_vip_claimed_returns_video_guides_and_streams_200(monkeypatch):
    """
    Locket Gold VIP (with_dns) gift order when claimed:
      - POST /api/gift/<token>/claim returns video_shadowrocket_url, video_module_url (and video_guide_* aliases)
      - GET /api/gift/<token> also returns both video URLs when CLAIMED and omits order_code/amount
      - Streaming endpoints return HTTP 200 (not 403)
    """
    oid = f"LKGV{secrets.token_hex(3).upper()}"
    gift_token = f"gft_{secrets.token_hex(8)}"
    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Giữ Gold DNS)",
                amount=30000,
                status="PAID",
                partner_status="GIFT_READY",
                username="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo="0912345678",
                token=f"tok_{secrets.token_hex(8)}",
                paid_at=models.now_gmt7(),
                created_at=models.now_gmt7(),
            )
        )
        db.add(
            models.GiftLink(
                gift_token=gift_token,
                order_code=oid,
                service_code="locket",
                package_name="Locket Gold VIP (Giữ Gold DNS)",
                quantity=1,
                sender_name="Ban Than VIP",
                wish_message="Chuc mung Locket Gold!",
                claim_status="READY",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        client = app.test_client()

        r_claim = client.post(
            f"/api/gift/{gift_token}/claim",
            json={"username": "locket_vip_claim01"},
        )
        assert r_claim.status_code == 200
        d_claim = r_claim.get_json()
        assert d_claim["ok"] is True
        assert d_claim["claim_status"] == "CLAIMED"
        assert d_claim.get("video_shadowrocket_url")
        assert d_claim.get("video_module_url")
        assert d_claim.get("video_guide_shadowrocket_url") == d_claim["video_shadowrocket_url"]
        assert d_claim.get("video_guide_module_url") == d_claim["video_module_url"]

        db.expire_all()
        claimed_order = db.get(models.Order, oid)
        assert claimed_order is not None
        assert claimed_order.status == "COMPLETED"
        assert claimed_order.partner_status == "SUCCESS"

        r_info = client.get(f"/api/gift/{gift_token}")
        assert r_info.status_code == 200
        d_info = r_info.get_json()
        assert d_info["claim_status"] == "CLAIMED"
        assert d_info.get("video_shadowrocket_url")
        assert d_info.get("video_module_url")
        assert d_info.get("video_guide_shadowrocket_url") == d_info["video_shadowrocket_url"]
        assert d_info.get("video_guide_module_url") == d_info["video_module_url"]
        assert "order_code" not in d_info
        assert "amount" not in d_info
        assert "order_code" not in d_info["gift"]
        assert "amount" not in d_info["gift"]

        r_vid_sr = client.get(d_claim["video_shadowrocket_url"])
        try:
            assert r_vid_sr.status_code == 200
        finally:
            r_vid_sr.close()

        r_vid_mod = client.get(d_claim["video_module_url"])
        try:
            assert r_vid_mod.status_code == 200
        finally:
            r_vid_mod.close()

        r_vid_gift = client.get(f"/api/video/guide?type=shadowrocket&gift_token={gift_token}")
        try:
            assert r_vid_gift.status_code == 200
        finally:
            r_vid_gift.close()
    finally:
        db.rollback()
        g = db.query(models.GiftLink).filter_by(gift_token=gift_token).first()
        if g:
            db.delete(g)
        o = db.get(models.Order, oid)
        if o:
            db.delete(o)
        db.commit()
        db.close()


def test_admin_orders_counts_and_gifts_page(monkeypatch):
    """
    Verify /admin/gifts guard + page, /api/admin/orders normal/gift counts & gift fields,
    and /api/admin/stats counts for hotlike & gifts.
    """
    oid_lk_norm = f"LKNM{secrets.token_hex(3).upper()}"
    oid_lk_gift = f"LKGF{secrets.token_hex(3).upper()}"
    oid_hl = f"HLST{secrets.token_hex(3).upper()}"
    gift_tok = None
    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=oid_lk_norm,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Giữ Gold DNS)",
                username="locket_norm_user01",
                target="locket_norm_user01",
                zalo="0911000111",
                token=f"tok_{secrets.token_hex(8)}",
                amount=30000,
                status="PAID",
                paid_at=models.now_gmt7(),
                created_at=models.now_gmt7(),
            ),
            models.Order(
                order_id=oid_lk_gift,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Giữ Gold DNS)",
                username="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo="0911000222",
                token=f"tok_{secrets.token_hex(8)}",
                amount=30000,
                status="PAID",
                partner_status="GIFT_READY",
                paid_at=models.now_gmt7(),
                created_at=models.now_gmt7(),
            ),
            models.Order(
                order_id=oid_hl,
                service_type="hotlike",
                package_id="fire",
                package_name="Hot lửa (2.000 hot)",
                uid="5566778899",
                code="5566778899",
                zalo="0911000333",
                token=f"tok_{secrets.token_hex(8)}",
                amount=12000,
                status="PAID",
                paid_at=models.now_gmt7(),
                created_at=models.now_gmt7(),
            ),
        ])
        db.commit()
        gift_tok = models.create_gift_record(
            db,
            oid_lk_gift,
            "locket",
            1,
            "Nguoi Tang Locket",
            "Tang ban Locket Gold!",
            package_name="Locket Gold VIP (Giữ Gold DNS)",
        )

        unauth_client = app.test_client()
        r_unauth_page = unauth_client.get("/admin/gifts")
        assert r_unauth_page.status_code == 302

        monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-pw-gifts-page")
        admin_client = app.test_client()
        assert admin_client.post("/api/admin/login", json={"password": "test-admin-pw-gifts-page"}).status_code == 200

        r_gifts_page = admin_client.get("/admin/gifts")
        assert r_gifts_page.status_code == 200
        page_html = r_gifts_page.get_data(as_text=True)
        assert "giftOrdersTableBody" in page_html
        assert "Đơn Quà Tặng" in page_html

        r_norm = admin_client.get("/api/admin/orders?service=locket&order_type=normal")
        assert r_norm.status_code == 200
        d_norm = r_norm.get_json()
        norm_ids = [o["order_id"] for o in d_norm["orders"]]
        assert oid_lk_norm in norm_ids
        assert oid_lk_gift not in norm_ids
        assert d_norm["counts"]["normal"] >= 1
        assert d_norm["counts"]["gift"] >= 1
        assert d_norm["counts"]["all"] == d_norm["counts"]["normal"] + d_norm["counts"]["gift"]

        r_gift = admin_client.get("/api/admin/orders?order_type=gift")
        assert r_gift.status_code == 200
        d_gift = r_gift.get_json()
        gift_row = next((o for o in d_gift["orders"] if o["order_id"] == oid_lk_gift), None)
        assert gift_row is not None
        assert gift_row["gift_token"] == gift_tok
        assert gift_row["gift_url"] == f"/gift/{gift_tok}"
        assert gift_row["sender_name"] == "Nguoi Tang Locket"
        assert gift_row["claim_status"] == "READY"

        r_stats = admin_client.get("/api/admin/stats")
        assert r_stats.status_code == 200
        d_stats = r_stats.get_json()
        assert d_stats["counts"]["hotlike"] >= 1
        assert d_stats["counts"]["gifts"] >= 1
    finally:
        db.rollback()
        if gift_tok:
            g = db.query(models.GiftLink).filter_by(gift_token=gift_tok).first()
            if g:
                db.delete(g)
        for oid in (oid_lk_norm, oid_lk_gift, oid_hl):
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        db.commit()
        db.close()


def test_admin_bulk_delete_normal_and_gift_orders_and_401_guard(monkeypatch):
    """
    Verify /api/admin/orders/bulk-delete rejects unauthenticated callers with 401 JSON
    and deletes both normal and gift orders along with their gift_links rows.
    """
    unauth_client = app.test_client()
    r_unauth = unauth_client.post("/api/admin/orders/bulk-delete", json={"order_codes": ["TEST1"]})
    assert r_unauth.status_code == 401
    d_unauth = r_unauth.get_json()
    assert d_unauth["ok"] is False

    monkeypatch.setattr(app_module, "add_deleted_order_id", lambda oid: None)
    monkeypatch.setattr(app_module, "sync_file_to_github_async", lambda *a, **kw: None)
    monkeypatch.setattr(app_module, "sync_file_to_github_now", lambda *a, **kw: None)
    monkeypatch.setattr(app_module, "save_orders", lambda *a, **kw: True)

    normal_code = f"BDNM{secrets.token_hex(3).upper()}"
    gift_code = f"BDGF{secrets.token_hex(3).upper()}"
    gift_tok = None
    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=normal_code,
                service_type="hotlike",
                package_id="fire",
                package_name="Hot lửa",
                uid="4455667788",
                code="4455667788",
                zalo="0912000111",
                token=f"tok_{secrets.token_hex(8)}",
                amount=10000,
                status="PAID",
                paid_at=models.now_gmt7(),
                created_at=models.now_gmt7(),
            ),
            models.Order(
                order_id=gift_code,
                service_type="hotlike",
                package_id="fire",
                package_name="Hot lửa",
                uid="GIFT_PENDING",
                code="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo="0912000222",
                token=f"tok_{secrets.token_hex(8)}",
                amount=10000,
                status="PAID",
                partner_status="GIFT_READY",
                paid_at=models.now_gmt7(),
                created_at=models.now_gmt7(),
            ),
        ])
        db.commit()
        gift_tok = models.create_gift_record(
            db,
            gift_code,
            "hotlike",
            1000,
            "Bulk Delete Sender",
            "Test xoa don qua!",
            package_name="Hot lửa",
        )

        monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-pw-bulk-del")
        admin_client = app.test_client()
        assert admin_client.post("/api/admin/login", json={"password": "test-admin-pw-bulk-del"}).status_code == 200

        r_del = admin_client.post(
            "/api/admin/orders/bulk-delete",
            json={"order_codes": [normal_code, gift_code]},
        )
        assert r_del.status_code == 200
        d_del = r_del.get_json()
        assert d_del["ok"] is True
        assert d_del["deleted"] == 2

        db.expire_all()
        assert db.get(models.Order, normal_code) is None
        assert db.get(models.Order, gift_code) is None
        assert db.query(models.GiftLink).filter_by(order_code=gift_code).first() is None
    finally:
        db.rollback()
        if gift_tok:
            g = db.query(models.GiftLink).filter_by(gift_token=gift_tok).first()
            if g:
                db.delete(g)
        for oid in (normal_code, gift_code):
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        db.commit()
        db.close()


def test_locket_gift_claim_no_revenuecat_call_and_returns_assets(monkeypatch):
    import urllib.request
    import requests
    import services.telegram_bot as tg_bot

    outbound_calls = []

    def _forbid_network(*args, **kwargs):
        outbound_calls.append((args, kwargs))
        raise AssertionError(f"Unexpected outbound network call: {args} {kwargs}")

    monkeypatch.setattr(requests, "request", _forbid_network)
    monkeypatch.setattr(requests, "post", _forbid_network)
    monkeypatch.setattr(requests, "get", _forbid_network)
    monkeypatch.setattr(requests.Session, "request", _forbid_network)
    monkeypatch.setattr(urllib.request, "urlopen", _forbid_network)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    oid = f"LKNORC{secrets.token_hex(3).upper()}"
    gift_token = f"gft_{secrets.token_hex(8)}"
    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Giữ Gold DNS)",
                amount=30000,
                status="PAID",
                partner_status="GIFT_READY",
                username="GIFT_PENDING",
                target="GIFT_PENDING",
                zalo="0912345678",
                token=f"tok_{secrets.token_hex(8)}",
                paid_at=models.now_gmt7(),
                created_at=models.now_gmt7(),
            )
        )
        db.add(
            models.GiftLink(
                gift_token=gift_token,
                order_code=oid,
                service_code="locket",
                package_name="Locket Gold VIP (Giữ Gold DNS)",
                quantity=1,
                sender_name="Ban Than",
                wish_message="Chuc mung Locket Gold!",
                claim_status="READY",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        client = app.test_client()
        r_claim = client.post(
            f"/api/gift/{gift_token}/claim",
            json={"username": "locket_no_rc_01"},
        )
        assert r_claim.status_code == 200
        data = r_claim.get_json()
        assert data["ok"] is True
        assert len(outbound_calls) == 0

        db.expire_all()
        claimed_order = db.get(models.Order, oid)
        assert claimed_order is not None
        assert claimed_order.status == "COMPLETED"
        assert claimed_order.partner_status == "SUCCESS"

        assert data.get("module_link")
        assert data.get("shadowrocket_install_url", "").startswith("shadowrocket://install?module=")
        assert data.get("dns_link")
        assert data.get("dns_url") == data["dns_link"]
        assert data.get("video_shadowrocket_url")
        assert data.get("video_module_url")
    finally:
        db.rollback()
        g = db.query(models.GiftLink).filter_by(gift_token=gift_token).first()
        if g:
            db.delete(g)
        o = db.get(models.Order, oid)
        if o:
            db.delete(o)
        db.commit()
        db.close()


def test_reopen_claimed_locket_gift_without_hmac_key_returns_2_videos_and_streams_200(monkeypatch):
    """Reopening GET /api/gift/<token> on a CLAIMED Giữ Gold gift without HMAC_SECRET_KEY or order.token still returns 2 working video URLs."""
    import uuid
    monkeypatch.delenv("HMAC_SECRET_KEY", raising=False)
    monkeypatch.delenv("SECRET_KEY", raising=False)

    oid = f"LKREOPEN{uuid.uuid4().hex[:6].upper()}"
    gift_token = f"gift_reopen_{uuid.uuid4().hex[:10]}"
    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Giữ Gold Vĩnh Viễn)",
                amount=30000,
                amount_formatted="30.000đ",
                status="COMPLETED",
                partner_status="SUCCESS",
                username="reopen_vip_user",
                target="reopen_vip_user",
                code="GIFT_PENDING",
                token="",
                paid_at=models.now_gmt7(),
                created_at=models.now_gmt7(),
            )
        )
        db.add(
            models.GiftLink(
                gift_token=gift_token,
                order_code=oid,
                service_code="locket",
                package_name="Locket Gold VIP (Giữ Gold Vĩnh Viễn)",
                quantity=1,
                sender_name="Nguoi Tang",
                wish_message="Chuc vui ve!",
                claim_status="CLAIMED",
                claimed_target="reopen_vip_user",
                claimed_at=models.now_gmt7(),
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        client = app.test_client()
        r_page = client.get(f"/gift/{gift_token}")
        assert r_page.status_code == 200
        page_html = r_page.get_data(as_text=True)
        assert "btnOpenGiftVideoGuide" in page_html
        assert "giftVideoModal" in page_html
        assert "text-decoration: none !important" in page_html
        assert "no-store" in (r_page.headers.get("Cache-Control") or "")

        r_get = client.get(f"/api/gift/{gift_token}")
        assert r_get.status_code == 200
        raw_text = r_get.get_data(as_text=True)
        assert oid not in raw_text
        data = r_get.get_json()
        assert data["ok"] is True
        assert data["claim_status"] == "CLAIMED"
        assert data.get("show_locket_vip_config") is True
        assert data.get("has_dns_assets") is True
        assert data.get("dns_url")
        assert data.get("module_link")
        assert data.get("shadowrocket_install_url", "").startswith("shadowrocket://install?module=http")

        vid_sr = data.get("video_shadowrocket_url") or ""
        vid_mod = data.get("video_module_url") or ""
        assert "/api/video/guide" in vid_sr
        assert "/api/video/guide" in vid_mod
        assert data.get("video_guide_shadowrocket_url") == vid_sr
        assert data.get("video_guide_module_url") == vid_mod

        r_v1 = client.get(vid_sr)
        try:
            assert r_v1.status_code == 200
            assert "video" in (r_v1.headers.get("Content-Type") or "")
        finally:
            r_v1.close()

        r_v2 = client.get(vid_mod)
        try:
            assert r_v2.status_code == 200
            assert "video" in (r_v2.headers.get("Content-Type") or "")
        finally:
            r_v2.close()
    finally:
        db.rollback()
        g = db.query(models.GiftLink).filter_by(gift_token=gift_token).first()
        if g:
            db.delete(g)
        o = db.get(models.Order, oid)
        if o:
            db.delete(o)
        db.commit()
        db.close()


def test_telegram_webhook_admin_approve_locket_uses_config_chat_id_and_no_revenuecat(monkeypatch):
    """POST /api/telegram/webhook accepts telegram_chat_id from Admin config and approves Locket orders with zero RevenueCat calls."""
    import uuid
    import requests
    import config_manager as cm_module
    import services.telegram_bot as tg_bot

    import services.telegram_admin_bot as tg_admin
    monkeypatch.delenv("TELEGRAM_ADMIN_CHAT_ID", raising=False)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test_tg_token_123")
    wh_secret = tg_admin.compute_telegram_webhook_secret("test_tg_token_123")
    cfg_admin_id = "7114174347"
    fake_cfg = {"telegram": {"chat_id": cfg_admin_id}, "telegram_chat_id": cfg_admin_id}
    monkeypatch.setattr(app_module, "load_config", lambda: fake_cfg)
    monkeypatch.setattr(cm_module, "load_config", lambda: fake_cfg)
    monkeypatch.setattr(app_module, "send_telegram_msg", lambda *a, **kw: True)
    monkeypatch.setattr(tg_bot, "notify_payment_success", lambda *a, **kw: True)

    outbound_urls = []

    class _FakeResp:
        status_code = 200

        def json(self):
            return {"ok": True}

    def _intercept(method_or_url, *args, **kwargs):
        url = str(args[0] if method_or_url in ("GET", "POST", "PUT", "DELETE") and args else method_or_url)
        outbound_urls.append(url)
        if "revenuecat" in url.lower():
            raise AssertionError(f"RevenueCat must never be called: {url}")
        return _FakeResp()

    monkeypatch.setattr(requests, "post", lambda url, *a, **kw: _intercept(url, *a, **kw))
    monkeypatch.setattr(requests, "get", lambda url, *a, **kw: _intercept(url, *a, **kw))
    monkeypatch.setattr(requests, "request", lambda method, url, *a, **kw: _intercept(method, url, *a, **kw))
    monkeypatch.setattr(requests.Session, "request", lambda self, method, url, *a, **kw: _intercept(method, url, *a, **kw))

    oid1 = f"LKTGA{uuid.uuid4().hex[:6].upper()}"
    oid2 = f"LKTGB{uuid.uuid4().hex[:6].upper()}"
    db = models.SessionLocal()
    try:
        for oid in (oid1, oid2):
            db.add(
                models.Order(
                    order_id=oid,
                    service_type="locket",
                    package_id="with_dns",
                    package_type="with_dns",
                    package_name="Locket Gold VIP (Giữ Gold Vĩnh Viễn)",
                    amount=30000,
                    amount_formatted="30.000đ",
                    status="PAID",
                    paid_at=models.now_gmt7(),
                    partner_status="WAITING",
                    username=f"user_{oid.lower()}",
                    target=f"user_{oid.lower()}",
                    token=f"tok_{oid.lower()}",
                    created_at=models.now_gmt7(),
                )
            )
        db.commit()

        client = app.test_client()

        r_unauth = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={
                "callback_query": {
                    "id": "cb_unauth",
                    "from": {"id": 999999999},
                    "data": f"adm:approve:{oid1}",
                    "message": {"message_id": 1, "chat": {"id": 999999999}, "text": "test"},
                }
            },
        )
        assert r_unauth.status_code == 200
        assert r_unauth.get_json().get("ignored") is True
        db.expire_all()
        assert db.get(models.Order, oid1).status == "PAID"

        r_adm = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={
                "callback_query": {
                    "id": "cb_adm_1",
                    "from": {"id": int(cfg_admin_id)},
                    "data": f"adm:approve:{oid1}",
                    "message": {"message_id": 2, "chat": {"id": int(cfg_admin_id)}, "text": "New order"},
                }
            },
        )
        assert r_adm.status_code == 200
        assert r_adm.get_json()["ok"] is True

        r_btn = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": wh_secret},
            json={
                "callback_query": {
                    "id": "cb_btn_2",
                    "from": {"id": int(cfg_admin_id)},
                    "data": f"btn:duyet:{oid2}",
                    "message": {"message_id": 3, "chat": {"id": int(cfg_admin_id)}, "text": "Order 2"},
                }
            },
        )
        assert r_btn.status_code == 200
        assert r_btn.get_json()["ok"] is True

        db.expire_all()
        for oid in (oid1, oid2):
            o = db.get(models.Order, oid)
            assert o is not None
            assert o.status == "COMPLETED"
            assert o.partner_status == "SUCCESS"

        assert all("revenuecat" not in u.lower() for u in outbound_urls)
    finally:
        db.rollback()
        for oid in (oid1, oid2):
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        db.commit()
        db.close()


def test_locket_idor_requires_matching_phone_and_blocks_username_lookup(monkeypatch):
    """
    IDOR Locket Gold protection:
    - /api/locket/user-info and /api/locket/order (without force_new) must not leak order_code without matching Zalo phone.
    - /api/locket/verify-existing rejects mismatched phone (403) and accepts normalized +84 / 0 formats (200).
    - /api/order/lookup and /api/orders/lookup block Locket lookup by username/UID, allow exact order_id, and return masked phone summary for +84901234567.
    """
    import uuid

    monkeypatch.setenv("HMAC_SECRET_KEY", "test_hmac_secret_key_for_locket_idor_guard_123456")

    class _FakeLocketAPI:
        def __init__(self, *args, **kwargs):
            pass

        @staticmethod
        def get_full_profile(*args, **kwargs):
            return {
                "uid": "uid_dth206_test_1234567890",
                "username": "dth206",
                "display_name": "DTH",
            }

    monkeypatch.setattr(app_module, "LocketAPI", _FakeLocketAPI)
    monkeypatch.setattr(app_module, "send_telegram_msg", lambda *a, **kw: True)

    oid = f"LKIYG7J2{uuid.uuid4().hex[:3].upper()}"
    db = models.SessionLocal()
    try:
        existing = db.get(models.Order, oid)
        if existing:
            db.delete(existing)
            db.commit()

        db.add(
            models.Order(
                order_id=oid,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Locket Gold VIP (Giữ Gold Vĩnh Viễn)",
                amount=30000,
                amount_formatted="30.000đ",
                status="COMPLETED",
                partner_status="SUCCESS",
                username="dth206",
                uid="uid_dth206_test_1234567890",
                target="dth206",
                zalo="0901 234.567",
                token=f"tok_{oid.lower()}",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        client = app.test_client()

        # (a) /api/locket/user-info without phone & with wrong phone -> verified=False, exists=True, no order_code leak
        for payload in (
            {"username": "@dth206"},
            {"username": "@dth206", "phone": "0999888777"},
        ):
            r_info = client.post("/api/locket/user-info", json=payload)
            assert r_info.status_code == 200
            info_data = r_info.get_json()
            assert info_data.get("verified") is False
            assert info_data.get("exists") is True or info_data.get("alreadyPurchased") is True
            assert oid not in r_info.get_data(as_text=True)

        # (b) /api/locket/order with wrong phone (no force_new) -> verified=False, exists=True, no order_code leak
        r_order_bad = client.post(
            "/api/locket/order",
            json={"privacy_consent": True, "username": "@dth206", "zalo": "0999888777", "package_type": "with_dns"},
        )
        assert r_order_bad.status_code == 200
        order_bad_data = r_order_bad.get_json()
        assert order_bad_data.get("verified") is False
        assert order_bad_data.get("exists") is True
        assert oid not in r_order_bad.get_data(as_text=True)

        # (c) /api/locket/verify-existing: wrong phone -> 403; normalized +84 / 0 -> 200 + order_code
        r_ver_bad = client.post(
            "/api/locket/verify-existing",
            json={"username": "@dth206", "phone": "0988777666"},
        )
        assert r_ver_bad.status_code == 403
        ver_bad_data = r_ver_bad.get_json()
        assert ver_bad_data.get("verified") is False
        assert oid not in r_ver_bad.get_data(as_text=True)

        for good_phone in ("+84901234567", "0901-234-567"):
            r_ver_ok = client.post(
                "/api/locket/verify-existing",
                json={"username": "@dth206", "phone": good_phone},
            )
            assert r_ver_ok.status_code == 200
            ver_ok_data = r_ver_ok.get_json()
            assert ver_ok_data.get("ok") is True
            assert ver_ok_data.get("verified") is True
            assert ver_ok_data.get("order_code") == oid

        # (d) /api/locket/order with matching normalized phone (no force_new) -> verified=True, order_code == oid
        r_order_ok = client.post(
            "/api/locket/order",
            json={"privacy_consent": True, "username": "@dth206", "zalo": "+84 901 234 567", "package_type": "with_dns"},
        )
        assert r_order_ok.status_code == 200
        order_ok_data = r_order_ok.get_json()
        assert order_ok_data.get("verified") is True
        assert order_ok_data.get("order_code") == oid

        # (e) Lookup bypass checks: username/UID blocked; exact oid allowed; normalized phone returns summary
        for blocked_url in (
            "/api/order/lookup?q=dth206",
            "/api/orders/lookup?q=@dth206",
            "/api/orders/lookup?q=uid_dth206_test_1234567890",
        ):
            r_blk = client.get(blocked_url)
            assert r_blk.status_code == 200
            raw_text = r_blk.get_data(as_text=True)
            assert oid not in raw_text
            blk_data = r_blk.get_json() or {}
            blk_orders = blk_data.get("orders") or blk_data.get("results") or []
            assert not any(
                item.get("service_type") == "locket" or item.get("show_locket_vip_config")
                for item in blk_orders
            )

        r_exact = client.get(f"/api/orders/lookup?q={oid}")
        assert r_exact.status_code == 200
        exact_orders = r_exact.get_json().get("orders") or []
        assert len(exact_orders) == 1
        assert exact_orders[0].get("order_id") == oid
        assert exact_orders[0].get("show_locket_vip_config") is True

        r_phone = client.get("/api/orders/lookup?q=+84901234567")
        assert r_phone.status_code == 200
        phone_data = r_phone.get_json()
        assert phone_data.get("is_phone_summary") is True
        phone_orders = phone_data.get("orders") or []
        assert len(phone_orders) >= 1
        assert oid not in r_phone.get_data(as_text=True)
    finally:
        db.rollback()
        o = db.get(models.Order, oid)
        if o:
            db.delete(o)
        db.commit()
        db.close()


def test_admin_settings_vip_tiers_ui_and_persistence(monkeypatch):
    """
    /admin/settings renders VIP Tiers editor controls and /api/admin/vip-tiers persists
    and sorts VIP tiers ascending by min_spent while restoring original config afterwards.
    """
    from copy import deepcopy

    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-pw-vip-settings")
    orig_cfg = deepcopy(app_module.load_config() or {})
    had_vip_tiers = "vip_tiers" in orig_cfg
    orig_vip_tiers = deepcopy(orig_cfg.get("vip_tiers"))
    had_vip_enabled = "vip_enabled" in orig_cfg
    orig_vip_enabled = orig_cfg.get("vip_enabled")

    try:
        client = app.test_client()
        assert client.post("/api/admin/login", json={"password": "test-admin-pw-vip-settings"}).status_code == 200

        r_page = client.get("/admin/settings")
        assert r_page.status_code == 200
        html = r_page.get_data(as_text=True)
        for marker in (
            "vipTiersEditor",
            "btnAddVipTierRow",
            "btnSaveVipTiers",
            "vipEnabledToggle",
            "vipStatusBadge",
            'data-adm-tabs="settings"',
        ):
            assert marker in html

        new_tiers_unsorted = [
            {"name": "VIP Kim Cương", "min_spent": 500000, "discount_pct": 15},
            {"name": "VIP Đồng", "min_spent": 50000, "discount_pct": 5},
            {"name": "VIP Bạc", "min_spent": 200000, "discount_pct": 10},
        ]
        r_post = client.post(
            "/api/admin/vip-tiers",
            json={"vip_enabled": True, "vip_tiers": new_tiers_unsorted},
        )
        assert r_post.status_code == 200
        post_data = r_post.get_json()
        assert post_data.get("ok") is True

        r_get = client.get("/api/admin/vip-tiers")
        assert r_get.status_code == 200
        get_data = r_get.get_json()
        assert get_data.get("ok") is True
        tiers = get_data.get("vip_tiers") or []
        assert len(tiers) == 3
        assert [(t["name"], t["min_spent"], t["discount_pct"]) for t in tiers] == [
            ("VIP Đồng", 50000, 5),
            ("VIP Bạc", 200000, 10),
            ("VIP Kim Cương", 500000, 15),
        ]
    finally:
        restore_cfg = deepcopy(app_module.load_config() or {})
        if had_vip_tiers:
            restore_cfg["vip_tiers"] = orig_vip_tiers
        else:
            restore_cfg.pop("vip_tiers", None)
        if had_vip_enabled:
            restore_cfg["vip_enabled"] = orig_vip_enabled
        else:
            restore_cfg.pop("vip_enabled", None)
        app_module.save_config(restore_cfg)

