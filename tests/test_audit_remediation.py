import io
import json
import secrets
import time
from datetime import timedelta

import pytest

import app as app_mod
from app import app
import models
import utils
import validation
import services.bank as bank_svc
import services.fulfillment as fulfillment_svc
import services.http_pool as http_pool
import services.partners as partners_svc
import services.telegram_bot as tg_bot
import services.telegram_admin_bot as tg_admin
import routes.orders as orders_routes
import routes.admin as admin_routes
import cleanup_duplicate_locket as cdl


def _admin_client():
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600
    return client


# ==============================================================================
# CRITICAL #1: 1-pays-N blocked & atomic record_processed_transaction
# ==============================================================================
def test_critical_01_bank_one_pays_n_blocked_and_atomic_tx_lock(monkeypatch):
    tag = secrets.token_hex(3).upper()
    tx_lock = f"TXLOCK_{tag}"
    tx_1pn = f"TX1PN_{tag}"
    oid_a = f"HL1PN{tag}A"
    oid_b = f"HL1PN{tag}B"

    db = models.SessionLocal()
    try:
        # 1. Atomic insert-only record_processed_transaction: first True, duplicate False
        assert models.record_processed_transaction(tx_lock, amount=10000, description="first", matched_order_id=oid_a) is True
        assert models.record_processed_transaction(tx_lock, amount=10000, description="dup", matched_order_id=oid_b) is False

        # 2. Two PENDING orders with equal amount; 1 transfer mentioning BOTH order codes pays ONLY 1 order
        now_dt = models.now_gmt7()
        for oid in (oid_a, oid_b):
            db.add(
                models.Order(
                    order_id=oid,
                    service_type="hotlike",
                    package_id="fire",
                    package_name="Hot lửa",
                    uid="1122334455",
                    zalo="0901112222",
                    quantity=2000,
                    amount=20000,
                    status="PENDING",
                    partner_status="WAITING",
                    token=f"tok_{oid}",
                    created_at=now_dt,
                    expires_at=now_dt + timedelta(minutes=15),
                )
            )
        db.commit()

        monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))
        monkeypatch.setattr(tg_bot, "notify_payment_success", lambda *a, **kw: True)
        monkeypatch.setattr(fulfillment_svc, "fulfill_single_order", lambda oid, **kw: {"ok": True, "order_id": oid, "status": "PROCESSING"})
        monkeypatch.setattr(partners_svc, "autonhanh_process_order", lambda *a, **kw: (True, {"id": "AN-1PN"}))

        bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(tx_1pn)
        matched = bank_svc.match_and_process_transactions([
            {
                "transaction_id": tx_1pn,
                "transferAmount": 20000,
                "transferType": "in",
                "description": f"Thanh toan {oid_a} va {oid_b}",
            }
        ])
        assert len(matched) == 1

        db.expire_all()
        oa = db.get(models.Order, oid_a)
        ob = db.get(models.Order, oid_b)
        paid_states = ("PAID", "DISPATCHING", "PROCESSING", "COMPLETED")
        paid_count = sum(1 for o in (oa, ob) if o.status in paid_states)
        pending_count = sum(1 for o in (oa, ob) if o.status == "PENDING")
        assert paid_count == 1
        assert pending_count == 1
    finally:
        bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(tx_lock)
        bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(tx_1pn)
        db.rollback()
        for oid in (oid_a, oid_b):
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        for tid in (tx_lock, tx_1pn):
            pt = db.query(models.ProcessedTransaction).filter_by(transaction_id=tid).first()
            if pt:
                db.delete(pt)
            ut = db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).first()
            if ut:
                db.delete(ut)
        db.commit()
        db.close()


# ==============================================================================
# CRITICAL #2: Outgoing / negative bank transactions rejected (no abs())
# ==============================================================================
def test_critical_02_outgoing_and_negative_bank_tx_rejected():
    rejected_payloads = [
        {"transaction_id": "OUT1", "transferAmount": 50000, "transferType": "out", "description": "HL12345"},
        {"transaction_id": "OUT2", "amount": 50000, "direction": "DEBIT", "description": "HL12345"},
        {"transaction_id": "OUT3", "amount": -50000, "description": "HL12345"},
        {"transaction_id": "OUT4", "amount": "-50,000", "description": "HL12345"},
        {"transaction_id": "OUT5", "amount": "(50,000)", "description": "HL12345"},
        {"transaction_id": "OUT6", "amount": "50000", "sign": "-", "description": "HL12345"},
        {"transaction_id": "OUT7", "debitAmount": 50000, "creditAmount": 0, "description": "HL12345"},
        {"transaction_id": "OUT8", "amount": 0, "description": "HL12345"},
    ]
    for item in rejected_payloads:
        tx_id, amount, desc = bank_svc.extract_transaction_details(item)
        assert amount == 0, f"Outgoing/negative tx should be rejected as 0: {item} -> {(tx_id, amount, desc)}"

    # Valid incoming positive transfer passes
    tx_id_ok, amt_ok, desc_ok = bank_svc.extract_transaction_details({
        "transaction_id": "IN1",
        "transferAmount": "30,000",
        "transferType": "in",
        "description": "Thanh toan HL12345",
    })
    assert tx_id_ok == "IN1"
    assert amt_ok == 30000
    assert "HL12345" in desc_ok


# ==============================================================================
# CRITICAL #3: Chung Sức pack calculation math
# ==============================================================================
def test_critical_03_chungsuc_pack_calculation_math():
    assert partners_svc.autonhanh_calculate_packs({"package_id": "goi_tuy_chon", "quantity": 38}) == 1
    assert partners_svc.autonhanh_calculate_packs({"package_id": "goi_tuy_chon", "quantity": 76}) == 2
    assert partners_svc.autonhanh_calculate_packs({"package_id": "goi_tuy_chon", "quantity": 114}) == 3
    assert partners_svc.autonhanh_calculate_packs({"package_id": "ruong_ss", "quantity": 152}) == 4
    assert partners_svc.autonhanh_calculate_packs({"package_id": "full_3_ruong", "quantity": 342}) == 9
    assert partners_svc.autonhanh_calculate_packs({"package_id": "san_sss_700", "quantity": 1026}) == 27
    assert partners_svc.autonhanh_calculate_packs({"package_id": "goi_1k2_sss", "quantity": 1216}) == 32


# ==============================================================================
# CRITICAL #4: Public update-target lockdown & Admin update-target all services
# ==============================================================================
def test_critical_04_update_target_public_lockdown_and_admin_all_services():
    tag = secrets.token_hex(3).upper()
    oids = {
        "pending_cs": f"CSUT{tag}1",
        "completed_cs": f"CSUT{tag}2",
        "processing_mxh": f"TTUT{tag}3",
        "hotlike": f"HLUT{tag}4",
        "locket": f"LKUT{tag}5",
        "premium": f"PRUT{tag}6",
    }
    now_dt = models.now_gmt7()
    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=oids["pending_cs"], service_type="chungsuc", package_id="full_3_ruong",
                package_name="Full 3 Rương", code="OLDCODE1", target="OLDCODE1",
                zalo="0901234567", token="tok_pend_cs", amount=15000, status="PENDING", created_at=now_dt,
            ),
            models.Order(
                order_id=oids["completed_cs"], service_type="chungsuc", package_id="full_3_ruong",
                package_name="Full 3 Rương", code="DONECODE", target="DONECODE",
                zalo="0901234567", token="tok_done_cs", amount=15000, status="COMPLETED", created_at=now_dt,
            ),
            models.Order(
                order_id=oids["processing_mxh"], service_type="mxh", package_id="mxh1",
                package_name="MXH Likes", link="https://tiktok.com/@old", target="https://tiktok.com/@old",
                zalo="0901234567", token="tok_proc_mxh", amount=15000, status="PROCESSING", created_at=now_dt,
            ),
            models.Order(
                order_id=oids["hotlike"], service_type="hotlike", package_id="fire",
                package_name="Hot lửa", uid="1111111111", target="1111111111",
                zalo="0901234567", token="tok_hl", amount=10000, status="PENDING", created_at=now_dt,
            ),
            models.Order(
                order_id=oids["locket"], service_type="locket", package_id="with_dns",
                package_name="Locket Gold", username="old_lk_user", target="old_lk_user",
                zalo="0901234567", token="tok_lk", amount=30000, status="PENDING", created_at=now_dt,
            ),
            models.Order(
                order_id=oids["premium"], service_type="premium", package_id="chatgpt",
                package_name="ChatGPT Plus", target="old@example.com",
                zalo="0901234567", token="tok_pr", amount=50000, status="PENDING", created_at=now_dt,
            ),
        ])
        db.commit()

        pub = app.test_client()
        # 1. Public hijack without token/zalo -> 403
        r_hijack = pub.post("/api/order/update-target", json={"order_id": oids["pending_cs"], "new_target": "EVILCODE"})
        assert r_hijack.status_code == 403

        # 2. Public update on COMPLETED or PROCESSING even WITH valid token -> blocked (400/403)
        r_done = pub.post(
            "/api/order/update-target",
            json={"order_id": oids["completed_cs"], "new_target": "HACKED99", "token": "tok_done_cs"},
        )
        assert r_done.status_code in (400, 403)
        r_proc = pub.post(
            "/api/order/update-target",
            json={"order_id": oids["processing_mxh"], "new_target": "https://tiktok.com/@hacked", "token": "tok_proc_mxh"},
        )
        assert r_proc.status_code in (400, 403)

        # 3. Public update on PENDING WITH valid Zalo/token -> 200
        r_pub_ok = pub.post(
            "/api/order/update-target",
            json={"order_id": oids["pending_cs"], "new_target": "NEWCODE88", "zalo": "0901234567"},
        )
        assert r_pub_ok.status_code == 200
        db.expire_all()
        assert db.get(models.Order, oids["pending_cs"]).code == "NEWCODE88"

        # 4. Admin endpoint requires auth (401 when unauthenticated)
        assert pub.post("/api/admin/order/update-target", json={"order_id": oids["hotlike"], "target": "2222222222"}).status_code == 401

        # 5. Authenticated Admin can update target across ALL services & PENDING
        adm = _admin_client()
        admin_updates = [
            (oids["hotlike"], "2222222222", "uid"),
            (oids["locket"], "new_lk_user", "username"),
            (oids["pending_cs"], "ADMCS999", "code"),
            (oids["premium"], "new@example.com", "target"),
        ]
        for locked in (oids["completed_cs"], oids["processing_mxh"]):
            assert adm.post("/api/admin/order/update-target", json={"order_id": locked, "target": "ADMLOCK999"}).status_code == 409
        for oid, new_val, attr in admin_updates:
            r_adm = adm.post("/api/admin/order/update-target", json={"order_id": oid, "target": new_val})
            assert r_adm.status_code == 200, (oid, r_adm.get_data(as_text=True))
            db.expire_all()
            row = db.get(models.Order, oid)
            assert getattr(row, attr) == new_val
    finally:
        db.rollback()
        for oid in oids.values():
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        db.commit()
        db.close()


# ==============================================================================
# CRITICAL #5 & #7: Telegram webhook fail-closed, set-webhook admin-only, bind lock
# ==============================================================================
def test_critical_05_and_07_telegram_webhook_secret_set_webhook_and_bind_ownership(monkeypatch):
    bot_token = "555666:TEST_BOT_SECRET_REMEDIATION"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    expected_secret = tg_admin.compute_telegram_webhook_secret(bot_token)

    # 1. verify_telegram_webhook_secret is ALWAYS fail-closed (Vercel & non-Vercel)
    for is_vercel in ("", "1"):
        if is_vercel:
            monkeypatch.setenv("VERCEL", "1")
        else:
            monkeypatch.delenv("VERCEL", raising=False)
        assert tg_admin.verify_telegram_webhook_secret({}, bot_token) is False
        assert tg_admin.verify_telegram_webhook_secret({"X-Telegram-Bot-Api-Secret-Token": ""}, bot_token) is False
        assert tg_admin.verify_telegram_webhook_secret({"X-Telegram-Bot-Api-Secret-Token": "wrong"}, bot_token) is False
        assert tg_admin.verify_telegram_webhook_secret({}, "") is False
        assert tg_admin.verify_telegram_webhook_secret({"X-Telegram-Bot-Api-Secret-Token": expected_secret}, bot_token) is True

    # 2. /api/telegram/set-webhook is POST-only (405 GET) & admin-only (401 unauth) and ignores spoofed X-Forwarded-Host
    pub = app.test_client()
    assert pub.get("/api/telegram/set-webhook").status_code == 405
    assert pub.post("/api/telegram/set-webhook").status_code == 401

    captured_base = []
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://trusted.dth.example")
    monkeypatch.setattr(
        tg_admin,
        "setup_telegram_webhook_and_commands",
        lambda base_url=None, **kw: captured_base.append(base_url) or {"ok": True, "webhook_url": f"{base_url}/api/telegram/webhook"},
    )
    adm = _admin_client()
    r_sw = adm.post("/api/telegram/set-webhook", headers={"X-Forwarded-Host": "evil.attacker.example"})
    assert r_sw.status_code == 200
    assert captured_base == ["https://trusted.dth.example"]

    # 3. Critical #7: /start order_<OID> requires valid HMAC sig or Zalo & NEVER overwrites bound telegram_chat_id
    oid = f"PRTG{secrets.token_hex(3).upper()}"
    db = models.SessionLocal()
    try:
        db.add(
            models.Order(
                order_id=oid,
                service_type="premium",
                package_id="chatgpt",
                package_name="ChatGPT Plus",
                zalo="0988111222",
                amount=50000,
                status="PAID",
                token=f"tok_{oid}",
                created_at=models.now_gmt7(),
            )
        )
        db.commit()

        # Unsigned /start order_<OID> -> rejected (no bind)
        reply_unsigned = tg_bot.handle_telegram_start(db, chat_id="100001", text=f"/start order_{oid}")
        assert "xác minh" in reply_unsigned.lower()
        db.expire_all()
        assert db.get(models.Order, oid).telegram_chat_id is None

        # Wrong Zalo -> rejected
        tg_bot.handle_telegram_start(db, chat_id="100001", text=f"{oid} 0900000000")
        db.expire_all()
        assert db.get(models.Order, oid).telegram_chat_id is None

        # Valid signed HMAC start param -> binds to owner chat 100001
        signed_param = tg_bot.build_telegram_start_param(oid)
        reply_ok = tg_bot.handle_telegram_start(db, chat_id="100001", text=f"/start {signed_param}")
        assert oid in reply_ok
        db.expire_all()
        assert db.get(models.Order, oid).telegram_chat_id == "100001"

        # Attacker chat 999999 with valid sig OR valid Zalo MUST NOT overwrite bound telegram_chat_id
        reply_hijack1 = tg_bot.handle_telegram_start(db, chat_id="999999", text=f"/start {signed_param}")
        assert "Không thể ghi đè" in reply_hijack1
        reply_hijack2 = tg_bot.handle_telegram_start(db, chat_id="999999", text=f"{oid} 0988111222")
        assert "Không thể ghi đè" in reply_hijack2
        db.expire_all()
        assert db.get(models.Order, oid).telegram_chat_id == "100001"
    finally:
        db.rollback()
        o = db.get(models.Order, oid)
        if o:
            db.delete(o)
        db.commit()
        db.close()


# ==============================================================================
# CRITICAL #6 & HIGH #18: VIP Paywall, HMAC order_id binding, private_assets/vip
# ==============================================================================
def test_critical_06_and_high_18_vip_paywall_hmac_order_binding_and_private_assets(monkeypatch):
    monkeypatch.setenv("HMAC_SECRET_KEY", "audit_remediation_vip_hmac_secret_2026")
    tag = secrets.token_hex(3).upper()
    oid_paid = f"LKVIP{tag}1"
    oid_unpaid = f"LKVIP{tag}2"
    oid_other = f"LKVIP{tag}3"
    tok_paid = f"tok_paid_{tag}"
    tok_unpaid = f"tok_unpaid_{tag}"
    vip_user = f"vip_owner_{tag}"

    db = models.SessionLocal()
    try:
        now_dt = models.now_gmt7()
        db.add_all([
            models.Order(
                order_id=oid_paid, service_type="locket", package_id="with_dns", package_type="with_dns",
                package_name="Locket Gold VIP", username=vip_user, amount=30000, status="COMPLETED",
                partner_status="SUCCESS", token=tok_paid, created_at=now_dt,
            ),
            models.Order(
                order_id=oid_unpaid, service_type="locket", package_id="with_dns", package_type="with_dns",
                package_name="Locket Gold VIP", username=f"vip_unpaid_{tag}", amount=30000, status="PENDING",
                partner_status="WAITING", token=tok_unpaid, created_at=now_dt,
            ),
            models.Order(
                order_id=oid_other, service_type="locket", package_id="with_dns", package_type="with_dns",
                package_name="Locket Gold VIP", username=f"vip_other_{tag}", amount=30000, status="COMPLETED",
                partner_status="SUCCESS", token=f"tok_other_{tag}", created_at=now_dt,
            ),
        ])
        db.commit()

        client = app.test_client()

        # 1. Direct public paths MUST ALL be blocked (403) without valid VIP token
        for direct_path in (
            "/static/videos/guide_shadowrocket.mp4",
            "/static/modules/Locket.js",
            "/static/dth.sgmodule",
            "/static/locket.mobileconfig",
            "/modules/Locket_15s.sgmodule",
        ):
            r = client.get(direct_path)
            assert r.status_code == 403, f"Expected 403 on {direct_path}, got {r.status_code}"

        # 2. HMAC URL bound to oid_paid MUST block swapped order_id (403) and unpaid order (403)
        signed_mod = utils.generate_signed_url("module", vip_user, "127.0.0.1", expires_in_seconds=600, order_id=oid_paid)
        assert f"order_id={oid_paid}" in signed_mod

        swapped_url = signed_mod.replace(f"order_id={oid_paid}", f"order_id={oid_other}")
        assert client.get(swapped_url, environ_base={"REMOTE_ADDR": "127.0.0.1"}).status_code == 403

        signed_unpaid = utils.generate_signed_url("module", f"vip_unpaid_{tag}", "127.0.0.1", expires_in_seconds=600, order_id=oid_unpaid)
        assert client.get(signed_unpaid, environ_base={"REMOTE_ADDR": "127.0.0.1"}).status_code == 403
        assert client.get(f"/api/download/sgmodule?order_id={oid_unpaid}&token={tok_unpaid}").status_code == 403

        # 3. Valid paid VIP order downloads 200 directly from private_assets/vip/
        with client.get(signed_mod, environ_base={"REMOTE_ADDR": "127.0.0.1"}) as r_mod:
            assert r_mod.status_code == 200
            assert len(r_mod.data) > 0
        with client.get(f"/api/download/sgmodule?order_id={oid_paid}&token={tok_paid}") as r_sg:
            assert r_sg.status_code == 200
            assert len(r_sg.data) > 0
        with client.get(f"/download-config?u={vip_user}&order_id={oid_paid}&token={tok_paid}") as r_cfg:
            assert r_cfg.status_code == 200
            assert len(r_cfg.data) > 0
        with client.get(f"/api/video/guide?type=shadowrocket&order_id={oid_paid}&token={tok_paid}") as r_vid:
            assert r_vid.status_code == 200
            assert len(r_vid.data) > 0
    finally:
        db.rollback()
        db.query(models.ActivationLog).filter_by(uid=vip_user).delete(synchronize_session=False)
        for oid in (oid_paid, oid_unpaid, oid_other):
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        db.commit()
        db.close()


# ==============================================================================
# SECTION 6 & HIGH #19: Fuzz JSON endpoints -> ZERO HTTP 500 across routes
# ==============================================================================
def test_fuzz_json_endpoints_never_return_500():
    pub = app.test_client()
    adm = _admin_client()

    non_dict_bodies = ["[]", "123", '"str"']
    public_routes = [
        "/api/hotlike/create-order",
        "/api/locket/order",
        "/api/mxh/order",
        "/api/premium/order",
        "/api/order/create",
        "/api/cart/checkout",
        "/api/giftcode/inspect",
        "/api/giftcode/redeem",
        "/api/smm/generate-comments",
        "/api/order/update-target",
        "/api/order/review",
    ]
    for route in public_routes:
        for raw_body in non_dict_bodies:
            orders_routes._order_ip_tracker.clear()
            r = pub.post(route, data=raw_body, content_type="application/json")
            assert r.status_code != 500, f"HTTP 500 on {route} with body={raw_body}: {r.get_data(as_text=True)}"
            if route == "/api/smm/generate-comments":
                assert r.status_code in (200, 400)
            else:
                assert r.status_code in (400, 401, 403, 404, 429)

    # Create a real temporary GiftCode so /api/giftcode/redeem reaches selected_item_ids validation (High #19)
    gc_fuzz_code = f"GCFZ{secrets.token_hex(3).upper()}"
    r_mk_gc = adm.post(
        "/api/admin/giftcodes",
        json={
            "mode": "single",
            "code": gc_fuzz_code,
            "reward_mode": "CHOOSE_ONE",
            "max_uses": 3,
            "rewards": [{"item_id": "rw1", "service_type": "hotlike", "package_id": "fire", "quantity": 2000}],
        },
    )
    assert r_mk_gc.status_code == 201

    try:
        # Numeric overflow / Infinity / bad string types -> 400 (NEVER 500)
        fuzz_cases = [
            (pub, "/api/hotlike/create-order", {"uid": "123456789", "quantity": 10**25, "hotlike_type": "fire"}),
            (pub, "/api/hotlike/create-order", {"uid": "123456789", "quantity": "Infinity", "hotlike_type": "fire"}),
            (pub, "/api/hotlike/create-order", {"uid": "123456789", "quantity": "abc", "hotlike_type": "fire"}),
            (pub, "/api/cart/checkout", {"zalo": "0901234567", "items": [{"service_type": "hotlike", "uid": "123456789", "quantity": 10**25}]}),
            (pub, "/api/cart/checkout", {"zalo": "0901234567", "items": [{"service_type": "hotlike", "uid": "123456789", "quantity": "Infinity"}]}),
            (pub, "/api/giftcode/redeem", {"code": gc_fuzz_code, "selected_item_ids": "not-a-list"}),
            (pub, "/api/giftcode/redeem", {"code": gc_fuzz_code, "selected_item_ids": 12345}),
            (pub, "/api/smm/generate-comments", {"topic": "test", "count": "abc"}),
            (pub, "/api/smm/generate-comments", {"topic": "test", "count": 10**25}),
            (pub, "/api/mxh/order", {"service_id": "1", "link": "https://tiktok.com/@a", "quantity": "abc"}),
            (adm, "/api/admin/locket/price", {"price": "abc"}),
            (adm, "/api/admin/locket/price", {"price": 10**25}),
            (adm, "/api/admin/giftcodes", {"mode": "single", "code": "FUZZGC", "max_uses": "abc", "rewards": []}),
        ]
        for cl, route, payload in fuzz_cases:
            orders_routes._order_ip_tracker.clear()
            r = cl.post(route, json=payload)
            assert r.status_code == 400, f"Expected 400 on {route} with {payload}, got {r.status_code}: {r.get_data(as_text=True)}"
    finally:
        db_gc = models.SessionLocal()
        try:
            gc_row = db_gc.query(models.GiftCodeCampaign).filter_by(code=gc_fuzz_code).first()
            if gc_row:
                db_gc.delete(gc_row)
                db_gc.commit()
        finally:
            db_gc.close()


# ==============================================================================
# CRITICAL #11: /api/hotlike/create-order DB failure rolls back & refunds voucher
# ==============================================================================
def test_critical_11_hotlike_create_order_db_failure_rolls_back_and_refunds_voucher(monkeypatch):
    vcode = f"RFGH{secrets.token_hex(3).upper()}"
    models.create_refund_voucher_manual(None, amount=20000, code=vcode, note="Ghost order test")
    try:
        cfg = {
            "payment": {"bank_id": "970454", "bank_name": "BVBank", "account_number": "9999", "account_name": "SHOP"},
            "hotlike_services": {
                "fire": {"enabled": True, "min_quantity": 2000, "mother_price_per_thousand": 1000, "markup_percent": 200}
            },
        }
        monkeypatch.setattr(app_mod, "load_config", lambda: cfg)
        monkeypatch.setattr(
            app_mod,
            "get_autonanh_service_status",
            lambda sc, force_refresh=False: {"service_code": sc, "is_maintenance": False, "reason": ""},
        )
        monkeypatch.setattr(
            models,
            "get_hotlike_maintenance_state",
            lambda conn=None: {"fire_maintenance": False, "moment_maintenance": False, "chung_suc_maintenance": False},
        )
        monkeypatch.setattr(orders_routes, "verify_turnstile", lambda token, ip: True)
        monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)
        monkeypatch.setattr(app_mod, "save_orders", lambda orders: True)

        # Force DB save failure right when adding the new Order row
        orig_session_local = models.SessionLocal

        class _FailingOrderSessionProxy:
            def __init__(self, real_sess):
                self._real = real_sess

            def add(self, obj):
                if isinstance(obj, models.Order):
                    raise RuntimeError("Simulated DB commit failure")
                return self._real.add(obj)

            def __getattr__(self, name):
                return getattr(self._real, name)

        monkeypatch.setattr(models, "SessionLocal", lambda: _FailingOrderSessionProxy(orig_session_local()))

        res = app.test_client().post(
            "/api/hotlike/create-order",
            json={
                "privacy_consent": True,
                "uid": "1234567890",
                "zalo": "0901234567",
                "hotlike_type": "fire",
                "quantity": 2000,
                "voucher_code": vcode,
            },
        )
        monkeypatch.setattr(models, "SessionLocal", orig_session_local)
        # Must NEVER return Ghost Order 200 OK
        assert res.status_code == 500
        body = res.get_json() or {}
        assert body.get("success") is not True

        # Voucher balance must be completely intact (refunded/rolled back)
        db = orig_session_local()
        try:
            v = db.query(models.RefundVoucher).filter_by(code=vcode).first()
            assert v is not None
            assert int(v.remaining_amount if v.remaining_amount is not None else v.amount) == 20000
            assert v.status == "ACTIVE"
        finally:
            db.close()
    finally:
        db = models.SessionLocal()
        try:
            v = db.query(models.RefundVoucher).filter_by(code=vcode).first()
            if v:
                db.delete(v)
                db.commit()
        finally:
            db.close()


# ==============================================================================
# CRITICAL #14: /api/order/create handles hotlike & rejects paid amount <= 0
# ==============================================================================
def test_critical_14_order_create_hotlike_and_rejects_zero_amount(monkeypatch):
    created_oids = []
    cfg = {
        "payment": {"bank_id": "970454", "bank_name": "BVBank", "account_number": "9999", "account_name": "SHOP"},
        "hotlike_services": {
            "fire": {"enabled": True, "min_quantity": 2000, "mother_price_per_thousand": 1000, "markup_percent": 100}
        },
        "services": [
            {"service_id": "zero_mxh", "name": "Zero Price MXH", "min": 10, "max": 1000, "price_per_unit": 0}
        ],
        "services_enabled": {"hotlike": True, "mxh": True},
    }
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: cfg)
    monkeypatch.setattr(orders_routes, "verify_turnstile", lambda token, ip: True)
    monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)
    monkeypatch.setattr(
        orders_routes,
        "get_autonanh_service_status",
        lambda sc, force_refresh=False: {"service_code": sc, "is_maintenance": False, "reason": ""},
    )
    monkeypatch.setattr(
        models,
        "get_hotlike_maintenance_state",
        lambda conn=None: {"fire_maintenance": False, "moment_maintenance": False, "chung_suc_maintenance": False},
    )
    monkeypatch.setattr(
        orders_routes,
        "_create_payment_qr_details",
        lambda amount, oid, *a: {"qr_url": f"https://example.test/qr/{oid}", "bank_name": "BVBank", "bank_number": "9999", "bank_holder_name": "SHOP"},
    )
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    try:
        client = app.test_client()
        # 1. Hotlike works on /api/order/create (no longer falls through to Premium!)
        r_hl = client.post(
            "/api/order/create",
            json={"privacy_consent": True, "service_type": "hotlike", "service_key": "fire", "uid": "4455667788", "quantity": 2000, "zalo": "0901234567"},
        )
        assert r_hl.status_code == 200, r_hl.get_data(as_text=True)
        d_hl = r_hl.get_json()
        assert d_hl["success"] is True
        assert d_hl["order"]["service_type"] == "hotlike"
        assert d_hl["order"]["amount"] > 0
        created_oids.append(d_hl["order"]["order_id"])

        # 2. MXH service with price_per_unit == 0 (amount <= 0) MUST be rejected with 400
        r_zero = client.post(
            "/api/order/create",
            json={"privacy_consent": True, "service_type": "mxh", "service_id": "zero_mxh", "link": "https://tiktok.com/@demo", "quantity": 100, "zalo": "0901234567"},
        )
        assert r_zero.status_code == 400
    finally:
        db = models.SessionLocal()
        try:
            for oid in created_oids:
                o = db.get(models.Order, oid)
                if o:
                    db.delete(o)
            db.commit()
        finally:
            db.close()


# ==============================================================================
# CRITICAL #17: get_client_ip, verify_turnstile, is_authorized_cron_request
# ==============================================================================
def test_critical_17_client_ip_turnstile_and_cron_fail_closed(monkeypatch):
    # 1. get_client_ip ignores spoofed X-Forwarded-For & CF-Connecting-IP off-Vercel
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    with app.test_request_context(
        "/",
        environ_base={"REMOTE_ADDR": "198.51.100.42"},
        headers={"X-Forwarded-For": "1.2.3.4, 5.6.7.8", "CF-Connecting-IP": "9.9.9.9"},
    ):
        assert orders_routes.get_client_ip() == "198.51.100.42"

    # 2. verify_turnstile is fail-closed when CF_TURNSTILE_SECRET_KEY is configured and token is missing
    monkeypatch.setenv("CF_TURNSTILE_SECRET_KEY", "cf-turnstile-secret-test")
    assert orders_routes.verify_turnstile("", "198.51.100.42") is False
    assert orders_routes.verify_turnstile(None, "198.51.100.42") is False

    # 3. is_authorized_cron_request is fail-closed when CRON_SECRET is unset (even with spoofed vercel-cron UA)
    monkeypatch.delenv("CRON_SECRET", raising=False)
    monkeypatch.delenv("CRON_SECRET_KEY", raising=False)
    with app.test_request_context("/api/cron/expire-orders", headers={"User-Agent": "vercel-cron/1.0"}):
        assert orders_routes.is_authorized_cron_request() is False


# ==============================================================================
# HIGH #2: SSRF private / loopback / metadata IP blocked on /api/smm/check-public
# ==============================================================================
def test_high_02_ssrf_private_and_loopback_ips_blocked(monkeypatch):
    def _forbid_network(*args, **kwargs):
        pytest.fail(f"SSRF guard failed — outbound HTTP attempted: {args}")

    monkeypatch.setattr(orders_routes.requests, "head", _forbid_network)
    monkeypatch.setattr(orders_routes.requests, "get", _forbid_network)
    client = app.test_client()
    for dangerous_url in (
        "http://127.0.0.1/admin",
        "http://localhost:5000/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/internal",
        "http://192.168.1.1/router",
        "http://[::1]/secret",
    ):
        r = client.get("/api/smm/check-public", query_string={"url": dangerous_url})
        assert r.status_code == 400, f"Expected 400 for SSRF URL {dangerous_url}, got {r.status_code}"


# ==============================================================================
# HIGH #1 & B5: Admin CSRF block, secret masking, /favicon.ico, /admin/orders
# ==============================================================================
def test_high_01_admin_csrf_secret_masking_and_routes_favicon_admin_orders(monkeypatch):
    # 1. Cross-site Origin blocked (403) on cookie-authenticated mutating /api/admin/*
    adm = _admin_client()
    r_csrf = adm.post(
        "/api/admin/locket/price",
        headers={"Origin": "https://evil-attacker.example"},
        json={"price": 99999},
    )
    assert r_csrf.status_code == 403

    # 2. /api/admin/config & /api/admin/bootstrap mask secrets as "********"
    fake_secret_cfg = {
        "autonhanh": {"username": "admin_an", "password": "SUPER_SECRET_PASSWORD", "api_token": "SECRET_AN_TOKEN"},
        "tangtim": {"api_key": "SECRET_TT_API_KEY"},
        "payment": {"thueapibank_token": "SECRET_BANK_TOKEN", "account_number": "123456"},
        "github": {"token": "ghp_SUPERSECRETGITHUBTOKEN"},
        "telegram": {"bot_token": "123456:SECRET_TG_BOT_TOKEN", "chat_id": "999"},
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: json.loads(json.dumps(fake_secret_cfg)))
    monkeypatch.setattr(admin_routes, "_load_admin_cfg", lambda: json.loads(json.dumps(fake_secret_cfg)))

    for ep in ("/api/admin/config", "/api/admin/bootstrap"):
        r = adm.get(ep)
        assert r.status_code == 200
        raw = r.get_data(as_text=True)
        for leak in ("SUPER_SECRET_PASSWORD", "SECRET_AN_TOKEN", "SECRET_TT_API_KEY", "SECRET_BANK_TOKEN", "ghp_SUPERSECRETGITHUBTOKEN", "SECRET_TG_BOT_TOKEN"):
            assert leak not in raw, f"Secret leaked in {ep}: {leak}"
        assert "********" in raw

    # 3. /favicon.ico -> 200; /admin/orders -> NOT 404 (302 unauth, 200 admin)
    pub = app.test_client()
    with pub.get("/favicon.ico") as r_fav:
        assert r_fav.status_code == 200
        assert len(r_fav.data) > 0
    r_ord_unauth = pub.get("/admin/orders")
    assert r_ord_unauth.status_code in (301, 302)
    r_ord_adm = adm.get("/admin/orders")
    assert r_ord_adm.status_code == 200


# ==============================================================================
# CRITICAL #16 & HIGH #10: VietQR notify_payment_success & PARTIAL_PAID math
# ==============================================================================
def test_critical_16_and_high_10_vietqr_notify_and_partial_paid_accumulation(monkeypatch):
    tag = secrets.token_hex(3).upper()
    oid_notify = f"HLNTF{tag}"
    oid_part = f"HLPRT{tag}"
    oid_done = f"HLDON{tag}"
    tx_full = f"TXNTF_{tag}"
    tx_p1 = f"TXP1_{tag}"
    tx_p2 = f"TXP2_{tag}"
    tx_downgrade = f"TXDWN_{tag}"

    now_dt = models.now_gmt7()
    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=oid_notify, service_type="hotlike", package_id="fire", package_name="Hot lửa",
                uid="1122334455", zalo="0901112222", quantity=2000, amount=20000,
                status="PENDING", partner_status="WAITING", token=f"tok_{oid_notify}",
                created_at=now_dt, expires_at=now_dt + timedelta(minutes=15),
            ),
            models.Order(
                order_id=oid_part, service_type="hotlike", package_id="fire", package_name="Hot lửa",
                uid="1122334455", zalo="0901112222", quantity=2000, amount=30000,
                status="PENDING", partner_status="WAITING", token=f"tok_{oid_part}",
                created_at=now_dt, expires_at=now_dt + timedelta(minutes=15),
            ),
            models.Order(
                order_id=oid_done, service_type="hotlike", package_id="fire", package_name="Hot lửa",
                uid="1122334455", zalo="0901112222", quantity=2000, amount=30000,
                status="COMPLETED", partner_status="SUCCESS", token=f"tok_{oid_done}",
                created_at=now_dt, expires_at=now_dt + timedelta(minutes=15),
            ),
        ])
        db.commit()

        # Spy on notify_payment_success (and ensure send_telegram_msg fires inside real notify_payment_success)
        tg_sent = []
        notify_calls = []
        orig_notify = tg_bot.notify_payment_success

        def _spy_notify(order, trans_id="", *a, **kw):
            notify_calls.append((order.get("order_id") if isinstance(order, dict) else getattr(order, "order_id", None), trans_id))
            return orig_notify(order, trans_id=trans_id, *a, **kw)

        monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda msg, *a, **kw: tg_sent.append(msg) or (True, "ok"))
        monkeypatch.setattr(tg_bot, "notify_payment_success", _spy_notify)
        monkeypatch.setattr(bank_svc, "notify_payment_success", _spy_notify)
        monkeypatch.setattr(fulfillment_svc, "fulfill_single_order", lambda oid, **kw: {"ok": True, "order_id": oid, "status": "PROCESSING"})
        monkeypatch.setattr(partners_svc, "autonhanh_process_order", lambda *a, **kw: (True, {"id": "AN-OK"}))

        for t in (tx_full, tx_p1, tx_p2, tx_downgrade):
            bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(t)

        # 1. Critical #16: Exact VietQR match MUST invoke notify_payment_success and actually send Telegram message
        matched_full = bank_svc.match_and_process_transactions([
            {"transaction_id": tx_full, "transferAmount": 20000, "transferType": "in", "description": f"CK {oid_notify}"}
        ])
        assert oid_notify in matched_full
        assert any(oid == oid_notify for oid, _ in notify_calls)
        assert any(oid_notify in m for m in tg_sent)

        # 2. High #10: Cumulative PARTIAL_PAID -> upgrades to PAID on 2nd partial transfer
        bank_svc.match_and_process_transactions([
            {"transaction_id": tx_p1, "transferAmount": 12000, "transferType": "in", "description": f"CK {oid_part}"}
        ])
        db.expire_all()
        op1 = db.get(models.Order, oid_part)
        assert op1.status == "PARTIAL_PAID"
        assert int(op1.get_extra("partial_paid_total") or 0) == 12000

        matched_p2 = bank_svc.match_and_process_transactions([
            {"transaction_id": tx_p2, "transferAmount": 18000, "transferType": "in", "description": f"CK {oid_part}"}
        ])
        assert oid_part in matched_p2
        db.expire_all()
        op2 = db.get(models.Order, oid_part)
        assert op2.status in ("PAID", "PROCESSING", "COMPLETED")

        # 3. High #10: Small transfer referencing COMPLETED order MUST NEVER downgrade it to PARTIAL_PAID
        bank_svc.match_and_process_transactions([
            {"transaction_id": tx_downgrade, "transferAmount": 5000, "transferType": "in", "description": f"CK {oid_done}"}
        ])
        db.expire_all()
        assert db.get(models.Order, oid_done).status == "COMPLETED"
    finally:
        for t in (tx_full, tx_p1, tx_p2, tx_downgrade):
            bank_svc.KNOWN_PROCESSED_TRANSACTIONS.discard(t)
        db.rollback()
        for oid in (oid_notify, oid_part, oid_done):
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        for tid in (tx_full, tx_p1, tx_p2, tx_downgrade):
            pt = db.query(models.ProcessedTransaction).filter_by(transaction_id=tid).first()
            if pt:
                db.delete(pt)
            ut = db.query(models.UnmatchedTransaction).filter_by(trans_id=tid).first()
            if ut:
                db.delete(ut)
        db.commit()
        db.close()


# ==============================================================================
# HIGH #6, #7, #8, #9, #15: Moment routing, http_pool, DISPATCHING lock, SMM sync, cleanup
# ==============================================================================
def test_high_06_07_08_09_15_partners_http_pool_dispatch_lock_smm_sync_and_cleanup(monkeypatch):
    # 1. High #7: http_pool.clamp_timeout preserves valid caller timeout; only defaults on None
    assert http_pool.clamp_timeout(None) == http_pool.DEFAULT_HTTP_TIMEOUT
    assert http_pool.clamp_timeout((5, 25)) == (5, 25)
    assert http_pool.clamp_timeout((5, 20)) == (5, 20)
    assert http_pool.clamp_timeout(20) == 20

    # 2. High #6: Hotlike moment routes to POSTLIKE (NOT FOLLOWHOT)
    captured_payloads = []

    class _FakeResp:
        status_code = 200
        text = '{"id": "MOM-99"}'

        @staticmethod
        def json():
            return {"id": "MOM-99", "status": "ok"}

    monkeypatch.setattr(partners_svc, "_autonanh_headers", lambda cfg, force_login=False: ({"Authorization": "Bearer x"}, "bearer", None))
    monkeypatch.setattr(partners_svc, "pooled_post", lambda url, **kw: captured_payloads.append((url, kw.get("json"))) or _FakeResp())
    monkeypatch.setattr(partners_svc.config_manager, "load_config", lambda: {"autonhanh": {}, "hotlike_services": {}})

    ok_mom, _ = partners_svc.autonhanh_process_order({
        "order_id": "HLMOMTEST",
        "service_type": "hotlike",
        "hotlike_type": "moment",
        "uid": "1234567890",
        "quantity": 2000,
    })
    assert ok_mom is True
    assert captured_payloads and captured_payloads[0][1].get("serviceCode") == "POSTLIKE"
    assert captured_payloads[0][1].get("serviceCode") != "FOLLOWHOT"

    # 3. High #8: Atomic DISPATCHING claim + 180s stale reclaim
    tag = secrets.token_hex(3).upper()
    oid_lock = f"HLLK{tag}"
    oid_smm_p = f"TTSP{tag}"
    oid_smm_c = f"TTSC{tag}"
    oid_hl_keep = f"HLCLN{tag}"
    oid_gift_keep = f"LKGFT{tag}"
    oid_lk_dup1 = f"LKDP1{tag}"
    oid_lk_dup2 = f"LKDP2{tag}"
    now_dt = models.now_gmt7()
    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=oid_lock, service_type="hotlike", package_id="fire", package_name="Hot",
                uid="9988776655", amount=10000, status="PAID", partner_status="WAITING",
                token=f"tok_{oid_lock}", created_at=now_dt, updated_at=now_dt,
            ),
            models.Order(
                order_id=oid_smm_p, service_type="mxh", package_id="1", package_name="MXH",
                link="https://tiktok.com/@a", amount=10000, quantity=100, status="PROCESSING",
                partner_order_id="888001", token=f"tok_{oid_smm_p}", created_at=now_dt,
            ),
            models.Order(
                order_id=oid_smm_c, service_type="mxh", package_id="1", package_name="MXH",
                link="https://tiktok.com/@b", amount=10000, quantity=100, status="PROCESSING",
                partner_order_id="888002", token=f"tok_{oid_smm_c}", created_at=now_dt,
            ),
            # High #15 fixtures: Hotlike & Gift Locket must be preserved by cleanup_locket_duplicates
            models.Order(
                order_id=oid_hl_keep, service_type="hotlike", package_id="fire", package_name="Hot",
                uid=f"999000{tag}", username=f"shared_{tag}", amount=10000, status="PENDING",
                token=f"tok_{oid_hl_keep}", created_at=now_dt,
            ),
            models.Order(
                order_id=oid_gift_keep, service_type="locket", package_id="with_dns", package_name="Locket Gift",
                uid="GIFT_PENDING", username="GIFT_PENDING", amount=30000, status="PAID",
                partner_status="GIFT_READY", token=f"tok_{oid_gift_keep}",
                extra_data=json.dumps({"is_gift": True}), created_at=now_dt,
            ),
            models.Order(
                order_id=oid_lk_dup1, service_type="locket", package_id="with_dns", package_name="Locket",
                username=f"dupuser_{tag}", amount=30000, status="COMPLETED",
                token=f"tok_{oid_lk_dup1}", created_at=now_dt - timedelta(minutes=2),
            ),
            models.Order(
                order_id=oid_lk_dup2, service_type="locket", package_id="with_dns", package_name="Locket",
                username=f"dupuser_{tag}", amount=30000, status="PENDING",
                token=f"tok_{oid_lk_dup2}", created_at=now_dt,
            ),
        ])
        db.commit()

        assert models.claim_order_for_dispatch(oid_lock, stale_seconds=180) is True
        # Fresh DISPATCHING cannot be double-claimed
        assert models.claim_order_for_dispatch(oid_lock, stale_seconds=180) is False
        # Reclaim after stale > 180s
        row_lk = db.get(models.Order, oid_lock)
        row_lk.updated_at = now_dt - timedelta(seconds=240)
        db.commit()
        assert models.claim_order_for_dispatch(oid_lock, stale_seconds=180) is True

        # 4. High #9: SMM Partial -> MANUAL_REVIEW & Canceled -> FAILED (NEVER COMPLETED, even when remains == 0)
        monkeypatch.setattr(partners_svc, "check_smm_order_status", lambda pid: {"status": "Partial", "remains": 0})
        partners_svc.sync_smm_order_live(db.get(models.Order, oid_smm_p), db=db, force=True)
        db.expire_all()
        assert db.get(models.Order, oid_smm_p).status == "MANUAL_REVIEW"

        monkeypatch.setattr(partners_svc, "check_smm_order_status", lambda pid: {"status": "Canceled", "remains": 0})
        partners_svc.sync_smm_order_live(db.get(models.Order, oid_smm_c), db=db, force=True)
        db.expire_all()
        assert db.get(models.Order, oid_smm_c).status == "FAILED"

        # 5. High #15: cleanup_locket_duplicates preserves Hotlike & Gift Locket, removes only duplicate non-gift Locket
        monkeypatch.setattr(cdl.os.path, "exists", lambda p: False if str(p).endswith("orders.json") else True)
        cdl.cleanup_locket_duplicates()
        db.expire_all()
        assert db.get(models.Order, oid_hl_keep) is not None
        assert db.get(models.Order, oid_gift_keep) is not None
        assert db.get(models.Order, oid_lk_dup1) is not None
        assert db.get(models.Order, oid_lk_dup2) is None
    finally:
        db.rollback()
        for oid in (oid_lock, oid_smm_p, oid_smm_c, oid_hl_keep, oid_gift_keep, oid_lk_dup1, oid_lk_dup2):
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        db.commit()
        db.close()


# ==============================================================================
# HIGH #13 & SECTION 6: Order delete voucher/CartBatch, GiftCode 84-UID/expires/#GC, CSV injection
# ==============================================================================
def test_high_13_and_section_6_order_delete_voucher_cart_giftcode_and_csv_sanitization():
    tag = secrets.token_hex(3).upper()
    batch_code = f"CART{tag}"
    oid_child = f"{batch_code}-1"
    vcode = f"RFKEEP{tag}"
    oid_gc = f"GC{tag}01"
    now_dt = models.now_gmt7()

    db = models.SessionLocal()
    try:
        # 1. Order delete preserves RefundVoucher with remaining_amount > 0 and cleans orphaned CartBatch
        db.add(models.CartBatch(batch_code=batch_code, total_amount=15000, status="PENDING", zalo="0901234567", created_at=now_dt))
        db.add(
            models.Order(
                order_id=oid_child, batch_code=batch_code, service_type="hotlike", package_id="fire",
                package_name="Hot", uid="123456789", amount=15000, status="PENDING",
                token=f"tok_{oid_child}", created_at=now_dt,
            )
        )
        db.add(
            models.RefundVoucher(
                code=vcode, order_id=oid_child, amount=25000, remaining_amount=25000,
                status="ACTIVE", created_at=now_dt,
            )
        )
        # 2. #GC 0đ order older than 15 minutes MUST NOT be auto-expired by expire_stale_qr_orders()
        db.add(
            models.Order(
                order_id=oid_gc, service_type="premium", package_id="canva", package_name="Canva Pro",
                target="gift_user@example.com", amount=0, status="PENDING",
                token=f"tok_{oid_gc}",
                extra_data=json.dumps({"is_giftcode": True, "giftcode_code": f"FREE{tag}"}),
                created_at=now_dt - timedelta(hours=2),
                expires_at=now_dt - timedelta(hours=1),
            )
        )
        db.commit()

        adm = _admin_client()
        r_del = adm.post("/api/admin/order/delete", json={"order_id": oid_child})
        assert r_del.status_code == 200, r_del.get_data(as_text=True)

        db.expire_all()
        assert db.get(models.Order, oid_child) is None
        assert db.get(models.CartBatch, batch_code) is None
        kept_v = db.query(models.RefundVoucher).filter_by(code=vcode).first()
        assert kept_v is not None
        assert int(kept_v.remaining_amount) == 25000

        # 3. #GC 0đ order survives expire_stale_qr_orders()
        models.expire_stale_qr_orders()
        db.expire_all()
        assert db.get(models.Order, oid_gc).status == "PENDING"

        # 4. GiftCode 84-UID preserved vs 11-digit VN mobile normalized
        norm_targets = models.normalize_giftcode_allowed_targets(["84123456789012", "84901234567", "+84912345678"])
        assert "84123456789012" in norm_targets
        assert "0901234567" in norm_targets
        assert "0912345678" in norm_targets

        # 5. GiftCode invalid expires_at returns 400 (never silently creates immortal code)
        r_bad_exp = adm.post(
            "/api/admin/giftcodes",
            json={
                "mode": "single",
                "code": f"BADEXP{tag}",
                "max_uses": 1,
                "expires_at": "not-a-valid-date-9999",
                "rewards": [{"service_type": "hotlike", "package_id": "fire", "quantity": 2000}],
            },
        )
        assert r_bad_exp.status_code == 400

        # 6. CSV formula injection escaped with leading single-quote
        for dangerous in ("=CMD|' /C calc'!A0", "+SUM(A1:A2)", "-1+1", "@HYPERLINK(\"http://evil\")"):
            safe_val = validation.sanitize_csv_cell(dangerous)
            assert safe_val.startswith("'"), f"Formula not neutralized: {dangerous} -> {safe_val}"
    finally:
        db.rollback()
        for oid in (oid_child, oid_gc):
            o = db.get(models.Order, oid)
            if o:
                db.delete(o)
        cb = db.get(models.CartBatch, batch_code)
        if cb:
            db.delete(cb)
        v = db.query(models.RefundVoucher).filter_by(code=vcode).first()
        if v:
            db.delete(v)
        db.commit()
        db.close()
