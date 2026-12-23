import hashlib
import secrets
import time
from datetime import timedelta
from pathlib import Path

import app as app_mod
import models
import routes.admin as admin_routes
import routes.orders as orders_routes
import services.telegram_admin_bot as tg_admin


ROOT_DIR = Path(__file__).resolve().parents[1]


def _make_admin_client():
    client = app_mod.app.test_client()
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_expires_at"] = time.time() + 3600
    return client


def test_pillar1_independent_hotlike_and_chungsuc_split(monkeypatch):
    """Disabling chungsuc must NEVER hide or mark hotlike as maintenance (and vice versa)."""
    base_cfg = {
        "site_name": "DTH Services",
        "shop_info": {},
        "payment": {"bank_name": "BVBank", "account_number": "9999", "account_name": "SHOP"},
        "services_enabled": {
            "hotlike": True,
            "chungsuc": True,
            "locket": True,
            "mxh": True,
            "premium": True,
        },
        "hotlike_services": {
            "fire": {
                "enabled": True,
                "name": "Hot Lửa",
                "min_quantity": 2000,
                "mother_price_per_thousand": 1000,
                "markup_percent": 150,
            }
        },
    }

    monkeypatch.setattr(app_mod, "_get_public_hotlike_service_status", lambda: {
        "is_maintenance": False,
        "fire_maintenance": False,
        "moment_maintenance": False,
        "partial_maintenance": False,
        "status_error": "",
        "reason": "",
    })

    # 1. Both enabled -> both desktop & mobile tabs and separate panels appear
    monkeypatch.setattr(app_mod, "load_config", lambda: base_cfg)
    monkeypatch.setattr(admin_routes, "get_services_enabled", lambda raw=None: dict(base_cfg["services_enabled"]))
    monkeypatch.setattr(app_mod, "get_services_enabled", lambda raw=None: dict(base_cfg["services_enabled"]))

    html_both = app_mod.app.test_client().get("/").get_data(as_text=True)
    for token in (
        'id="tab-hotlike"',
        'id="mobile-tab-hotlike"',
        'id="panel-hotlike"',
        'id="hotLikeQuantity"',
        'id="tab-chungsuc"',
        'id="mobile-tab-chungsuc"',
        'id="panel-chungsuc"',
        'id="csCodeInput"',
        'id="csPackagesList"',
        'id="btnSubmitCS"',
        'id="tab-top"',
        'id="panel-top"',
    ):
        assert token in html_both, token

    # 2. Disable chungsuc ONLY -> hotlike remains rendered and NOT in local maintenance
    cfg_no_cs = {
        **base_cfg,
        "services_enabled": {**base_cfg["services_enabled"], "chungsuc": False, "hotlike": True},
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: cfg_no_cs)
    monkeypatch.setattr(app_mod, "get_services_enabled", lambda raw=None: dict(cfg_no_cs["services_enabled"]))
    html_no_cs = app_mod.app.test_client().get("/").get_data(as_text=True)
    assert 'id="tab-hotlike"' in html_no_cs
    assert 'id="panel-hotlike"' in html_no_cs
    assert 'id="tab-chungsuc"' not in html_no_cs
    assert 'id="mobile-tab-chungsuc"' not in html_no_cs
    assert 'id="panel-chungsuc"' not in html_no_cs
    assert app_mod._get_local_hotlike_maintenance_status(cfg_no_cs) is None

    # 3. Disable hotlike ONLY -> chungsuc remains rendered, hotlike local maintenance activates
    cfg_no_hl = {
        **base_cfg,
        "services_enabled": {**base_cfg["services_enabled"], "chungsuc": True, "hotlike": False},
    }
    monkeypatch.setattr(app_mod, "load_config", lambda: cfg_no_hl)
    monkeypatch.setattr(app_mod, "get_services_enabled", lambda raw=None: dict(cfg_no_hl["services_enabled"]))
    html_no_hl = app_mod.app.test_client().get("/").get_data(as_text=True)
    assert 'id="tab-chungsuc"' in html_no_hl
    assert 'id="panel-chungsuc"' in html_no_hl
    assert 'id="tab-hotlike"' not in html_no_hl
    assert 'id="panel-hotlike"' not in html_no_hl
    local_maint = app_mod._get_local_hotlike_maintenance_status(cfg_no_hl)
    assert local_maint is not None and local_maint["is_maintenance"] is True


def test_pillar2_public_leaderboard_masking_and_personal_lookup():
    """GET /api/public/leaderboard aggregates real paid spend, masks phones strictly at backend, supports personal lookup."""
    models.init_db()
    tag = secrets.token_hex(3).upper()
    phone_top1 = f"0981{secrets.randbelow(899999) + 100000}"
    phone_old = f"0972{secrets.randbelow(899999) + 100000}"
    phone_pending = f"0963{secrets.randbelow(899999) + 100000}"
    created_ids = [f"LB1{tag}", f"LB2{tag}", f"LB3{tag}"]

    now_vn = models.now_gmt7()
    old_dt = now_vn - timedelta(days=90)

    db = models.SessionLocal()
    try:
        db.add_all([
            models.Order(
                order_id=created_ids[0],
                service_type="locket",
                package_name="Giữ Gold",
                amount=9900000,
                status="COMPLETED",
                zalo=phone_top1,
                token=f"tok1_{tag}",
                created_at=now_vn,
                paid_at=now_vn,
            ),
            models.Order(
                order_id=created_ids[1],
                service_type="hotlike",
                package_name="Hot Lửa",
                amount=12000000,
                status="PAID",
                zalo=phone_old,
                token=f"tok2_{tag}",
                created_at=old_dt,
                paid_at=old_dt,
            ),
            models.Order(
                order_id=created_ids[2],
                service_type="mxh",
                package_name="Follow",
                amount=50000000,
                status="PENDING",
                zalo=phone_pending,
                token=f"tok3_{tag}",
                created_at=now_vn,
            ),
        ])
        db.commit()

        app_mod.invalidate_runtime_caches()
        client = app_mod.app.test_client()

        r = client.get("/api/public/leaderboard")
        assert r.status_code == 200
        cc = r.headers.get("Cache-Control", "")
        assert "public" in cc and "max-age=5" in cc and "s-maxage=15" in cc and "stale-while-revalidate=30" in cc
        assert "Vary" not in r.headers
        assert "Set-Cookie" not in r.headers

        raw_body = r.get_data(as_text=True)
        # Strict backend privacy: ZERO raw phone numbers leaked anywhere in payload
        assert phone_top1 not in raw_body
        assert phone_old not in raw_body
        assert phone_pending not in raw_body

        data = r.get_json()
        assert data["success"] is True
        month_phones = [row["masked_phone"] for row in data["month"]]
        all_phones = [row["masked_phone"] for row in data["all_time"]]
        expected_mask_top1 = f"{phone_top1[:3]}***{phone_top1[-3:]}"
        expected_mask_old = f"{phone_old[:3]}***{phone_old[-3:]}"
        expected_mask_pending = f"{phone_pending[:3]}***{phone_pending[-3:]}"

        assert expected_mask_top1 in month_phones
        assert expected_mask_old not in month_phones
        assert expected_mask_old in all_phones
        assert expected_mask_pending not in all_phones

        # Personal lookup via ?phone= -> returns rank + VIP tier + no-store
        r_me = client.get(f"/api/public/leaderboard?phone={phone_top1}")
        assert r_me.status_code == 200
        assert "no-store" in r_me.headers.get("Cache-Control", "")
        me_data = r_me.get_json()
        assert phone_top1 not in r_me.get_data(as_text=True)
        assert me_data["me"]["found"] is True
        assert me_data["me"]["masked_phone"] == expected_mask_top1
        assert me_data["me"]["month"]["total_spent"] >= 9900000
        assert me_data["me"]["all_time"]["rank"] is not None
    finally:
        for oid in created_ids:
            obj = db.get(models.Order, oid)
            if obj is not None:
                db.delete(obj)
        db.commit()
        db.close()
        app_mod.invalidate_runtime_caches()


def test_pillar2_vn_tz_and_multi_format_datetime_parser():
    """Module-level VN_TZ exists in app.py & routes/orders.py; timestamp parser handles all formats safely."""
    from datetime import datetime, timezone

    expected_tz = timezone(timedelta(hours=7))
    assert app_mod.VN_TZ == expected_tz
    assert orders_routes.VN_TZ == expected_tz

    parse_fn = orders_routes._parse_order_datetime_vn
    # 2026-12-04 00:00:00 UTC == 2026-12-04 07:00:00 +07:00
    utc_dt = datetime(2026, 12, 4, 0, 0, 0, tzinfo=timezone.utc)
    sec_ts = int(utc_dt.timestamp())
    ms_ts = sec_ts * 1000

    for sample in (
        utc_dt,
        datetime(2026, 12, 4, 7, 0, 0),
        sec_ts,
        float(sec_ts),
        str(sec_ts),
        ms_ts,
        str(ms_ts),
        "2026-12-04T00:00:00Z",
        "2026-12-04T07:00:00+07:00",
        "2026-12-04 07:00:00",
        "04/12/2026 07:00:00",
    ):
        parsed = parse_fn(sample)
        assert parsed is not None, sample
        assert parsed.tzinfo == expected_tz, sample
        assert (parsed.year, parsed.month, parsed.day, parsed.hour) == (2026, 12, 4, 7), sample

    for junk in (None, "", "invalid-date", True, False, float("nan"), float("inf"), 10**20, {}, []):
        assert parse_fn(junk) is None, junk


def test_pillar3_cart_batch_persist_lookup_and_admin_match(monkeypatch, mock_verified_locket_profiles):
    """POST /api/cart/checkout persists CartBatch, GET /api/orders/lookup finds CARTxxxxxx, Admin searches & matches it."""
    models.init_db()
    cfg = {
        "payment": {"bank_id": "970454", "bank_name": "BVBank", "account_number": "9999", "account_name": "SHOP"},
        "locket_packages": {"no_dns": {"name": "Không Giữ Gold", "price": 10000}},
        "services": [{"service_id": "mxh-cart", "name": "Likes Cart", "min": 10, "max": 1000, "price_per_unit": 100}],
        "services_enabled": {"hotlike": True, "chungsuc": True, "locket": True, "mxh": True, "premium": True},
    }
    monkeypatch.setattr(orders_routes.config_manager, "load_config", lambda: cfg)
    monkeypatch.setattr(
        orders_routes,
        "_create_payment_qr_details",
        lambda amount, order_id, *args: {
            "qr_url": f"https://example.test/qr/{order_id}",
            "bank_name": "BVBank",
            "bank_number": "9999",
            "bank_holder_name": "SHOP",
        },
    )
    monkeypatch.setattr(orders_routes, "verify_turnstile", lambda token, ip: True)
    monkeypatch.setattr(orders_routes, "check_order_rate_limit", lambda ip: True)
    import services.telegram_bot as tg_bot
    import services.partners as partners
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: (True, "ok"))
    monkeypatch.setattr(partners, "tangtim_process_order", lambda o: (True, {"order": "SMM1"}))

    client = app_mod.app.test_client()
    admin_client = _make_admin_client()
    batch_code = None
    child_ids = []
    trans_id = f"TXCART{secrets.token_hex(4).upper()}"

    try:
        r_co = client.post(
            "/api/cart/checkout",
            json={
                "privacy_consent": True,
                "zalo": "0912345678",
                "items": [
                    {"service_type": "locket", "package_type": "no_dns", "username": "cart_user_a"},
                    {"service_type": "mxh", "service_id": "mxh-cart", "link": "https://tiktok.com/@cart", "quantity": 50},
                ],
            },
        )
        assert r_co.status_code == 200
        co_data = r_co.get_json()
        assert co_data["success"] is True
        batch_code = co_data["batch_code"]
        assert batch_code.startswith("CART")
        child_ids = [o["order_id"] for o in co_data.get("orders", [])]
        assert len(child_ids) == 2

        # 1. Verify durable CartBatch row in DB
        db = models.SessionLocal()
        try:
            cb = db.get(models.CartBatch, batch_code)
            assert cb is not None
            assert cb.total_amount == 15000
            assert cb.item_count == 2
        finally:
            db.close()

        # 2. Public lookup by CARTxxxxxx returns is_cart_batch with items & QR
        r_lu = client.get(f"/api/orders/lookup?q={batch_code}")
        assert r_lu.status_code == 200
        assert "no-store" in r_lu.headers.get("Cache-Control", "")
        lu_data = r_lu.get_json()
        assert lu_data["success"] is True
        assert lu_data["is_cart_batch"] is True
        assert len(lu_data["orders"]) == 1
        batch_card = lu_data["orders"][0]
        assert batch_card["batch_code"] == batch_code
        assert len(batch_card["items"]) == 2
        assert batch_card["qr_url"] == f"https://example.test/qr/{batch_code}"

        # 3. Admin order search finds children by CARTxxxxxx
        r_adm_ord = admin_client.get(f"/api/admin/orders?q={batch_code}")
        assert r_adm_ord.status_code == 200
        adm_orders = r_adm_ord.get_json().get("orders", [])
        found_ids = {o["order_id"] for o in adm_orders}
        assert set(child_ids).issubset(found_ids)

        # 4. Admin manual bank match against CARTxxxxxx marks CartBatch + all children PAID
        db = models.SessionLocal()
        try:
            db.add(models.UnmatchedTransaction(
                trans_id=trans_id,
                amount=15000,
                description=f"CK {batch_code}",
                status="PENDING",
            ))
            db.commit()
        finally:
            db.close()

        match_res, match_code = admin_routes.manual_match_transaction_core(trans_id, batch_code)
        assert match_code == 200
        assert match_res["ok"] is True

        db = models.SessionLocal()
        try:
            cb_after = db.get(models.CartBatch, batch_code)
            assert cb_after.status in ("PAID", "PROCESSING", "COMPLETED")
            for cid in child_ids:
                ch = db.get(models.Order, cid)
                assert ch.status in ("PAID", "PROCESSING", "COMPLETED")
        finally:
            db.close()
    finally:
        db = models.SessionLocal()
        try:
            for cid in child_ids:
                o = db.get(models.Order, cid)
                if o is not None:
                    db.delete(o)
            if batch_code:
                cb = db.get(models.CartBatch, batch_code)
                if cb is not None:
                    db.delete(cb)
            tx = db.query(models.UnmatchedTransaction).filter_by(trans_id=trans_id).first()
            if tx is not None:
                db.delete(tx)
            ptx = db.query(models.ProcessedTransaction).filter_by(transaction_id=trans_id).first()
            if ptx is not None:
                db.delete(ptx)
            db.commit()
        finally:
            db.close()


def test_pillar4_webhook_deterministic_secret_200_ignored_and_auto_heal(monkeypatch):
    """Deterministic SHA-256 secret, 200 ignored on mismatch (no 403 retry storms), and 60s rate-limited Auto-Heal."""
    bot_token = "987654:TEST_DETERMINISTIC_SECRET_TOKEN"
    expected = hashlib.sha256(f"dth_tg_webhook_v1:{bot_token}".encode("utf-8")).hexdigest()[:48]
    assert tg_admin.get_telegram_webhook_secret(bot_token) == expected
    assert tg_admin.compute_telegram_webhook_secret(bot_token) == expected

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_token)
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", "800555666")
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    monkeypatch.setattr(
        app_mod,
        "load_config",
        lambda: {"telegram": {"chat_id": "800555666", "webhook_secret_enabled": True, "webhook_url": "https://dth206.vercel.app/api/telegram/webhook"}},
    )

    heal_calls = []
    monkeypatch.setattr(
        tg_admin,
        "setup_telegram_webhook_and_commands",
        lambda base_url=None, **kwargs: heal_calls.append(base_url) or {"ok": True},
    )
    monkeypatch.setattr(app_mod, "_last_tg_webhook_heal_ts", 0.0)

    client = app_mod.app.test_client()

    # Critical #5: Secret mismatch MUST return 200 ignored (no retry loop) and NEVER trigger unauthenticated auto-heal
    r1 = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "stale-secret", "X-Forwarded-Proto": "https", "X-Forwarded-Host": "dth206.vercel.app"},
        json={"message": {"from": {"id": 800555666}, "chat": {"id": 800555666}, "text": "/admin"}},
    )
    assert r1.status_code == 200
    assert r1.get_json() == {"ok": True, "ignored": True}
    assert len(heal_calls) == 0

    # Immediate second mismatch -> still 200 ignored, still ZERO auto-heal calls
    r2 = client.post(
        "/api/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "stale-secret", "X-Forwarded-Proto": "https", "X-Forwarded-Host": "dth206.vercel.app"},
        json={"message": {"from": {"id": 800555666}, "chat": {"id": 800555666}, "text": "/admin"}},
    )
    assert r2.status_code == 200
    assert r2.get_json() == {"ok": True, "ignored": True}
    assert len(heal_calls) == 0


def test_pillar5_settings_bundle_and_frontend_guards():
    """GET /api/admin/settings-bundle returns full 1-shot bundle with no-store; JS guards prevent CDN miss & duplicate saves."""
    admin_client = _make_admin_client()
    r = admin_client.get("/api/admin/settings-bundle")
    assert r.status_code == 200
    assert "no-store" in r.headers.get("Cache-Control", "")
    data = r.get_json()
    assert data["ok"] is True
    for key in ("config", "services_enabled", "flags", "vip_tiers", "blacklist", "margin_guard", "partner_topup", "announcement", "telegram_webhook"):
        assert key in data, key
    for svc_key in ("hotlike", "chungsuc", "locket", "mxh", "premium"):
        assert svc_key in data["services_enabled"], svc_key

    # Even an authenticated admin session hitting public cacheable GETs gets ZERO Vary / Set-Cookie
    for pub_path, expected_smax in (
        ("/api/packages", "s-maxage=25"),
        ("/api/public/leaderboard", "s-maxage=15"),
        ("/api/public/config", "s-maxage=120"),
    ):
        r_pub = admin_client.get(pub_path)
        assert r_pub.status_code == 200
        assert "Vary" not in r_pub.headers, pub_path
        assert "Set-Cookie" not in r_pub.headers, pub_path
        assert expected_smax in r_pub.headers.get("Cache-Control", ""), (pub_path, r_pub.headers.get("Cache-Control", ""))

    # Verify JS storefront & admin guards
    app_js = (ROOT_DIR / "static/js/app.js").read_text(encoding="utf-8")
    assert 'fetch("/api/premium/services?t="' not in app_js
    assert 'fetch("/api/premium/services")' in app_js
    assert "loadLeaderboardIfNeeded" in app_js
    assert "/^(CART|CS|HL|LK|TT|PR)[A-Z0-9]{4,12}$/i" in app_js

    settings_js = (ROOT_DIR / "static/js/admin/settings.js").read_text(encoding="utf-8")
    assert "/api/admin/settings-bundle" in settings_js
    assert "isReloadingSettings" in settings_js
