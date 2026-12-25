import json
import secrets
from pathlib import Path

import app as app_mod
import models
import routes.orders as orders_routes
import services.fulfillment as fulfillment_svc


ROOT_DIR = Path(__file__).resolve().parents[1]


def test_session_expire_on_commit_false_and_detached_order_safe():
    """SessionLocal uses expire_on_commit=False and detached Order serialization never raises DetachedInstanceError."""
    models.init_db()
    assert models.SessionLocal.session_factory.kw.get("expire_on_commit") is False

    oid = f"LKDET{secrets.token_hex(3).upper()}"
    db = models.SessionLocal()
    try:
        o = models.Order(
            order_id=oid,
            service_type="locket",
            package_id="with_dns",
            package_type="with_dns",
            package_name="Giữ Gold (Vĩnh Viễn)",
            amount=0,
            amount_formatted="0đ",
            status="COMPLETED",
            partner_status="SUCCESS",
            username="detachuser",
            target="detachuser",
            zalo="0988776655",
            token=f"tok_{oid.lower()}",
            extra_data=json.dumps({"item_amount": 30000, "voucher_discount": 30000}),
            created_at=models.now_gmt7(),
            paid_at=models.now_gmt7(),
            completed_at=models.now_gmt7(),
        )
        db.add(o)
        db.commit()
        # Expunge + close session to simulate detached ORM instance
        db.expunge(o)
    finally:
        db.close()

    try:
        d1 = o.to_dict()
        d2 = o.sanitize_for_client(exact_match=True)
        d3 = models.build_public_lookup_item(o)
        assert d1["order_id"] == oid
        assert d1["item_amount"] == 30000
        assert d2["show_locket_vip_config"] is True
        assert d3["order_code"] == oid
        assert d3["item_amount"] == 30000
    finally:
        db_c = models.SessionLocal()
        try:
            row = db_c.get(models.Order, oid)
            if row is not None:
                db_c.delete(row)
                db_c.commit()
        finally:
            db_c.close()


def test_lookup_orders_by_phone_with_multiple_orders_no_detached_error(monkeypatch):
    """GET /api/orders/lookup?q=<phone> with multiple mixed orders returns 200 OK with zero DetachedInstanceError."""
    models.init_db()
    import services.telegram_bot as tg_bot
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    phone = f"0988{secrets.randbelow(899999) + 100000}"
    tag = secrets.token_hex(3).upper()
    oids = [f"LKPH1{tag}", f"LKPH2{tag}", f"HLPH3{tag}", f"TTPH4{tag}"]
    now_dt = models.now_gmt7()

    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=oids[0],
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Giữ Gold (Vĩnh Viễn)",
                amount=30000,
                status="PAID",  # Stuck PAID Locket -> auto-rescued mid-request!
                partner_status="WAITING",
                username="phoneuser1",
                target="phoneuser1",
                zalo=phone,
                token=f"t0_{tag}",
                created_at=now_dt,
                paid_at=now_dt,
            ),
            models.Order(
                order_id=oids[1],
                service_type="locket",
                package_id="no_dns",
                package_type="no_dns",
                package_name="Không Giữ Gold",
                amount=10000,
                status="COMPLETED",
                partner_status="SUCCESS",
                username="phoneuser2",
                target="phoneuser2",
                zalo=phone,
                token=f"t1_{tag}",
                created_at=now_dt,
                paid_at=now_dt,
                completed_at=now_dt,
            ),
            models.Order(
                order_id=oids[2],
                service_type="hotlike",
                package_id="fire",
                package_name="Hot lửa",
                amount=20000,
                status="PENDING",
                partner_status="WAITING",
                uid="123456789",
                zalo=phone,
                token=f"t2_{tag}",
                created_at=now_dt,
            ),
            models.Order(
                order_id=oids[3],
                service_type="mxh",
                package_id="mxh-1",
                package_name="TikTok Likes",
                amount=15000,
                status="COMPLETED",
                partner_status="SUCCESS",
                link="https://tiktok.com/@ok",
                zalo=phone,
                token=f"t3_{tag}",
                created_at=now_dt,
                paid_at=now_dt,
                completed_at=now_dt,
            ),
        ])
        db.commit()

        # Only authenticated linked orders may be returned from a phone search.
        # Keep exercising the multi-row serialization/rescue path for its owner.
        for obj in db.query(models.Order).filter(models.Order.order_id.in_(oids)).all():
            obj.user_id = "qa-phone-owner"
        db.commit()
        monkeypatch.setattr("services.auth_session.get_current_user", lambda req=None: {"id": "qa-phone-owner"})
        r = app_mod.app.test_client().post("/api/orders/lookup", json={"query": phone})
        assert r.status_code == 200
        body = r.get_json()
        assert body["success"] is True
        assert body["is_phone_summary"] is True
        assert len(body["orders"]) >= 4
        # First PAID Locket order was rescued cleanly to COMPLETED without detaching the other 3
        db.expire_all()
        assert db.get(models.Order, oids[0]).status == "COMPLETED"
    finally:
        for oid in oids:
            row = db.get(models.Order, oid)
            if row is not None:
                db.delete(row)
        db.commit()
        db.close()


def test_cart_voucher_0d_duplicate_locket_and_auto_rescue_cartcda8e1(monkeypatch, mock_verified_locket_profiles):
    """
    1. Cart checkout paid 100% by voucher (2 identical Locket items for same username) finishes synchronously -> COMPLETED,
       resolves UID once sequentially, keeps real item_amount=30000, and exposes VIP download links.
    2. Stuck legacy batch (#CARTCDA8E1 style) is auto-rescued immediately on GET /api/orders/lookup -> COMPLETED + VIP links.
    """
    models.init_db()
    import services.telegram_bot as tg_bot
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))

    resolve_calls = []
    monkeypatch.setattr(
        fulfillment_svc,
        "_resolve_locket_uid_safe",
        lambda clean_u, uid_cache=None, allow_remote=True: (
            uid_cache.get(clean_u.lower())
            if isinstance(uid_cache, dict) and clean_u.lower() in uid_cache
            else (
                resolve_calls.append(clean_u)
                or (uid_cache.__setitem__(clean_u.lower(), "UID_DTH208_RESOLVED") if isinstance(uid_cache, dict) else None)
                or "UID_DTH208_RESOLVED"
            )
        ),
    )

    cfg = {
        "payment": {"bank_id": "970454", "bank_name": "BVBank", "account_number": "9999", "account_name": "SHOP"},
        "locket_packages": {
            "with_dns": {"id": "with_dns", "name": "Giữ Gold (Vĩnh Viễn)", "price": 30000, "cost_price": 5000, "has_dns": True}
        },
        "services_enabled": {"hotlike": True, "chungsuc": True, "locket": True, "mxh": True, "premium": True},
    }
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: cfg)
    monkeypatch.setattr(orders_routes, "verify_turnstile", lambda token, ip: True)
    monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)

    v_code = f"RFZERO{secrets.token_hex(3).upper()}"
    rescue_bcode = f"CART{secrets.token_hex(3).upper()}"
    dup_legacy_bcode = f"CART{secrets.token_hex(3).upper()}"
    batch_code = None
    child_ids = []
    client = app_mod.app.test_client()

    db = models.SessionLocal()
    try:
        db.add(models.RefundVoucher(
            code=v_code,
            order_id="SEED01",
            amount=60000,
            initial_amount=60000,
            remaining_amount=60000,
            status="ACTIVE",
            created_at=models.now_gmt7(),
        ))
        # Seed a legacy PAID duplicate-Locket batch to keep covering fulfill_cart_batch sequential-lane UID caching
        for idx_dup in (1, 2):
            db.add(models.Order(
                order_id=f"{dup_legacy_bcode}-{idx_dup}",
                batch_code=dup_legacy_bcode,
                service_type="locket",
                package_id="with_dns",
                package_type="with_dns",
                package_name="Giữ Gold (Vĩnh Viễn)",
                amount=0,
                amount_formatted="0đ",
                status="PAID",
                partner_status="WAITING",
                username="dth208",
                target="dth208",
                zalo="0911002200",
                token=f"tok_dup_{dup_legacy_bcode.lower()}_{idx_dup}",
                extra_data=json.dumps({
                    "batch_code": dup_legacy_bcode,
                    "item_amount": 30000,
                    "voucher_code": "RFDUPLEG",
                    "voucher_discount": 30000,
                    "paid_by_voucher": True,
                    "show_locket_vip_config": True,
                }),
                created_at=models.now_gmt7(),
                paid_at=models.now_gmt7(),
            ))
        db.add(models.CartBatch(
            batch_code=dup_legacy_bcode,
            zalo="0911002200",
            total_amount=0,
            amount_formatted="0đ",
            status="PAID",
            voucher_code="RFDUPLEG",
            voucher_discount=60000,
            item_count=2,
            created_at=models.now_gmt7(),
            paid_at=models.now_gmt7(),
        ))
        # Seed a stuck legacy batch (like #CARTCDA8E1) in PAID status with 0đ net amount & voucher_discount=30000
        db.add(models.Order(
            order_id=f"{rescue_bcode}-1",
            batch_code=rescue_bcode,
            service_type="locket",
            package_id="with_dns",
            package_type="with_dns",
            package_name="Giữ Gold (Vĩnh Viễn)",
            amount=0,
            amount_formatted="0đ",
            status="PAID",
            partner_status="WAITING",
            username="dth208",
            target="dth208",
            zalo="0911002200",
            token=f"tok_res_{rescue_bcode.lower()}",
            extra_data=json.dumps({"batch_code": rescue_bcode, "voucher_code": "RFDEMO", "voucher_discount": 30000, "paid_by_voucher": True}),
            created_at=models.now_gmt7(),
            paid_at=models.now_gmt7(),
        ))
        db.add(models.CartBatch(
            batch_code=rescue_bcode,
            zalo="0911002200",
            total_amount=0,
            amount_formatted="0đ",
            status="PAID",
            voucher_code="RFDEMO",
            voucher_discount=30000,
            item_count=1,
            created_at=models.now_gmt7(),
            paid_at=models.now_gmt7(),
        ))
        db.commit()
    finally:
        db.close()

    try:
        # 1A. Duplicate non-gift Locket checkout MUST be blocked with HTTP 400 (DUPLICATE_LOCKET_TARGET)
        r_dup = client.post(
            "/api/cart/checkout",
            json={
                "privacy_consent": True,
                "zalo": "0911002200",
                "voucher_code": v_code,
                "items": [
                    {"service_type": "locket", "package_type": "with_dns", "username": "dth208"},
                    {"service_type": "locket", "package_type": "with_dns", "username": "dth208"},
                ],
            },
        )
        assert r_dup.status_code == 400
        dup_json = r_dup.get_json()
        assert dup_json["ok"] is False
        assert dup_json.get("code") == "DUPLICATE_LOCKET_TARGET"

        # 1B. Voucher 0đ Cart Checkout with 2 distinct Locket items completes cleanly
        r_co = client.post(
            "/api/cart/checkout",
            json={
                "privacy_consent": True,
                "zalo": "0911002200",
                "voucher_code": v_code,
                "items": [
                    {"service_type": "locket", "package_type": "with_dns", "username": "dth208"},
                    {"service_type": "locket", "package_type": "with_dns", "username": "dth209"},
                ],
            },
        )
        assert r_co.status_code == 200
        co = r_co.get_json()
        assert co["success"] is True
        assert co["paid_by_voucher"] is True
        assert co["status"] == "COMPLETED"
        batch_code = co["batch_code"]
        child_ids = [o["order_id"] for o in co["orders"]]
        assert len(child_ids) == 2
        # Each username keeps the UID the provider verified at checkout (two accounts, two UIDs).
        assert len({item["uid"] for item in co["orders"]}) == 2
        for item in co["orders"]:
            assert item["status"] == "COMPLETED"
            assert str(item["uid"]).startswith("QA_")
            assert item["item_amount"] == 30000
            assert item["show_locket_vip_config"] is True
            assert item.get("dns_link") and item.get("module_link")

        # 1C. Legacy duplicate-Locket batch still resolves UID ONCE via sequential lane + shared UID cache
        resolve_calls.clear()
        f_res = fulfillment_svc.fulfill_cart_batch(dup_legacy_bcode, force=False, resolve_uid_remote=True)
        assert f_res["ok"] is True
        assert f_res["status"] == "COMPLETED"
        assert len(resolve_calls) == 1
        db_chk = models.SessionLocal()
        try:
            for idx_dup in (1, 2):
                leg_row = db_chk.get(models.Order, f"{dup_legacy_bcode}-{idx_dup}")
                assert leg_row is not None
                assert leg_row.status == "COMPLETED"
                assert leg_row.uid == "UID_DTH208_RESOLVED"
                assert leg_row.dns_link and leg_row.module_link
        finally:
            db_chk.close()

        # 2. GET lookup is read-only; the customer's explicit POST lookup runs Auto-Rescue once.
        r_ro = client.get(f"/api/orders/lookup?q={rescue_bcode}&phone=0911002200")
        assert r_ro.get_json()["orders"][0]["status"] == "PAID"
        r_lu = client.post("/api/orders/lookup", json={"q": rescue_bcode, "phone": "0911002200"})
        assert r_lu.status_code == 200
        lu = r_lu.get_json()
        assert lu["success"] is True
        assert lu["is_cart_batch"] is True
        card = lu["orders"][0]
        assert card["status"] == "COMPLETED"
        assert len(card["items"]) == 1
        rescued_item = card["items"][0]
        assert rescued_item["status"] == "COMPLETED"
        assert rescued_item["item_amount"] == 30000
        assert rescued_item["show_locket_vip_config"] is True
        assert rescued_item.get("dns_link") and rescued_item.get("module_link")
    finally:
        db = models.SessionLocal()
        try:
            for cid in child_ids + [f"{dup_legacy_bcode}-1", f"{dup_legacy_bcode}-2", f"{rescue_bcode}-1"]:
                row = db.get(models.Order, cid)
                if row is not None:
                    db.delete(row)
            for bc in [batch_code, dup_legacy_bcode, rescue_bcode]:
                if bc:
                    cb = db.get(models.CartBatch, bc)
                    if cb is not None:
                        db.delete(cb)
            vr = db.query(models.RefundVoucher).filter_by(code=v_code).first()
            if vr is not None:
                db.delete(vr)
            db.commit()
        finally:
            db.close()


def test_strict_idempotency_and_partner_failure_handling(monkeypatch):
    """External paid API is never double-dispatched on repeated lookup/F5; failure transitions cleanly to FAILED."""
    models.init_db()
    import services.telegram_bot as tg_bot
    alerts = []
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda text, **kw: alerts.append(text) or (True, "ok"))

    tag = secrets.token_hex(3).upper()
    oid_ok = f"HLIDEM{tag}"
    oid_fail = f"TTFAIL{tag}"
    now_dt = models.now_gmt7()

    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=oid_ok,
                service_type="hotlike",
                package_id="fire",
                package_name="Hot lửa",
                amount=20000,
                quantity=2000,
                status="PAID",
                partner_status="WAITING",
                uid="99887766",
                zalo="0912345678",
                token=f"tok_ok_{tag}",
                created_at=now_dt,
                paid_at=now_dt,
            ),
            models.Order(
                order_id=oid_fail,
                service_type="mxh",
                package_id="mxh-99",
                package_name="TikTok View",
                amount=15000,
                quantity=1000,
                status="PAID",
                partner_status="WAITING",
                link="https://tiktok.com/@private",
                zalo="0912345678",
                token=f"tok_fail_{tag}",
                created_at=now_dt,
                paid_at=now_dt,
            ),
        ])
        db.commit()
    finally:
        db.close()

    try:
        dispatch_calls = []
        r1 = fulfillment_svc.fulfill_single_order(
            oid_ok,
            autonhanh_fn=lambda o, force=False: dispatch_calls.append(o["order_id"]) or (True, {"id": "AN-999"}),
        )
        # Call again immediately (simulating F5 spam) -> MUST skip without calling partner again!
        r2 = fulfillment_svc.fulfill_single_order(
            oid_ok,
            autonhanh_fn=lambda o, force=False: dispatch_calls.append(o["order_id"]) or (True, {"id": "AN-DUP"}),
        )
        assert r1["ok"] is True and r1["skipped"] is False
        assert r2["ok"] is True and r2["skipped"] is True
        assert len(dispatch_calls) == 1

        # Failure path -> FAILED with error_msg + Telegram Admin alert
        rf = fulfillment_svc.fulfill_single_order(
            oid_fail,
            tangtim_fn=lambda o: (False, "Link bài viết đang để chế độ riêng tư"),
        )
        assert rf["ok"] is False
        assert rf["status"] == "FAILED"
        assert "riêng tư" in (rf.get("error") or "")
        assert len(alerts) >= 1

        db_v = models.SessionLocal()
        try:
            row_f = db_v.get(models.Order, oid_fail)
            assert row_f.status == "FAILED"
            assert "riêng tư" in (row_f.to_dict().get("error_msg") or "")
        finally:
            db_v.close()
    finally:
        db_c = models.SessionLocal()
        try:
            for oid in (oid_ok, oid_fail):
                row = db_c.get(models.Order, oid)
                if row is not None:
                    db_c.delete(row)
            db_c.commit()
        finally:
            db_c.close()


def test_webhook_get_200_secret_key_and_dashboard_dedup():
    """GET /api/telegram/webhook returns 200 OK; secret_key is deterministic; dashboard shares /api/admin/stats."""
    r = app_mod.app.test_client().get("/api/telegram/webhook")
    assert r.status_code == 200
    assert r.get_json() == {"ok": True, "status": "Telegram Webhook endpoint ready (POST)"}

    assert isinstance(app_mod.app.secret_key, str) and len(app_mod.app.secret_key) >= 32
    assert app_mod.app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app_mod.app.config["SESSION_COOKIE_SAMESITE"] == "Lax"

    dash_js = (ROOT_DIR / "static/js/admin/dashboard.js").read_text(encoding="utf-8")
    assert 'C.adminFetch("/api/admin/stats")' not in dash_js
    assert "getSharedStats" in dash_js

    app_js = (ROOT_DIR / "static/js/app.js").read_text(encoding="utf-8")
    assert "function buildLocketVipBoxHtml" in app_js
    assert "dupLocketUsers" in app_js
